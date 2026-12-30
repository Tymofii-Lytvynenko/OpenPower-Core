"""Verify scroll state and layout restoration for module-owned text."""

from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import Mock, call, patch

from src.client.ui import module_ui


class ScrollTextTests(TestCase):
    def setUp(self) -> None:
        self.widgets = module_ui.InstrumentedWidgets()
        self.native = Mock()
        self.native.is_window_appearing.return_value = False
        self.facade = Mock()
        self.frame = Mock(return_value=nullcontext(True))
        self.suspend, self.resume = Mock(), Mock()
        self.enterContext(
            patch.multiple(
                module_ui,
                native=self.native,
                imgui=self.facade,
                template_child_frame=self.frame,
                suspend_template_layout=self.suspend,
                resume_template_layout=self.resume,
            )
        )

    def show(self, value: str, anchor: str = "body") -> None:
        self.widgets.scroll_text(anchor, value, test_id="document")

    def test_only_a_new_document_or_reopened_window_scrolls_to_top(self) -> None:
        self.show("first")
        self.frame.assert_called_once_with("body", test_id="document.viewport")
        self.show("second", "other")
        self.show("first")
        self.assertEqual(self.native.set_scroll_y.call_count, 2)
        self.show("updated")
        self.native.is_window_appearing.return_value = True
        self.show("updated")
        self.assertEqual(self.native.set_scroll_y.call_args_list, [call(0.0)] * 4)

    def test_hidden_frame_does_not_consume_a_content_change(self) -> None:
        self.frame.return_value = nullcontext(False)
        self.show("20%\nSecond line")
        self.suspend.assert_not_called()
        self.frame.return_value = nullcontext(True)
        self.show("20%\nSecond line")
        self.native.set_scroll_y.assert_called_once_with(0.0)
        self.facade.text_unformatted.assert_called_once_with(
            "20%\nSecond line", test_id="document"
        )

    def test_restore_parent_and_wrap_scope_after_failure(self) -> None:
        self.facade.text_unformatted.side_effect = ValueError("broken font")
        with self.assertRaises(ValueError):
            self.show("message")
        self.native.push_text_wrap_pos.assert_called_once_with(0.0)
        self.native.pop_text_wrap_pos.assert_called_once_with()
        self.resume.assert_called_once_with(self.suspend.return_value)
