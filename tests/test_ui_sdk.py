from __future__ import annotations

import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

import pytest
from _synthetic_layouts import component_dict, configured_synthetic_layouts, window_dict
from imgui_bundle import imgui

from src.client.client_state import ClientGameStateView, ClientPresentationState
from src.client.services.imgui_service import ImGuiService
from src.client.services.navigation_service import NavigationService
from src.client.ui.components.hud.panel_manager import PanelManager
from src.client.ui.core import sdk_controls
from src.client.ui.core.containers import WindowManager
from src.client.ui.core.panel_context import PanelRenderContext
from src.client.ui.layouts.template_layout import (
    active_template_layout,
    get_template_layout,
)
from src.client.ui.module_ui import HostedPanel, InstrumentedWidgets, ModuleUI
from src.client.views.module_view import ModuleView
from src.core.module_paths import module_paths
from src.modding.client_extensions import load_client_presentation
from src.shared.config import GameConfig
from src.shared.mods import discover_mods
from src.shared.state import GameState
from src.shared.ui_sdk import (
    UI_PLAN,
    Frame,
    Navigation,
    PanelContribution,
    PresentationPreferences,
    Resources,
    Snapshot,
    UIExtension,
    UIFeature,
    UIPlan,
)


def test_headless_import():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
import src.shared.mod_api
import src.shared.ui_sdk
import src.shared.headless
import src.engine.mod_manager
assert not {"arcade", "imgui_bundle", "src.client"} & sys.modules.keys()
""",
        ],
        check=True,
    )


def test_invalid_plans(tmp_path):
    resources = Resources(tmp_path)
    with pytest.raises(ValueError, match="outside module"):
        resources.resolve("../other")
    feature = UIFeature("demo")
    missing = UIFeature("nav", navigation=(Navigation("Open", "missing"),))
    for extension, error in (
        (UIExtension(lambda _: (feature, feature)), "Duplicate feature"),
        (UIExtension(lambda _: (missing,)), "Unknown panel"),
        (UIExtension(lambda _: (), api_version=2), "unsupported UI API"),
    ):
        with pytest.raises(ValueError, match=error):
            UIPlan((("test", resources, extension),)).compose()


SAMPLE_PRESENTATION = """
from src.shared.mod_api import ClientPresentationContribution
from src.shared.ui_sdk import PanelContribution, UIExtension, UIFeature

class Example:
    def render(self, state, context):
        with context.ui.window(__name__, x=10, y=10, w=200, h=120) as opened:
            context.ui.text(str(len(state.tables)))
            self.rendered = True
            return opened

def build(resources):
    name = resources.resolve("title").read_text()
    return (UIFeature(name, (PanelContribution(name, Example, name, default_visible=True),)),)

def contribute_client_presentation():
    return ClientPresentationContribution(1, {}, UIExtension(build))
"""


def test_trimmed_dock_reserves_only_the_visible_width(tmp_path):
    windows = {
        "Demo_Dock": window_dict(
            520,
            96,
            [
                component_dict("Demo_Dock", "Demo_Dock", rect=(0, 0, 520, 96)),
                component_dict(
                    "Demo_Dock/btnFlag",
                    "btnFlag",
                    parent="Demo_Dock",
                    kind="button",
                    rect=(140, 24, 64, 40),
                ),
            ],
        )
    }
    context = imgui.create_context()
    try:
        with configured_synthetic_layouts(tmp_path / "layouts", windows=windows):
            io = imgui.get_io()
            io.display_size = imgui.ImVec2(1280, 720)
            io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
            io.set_ini_filename(str(tmp_path / "dock.ini"))
            widgets = InstrumentedWidgets()
            layout = get_template_layout("Demo_Dock")
            flag = layout.component("btnFlag")
            if flag is None:
                raise AssertionError("Missing flag anchor")
            expected = layout.width - flag.local_rect.x + 12
            imgui.new_frame()
            with widgets.dock(
                "Demo_Dock", "trimmed", content_origin=("btnFlag", 12, 10)
            ):
                session = active_template_layout()
                if session is None or session.rect_for(flag).x != 12:
                    raise AssertionError("Flag did not move with the dock")
                if (
                    session.rect_for(flag).y != 10
                    or imgui.get_window_height()
                    != layout.height - flag.local_rect.y + 10
                ):
                    raise AssertionError("Unused top band retained")
                if (
                    imgui.get_window_width() != expected
                    or widgets.bottom_width != expected
                ):
                    raise AssertionError("Invisible dock area retained")
            with widgets.dock("Demo_Dock", "original"):
                session = active_template_layout()
                if session is None or session.rect_for(flag).x != flag.local_rect.x:
                    raise AssertionError("Dock changed the shared template")
            imgui.render()
    finally:
        imgui.destroy_context(context)


def test_layout_directory_is_single_owner_in_ui_plan(tmp_path):
    first = UIFeature("a", layout_directory=lambda _root: tmp_path / "a")
    second = UIFeature("b", layout_directory=lambda _root: tmp_path / "b")
    features = UIPlan(
        (("mod", Resources(tmp_path), UIExtension(lambda _: (first,))),)
    ).compose()
    if features[0].layout_directory is None:
        raise AssertionError("Missing layout_directory provider")
    if features[0].layout_directory(tmp_path) != tmp_path / "a":
        raise AssertionError("Unexpected layout directory path")
    with pytest.raises(ValueError, match="Duplicate layout directory"):
        UIPlan(
            (("mod", Resources(tmp_path), UIExtension(lambda _: (first, second))),)
        ).compose()


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5])
def test_table_body_owns_separator_clicks(monkeypatch, tmp_path, scale):
    context = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(800, 600)
        io.display_framebuffer_scale = imgui.ImVec2(scale, scale)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        io.set_ini_filename(str(tmp_path / "table.ini"))
        render_row = sdk_controls._table_row
        geometry = {}

        def measure(row, key):
            result = render_row(row, key)
            table = imgui.internal.get_current_table()
            cell = imgui.internal.table_get_cell_bg_rect(table, 0)
            geometry.update(
                edge=cell.max.x,
                y=cell.get_center().y,
                header=table.outer_rect.min.y + imgui.get_text_line_height() / 2,
            )
            return result

        monkeypatch.setattr(sdk_controls, "_table_row", measure)

        def draw():
            imgui.new_frame()
            imgui.set_next_window_size(imgui.ImVec2(400, 180))
            imgui.begin("Orders")
            selected = sdk_controls.table(
                "orders", ("Item", "Count"), (("A", "1"),), height=100
            )
            imgui.end()
            imgui.render()
            return selected

        for _ in range(4):
            draw()
        edge = geometry["edge"]
        io.add_mouse_pos_event(edge, geometry["y"])
        draw()
        io.add_mouse_button_event(0, True)
        draw()
        io.add_mouse_button_event(0, False)
        if draw() != 0:
            pytest.fail("A body separator intercepted the row click")

        io.add_mouse_pos_event(edge, geometry["header"])
        draw()
        io.add_mouse_button_event(0, True)
        draw()
        io.add_mouse_pos_event(edge + 30, geometry["header"])
        draw()
        io.add_mouse_button_event(0, False)
        if draw() is not None:
            pytest.fail("Resizing the header selected a row")
        draw()
        if geometry["edge"] <= edge:
            pytest.fail("Dragging the header did not enlarge the column")
    finally:
        imgui.destroy_context(context)


@pytest.mark.parametrize("isolate", [False, True])
def test_scripted_input_between_frames(tmp_path, monkeypatch, isolate):
    monkeypatch.setenv("OPENPOWER_UI_ARTIFACTS", str(tmp_path))
    monkeypatch.setenv("OPENPOWER_TEST_ISOLATE_INPUT", "1" if isolate else "0")
    monkeypatch.setattr("src.client.services.imgui_service.OpenGL3Backend", Mock)
    window = Mock(height=687, get_size=lambda: (1123, 687), get_pixel_ratio=lambda: 1.5)
    service = ImGuiService(window)
    try:
        io = service.io
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
        target = (240, 160)

        def press(_size):
            io.add_mouse_pos_event(*target)
            io.add_mouse_button_event(0, True)

        def release(_size):
            io.add_mouse_button_event(0, False)

        def shortcut(_size):
            io.add_key_event(imgui.Key.b, True)

        bridge = service._ui_bridge
        monkeypatch.setattr(bridge, "before_frame", press)
        service.new_frame()
        if not imgui.is_mouse_clicked(0):
            pytest.fail("Scripted press was lost")
        service.render()

        # Desktop events can arrive between individual bridge frames.
        service.on_mouse_motion(10, 20, 1, 1)
        monkeypatch.setattr(bridge, "before_frame", release)
        service.new_frame()
        if not imgui.is_mouse_released(0) or (tuple(io.mouse_pos) == target) != isolate:
            pytest.fail("Unexpected mouse release position")
        service.render()

        io.add_key_event(imgui.Key.mod_ctrl, True)
        monkeypatch.setattr(bridge, "before_frame", shortcut)
        service.new_frame()
        if not imgui.is_key_pressed(imgui.Key.b, False) or io.key_ctrl == isolate:
            pytest.fail("Unexpected shortcut modifier state")
        service.render()
    finally:
        service.shutdown()


class UIHostTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_independent_view_and_extension(self):
        tmp_path = self.root
        monkeypatch = pytest.MonkeyPatch()
        self.addCleanup(monkeypatch.undo)
        root = tmp_path / "external" / "modules"
        for name, deps in (("ui_sample", "[]"), ("ui_extra", '["ui_sample"]')):
            module = root / name
            module.mkdir(parents=True)
            (module / "mod.toml").write_text(f'id = "{name}"\ndependencies = {deps}')
            (module / "title").write_text(name)
            (module / "client_presentation.py").write_text(SAMPLE_PRESENTATION)
        config = GameConfig(tmp_path, module_dirs=[root], requested_mods=["ui_extra"])
        monkeypatch.setattr(sys, "path", list(sys.path))
        before = {key for key in sys.modules if key.startswith("modules.base")}
        paths = sys.path.copy()
        presentation = load_client_presentation(config)
        self.assertEqual(sys.path, paths)
        view = ClientGameStateView(GameState(), presentation, ClientPresentationState())
        session = Mock(ui_plan=presentation[UI_PLAN], get_state_snapshot=lambda: view)
        shown: list[ModuleView] = []
        window = Mock(imgui=imgui, show_view=shown.append)
        monkeypatch.setattr("arcade.get_window", lambda: window)
        monkeypatch.setattr(ModuleView, "clear", lambda self: None)
        nav = NavigationService(window)
        ctx = imgui.create_context()
        try:
            io = imgui.get_io()
            io.display_size = imgui.ImVec2(800, 600)
            io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
            io.set_ini_filename(str(tmp_path / "test.ini"))
            nav.show_game_view(session, config, "demo")
            game = shown[-1]
            self.assertIsInstance(game, ModuleView)
            game.on_draw()
            game.on_draw()
            entries = game.ui.manager.get_entries()
            self.assertEqual([entry.id for entry in entries], ["ui_sample", "ui_extra"])
            for entry in entries:
                if not isinstance(entry.instance, HostedPanel):
                    self.fail("SDK panel was not bound to the manager")
                self.assertTrue(
                    getattr(entry.instance.panel, "rendered", False) is True
                )
            self.assertGreater(imgui.get_draw_data().total_vtx_count, 0)
            WindowManager.request_close("modules.ui_sample.client_presentation")
            nav.show_game_view(session, config, "demo")
            self.assertEqual(WindowManager.visible_frame_placements(), ())
            other = shown[-1]
            other.on_draw()
            self.assertTrue(other.ui.manager.is_visible("ui_sample"))
            first = entries[0].instance
            second = other.ui.manager.get_entries()[0].instance
            if not isinstance(first, HostedPanel) or not isinstance(
                second, HostedPanel
            ):
                self.fail("Expected two hosted panels")
            self.assertIsNot(second.panel, first.panel)
            self.assertEqual(
                before, {key for key in sys.modules if key.startswith("modules.base")}
            )
        finally:
            imgui.destroy_context(ctx)
            for key in list(sys.modules):
                if key.startswith(("modules.ui_sample", "modules.ui_extra")):
                    del sys.modules[key]

    def test_additive_surfaces_share_navigation_and_context(self):
        tmp_path = self.root
        button = Mock(return_value=True)
        widgets = Mock(
            small_button=button, window=lambda *args, **kwargs: nullcontext(True)
        )
        hud, overlay, render = Mock(), Mock(), Mock()
        frames: list[Frame] = []

        def record_context(_state: Snapshot, frame: Frame) -> None:
            frames.append(frame)

        panel = Mock(render=render)
        feature = UIFeature(
            "demo",
            panels=(PanelContribution("demo.panel", lambda: panel, "Demo"),),
            navigation=(Navigation("Inspect", "demo.panel"),),
            hud=hud,
            context_actions=record_context,
            map_overlay=overlay,
        )
        plan = UIPlan(
            (("demo", Resources(tmp_path), UIExtension(lambda _: (feature,))),)
        )
        manager = PanelManager()
        host = ModuleUI(plan, manager, Mock(), widgets)
        host.preferences = PresentationPreferences("uk", "de", True)
        context = PanelRenderContext("demo", True)
        state = GameState()
        host.render(state, context)
        manager.render_all(state, context)
        overlay.assert_called_once()
        hud.assert_called_once()
        self.assertEqual(hud.call_args.args[1].preferences, host.preferences)
        self.assertEqual(frames, [])
        render.assert_called_once()
        button.assert_called_once_with("Inspect")
        host.render_context(state, "other", False, 42)
        self.assertEqual(len(frames), 1)
        frame = frames[0]
        self.assertEqual(frame.preferences, host.preferences)
        self.assertEqual(
            (frame.target_tag, frame.is_own_country, frame.selected_region_id),
            (
                "other",
                False,
                42,
            ),
        )
        with pytest.raises(ValueError, match="already registered"):
            ModuleUI(plan, manager, Mock(), widgets)

    def test_registration_failure_is_atomic_and_shortcuts_are_host_scoped(self):
        first = PanelContribution("one", Mock, "First", hotkey="B")
        second = PanelContribution("two", Mock(return_value=object()), "Invalid")
        feature = UIFeature("demo", (first, second))
        plan = UIPlan(
            (("demo", Resources(self.root), UIExtension(lambda _: (feature,))),)
        )
        manager = PanelManager()
        with self.assertRaisesRegex(ValueError, "Unavailable shortcut"):
            ModuleUI(plan, manager, Mock(), reserved_keys=("b",))
        with self.assertRaisesRegex(TypeError, "renderable"):
            ModuleUI(plan, manager, Mock())
        self.assertEqual(manager.get_entries(), [])

    def test_failed_lookup_restores_import_roots(self):
        root = self.root / "modules"
        folder = root / "sdk_failure"
        folder.mkdir(parents=True)
        (folder / "mod.toml").write_text('id="sdk_failure"')
        original = list(sys.path)
        with (
            self.assertRaisesRegex(RuntimeError, "load failure"),
            module_paths(tuple(discover_mods(root).values())),
        ):
            self.assertIn(str(self.root), sys.path)
            raise RuntimeError("load failure")
        self.assertEqual(sys.path, original)

    def test_map_route_and_minimap_viewport_contract(self):
        from src.client.controllers.camera_controller import CameraController
        from src.client.views.module_view import (
            _ModuleMiniMapViewport,
            _to_route_overlay,
        )
        from src.shared.ui_sdk import MapAssets, MapPresentation, MapRoute

        route = MapRoute(
            unit_id="42",
            owner="184",
            affiliation="own",
            action_label="Move",
            status_label="In transit",
            waypoints=((-77.0, 38.9), (-74.0, 40.7)),
        )
        overlay = _to_route_overlay(route)
        self.assertEqual(overlay.unit_id, "42")
        self.assertAlmostEqual(overlay.waypoints[0].longitude, -77.0)
        self.assertAlmostEqual(overlay.waypoints[0].latitude, 38.9)
        self.assertAlmostEqual(overlay.waypoints[1].longitude, -74.0)
        self.assertAlmostEqual(overlay.waypoints[1].latitude, 40.7)

        with self.assertRaisesRegex(ValueError, "affiliation"):
            MapRoute(
                "1", "1", "invalid", "Move", "In transit", ((0.0, 0.0), (1.0, 1.0))
            )
        with self.assertRaisesRegex(ValueError, "at least two"):
            MapRoute("1", "1", "own", "Move", "In transit", ((0.0, 0.0),))

        # MapPresentation rejects unit_routes without unit_groups.
        with self.assertRaisesRegex(TypeError, "Unit routes"):
            MapPresentation(
                assets=lambda root: MapAssets(
                    root / "r.png", root / "t.png", root / "m.json"
                ),
                region_colors=lambda _state: {},
                unit_routes=lambda _state, _ids: (),
            )

        camera = CameraController()
        focused: list[str] = []

        def focus_country(_state: Snapshot, tag: str) -> tuple[float, float] | None:
            focused.append(tag)
            return (0.25, 0.25) if tag == "184" else None

        viewport = _ModuleMiniMapViewport(
            camera,
            Mock(),
            lambda: GameState(),
            focus_country,
        )
        viewport.focus_on_map_fraction(0.25, 0.25)
        cx, cy = viewport.map_center_fraction()
        self.assertAlmostEqual(cx, 0.25, places=6)
        self.assertAlmostEqual(cy, 0.25, places=6)

        viewport.set_zoom_fraction(0.75)
        self.assertAlmostEqual(viewport.zoom_fraction(), 0.75, places=6)

        viewport.focus_on_country("184")
        self.assertEqual(focused, ["184"])
        self.assertTrue(viewport.show_all_units)
