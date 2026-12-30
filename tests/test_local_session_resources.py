"""Ownership boundaries for failed launches and session replacement."""

import multiprocessing as mp
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch

from src.client.client_session import ClientSessionProxy
from src.server.launcher import spawn_local_server


def _wait_for_shutdown(action_queue):
    """Exercise a real spawned process and the ordinary command queue."""
    while action_queue.get(timeout=15) != "SHUTDOWN":
        pass


class TestLocalSessionResources(TestCase):
    def test_map_failure_reaps_child_and_closes_channels(self):
        channels = [Mock() for _ in range(5)]
        process = Mock()
        process.is_alive.side_effect = [True, False]
        with (
            patch("src.server.launcher.mp.Queue", side_effect=channels),
            patch("src.server.launcher.mp.Process", return_value=process),
            patch(
                "src.server.launcher._resolve_map_path", side_effect=FileNotFoundError
            ),
            self.assertRaises(FileNotFoundError),
        ):
            spawn_local_server(Mock())
        process.terminate.assert_called_once()
        process.join.assert_called_once()
        process.close.assert_called_once()
        for channel in channels:
            channel.close.assert_called_once()

    def test_broken_command_channel_still_releases_every_resource_once(self):
        channels = [Mock() for _ in range(5)]
        channels[0].put.side_effect = BrokenPipeError
        process = Mock()
        process.is_alive.side_effect = [True, True, False]
        with patch("src.client.client_session.SnapshotInbox") as inbox:
            proxy = ClientSessionProxy(None, *channels[:4], process, channels[4])
            proxy.shutdown()
            proxy.shutdown()
        inbox.return_value.close.assert_called_once()
        process.terminate.assert_called_once()
        self.assertEqual(process.join.call_count, 2)
        process.close.assert_called_once()
        for channel in channels:
            channel.cancel_join_thread.assert_called_once()
            channel.close.assert_called_once()

    def test_render_poll_during_and_after_real_process_shutdown(self):
        context = mp.get_context("spawn")
        channels = [context.Queue() for _ in range(4)]
        process = context.Process(target=_wait_for_shutdown, args=(channels[0],))
        process.start()
        proxy = ClientSessionProxy(None, *channels, process)
        entered, release = Event(), Event()
        original_stop = proxy._stop_server

        def delayed_stop():
            # Control scheduling only; the normal proxy/inbox/process teardown
            # still runs against real multiprocessing resources.
            entered.set()
            if not release.wait(timeout=5):
                raise RuntimeError("Test did not release shutdown")
            original_stop()

        with (
            patch.object(proxy, "_stop_server", side_effect=delayed_stop),
            patch.object(proxy.telemetry, "refresh") as refresh,
            ThreadPoolExecutor(max_workers=2) as workers,
        ):
            shutdown = workers.submit(proxy.shutdown)
            try:
                self.assertTrue(entered.wait(timeout=5))
                poll = workers.submit(proxy.tick, 1 / 60)
                poll.result(timeout=2)
                refresh.assert_not_called()
            finally:
                release.set()
                shutdown.result(timeout=10)
                proxy.shutdown()

        # A render callback may already have captured this proxy while the
        # stop-game worker replaces the window's session. It must be inert.
        with self.assertRaises(ValueError):
            process.is_alive()
        proxy.tick(1 / 60)
