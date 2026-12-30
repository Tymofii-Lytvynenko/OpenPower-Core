"""Template text should keep its largest fitting size before using ellipsis."""

from types import SimpleNamespace
from unittest.mock import ANY, Mock, call

import pytest
from test_template_widgets_coverage import component, install_imgui, session_for

from src.client.ui.core import template_widgets as widgets_module
from src.client.ui.core.template_widgets import TemplateWidgets


@pytest.mark.parametrize(
    ("widths", "sizes", "label"),
    [
        ([40], [5], "caption"),
        ([41, 40], [5, 4], "caption"),
        ([48, 43], [5, 4, 3], "cap..."),
    ],
)
def test_text_at_measures_fallbacks_before_ellipsis(monkeypatch, widths, sizes, label):
    item = component("Window/slot", width=44, font_size=15)
    native = install_imgui(monkeypatch, session=session_for(item))
    native.calc_text_size.side_effect = [SimpleNamespace(x=width) for width in widths]
    fit = Mock(return_value="cap...")
    monkeypatch.setattr(widgets_module.UIPrimitives, "fit_text", fit)
    TemplateWidgets("Window").text_at(
        "slot", "caption", offset=(4, 0), fallback_font_sizes=(12, 9)
    )

    native.push_font.assert_has_calls([call(None, size) for size in sizes])
    if native.push_font.call_count != len(sizes) or native.pop_font.call_count != len(
        sizes
    ):
        pytest.fail("Unexpected font stack depth or unnecessary fallback")
    native.text_colored.assert_called_once_with(ANY, label, test_id=None)
    if len(sizes) == 3:
        fit.assert_called_once_with("caption", 40)
    else:
        fit.assert_not_called()
