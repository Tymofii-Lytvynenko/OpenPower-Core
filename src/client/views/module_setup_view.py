"""Shared New Session screen for strategic and independent module setup.

Independent modules supply choices and a checkpoint namespace via SessionSetup.
The strategic compatibility adapter uses the existing preview and legacy save
root. Both paths launch new authoritative sessions; neither mutates the preview.
"""

import logging
from typing import TYPE_CHECKING

import arcade
from imgui_bundle import imgui

from src.client.services.legacy_session_setup import LegacySessionSetup
from src.client.ui.components.reference_options_window_content import (
    REFERENCEOptionsWindowContent,
)
from src.client.ui.components.settings_content import GameSettingsContent
from src.client.ui.components.shared.generic_message_dialog import GenericMessageDialog
from src.client.ui.core.composer import UIComposer
from src.client.ui.core.primitives import UIPrimitives
from src.client.ui.core.sdk_controls import input_text
from src.client.ui.core.theme import GAMETHEME
from src.client.views.base_view import BaseImGuiView
from src.core.saves import list_available_saves, list_profile_saves
from src.shared.commands import LOCAL_SESSION_ACTOR_ID
from src.shared.config import GameConfig
from src.shared.ui_sdk import SessionSetup

if TYPE_CHECKING:
    from src.client.window import MainWindow
    from src.shared.ui_sdk import Snapshot

logger = logging.getLogger(__name__)


class ModuleSetupView(BaseImGuiView):
    def __init__(
        self,
        window: "MainWindow",
        setup: SessionSetup | LegacySessionSetup,
        config: GameConfig,
        preview: "Snapshot | None",
    ):
        super().__init__()
        self.window = window
        self.setup = setup
        self.config = config
        self.preview = preview
        self.choices: tuple[tuple[str, str], ...] = ()
        self.checkpoints: list[dict] = []
        self.selected_country: str | None = None
        self.selected_checkpoint: str | None = None
        self.country_filter = ""
        self.option_enabled = (
            setup.new_game_toggle.default if setup.new_game_toggle else False
        )
        self.ui = UIComposer(GAMETHEME)
        self._settings_open = False
        self._settings_message = GenericMessageDialog()
        factory = setup.autosave_action if isinstance(setup, SessionSetup) else None
        self._settings_content = REFERENCEOptionsWindowContent(
            GameSettingsContent(
                window.settings,
                window,
                staged=True,
                validate_autosave=(lambda name: factory(LOCAL_SESSION_ACTOR_ID, name))
                if factory is not None
                else None,
                report_error=lambda message: self._settings_message.enqueue(
                    "Settings", message, severity="warning"
                ),
            ),
            "setup",
        )

    def on_show_view(self):
        self.window.background_color = arcade.color.BLACK
        if getattr(self.window, "imgui", None) is None:
            self.setup_imgui()
        self.refresh()

    def refresh(self):
        if self.preview is not None and not self.choices:
            try:
                self.choices = tuple(self.setup.choices(self.preview))
            except Exception:
                logger.exception("Module setup choices failed")
        try:
            if isinstance(self.setup, LegacySessionSetup):
                self.checkpoints = list_available_saves(self.config)
            else:
                self.checkpoints = list_profile_saves(
                    self.config, self.setup.checkpoint_directory
                )
        except Exception:
            logger.exception("Profile checkpoint listing failed")
            self.checkpoints = []

    def _filtered_countries(self) -> tuple[tuple[str, str], ...]:
        term = self.country_filter.strip().casefold()
        if not term:
            return self.choices
        return tuple(
            (value, label)
            for value, label in self.choices
            if term in label.casefold() or term == value.casefold()
        )

    def _draw_countries(self, height: float):
        changed, self.country_filter = input_text(
            "Find country", self.country_filter, test_id="setup.filter"
        )
        choices = self._filtered_countries()
        if changed and self.selected_country not in dict(choices):
            self.selected_country = None
        selected = dict(choices).get(self.selected_country or "")
        self.ui.draw_section_header(selected or "Choose your country")
        imgui.begin_child("setup_countries", (0, height))
        if changed:
            imgui.set_scroll_y(0)
        if not self.choices:
            self.ui.centered_text("No countries available")
        elif not choices:
            self.ui.centered_text("No matching countries")
        for value, label in choices:
            if self.ui.draw_menu_button(
                label,
                h=30,
                test_id=f"setup.country.{value}",
                enabled=True,
            ):
                self.selected_country = value
        imgui.end_child()

    def _draw_new_game(self) -> None:
        option = self.setup.new_game_toggle
        if option and self.ui.draw_menu_button(
            f"{option.label}   [{'ON' if self.option_enabled else 'OFF'}]",
            h=30,
            test_id="setup.new_option",
            tooltip=option.tooltip,
        ):
            self.option_enabled = not self.option_enabled
        if (
            self.ui.draw_menu_button(
                self.setup.start_label,
                h=36,
                test_id="setup.new_game",
                enabled=self.selected_country is not None,
            )
            and self.selected_country is not None
        ):
            selection = self.selected_country
            if option:
                selection = option.encode(selection, self.option_enabled)
            if isinstance(self.setup, LegacySessionSetup):
                self.window.nav.start_legacy_freeplay(self.config, selection)
            else:
                self.window.nav.start_module_session(self.config, selection=selection)

    def _draw_checkpoints(self):
        self.ui.draw_section_header(self.selected_checkpoint or "Checkpoints")
        imgui.begin_child("setup_checkpoints", (0, 92))
        if not self.checkpoints:
            self.ui.centered_text("No checkpoints in this profile")
        for save in self.checkpoints:
            name = str(save.get("name", ""))
            label = f"{name} ({save.get('timestamp', 'unknown')})"
            if self.ui.draw_menu_button(label, h=30, test_id=f"setup.load.{name}"):
                self.selected_checkpoint = name
        imgui.end_child()

    def _load_checkpoint(self) -> None:
        if self.selected_checkpoint is None:
            return
        if isinstance(self.setup, LegacySessionSetup):
            # Legacy saves include their own validated player country; a new-game
            # selection must not override that saved identity.
            self.window.nav.load_saved_game(self.config, self.selected_checkpoint)
        else:
            self.window.nav.start_module_session(
                self.config,
                save_name=self.selected_checkpoint,
                selection=self.selected_country,
            )

    def _open_settings(self) -> None:
        self._settings_content.begin_session()
        self._settings_open = True

    def _draw_legacy_options(self) -> None:
        width = float(imgui.get_content_region_avail().x)
        spacing = float(imgui.get_style().item_spacing.x)
        half = (width - spacing) / 2
        scenarios = LegacySessionSetup.has_scenarios(self.preview)
        if UIPrimitives.button(
            "Custom Game…",
            size=(half if scenarios else width, 30),
            test_id="setup.custom_game",
        ):
            self.nav.show_new_game_screen(self.window.session, self.config)
        if scenarios:
            imgui.same_line()
            if UIPrimitives.button(
                "Scenario…", size=(half, 30), test_id="setup.scenario"
            ):
                self.nav.show_new_game_screen(
                    self.window.session, self.config, scenario=True
                )
        if UIPrimitives.button(
            "More options", size=(half, 30), test_id="setup.legacy_menu"
        ):
            self.nav.show_legacy_menu(self.window.session, self.config)
        if imgui.is_item_hovered():
            imgui.set_tooltip("Esc returns to New Session")
        imgui.same_line()
        if UIPrimitives.button("Settings", size=(half, 30), test_id="setup.settings"):
            self._open_settings()

    def _draw_settings(self) -> None:
        self.ui.draw_title("Settings")
        available = float(imgui.get_content_region_avail().y)
        self._settings_content.render(max_height=max(120.0, available - 104.0))
        if (
            self.ui.draw_menu_button("Apply", h=30, test_id="setup.settings.apply")
            and self._settings_content.apply() is not False
        ):
            self._settings_open = False
        if self.ui.draw_menu_button("Back", h=30, test_id="setup.settings.back"):
            self._settings_content.discard()
            self._settings_open = False

    def _draw_setup(self, height: float) -> None:
        self.ui.draw_title("New Session")
        legacy = isinstance(self.setup, LegacySessionSetup)
        # Reserve the footer and the module's optional toggle before sizing the
        # scrollable country picker, including on the minimum-size window.
        reserve = 510 if legacy else 472
        if self.setup.new_game_toggle is not None:
            reserve += 48
        self._draw_countries(max(84, height - reserve))
        self._draw_new_game()
        self._draw_checkpoints()
        if self.ui.draw_menu_button(
            "Load Checkpoint",
            h=36,
            test_id="setup.load_checkpoint",
            enabled=self.selected_checkpoint is not None,
        ):
            self._load_checkpoint()
        if legacy:
            self._draw_legacy_options()
        elif self.ui.draw_menu_button("Settings", h=30, test_id="setup.settings"):
            self._open_settings()

    def on_draw(self):
        self.clear()
        self.imgui.new_frame()
        self.ui.setup_frame()
        size = self.window.size
        height = min(680, size[1] - 16)
        visible = self.ui.begin_centered_panel(
            "module_setup",
            size[0],
            size[1],
            w=460,
            h=height,
            test_id="setup.panel",
            force_size=True,
        )
        if visible:
            try:
                if self._settings_open:
                    self._draw_settings()
                else:
                    self._draw_setup(height)
            finally:
                self.ui.end_panel()
        self._settings_message.render()
        self.imgui.render()
