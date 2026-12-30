"""Current release only exposes local freeplay, saves and supported utility menus."""

from types import SimpleNamespace
from unittest.mock import Mock, patch

import polars as pl
import pytest

from src.client.ui.components.main_menu_content import (
    MainMenuContent,
    build_main_menu_actions,
)
from src.client.views.module_setup_view import ModuleSetupView
from src.client.views.new_game_view import NewGameView


def test_disabled_legacy_actions_never_dispatch_even_if_clicked():
    start, load, exit_game = Mock(), Mock(), Mock()
    actions = build_main_menu_actions(start, load, exit_game)
    by_id = {action.test_id: action for action in actions}
    disabled = [
        "main_menu.scenario",
        "main_menu.multiplayer",
        "main_menu.multiplayer.internet",
        "main_menu.multiplayer.lan",
    ]
    for test_id in disabled:
        action = by_id[test_id]
        if action.enabled or "future release" not in action.tooltip:
            raise AssertionError(f"{test_id} must be explicitly unavailable")

    menu = MainMenuContent.__new__(MainMenuContent)
    menu._composer = Mock()
    menu._composer.draw_menu_button.return_value = True
    menu._actions = tuple(by_id[test_id] for test_id in disabled)
    menu._active_submenu = None
    menu._join_window = Mock()
    menu._render_actions("main", "Main_Menu")
    menu._render_actions("singleplayer", "Submenu_Single")
    menu._render_actions("multiplayer", "Submenu_Multi")
    if menu._active_submenu is not None:
        raise AssertionError("A disabled item cannot navigate")
    menu._join_window.show.assert_not_called()
    start.assert_not_called()
    by_id["main_menu.custom_game"].callback()
    by_id["main_menu.load_game"].callback()
    start.assert_called_once_with()
    load.assert_called_once_with()


def test_new_session_ignores_scenario_records_and_keeps_custom_game():
    view = ModuleSetupView.__new__(ModuleSetupView)
    view.config = object()
    view.window = SimpleNamespace(session=object(), nav=Mock())
    view.preview = SimpleNamespace(
        tables={
            "campaign_scenarios": pl.DataFrame({"id": ["enabled"], "enabled": [True]})
        }
    )
    with (
        patch("src.client.views.module_setup_view.imgui") as imgui,
        patch("src.client.views.module_setup_view.UIPrimitives.button") as button,
    ):
        imgui.get_content_region_avail.return_value.x = 400
        imgui.get_style.return_value.item_spacing.x = 8
        imgui.is_item_hovered.return_value = False
        button.side_effect = [True, False, False]
        view._draw_legacy_options()
    ids = [call.kwargs["test_id"] for call in button.call_args_list]
    if ids != ["setup.custom_game", "setup.legacy_menu", "setup.settings"]:
        raise AssertionError("No scenario or multiplayer controls in New Session")
    view.window.nav.show_new_game_screen.assert_called_once_with(
        view.window.session, view.config
    )


def test_direct_scenario_ui_request_is_rejected():
    with pytest.raises(ValueError, match="future release"):
        NewGameView(object(), object(), scenario=True)
