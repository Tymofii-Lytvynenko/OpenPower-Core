"""
Server process launcher factory.

This module is the single place where the background simulation process is
spawned. It lives in the server layer, so importing run_server_process and
multiprocessing infrastructure is completely compliant with the layer rules.

The client layer (ClientSessionProxy) receives fully constructed IPC channels
from here and never needs to know how the process is started.
"""

import multiprocessing as mp
from contextlib import ExitStack

from src.core.map_data import RegionMapData
from src.core.paths import resolve_region_map_path
from src.server.process_bundle import ServerProcessBundle
from src.server.server_process import run_server_process
from src.shared.config import GameConfig


def _resolve_map_path(config: GameConfig):
    """Finds the technical region map image used for UI pixel-picking."""
    return resolve_region_map_path(config)


def spawn_local_server(
    config: GameConfig,
    save_name: str | None = None,
    player_tag: str | None = None,
    *,
    player_party_id: str | None = None,
    load_map: bool = True,
) -> ServerProcessBundle:
    """
    Spawns a background simulation process and returns a bundle with IPC channels.

    This is the canonical entry point for starting or loading a local game.
    """
    # Transfer ownership only after both the server and local resources exist.
    with ExitStack() as rollback:
        # Create IPC communication channels
        action_queue: mp.Queue = mp.Queue()
        rollback.callback(action_queue.close)
        state_queue: mp.Queue = mp.Queue(maxsize=2)
        rollback.callback(state_queue.close)
        progress_queue: mp.Queue = mp.Queue()
        rollback.callback(progress_queue.close)
        snapshot_ack_queue: mp.Queue = mp.Queue()
        rollback.callback(snapshot_ack_queue.close)
        telemetry_queue: mp.Queue = mp.Queue(maxsize=2)
        rollback.callback(telemetry_queue.close)

        # Spawn the background CPU core (headless, no OpenGL context)
        process = mp.Process(
            target=run_server_process,
            args=(config, action_queue, state_queue, progress_queue, save_name),
            kwargs={
                "player_tag": player_tag,
                "player_party_id": player_party_id,
                "snapshot_ack_queue": snapshot_ack_queue,
                "telemetry_queue": telemetry_queue,
            },
            daemon=True,  # Ensures process dies if the window is closed abruptly
        )
        rollback.callback(process.close)
        process.start()
        rollback.callback(_stop_failed_launch, process)
        map_data = RegionMapData(str(_resolve_map_path(config))) if load_map else None
        rollback.pop_all()

    return ServerProcessBundle(
        map_data=map_data,
        action_queue=action_queue,
        state_queue=state_queue,
        progress_queue=progress_queue,
        snapshot_ack_queue=snapshot_ack_queue,
        process=process,
        telemetry_queue=telemetry_queue,
    )


def _stop_failed_launch(process: mp.Process) -> None:
    if process.is_alive():
        process.terminate()
    process.join(timeout=5.0)
    if process.is_alive():
        process.kill()
        process.join()
