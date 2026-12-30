from contextlib import contextmanager
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

import pytest
from imgui_bundle import imgui as native_imgui
from test_template_widgets_coverage import install_imgui

from src.client.services.game_settings_service import GameSettingsService
from src.client.ui.components import reference_options_window_content as options_module
from src.client.ui.components.reference_options_window_content import (
    REFERENCEOptionsWindowContent,
)
from src.client.ui.components.settings_content import GameSettingsContent
from src.client.ui.core import template_widgets as widgets_module
from src.client.ui.core.template_widgets import TemplateWidgets

checks = TestCase()


class FakeWidgets:
    clicks = set()
    toggles = {}
    sliders = {}
    rects = {}
    calls = []

    def __init__(self, root):
        self.root = root

    def path(self, slot):
        return f"{self.root}/{slot}"

    def frame(self, slot):
        self.calls.append(("frame", self.root, slot))

    def button_at(self, slot, label, test_id, **kwargs):
        self.calls.append(("button_at", self.root, slot, label, test_id, kwargs))
        return test_id in self.clicks

    def text(self, slot, value, **kwargs):
        self.calls.append(("text", self.root, slot, value, kwargs))

    def text_at(self, slot, value, **kwargs):
        self.calls.append(("text_at", self.root, slot, value, kwargs))

    def meter(self, slot, value, color, **kwargs):
        self.calls.append(("meter", self.root, slot, value, color, kwargs))

    def meter_slider(self, slot, value, test_id, color, **kwargs):
        self.calls.append(
            ("meter_slider", self.root, slot, value, test_id, color, kwargs)
        )
        return self.sliders.get(test_id, (False, value))

    def toggle(self, slot, value, test_id, **kwargs):
        self.calls.append(("toggle", self.root, slot, value, test_id, kwargs))
        return self.toggles.get(test_id, (False, value))

    def combo_at(self, slot, label, index, items, test_id, **kwargs):
        self.calls.append(
            ("combo_at", self.root, slot, label, index, items, test_id, kwargs)
        )

    def hitbox(self, slot, test_id, **kwargs):
        self.calls.append(("hitbox", self.root, slot, test_id, kwargs))

    def rect(self, slot):
        self.calls.append(("rect", self.root, slot))
        return self.rects.get(slot)


class FakeSettingsContent:
    def __init__(self, *, autosave_enabled=True, validation_error=""):
        self.options = SimpleNamespace(
            player_name="",
            autosave_enabled=autosave_enabled,
            autosave_incremental=True,
            autosave_interval_minutes=10,
            autosave_name="autosave",
            music_volume=0.5,
            sound_volume=0.7,
        )
        self.autosave_validation_error = validation_error
        self.begin_session = Mock()
        self.discard = Mock()
        self.apply = Mock(return_value=True)
        self.render = Mock()
        self.render_content = Mock()
        self.updates = []

    def update_options(self, **changes):
        self.updates.append(changes)
        for name, value in changes.items():
            setattr(self.options, name, value)


class FakeSession:
    def __init__(self, *, tab_layout=True, button_rects=None):
        self.window_position = (100.0, 200.0)
        self.tab_layout = SimpleNamespace(
            tab_names=("Tab1", "Tab2", "Tab3"),
            button_offset_left=4.0,
            button_width=80.0,
            button_distance=2.0,
            button_height=18.0,
        )
        self.layout = SimpleNamespace(
            component=lambda _path: SimpleNamespace(tab_layout=self.tab_layout)
        )
        self.button_rects = button_rects or {
            0: SimpleNamespace(x=10, y=20, width=80, height=18),
            1: SimpleNamespace(x=92, y=20, width=80, height=18),
            2: SimpleNamespace(x=174, y=20, width=80, height=18),
            3: None,
        }
        self._tab_layout_result = object() if tab_layout else None
        self.apply_tab_page_runtime_geometry = Mock(
            return_value=self._tab_layout_result
        )
        self.rect_for = Mock(return_value=SimpleNamespace(x=5, y=6))
        self.tab_button_rect = Mock(
            side_effect=lambda _path, index: self.button_rects.get(index)
        )


def install(monkeypatch, *, session=None):
    imgui = Mock()
    imgui.Col_ = SimpleNamespace(button="button")
    imgui.HoveredFlags_ = SimpleNamespace(allow_when_disabled="allow_disabled")
    imgui.get_scroll_x.return_value = 2.0
    imgui.get_scroll_y.return_value = 3.0
    imgui.is_item_hovered.return_value = False
    imgui.get_cursor_screen_pos.return_value = (7.0, 8.0)
    imgui.get_frame_height_with_spacing.return_value = 20.0
    imgui.is_window_appearing.return_value = False
    imgui.begin_child.return_value = True
    imgui.button.return_value = False

    FakeWidgets.clicks = set()
    FakeWidgets.toggles = {}
    FakeWidgets.rects = {}
    FakeWidgets.calls = []
    monkeypatch.setattr(options_module, "imgui", imgui)
    monkeypatch.setattr(options_module, "TemplateWidgets", FakeWidgets)
    monkeypatch.setattr(options_module, "active_template_layout", lambda: session)

    @contextmanager
    def region(*_args, **_kwargs):
        yield

    monkeypatch.setattr(options_module, "semantic_region", region)
    return imgui


def test_session_lifecycle_forwards_optional_settings_callbacks():
    settings = FakeSettingsContent()
    content = REFERENCEOptionsWindowContent(settings, "menu")

    content.begin_session()
    content.discard()
    checks.assertIs(content.apply(), True)

    settings.apply = None
    checks.assertIs(content.apply(), None)


def test_render_falls_back_without_layout_or_tab_geometry(monkeypatch):
    settings = FakeSettingsContent()
    content = REFERENCEOptionsWindowContent(settings, "menu")
    for session, height in ((None, 120), (FakeSession(tab_layout=False), 90)):
        imgui = install(monkeypatch, session=session)
        # Native graphics routes to the real display/localization control group.
        imgui.button.side_effect = lambda _label, **kwargs: (
            kwargs["test_id"] == "menu.options.tab.graphics"
        )
        content.render(max_height=height)
        checks.assertEqual(
            [c.kwargs["test_id"] for c in imgui.button.call_args_list],
            [
                "menu.options.tab.profile",
                "menu.options.tab.graphics",
                "menu.options.tab.sound",
            ],
        )
        imgui.begin_child.assert_called_once_with(
            "##menu_native_options_graphics", (0.0, height - 20.0), False
        )
        if session is not None:
            session.apply_tab_page_runtime_geometry.assert_called_once_with(
                "Options_Window/frmInner/tabOptions"
            )
    checks.assertEqual(settings.render_content.call_count, 2)
    settings.render.assert_not_called()


def test_tab_buttons_use_existing_rectangles_and_synthesize_final_source_tab(
    monkeypatch,
):
    imgui = install(monkeypatch)
    session = FakeSession(
        button_rects={
            0: SimpleNamespace(x=20, y=30, width=80, height=18),
            1: None,
            2: SimpleNamespace(x=184, y=30, width=82, height=19),
            3: None,
        }
    )
    content = REFERENCEOptionsWindowContent(FakeSettingsContent(), "pause")

    content._render_tab_buttons(FakeWidgets("Options_Window/frmInner"), session)

    buttons = [call for call in FakeWidgets.calls if call[0] == "button_at"]
    checks.assertEqual(
        [button[4] for button in buttons],
        [
            "pause.options.tab.profile",
            "pause.options.tab.sound",
            "pause.options.tab.openpower",
        ],
    )
    checks.assertEqual(buttons[0][5]["offset"], (15, 24))
    checks.assertEqual(buttons[0][5]["size"], (80, 18))
    checks.assertEqual(buttons[-1][5]["offset"], (250.0, 0.0))
    checks.assertEqual(buttons[-1][5]["size"], (80.0, 18.0))
    checks.assertEqual(imgui.push_style_color.call_count, 3)
    checks.assertEqual(imgui.pop_style_color.call_count, 3)


def test_render_profile_updates_autosave_settings_and_reports_validation(monkeypatch):
    imgui = install(monkeypatch, session=FakeSession())
    settings = FakeSettingsContent(validation_error="Name contains invalid characters")
    content = REFERENCEOptionsWindowContent(settings, "pause")
    FakeWidgets.toggles = {
        "options.source.profile.autosave": (False, True),
        "options.source.profile.incremental": (True, False),
    }
    imgui.input_int.return_value = (True, 0)
    imgui.input_text.side_effect = lambda _label, current, *_args, **kwargs: (
        (False, current)
        if kwargs.get("test_id") == "options.source.profile.player_name"
        else (True, "bad/name")
    )
    imgui.is_item_hovered.return_value = True

    content.render(max_height=200)

    checks.assertEqual(
        settings.updates,
        [
            {"autosave_incremental": False},
            {"autosave_interval_minutes": 1},
            {"autosave_name": "bad/name"},
        ],
    )
    checks.assertEqual(
        imgui.set_tooltip.call_args.args[0],
        "Player names are available in module sessions.",
    )
    checks.assertTrue(
        any(
            call[0] == "text_at"
            and call[3] == "Invalid save name"
            and call[4]["test_id"] == "options.source.profile.filename.error"
            for call in FakeWidgets.calls
        )
    )
    checks.assertEqual(imgui.begin_disabled.call_count, 1)
    checks.assertEqual(imgui.end_disabled.call_count, 1)


def test_profile_autosave_toggle_can_turn_off_and_skip_nested_controls(monkeypatch):
    install(monkeypatch, session=FakeSession())
    settings = FakeSettingsContent()
    FakeWidgets.toggles = {"options.source.profile.autosave": (True, False)}
    content = REFERENCEOptionsWindowContent(settings, "pause")

    content.render()

    checks.assertEqual(settings.updates, [{"autosave_enabled": False}])
    checks.assertFalse(
        any(
            call[0] == "frame" and call[2] == "Tab1/frmAutosave"
            for call in FakeWidgets.calls
        )
    )


def test_graphics_and_sound_tabs_render_unsupported_controls(monkeypatch):
    imgui = install(monkeypatch, session=FakeSession())
    settings = FakeSettingsContent()
    content = REFERENCEOptionsWindowContent(settings, "pause")
    FakeWidgets.clicks = {"pause.options.tab.graphics"}

    content.render()

    checks.assertEqual(content._active_tab, 1)
    checks.assertEqual(
        len([call for call in FakeWidgets.calls if call[0] == "combo_at"]), 5
    )
    checks.assertEqual(
        len([call for call in FakeWidgets.calls if call[0] == "hitbox"]), 4
    )
    checks.assertEqual(imgui.is_item_hovered.call_count, 5)
    FakeWidgets.clicks = {"pause.options.tab.sound"}
    FakeWidgets.sliders = {"options.source.sound.music": (True, 0.35)}

    content.render()

    checks.assertEqual(content._active_tab, 2)
    checks.assertEqual(
        len([call for call in FakeWidgets.calls if call[0] == "meter_slider"]), 2
    )
    checks.assertEqual(settings.updates[-1], {"music_volume": 0.35})
    FakeWidgets.sliders = {}


def test_unavailable_controls_show_tooltips_and_crossed_toggle_when_layout_exists(
    monkeypatch,
):
    session = FakeSession()
    imgui = install(monkeypatch, session=session)
    imgui.is_item_hovered.return_value = True
    rect = SimpleNamespace(x=10, y=12, width=20, height=8)
    FakeWidgets.rects = {"togClouds": rect}
    ui = FakeWidgets("Tab2")

    REFERENCEOptionsWindowContent._unavailable_input(
        ui,
        "edtName",
        "player",
        "No profile setting.",
    )
    REFERENCEOptionsWindowContent._unavailable_combo(
        ui,
        "cboQuality",
        "quality",
        "No renderer setting.",
    )
    REFERENCEOptionsWindowContent._unavailable_toggle(
        ui,
        "togClouds",
        "clouds",
        "No visibility setting.",
    )

    checks.assertEqual(
        imgui.set_tooltip.call_args_list[0].args, ("No profile setting.",)
    )
    checks.assertEqual(
        imgui.set_tooltip.call_args_list[1].args, ("No renderer setting.",)
    )
    draw = imgui.get_window_draw_list.return_value
    draw.add_rect.assert_called_once_with(
        (108.0, 209.0), (128.0, 217.0), imgui.get_color_u32.return_value
    )
    draw.add_line.assert_called_once()


def test_unavailable_toggle_returns_without_drawing_when_rect_or_session_is_missing(
    monkeypatch,
):
    install(monkeypatch, session=None)
    ui = FakeWidgets("Tab2")

    REFERENCEOptionsWindowContent._unavailable_toggle(
        ui, "togClouds", "clouds", "Unavailable."
    )
    checks.assertEqual([call[0] for call in FakeWidgets.calls], ["hitbox", "rect"])

    session = FakeSession()
    install(monkeypatch, session=session)
    FakeWidgets.rects = {"togClouds": SimpleNamespace(x=1, y=1, width=10, height=10)}
    REFERENCEOptionsWindowContent._unavailable_toggle(
        ui, "togClouds", "clouds", "Unavailable."
    )
    options_module.imgui.get_window_draw_list.assert_called_once()


def test_openpower_tab_falls_back_to_render_content_or_height_limited_render(
    monkeypatch,
):
    session = FakeSession()
    imgui = install(monkeypatch, session=session)
    rect = SimpleNamespace(x=20, y=30, width=240, height=180)
    FakeWidgets.rects = {"Tab1": rect}
    settings = FakeSettingsContent()
    content = REFERENCEOptionsWindowContent(settings, "pause")
    FakeWidgets.clicks = {"pause.options.tab.openpower"}

    content.render()

    settings.render_content.assert_called_once_with()
    settings.render.assert_not_called()
    imgui.end_child.assert_called_once_with()
    imgui.set_cursor_screen_pos.assert_any_call((7.0, 8.0))
    checks.assertEqual(
        imgui.set_cursor_screen_pos.call_args_list[0].args[0], (118.0, 227.0)
    )

    settings.render_content = None
    settings.render.reset_mock()
    content.render()
    settings.render.assert_called_once_with(max_height=180)


def test_openpower_tab_handles_missing_rect_and_closed_child(monkeypatch):
    session = FakeSession()
    imgui = install(monkeypatch, session=session)
    settings = FakeSettingsContent()
    content = REFERENCEOptionsWindowContent(settings, "pause")
    FakeWidgets.clicks = {"pause.options.tab.openpower"}

    content.render()
    settings.render.assert_called_once_with()
    imgui.begin_child.assert_not_called()

    settings.render.reset_mock()
    FakeWidgets.rects = {"Tab1": SimpleNamespace(x=0, y=0, width=200, height=100)}
    imgui.begin_child.return_value = False
    content.render()
    settings.render.assert_not_called()
    imgui.end_child.assert_called_once_with()


@pytest.mark.parametrize("module_session", [False, True])
def test_native_profile_sound_and_apply_discard_use_same_settings_draft(
    monkeypatch, tmp_path, module_session
):
    path = tmp_path / "settings.json"
    catalog = SimpleNamespace(list_screens=lambda: ())
    service = GameSettingsService.from_path(path, display_catalog=catalog)
    content = GameSettingsContent(service, None, staged=True)
    editor = REFERENCEOptionsWindowContent(
        content, "settings", source_tabs_only=module_session
    )
    imgui = install(monkeypatch)
    imgui.is_window_appearing.return_value = True
    imgui.checkbox.side_effect = lambda _label, value, **_kw: (True, not value)
    imgui.input_text.side_effect = lambda label, value, *_args, **_kw: (
        True,
        "Олена" if label == "Player name" else "ProfileSave",
    )
    imgui.input_int.return_value = (True, 7)
    controls = Mock() if module_session else None

    editor.render(profile_controls=controls)

    checks.assertEqual(content.options.player_name, "Олена" if module_session else "")
    checks.assertTrue(content.options.autosave_enabled)
    checks.assertEqual(content.options.autosave_name, "ProfileSave")
    checks.assertEqual(content.options.autosave_interval_minutes, 7)
    checks.assertFalse(service.settings.autosave_enabled)
    if module_session:
        controls.assert_called_once_with(True)

    imgui.is_window_appearing.return_value = False
    imgui.button.side_effect = lambda _label, **kwargs: (
        kwargs["test_id"] == "settings.options.tab.sound"
    )
    imgui.slider_float.side_effect = lambda label, value, *_args, **_kw: (
        True,
        30.0 if label == "Music volume" else 80.0,
    )
    editor.render(profile_controls=controls)

    checks.assertEqual(content.options.music_volume, 0.3)
    checks.assertEqual(content.options.sound_volume, 0.8)
    if module_session:
        controls.assert_called_once_with(True)
    editor.discard()
    checks.assertEqual(content.options, service.settings)

    # Apply real changes and verify they persisted across an independent reload.
    editor._active_tab = 0
    imgui.button.return_value = False
    imgui.button.side_effect = None
    editor.render(profile_controls=controls)
    checks.assertIs(editor.apply(), True)
    saved = GameSettingsService.from_path(path, display_catalog=catalog).settings
    checks.assertTrue(saved.autosave_enabled)
    checks.assertEqual(saved.autosave_name, "ProfileSave")
    checks.assertEqual(saved.player_name, "Олена" if module_session else "")
    imgui.button.side_effect = lambda _label, **kwargs: (
        kwargs["test_id"] == "settings.options.tab.sound"
    )
    editor.render(profile_controls=controls)
    checks.assertIs(editor.apply(), True)
    saved = GameSettingsService.from_path(path, display_catalog=catalog).settings
    checks.assertEqual(saved.music_volume, 0.3)
    checks.assertEqual(saved.sound_volume, 0.8)


def test_invalid_native_autosave_name_blocks_apply_and_returns_to_profile(
    monkeypatch, tmp_path
):
    service = GameSettingsService.from_path(
        tmp_path / "settings.json",
        display_catalog=SimpleNamespace(list_screens=lambda: ()),
    )
    content = GameSettingsContent(service, None, staged=True)
    editor = REFERENCEOptionsWindowContent(content, "settings")
    imgui = install(monkeypatch)
    imgui.checkbox.side_effect = lambda _label, value, **_kw: (False, value)
    imgui.input_text.side_effect = lambda _label, value, *_args, **_kw: (False, value)
    imgui.input_int.return_value = (False, 15)
    content.update_options(autosave_enabled=True, autosave_name="../invalid")
    editor._active_tab = 2
    checks.assertIs(editor.apply(), False)
    checks.assertEqual(editor._active_tab, 0)

    editor.render()

    checks.assertFalse(service.settings.autosave_enabled)
    imgui.text_wrapped.assert_called_once_with(
        content.autosave_validation_error,
        test_id="options.source.profile.filename.error",
    )


def test_native_slot_flow_keeps_module_meter_interactive_only_inside_fallback(
    monkeypatch,
):
    native = install_imgui(monkeypatch)
    slider = Mock(return_value=(True, 0.75))
    monkeypatch.setattr(widgets_module.UIPrimitives, "slider_float", slider)
    ui = TemplateWidgets("Options_Window")
    color = (1, 1, 1, 1)

    with widgets_module.native_slot_flow():
        checks.assertEqual(ui.meter_slider("ai", 0.5, "ai", color), (True, 0.75))
        checks.assertEqual(
            ui.meter_slider("ai", 0.5, "ai", color, enabled=False), (False, 0.5)
        )

    checks.assertEqual(ui.meter_slider("ai", 0.5, "ai", color), (False, 0.5))
    checks.assertEqual(slider.call_count, 2)
    native.begin_disabled.assert_any_call(True)
    native.end_disabled.assert_called()


def test_native_options_draws_all_pages_without_legacy_assets(tmp_path):
    # This uses the real ImGui bindings and draw lists, not a window or GPU.
    previous = native_imgui.get_current_context()
    context = native_imgui.create_context()
    try:
        io = native_imgui.get_io()
        io.display_size = (800.0, 600.0)
        io.delta_time = 1 / 60
        io.backend_flags |= native_imgui.BackendFlags_.renderer_has_textures
        io.set_ini_filename(None)
        service = GameSettingsService.from_path(
            tmp_path / "settings.json",
            display_catalog=SimpleNamespace(list_screens=lambda: ()),
        )
        draft = GameSettingsContent(service, None, staged=True)
        draft.update_options(autosave_enabled=True)
        checks.assertIs(draft.apply(), True)
        editor = REFERENCEOptionsWindowContent(draft, "probe", source_tabs_only=True)
        openings: list[bool] = []

        def profile(opening: bool) -> None:
            openings.append(opening)
            ui = TemplateWidgets("Options_Window/frmInner/tabOptions/Tab1")
            ui.text("lblAI", "AI aggressiveness")
            ui.meter_slider("frmAI", 0.5, "probe.ai", (1.0, 1.0, 1.0, 1.0))

        for tab in (0, 0, 1, 1, 2, 2):
            native_imgui.new_frame()
            native_imgui.set_next_window_pos((100.0, 100.0))
            native_imgui.set_next_window_size((462.0, 329.0))
            native_imgui.begin("SETTINGS")
            editor._active_tab = tab
            editor.render(profile_controls=profile)
            # Match SP2's SDK footer: the buttons flow vertically without slots.
            controls = TemplateWidgets("Options_Window/frmInner")
            controls.button("btnConfirm", "APPLY", "settings.apply")
            controls.button("btnCancel", "CANCEL", "settings.cancel")
            checks.assertLessEqual(
                native_imgui.get_item_rect_max().y,
                native_imgui.get_window_pos().y + native_imgui.get_window_size().y,
            )
            native_imgui.end()
            native_imgui.render()
            checks.assertGreater(native_imgui.get_draw_data().total_vtx_count, 0)
        checks.assertEqual(openings, [True, False])
    finally:
        native_imgui.destroy_context(context)
        if previous is not None:
            native_imgui.set_current_context(previous)
