"""Module session lifecycle: setup routing, replacement cleanup, teardown."""

from __future__ import annotations

from queue import Queue
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.client.services.navigation_service import NavigationService
from src.client.window import MainWindow
from src.shared.ui_sdk import SessionSetup, UIExtension, UIPlan


def check(condition):
    """Assert equivalent without bare assert statements (S101 on changed files)."""
    if not condition:
        raise AssertionError("Test precondition failed")


def _setup(*, direct: bool = False) -> SessionSetup:
    return SessionSetup(
        choices=lambda _preview: (("1", "Country 1"), ("2", "Country 2")),
        checkpoint_directory="sp2",
        direct_launch=direct,
    )


def _plan(setup: SessionSetup | None) -> UIPlan:
    extensions = ()
    if setup is not None:
        extensions = (
            ("sp2", None, UIExtension(build=lambda _resources: (), setup=setup)),
        )
    return UIPlan(extensions=extensions)


class _Session:
    def __init__(self, plan: UIPlan):
        self.progress_queue = Queue()
        self.tick = Mock()
        self.state = SimpleNamespace(globals={})
        self.presentation_state = SimpleNamespace(geo_language_code="en")
        self.ui_plan = plan
        self.shutdown = Mock()

    def get_state_snapshot(self):
        return "preview"


def _window(session_factory=None):
    window = MainWindow.__new__(MainWindow)
    window.game_config = object()
    window.session_factory = session_factory or Mock()
    window.session = None
    window.nav = Mock()
    window.settings = SimpleNamespace(settings=SimpleNamespace(geo_language_code="en"))
    window.boot_progress = 0.0
    window.boot_status = "Preparing"
    window.boot_error = None
    window._boot_result_queue = Queue()
    window._boot_closing = Event()
    window._boot_thread = None
    window.menu_setup = lambda _config: None
    window.setup_preview = None
    window.session_overrides = {}
    return window


def _boot(window, session) -> None:
    window._boot_result_queue.put(("SESSION", session))
    session.progress_queue.put(("READY", 1.0, "Ready"))
    with patch("src.client.window.arcade.unschedule"):
        window._check_server_boot(1 / 60)


def test_ready_with_module_setup_routes_to_setup_screen_and_caches_preview() -> None:
    session = _Session(_plan(_setup()))
    window = _window()
    window.menu_setup = lambda _config: _setup()
    _boot(window, session)

    window.nav.show_module_setup.assert_called_once_with(
        window.game_config, session.ui_plan.setup
    )
    window.nav.show_game_view.assert_not_called()
    check(window.setup_preview == "preview")


def test_direct_setup_launches_module_view_without_setup_screen() -> None:
    session = _Session(_plan(_setup(direct=True)))
    window = _window()
    window.menu_setup = lambda _config: _setup(direct=True)
    _boot(window, session)

    window.nav.show_game_view.assert_called_once_with(session, window.game_config, "")
    window.nav.show_module_setup.assert_not_called()
    check(window.setup_preview is None)


def test_setup_without_provider_keeps_module_view_flow() -> None:
    session = _Session(_plan(_setup()))
    window = _window()
    window.menu_setup = None
    _boot(window, session)

    window.nav.show_game_view.assert_called_once_with(session, window.game_config, "")


def test_start_module_session_records_overrides_and_reboots() -> None:
    window = _window()
    window.nav = NavigationService(window)
    window.setup = Mock()
    window.nav.start_module_session(object(), save_name="quick", selection="2")

    check(window.session_overrides == {"save_name": "quick", "player_tag": "2"})
    window.setup.assert_called_once_with()


def test_return_to_module_setup_shuts_down_authoritative_world() -> None:
    session = _Session(_plan(_setup()))
    window = _window()
    config = window.game_config
    window.nav = NavigationService(window)
    window.session = session
    setup = _setup()
    window.menu_setup = lambda _config: setup
    window.show_view = Mock()

    with patch("src.client.views.module_setup_view.ModuleSetupView") as view_cls:
        window.nav.return_to_module_setup()

    session.shutdown.assert_called_once_with()
    check(window.session is None)
    check(view_cls.call_args.args == (window, setup, config, None))


def test_session_replacement_shuts_down_previous_session() -> None:
    previous = _Session(_plan(None))
    replacement = _Session(_plan(None))
    factory = Mock(return_value=replacement)
    window = _window(factory)

    window._create_boot_session(previous)

    factory.assert_called_once_with(window.game_config)
    previous.shutdown.assert_called_once_with()
    check(window._boot_result_queue.get_nowait() == ("SESSION", replacement))


def test_startup_failure_surfaces_boot_error_without_session() -> None:
    window = _window(Mock(side_effect=RuntimeError("boom")))
    window.show_view = Mock()
    with (
        patch(
            "src.client.views.server_boot_view.ServerBootView", return_value=object()
        ),
        patch("src.client.window.arcade.schedule"),
        patch("src.client.window.arcade.unschedule"),
    ):
        window.setup()
        window._boot_thread.join(timeout=2.0)
        window._check_server_boot(1 / 60)

    check(window.session is None)
    check(window.boot_error == "boom")


def test_legacy_startup_uses_shared_screen_and_clean_return():
    from src.client.services.legacy_session_setup import LegacySessionSetup
    from src.client.tasks.stop_game_task import StopGameTask

    session = _Session(
        UIPlan((("base", None, UIExtension(build=lambda _: (), legacy_layout=True)),))
    )
    window = _window()
    window.nav = NavigationService(window)
    window.show_view = Mock()
    with patch("src.client.views.module_setup_view.ModuleSetupView") as view_cls:
        _boot(window, session)
        args = view_cls.call_args.args
        check(args[0] is window and isinstance(args[1], LegacySessionSetup))
        check(args[2:] == (window.game_config, "preview"))
        window.show_view.assert_called_once_with(view_cls.return_value)
    with patch.object(window.nav, "show_loading") as loading:
        window.nav.return_to_module_setup()
        check(isinstance(loading.call_args.args[0], StopGameTask))
    session.shutdown.assert_not_called()


def test_legacy_freeplay_uses_validated_start_task_and_replaces_preview():
    from src.client.tasks.freeplay_start_task import FreeplayStartTask

    window = _window()
    old_session = _Session(_plan(None))
    replacement = _Session(_plan(None))
    window.session = old_session
    window._current_view = object()
    window.nav = NavigationService(window)
    window.show_view = Mock()
    with (
        patch.object(window.nav, "show_loading") as loading,
        patch.object(window.nav, "show_game_view") as gameplay,
    ):
        window.nav.start_legacy_freeplay(window.game_config, "UKR")
        task, on_success = loading.call_args.args
        check(isinstance(task, FreeplayStartTask) and task.player_tag == "UKR")
        on_success(
            SimpleNamespace(session=replacement, player_tag="UKR", start_pos=None)
        )
        gameplay.assert_called_once_with(replacement, window.game_config, "UKR", None)
        check(window.session is replacement)
    old_session.shutdown.assert_called_once_with()
