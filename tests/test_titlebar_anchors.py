"""Inherited title controls must fit the derived window after anchoring."""

from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from _synthetic_layouts import component_dict, configured_synthetic_layouts, window_dict
from imgui_bundle import imgui as native

from src.client.ui.core.containers import WindowManager
from src.client.ui.core.window_lifecycle import WindowLifecycle
from src.client.ui.layouts.template_layout import (
    TemplateLayoutSession,
    get_template_layout,
    template_titlebar_close,
)


class TitlebarAnchorTests(TestCase):
    def setUp(self) -> None:
        self._tmpdir = TemporaryDirectory()
        self.addCleanup(self._tmpdir.cleanup)
        windows = {}
        for name, width, height in (
            ("Demo_Health_Window", 264, 333),
            ("Demo_Military_Window", 264, 360),
            ("Demo_Politic_Window", 244, 408),
        ):
            windows[name] = window_dict(
                width,
                height,
                [
                    component_dict(
                        name,
                        name,
                        component_type="frmBaseWindow",
                        rect=(0, 0, width, height),
                    ),
                    component_dict(
                        f"{name}/frmTitle",
                        "frmTitle",
                        parent=name,
                        rect=(18, 4, 360, 20),
                        anchor="top,left,right",
                    ),
                    component_dict(
                        f"{name}/frmTitle/lblTitle",
                        "lblTitle",
                        parent=f"{name}/frmTitle",
                        kind="label",
                        rect=(24, 6, 180, 16),
                        local_rect=(6, 2, 180, 16),
                        anchor="top,left",
                    ),
                    component_dict(
                        f"{name}/frmTitle/btnApply",
                        "btnApply",
                        parent=f"{name}/frmTitle",
                        kind="button",
                        rect=(290, 6, 16, 16),
                        local_rect=(272, 2, 16, 16),
                        anchor="top,right",
                    ),
                    component_dict(
                        f"{name}/frmTitle/togLockWindow",
                        "togLockWindow",
                        parent=f"{name}/frmTitle",
                        kind="toggle",
                        rect=(312, 6, 16, 16),
                        local_rect=(294, 2, 16, 16),
                        anchor="top,right",
                    ),
                    component_dict(
                        f"{name}/frmTitle/btnExit",
                        "btnExit",
                        parent=f"{name}/frmTitle",
                        kind="button",
                        rect=(356, 6, 16, 16),
                        local_rect=(338, 2, 16, 16),
                        anchor="top,right",
                    ),
                ],
            )
        cm = configured_synthetic_layouts(
            Path(self._tmpdir.name),
            windows=windows,
            component_template_sizes={"frmBaseWindow": [382.0, 400.0]},
        )
        cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)

    def test_frameless_dialog_respects_authored_bounds_and_padding(self) -> None:
        with patch.object(
            WindowManager, "_window_context", return_value=nullcontext(True)
        ) as render:
            with WindowManager.window("Dialog", frameless=True, closable=False):
                request = render.call_args.args[0]
                self.assertTrue(request.flags & native.WindowFlags_.no_title_bar)
                self.assertEqual(request.padding, (0.0, 0.0))
            with WindowManager.window("Padded", frameless=True, padding=(4, 2)):
                self.assertEqual(render.call_args.args[0].padding, (4, 2))
            with WindowManager.window("Regular"):
                self.assertIsNone(render.call_args.args[0].padding)
                self.assertFalse(
                    render.call_args.args[0].flags & native.WindowFlags_.no_title_bar
                )

    def test_narrow_window_inherits_a_working_close_button(self) -> None:
        for name in ("Demo_Health_Window", "Demo_Military_Window", "Demo_Politic_Window"):
            with self.subTest(template=name):
                layout = get_template_layout(name)
                close = layout.component(f"{name}/frmTitle/btnExit")
                if close is None:
                    self.fail(f"Missing exit in {name}")
                self.assertGreater(close.rect.x, layout.width)
                self.assertTrue(WindowLifecycle._has_custom_titlebar(layout))
                self.assertIs(template_titlebar_close(layout), close)
                session = TemplateLayoutSession(
                    layout, (0, 0), (layout.width, layout.height)
                )
                session.apply_base_window_titlebar_rules()
                apply = session.rect_for(f"{name}/frmTitle/btnApply")
                rect = session.rect_for(close)
                self.assertLessEqual(apply.x + apply.width, rect.x)
                self.assertEqual(rect.x + rect.width, layout.width - 10)

    def test_reject_an_exit_that_stays_outside_the_derived_window(self) -> None:
        layout = get_template_layout("Demo_Health_Window")
        close = layout.component("Demo_Health_Window/frmTitle/btnExit")
        components = tuple(
            replace(c, anchor="top,left") if c is close else c
            for c in layout.components
        )
        self.assertIsNone(template_titlebar_close(replace(layout, components=components)))
        self.assertIs(template_titlebar_close(layout), close)
