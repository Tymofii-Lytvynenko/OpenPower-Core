"""Sliding right dock extracted from SystemBar for module-owned template shortcuts."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol, cast

from imgui_bundle import imgui as native

from src.client.ui.components.shared.slide_transition import SlideTransition
from src.client.ui.core.instrumented_imgui import imgui
from src.client.ui.core.template_widgets import TemplateWidgets
from src.client.ui.core.theme import GAMETHEME
from src.client.ui.layouts.template_layout import (
    create_template_layout_session,
    get_template_layout,
    template_style,
    use_template_layout,
)
from src.shared.shortcut_strip import ShortcutStrip


class _Begin(Protocol):
    def __call__(
        self, title: str, opened: None, flags: int, /, *, test_id: str
    ) -> tuple[bool, bool | None]: ...


@dataclass(slots=True)
class _DockState:
    expanded: bool = True
    slide: SlideTransition = field(default_factory=SlideTransition)

    def visible_width(self, now: float, width: float, collapsed: float) -> float:
        self.slide.advance(now)
        if not self.slide.active:
            self.slide.snap(width if self.expanded else collapsed)
        return min(width, self.slide.value)


class ShortcutStripRenderer:
    """The widget owner scopes animation state to one gameplay view."""

    def __init__(self) -> None:
        self._docks: dict[str, _DockState] = {}

    def render(self, spec: ShortcutStrip, *, disabled: frozenset[int]) -> int | None:
        if spec.test_id not in self._docks:
            self._docks[spec.test_id] = _DockState()
        state = self._docks[spec.test_id]
        viewport = native.get_main_viewport()
        layout = get_template_layout(spec.template)
        width = min(float(layout.width), viewport.size.x)
        collapsed = min(spec.collapsed_width, width)
        now = native.get_time()
        visible = state.visible_width(now, width, collapsed)
        native.set_next_window_pos(
            (viewport.pos.x + viewport.size.x - visible, viewport.pos.y)
        )
        native.set_next_window_size((visible, float(layout.height)))
        flags = native.WindowFlags_
        with template_style():
            native.push_style_var(native.StyleVar_.window_padding, (0.0, 0.0))
            try:
                opened, _ = cast(_Begin, imgui.begin)(
                    spec.window,
                    None,
                    flags.no_decoration
                    | flags.no_move
                    | flags.no_saved_settings
                    | flags.no_scroll_with_mouse
                    | flags.no_background,
                    test_id=spec.test_id,
                )
            finally:
                native.pop_style_var()
            try:
                if not opened:
                    return None
                position = native.get_window_pos()
                # Clip the window during animation, but keep authored slot positions fixed.
                session = create_template_layout_session(
                    spec.template,
                    (position.x, position.y),
                    (float(layout.width), float(layout.height)),
                )
                with use_template_layout(session):
                    ui = TemplateWidgets(spec.template)
                    ui.frame("")
                    changed, state.expanded = ui.toggle(
                        spec.toggle_slot,
                        state.expanded,
                        spec.toggle_id,
                        icon="‹" if state.expanded else "›",
                        color=GAMETHEME.colors.accent,
                        tooltip="Collapse system shortcuts"
                        if state.expanded
                        else "Expand system shortcuts",
                    )
                    if changed:
                        state.slide.begin(width if state.expanded else collapsed, now)
                    elif state.expanded or state.slide.active:
                        return _buttons(ui, spec, disabled)
                    return None
            finally:
                cast(Callable[[], None], imgui.end)()


def _buttons(
    ui: TemplateWidgets, spec: ShortcutStrip, disabled: frozenset[int]
) -> int | None:
    selected = None
    for slot in spec.slots:
        enabled = slot.key not in disabled
        clicked = ui.button(
            slot.button_slot,
            f"F{slot.key}",
            slot.test_id,
            enabled=enabled,
            dynamic_enabled=True,
            tooltip=slot.tooltip,
        )
        if clicked and enabled:
            selected = slot.key
        ui.text(
            slot.label_slot,
            slot.caption,
            font_size=10.0,
            color=GAMETHEME.colors.text_main if enabled else GAMETHEME.colors.text_dim,
            test_id=slot.label_test_id,
        )
    return selected
