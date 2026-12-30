"""Synthetic declarative UI layout fixtures for engine unit tests."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from src.client.ui.layouts.template_layout import set_layout_directory


def rect_dict(x: float, y: float, width: float, height: float) -> dict[str, float]:
    return {"x": float(x), "y": float(y), "width": float(width), "height": float(height)}


def component_dict(
    path: str,
    component_id: str,
    *,
    parent: str = "",
    kind: str = "frame",
    component_type: str | None = None,
    rect: tuple[float, float, float, float] = (0, 0, 100, 20),
    local_rect: tuple[float, float, float, float] | None = None,
    order: int = 0,
    sequence: int = 0,
    z_order: int | None = None,
    anchor: str = "top,left",
    text_token: str = "",
    tooltip_token: str = "",
    enabled: bool = True,
    visible: bool = True,
    text_align: str = "",
    text_offset: tuple[float, float] = (0.0, 0.0),
    font_size: float | None = None,
    tab_layout: Mapping[str, object] | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "path": path,
        "id": component_id,
        "kind": kind,
        "type": component_type or kind,
        "parent": parent,
        "order": order,
        "sequence": sequence,
        "z_order": z_order,
        "rect": rect_dict(*rect),
        "local_rect": rect_dict(*(local_rect or rect)),
        "anchor": anchor,
        "text_token": text_token,
        "tooltip_token": tooltip_token,
        "enabled": enabled,
        "visible": visible,
        "text_align": text_align,
        "text_offset": [float(text_offset[0]), float(text_offset[1])],
        "font_size": font_size,
    }
    if tab_layout is not None:
        payload["tab_layout"] = dict(tab_layout)
    return payload


def window_dict(
    width: float,
    height: float,
    components: list[dict[str, object]],
    *,
    sections: list[dict[str, object]] | None = None,
) -> dict[str, object]:
    return {
        "width": float(width),
        "height": float(height),
        "sections": sections or [],
        "components": components,
    }


def write_synthetic_layouts(
    directory: Path,
    *,
    windows: Mapping[str, Mapping[str, object]] | None = None,
    rows: Mapping[str, Mapping[str, object]] | None = None,
    by_test_id: Mapping[str, str] | None = None,
    by_title: Mapping[str, str] | None = None,
    component_template_sizes: Mapping[str, tuple[float, float] | list[float] | Mapping[str, float]] | None = None,
) -> Path:
    """Write synthetic ui_layouts.json and ui_rows.json files into directory."""
    directory.mkdir(parents=True, exist_ok=True)
    normalized_windows = {
        name: {"template": name, **dict(spec)}
        for name, spec in (windows or {}).items()
    }
    normalized_sizes: dict[str, dict[str, float]] = {}
    for name, size in (component_template_sizes or {}).items():
        if isinstance(size, Mapping):
            normalized_sizes[name] = {
                "width": float(size["width"]),
                "height": float(size["height"]),
            }
        else:
            normalized_sizes[name] = {
                "width": float(size[0]),
                "height": float(size[1]),
            }
    layouts_payload = {
        "schema_version": 1,
        "reference_viewport": [1280, 720],
        "window_template_by_test_id": dict(by_test_id or {}),
        "window_template_by_title": dict(by_title or {}),
        "component_template_sizes": normalized_sizes,
        "windows": normalized_windows,
    }
    (directory / "ui_layouts.json").write_text(
        json.dumps(layouts_payload), encoding="utf-8"
    )
    (directory / "ui_rows.json").write_text(
        json.dumps(dict(rows or {})), encoding="utf-8"
    )
    return directory


@contextmanager
def configured_synthetic_layouts(
    directory: Path,
    *,
    windows: Mapping[str, Mapping[str, object]] | None = None,
    rows: Mapping[str, Mapping[str, object]] | None = None,
    by_test_id: Mapping[str, str] | None = None,
    by_title: Mapping[str, str] | None = None,
    component_template_sizes: Mapping[str, list[float]] | None = None,
) -> Iterator[Path]:
    """Temporarily point the engine layout loader at synthetic test fixtures."""
    write_synthetic_layouts(
        directory,
        windows=windows,
        rows=rows,
        by_test_id=by_test_id,
        by_title=by_title,
        component_template_sizes=component_template_sizes,
    )
    set_layout_directory(directory)
    try:
        yield directory
    finally:
        set_layout_directory(None)
