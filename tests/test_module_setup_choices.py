from unittest.mock import Mock, patch

import pytest

from src.client.views.module_setup_view import ModuleSetupView
from src.shared.ui_sdk import NewGameToggle, SessionSetup


def _view(toggle=None):
    view = ModuleSetupView.__new__(ModuleSetupView)
    view.window = Mock()
    view.config = Mock()
    view.setup = SessionSetup(lambda _: (), "test", new_game_toggle=toggle)
    view.ui = Mock()
    view.choices = (("12", "Example (ABC)"), ("17", "Another (DEF)"))
    view.selected_country = "12"
    view.country_filter = ""
    view.option_enabled = False
    return view


def test_filter_limits_choices_and_clears_hidden_selection():
    view = _view()
    view.country_filter = "  aBc  "
    if view._filtered_countries() != (view.choices[0],):
        raise AssertionError("Country codes must be searchable")
    view.ui.draw_menu_button.return_value = False
    with (
        patch(
            "src.client.views.module_setup_view.input_text", return_value=(True, "17")
        ),
        patch("src.client.views.module_setup_view.imgui"),
    ):
        view._draw_countries(150)
    if view.selected_country is not None or view._filtered_countries() != (
        view.choices[1],
    ):
        raise AssertionError("A hidden country must not remain selected")
    view.ui.draw_menu_button.assert_called_once_with(
        "Another (DEF)", h=30, test_id="setup.country.17", enabled=True
    )


def test_toggle_encodes_only_an_explicit_new_game():
    encode = Mock(return_value="chosen")
    view = _view(NewGameToggle("Example", encode))
    view.ui.draw_menu_button.side_effect = [True, False, False, True]
    view._draw_new_game()
    encode.assert_not_called()
    view.window.nav.start_module_session.assert_not_called()
    view._draw_new_game()
    encode.assert_called_once_with("12", True)
    view.window.nav.start_module_session.assert_called_once_with(
        view.config, selection="chosen"
    )


def test_ordinary_selection_passes_through_without_module_option():
    view = _view()
    view.ui.draw_menu_button.return_value = True
    view._draw_new_game()
    view.window.nav.start_module_session.assert_called_once_with(
        view.config, selection="12"
    )


def test_toggle_validates_contributions():
    with pytest.raises(ValueError, match="toggle label"):
        NewGameToggle(" ", Mock())
    with pytest.raises(TypeError, match="selection encoder"):
        NewGameToggle("Example", None)


def test_legacy_uses_save_root_and_authoritative_tasks():
    from src.client.services.legacy_session_setup import LegacySessionSetup

    view = _view()
    view.setup = LegacySessionSetup()
    view.preview = None
    view.selected_checkpoint = "old-campaign"
    with (
        patch(
            "src.client.views.module_setup_view.list_available_saves", return_value=[]
        ) as legacy,
        patch("src.client.views.module_setup_view.list_profile_saves") as profile,
    ):
        view.refresh()
    legacy.assert_called_once_with(view.config)
    profile.assert_not_called()
    view._load_checkpoint()
    view.window.nav.load_saved_game.assert_called_once_with(view.config, "old-campaign")
    view.window.nav.start_module_session.assert_not_called()

    view.ui.draw_menu_button.return_value = True
    view._draw_new_game()
    view.window.nav.start_legacy_freeplay.assert_called_once_with(view.config, "12")
    view.window.nav.start_module_session.assert_not_called()


def test_modern_checkpoint_selection_is_unchanged():
    view = _view()
    view.selected_checkpoint = "module-world"
    view._load_checkpoint()
    view.window.nav.start_module_session.assert_called_once_with(
        view.config, save_name="module-world", selection="12"
    )
    view.window.nav.load_saved_game.assert_not_called()
