from types import SimpleNamespace
from unittest.mock import Mock

from src.client.ui import module_ui


def test_scoped_layout_changes_and_image_provider(monkeypatch):
    widgets = module_ui.InstrumentedWidgets()
    layout = Mock()
    monkeypatch.setattr(module_ui, "active_template_layout", lambda: layout)
    widgets.adjust_layout("view/body", y=-24, height=380)
    layout.move_subtree.assert_called_once_with("view/body", y=-24)
    layout.resize_component.assert_called_once_with("view/body", height=380, width=None)
    widgets.adjust_layout("view/row", width=283)
    layout.resize_component.assert_called_with("view/row", height=None, width=283)
    layout.layout.component.return_value = None
    widgets.adjust_layout("view/missing", y=12)
    layout.move_subtree.assert_called_once()
    renderer = Mock()
    widgets.selector = SimpleNamespace(images=renderer)
    slots = Mock()
    monkeypatch.setattr(module_ui, "TemplateWidgets", slots)
    widgets.image_at("view/box/icon", "item")
    slots.assert_called_once_with("view/box")
    slot, draw = slots.return_value.picture.call_args.args
    if slot != "icon":
        raise AssertionError(slot)
    draw(32, 20)
    renderer.draw_flag.assert_called_once_with("item", 32, 20)
