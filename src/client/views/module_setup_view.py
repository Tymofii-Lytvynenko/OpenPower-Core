"""Module-owned session setup: country selection and profile checkpoint browser.

The view binds only through the module's ``SessionSetup`` contribution: the
choices callback supplies candidate countries from a read-only preview snapshot
and the checkpoint directory names the profile-scoped save root. The server
revalidates every selection before a session becomes authoritative.
"""

import logging
from typing import TYPE_CHECKING

import arcade
from imgui_bundle import imgui

from src.client.ui.core.composer import UIComposer
from src.client.ui.core.sdk_controls import input_text
from src.client.ui.core.theme import GAMETHEME
from src.client.views.base_view import BaseImGuiView
from src.core.saves import list_profile_saves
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
        setup: SessionSetup,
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
                self.ui.draw_title("New Session")
                self._draw_countries(max(84, height - 424))
                self._draw_new_game()
                self._draw_checkpoints()
                if self.ui.draw_menu_button(
                    "Load Checkpoint",
                    h=36,
                    test_id="setup.load_checkpoint",
                    enabled=self.selected_checkpoint is not None,
                ):
                    self.window.nav.start_module_session(
                        self.config,
                        save_name=self.selected_checkpoint,
                        selection=self.selected_country,
                    )
            finally:
                self.ui.end_panel()
        self.imgui.render()
