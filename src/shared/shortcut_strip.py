"""Module-authored bindings for a collapsible function-key strip."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ShortcutSlot:
    key: int
    button_slot: str
    label_slot: str
    caption: str
    tooltip: str
    test_id: str
    label_test_id: str


@dataclass(frozen=True, slots=True)
class ShortcutStrip:
    template: str
    window: str
    test_id: str
    toggle_slot: str
    toggle_id: str
    collapsed_width: float
    slots: tuple[ShortcutSlot, ...]

    def __post_init__(self) -> None:
        keys = {slot.key for slot in self.slots}
        if len(keys) != len(self.slots) or any(key not in range(1, 13) for key in keys):
            raise ValueError("Expected distinct strip keys in F1 through F12")
        if self.collapsed_width <= 0:
            raise ValueError("Collapsed strip must leave the toggle visible")
