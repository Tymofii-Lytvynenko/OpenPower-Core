"""Public operations for a module-owned headless game loop."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from src.shared.actions import GameAction
from src.shared.capabilities import CapabilitySpec
from src.shared.state import GameState
from src.shared.system_interfaces import ISystem


class StepOutcome(Protocol):
    @property
    def success(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class HeadlessRuntime:
    systems_map: Mapping[str, ISystem]
    step: Callable[[GameState, list[GameAction], float], StepOutcome]
    snapshot_system_state: Callable[[GameState], None]
    restore_system_state: Callable[[GameState], None]


@dataclass(frozen=True, slots=True)
class HeadlessServices:
    create_runtime: Callable[[Sequence[ISystem], bool], HeadlessRuntime]
    save: Callable[[Path, str, GameState], bool]
    load: Callable[[Path, str], GameState | None]


@dataclass(frozen=True, slots=True)
class SessionRequest:
    user_data: Path
    save_name: str | None
    player: str
    selection: str | None


@dataclass(frozen=True, slots=True)
class ActionOutcome:
    accepted: bool
    message: str


@dataclass(frozen=True, slots=True)
class InteractiveSession:
    """Authoritative module loop; save actions execute synchronously.

    The host stages the canonical successful ActionSaveGame receipt before
    execution so the checkpoint includes its command cursor. Return an accepted
    outcome only after the checkpoint is committed.
    """

    state: GameState
    execute: Callable[[GameAction], ActionOutcome]
    advance: Callable[[float], None] | None = None


@dataclass(frozen=True, slots=True)
class SessionProvider:
    start: Callable[[SessionRequest, HeadlessServices], InteractiveSession]


SESSION_PROVIDER = CapabilitySpec(
    "session.interactive.v1",
    contract=SessionProvider,
    semantics="exclusive",
    description="Start a module-owned authoritative world for the local command transport.",
)
