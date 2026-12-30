from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from _synthetic_layouts import configured_synthetic_layouts

from src.client.ui.layouts.template_layout import TemplateLayoutSession
from src.client.ui.layouts.template_rows import (
    _component_kind,
    row_layout,
    template_row,
)

SYNTHETIC_ROWS = {
    "lstDemoGroups": {
        "name": "lstDemoGroups",
        "type": "g_def_litem",
        "properties": {"Left": "0", "Top": "0", "Width": "328", "Height": "16"},
        "children": [
            {
                "name": "lblPerc",
                "type": "g_def_label",
                "properties": {
                    "Left": "180",
                    "Top": "0",
                    "Width": "60",
                    "Height": "16",
                    "Anchor": "Top, Left",
                    "TextAlign": "MiddleRight",
                    "TextOffset": "-14, 0",
                    "FontSize": "9",
                },
                "children": [],
            },
            {
                "name": "cboStatus",
                "type": "g_def_cbox",
                "properties": {
                    "Left": "230",
                    "Top": "0",
                    "Width": "90",
                    "Height": "16",
                    "Anchor": "Top, Right",
                },
                "children": [],
            },
        ],
    },
    "lstDemoProductionItem": {
        "name": "lstDemoProductionItem",
        "type": "g_def_litem",
        "properties": {"Left": "0", "Top": "0", "Width": "522", "Height": "18"},
        "children": [
            {
                "name": "lblName",
                "type": "g_def_label",
                "properties": {"Left": "4", "Top": "1", "Width": "240", "Height": "16"},
                "children": [],
            },
            {
                "name": "cboPriority",
                "type": "g_def_cbox",
                "properties": {"Left": "430", "Top": "1", "Width": "88", "Height": "16"},
                "children": [],
            },
        ],
    },
}


@pytest.fixture(autouse=True)
def _synthetic_row_layouts(tmp_path):
    with configured_synthetic_layouts(tmp_path, rows=SYNTHETIC_ROWS):
        yield


def test_loaded_rows_parse_geometry_and_text_metadata():
    for name, expected_size in (
        ("lstDemoGroups", (328, 16)),
        ("lstDemoProductionItem", (522, 18)),
    ):
        layout = row_layout(name)
        assert (layout.width, layout.height) == expected_size

        def visit(children, parent):
            for child in children:
                path = f"{parent}/{child['name']}"
                yield path, child
                yield from visit(child.get("children", []), path)

        source_components = dict(visit(SYNTHETIC_ROWS[name]["children"], name))
        assert {component.path for component in layout.components} == set(source_components)
        for component in layout.components:
            child = source_components[component.path]
            p = child["properties"]
            assert (
                component.rect.x,
                component.rect.y,
                component.rect.width,
                component.rect.height,
            ) == tuple(float(p[k]) for k in ["Left", "Top", "Width", "Height"])
            assert component.anchor == p.get("Anchor", "")
            assert component.text_align == p.get("TextAlign", "")
            assert component.text_offset == tuple(
                float(value.strip()) for value in p.get("TextOffset", "0, 0").split(",")
            )
            assert component.font_size == (
                float(p["FontSize"]) if p.get("FontSize") else None
            )


def test_percentage_text_offset_prevents_overlap_with_source_status_slot():
    layout = row_layout("lstDemoGroups")
    label = layout.component("lblPerc")
    combo = layout.component("cboStatus")
    assert label is not None and combo is not None
    assert label.rect.x + label.rect.width > combo.rect.x
    assert label.rect.x + label.rect.width + label.text_offset[0] <= combo.rect.x
    native = MagicMock()
    native.get_scroll_x.return_value = 0
    native.get_font_size.return_value = 12
    native.get_scroll_y.return_value = 32
    native.calc_text_size.return_value = SimpleNamespace(x=30.0)
    session = TemplateLayoutSession(layout, (100, 232), (328, 16))
    with patch("src.client.ui.core.instrumented_imgui.imgui", native):
        session.place_widget("text", ("72.0%",), explicit_id=label.path, align="right")
    native.set_cursor_screen_pos.assert_called_once_with((296.0, 202.0))


def test_repeated_row_can_scale_into_a_narrow_parent():
    layout = row_layout("lstDemoProductionItem")
    session = TemplateLayoutSession(layout, (0, 0), (layout.width, layout.height))
    session.scale_subtree_x(layout.template, 0.95)

    priority = session.rect_for("lstDemoProductionItem/cboPriority")
    assert priority.x + priority.width <= layout.width * 0.95


def test_custom_combo_and_toggle_component_names_are_classified():
    assert _component_kind("checkPolicy") == "toggle"
    assert _component_kind("cboBlackArrowUp") == "combobox"


def test_template_row_restores_imgui_state_and_scales_to_parent_width():
    native = MagicMock()
    start = SimpleNamespace(x=10.0, y=20.0)
    native.get_cursor_screen_pos.return_value = start
    native.get_scroll_x.return_value = 4.0
    native.get_scroll_y.return_value = 6.0
    row_widgets = object()

    with patch("src.client.ui.layouts.template_rows.imgui", native), patch(
        "src.client.ui.layouts.template_rows.TemplateWidgets", return_value=row_widgets
    ):
        with template_row("lstDemoProductionItem", "row-1", width=300.0) as widgets:
            assert widgets is row_widgets

    native.set_cursor_screen_pos.assert_called_once_with(start)
    native.dummy.assert_called_once_with((300.0, row_layout("lstDemoProductionItem").height))
    native.pop_style_var.assert_called_once_with(2)
    native.pop_id.assert_called_once()
