"""Globe labels must not shield selectable flags or misstate a mixed roster."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from src.client.renderers.unit_badge_layout import Rect, UnitBadgeLayout
from src.client.renderers.unit_projection import UnitProjectionService
from src.client.renderers.unit_projection_data import COMPOSITION_COLUMNS
from src.client.renderers.unit_renderer import UnitRenderer
from tests.test_battle_visual_fixtures import build_camera, build_unit_row


def intersects(first: Rect, second: Rect) -> bool:
    a, b, c, d = first
    x, y, z, w = second
    return a < z and c > x and b < w and d > y


class BadgeLayoutTest(unittest.TestCase):
    def test_dense_viewports_keep_counters_inside_and_off_other_marks(self):
        for width, height in ((320, 180), (1280, 720), (1920, 1080)):
            for spacing in (21, 45, 91):
                flags = [
                    (x - 12, y - 9, x + 12, y + 9)
                    for x in range(0, width + 12, spacing)
                    for y in range(0, height + 9, spacing)
                ]
                plate = (45, 48, 163, 106)
                occupied = [*flags, plate]
                layout = UnitBadgeLayout(width, height, occupied)
                for flag in flags:
                    placed = layout.place(flag, 72, 20)
                    if placed is None:
                        continue
                    x, y, right, bottom = placed
                    self.assertTrue(
                        0 <= x < right <= width and 0 <= y < bottom <= height
                    )
                    self.assertFalse(any(intersects(placed, rect) for rect in occupied))
                    occupied.append(placed)
                if spacing == 91:
                    self.assertGreater(len(occupied), len(flags) + 1)

    def test_offscreen_or_crowded_counters_return_when_space_is_free(self):
        flag = (30, 40, 70, 60)
        layout = UnitBadgeLayout(100, 100, [(0, 0, 100, 100)])
        self.assertIsNone(layout.place(flag, 70, 20))
        layout = UnitBadgeLayout(100, 100, [flag])
        self.assertIsNone(layout.place(flag, 100, 20))
        self.assertIsNone(layout.place((-60, 10, -5, 30), 70, 20))
        self.assertEqual(layout.place(flag, 70, 20), (15, 18, 85, 38))
        self.assertEqual(layout.place(flag, 70, 20), (15, 62, 85, 82))

    def test_group_counts_remain_aligned_after_rejecting_an_unprojectable_row(self):
        projection = UnitProjectionService(build_camera(), 360, 180, 1.0)
        data = dict(zip(COMPOSITION_COLUMNS, (12, 5, 9, 3), strict=True))
        group = build_unit_row(
            "fleet", strength=29, unit_type="group", latitude=0, longitude=0, **data
        )
        rows = [{"id": "no-anchor"}, group, dict(group, id="unknown", air_count=None)]
        prepared = projection.prepare_units(rows, {})
        self.assertEqual(prepared.unit_ids, ["fleet", "unknown"])
        self.assertEqual(prepared.compositions, [(12, 5, 9, 3), None])
        renderer = UnitRenderer.__new__(UnitRenderer)
        marker = SimpleNamespace(
            unit_type="group", strength=29, composition=prepared.compositions[0]
        )
        with patch(
            "src.client.renderers.unit_renderer.UIPrimitives.unit_composition_plate"
        ) as plate:
            renderer._draw_unit_composition_plate(Mock(), marker, 10, 50, 400, 200)
            self.assertEqual(
                [row.value for row in plate.call_args.kwargs["rows"]], [12, 5, 9, 3]
            )
            marker.composition = None
            renderer._draw_unit_composition_plate(Mock(), marker, 10, 50, 400, 200)
            plate.assert_called_once()

    def test_bad_counts_cannot_create_a_breakdown(self):
        projection = UnitProjectionService(build_camera(), 360, 180, 1.0)
        group = build_unit_row(
            "unit",
            strength=9,
            latitude=0,
            longitude=0,
            infantry_count=0,
            ground_count=0,
            naval_count=9,
            air_count=0,
        )
        for changes in (
            {"naval_count": 8},
            {"naval_count": 9.0},
            {"air_count": True, "naval_count": 8},
            {"ground_count": -1, "naval_count": 10},
        ):
            self.assertEqual(
                projection.prepare_units([{**group, **changes}], {}).compositions,
                [None],
            )
