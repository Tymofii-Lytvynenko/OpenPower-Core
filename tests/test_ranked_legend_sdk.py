from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import src.client.ui.components.hud.thematic_map_legend as legend_module
import src.client.ui.module_ui as module_ui
from src.client.ui.components.hud.thematic_map_legend import ThematicMapLegend


def check(condition):
    if not condition:
        raise AssertionError("legend check failed")


def test_sdk_passes_flag_renderer_and_returns_clicked_tag(monkeypatch):
    component = Mock()
    component.render_ranked.return_value = "1"
    factory = Mock(return_value=component)
    monkeypatch.setattr(module_ui, "ThematicMapLegend", factory)
    widgets = module_ui.InstrumentedWidgets()
    renderer = Mock()
    widgets.selector = SimpleNamespace(images=renderer)
    rows = (("1", "AFG", "Afghanistan", None, True),)
    colors = ((1, 2, 3),)
    check(widgets.ranked_legend("HDI", rows, colors) == "1")
    factory.assert_called_once_with(None, flag_renderer=renderer)
    component.render_ranked.assert_called_once_with(
        "HDI", rows, colors, ("HIGH", "LOW"), translate=str
    )


def test_ranked_legend_reuses_gml_rows_order_and_code(monkeypatch):
    imgui = Mock()
    imgui.Col_.window_bg = 1
    for i, key in enumerate(
        (
            "no_title_bar",
            "no_move",
            "no_resize",
            "no_collapse",
            "no_scrollbar",
            "no_scroll_with_mouse",
        )
    ):
        setattr(imgui.WindowFlags_, key, 1 << i)
    monkeypatch.setattr(legend_module, "imgui", imgui)
    ui = Mock()
    monkeypatch.setattr(legend_module, "TemplateWidgets", Mock(return_value=ui))

    @contextmanager
    def opened(*args, **kwargs):
        yield True

    row_calls = []

    @contextmanager
    def row(template, tag):
        row_calls.append((template, tag))
        yield ui

    monkeypatch.setattr(legend_module.WindowManager, "window", opened)
    monkeypatch.setattr(legend_module, "template_child_frame", opened)
    monkeypatch.setattr(legend_module, "template_row", row)
    legend = ThematicMapLegend(None)
    legend._draw_palette_key = Mock()
    legend._render_country_row = Mock(side_effect=[False, True])
    rows = (("2", "BB", "B", None, False), ("1", "AA", "A", 5.0, True))
    colors = ((200, 0, 0), (0, 0, 200))
    check(legend.render_ranked("HDI", rows, colors, translate=str.lower) == "1")
    check(
        [call.args[1] for call in ui.text.call_args_list][:4]
        == ["HDI", "rank", "country", "rel"]
    )
    check(row_calls == [("lstThematicLegendItem", "2"), ("lstThematicLegendItem", "1")])
    check(legend._render_country_row.call_args_list[1].args[1].code == "AA")
    legend._draw_palette_key.assert_called_once_with(ui, colors, ("high", "low"))
    imgui.pop_style_color.assert_called_once()


def test_palette_draws_supplied_colors_high_to_low(monkeypatch):
    imgui = Mock()
    imgui.get_cursor_screen_pos.return_value = SimpleNamespace(x=0, y=0)
    imgui.get_color_u32.side_effect = lambda color: color
    monkeypatch.setattr(legend_module, "imgui", imgui)
    ui = Mock()
    ui.picture.side_effect = lambda slot, draw: draw(10, 20)
    ThematicMapLegend._draw_palette_key(ui, ((255, 0, 0), (0, 0, 255)), ("GOOD", "BAD"))
    check([call.args[1] for call in ui.text.call_args_list] == ["GOOD", "BAD"])
    fills = imgui.get_window_draw_list.return_value.add_rect_filled.call_args_list
    check(fills[0].args == ((0, 0), (10, 10), (1.0, 0.0, 0.0, 1.0)))
    check(fills[1].args == ((0, 10), (10, 20), (0.0, 0.0, 1.0, 1.0)))


def test_three_band_key_uses_original_middle_slot():
    ui = Mock()
    ThematicMapLegend._draw_palette_key(
        ui, ((1, 2, 3), (4, 5, 6), (7, 8, 9)), ("A", "B", "C")
    )
    check(
        [call.args for call in ui.text.call_args_list]
        == [
            ("frmLegend/lblTop", "A"),
            ("frmLegend/lblMiddle", "B"),
            ("frmLegend/lblBottom", "C"),
        ]
    )


def test_long_ranked_list_clips_without_changing_ids_or_ranks(monkeypatch):
    clipper = Mock(display_start=50, display_end=52)
    clipper.step.side_effect = [True, False]
    monkeypatch.setattr(legend_module.native, "ListClipper", Mock(return_value=clipper))

    @contextmanager
    def opened(*args, **kwargs):
        yield True

    seen = []

    @contextmanager
    def row(template, tag):
        seen.append((template, tag))
        yield Mock()

    monkeypatch.setattr(legend_module, "template_child_frame", opened)
    monkeypatch.setattr(legend_module, "template_row", row)
    legend = ThematicMapLegend(None)
    legend._render_country_row = Mock(side_effect=[False, True])
    rows = [
        legend_module.LegendCountry(str(i), str(i), None, False) for i in range(100)
    ]
    check(legend._draw_rows(Mock(), rows, "empty", clip=True) == "51")
    clipper.begin.assert_called_once_with(100)
    check(seen == [("lstThematicLegendItem", "50"), ("lstThematicLegendItem", "51")])
    check(
        [call.args[2] for call in legend._render_country_row.call_args_list] == [51, 52]
    )
