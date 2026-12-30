"""Ownership boundaries for failed launches and session replacement."""

from unittest import TestCase
from unittest.mock import Mock, patch

from src.client.client_session import ClientSessionProxy
from src.server.launcher import spawn_local_server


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
