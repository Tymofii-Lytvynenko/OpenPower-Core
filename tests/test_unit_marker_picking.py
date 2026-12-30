from __future__ import annotations

from unittest import TestCase

from src.client.renderers.unit_projection import ProjectedUnit, UnitProjectionService
from src.client.renderers.unit_renderer import UnitRenderer


def _flag(index: int, x: float, y: float) -> ProjectedUnit:
    return ProjectedUnit(
        unit_id=str(index),
        owner=str(index % 2),
        unit_type="group",
        strength=index + 1,
        current_region_id=index,
        target_region_id=0,
        screen_x=x,
        screen_y=y,
        distance_to_camera=2.6,
        width=20.0,
        height=14.0,
        movement_progress=0.0,
        is_moving=False,
        local_position=(0.0, 1.0, 0.0),
    )


class MarkerPickingTests(TestCase):
    def setUp(self) -> None:
        self.service = UnitProjectionService.__new__(UnitProjectionService)
        self.renderer = UnitRenderer.__new__(UnitRenderer)

    def check_targets(self, flags: list[ProjectedUnit]) -> None:
        self.renderer._billboards = flags
        for flag in flags:
            x, y = round(flag.screen_x), round(flag.screen_y)
            for i in range(x - 2, x + 3):
                for j in range(y - 2, y + 3):
                    self.assertIs(self.renderer.get_unit_at(i, j), flag)

    def test_neighbors_across_bucket_boundary_keep_individual_targets(self) -> None:
        flags = [_flag(1, 107.9, 100.25), _flag(2, 108.1, 100), _flag(3, 147.1, 151.5)]
        self.service._apply_stack_offsets(flags, 200, 200)
        self.check_targets(flags)
        self.assertEqual([f.stack_count for f in flags], [1, 1, 1])
        self.assertEqual((flags[-1].screen_x, flags[-1].screen_y), (147.1, 151.5))

    def test_coincident_units_keep_geography_order_and_counter(self) -> None:
        flags = [_flag(i, 100.0, 100.0) for i in range(24)]
        self.service._apply_stack_offsets(flags, 200, 200)
        self.check_targets(flags)
        for index, flag in enumerate(flags):
            self.assertEqual(flag.local_position, (0.0, 1.0, 0.0))
            self.assertEqual(
                (flag.stack_index, flag.stack_count, flag.stack_strength),
                (index, 24, 300),
            )
            self.assertEqual(
                (flag.unit_id, flag.owner, flag.current_region_id),
                (str(index), str(index % 2), index),
            )
        self.assertTrue(all(flag.stack_bounds is None for flag in flags[:-1]))
        self.assertEqual(
            flags[-1].stack_bounds,
            (
                min(f.screen_x for f in flags) - 10,
                min(f.screen_y for f in flags) - 7,
                max(f.screen_x for f in flags) + 10,
                max(f.screen_y for f in flags) + 7,
            ),
        )

    def test_clipped_markers_do_not_cover_in_frame_centers(self) -> None:
        for x, y, outside in ((0, 0, -1), (99, 99, 100)):
            flags = [_flag(i, x, y) for i in range(6)]
            clipped = _flag(6, outside, y)
            self.renderer._billboards = [*flags, clipped]
            self.service._apply_stack_offsets(self.renderer._billboards, 100, 100)
            self.assertEqual(clipped.screen_x, outside)
            for flag in flags:
                self.assertTrue(0 <= flag.screen_x < 100 and 0 <= flag.screen_y < 100)
                self.assertIs(
                    self.renderer.get_unit_at(flag.screen_x, flag.screen_y), flag
                )

    def test_saturation_is_bounded_and_repeatable(self) -> None:
        def positions() -> list[tuple[float, float]]:
            flags = [_flag(i, 100, 100) for i in range(200)]
            self.service._apply_stack_offsets(flags, 200, 200)
            return [(f.screen_x, f.screen_y) for f in flags]

        points = positions()
        self.assertEqual(points, positions())
        self.assertTrue(
            all((x - 100) ** 2 + (y - 100) ** 2 <= 50**2 for x, y in points)
        )
        self.assertGreater(len(set(points)), 24)
