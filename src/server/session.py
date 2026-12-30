from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from math import isfinite
from pathlib import Path
from types import MappingProxyType

from src.core.map_data import RegionMapData
from src.core.module_paths import module_paths
from src.core.paths import resolve_region_map_path
from src.engine.command_pipeline import CommandPipeline
from src.engine.journal import DomainEventJournal
from src.engine.mod_manager import ModManager
from src.engine.simulator import Engine
from src.server.command_policy import authorize_country_scope, validate_finite_payload
from src.server.io.data_export_manager import DataExporter
from src.server.io.data_load_manager import DataLoader
from src.server.io.save_writer import SaveWriter
from src.server.state_migrations import (
    migrate_political_state,
    migrate_tactical_combat_state,
    validate_tactical_combat_state,
)
from src.shared.actions import ActionSaveGame, GameAction
from src.shared.commands import (
    COMMAND_PROTOCOL_ERROR,
    LOCAL_SESSION_ACTOR_ID,
    CommandEnvelope,
    CommandResult,
    CommandStatus,
    command_id_for,
)
from src.shared.config import GameConfig
from src.shared.headless import (
    SESSION_PROVIDER,
    HeadlessRuntime,
    HeadlessServices,
    InteractiveSession,
    SessionProvider,
    SessionRequest,
)
from src.shared.schema import WorldSchemaRegistry
from src.shared.state import GameState
from src.shared.system_interfaces import ISystem


def headless_services(config: GameConfig | None = None) -> HeadlessServices:
    """Compose a local host without a window, map loader or IPC process."""

    def create_runtime(systems: Sequence[ISystem], dev_mode: bool) -> HeadlessRuntime:
        engine = Engine(dev_mode=dev_mode)
        engine.register_systems(systems)
        return HeadlessRuntime(
            MappingProxyType(engine.systems_map),
            engine.step,
            engine.snapshot_system_state,
            engine.restore_system_state,
        )

    def storage(root: Path) -> GameConfig:
        # Re-discovering modules under a save directory stamped checkpoints with
        # a fallback game instead of the active world's module order.
        if config is None:
            return GameConfig(root, user_data_dir=root)
        return GameConfig(
            config.project_root,
            module_dirs=config.module_dirs,
            requested_mods=config.active_mods,
            user_data_dir=root,
        )

    def save(root: Path, name: str, state: GameState) -> bool:
        return SaveWriter(storage(root)).save_game(state, name)

    def load(root: Path, name: str) -> GameState | None:
        return DataLoader(storage(root)).load_save(name)

    return HeadlessServices(create_runtime, save, load)


def _journal_integer(value: object) -> int:
    if isinstance(value, (int, str)):
        return int(value)
    raise ValueError("Invalid command journal counter")


def _journal_records(state: GameState) -> Sequence[Mapping[str, object]]:
    return state.journal.command_results


def _command_history(state: GameState) -> tuple[dict[str, int], set[str]]:
    initial_sequences: dict[str, int] = defaultdict(int)
    initial_seen_ids: set[str] = set()
    for result in _journal_records(state):
        # Protocol rejections never consume a sequence or reserve an ID in the live pipeline.
        if result.get("code") == COMMAND_PROTOCOL_ERROR:
            continue
        command_id = str(result.get("command_id", ""))
        if command_id:
            initial_seen_ids.add(command_id)
        actor = str(result.get("actor_id", ""))
        if actor:
            initial_sequences[actor] = max(
                initial_sequences[actor], _journal_integer(result.get("sequence", 0))
            )
    return initial_sequences, initial_seen_ids


class ModuleSession:
    """Apply the local envelope protocol before handing an intent to the game."""

    def __init__(self, game: InteractiveSession):
        self.state = game.state
        self._execute = game.execute
        self._advance = game.advance
        sequences, seen = _command_history(self.state)
        self._pipeline = CommandPipeline(
            validators=(validate_finite_payload, self._local_actor),
            initial_sequences=sequences,
            initial_seen_ids=seen,
        )
        records = _journal_records(self.state)
        self._tick = max(
            (_journal_integer(record.get("tick", 0)) for record in records),
            default=0,
        )

    @staticmethod
    def _local_actor(command: CommandEnvelope, _state: GameState) -> str | None:
        if command.actor_id != LOCAL_SESSION_ACTOR_ID:
            return "Only the local player can submit commands on this connection."
        return None

    def receive_command(self, command: CommandEnvelope) -> None:
        self._pipeline.submit(command)

    def tick(self, delta_time: float) -> None:
        # Transport ticks order inputs even when the module's game clock is paused.
        self._tick += 1
        batch = self._pipeline.prepare(self.state, self._tick)
        for item in batch.ordered:
            if isinstance(item, CommandResult):
                self.state.journal.append_command_result(item.to_record())
            else:
                self._execute_ready_command(item)
        if (
            self._advance is not None
            and not self.state.time.is_paused
            and isfinite(delta_time)
            and delta_time > 0
        ):
            self._advance(delta_time)

    def _execute_ready_command(self, command: CommandEnvelope) -> None:
        if isinstance(command.action, ActionSaveGame):
            # The module persists synchronously inside its save handler. Stage
            # the canonical success receipt so that the saved state carries
            # this envelope's ID and actor cursor. Never publish a failed save
            # as successful to the live journal.
            result = self._pipeline.result(
                command, self._tick, CommandStatus.EXECUTED, message="Checkpoint saved"
            )
            records = self.state.journal.command_results
            receipt_index = len(records)
            self.state.journal.append_command_result(result.to_record())
            accepted = False
            try:
                outcome = self._execute(command.action)
                accepted = outcome.accepted
            finally:
                if not accepted:
                    records.pop(receipt_index)
            if accepted:
                return
        else:
            outcome = self._execute(command.action)

        status = CommandStatus.EXECUTED if outcome.accepted else CommandStatus.REJECTED
        result = self._pipeline.result(
            command,
            self._tick,
            status,
            "" if outcome.accepted else "module_rejected",
            outcome.message,
        )
        self.state.journal.append_command_result(result.to_record())


class GameSession:
    """Authoritative composition root for state, systems, commands, and persistence."""

    def __init__(
        self,
        config: GameConfig,
        loader: DataLoader | None,
        exporter: DataExporter | None,
        engine: Engine,
        map_data: RegionMapData | None,
        initial_state: GameState,
        player_tag: str | None = None,
        schema_registry: WorldSchemaRegistry | None = None,
    ):
        self.config = config
        self.root_dir = config.project_root
        self.loader = loader
        self.exporter = exporter
        self.engine = engine
        self.map_data = map_data
        self.schemas = schema_registry or WorldSchemaRegistry()
        self.state = initial_state

        # Repair additive tactical columns before validation and schema capture;
        # otherwise a legacy battle row would be frozen with nullable anchors.
        migrate_tactical_combat_state(self.state)
        migrate_political_state(self.state, self.schemas)
        migration_issues = validate_tactical_combat_state(self.state)
        if migration_issues:
            raise RuntimeError(
                "Tactical combat state migration failed: " + ", ".join(migration_issues)
            )

        self.schemas.capture_state(self.state)
        self.schemas.ensure_state(self.state)
        schema_issues = self.schemas.validate_state(self.state)
        if schema_issues:
            details = "; ".join(
                f"{issue.table}:{issue.code}" for issue in schema_issues
            )
            raise RuntimeError(f"Session state violates world schemas: {details}")

        if player_tag:
            self.state.globals["player_tag"] = player_tag
        self.player_tag = self.state.globals.get("player_tag")
        self.engine.restore_system_state(self.state)
        self.engine.snapshot_system_state(self.state)

        initial_sequences, initial_seen_ids = _command_history(self.state)
        self._next_sequence = defaultdict(int, initial_sequences)
        self.command_pipeline = CommandPipeline(
            validators=(
                validate_finite_payload,
                authorize_country_scope,
                self._validate_command_route,
            ),
            initial_sequences=dict(initial_sequences),
            initial_seen_ids=initial_seen_ids,
        )
        self.domain_journal = DomainEventJournal()

        print("[GameSession] Session initialized successfully.")

    @classmethod
    def create_local(
        cls,
        config: GameConfig,
        progress_cb: Callable[[float, str], None] | None = None,
        save_name: str | None = None,
        load_map_data: bool = True,
        player_tag: str | None = None,
        random_seed: int | None = 1,
        *,
        player_party_id: str | None = None,
    ) -> GameSession | ModuleSession:
        def report(progress: float, text: str) -> None:
            if progress_cb:
                progress_cb(progress, text)

        report(0.1, "Server: Scanning and resolving mods...")
        mod_manager = ModManager(config)
        active_mods = mod_manager.resolve_load_order()
        config.active_mods = [mod.id for mod in active_mods]
        runtime = mod_manager.load_runtime()
        provider = runtime.capabilities.resolve_optional(SESSION_PROVIDER.id)
        if isinstance(provider, SessionProvider):
            report(0.3, "Server: Loading module world...")
            request = SessionRequest(
                config.user_data_dir, save_name, LOCAL_SESSION_ACTOR_ID, player_tag
            )
            with module_paths(active_mods):
                return ModuleSession(provider.start(request, headless_services(config)))

        report(0.2, "Server: Initializing IO subsystems...")
        loader = DataLoader(
            config,
            migrations=runtime.migrations,
            schema_registry=runtime.schemas,
        )
        exporter = DataExporter(config)

        report(0.3, "Server: Loading world database...")
        is_new_game = not bool(save_name)
        initial_state = (
            loader.load_initial_state() if is_new_game else loader.load_save(save_name)
        )
        if is_new_game:
            initial_state.globals["history_start_seed_pending"] = True
            # Distinguish a fresh world waiting for army inputs from legacy saves
            # whose intentionally empty armies must not be recreated.
            initial_state.globals.setdefault("military_initial_units_created", False)
            # A fresh local host owns scenario settings unless the world assigns them explicitly.
            initial_state.globals.setdefault(
                "scenario_admin_id", LOCAL_SESSION_ACTOR_ID
            )
            if player_tag and player_party_id:
                initial_state.globals["player_party_id"] = player_party_id.strip()
        if save_name is None and random_seed is not None:
            initial_state.determinism.reset(random_seed)

        report(0.6, "Server: Preparing simulation runtime...")
        map_data = cls._load_map_data(config) if load_map_data else None

        report(0.8, "Server: Registering game systems...")
        engine = Engine(dev_mode=config.dev_mode)
        engine.register_systems(runtime.systems)

        report(1.0, "Server: Ready.")
        return cls(
            config,
            loader,
            exporter,
            engine,
            map_data,
            initial_state,
            player_tag=player_tag,
            schema_registry=runtime.schemas,
        )

    @classmethod
    def create_headless(
        cls,
        config: GameConfig,
        progress_cb: Callable[[float, str], None] | None = None,
        save_name: str | None = None,
        player_tag: str | None = None,
        random_seed: int | None = 1,
        *,
        player_party_id: str | None = None,
    ) -> GameSession | ModuleSession:
        return cls.create_local(
            config,
            progress_cb=progress_cb,
            save_name=save_name,
            load_map_data=False,
            player_tag=player_tag,
            random_seed=random_seed,
            player_party_id=player_party_id,
        )

    @staticmethod
    def _load_map_data(config: GameConfig) -> RegionMapData:
        return RegionMapData(str(resolve_region_map_path(config)))

    def tick(self, delta_time: float) -> None:
        telemetry = getattr(self.engine, "telemetry", None)
        if telemetry is None or not telemetry.enabled:
            self._tick(delta_time)
            return
        telemetry.increment("simulation.ticks")
        with telemetry.measure("simulation.tick.total_ms"):
            self._tick(delta_time)

    def _tick(self, delta_time: float) -> None:
        next_tick = int(self.state.globals.get("tick", 0)) + 1
        prepared = self.command_pipeline.prepare(self.state, next_tick)
        for result in prepared.rejected:
            self.state.journal.append_command_result(result.to_record())

        save_commands = tuple(
            (command, command.action)
            for command in prepared.ready
            if isinstance(command.action, ActionSaveGame)
        )
        simulation_commands = tuple(
            command
            for command in prepared.ready
            if not isinstance(command.action, ActionSaveGame)
        )

        simulation_succeeded = self._run_simulation_step(
            simulation_commands, delta_time
        )
        if save_commands and not simulation_commands and delta_time <= 0:
            self.engine.snapshot_system_state(self.state)

        # Save the published tick, including gameplay commands received alongside the save request.
        for command, save_action in save_commands:
            current_tick = int(self.state.globals.get("tick", 0))
            if not simulation_succeeded:
                result = self.command_pipeline.result(
                    command,
                    current_tick,
                    CommandStatus.FAILED,
                    "save_failed",
                    "Could not save because the simulation step failed.",
                )
                self.state.journal.append_command_result(result.to_record())
                continue
            # Append the executed result before writing so save-only restarts preserve
            # the save command's sequence and ID in the persisted journal (issue #12).
            executed_result = self.command_pipeline.result(
                command,
                current_tick,
                CommandStatus.EXECUTED,
            )
            self.state.journal.append_command_result(executed_result.to_record())
            saved = SaveWriter(self.config).save_game(self.state, save_action.save_name)
            if not saved:
                self.state.journal.command_results.pop()
                failed_result = self.command_pipeline.result(
                    command,
                    current_tick,
                    CommandStatus.FAILED,
                    "save_failed",
                    f"Could not save '{save_action.save_name}'.",
                )
                self.state.journal.append_command_result(failed_result.to_record())

    def _run_simulation_step(
        self, simulation_commands: tuple[CommandEnvelope, ...], delta_time: float
    ) -> bool:
        if not simulation_commands and delta_time <= 0:
            self.state.current_actions = []
            return True

        telemetry = getattr(self.engine, "telemetry", None)
        if telemetry and telemetry.enabled:
            with telemetry.measure("simulation.engine_step_ms"):
                step_result = self.engine.step(
                    self.state,
                    [command.action for command in simulation_commands],
                    float(delta_time),
                )
        else:
            step_result = self.engine.step(
                self.state,
                [command.action for command in simulation_commands],
                float(delta_time),
            )
        # A successful batch tick does not prove that each command changed state.
        status = (
            CommandStatus.PROCESSED if step_result.success else CommandStatus.FAILED
        )
        failure_message = (
            step_result.failures[0].error_message if step_result.failures else ""
        )
        for command in simulation_commands:
            result = self.command_pipeline.result(
                command,
                step_result.tick,
                status,
                "" if step_result.success else "simulation_step_failed",
                failure_message,
            )
            self.state.journal.append_command_result(result.to_record())

        self.domain_journal.capture(self.state)
        self.engine.snapshot_system_state(self.state)
        self.state.current_actions = []
        return step_result.success

    def receive_action(self, action: GameAction) -> str:
        actor_id = str(action.player_id)
        self._next_sequence[actor_id] = (
            max(
                self._next_sequence[actor_id],
                self.command_pipeline.last_sequence(actor_id),
            )
            + 1
        )
        command_id = command_id_for(actor_id, self._next_sequence[actor_id])
        self.receive_command(
            CommandEnvelope(
                command_id=command_id,
                actor_id=actor_id,
                sequence=self._next_sequence[actor_id],
                action=action,
            )
        )
        return command_id

    def receive_command(self, command: CommandEnvelope) -> None:
        self.command_pipeline.submit(command)
        actor_id = str(command.actor_id)
        if actor_id and command.sequence == self._next_sequence[actor_id] + 1:
            self._next_sequence[actor_id] = int(command.sequence)

    def _validate_command_route(
        self,
        command: CommandEnvelope,
        state: GameState,
    ) -> str | None:
        if isinstance(command.action, ActionSaveGame):
            return None
        if type(command.action) not in self.engine.handled_action_types:
            return f"No simulation system handles {type(command.action).__name__}."
        return None

    def get_state_snapshot(self) -> GameState:
        return self.state

    def save_map_changes(self) -> None:
        if self.exporter is None:
            raise RuntimeError("This session has no data exporter.")
        self.exporter.save_regions(self.state)
