"""Session-owned bindings for authored presentation controls."""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager, nullcontext
from math import isfinite
from pathlib import Path
from typing import Protocol, cast

from imgui_bundle import imgui as native

from src.client.renderers.country_region_map import (
    CountryMapTexture,
    CountryRegionMapTextureCache,
)
from src.client.renderers.flag_renderer import FlagRenderer
from src.client.ui.components.hud.country_selector import CountryOption, CountrySelector
from src.client.ui.core.instrumented_imgui import imgui
from src.client.ui.core.primitives import UIPrimitives
from src.client.ui.core.template_widgets import TemplateWidgets
from src.client.ui.core.theme import GAMETHEME
from src.client.ui.layouts.template_layout import (
    active_template_layout,
    template_child_frame,
)
from src.core.map_data import RegionMapData


class _InstrumentedControls(Protocol):
    """Signatures of the dynamically wrapped ImGui controls used by tables."""

    def begin_popup(self, label: str, *, test_id: str) -> bool: ...
    def end_popup(self) -> None: ...
    def begin_menu(self, label: str, *, test_id: str) -> bool: ...
    def end_menu(self) -> None: ...
    def menu_item(
        self, label: str, shortcut: str, selected: bool, enabled: bool, *, test_id: str
    ) -> tuple[bool, bool]: ...
    def small_button(self, label: str, *, test_id: str) -> bool: ...
    def combo(
        self, label: str, index: int, items: list[str], *, test_id: str
    ) -> tuple[bool, int]: ...
    def input_text(
        self, label: str, value: str, *, test_id: str, layout_slot: str | None = None
    ) -> tuple[bool, str]: ...
    def selectable(
        self, label: str, selected: bool, flags: int, *, test_id: str
    ) -> tuple[bool, bool]: ...


_controls = cast(_InstrumentedControls, imgui)


def trend(
    anchor: str,
    points: tuple[tuple[int, float], ...],
    start: int,
    end: int,
    *,
    step: bool,
    test_id: str,
    value_range: tuple[float, float] | None = None,
) -> None:
    """Plot observed samples on an automatic or fixed vertical scale."""
    if value_range is not None:
        low, high = value_range
        if not (isfinite(low) and isfinite(high) and low < high):
            raise ValueError("Expected finite increasing chart bounds")
    with template_child_frame(anchor, bordered=False, test_id=test_id) as shown:
        if not shown:
            return
        draw = native.get_window_draw_list()
        x, y = native.get_cursor_screen_pos()
        w, h = native.get_content_region_avail()
        draw.add_rect_filled(
            (x, y), (x + w, y + h), native.get_color_u32((0.035, 0.045, 0.055, 0.94))
        )
        for fraction in (0.25, 0.5, 0.75):
            line = y + h * fraction
            draw.add_line(
                (x, line), (x + w, line), native.get_color_u32((0.4, 0.5, 0.6, 0.25))
            )
        if not points:
            native.text_disabled("No historical samples in this range.")
            return
        if value_range is None:
            values = [value for _, value in points]
            low, high = min(values), max(values)
        else:
            low, high = value_range
        color = native.get_color_u32(GAMETHEME.colors.accent)
        previous = None
        for at, value in points:
            px = x + 5 + (w - 10) * max(0, min(1, (at - start) / max(1, end - start)))
            ratio = (value - low) / (high - low) if high > low else 0.5
            py = y + h - 9 - (h - 18) * max(0.0, min(1.0, ratio))
            if previous is not None:
                if step:
                    draw.add_line(previous, (px, previous[1]), color, 2.0)
                    previous = (px, previous[1])
                draw.add_line(previous, (px, py), color, 2.0)
            draw.add_circle_filled((px, py), 2.0, color)
            previous = (px, py)


@contextmanager
def popup(test_id: str, opened: bool) -> Iterator[bool]:
    if opened:
        native.open_popup(test_id)
    visible = _controls.begin_popup(test_id, test_id=test_id)
    try:
        yield visible
    finally:
        if visible:
            _controls.end_popup()


def popup_menu(
    test_id: str, opened: bool, items: tuple[tuple[str, str], ...]
) -> str | None:
    with popup(test_id, opened) as visible:
        if visible:
            for key, label in items:
                if _controls.small_button(f"{label}##{key}", test_id=key):
                    native.close_current_popup()
                    return key
    return None


def submenu(
    label: str,
    items: tuple[tuple[str, str], ...],
    *,
    test_id: str,
    selected: str | None = None,
    children: Mapping[str, tuple[tuple[str, str], ...]] | None = None,
) -> str | None:
    if not items or not _controls.begin_menu(label, test_id=test_id):
        return None
    try:
        for key, title in items:
            if children is not None and key in children:
                choice = submenu(title, children[key], test_id=key, selected=selected)
                if choice is not None:
                    return choice
                continue
            if _controls.menu_item(title, "", selected == key, True, test_id=key)[0]:
                return key
    finally:
        _controls.end_menu()
    return None


class RegionPreview:
    """One live preview per view, sharing its authoritative picking raster."""

    def __init__(self, data: RegionMapData):
        self.data = data
        self.cache = CountryRegionMapTextureCache(max_entries=1)
        self.texture: CountryMapTexture | None = None

    def release(self) -> None:
        if self.texture is not None:
            delete = getattr(cast(object, self.texture.gl_obj), "delete", None)
            if callable(delete):
                delete()
            self.texture = None

    def draw(self, anchor: str, ids: tuple[int, ...], test_id: str) -> None:
        with template_child_frame(anchor) as visible:
            if not visible:
                return
            if not ids:
                native.text_disabled("No region map")
                return
            texture = self.cache.get_texture(self.data, ids)
            if texture is not self.texture:
                self.release()
                self.texture = texture
            if texture is None:
                native.text_disabled("No region map")
                return
            w, h = native.get_content_region_avail()
            scale = min((w - 14) / texture.width, (h - 14) / texture.height)
            if scale > 0:
                width, height = texture.width * scale, texture.height * scale
                x, y = native.get_cursor_pos()
                native.set_cursor_pos((x + (w - width) / 2, y + (h - height) / 2))
                self.cache.draw_texture(texture, width, height, test_id=test_id)


def choice(test_id: str, items: Sequence[str], index: int) -> int:
    return combo("##" + test_id, index, tuple(items), test_id=test_id)[1]


def combo(
    label: str, current_index: int, items: tuple[str, ...], *, test_id: str
) -> tuple[bool, int]:
    return _controls.combo(label, current_index, list(items), test_id=test_id)


def input_text(
    label: str, value: str, *, test_id: str, anchor: str | None = None
) -> tuple[bool, str]:
    if anchor is not None:
        return _controls.input_text(label, value, test_id=test_id, layout_slot=anchor)
    return _controls.input_text(label, value, test_id=test_id)


def _table_row(row: tuple[str, ...], key: str) -> bool:
    native.table_next_row()
    native.table_set_column_index(0)
    selected = _controls.selectable(
        f"{row[0]}##{key}",
        False,
        native.SelectableFlags_.span_all_columns,
        test_id=key,
    )
    for j, value in enumerate(row[1:], 1):
        native.table_set_column_index(j)
        native.text_unformatted(str(value))
    return selected[0]


def _table_body(
    test_id: str,
    headers: tuple[str, ...],
    rows: tuple[tuple[str, ...], ...],
    height: float,
    row_ids: tuple[str, ...],
) -> int | None:
    flags = native.TableFlags_
    if not native.begin_table(
        test_id,
        len(headers),
        flags.borders_inner_v
        | flags.row_bg
        | flags.resizable
        # Body resize handles can steal even a full-row selectable's midpoint
        # as column widths change with font metrics. Keep resizing in headers.
        | flags.no_borders_in_body
        | flags.scroll_y
        | flags.scroll_x,
        (0, height),
    ):
        return None
    try:
        native.table_setup_scroll_freeze(0, 1)
        for header in headers:
            native.table_setup_column(header)
        native.table_headers_row()
        clipper = native.ListClipper()
        clipper.begin(len(rows))
        clicked = None
        while clipper.step():
            for i in range(clipper.display_start, clipper.display_end):
                key = row_ids[i] if row_ids else f"{test_id}.{i}"
                if _table_row(rows[i], key):
                    clicked = i
        return clicked
    finally:
        native.end_table()


def table(
    test_id: str,
    headers: tuple[str, ...],
    rows: tuple[tuple[str, ...], ...],
    *,
    anchor: str | None = None,
    height: float = 180,
    row_ids: tuple[str, ...] = (),
) -> int | None:
    if any(len(row) != len(headers) for row in rows):
        raise ValueError("Each row must match the table headers")
    if row_ids and len(rows) != len(row_ids):
        raise ValueError("Supply a row identifier for every row")
    if not headers:
        return None
    with (
        template_child_frame(anchor, bordered=False) if anchor else nullcontext(True)
    ) as opened:
        if opened:
            return _table_body(
                test_id, headers, rows, 0.0 if anchor else height, row_ids
            )
    return None


def band_background(divider: str) -> None:
    """CentralBar's original divider sits three pixels above the ticker."""
    layout = active_template_layout()
    if layout is None:
        return
    x, y = layout.window_position
    width, height = native.get_window_size()
    split = y + layout.rect_for(divider).y - 3
    draw = native.get_window_draw_list()
    draw.add_rect_filled(
        (x, y),
        (x + width, y + height),
        native.get_color_u32((0.055, 0.065, 0.065, 0.97)),
    )
    draw.add_rect_filled(
        (x, split),
        (x + width, y + height),
        native.get_color_u32((0.025, 0.03, 0.03, 0.98)),
    )
    draw.add_rect(
        (x, y),
        (x + width, y + height),
        native.get_color_u32((0.48, 0.50, 0.49, 1.0)),
        thickness=1.0,
    )
    draw.add_line(
        (x, split), (x + width, split), native.get_color_u32((0.38, 0.4, 0.39, 1.0))
    )


class ImageSelector:
    def __init__(self, directory: Path):
        self.images = FlagRenderer(flags_dir=directory)
        self.popup = CountrySelector(self.images)
        self._items: tuple[tuple[str, str], ...] = ()
        self._options: tuple[CountryOption, ...] = ()

    def draw(
        self,
        anchor: str,
        image_anchor: str,
        options: tuple[tuple[str, str], ...],
        active: str,
        test_id: str,
    ) -> str | None:
        if self._items != options:
            self._options = tuple(CountryOption(key, title) for key, title in options)
            self._items = options
        root, _, slot = anchor.rpartition("/")
        ui = TemplateWidgets(root)
        ui.picture(
            image_anchor.removeprefix(root + "/"),
            lambda w, h: self.images.draw_flag(active, w, h),
        )
        name = next((opt.name for opt in self._options if opt.tag == active), active)
        rect = ui.rect(slot)
        if rect is None:
            return None
        display = UIPrimitives.fit_text(name, rect.width - 24)
        if ui.button(slot, display + " \uf0d8", test_id, tooltip=name):
            lo, hi = native.get_item_rect_min(), native.get_item_rect_max()
            self.popup.open((lo.x, hi.y), hi.x - lo.x)
        return self.popup.render_options(self._options, active) or active
