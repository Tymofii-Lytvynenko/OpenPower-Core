"""Reference geometry shared by the main bar and its anchored windows."""
from __future__ import annotations

from src.client.ui.layouts.template_layout import TemplateRect, resolve_template_layout

_DEFAULT_MAIN_BAR_SIZE = (689.0, 96.0)


def main_bar_bounds(width: float, height: float, x=0.0, y=0.0) -> TemplateRect:
    layout = resolve_template_layout("Main_Bar")
    ref_width, ref_height = (
        (float(layout.width), float(layout.height))
        if layout is not None
        else _DEFAULT_MAIN_BAR_SIZE
    )
    bar_width = min(ref_width, width)
    bar_height = min(ref_height, height)
    return TemplateRect(
        x + (width - bar_width) / 2.0,
        y + max(0.0, height - bar_height - 8.0),
        bar_width,
        bar_height,
    )
