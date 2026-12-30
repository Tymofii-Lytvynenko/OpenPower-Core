"""Gameplay view for modules without the legacy strategic layout."""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from time import perf_counter
from typing import Any, cast

import arcade
import polars as pl
from imgui_bundle import imgui

from src.client.controllers.camera_controller import CameraController
from src.client.controllers.unit_click import UnitClick
from src.client.controllers.unit_drag import UnitDrag, combined_selection, focus_box
from src.client.renderers.battle_effect_renderer import BattleEffectRenderer
from src.client.renderers.map_renderer import MapRenderer
from src.client.renderers.texture_manager import TextureManager
from src.client.renderers.unit_renderer import UnitRenderer
from src.client.renderers.unit_route_overlay import (
    MAX_ROUTE_OVERLAYS,
    UnitRouteOverlay,
)
from src.client.services.autosave_scheduler import AutosaveScheduler
from src.client.services.game_settings_service import GameSettingsService
from src.client.services.network_client_service import NetworkClient
from src.client.ui.components.hud.mini_map import MiniMapPanel
from src.client.ui.components.hud.panel_manager import PanelManager
from src.client.ui.components.reference_options_window_content import (
    REFERENCEOptionsWindowContent,
)
from src.client.ui.components.settings_content import GameSettingsContent
from src.client.ui.components.shared.generic_message_dialog import GenericMessageDialog
from src.client.ui.components.shared.save_game_dialog import SaveGameDialog
from src.client.ui.core.containers import WindowManager
from src.client.ui.core.panel_context import PanelRenderContext
from src.client.ui.core.primitives import UIPrimitives
from src.client.ui.core.sdk_controls import ImageSelector, RegionPreview
from src.client.ui.core.testability import semantic_region
from src.client.ui.core.theme import GAMETHEME
from src.client.ui.layouts.template_layout import (
    all_template_layouts,
    set_layout_directory,
)
from src.client.ui.module_ui import InstrumentedWidgets, ModuleUI
from src.client.views.base_view import BaseImGuiView
from src.core.map.geo import GeoCoordinate
from src.core.map_assets import validate_map_assets
from src.core.map_data import RegionMapData
from src.core.saves import list_profile_saves, validate_save_name
from src.shared.config import GameConfig
from src.shared.state import GameState
from src.shared.ui_sdk import (
    MapRoute,
    PresentationPreferences,
    Snapshot,
    SnapshotTime,
    SurfaceDrop,
    UIPlan,
    UnitDrop,
)


class _ModuleMiniMapViewport:
    """Adapt ModuleView's camera and map renderer to MiniMapPanel's viewport protocol."""

    def __init__(
        self,
        camera: CameraController,
        renderer: MapRenderer,
        get_state: Callable[[], Snapshot | None],
        country_focus: Callable[[Snapshot, str], tuple[float, float] | None] | None,
    ) -> None:
        self.camera = camera
        self.renderer = renderer
        self._get_state = get_state
        self._country_focus = country_focus
        self.current_mode_key = "political"
        self.show_all_units = True

    def map_center_fraction(self) -> tuple[float, float]:
        # Invert CameraController.look_at_pixel_coords so the crosshair tracks the globe center.
        yaw = float(cast(float, self.camera.yaw))
        pitch = float(cast(float, self.camera.pitch))
        longitude_angle = (-yaw - (math.pi / 2.0)) % (2.0 * math.pi)
        x_fraction = longitude_angle / (2.0 * math.pi)
        y_fraction = (90.0 - math.degrees(pitch)) / 180.0
        return x_fraction, min(1.0, max(0.0, y_fraction))

    def zoom_fraction(self) -> float:
        low, high = float(self.camera.min_distance), float(self.camera.max_distance)
        if high <= low:
            return 0.0
        return min(1.0, max(0.0, (high - float(self.camera.distance)) / (high - low)))

    def set_zoom_fraction(self, value: float) -> None:
        fraction = min(1.0, max(0.0, float(value)))
        low, high = float(self.camera.min_distance), float(self.camera.max_distance)
        self.camera.distance = high - fraction * (high - low)

    def focus_on_map_fraction(self, x_fraction: float, y_fraction: float) -> None:
        self.camera.look_at_pixel_fraction(x_fraction, y_fraction, 2.0, 1.0)

    def focus_on_country(self, tag: str) -> None:
        if self._country_focus is None:
            return
        state = self._get_state()
        if state is None:
            return
        point = self._country_focus(state, tag)
        if point is not None:
            self.focus_on_map_fraction(*point)


def _to_route_overlay(route: MapRoute) -> UnitRouteOverlay:
    return UnitRouteOverlay(
        unit_id=route.unit_id,
        owner=route.owner,
        affiliation=route.affiliation,
        action_label=route.action_label,
        status_label=route.status_label,
        waypoints=tuple(
            GeoCoordinate(latitude=lat, longitude=lon) for lon, lat in route.waypoints
        ),
    )


@dataclass(frozen=True, slots=True)
class _MapProjection:
    tables: Mapping[str, pl.DataFrame]
    time: SnapshotTime
    globals: Mapping[str, Any]


class ModuleView(BaseImGuiView):
    _drag_owner: str | None = None
    _unit_drag: UnitDrag | None = None
    _right_press: tuple[float, float] | None = None
    _panning = False
    _last_click: UnitClick | None = None
    _pressed_battle: str | None = None
    battle_renderer: BattleEffectRenderer | None = None
    _battle_snapshot: Snapshot | None = None
    _battle_state: _MapProjection | None = None
    _mini_map: MiniMapPanel | None = None
    _mini_map_viewport: _ModuleMiniMapViewport | None = None
    _route_cache_key: tuple[int, frozenset[str], object] | None = None
    _route_overlays: tuple[UnitRouteOverlay, ...] = ()
    _esc_menu_open: bool = False

    def __init__(self, session, player_tag: str):
        super().__init__()
        self.open_context = False
        self.pointer: tuple[float, float] | None = None
        self.net = NetworkClient(session)
        self.context = PanelRenderContext(
            player_tag, True, player_country_tag=player_tag
        )
        self.ui = ModuleUI(
            getattr(session, "ui_plan", UIPlan()), PanelManager(), self.net
        )
        self.map_presentation = getattr(session, "ui_plan", UIPlan()).map_presentation
        self._checkpoint_setup = getattr(session, "ui_plan", UIPlan()).setup
        self._checkpoint_config = getattr(self.window, "game_config", None)
        self._pending_checkpoint: str | None = None
        self._checkpoint_message = GenericMessageDialog()
        self._autosave: AutosaveScheduler | None = None
        self.ui.show_message = self._checkpoint_message.enqueue
        self._checkpoint_dialog: SaveGameDialog | None = None
        if self._checkpoint_setup is not None and isinstance(
            self._checkpoint_config, GameConfig
        ):
            dialog = SaveGameDialog(
                self._list_checkpoints,
                None,
                self._queue_checkpoint,
                self._checkpoint_message.enqueue,
            )
            self._checkpoint_dialog = dialog
            self.ui.toggle_checkpoint_load = lambda: dialog.toggle("load")
            self.ui.toggle_checkpoint_save = dialog.toggle_save
        self.camera = CameraController()
        self.ui.select_region = self._select_region
        self.ui.item_drop = self._item_drop
        self.ui.focus_point = lambda x, y: self.camera.look_at_pixel_fraction(
            x, y, 2.0, 1.0
        )
        self.selector: ImageSelector | None = None
        self._surface_colors: dict[int, tuple[int, ...]] | None = None
        self._surface_snapshot = None
        self._overlay_key: object = None
        self._press: tuple[float, float] | None = None
        self._dragged = False
        self._pressed_unit: str | None = None
        self._selection_modifiers = 0
        self._context_region: int | None = None
        self._context_geo: tuple[float, float] | None = None
        self._context_unit_id: str | None = None
        self.unit_renderer: UnitRenderer | None = None
        self._unit_snapshot = None
        self._unit_key: object = None
        self._unit_state = None
        self.renderer = self._create_surface_renderer()
        try:
            self._refresh_surface_overlay(self.net.get_state())
            widgets = self.ui.widgets
            config = getattr(self.window, "game_config", None)
            if isinstance(widgets, InstrumentedWidgets) and isinstance(
                config, GameConfig
            ):
                self._configure_widgets(widgets, config)
        except BaseException:
            self.on_hide_view()
            raise

    def _configure_audio(self, config: GameConfig) -> None:
        self.ui.audio = getattr(self.window, "audio", None)
        if self.ui.audio_directory:
            try:
                self.ui.resolved_audio_dir = self.ui.audio_directory(
                    config.user_data_dir / "cache"
                )
            except (OSError, RuntimeError, ValueError):
                self.ui.resolved_audio_dir = None

    def _configure_widgets(
        self, widgets: InstrumentedWidgets, config: GameConfig
    ) -> None:
        if self.ui.layout_directory:
            set_layout_directory(
                self.ui.layout_directory(config.user_data_dir / "cache")
            )
        self._configure_audio(config)
        image_dir = (
            self.ui.image_directory(config.user_data_dir / "cache")
            if self.ui.image_directory
            else config.user_data_dir / "cache" / "unit-flags"
        )
        if self.renderer is not None:
            widgets.preview = RegionPreview(self.renderer.map_data)
            if self.map_presentation and self.map_presentation.battles:
                self.battle_renderer = BattleEffectRenderer(
                    self.camera,
                    self.renderer.width,
                    self.renderer.height,
                    self.renderer.globe_radius,
                    labels_below_units=self.map_presentation.unit_groups is not None,
                )
        if self.ui.image_directory:
            self.selector = ImageSelector(image_dir)
            widgets.selector = self.selector
        if (
            self.renderer is not None
            and self.map_presentation
            and self.map_presentation.unit_groups
        ):
            self.unit_renderer = UnitRenderer(
                self.camera,
                self.renderer.width,
                self.renderer.height,
                self.renderer.globe_radius,
                flags_dir=image_dir,
            )
        if (
            self.renderer is not None
            and MiniMapPanel.TEMPLATE in all_template_layouts()
        ):
            self._mini_map_viewport = _ModuleMiniMapViewport(
                self.camera,
                self.renderer,
                self.net.get_state,
                self.map_presentation.country_focus
                if self.map_presentation is not None
                else None,
            )
            self._mini_map = MiniMapPanel(
                self._mini_map_viewport,
                self.context.player_country_tag or self.context.target_tag,
            )
        settings = getattr(self.window, "settings", None)
        if settings is not None:
            widgets.draw_settings = GameSettingsContent(settings, self.window).render
            factory = getattr(self._checkpoint_setup, "autosave_action", None)
            if factory is not None:
                self._autosave = AutosaveScheduler(
                    settings,
                    self.net,
                    pending_timeout_seconds=120.0,
                    make_action=factory,
                    report_error=lambda message: self._checkpoint_message.enqueue(
                        "Autosave", message, severity="warning"
                    ),
                )
                content = GameSettingsContent(
                    settings,
                    self.window,
                    staged=True,
                    validate_autosave=lambda name: factory(self.net.player_id, name),
                    report_error=lambda message: self._checkpoint_message.enqueue(
                        "Settings", message, severity="warning"
                    ),
                )
                self.ui.settings_editor = REFERENCEOptionsWindowContent(
                    content, "settings", source_tabs_only=True
                )

    def _list_checkpoints(self) -> list[dict]:
        if self._checkpoint_setup is None or not isinstance(
            self._checkpoint_config, GameConfig
        ):
            return []
        try:
            return list_profile_saves(
                self._checkpoint_config, self._checkpoint_setup.checkpoint_directory
            )
        except (OSError, ValueError) as error:
            self._checkpoint_message.enqueue(
                "Load game", str(error), severity="warning"
            )
            return []

    def _queue_checkpoint(self, name: str) -> None:
        try:
            name = validate_save_name(name)
        except ValueError as error:
            self._checkpoint_message.enqueue(
                "Load game", str(error), severity="warning"
            )
            return
        rows = self._list_checkpoints()
        slot = next((row for row in rows if row.get("name") == name), None)
        if slot is None or slot.get("load_error"):
            message = (
                str(slot.get("load_error"))
                if slot
                else "Checkpoint is no longer available."
            )
            self._checkpoint_message.enqueue("Load game", message, severity="warning")
            return
        self._pending_checkpoint = name

    def _create_surface_renderer(self) -> MapRenderer | None:
        presentation = self.map_presentation
        if presentation is None:
            return None
        config = getattr(self.window, "game_config", None)
        if not isinstance(config, GameConfig):
            raise RuntimeError("A map requires an active game profile")
        root = config.user_data_dir / "cache" / "maps"
        assets = presentation.assets(root)
        data = RegionMapData(str(assets.regions))
        validate_map_assets(assets, data)
        # Downsampling can erase small territories while full-resolution picking
        # still returns their IDs. Never silently substitute a different ID grid.
        max_width, max_height = TextureManager.MAX_MAP_TEXTURE_SIZE
        height, width = data.packed_map.shape
        if width > max_width or height > max_height:
            raise ValueError("Region raster exceeds the full-resolution texture limit")
        return MapRenderer(
            self.camera,
            data,
            data.source_path,
            assets.terrain,
            cache_root=assets.regions.parent,
        )

    def _invoke_window_audio(self, method_name: str) -> None:
        audio: object = getattr(getattr(self, "window", None), "audio", None)
        fn: object = getattr(audio, method_name, None) if audio is not None else None
        if callable(fn):
            cast(Callable[[], None], fn)()

    def on_hide_view(self):
        self._cancel_gesture()
        self._esc_menu_open = False
        self._invoke_window_audio("stop_music")
        self._pending_checkpoint = None
        self.battle_renderer = None
        self._battle_snapshot = None
        self._battle_state = None
        if self._mini_map is not None:
            self._mini_map.close()
            self._mini_map = None
        self._mini_map_viewport = None
        self._route_cache_key = None
        self._route_overlays = ()
        unit_renderer = getattr(self, "unit_renderer", None)
        if unit_renderer is not None:
            unit_renderer.release()
            self.unit_renderer = None
        self._unit_snapshot = None
        self._unit_state = None
        widgets = getattr(getattr(self, "ui", None), "widgets", None)
        if isinstance(widgets, InstrumentedWidgets) and widgets.guide is not None:
            widgets.guide.close()
            widgets.guide = None
        if isinstance(widgets, InstrumentedWidgets) and widgets.preview is not None:
            widgets.preview.release()
            widgets.preview = None
        selector = getattr(self, "selector", None)
        if isinstance(selector, ImageSelector):
            selector.images.release()
            self.selector = None
        if self.renderer is not None:
            self.renderer.release()
            self.renderer = None
        self._surface_snapshot = None
        self._surface_colors = None

    @property
    def selected_territory_id(self) -> int | None:
        return self.context.selected_region_id

    def on_game_mouse_scroll(self, x, y, sx, sy):
        self.camera.zoom_scroll(sy)

    def _cancel_gesture(self) -> None:
        self._press = self._right_press = None
        self._unit_drag = None
        self._pressed_battle = self._pressed_unit = None
        self._last_click = None

    def on_deactivate(self) -> None:
        self._cancel_gesture()

    def on_game_mouse_drag(self, x, y, dx, dy, btn, mod):
        if self._right_press is not None and btn & arcade.MOUSE_BUTTON_RIGHT:
            if not self._panning:
                dx, dy = x - self._right_press[0], y - self._right_press[1]
                self._panning = abs(dx) > 4 or abs(dy) > 4
            if self._panning:
                self.camera.drag(dx, dy)
            return
        if self._press is None or not btn & arcade.MOUSE_BUTTON_LEFT:
            return
        if not self._dragged:
            dx, dy = x - self._press[0], y - self._press[1]
            self._dragged = abs(dx) > 4 or abs(dy) > 4
        if self._dragged:
            self._drag_left(x, y, dx, dy, mod)

    def _drag_left(self, x, y, dx, dy, mod) -> None:
        if self._drag_owner is None:
            if self._pressed_unit is None:
                self.camera.drag(dx, dy)
            return
        renderer = self.unit_renderer
        if renderer is None or self._press is None:
            self._unit_drag = None
            return
        if self._unit_drag is None:
            source = (
                renderer.get_unit(self._pressed_unit) if self._pressed_unit else None
            )
            if source is not None and source.owner != self._drag_owner:
                source = None
            self._unit_drag = UnitDrag(
                self._drag_owner,
                self._press,
                self.ui.selected_unit_ids,
                self.ui.selected_unit_id,
                source,
                zooming=bool((self._selection_modifiers | mod) & arcade.key.MOD_ALT),
            )
        self._unit_drag.update(renderer.billboards, x, y, mod)

    def _finish_drag(self, x, y, mod) -> None:
        drag, self._unit_drag = self._unit_drag, None
        if drag is None or self.unit_renderer is None:
            return
        drag.update(self.unit_renderer.billboards, x, y, mod)
        if drag.zooming:
            if self.renderer is not None and drag.rectangle is not None:
                focus_box(self.renderer, drag.rectangle)
            return
        if mod & arcade.key.MOD_ALT:
            return
        if drag.source is not None and not self._drop_on_surface(drag, x, y):
            return
        self.ui.selected_unit_ids = drag.selection
        self.ui.selected_unit_id = drag.selected_id

    def _drop_on_surface(self, drag: UnitDrag, x: float, y: float) -> bool:
        if self.renderer is None or self.unit_renderer is None or drag.source is None:
            return False
        source = self.unit_renderer.get_unit(drag.source.unit_id)
        if source is None or source.owner != drag.owner:
            return False
        target = self.renderer.get_region_id_at_screen_pos(x, y)
        point = self.renderer.get_geo_at_screen_pos(x, y)
        geo = (point.longitude, point.latitude) if point is not None else None
        if target is None or target < 0 or (target == 0 and geo is None):
            return False
        self.ui.unit_drop = UnitDrop(drag.selection, target, geo)
        return True

    def _item_drop(self) -> SurfaceDrop | None:
        # ImGui owns a press that started in a list. Resolve only its source
        # widget on release, without synthesizing a second globe click.
        left = imgui.MouseButton_.left
        if (
            self.renderer is None
            or not imgui.is_item_deactivated()
            or not imgui.is_mouse_released(left)
            or imgui.is_window_hovered(
                imgui.HoveredFlags_.any_window
                | imgui.HoveredFlags_.allow_when_blocked_by_active_item
            )
        ):
            return None
        delta = imgui.get_mouse_drag_delta(left)
        if not (delta.x or delta.y):
            return None
        mouse = imgui.get_mouse_pos()
        x, y = mouse.x, self.window.height - mouse.y
        region = self.renderer.get_region_id_at_screen_pos(x, y)
        point = self.renderer.get_geo_at_screen_pos(x, y)
        if region is None or region < 0 or point is None:
            return None
        return SurfaceDrop(region, (point.longitude, point.latitude))

    def on_mouse_release(self, x, y, button, modifiers):
        # ImGui may consume a release after a drag crossed into a panel.
        super().on_mouse_release(x, y, button, modifiers)
        if button == arcade.MOUSE_BUTTON_RIGHT:
            self._right_press = None
        if button == arcade.MOUSE_BUTTON_LEFT:
            self._unit_drag = None
            self._press = None
            self._pressed_unit = None
            self._pressed_battle = None

    def on_game_mouse_release(self, x, y, btn, mod):
        if btn == arcade.MOUSE_BUTTON_RIGHT and self._right_press is not None:
            origin, self._right_press = self._right_press, None
            if (
                not self._panning
                and abs(x - origin[0]) <= 4
                and abs(y - origin[1]) <= 4
            ):
                self._open_context(*origin)
            return
        self._release_left(x, y, btn, mod)

    def _release_left(self, x, y, btn, mod):
        if btn != arcade.MOUSE_BUTTON_LEFT or self._press is None:
            return
        start_x, start_y = self._press
        self._press = None
        previous, self._last_click = self._last_click, None
        if self._dragged:
            self._finish_drag(x, y, mod)
            return
        if abs(x - start_x) > 4 or abs(y - start_y) > 4:
            return
        if self._pressed_unit is not None:
            self._finish_unit_click(self._pressed_unit, x, y, previous)
            return
        if self._selection_modifiers & (arcade.key.MOD_CTRL | arcade.key.MOD_SHIFT):
            return
        if self._pressed_battle is not None:
            if self._battle_at(x, y) == self._pressed_battle and not (
                self.unit_renderer and self.unit_renderer.get_unit_at(x, y)
            ):
                self.ui.clear_unit_selection()
                self.ui.activated_battle_id = self._pressed_battle
            return
        self.ui.selected_unit_id = None
        self.ui.selected_unit_ids = frozenset()
        self._select_surface(x, y)

    def _finish_unit_click(
        self, unit_id: str, x: float, y: float, previous: UnitClick | None
    ) -> None:
        renderer = getattr(self, "unit_renderer", None)
        unit = renderer.get_unit_at(x, y) if renderer else None
        if unit is None or unit.unit_id != unit_id:
            return
        self._select_unit(unit_id)
        self.ui.activated_unit_id = None
        if self._selection_modifiers & (arcade.key.MOD_CTRL | arcade.key.MOD_SHIFT):
            return
        click = UnitClick(unit_id, x, y, perf_counter())
        if click.completes_pair(previous):
            self.ui.activated_unit_id = unit_id
        else:
            self._last_click = click

    def _select_unit(self, unit_id: str) -> None:
        selected = combined_selection(
            self.ui.selected_unit_ids, frozenset((unit_id,)), self._selection_modifiers
        )
        self.ui.selected_unit_ids = selected
        self.ui.selected_unit_id = (
            unit_id if unit_id in selected else min(selected, default=None)
        )

    def _select_surface(self, x: float, y: float) -> None:
        if self.renderer is None:
            return
        self._select_region(self.renderer.get_region_id_at_screen_pos(x, y))

    def _select_region(self, region_id: int | None) -> None:
        if self.renderer is None:
            return
        self.context = replace(self.context, selected_region_id=region_id or None)
        if region_id:
            self.renderer.set_highlight([region_id])
        else:
            self.renderer.clear_highlight()

    def on_game_mouse_press(self, x, y, btn, mod):
        if self._right_press is not None or (
            btn == arcade.MOUSE_BUTTON_RIGHT and self._unit_drag is not None
        ):
            self._cancel_gesture()
            return
        if btn != arcade.MOUSE_BUTTON_LEFT:
            self._last_click = None
        if btn == arcade.MOUSE_BUTTON_LEFT:
            self._press = (x, y)
            self._selection_modifiers = mod
            self._dragged = False
            renderer = getattr(self, "unit_renderer", None)
            unit = renderer.get_unit_at(x, y) if renderer else None
            self._pressed_unit = unit.unit_id if unit else None
            self._pressed_battle = None if unit else self._battle_at(x, y)
        if btn == arcade.MOUSE_BUTTON_RIGHT:
            if self._drag_owner is not None:
                self._right_press, self._panning = (x, y), False
            else:
                self._open_context(x, y)

    def _open_context(self, x: float, y: float) -> None:
        if not self.ui.context_actions:
            return
        self.pointer = (x, y)
        # Opening a menu must preserve both the selection and the marker
        # under the original click as the pointer moves into the popup.
        unit = self.unit_renderer.get_unit_at(x, y) if self.unit_renderer else None
        self._context_unit_id = unit.unit_id if unit else None
        self._context_region = (
            self.renderer.get_region_id_at_screen_pos(x, y) or None
            if self.renderer
            else None
        )
        point = self.renderer.get_geo_at_screen_pos(x, y) if self.renderer else None
        self._context_geo = (
            (point.longitude, point.latitude) if point is not None else None
        )
        self.open_context = True

    def on_game_update(self, dt):
        self.imgui.update_time(dt)
        self._invoke_window_audio("update_music")
        if self._autosave is not None:
            state = self.net.get_state()
            if state is not None:
                self._autosave.update(state.journal.command_results)

    def _battle_at(self, x: float, y: float) -> str | None:
        if self.battle_renderer is None:
            return None
        return self.battle_renderer.battle_at(x, y, self.window.height)

    def _render_battles(self, state: Snapshot | None) -> None:
        renderer = self.battle_renderer
        if renderer is None:
            return
        presentation = self.map_presentation
        if state is None or presentation is None or presentation.battles is None:
            self._battle_state = self._battle_snapshot = None
            renderer.render(None)
            return
        if state is not self._battle_snapshot:
            self._battle_state = _MapProjection(
                {"battles": presentation.battles(state)}, state.time, state.globals
            )
            self._battle_snapshot = state
        if (
            self._battle_state is None
            or self._battle_state.tables["battles"].is_empty()
        ):
            renderer.render(None)
            return
        renderer.render(
            self._battle_state,
            state.time.total_minutes,
            obstacles=self.unit_renderer.label_obstacles()
            if self.unit_renderer
            else (),
        )

    def _refresh_units(
        self, state: Snapshot, groups: pl.DataFrame, key: object
    ) -> None:
        resolve_owner = getattr(self.map_presentation, "unit_drag_owner", None)
        owner = resolve_owner(state) if resolve_owner else None
        if owner != self._drag_owner:
            self._cancel_gesture()
            self._drag_owner = owner
        self._unit_state = _MapProjection({"units": groups}, state.time, state.globals)
        self._unit_snapshot = state
        self._unit_key = key
        selected = self.ui.selected_unit_ids
        if selected:
            remaining = selected.intersection(groups["id"].to_list())
            self.ui.selected_unit_ids = remaining
            if self.ui.selected_unit_id not in remaining:
                self.ui.selected_unit_id = min(remaining, default=None)

    def on_game_key_press(self, symbol, modifiers):
        if symbol != arcade.key.ESCAPE:
            return
        if self._esc_menu_open:
            self._esc_menu_open = False
            return
        dialog = self._checkpoint_dialog
        if dialog is not None and dialog.is_open:
            dialog.close()
            return
        if self.open_context:
            self.open_context = False
            return
        if self.ui.manager.close_top_visible() is not None:
            return
        if self.ui.selected_unit_ids:
            self.ui.clear_unit_selection()
            return
        self._esc_menu_open = True

    def _render_esc_menu(self) -> bool:
        if not self._esc_menu_open:
            return False
        viewport = imgui.get_main_viewport()
        width, height = 220.0, 180.0
        imgui.set_next_window_pos(
            ((viewport.size.x - width) * 0.5, (viewport.size.y - height) * 0.5),
            imgui.Cond_.always,
        )
        imgui.set_next_window_size((width, height), imgui.Cond_.always)
        leave = False
        opened, keep_open = imgui.begin(
            "Game Menu##module.esc_menu",
            True,
            imgui.WindowFlags_.no_resize
            | imgui.WindowFlags_.no_collapse
            | imgui.WindowFlags_.no_move,
        )
        try:
            if opened:
                with semantic_region("module.esc_menu", "Pause menu"):
                    if UIPrimitives.button(
                        "Resume", test_id="esc_menu.resume", size=(196, 26)
                    ):
                        self._esc_menu_open = False
                    if (
                        self.ui.toggle_checkpoint_load is not None
                        and UIPrimitives.button(
                            "Load Game", test_id="esc_menu.load", size=(196, 26)
                        )
                    ):
                        self._esc_menu_open = False
                        self.ui.toggle_checkpoint_load()
                    panel_ids = {entry.id for entry in self.ui.manager.get_entries()}
                    options_id = next(
                        (
                            panel_id
                            for panel_id in ("SETTINGS", "OPTIONS")
                            if panel_id in panel_ids
                        ),
                        None,
                    )
                    if options_id is not None and UIPrimitives.button(
                        "Options", test_id="esc_menu.options", size=(196, 26)
                    ):
                        self._esc_menu_open = False
                        self.ui.manager.set_visible(options_id, True)
                    if UIPrimitives.button(
                        "Main Menu", test_id="esc_menu.main_menu", size=(196, 26)
                    ):
                        self._esc_menu_open = False
                        leave = True
        finally:
            imgui.end()
        if not keep_open:
            self._esc_menu_open = False
        return leave

    def _resolve_route_overlays(
        self, state: Snapshot, selected: frozenset[str], unit_key: object
    ) -> tuple[UnitRouteOverlay, ...]:
        presentation = self.map_presentation
        unit_routes = cast(
            Callable[[Snapshot, frozenset[str]], Sequence[MapRoute]] | None,
            getattr(presentation, "unit_routes", None),
        )
        if presentation is None or unit_routes is None or not selected:
            return ()
        cache_key = (id(state), selected, unit_key)
        if cache_key != self._route_cache_key:
            routes = unit_routes(state, selected)
            self._route_overlays = tuple(
                _to_route_overlay(route) for route in routes[:MAX_ROUTE_OVERLAYS]
            )
            self._route_cache_key = cache_key
        return self._route_overlays

    def _render_units(self, state: Snapshot | None) -> None:
        presentation = self.map_presentation
        if (
            self.unit_renderer is None
            or state is None
            or presentation is None
            or presentation.unit_groups is None
        ):
            return
        key = presentation.unit_key() if presentation.unit_key else None
        if state is not self._unit_snapshot or key != self._unit_key:
            groups = presentation.unit_groups(state)
            self._refresh_units(state, groups, key)
        drag = self._unit_drag
        selected_ids = drag.selection if drag else self.ui.selected_unit_ids
        overlays = self._resolve_route_overlays(state, selected_ids, key)
        viewport = self._mini_map_viewport
        visible_owners = (
            {self._drag_owner}
            if viewport is not None
            and not viewport.show_all_units
            and self._drag_owner is not None
            else None
        )
        self.unit_renderer.render(
            cast(GameState, self._unit_state),
            drag.selected_id if drag else self.ui.selected_unit_id,
            set(selected_ids),
            None,
            drag.preview if drag else None,
            selection_rect=drag.rectangle if drag else None,
            visible_owners=visible_owners,
            show_engagement_zones=False,
            route_overlays=overlays,
        )

    def _render_dialogs(self) -> bool:
        if self._checkpoint_dialog is not None:
            self._checkpoint_dialog.render()
        leave = self._render_esc_menu()
        self._checkpoint_message.render()
        return leave

    def _resolve_globe_time(self, state: Snapshot | None) -> float | None:
        presentation = self.map_presentation
        if (
            state is None
            or presentation is None
            or presentation.globe_time is None
            or self.ui.preferences.reduce_motion
        ):
            return None
        return presentation.globe_time(state)

    def _presentation_preferences(self) -> PresentationPreferences:
        service = cast(
            GameSettingsService | None, getattr(self.window, "settings", None)
        )
        if service is None:
            return PresentationPreferences()
        settings = service.settings
        return PresentationPreferences(
            settings.language_code, settings.geo_language_code, settings.reduce_motion
        )

    def on_draw(self):
        state = cast(Snapshot | None, self.net.get_state())
        self.ui.preferences = self._presentation_preferences()
        self._refresh_surface_overlay(state)
        self.clear()
        if self.renderer is not None:
            globe_time = self._resolve_globe_time(state)
            self.renderer.draw(globe_time=globe_time)
        self.imgui.new_frame()
        self._render_units(state)
        self._render_battles(state)
        GAMETHEME.apply()
        WindowManager.begin_frame()
        if state is not None:
            self.ui.render_frame(state, self.context)
            if self._mini_map is not None:
                self._mini_map.render()
            if self.open_context:
                imgui.open_popup("module.context")
                self.open_context = False
            if imgui.begin_popup("module.context"):
                try:
                    with semantic_region("map.context.menu", "Map context menu"):
                        self.ui.render_context(
                            state,
                            self.context.target_tag,
                            self.context.is_own_country,
                            self._context_region,
                            self.pointer,
                            context_unit_id=self._context_unit_id,
                            context_geo=self._context_geo,
                        )
                finally:
                    imgui.end_popup()
            else:
                self.pointer = None
        leave = self.ui.menu_requested
        if not self.ui.provides_menu:
            imgui.set_next_window_pos((8, 8), imgui.Cond_.always)
            imgui.set_next_window_size((140, 54), imgui.Cond_.always)
            imgui.begin(
                "module.menu",
                None,
                imgui.WindowFlags_.no_title_bar
                | imgui.WindowFlags_.no_resize
                | imgui.WindowFlags_.no_move
                | imgui.WindowFlags_.no_collapse,
            )
            leave = UIPrimitives.button(
                "Main Menu", test_id="menu.return", size=(110, 26)
            )
            imgui.end()
        if self._render_dialogs():
            leave = True
        self.imgui.render()

        if self._pending_checkpoint is not None:
            name = self._pending_checkpoint
            self._pending_checkpoint = None
            self.nav.start_module_session(self._checkpoint_config, save_name=name)
        elif leave:
            self.nav.return_to_module_setup()

    def _refresh_surface_overlay(self, state) -> None:
        presentation = self.map_presentation
        if self.renderer is None or presentation is None or state is None:
            return
        # A local map selection can change while the server stays paused.
        key = presentation.overlay_key() if presentation.overlay_key else None
        if state is self._surface_snapshot and key == self._overlay_key:
            return
        colors = presentation.region_colors(state)
        if colors != self._surface_colors:
            indices = self.renderer.texture_manager.real_to_dense
            if indices.get(0) != 0 or set(indices) - {0} != colors.keys():
                raise ValueError(
                    "Region raster and authoritative territory IDs disagree"
                )
            self._surface_colors = dict(colors)
            self.renderer.update_overlay(self._surface_colors)
        self._surface_snapshot = state
        self._overlay_key = key
