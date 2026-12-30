"""The same magnitude must occupy the same height across fixed-scale charts."""

from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from src.client.ui.core import sdk_controls
from src.client.ui.module_ui import InstrumentedWidgets


@pytest.mark.parametrize(
    ("bounds", "observed", "expected"),
    [
        (None, (-5.0, 5.0), (109.0, 9.0)),
        (None, (20.0, 20.0), (59.0, 59.0)),
        ((-100.0, 100.0), (-50.0, 50.0), (84.0, 34.0)),
        ((-100.0, 100.0), (-110.0, 120.0), (109.0, 9.0)),
    ],
)
def test_trend_y_positions(monkeypatch, bounds, observed, expected):
    native = Mock()
    native.get_cursor_screen_pos.return_value = (0.0, 0.0)
    native.get_content_region_avail.return_value = (110.0, 118.0)
    monkeypatch.setattr(sdk_controls, "native", native)
    monkeypatch.setattr(
        sdk_controls, "template_child_frame", Mock(return_value=nullcontext(True))
    )
    InstrumentedWidgets().trend(
        "window/graph",
        tuple(enumerate(observed)),
        0,
        1,
        step=False,
        test_id="series",
        value_range=bounds,
    )
    circles = native.get_window_draw_list.return_value.add_circle_filled.call_args_list
    points = [call.args[0] for call in circles]
    if points != [(5.0, expected[0]), (105.0, expected[1])]:
        raise AssertionError(points)


@pytest.mark.parametrize(
    "bounds", [(0, 0), (2, 1), (0, float("inf")), (float("nan"), 1)]
)
def test_invalid_chart_scale_rejected_before_drawing(bounds):
    with pytest.raises(ValueError, match="chart bounds"):
        InstrumentedWidgets().trend(
            "graph", (), 0, 1, step=True, test_id="series", value_range=bounds
        )
