from __future__ import annotations

from collections.abc import Callable
from typing import cast

from src.client.services.game_settings_service import GameSettings
from src.client.ui.core.instrumented_imgui import imgui
from src.client.ui.core.native_flow_controls import NativeFlowControls
from src.client.ui.core.template_widgets import TemplateWidgets, native_slot_flow
from src.client.ui.core.testability import semantic_region
from src.client.ui.core.theme import GAMETHEME
from src.client.ui.layouts.template_layout import active_template_layout

_TAB_PATH = "Options_Window/frmInner/tabOptions"
_SOURCE_TABS = (
    ("profile", "PROFILE", "Tab1"),
    ("graphics", "GRAPHICS", "Tab2"),
    ("sound", "SOUND", "Tab3"),
    ("openpower", "OPENPOWER", "Tab1"),
)


class REFERENCEOptionsWindowContent:
    """Compose the source Options tabs around OpenPower's supported settings."""

    def __init__(
        self, settings_content, test_id_prefix: str, *, source_tabs_only: bool = False
    ) -> None:
        self._source_tabs_only = source_tabs_only
        self._settings_content = settings_content
        self._test_id_prefix = test_id_prefix
        self._active_tab = 0

    def begin_session(self) -> None:
        self._forward("begin_session")

    def discard(self) -> None:
        self._forward("discard")

    def apply(self) -> bool | None:
        applied = self._forward("apply")
        if applied is False:
            self._active_tab = 0
        return applied if isinstance(applied, bool) else None

    def _forward(self, method_name: str):
        callback = getattr(self._settings_content, method_name, None)
        if callable(callback):
            return callback()
        return None

    def render(
        self,
        max_height: float | None = None,
        *,
        profile_controls: Callable[[bool], None] | None = None,
    ) -> None:
        # A module panel may also be hidden by its launcher or a shortcut.
        opening = self._source_tabs_only and imgui.is_window_appearing()
        if opening:
            self.begin_session()
            self._active_tab = 0
        session = active_template_layout()
        if session is None:
            self._render_native(max_height, profile_controls, opening)
            return

        tabs = TemplateWidgets("Options_Window/frmInner")
        tab_layout = session.apply_tab_page_runtime_geometry(tabs.path("tabOptions"))
        if tab_layout is None:
            self._render_native(max_height, profile_controls, opening)
            return

        tabs.frame("tabOptions")
        self._render_tab_buttons(tabs, session)
        key, label, source_page = _SOURCE_TABS[self._active_tab]
        region_id = f"{self._test_id_prefix}.options.tab.{key}.content"
        with semantic_region(region_id, f"{label.title()} options"):
            page = TemplateWidgets(_TAB_PATH)
            # Tab 2 and Tab 3 declare oversized template page rectangles. The first
            # page supplies the actual visible viewport used by the tab control.
            page.frame("Tab1")
            if self._active_tab == 0:
                self._render_profile(page, profile_controls, opening)
            elif self._active_tab == 1:
                if self._source_tabs_only:
                    self._render_openpower(page, session)
                else:
                    self._render_graphics(page)
            elif self._active_tab == 2:
                self._render_sound(page)
            else:
                self._render_openpower(page, session)

    def _render_native(
        self,
        max_height: float | None,
        profile_controls: Callable[[bool], None] | None,
        opening: bool,
    ) -> None:
        # The native editor has the same three pages for every module, without
        # requiring its assets. The old fourth OPENPOWER page maps to GRAPHICS.
        if self._active_tab > 2:
            self._active_tab = 1
        controls = cast(NativeFlowControls, imgui)
        with native_slot_flow():
            for index, (key, label, _page) in enumerate(_SOURCE_TABS[:3]):
                if index:
                    controls.same_line()
                selected = index == self._active_tab
                controls.push_style_color(
                    controls.Col_.button,
                    GAMETHEME.colors.interaction_active
                    if selected
                    else GAMETHEME.colors.bg_input,
                )
                try:
                    if controls.button(
                        label, test_id=f"{self._test_id_prefix}.options.tab.{key}"
                    ):
                        self._active_tab = index
                finally:
                    controls.pop_style_color()
            key, label, _page = _SOURCE_TABS[self._active_tab]
            # Leave room for the container-owned Apply/Cancel buttons.
            height = (
                -34.0
                if max_height is None
                else max(1.0, max_height - controls.get_frame_height_with_spacing())
            )
            with semantic_region(
                f"{self._test_id_prefix}.options.tab.{key}.content",
                f"{label.title()} options",
            ):
                opened = controls.begin_child(
                    f"##{self._test_id_prefix}_native_options_{key}",
                    (0.0, height),
                    False,
                )
                try:
                    if opened:
                        if self._active_tab == 0:
                            self._render_native_profile(profile_controls, opening)
                        elif self._active_tab == 1:
                            self._settings_content.render_content()
                        else:
                            self._render_native_sound()
                finally:
                    controls.end_child()

    def _render_native_profile(
        self,
        profile_controls: Callable[[bool], None] | None,
        opening: bool,
    ) -> None:
        controls = cast(NativeFlowControls, imgui)
        settings = cast(GameSettings, self._settings_content.options)
        if self._source_tabs_only:
            changed, name = controls.input_text(
                "Player name",
                settings.player_name,
                test_id="options.source.profile.player_name",
            )
            if changed:
                self._settings_content.update_options(player_name=name)
        if profile_controls is not None:
            profile_controls(opening)
        changed, enabled = controls.checkbox(
            "Autosave",
            settings.autosave_enabled,
            test_id="options.source.profile.autosave",
        )
        if changed:
            self._settings_content.update_options(autosave_enabled=enabled)
        settings = cast(GameSettings, self._settings_content.options)
        if not settings.autosave_enabled:
            return
        changed, incremental = controls.checkbox(
            "Incremental save",
            settings.autosave_incremental,
            test_id="options.source.profile.incremental",
        )
        if changed:
            self._settings_content.update_options(autosave_incremental=incremental)
        changed, interval = controls.input_int(
            "Interval (minutes)",
            settings.autosave_interval_minutes,
            0,
            0,
            test_id="options.source.profile.interval",
        )
        if changed:
            self._settings_content.update_options(
                autosave_interval_minutes=max(1, interval)
            )
        changed, name = controls.input_text(
            "Save file name",
            settings.autosave_name,
            test_id="options.source.profile.filename",
        )
        if changed:
            self._settings_content.update_options(autosave_name=name)
        if self._settings_content.autosave_validation_error:
            controls.text_wrapped(
                self._settings_content.autosave_validation_error,
                test_id="options.source.profile.filename.error",
            )

    def _render_native_sound(self) -> None:
        controls = cast(NativeFlowControls, imgui)
        settings = cast(GameSettings, self._settings_content.options)
        for key, label, attr, volume in (
            ("music", "Music volume", "music_volume", settings.music_volume),
            ("sound", "Sound volume", "sound_volume", settings.sound_volume),
        ):
            changed, value = controls.slider_float(
                label,
                volume * 100.0,
                0.0,
                100.0,
                "%.0f%%",
                test_id=f"options.source.sound.{key}",
            )
            if changed:
                self._settings_content.update_options(**{attr: round(value / 100.0, 3)})

    def _render_tab_buttons(self, ui: TemplateWidgets, session) -> None:
        group_rect = session.rect_for(_TAB_PATH)
        tabs = _SOURCE_TABS[:3] if self._source_tabs_only else _SOURCE_TABS
        for index, (key, label, _page) in enumerate(tabs):
            button_rect = session.tab_button_rect(_TAB_PATH, index)
            if button_rect is None and index == len(
                session.layout.component(_TAB_PATH).tab_layout.tab_names
            ):
                tab_layout = session.layout.component(_TAB_PATH).tab_layout
                button_offset = (
                    tab_layout.button_offset_left
                    + index * (tab_layout.button_width + tab_layout.button_distance),
                    0.0,
                )
                button_size = (tab_layout.button_width, tab_layout.button_height)
            elif button_rect is not None:
                button_offset = (
                    button_rect.x - group_rect.x,
                    button_rect.y - group_rect.y,
                )
                button_size = (button_rect.width, button_rect.height)
            else:
                continue

            selected = index == self._active_tab
            imgui.push_style_color(
                imgui.Col_.button,
                GAMETHEME.colors.interaction_active
                if selected
                else GAMETHEME.colors.bg_input,
            )
            try:
                clicked = ui.button_at(
                    "tabOptions",
                    label,
                    f"{self._test_id_prefix}.options.tab.{key}",
                    offset=button_offset,
                    size=button_size,
                    padding=(1.0, 0.0),
                )
            finally:
                imgui.pop_style_color()

            if clicked:
                self._active_tab = index

    @staticmethod
    def _unavailable_input(
        ui: TemplateWidgets,
        slot: str,
        test_id: str,
        explanation: str,
        *,
        display_value: str = "Unavailable in OpenPower",
    ) -> None:
        imgui.begin_disabled(True)
        try:
            imgui.input_text(
                f"##{test_id}",
                display_value,
                test_id=test_id,
                layout_slot=ui.path(slot),
            )
        finally:
            imgui.end_disabled()
        if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
            imgui.set_tooltip(explanation)

    @staticmethod
    def _unavailable_combo(
        ui: TemplateWidgets,
        slot: str,
        test_id: str,
        explanation: str,
    ) -> None:
        ui.combo_at(slot, f"##{test_id}", 0, ("Unavailable",), test_id, enabled=False)
        if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
            imgui.set_tooltip(explanation)

    @staticmethod
    def _unavailable_toggle(
        ui: TemplateWidgets,
        slot: str,
        test_id: str,
        explanation: str,
    ) -> None:
        ui.hitbox(slot, test_id, enabled=False, tooltip=explanation)

        rect = ui.rect(slot)
        session = active_template_layout()
        if rect is None or session is None:
            return

        x = session.window_position[0] + rect.x - imgui.get_scroll_x()
        y = session.window_position[1] + rect.y - imgui.get_scroll_y()
        draw = imgui.get_window_draw_list()
        outline = imgui.get_color_u32(GAMETHEME.colors.text_dim)
        draw.add_rect((x, y), (x + rect.width, y + rect.height), outline)
        draw.add_line(
            (x + 1.0, y + 1.0), (x + rect.width - 1.0, y + rect.height - 1.0), outline
        )

    def _render_profile(
        self,
        ui: TemplateWidgets,
        profile_controls: Callable[[bool], None] | None = None,
        opening: bool = False,
    ) -> None:
        root = "Tab1/"
        ui.text(
            root + "lblName",
            "Player name",
            test_id="options.source.profile.player_name.label",
        )
        if self._source_tabs_only:
            changed, name = imgui.input_text(
                "##player_name",
                self._settings_content.options.player_name,
                test_id="options.source.profile.player_name",
                layout_slot=ui.path(root + "edtName"),
            )
            if changed:
                self._settings_content.update_options(player_name=name)
        else:
            self._unavailable_input(
                ui,
                root + "edtName",
                "options.source.profile.player_name",
                "Player names are available in module sessions.",
            )

        if profile_controls is not None:
            profile_controls(opening)
        else:
            self._unavailable_ai(ui, root)
        self._render_autosave(ui, root)

    @staticmethod
    def _unavailable_ai(ui: TemplateWidgets, root: str) -> None:
        ui.text(
            root + "lblAutosaveName1",
            "AI aggressiveness",
            test_id="options.source.profile.ai.label",
        )
        meter_slot = root + "frmAIAggressivenessMtr"
        ui.meter(meter_slot, 0.0, GAMETHEME.colors.text_dim, cursor=True)
        ui.text_at(
            meter_slot,
            "N/A",
            offset=(4.0, 0.0),
            max_width=38.0,
            tooltip="OpenPower advisor modes do not provide REFERENCE's numeric AI aggressiveness value.",
            test_id="options.source.profile.ai",
        )

    def _render_autosave(self, ui: TemplateWidgets, root: str) -> None:
        settings = self._settings_content.options
        ui.text(
            root + "lblAutosave",
            "Autosave",
            test_id="options.source.profile.autosave.label",
        )
        changed, enabled = ui.toggle(
            root + "togAutosave",
            settings.autosave_enabled,
            "options.source.profile.autosave",
            icon="",
            color=GAMETHEME.colors.accent,
        )
        if changed:
            self._settings_content.update_options(autosave_enabled=enabled)
            settings = self._settings_content.options
        if not settings.autosave_enabled:
            return
        ui.frame(root + "frmAutosave")
        ui.text(
            root + "frmAutosave/lblIncremental",
            "Incremental save",
            test_id="options.source.profile.incremental.label",
        )
        changed, incremental = ui.toggle(
            root + "frmAutosave/togIncremental",
            settings.autosave_incremental,
            "options.source.profile.incremental",
            icon="",
            color=GAMETHEME.colors.accent,
        )
        if changed:
            self._settings_content.update_options(autosave_incremental=incremental)
        ui.text(
            root + "frmAutosave/lblAutosaveEach",
            "Interval (minutes)",
            test_id="options.source.profile.interval.label",
        )
        changed, interval = imgui.input_int(
            "##autosave_interval",
            settings.autosave_interval_minutes,
            0,
            0,
            test_id="options.source.profile.interval",
            layout_slot=ui.path(root + "frmAutosave/edtAutosaveEach"),
        )
        if changed:
            self._settings_content.update_options(
                autosave_interval_minutes=max(1, interval)
            )
        ui.text(
            root + "frmAutosave/lblAutosaveName",
            "Save file name",
            test_id="options.source.profile.filename.label",
        )
        changed, name = imgui.input_text(
            "##autosave_name",
            settings.autosave_name,
            64,
            test_id="options.source.profile.filename",
            layout_slot=ui.path(root + "frmAutosave/edtAutosaveName"),
        )
        if changed:
            self._settings_content.update_options(autosave_name=name)
        validation_error = getattr(
            self._settings_content, "autosave_validation_error", ""
        )
        if validation_error:
            ui.text_at(
                root + "frmAutosave",
                "Invalid save name",
                offset=(170.0, 78.0),
                max_width=200.0,
                color=GAMETHEME.colors.error,
                tooltip=validation_error,
                test_id="options.source.profile.filename.error",
                font_size=9.0,
            )

    @staticmethod
    def _render_graphics(ui: TemplateWidgets) -> None:
        root = "Tab2/"
        rows = (
            ("lblResolution", "Resolution", "cboResolution"),
            ("lblQuality", "Color depth", "cboColorDepth"),
            ("lblResolution2", "Texture detail", "cboTextureDetail"),
            ("lblResolution3", "Geometric detail", "cboGeometricDetail"),
            ("lblResolution8", "Atlas detail", "cboZoomLevel"),
        )
        for label_slot, label, control_slot in rows:
            ui.text(
                root + label_slot,
                label,
                test_id=f"options.source.graphics.{control_slot}.label",
            )
            REFERENCEOptionsWindowContent._unavailable_combo(
                ui,
                root + control_slot,
                f"options.source.graphics.{control_slot}",
                "OpenPower does not expose this REFERENCE renderer setting.",
            )

        toggles = (
            ("lblResolution4", "Clouds", "togClouds"),
            ("lblResolution5", "Sun", "togSun"),
            ("lblResolution6", "Moon", "togMoon"),
            ("lblResolution7", "Day cycle", "togDayCycle"),
        )
        for label_slot, label, control_slot in toggles:
            ui.text(
                root + label_slot,
                label,
                test_id=f"options.source.graphics.{control_slot}.label",
            )
            REFERENCEOptionsWindowContent._unavailable_toggle(
                ui,
                root + control_slot,
                f"options.source.graphics.{control_slot}",
                "OpenPower has no matching persisted renderer visibility setting.",
            )

    def _render_sound(self, ui: TemplateWidgets) -> None:
        options = self._settings_content.options
        channels = (
            ("music", "Music volume", "lblMusic", "frmMusicVolume", "music_volume"),
            ("sound", "Sound volume", "lblSound", "frmSoundVolume", "sound_volume"),
        )
        for key, label, label_slot, meter_slot, attr in channels:
            ui.text(
                f"Tab3/{label_slot}",
                label,
                test_id=f"options.source.sound.{key}.label",
            )
            current = float(getattr(options, attr, 0.5))
            changed, updated = ui.meter_slider(
                f"Tab3/{meter_slot}",
                current,
                f"options.source.sound.{key}",
                GAMETHEME.colors.interaction_active,
                tooltip=f"{label}: {int(round(current * 100))}%",
            )
            if changed:
                self._settings_content.update_options(**{attr: round(updated, 3)})

    def _render_openpower(self, ui: TemplateWidgets, session) -> None:
        source_slot = "Tab1"
        rect = ui.rect(source_slot)
        if rect is None:
            self._settings_content.render()
            return

        previous_cursor = imgui.get_cursor_screen_pos()
        imgui.set_cursor_screen_pos(
            (
                session.window_position[0] + rect.x - imgui.get_scroll_x(),
                session.window_position[1] + rect.y - imgui.get_scroll_y(),
            )
        )
        opened = imgui.begin_child(
            f"##{self._test_id_prefix}_openpower_options",
            (rect.width, rect.height),
            False,
            test_id=f"{self._test_id_prefix}.options.openpower.content",
        )
        try:
            if opened:
                render_content = getattr(self._settings_content, "render_content", None)
                if callable(render_content):
                    render_content()
                else:
                    self._settings_content.render(max_height=rect.height)
        finally:
            imgui.end_child()
            imgui.set_cursor_screen_pos(previous_cursor)
