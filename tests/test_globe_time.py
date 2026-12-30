import unittest

from tests.test_map_renderer_coverage import make_renderer


class GlobeTimeTests(unittest.TestCase):
    def test_uniforms_reset_when_time_is_disabled(self) -> None:
        renderer = make_renderer()
        renderer.draw(globe_time=12.5)
        self.assertTrue(renderer.program["u_cycle_enabled"])
        self.assertEqual(renderer.program["u_cycle_phase"], 0.5)
        self.assertEqual(renderer.program["u_cloud_phase"], 12.5)
        renderer.draw()
        self.assertFalse(renderer.program["u_cycle_enabled"])
        self.assertEqual(renderer.program["u_cycle_phase"], 0.0)
        self.assertEqual(renderer.program["u_cloud_phase"], 0.0)

    def test_nonfinite_time_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "finite"):
            make_renderer().draw(globe_time=float("nan"))
