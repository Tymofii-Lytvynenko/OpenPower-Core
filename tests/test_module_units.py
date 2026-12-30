from types import SimpleNamespace
from unittest.mock import Mock

import arcade
import polars as pl

from src.client.controllers.camera_controller import CameraController
from src.client.renderers import unit_renderer
from src.client.renderers.unit_batch_renderer import UnitBatchRenderer
from src.client.renderers.unit_flag_atlas import UnitFlagAtlas
from src.client.ui.core import sdk_controls
from src.client.ui.core.panel_context import PanelRenderContext
from src.client.ui.module_ui import ModuleUI
from src.client.views.module_view import ModuleView
from src.shared.ui_sdk import SurfaceDrop, UnitDrop


def check(condition):
    if not condition:
        raise AssertionError("module unit check failed")


def test_nested_map_menu_closes_after_selection(monkeypatch):
    controls = Mock()
    monkeypatch.setattr(sdk_controls, "_controls", controls)
    items = (("a", "A"), ("b", "B"))
    controls.begin_menu.return_value = False
    check(sdk_controls.submenu("Modes", items, test_id="menu") is None)
    controls.end_menu.assert_not_called()
    controls.begin_menu.return_value = True
    controls.menu_item.side_effect = [(False, True), (True, True)]
    check(sdk_controls.submenu("Modes", items, test_id="menu", selected="a") == "b")
    controls.menu_item.assert_any_call("A", "", True, True, test_id="a")
    controls.end_menu.assert_called_once()


def test_menu_branch_only_returns_leaf_keys_and_balances_both_scopes(monkeypatch):
    controls = Mock()
    monkeypatch.setattr(sdk_controls, "_controls", controls)
    controls.begin_menu.side_effect = [True, False, True, True]
    controls.menu_item.return_value = (True, True)
    items = (("group", "Group"), ("empty", "Empty"))
    children = {"group": (("leaf", "Leaf"),), "empty": ()}
    check(sdk_controls.submenu("Modes", items, test_id="m", children=children) is None)
    controls.menu_item.assert_not_called()
    controls.end_menu.assert_called_once()
    choice = sdk_controls.submenu(
        "Modes", items, test_id="m", selected="leaf", children=children
    )
    check(choice == "leaf")
    controls.menu_item.assert_called_once_with("Leaf", "", True, True, test_id="leaf")
    check(controls.end_menu.call_count == 3)


def view_with_unit():
    view = ModuleView.__new__(ModuleView)
    view.renderer = Mock()
    view.renderer.get_geo_at_screen_pos.return_value = None
    view.renderer.get_region_id_at_screen_pos.return_value = 42
    view.unit_renderer = Mock()
    view.unit_renderer.get_unit_at.return_value = SimpleNamespace(unit_id="g1")
    view.ui = SimpleNamespace(
        selected_unit_id=None,
        selected_unit_ids=frozenset(),
        context_actions=(object(),),
    )
    view.context = PanelRenderContext("1", True)
    view.camera = Mock()
    view._unit_snapshot = None
    view._unit_state = None
    return view


def gesture_view():
    view = view_with_unit()
    view._drag_owner = "1"
    view.open_context = False
    view.ui.unit_drop = None
    units = [
        SimpleNamespace(unit_id=key, owner=owner, screen_x=x, screen_y=30)
        for key, owner, x in (
            ("a", "1", 15),
            ("b", "1", 19),
            ("c", "2", 20),
            ("d", "1", 25),
        )
    ]
    view.unit_renderer.billboards = units
    view.unit_renderer.get_unit_at.return_value = None
    view.unit_renderer.get_unit.side_effect = lambda key: next(
        (unit for unit in units if unit.unit_id == key), None
    )
    return view


def test_box_uses_player_centers_and_original_selection_in_both_directions():
    view = gesture_view()
    left = arcade.MOUSE_BUTTON_LEFT
    view.ui.selected_unit_ids = frozenset(("a", "d"))
    view.ui.selected_unit_id = "d"
    for mod, expected in (
        (arcade.key.MOD_CTRL, {"b", "d"}),
        (arcade.key.MOD_SHIFT, {"a", "b", "d"}),
        (0, {"a", "b"}),
    ):
        view.on_game_mouse_press(25, 40, left, mod)
        for x in (12, 10):
            view.on_game_mouse_drag(x, 20, -2, 0, left, mod)
            check(view._unit_drag.selection == expected)
        view.on_game_mouse_release(10, 20, left, mod)
        check(view.ui.selected_unit_ids == expected)
    check(view.ui.selected_unit_id == "a" and view.ui.unit_drop is None)
    view.camera.drag.assert_not_called()
    view.renderer.get_region_id_at_screen_pos.assert_not_called()


def test_alt_box_focuses_the_picked_center_without_selecting_or_dropping_units():
    view = gesture_view()
    view.renderer.camera = view.camera = CameraController()
    view.renderer.window.get_size.return_value = (1280, 720)
    view.renderer.projection_mode = "globe"
    view.renderer.width, view.renderer.height = 1000, 500
    view.renderer.globe_radius = 1.0
    view.renderer.get_pixel_at_screen_pos.return_value = (600, 200)
    view.ui.selected_unit_ids = frozenset(("b",))
    view.ui.selected_unit_id = "b"
    view.unit_renderer.get_unit_at.return_value = view.unit_renderer.billboards[0]
    left, alt = arcade.MOUSE_BUTTON_LEFT, arcade.key.MOD_ALT
    view.on_game_mouse_press(750, 470, left, alt)
    view.on_game_mouse_drag(530, 250, -220, -220, left, alt)
    check(view._unit_drag.rectangle == (750, 470, 530, 250))
    check(view._unit_drag.preview is None and view._unit_drag.selected_id == "b")
    before = view.camera.distance
    view.on_game_mouse_release(530, 250, left, 0)
    view.renderer.get_pixel_at_screen_pos.assert_called_once_with(640, 360)
    check(view.camera.min_distance < view.camera.distance < before)
    check(view.ui.selected_unit_ids == {"b"} and view.ui.unit_drop is None)
    view.renderer.get_region_id_at_screen_pos.assert_not_called()
    position = view.camera.yaw, view.camera.pitch, view.camera.distance
    view.renderer.get_pixel_at_screen_pos.return_value = None
    view.on_game_mouse_press(10, 20, left, alt)
    view.on_game_mouse_drag(90, 80, 80, 60, left, alt)
    view.on_game_mouse_release(90, 80, left, alt)
    check((view.camera.yaw, view.camera.pitch, view.camera.distance) == position)


def test_unit_drop_preserves_selected_groups_but_never_sends_on_cancel_or_stale_source():
    view = gesture_view()
    left, right = arcade.MOUSE_BUTTON_LEFT, arcade.MOUSE_BUTTON_RIGHT
    view.ui.selected_unit_ids = frozenset(("a", "b"))
    view.ui.selected_unit_id = "b"
    view.unit_renderer.get_unit_at.return_value = view.unit_renderer.billboards[0]

    def begin():
        view.on_game_mouse_press(15, 30, left, 0)
        view.on_game_mouse_drag(50, 60, 35, 30, left, 0)
        check(view._unit_drag.preview.unit_id == "a" and view.ui.unit_drop is None)

    begin()
    view.on_game_mouse_press(50, 60, right, 0)
    view.on_game_mouse_release(50, 60, right, 0)
    view.on_game_mouse_release(50, 60, left, 0)
    check(not view.open_context and view.ui.selected_unit_id == "b")
    begin()
    view.on_deactivate()
    view.on_game_mouse_release(50, 60, left, 0)
    begin()
    view.renderer.get_region_id_at_screen_pos.return_value = 0
    view.on_game_mouse_release(50, 60, left, 0)
    begin()
    view.renderer.get_region_id_at_screen_pos.return_value = 42
    view.on_game_mouse_release(50, 60, left, 0)
    check(view.ui.unit_drop == UnitDrop(frozenset(("a", "b")), 42))
    view.ui.unit_drop = None
    begin()
    view.unit_renderer.billboards.pop(0)
    view.on_game_mouse_release(50, 60, left, 0)
    check(view.ui.unit_drop is None)


def test_right_pan_does_not_open_menu_even_if_it_returns_to_the_origin():
    view = gesture_view()
    right = arcade.MOUSE_BUTTON_RIGHT
    view.on_game_mouse_press(10, 20, right, 0)
    view.on_game_mouse_drag(16, 20, 6, 0, right, 0)
    view.on_game_mouse_release(10, 20, right, 0)
    view.camera.drag.assert_called_once_with(6, 0)
    check(not view.open_context)
    view.on_game_mouse_press(10, 20, right, 0)
    check(not view.open_context)
    view.on_game_mouse_release(12, 21, right, 0)
    check(view.open_context and view.pointer == (10, 20))


def test_battle_activation_requires_matching_plain_click_without_a_flag():
    view = view_with_unit()
    view.battle_renderer = Mock()
    view.window = SimpleNamespace(height=720)
    view.ui.clear_unit_selection = Mock()
    view.ui.activated_battle_id = None
    view.battle_renderer.battle_at.return_value = "7"
    left = arcade.MOUSE_BUTTON_LEFT
    view.on_game_mouse_press(10, 20, left, 0)
    view.on_game_mouse_release(10, 20, left, 0)
    check(view.ui.selected_unit_id == "g1")
    view.battle_renderer.battle_at.assert_not_called()
    view.unit_renderer.get_unit_at.return_value = None
    for modifier, hit, dx in (
        (arcade.key.MOD_CTRL, "7", 0),
        (arcade.key.MOD_SHIFT, "7", 0),
        (0, "7", 6),
        (0, None, 0),
        (0, "8", 0),
    ):
        view.battle_renderer.battle_at.return_value = "7"
        view.on_game_mouse_press(10, 20, left, modifier)
        view.battle_renderer.battle_at.return_value = hit
        view.on_game_mouse_release(10 + dx, 20, left, modifier)
        check(view.ui.activated_battle_id is None)
    view.ui.clear_unit_selection.assert_not_called()
    view.on_game_mouse_press(10, 20, left, 0)
    view.on_game_mouse_release(10, 20, left, 0)
    view.battle_renderer.battle_at.assert_called_with(10, 20, 720)
    view.ui.clear_unit_selection.assert_called_once()
    check(view.ui.activated_battle_id == "8")
    view.renderer.get_region_id_at_screen_pos.assert_not_called()


def test_battle_obstacles_use_drawn_badge_size_and_flipped_flag_coordinates(
    monkeypatch,
):
    gui = Mock()
    gui.calc_text_size.return_value = SimpleNamespace(x=36.0, y=12.0)
    monkeypatch.setattr(unit_renderer, "imgui", gui)
    renderer = unit_renderer.UnitRenderer.__new__(unit_renderer.UnitRenderer)
    renderer._decoration_bounds = []
    renderer._viewport_height = 300
    renderer._billboards = [
        SimpleNamespace(
            screen_x=100,
            screen_y=100,
            width=20,
            height=14,
            is_moving=False,
            readiness_transition_id="",
        )
    ]
    renderer._draw_stack_badge(Mock(), 20.0, 30.0, 3, 1250)
    check(list(renderer.label_obstacles()) == [(87, 190, 113, 210), (-3, 21, 43, 39)])


def test_battle_projection_refreshes_on_snapshot_and_clears_stale_hits():
    view = view_with_unit()
    view.battle_renderer = Mock()
    project = Mock(side_effect=[pl.DataFrame({"id": ["1"]}), pl.DataFrame()])
    view.map_presentation = SimpleNamespace(battles=project)
    state = SimpleNamespace(time=SimpleNamespace(total_minutes=42), globals={})
    view._render_battles(state)
    view._render_battles(state)
    project.assert_called_once_with(state)
    check(view.battle_renderer.render.call_args.args[1] == 42)
    check(
        view.battle_renderer.render.call_args.kwargs["obstacles"]
        is view.unit_renderer.label_obstacles.return_value
    )
    view._render_battles(SimpleNamespace(time=state.time, globals={}))
    view.battle_renderer.render.assert_called_with(None)
    view._render_battles(None)
    check(view._battle_snapshot is None and view._battle_state is None)


def test_unit_selection_context_target_and_empty_click():
    view = view_with_unit()
    view.on_game_mouse_press(10, 20, arcade.MOUSE_BUTTON_LEFT, 0)
    view.on_game_mouse_drag(10, 20, 0, 0, arcade.MOUSE_BUTTON_LEFT, 0)
    view.on_game_mouse_release(10, 20, arcade.MOUSE_BUTTON_LEFT, 0)
    check(view.ui.selected_unit_id == "g1")
    view.camera.drag.assert_not_called()
    view.renderer.get_region_id_at_screen_pos.assert_not_called()
    view.unit_renderer.get_unit_at.return_value = SimpleNamespace(unit_id="g2")
    view.on_game_mouse_press(30, 40, arcade.MOUSE_BUTTON_RIGHT, 0)
    check(view._context_region == 42 and view.ui.selected_unit_id == "g1")
    check(view._context_unit_id == "g2" and view.ui.selected_unit_ids == {"g1"})
    view.unit_renderer.get_unit_at.return_value = None
    view.on_game_mouse_press(30, 40, arcade.MOUSE_BUTTON_LEFT, 0)
    view.on_game_mouse_release(30, 40, arcade.MOUSE_BUTTON_LEFT, 0)
    check(view.ui.selected_unit_id is None and view.selected_territory_id == 42)
    view.renderer.get_region_id_at_screen_pos.return_value = 7
    view.on_game_mouse_press(50, 60, arcade.MOUSE_BUTTON_RIGHT, 0)
    check(view._context_region == 7 and view.selected_territory_id == 42)
    view._select_region(view._context_region)
    check(view.selected_territory_id == 7)
    view.renderer.set_highlight.assert_called_with([7])
    check(view._context_unit_id is None)


def test_modifier_clicks_extend_toggle_and_replace_marker_selection():
    view = view_with_unit()

    def pick(key, modifiers):
        view.unit_renderer.get_unit_at.return_value = SimpleNamespace(unit_id=key)
        view.on_game_mouse_press(10, 20, arcade.MOUSE_BUTTON_LEFT, modifiers)
        view.on_game_mouse_release(10, 20, arcade.MOUSE_BUTTON_LEFT, 0)

    pick("g1", 0)
    pick("g2", arcade.key.MOD_SHIFT)
    pick("g2", arcade.key.MOD_SHIFT)
    check(view.ui.selected_unit_ids == {"g1", "g2"})
    pick("g2", arcade.key.MOD_CTRL)
    check(view.ui.selected_unit_ids == {"g1"} and view.ui.selected_unit_id == "g1")
    pick("g2", arcade.key.MOD_CTRL)
    check(
        view.ui.selected_unit_id == "g2" and view.ui.selected_unit_ids == {"g1", "g2"}
    )
    pick("g1", 0)
    check(view.ui.selected_unit_ids == {"g1"})
    pick("g1", arcade.key.MOD_CTRL)
    check(not view.ui.selected_unit_ids and view.ui.selected_unit_id is None)


def test_double_click_requires_two_unmodified_stationary_releases(monkeypatch):
    view = view_with_unit()
    now = 0.0
    monkeypatch.setattr("src.client.views.module_view.perf_counter", lambda: now)

    def click(unit="g1", x=10, modifiers=0, drag=0):
        nonlocal now
        now += 0.1
        view.unit_renderer.get_unit_at.return_value = SimpleNamespace(unit_id=unit)
        view.on_game_mouse_press(x, 20, arcade.MOUSE_BUTTON_LEFT, modifiers)
        view.on_game_mouse_release(x + drag, 20, arcade.MOUSE_BUTTON_LEFT, modifiers)
        return view.ui.activated_unit_id

    check(click() is None)
    check(click(x=18) == "g1")
    check(click() is None)
    check(click("g2") is None)
    check(click("g2", x=20) is None)
    check(click("g2", x=20, modifiers=arcade.key.MOD_SHIFT) is None)
    check(click("g2", x=20) is None)
    check(click("g2", x=20, drag=6) is None)
    check(click("g2", x=20) is None)
    now += 1
    check(click("g2", x=20) is None)
    view.on_game_mouse_press(20, 20, arcade.MOUSE_BUTTON_RIGHT, 0)
    check(click("g2", x=20) is None)
    check(click("g2", x=20) == "g2")


def test_snapshot_projection_cached_and_stale_selection_cleared():
    view = view_with_unit()
    view.ui.selected_unit_id = "stale"
    view.ui.selected_unit_ids = frozenset(("g1", "stale"))
    groups = pl.DataFrame({"id": ["g1"]})
    callback = Mock(side_effect=[groups, pl.DataFrame({"id": ["g2"]})])
    view.map_presentation = SimpleNamespace(unit_groups=callback, unit_key=None)
    first = SimpleNamespace(time=object(), globals={})
    second = SimpleNamespace(time=object(), globals={})
    view._render_units(first)
    view._render_units(first)
    callback.assert_called_once_with(first)
    check(view.ui.selected_unit_id == "g1")
    check(view.unit_renderer.render.call_args.args[2] == {"g1"})
    view._render_units(second)
    check(view.ui.selected_unit_id is None)
    check(view._unit_state.tables["units"]["id"].to_list() == ["g2"])


def test_local_filter_refreshes_markers_while_paused():
    view = view_with_unit()
    view.ui.selected_unit_id = "g1"
    view.ui.selected_unit_ids = frozenset(("g1",))
    callback = Mock(
        side_effect=[pl.DataFrame({"id": ["g1"]}), pl.DataFrame({"id": ["g1", "g2"]})]
    )
    view.map_presentation = SimpleNamespace(
        unit_groups=callback, unit_key=Mock(side_effect=[1, 1, 2])
    )
    state = SimpleNamespace(time=object(), globals={})
    for _ in range(3):
        view._render_units(state)
    check(callback.call_count == 2)
    check(view.ui.selected_unit_ids == {"g1"})
    check(view._unit_state.tables["units"]["id"].to_list() == ["g1", "g2"])


def test_gpu_resources_are_released():
    atlas = UnitFlagAtlas.__new__(UnitFlagAtlas)
    atlas._texture = texture = Mock()
    atlas._texture_id = 8
    atlas._owners_key = frozenset({"1"})
    atlas._entries = {"1": object()}
    atlas._slot_by_owner = {"1": 0}
    atlas.release()
    texture.delete.assert_called_once()
    check(atlas.texture is None and atlas.texture_id == 0)
    batch = UnitBatchRenderer.__new__(UnitBatchRenderer)
    batch._geometry = object()
    batch._buffer = buffer = Mock()
    batch._program = program = Mock()
    batch.release()
    buffer.delete.assert_called_once()
    program.delete.assert_called_once()


def test_unit_selection_reaches_regular_and_context_frames():
    ui = ModuleUI.__new__(ModuleUI)
    ui.widgets = Mock()
    ui.commands = Mock()
    ui.manager = Mock()
    ui.target = None
    ui.focus_point = Mock()
    ui.select_region = Mock()
    ui.selected_unit_id = "g1"
    ui.selected_unit_ids = frozenset(("g1", "g2"))
    ui.show_message = Mock()
    ui.toggle_checkpoint_load = None
    action = Mock()
    ui.context_actions = (action,)
    context = PanelRenderContext("1", True)
    check(ui.frame(context).selected_unit_id == "g1")
    check(ui.frame(context).selected_unit_ids == {"g1", "g2"})
    state = Mock()
    ui.render_context(
        state, "1", True, 42, (10, 20), context_unit_id="g3", context_geo=(23.5, -4.0)
    )
    frame = action.call_args.args[1]
    check(frame.selected_unit_id == "g1" and frame.selected_region_id == 42)
    check(frame.selected_unit_ids == {"g1", "g2"})
    check(frame.context_unit_id == "g3" and ui.frame(context).context_unit_id is None)
    check(frame.context_geo == (23.5, -4.0) and ui.frame(context).context_geo is None)
    frame.select_region(42)
    frame.panel_visible("draft")
    ui.manager.is_visible.assert_called_once_with("draft")
    ui.select_region.assert_called_once_with(42)
    frame.select_target("2", False)
    check(ui.target == ("2", False))
    check(frame.show_message is ui.show_message)
    check(ui.frame(context).show_message is ui.show_message)
    ui.activated_unit_id = "g1"
    frame.clear_unit_selection()
    frame.toggle_panel("roster")
    ui.manager.toggle.assert_called_once_with("roster")
    current = ui.frame(context)
    check(current.selected_unit_id is None and not current.selected_unit_ids)
    check(ui.activated_unit_id is None and current.activated_unit_id is None)
    check(ui.target == ("2", False))
    ui.commands.send_action.assert_not_called()


def test_activation_is_consumed_by_one_hud_frame_and_drops_stale_units(monkeypatch):
    ui = ModuleUI.__new__(ModuleUI)
    ui.widgets = Mock()
    ui.commands = Mock()
    ui.manager = Mock()
    ui.target = None
    ui.focus_point = Mock()
    ui.selected_unit_id = "g1"
    ui.selected_unit_ids = frozenset(("g1",))
    ui.show_message = None
    ui.toggle_checkpoint_load = None
    ui.toggle_bar = None
    ui.navigation = ()
    ui.shortcuts = {}
    ui.features = (SimpleNamespace(map_overlay=None, hud=Mock()),)
    monkeypatch.setattr(
        "src.client.ui.module_ui.native",
        SimpleNamespace(
            get_current_context=lambda: True,
            get_io=lambda: SimpleNamespace(key_ctrl=True),
        ),
    )
    context = PanelRenderContext("1", True)
    ui.activated_unit_id = "g1"
    ui.render(Mock(), context)
    delivered = ui.features[0].hud.call_args.args[1]
    check(delivered.activated_unit_id == "g1" and delivered.ctrl_down)
    check(ui.frame(context).activated_unit_id is None)
    ui.activated_battle_id = "42"
    ui.render(Mock(), context)
    check(ui.features[0].hud.call_args.args[1].activated_battle_id == "42")
    check(ui.frame(context).activated_battle_id is None)
    ui.unit_drop = drop = UnitDrop(frozenset(("g1",)), 4)
    ui.render(Mock(), context)
    check(ui.features[0].hud.call_args.args[1].unit_drop == drop)
    check(ui.frame(context).unit_drop is None)
    ui.activated_unit_id = "stale"
    check(ui.frame(context).activated_unit_id is None)


def test_panel_drag_requires_released_source_and_uncovered_map(monkeypatch):
    from src.client.views import module_view

    view = SimpleNamespace(window=SimpleNamespace(height=720), renderer=Mock())
    view.renderer.get_region_id_at_screen_pos.return_value = 0
    view.renderer.get_geo_at_screen_pos.return_value = SimpleNamespace(
        longitude=23.5, latitude=-4.0
    )
    ui = Mock(wraps=module_view.imgui)
    ui.HoveredFlags_ = module_view.imgui.HoveredFlags_
    ui.is_item_deactivated.return_value = True
    ui.is_mouse_released.return_value = True
    ui.is_window_hovered.return_value = False
    ui.get_mouse_drag_delta.return_value = SimpleNamespace(x=12, y=0)
    ui.get_mouse_pos.return_value = SimpleNamespace(x=330, y=120)
    monkeypatch.setattr(module_view, "imgui", ui)
    check(ModuleView._item_drop(view) == SurfaceDrop(0, (23.5, -4.0)))
    view.renderer.get_geo_at_screen_pos.assert_called_once_with(330, 600)
    for method in (ui.is_item_deactivated, ui.is_mouse_released, ui.is_window_hovered):
        method.return_value = not method.return_value
        check(ModuleView._item_drop(view) is None)
        method.return_value = not method.return_value
    ui.get_mouse_drag_delta.return_value.x = 0
    check(ModuleView._item_drop(view) is None)
    ui.get_mouse_drag_delta.return_value.y = 15
    view.renderer.get_geo_at_screen_pos.return_value = None
    check(ModuleView._item_drop(view) is None)


def test_surface_coordinates_for_water_and_misses():
    view = gesture_view()
    view.renderer.get_geo_at_screen_pos = Mock(
        return_value=SimpleNamespace(longitude=23.5, latitude=-4.0)
    )
    view.renderer.get_region_id_at_screen_pos.return_value = 0
    view.unit_renderer.get_unit_at.return_value = view.unit_renderer.billboards[0]
    view.on_game_mouse_press(15, 30, arcade.MOUSE_BUTTON_LEFT, 0)
    view.on_game_mouse_drag(50, 60, 35, 30, arcade.MOUSE_BUTTON_LEFT, 0)
    view.on_game_mouse_release(50, 60, arcade.MOUSE_BUTTON_LEFT, 0)
    check(view.ui.unit_drop.geo == (23.5, -4.0))
    check(view.ui.unit_drop.region_id == 0)
    view._open_context(50, 60)
    check(view._context_region is None and view._context_geo == (23.5, -4.0))
    view.ui.unit_drop = None
    view.renderer.get_geo_at_screen_pos.return_value = None
    view.on_game_mouse_press(15, 30, arcade.MOUSE_BUTTON_LEFT, 0)
    view.on_game_mouse_drag(50, 60, 35, 30, arcade.MOUSE_BUTTON_LEFT, 0)
    view.on_game_mouse_release(50, 60, arcade.MOUSE_BUTTON_LEFT, 0)
    check(view.ui.unit_drop is None)
