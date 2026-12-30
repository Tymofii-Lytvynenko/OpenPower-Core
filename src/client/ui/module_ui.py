"""Bind public contributions to the existing panel and instrumentation lifecycle."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

from imgui_bundle import imgui as native

from src.client.ui.components.guided_tutorial_window import GuidedTutorialWindow
from src.client.ui.components.hud.panel_manager import PanelManager, PanelSpec
from src.client.ui.components.hud.thematic_map_legend import ThematicMapLegend
from src.client.ui.components.hud.toggle_bar import ToggleBar
from src.client.ui.components.shared.dirty_close_confirmation import (
    CloseDecision,
    DirtyCloseConfirmation,
    SaveConfirmationPreferences,
)
from src.client.ui.components.tutorial_guide_content import TutorialGuideContent
from src.client.ui.core import sdk_controls
from src.client.ui.core.composer import UIComposer
from src.client.ui.core.containers import WindowManager
from src.client.ui.core.formatting import format_signed_currency
from src.client.ui.core.instrumented_imgui import imgui
from src.client.ui.core.panel_context import PanelRenderContext
from src.client.ui.core.primitives import UIPrimitives
from src.client.ui.core.shortcut_strip import ShortcutStripRenderer
from src.client.ui.core.template_widgets import TemplateWidgets
from src.client.ui.core.theme import GAMETHEME
from src.client.ui.layouts.template_layout import (
    active_template_layout,
    create_template_layout_session,
    get_template_layout,
    resume_template_layout,
    suspend_template_layout,
    template_child_frame,
    template_style,
    use_template_layout,
)
from src.client.ui.layouts.template_rows import row_layout, template_row
from src.shared.actions import GameAction
from src.shared.shortcut_strip import ShortcutStrip
from src.shared.ui_sdk import (
    AudioPort,
    Commands,
    Frame,
    LayoutSlots,
    Panel,
    PresentationPreferences,
    RowLayout,
    SettingsEditor,
    Snapshot,
    SurfaceDrop,
    TutorialStep,
    UIFeature,
    UIPlan,
    UnitDrop,
    Widgets,
)


@dataclass(frozen=True, slots=True)
class CommandPort:
    player_id: str
    _send: Callable[[GameAction], str]

    def send_action(self, action: GameAction) -> str:
        return self._send(action)


class _Text(Protocol):
    def __call__(
        self,
        label: str,
        /,
        *,
        layout_slot: str | None = None,
        layout_align: str | None = None,
        test_id: str | None = None,
    ) -> None: ...


class _Button(Protocol):
    def __call__(self, label: str, /, *, test_id: str | None = None) -> bool: ...


class _BeginWindow(Protocol):
    def __call__(
        self, title: str, opened: None, flags: int, /, *, test_id: str
    ) -> tuple[bool, bool | None]: ...


class InstrumentedWidgets:
    window = staticmethod(WindowManager.window)
    table = staticmethod(sdk_controls.table)
    choice = staticmethod(sdk_controls.choice)
    combo = staticmethod(sdk_controls.combo)
    input_text = staticmethod(sdk_controls.input_text)
    band_background = staticmethod(sdk_controls.band_background)
    header = staticmethod(UIPrimitives.header)

    def scroll_text(self, anchor: str, value: str, *, test_id: str) -> None:
        with template_child_frame(anchor, test_id=f"{test_id}.viewport") as opened:
            if not opened:
                return
            # A new document or receipt must be readable from the beginning.
            if native.is_window_appearing() or self._scroll_text.get(anchor) != value:
                native.set_scroll_y(0.0)
                self._scroll_text[anchor] = value
            token = suspend_template_layout()
            try:
                native.push_text_wrap_pos(0.0)
                try:
                    cast(_Text, imgui.text_unformatted)(value, test_id=test_id)
                finally:
                    native.pop_text_wrap_pos()
            finally:
                resume_template_layout(token)

    def row_list(
        self,
        anchor: str,
        template: str | RowLayout,
        identities: tuple[str, ...],
        draw: Callable[[int, LayoutSlots], None],
    ) -> None:
        with template_child_frame(anchor, padding=(0, 0), bordered=False) as opened:
            if not opened or not identities:
                return
            clipper = native.ListClipper()
            clipper.begin(len(identities), row_layout(template).height)
            while clipper.step():
                for index in range(clipper.display_start, clipper.display_end):
                    with template_row(template, identities[index]) as row:
                        draw(index, row)

    def ranked_legend(
        self,
        title: str,
        rows: tuple[tuple[str, str, str, float | None, bool], ...],
        colors: tuple[tuple[int, int, int], ...],
        labels: tuple[str, str] | tuple[str, str, str] = ("HIGH", "LOW"),
        *,
        translate: Callable[[str], str] = str,
    ) -> str | None:
        renderer = self.selector.images if self.selector is not None else None
        return ThematicMapLegend(None, flag_renderer=renderer).render_ranked(
            title, rows, colors, labels, translate=translate
        )

    def settings(self) -> None:
        if self.draw_settings is not None:
            self.draw_settings()
        else:
            self.text_disabled("Settings unavailable")

    def meter(self, label: str, pct: float, color: tuple) -> None:
        UIPrimitives.meter(label, pct, color)

    def right_align_text(self, value: str, color: tuple | None = None) -> None:
        UIPrimitives.right_align_text(value, color)

    def viewport_width(self) -> float:
        return native.get_main_viewport().size.x

    def viewport_height(self) -> float:
        return native.get_main_viewport().size.y

    def gap(self, height: float) -> None:
        native.dummy((0, height))

    def open_guide(self, key: str, title: str, steps: tuple[TutorialStep, ...]) -> None:
        if not key or not steps:
            raise ValueError("A guide requires an identifier and steps")
        self.guide = GuidedTutorialWindow(TutorialGuideContent({key: (title, steps)}))
        self.guide.open(key)

    trend = staticmethod(sdk_controls.trend)
    popup = staticmethod(sdk_controls.popup)
    popup_menu = staticmethod(sdk_controls.popup_menu)
    menu_item = staticmethod(UIComposer(GAMETHEME).draw_menu_item)
    submenu = staticmethod(sdk_controls.submenu)
    close_popup = staticmethod(native.close_current_popup)

    def region_preview(
        self, anchor: str, region_ids: tuple[int, ...], *, test_id: str
    ) -> None:
        if self.preview is not None:
            self.preview.draw(anchor, region_ids, test_id)

    @staticmethod
    def adjust_layout(
        anchor: str,
        *,
        y: float = 0,
        height: float | None = None,
        width: float | None = None,
    ) -> None:
        """Adapt this frame's authored coordinates without changing the shared template."""
        layout = active_template_layout()
        if layout is None or layout.layout.component(anchor) is None:
            return
        if y:
            layout.move_subtree(anchor, y=y)
        if height is not None or width is not None:
            layout.resize_component(anchor, height=height, width=width)

    def image_at(self, anchor: str, tag: str) -> None:
        if self.selector is None:
            return
        images = self.selector.images
        root, _, slot = anchor.rpartition("/")
        TemplateWidgets(root).picture(slot, lambda w, h: images.draw_flag(tag, w, h))

    def image_selector(
        self,
        anchor: str,
        image_anchor: str,
        options: tuple[tuple[str, str], ...],
        active: str,
        test_id: str,
    ) -> str | None:
        return (
            self.selector.draw(anchor, image_anchor, options, active, test_id)
            if self.selector
            else None
        )

    def shortcut_strip(
        self, spec: ShortcutStrip, *, disabled: frozenset[int]
    ) -> int | None:
        self.top_height = max(
            self.top_height, get_template_layout(spec.template).height
        )
        return self._shortcut_strip.render(spec, disabled=disabled)

    @staticmethod
    def slots(root: str) -> LayoutSlots:
        return TemplateWidgets(root)

    def panel_meter(
        self,
        panel: str,
        anchor: str,
        fraction: float,
        color: tuple[float, float, float, float],
        test_id: str,
        *,
        tooltip: str | None = None,
    ) -> None:
        """Attach an authored meter to the matching launcher for this frame."""
        session = active_template_layout()
        if session is None:
            return
        root, _, slot = anchor.rpartition("/")

        def draw() -> None:
            pos = native.get_cursor_screen_pos()
            rect = session.rect_for(anchor)
            session.move_subtree(
                anchor,
                x=pos.x - session.window_position[0] - rect.x,
                y=pos.y - session.window_position[1] - rect.y,
            )
            with use_template_layout(session):
                TemplateWidgets(root).segmented_meter(
                    slot, fraction, color, test_id, tooltip=tooltip
                )

        self.panel_meters[panel] = draw

    @contextmanager
    def dock(
        self,
        template: str,
        test_id: str,
        *,
        top_right: bool = False,
        collapsed: bool = False,
        content_origin: tuple[str, float, float] | None = None,
    ) -> Iterator[LayoutSlots | None]:
        """Anchor an authored layout in logical viewport space, as in CentralBar."""
        viewport = native.get_main_viewport()
        layout = get_template_layout(template)
        trim_x = trim_y = 0.0
        if content_origin is not None:
            slot, pad_x, pad_y = content_origin
            component = layout.component(slot)
            if (
                component is None
                or component.parent != template
                or min(pad_x, pad_y) < 0
            ):
                raise ValueError("Expected a direct dock child and nonnegative padding")
            trim_x = max(0.0, component.local_rect.x - pad_x)
            trim_y = max(0.0, component.local_rect.y - pad_y)
        width = min(viewport.size.x, layout.width - trim_x)
        height = min(viewport.size.y, layout.height - trim_y)
        if top_right:
            self.top_height = max(self.top_height, height)
            visible = min(width, 36) if collapsed else width
            origin = (viewport.pos.x + viewport.size.x - visible, viewport.pos.y)
        else:
            self.bottom_width = max(self.bottom_width, width)
            origin = (
                viewport.pos.x + (viewport.size.x - width) / 2,
                viewport.pos.y + max(0, viewport.size.y - height - 8),
            )
        native.set_next_window_pos(origin)
        native.set_next_window_size((width, height))
        flags = native.WindowFlags_
        with template_style():
            expanded, _ = cast(_BeginWindow, imgui.begin)(
                test_id,
                None,
                flags.no_decoration
                | flags.no_move
                | flags.no_scroll_with_mouse
                | flags.no_saved_settings,
                test_id=test_id,
            )
            try:
                if not expanded:
                    yield None
                    return
                pos = native.get_window_pos()
                session = create_template_layout_session(
                    template, (pos.x, pos.y), (width + trim_x, height + trim_y)
                )
                if trim_x or trim_y:
                    session.move_subtree(template, x=-trim_x, y=-trim_y)
                with use_template_layout(session):
                    yield self.slots(template)
            finally:
                cast(Callable[[], None], imgui.end)()

    def function_key(self, number: int) -> bool:
        if number not in range(1, 13) or not native.get_current_context():
            return False
        io = native.get_io()
        if (
            io.want_text_input
            or io.key_ctrl
            or io.key_alt
            or io.key_super
            or native.is_popup_open("", native.PopupFlags_.any_popup_id)
        ):
            return False
        return native.is_key_pressed(native.Key[f"f{number}"], False)

    def __init__(self) -> None:
        self._scroll_text: dict[str, str] = {}
        self.guide: GuidedTutorialWindow | None = None
        self.draw_settings: Callable[[], None] | None = None
        self.preview: sdk_controls.RegionPreview | None = None
        self.selector: sdk_controls.ImageSelector | None = None
        self._shortcut_strip = ShortcutStripRenderer()
        self.top_height = self.bottom_width = 0.0
        self.panel_meters: dict[str, Callable[[], None]] = {}
        self._confirmations: dict[str, DirtyCloseConfirmation] = {}
        self._preferences = SaveConfirmationPreferences()

    def confirm_close(self, test_id: str, message: str) -> bool | None:
        if test_id not in self._confirmations:
            self._confirmations[test_id] = DirtyCloseConfirmation(test_id, message)
        dialog = self._confirmations[test_id]
        decision = dialog.request_close(self._preferences, can_apply=True)
        if decision is None:
            decision = dialog.render(self._preferences, can_apply=True)
        return None if decision is None else decision is CloseDecision.APPLY

    # Keep the authored call site visible to the telemetry facade.
    text = staticmethod(cast(_Text, imgui.text))
    text_disabled = staticmethod(cast(Callable[[str], None], imgui.text_disabled))
    text_wrapped = staticmethod(cast(Callable[[str], None], imgui.text_wrapped))
    same_line = staticmethod(cast(Callable[[], None], imgui.same_line))
    separator = staticmethod(cast(Callable[[], None], imgui.separator))
    small_button = staticmethod(cast(_Button, imgui.small_button))

    currency = staticmethod(format_signed_currency)

    def layout_text(self, component: str, text: str, *, right: bool = False) -> None:
        self.text(text, layout_slot=component, layout_align="right" if right else None)

    def button(
        self,
        label: str,
        *,
        test_id: str,
        enabled: bool = True,
        size: tuple[float, float] | None = None,
    ) -> bool:
        native.begin_disabled(not enabled)
        native.push_style_color(
            native.Col_.button,
            GAMETHEME.colors.interaction_active if enabled else (0, 0, 0, 0),
        )
        try:
            return (
                UIPrimitives.button(label, test_id=test_id, size=size, enabled=enabled)
                and enabled
            )
        finally:
            native.pop_style_color()
            native.end_disabled()

    def layout_cursor(self, anchor: str, *, x: float = 0, y: float = 0) -> None:
        layout = active_template_layout()
        if layout is not None and layout.layout.component(anchor) is not None:
            rect = layout.rect_for(anchor)
            left, top = layout.window_position
            native.set_cursor_screen_pos(
                native.ImVec2(left + rect.x + x, top + rect.y + y)
            )

    def allocation_meter(
        self, label: str, value: float, *, test_id: str, anchor: str, enabled: bool
    ) -> tuple[bool, float]:
        """Preserve the authored two-sided meter and its midpoint snap."""
        native.begin_disabled(not enabled)
        try:
            UIPrimitives.invisible_button(
                (162.0, 16.0),
                test_id=test_id,
                label=label,
                enabled=enabled,
                layout_slot=anchor,
            )
        finally:
            native.end_disabled()
        alloc_pct = value
        p = native.get_item_rect_min()
        max_p = native.get_item_rect_max()
        slider_w = float(max_p.x - p.x)
        slider_h = float(max_p.y - p.y)
        if native.is_item_active():
            mouse_x = native.get_io().mouse_pos.x
            new_pct = max(0.0, min((mouse_x - p.x) / max(1.0, slider_w), 1.0))
            if 0.48 <= new_pct <= 0.52:
                new_pct = 0.5
            alloc_pct = new_pct

        draw_list = native.get_window_draw_list()
        mid_x = p.x + slider_w * 0.5
        alloc_x = p.x + slider_w * alloc_pct
        draw_list.add_rect_filled(
            p, (mid_x, p.y + slider_h), native.get_color_u32((0.2, 0.05, 0.05, 1.0))
        )
        draw_list.add_rect_filled(
            (mid_x, p.y),
            (p.x + slider_w, p.y + slider_h),
            native.get_color_u32((0.05, 0.15, 0.05, 1.0)),
        )
        if alloc_pct < 0.5:
            draw_list.add_rect_filled(
                (alloc_x, p.y),
                (mid_x, p.y + slider_h),
                native.get_color_u32((0.8, 0.15, 0.15, 1.0)),
            )
        elif alloc_pct > 0.5:
            draw_list.add_rect_filled(
                (mid_x, p.y),
                (alloc_x, p.y + slider_h),
                native.get_color_u32((0.2, 0.7, 0.2, 1.0)),
            )
        draw_list.add_line(
            (mid_x, p.y - 3),
            (mid_x, p.y + slider_h + 3),
            native.get_color_u32((0.4, 0.4, 0.4, 1.0)),
            2.0,
        )
        draw_list.add_rect(
            p,
            (p.x + slider_w, p.y + slider_h),
            native.get_color_u32((0.0, 0.0, 0.0, 1.0)),
        )
        draw_list.add_rect_filled(
            (alloc_x - 2, p.y - 2),
            (alloc_x + 2, p.y + slider_h + 2),
            native.get_color_u32((0.9, 0.9, 0.9, 1.0)),
        )
        draw_list.add_rect(
            (alloc_x - 2, p.y - 2),
            (alloc_x + 2, p.y + slider_h + 2),
            native.get_color_u32((0.0, 0.0, 0.0, 1.0)),
        )
        return enabled and alloc_pct != value, alloc_pct

    def slider_float(
        self,
        label: str,
        value: float,
        minimum: float,
        maximum: float,
        format_string: str,
        *,
        test_id: str,
        enabled: bool,
        width: float,
        anchor: str,
        offset: float = 0,
    ) -> tuple[bool, float]:
        self.layout_cursor(anchor, x=offset)
        native.set_next_item_width(width)
        native.begin_disabled(not enabled)
        try:
            return UIPrimitives.slider_float(
                label,
                value,
                minimum,
                maximum,
                format_string,
                test_id=test_id,
                enabled=enabled,
            )
        finally:
            native.end_disabled()

    def map_line(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        color: int,
        width: float = 1.0,
    ) -> None:
        native.get_background_draw_list().add_line(
            native.ImVec2(*start), native.ImVec2(*end), color, width
        )


@dataclass
class HostedPanel:
    panel: Panel
    host: ModuleUI

    def __post_init__(self) -> None:
        if not callable(getattr(self.panel, "render", None)):
            raise TypeError("Panel factory must return a renderable panel")

    @property
    def request_close(self) -> Callable[[], object] | None:
        # PanelManager uses the same dirty-close path for navigation and shortcuts.
        close = getattr(self.panel, "request_close", None)
        return close if callable(close) else None

    def render(self, state: Snapshot, context: PanelRenderContext) -> bool:
        return self.panel.render(state, self.host.frame(context))


class ModuleUI:
    preferences: PresentationPreferences = PresentationPreferences()
    activated_unit_id: str | None = None
    activated_battle_id: str | None = None
    unit_drop: UnitDrop | None = None
    item_drop: Callable[[], SurfaceDrop | None] | None = None
    settings_editor: SettingsEditor | None = None
    audio: AudioPort | None = None
    resolved_audio_dir: Path | None = None
    toggle_checkpoint_save: Callable[[Callable[[str], None]], None] | None = None

    def __init__(
        self,
        plan: UIPlan,
        manager: PanelManager,
        commands: Commands,
        widgets: Widgets | None = None,
        *,
        reserved_keys: tuple[str, ...] = (),
    ):
        self.manager = manager
        self.commands = CommandPort(commands.player_id, commands.send_action)
        self.widgets = widgets or InstrumentedWidgets()
        features = plan.compose()
        self.features = tuple(
            f for f in features if f.hud or f.navigation or f.map_overlay
        )
        self.image_directory = next(
            (f.image_directory for f in features if f.image_directory), None
        )
        self.layout_directory = next(
            (f.layout_directory for f in features if f.layout_directory), None
        )
        self.audio_directory = next(
            (f.audio_directory for f in features if f.audio_directory), None
        )
        self.target: tuple[str, bool] | None = None
        self.selected_unit_id: str | None = None
        self.selected_unit_ids: frozenset[str] = frozenset()
        self.show_message: Callable[[str, str], None] | None = None
        self.toggle_checkpoint_load: Callable[[], None] | None = None
        self.focus_point: Callable[[float, float], None] = lambda *_: None
        self.select_region: Callable[[int], None] = lambda _: None
        self.menu_requested = False
        self.provides_menu = any(f.provides_menu and f.hud for f in features)
        self.toggle_bar = (
            ToggleBar(manager)
            if any(
                panel.icon and panel.show_in_toggle_bar
                for f in features
                for panel in f.panels
            )
            else None
        )
        self.navigation = tuple(item for f in features for item in f.navigation)
        self.context_actions = tuple(
            f.context_actions for f in features if f.context_actions
        )
        self.shortcuts: dict[str, str] = {}
        self._register_panels(features, reserved_keys)

    def _register_panels(
        self, features: tuple[UIFeature, ...], reserved_keys: tuple[str, ...]
    ) -> None:
        manager = self.manager
        existing = manager.get_entries()
        ids = {entry.id for entry in existing}
        keys = {entry.hotkey.lower() for entry in existing}
        keys.update(key.lower() for key in reserved_keys)
        specs = []
        for feature in features:
            for panel in feature.panels:
                if panel.id in ids:
                    raise ValueError(f"Panel already registered: {panel.id}")
                if panel.hotkey:
                    key = panel.hotkey.lower()
                    if (
                        key in keys
                        or len(key) != 1
                        or key not in "abcdefghijklmnopqrstuvwxyz"
                    ):
                        raise ValueError(f"Unavailable shortcut: {key}")
                    self.shortcuts[key] = panel.id
                specs.append(
                    PanelSpec(
                        id=panel.id,
                        title=panel.title,
                        category=panel.category,
                        hotkey=panel.hotkey,
                        icon=panel.icon,
                        color=panel.color or (1, 1, 1, 1),
                        default_visible=panel.default_visible,
                        show_in_toggle_bar=panel.show_in_toggle_bar,
                        factory=lambda factory=panel.factory: HostedPanel(
                            factory(), self
                        ),
                    )
                )
        # A failing factory must not leave a half-installed set of panels.
        prepared = [(spec, spec.factory()) for spec in specs]
        for spec, instance in prepared:
            manager.register_spec(spec, instance=instance)

    def open_panel(self, panel_id: str) -> None:
        self.manager.set_visible(panel_id, True)

    def request_menu(self) -> None:
        self.menu_requested = True

    def select_target(self, tag: str, own: bool) -> None:
        self.target = (tag, own)

    def clear_unit_selection(self) -> None:
        self.unit_drop = None
        self.selected_unit_id = None
        self.selected_unit_ids = frozenset()
        self.activated_unit_id = None

    def frame(self, context: PanelRenderContext) -> Frame:
        tag, own = self.target or (context.target_tag, context.is_own_country)
        return Frame(
            self.widgets,
            self.commands,
            self.open_panel,
            tag,
            own,
            context.selected_region_id,
            None,
            self.request_menu,
            lambda key: any(e.id == key for e in self.manager.get_entries()),
            self.manager.is_visible,
            self.manager.toggle,
            self.select_target,
            self.focus_point,
            self.selected_unit_id,
            self.toggle_checkpoint_load,
            self.selected_unit_ids,
            self.show_message,
            toggle_checkpoint_save=self.toggle_checkpoint_save,
            ctrl_down=native.get_current_context() is not None
            and native.get_io().key_ctrl,
            activated_unit_id=(
                self.activated_unit_id
                if self.activated_unit_id in self.selected_unit_ids
                else None
            ),
            clear_unit_selection=self.clear_unit_selection,
            activated_battle_id=self.activated_battle_id,
            unit_drop=self.unit_drop,
            item_drop=self.item_drop,
            settings_editor=self.settings_editor,
            audio=self.audio,
            audio_directory=self.resolved_audio_dir,
            preferences=self.preferences,
        )

    def render_frame(self, state: Snapshot, context: PanelRenderContext) -> None:
        self.render(state, context)
        self.manager.render_all(state, context)
        if (
            isinstance(self.widgets, InstrumentedWidgets)
            and self.widgets.guide is not None
        ):
            self.widgets.guide.render(self.manager.is_visible)
            if not self.widgets.guide.is_open:
                self.widgets.guide = None

    def render(self, state: Snapshot, context: PanelRenderContext) -> None:
        self._shortcuts()
        if isinstance(self.widgets, InstrumentedWidgets):
            self.widgets.top_height = self.widgets.bottom_width = 0.0
            self.widgets.panel_meters.clear()
        frame = self.frame(context)
        # All HUD contributions see the same activation for one render.
        self.activated_unit_id = None
        self.activated_battle_id = None
        self.unit_drop = None
        for feature in self.features:
            if feature.map_overlay:
                feature.map_overlay(state, frame)
            if feature.hud:
                feature.hud(state, frame)
        if (
            self.toggle_bar
            and isinstance(self.widgets, InstrumentedWidgets)
            and native.get_current_context()
        ):
            self.toggle_bar.render(
                bottom_width=self.widgets.bottom_width,
                top_height=self.widgets.top_height,
                below_icons=self.widgets.panel_meters,
            )
        if self.navigation:
            with self.widgets.window(
                "Navigation###engine.navigation",
                x=8,
                y=70,
                w=210,
                h=160,
                closable=False,
                test_id="engine.navigation",
            ) as opened:
                if opened:
                    for item in self.navigation:
                        if self.widgets.small_button(item.title):
                            self.open_panel(item.panel_id)

    def render_context(
        self,
        state: Snapshot,
        target: str,
        own: bool,
        region: int | None,
        pointer: tuple[float, float] | None = None,
        *,
        context_unit_id: str | None = None,
        context_geo: tuple[float, float] | None = None,
    ) -> None:
        frame = Frame(
            self.widgets,
            self.commands,
            self.open_panel,
            target,
            own,
            region,
            pointer,
            selected_unit_id=self.selected_unit_id,
            toggle_checkpoint_load=self.toggle_checkpoint_load,
            toggle_checkpoint_save=self.toggle_checkpoint_save,
            selected_unit_ids=self.selected_unit_ids,
            show_message=self.show_message,
            context_unit_id=context_unit_id,
            context_geo=context_geo,
            preferences=self.preferences,
            panel_visible=self.manager.is_visible,
            toggle_panel=self.manager.toggle,
            clear_unit_selection=self.clear_unit_selection,
            select_region=self.select_region,
            select_target=self.select_target,
            focus_point=self.focus_point,
        )
        for draw in self.context_actions:
            draw(state, frame)

    def _shortcuts(self) -> None:
        # Recording widgets can render outside a window during command tests.
        if self.shortcuts and native.get_current_context() is not None:
            io = native.get_io()
            if not (
                io.want_text_input
                or io.key_ctrl
                or io.key_alt
                or io.key_super
                or native.is_popup_open("", native.PopupFlags_.any_popup_id)
            ):
                for key, panel_id in self.shortcuts.items():
                    if native.is_key_pressed(native.Key[key], False):
                        self.manager.toggle(panel_id)
