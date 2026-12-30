"""View and GL ownership tests without a native display."""

from unittest import TestCase
from unittest.mock import Mock, patch

import arcade

from src.client.renderers.map_renderer import MapRenderer
from src.client.ui.core.panel_context import PanelRenderContext
from src.client.views.module_view import ModuleView


class ModuleMapTests(TestCase):
    def setUp(self):
        self.view = ModuleView.__new__(ModuleView)
        self.view.renderer = self.renderer = Mock()
        self.view.context = PanelRenderContext("", True)
        self.view.camera = self.camera = Mock()
        self.view._surface_colors = None
        self.view._surface_snapshot = None
        self.view.map_presentation = self.presentation = Mock()
        self.renderer.texture_manager.real_to_dense = {0: 0, 65800: 1}

    def test_drag_returning_to_origin_does_not_pick(self):
        left = arcade.MOUSE_BUTTON_LEFT
        self.view.on_game_mouse_press(8, 8, left, 0)
        self.view.on_game_mouse_drag(20, 8, 12, 0, left, 0)
        self.view.on_game_mouse_release(8, 8, left, 0)
        self.camera.drag.assert_called_once_with(12, 0)
        self.renderer.get_region_id_at_screen_pos.assert_not_called()

    def test_selection_uses_real_id_and_clears_on_ocean(self):
        self.renderer.get_region_id_at_screen_pos.side_effect = [65800, 0]
        self.view._select_surface(8, 9)
        self.assertEqual(self.view.context.selected_region_id, 65800)
        self.renderer.set_highlight.assert_called_once_with([65800])
        self.view._select_surface(9, 9)
        self.assertIsNone(self.view.selected_territory_id)
        self.renderer.clear_highlight.assert_called_once()

    def test_only_changed_authoritative_colors_are_uploaded(self):
        colors = self.presentation.region_colors
        colors.return_value = {65800: (43, 12, 90)}
        state = object()
        self.view._refresh_surface_overlay(state)
        self.view._refresh_surface_overlay(state)
        colors.assert_called_once_with(state)
        self.view._refresh_surface_overlay(object())
        self.renderer.update_overlay.assert_called_once_with(colors.return_value)
        colors.return_value = {65800: (90, 12, 43)}
        self.view._refresh_surface_overlay(object())
        self.assertEqual(self.renderer.update_overlay.call_count, 2)
        colors.return_value = {3: (90, 12, 43)}
        with self.assertRaisesRegex(ValueError, "disagree"):
            self.view._refresh_surface_overlay(object())

    def test_local_map_change_repaints_a_paused_snapshot(self):
        self.presentation.overlay_key.side_effect = ["a", "a", "b"]
        self.presentation.region_colors.side_effect = [
            {65800: (10, 11, 12)},
            {65800: (11, 12, 13)},
        ]
        state = object()
        for _ in range(3):
            self.view._refresh_surface_overlay(state)
        self.assertEqual(self.renderer.update_overlay.call_count, 2)

    def test_release_is_idempotent_and_unbinds_before_program_deletion(self):
        renderer = MapRenderer.__new__(MapRenderer)
        renderer.cache_service = Mock()
        renderer.ctx = Mock()
        renderer.texture_manager = Mock()
        renderer._planar_renderer = None
        self.view.renderer = renderer
        sphere = renderer.sphere = Mock()
        program = renderer.program = Mock()
        texture = renderer.texture_manager.map_texture
        with patch("src.client.renderers.map_renderer.gl.glUseProgram") as unbind:
            program.delete.side_effect = lambda: unbind.assert_called_once_with(0)
            self.view.on_hide_view()
            self.view.on_hide_view()
        renderer.cache_service.finish_writes.assert_called_once()
        sphere.vbo.delete.assert_called_once()
        sphere.ibo.delete.assert_called_once()
        texture.delete.assert_called_once()
        program.delete.assert_called_once()
        self.assertIsNone(self.view.renderer)
