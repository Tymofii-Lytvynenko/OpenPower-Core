"""Compose repeated template rows using the same anchor placement as source windows."""

import json
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from src.client.ui.core.instrumented_imgui import imgui
from src.client.ui.core.template_widgets import TemplateWidgets
from src.client.ui.layouts.template_layout import (
    TemplateComponent,
    TemplateLayoutSession,
    TemplateRect,
    TemplateWindowLayout,
    get_layout_directory,
    register_layout_cache_clear,
    use_template_layout,
)
from src.shared.ui_sdk import RowLayout


def _component_kind(component_type: str) -> str:
    normalized = component_type.casefold()
    if normalized.startswith("btn") or "button" in normalized:
        return "button"
    if "toggl" in normalized or "check" in normalized:
        return "toggle"
    # REFERENCE row controls use custom names such as cboBlackArrowUp; leaving those
    # classified as labels makes the combo fall back to ImGui flow placement.
    if normalized.startswith("cbo") or "combo" in normalized:
        return "combobox"
    return "label"


def _module_layout(row: RowLayout) -> TemplateWindowLayout:
    components = []
    slots = {slot.path: slot for slot in row.slots}
    for index, slot in enumerate(row.slots):
        path = f"{row.name}/{slot.path}"
        parent, _, name = path.rpartition("/")
        rect = TemplateRect(slot.x, slot.y, slot.width, slot.height)
        # The layout session accumulates local offsets through parent frames.
        # Module declarations already include those offsets in row coordinates.
        container = slots.get(slot.path.rpartition("/")[0])
        local = (
            TemplateRect(slot.x - container.x, slot.y - container.y, slot.width, slot.height)
            if container is not None
            else rect
        )
        components.append(
            TemplateComponent(
                path=path,
                component_id=name,
                kind="label",
                component_type="",
                parent=parent,
                order=index,
                sequence=index,
                z_order=None,
                rect=rect,
                local_rect=local,
                anchor="",
                text_token="",
                tooltip_token="",
                enabled=True,
                visible=True,
            )
        )
    return TemplateWindowLayout(row.name, row.width, row.height, (), tuple(components))


@lru_cache(maxsize=128)
def row_layout(name: str | RowLayout) -> TemplateWindowLayout:
    if isinstance(name, RowLayout):
        return _module_layout(name)
    directory = get_layout_directory()
    if directory is None:
        raise KeyError(f"No declarative UI layout directory configured for row {name!r}.")
    rows_path = directory / "ui_rows.json"
    if not rows_path.is_file():
        raise KeyError(f"No ui_rows.json found in {directory} for row {name!r}.")
    raw = json.loads(rows_path.read_text(encoding="utf-8"))[name]
    props = raw["properties"]
    components = []

    def visit(child, parent_path, order):
        p = child["properties"]
        rect = TemplateRect(
            *(float(p.get(key) or 0) for key in ("Left", "Top", "Width", "Height"))
        )
        path = parent_path + "/" + child["name"]
        offset_x, offset_y = p.get("TextOffset", "0, 0").split(",")
        components.append(
            TemplateComponent(
                path=path,
                component_id=child["name"],
                kind=_component_kind(child["type"]),
                component_type=child["type"],
                parent=parent_path,
                order=order,
                sequence=len(components),
                z_order=None,
                rect=rect,
                local_rect=rect,
                anchor=p.get("Anchor", ""),
                text_token=p.get("Text", ""),
                tooltip_token=p.get("ToolTipText", ""),
                enabled=p.get("Enabled", "True") == "True",
                visible=p.get("Visible", "True") == "True",
                text_align=p.get("TextAlign", ""),
                text_offset=(float(offset_x), float(offset_y)),
                font_size=float(p["FontSize"]) if p.get("FontSize") else None,
            )
        )
        for child_order, nested in enumerate(child.get("children", [])):
            visit(nested, path, child_order)

    for index, child in enumerate(raw["children"]):
        visit(child, name, index)
    return TemplateWindowLayout(
        name, int(props["Width"]), int(props["Height"]), (), tuple(components)
    )


register_layout_cache_clear(row_layout.cache_clear)


@contextmanager
def template_row(name: str | RowLayout, identity, *, width: float | None = None):
    layout = row_layout(name)
    row_width = (
        layout.width if width is None else min(layout.width, max(1.0, float(width)))
    )
    horizontal_scale = row_width / layout.width
    start = imgui.get_cursor_screen_pos()
    # The child cursor already includes scrolling; the shared placement session
    # subtracts it, so restore the virtual origin once to avoid double scrolling.
    session = TemplateLayoutSession(
        layout,
        (start.x + imgui.get_scroll_x(), start.y + imgui.get_scroll_y()),
        (layout.width, layout.height),
    )
    if horizontal_scale < 1.0:
        session.scale_subtree_x(layout.template, horizontal_scale)
    imgui.push_id(str(identity))
    imgui.push_style_var(imgui.StyleVar_.frame_padding, (3, 2))
    imgui.push_style_var(imgui.StyleVar_.item_spacing, (0, 0))
    try:
        with use_template_layout(session):
            yield TemplateWidgets(layout.template)
    finally:
        imgui.set_cursor_screen_pos(start)
        imgui.dummy((row_width, layout.height))
        imgui.pop_style_var(2)
        imgui.pop_id()
