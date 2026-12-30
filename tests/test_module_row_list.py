"""Clipped module lists keep row identity independent of the visible index."""

from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import Mock, patch

from _synthetic_layouts import configured_synthetic_layouts

from src.client.ui import module_ui
from src.client.ui.layouts.template_layout import TemplateLayoutSession
from src.client.ui.module_ui import InstrumentedWidgets
from src.shared.ui_sdk import RowLayout, RowSlot


class ModuleRowGeometryTests(TestCase):
    def test_geometry_is_scoped_to_the_declaration(self):
        compact = RowLayout("record", 80, 14, (RowSlot("group/value", 2, 1, 67, 12),))
        wide = RowLayout("record", 160, 16, (RowSlot("group/value", 10, 2, 145, 12),))
        for template in (compact, wide, compact):
            layout = module_ui.row_layout(template)
            self.assertEqual(
                (layout.width, layout.height), (template.width, template.height)
            )
            control = layout.component("record/group/value")
            if control is None:
                self.fail("Missing group/value slot")
            self.assertEqual(control.parent, "record/group")
            rect = control.rect
            field = template.slots[0]
            self.assertEqual(
                (rect.x, rect.y, rect.width, rect.height),
                (
                    field.x,
                    field.y,
                    field.width,
                    field.height,
                ),
            )

    def test_nested_frame_offset_is_applied_once_in_the_live_layout(self):
        row = RowLayout(
            "report",
            430,
            16,
            (RowSlot("frame", 15, 0, 52, 16), RowSlot("frame/icon", 17, 2, 22, 13)),
        )
        layout = module_ui.row_layout(row)
        session = TemplateLayoutSession(layout, (200, 100), (row.width, row.height))
        icon = session.rect_for("report/frame/icon")
        self.assertEqual((icon.x, icon.y), (17, 2))


def test_clipped_rows_use_template_height_and_source_identity(tmp_path):
    widgets = InstrumentedWidgets()
    draw, row, clipper = Mock(), object(), Mock()
    clipper.step.side_effect = (True, False)
    clipper.display_start, clipper.display_end = 1, 2
    rows = {
        "lstDemoItem": {
            "name": "lstDemoItem",
            "type": "g_def_litem",
            "properties": {"Left": "0", "Top": "0", "Width": "320", "Height": "18"},
            "children": [],
        }
    }
    with (
        configured_synthetic_layouts(tmp_path, rows=rows),
        patch.object(module_ui, "template_child_frame", return_value=nullcontext(True)),
        patch.object(module_ui, "template_row", return_value=nullcontext(row)) as render,
        patch.object(module_ui.native, "ListClipper", return_value=clipper),
    ):
        widgets.row_list("anchor", "lstDemoItem", ("earlier", "visible", "later"), draw)
    clipper.begin.assert_called_once_with(3, 18)
    render.assert_called_once_with("lstDemoItem", "visible")
    draw.assert_called_once_with(1, row)


def test_empty_or_hidden_children_never_render_rows(tmp_path):
    widgets = InstrumentedWidgets()
    draw = Mock()
    with (
        configured_synthetic_layouts(tmp_path),
        patch.object(
            module_ui,
            "template_child_frame",
            side_effect=(nullcontext(False), nullcontext(True)),
        ),
    ):
        widgets.row_list("anchor", "lstDemoItem", ("hidden",), draw)
        widgets.row_list("anchor", "lstDemoItem", (), draw)
    draw.assert_not_called()
