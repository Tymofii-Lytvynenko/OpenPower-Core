import logging
import os
import time
from multiprocessing.queues import Queue
from multiprocessing.synchronize import Event
from pathlib import Path
from queue import Empty, Full

from src.core.telemetry import PerformanceCollector
from src.engine.clock import FixedStepClock
from src.server.session import GameSession, ModuleSession
from src.server.telemetry_publisher import TelemetryPublisher
from src.shared.commands import CommandEnvelope
from src.shared.config import GameConfig
from src.shared.snapshots import StateSnapshotEncoder
from src.shared.telemetry_types import TelemetryControl


def _drain_queue(queue_obj):
    items = []
    try:
        while True:
            items.append(queue_obj.get_nowait())
    except Empty:
        return items


def _server_config(source: str | Path | GameConfig) -> GameConfig:
    return GameConfig(Path(source)) if isinstance(source, (str, Path)) else source


def run_server_process(
    config_root,
    action_queue: Queue,
    state_queue: Queue,
    progress_queue: Queue,
    save_name: str | None = None,
    shutdown_event: Event | None = None,
    player_tag: str | None = None,
    snapshot_ack_queue: Queue | None = None,
    telemetry_queue: Queue | None = None,
    player_party_id: str | None = None,
):
    # Reconstructing from just the root discarded explicit modules and profile
    # paths. Standalone process callers can still supply a project path.
    config = _server_config(config_root)

    def progress_cb(progress: float, text: str) -> None:
        progress_queue.put(("PROGRESS", progress, text))

    try:
        session = GameSession.create_headless(
            config,
            progress_cb=progress_cb,
            save_name=save_name,
            player_tag=player_tag,
            player_party_id=player_party_id,
        )
        progress_queue.put(("READY", 1.0, "Engine Started"))
    except Exception as exc:
        logging.exception("Server startup failed")
        progress_queue.put(("ERROR", 0.0, str(exc)))
        return

    telemetry = PerformanceCollector(
        os.getenv("OPENPOWER_TELEMETRY", "").lower() in {"1", "true", "yes", "on"}
    )
    if not isinstance(session, ModuleSession):
        session.engine.telemetry = telemetry
    publisher = TelemetryPublisher(telemetry, telemetry_queue)
    # A client that stops receiving must not hold process shutdown in a queue feeder.
    for outbound in (state_queue, telemetry_queue):
        cancel_join = getattr(outbound, "cancel_join_thread", None)
        if callable(cancel_join):
            cancel_join()

    _run_loop(
        session,
        action_queue,
        state_queue,
        snapshot_ack_queue,
        shutdown_event,
        telemetry,
        publisher,
    )


def _consume_inputs(
    session, action_queue, snapshot_ack_queue, snapshots, telemetry
) -> bool:
    # Drain between catch-up steps so pause and shutdown are never delayed
    # behind a whole batch of expensive simulation updates.
    for incoming in _drain_queue(action_queue):
        if incoming == "SHUTDOWN":
            return False
        if isinstance(incoming, TelemetryControl):
            if incoming.operation == "reset":
                telemetry.reset()
            else:
                telemetry.set_enabled(incoming.operation == "enable")
        elif isinstance(incoming, CommandEnvelope):
            session.receive_command(incoming)
        elif incoming == "SAVE_MAP_CHANGES" and not isinstance(session, ModuleSession):
            session.save_map_changes()
        else:
            print(
                f"[ServerProcess] Ignoring unsupported action payload {type(incoming).__name__}."
            )
    if snapshot_ack_queue is not None:
        for sequence in _drain_queue(snapshot_ack_queue):
            snapshots.acknowledge(int(sequence))
    return True


def _run_loop(
    session,
    action_queue,
    state_queue,
    snapshot_ack_queue,
    shutdown_event,
    telemetry,
    publisher,
):
    clock = FixedStepClock(step_seconds=0.1, max_catch_up_steps=5)
    snapshots = StateSnapshotEncoder()
    last_time = time.perf_counter()

    while True:
        if shutdown_event is not None and shutdown_event.is_set():
            return

        frame_start = time.perf_counter()
        elapsed = frame_start - last_time
        last_time = frame_start

        if not _consume_inputs(
            session, action_queue, snapshot_ack_queue, snapshots, telemetry
        ):
            return

        steps = clock.consume(elapsed)
        if len(steps) > 1:
            telemetry.increment("simulation.scheduler.catchup_steps", len(steps) - 1)
        for fixed_delta in steps:
            if not _consume_inputs(
                session, action_queue, snapshot_ack_queue, snapshots, telemetry
            ):
                return
            session.tick(fixed_delta)
            _publish_snapshot(session, snapshots, state_queue, telemetry)

        publisher.publish_if_due()
        sleep_time = max(
            0.0,
            clock.step_seconds - (time.perf_counter() - frame_start),
        )
        time.sleep(sleep_time)


def _publish_snapshot(session, snapshots, state_queue, telemetry) -> None:
    if telemetry.enabled:
        with telemetry.measure("ipc.snapshot.encode_ms"):
            packet = snapshots.encode(session.state)
        telemetry.increment("ipc.snapshots.produced")
        try:
            size = sum(len(data) for data in packet["tables"].values())
            size += sum(
                len(value["data"]) for value in packet["appended_tables"].values()
            )
            telemetry.gauge("ipc.snapshot.payload_bytes", size, "bytes")
        except (KeyError, TypeError, AttributeError):
            telemetry._log_failure()
    else:
        packet = snapshots.encode(session.state)
    try:
        state_queue.put_nowait(packet)
    except Full:
        telemetry.increment("ipc.snapshots.dropped")
        # Deltas remain cumulative from the last client acknowledgement.
        pass
