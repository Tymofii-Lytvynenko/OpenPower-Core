"""Headless UI crawler and slot-contract verifier for src.shared.ui_sdk.

Runs without OpenGL, Arcade, or ImGui so mods can automatically discover every
rendered control, probe interactive transitions, validate panel navigation
graphs, verify foreign-country read-only isolation, and check layout slot paths
in fast deterministic pytest runs.
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Literal

from src.shared.actions import GameAction
from src.shared.shortcut_strip import ShortcutStrip
from src.shared.ui_sdk import (
    Color,
    Frame,
    LayoutSlots,
    Panel,
    PanelContribution,
    RowLayout,
    SettingsEditor,
    Snapshot,
    SurfaceDrop,
    TutorialStep,
    UIFeature,
    UnitDrop,
    Widgets,
)

HUD_SURFACE = "__hud__"
CONTEXT_SURFACE = "__context__"


def _unused(*_values: object) -> None:
    """Acknowledge visual-only protocol arguments in headless test doubles."""


def _join_slot(root: str, slot: str) -> str:
    if not root:
        return slot
    if not slot:
        return root
    if slot == root or slot.startswith(root + "/"):
        return slot
    return f"{root}/{slot}"


@dataclass(frozen=True, slots=True)
class ControlRecord:
    """One interactive control observed during a headless render pass."""

    surface: str
    test_id: str
    kind: str
    label: str
    enabled: bool
    slot: str | None = None
    template: str | None = None
    options: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SlotAccess:
    """One layout template/slot lookup performed during rendering."""

    surface: str
    template: str | None
    slot_path: str
    kind: str
    row_template: str | None = None


@dataclass(frozen=True, slots=True)
class ActivationTrigger:
    """Synthetic user interaction targeted at a single rendered control."""

    test_id: str
    option_index: int | None = None
    option_key: str | None = None
    float_value: float | None = None
    text_value: str | None = None
    bool_value: bool | None = None


@dataclass(frozen=True, slots=True)
class RenderFingerprint:
    """Compact structural summary of a render pass to detect local UI changes."""

    windows: tuple[str, ...]
    controls: tuple[tuple[str, str, str, bool], ...]
    values: tuple[tuple[str, str], ...]
    texts: tuple[str, ...]
    popups: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FrameEffects:
    """Observable host callbacks and actions triggered by rendering a frame."""

    opened_panels: tuple[str, ...] = ()
    toggled_panels: tuple[str, ...] = ()
    dispatched_actions: tuple[GameAction, ...] = ()
    selected_targets: tuple[tuple[str, bool], ...] = ()
    selected_regions: tuple[int, ...] = ()
    focused_points: tuple[tuple[float, float], ...] = ()
    messages: tuple[tuple[str, str], ...] = ()
    opened_guides: tuple[str, ...] = ()
    opened_popups: tuple[str, ...] = ()
    closed_popups: int = 0
    returned_to_menu: bool = False
    toggled_load: bool = False
    toggled_save: bool = False
    cleared_unit_selection: bool = False
    render_returned_open: bool = True
    state_mutated: bool = False

    @property
    def has_host_effect(self) -> bool:
        return bool(
            self.opened_panels
            or self.toggled_panels
            or self.dispatched_actions
            or self.selected_targets
            or self.selected_regions
            or self.focused_points
            or self.messages
            or self.opened_guides
            or self.opened_popups
            or self.closed_popups
            or self.returned_to_menu
            or self.toggled_load
            or self.toggled_save
            or self.cleared_unit_selection
            or not self.render_returned_open
        )


@dataclass(frozen=True, slots=True)
class ControlProbeResult:
    """Outcome of activating one discovered interactive control."""

    control: ControlRecord
    trigger: ActivationTrigger
    effects: FrameEffects
    surface_changed: bool
    discovered_after: tuple[ControlRecord, ...] = ()

    @property
    def has_observable_effect(self) -> bool:
        return self.effects.has_host_effect or self.surface_changed


@dataclass(frozen=True, slots=True)
class SurfaceDiscovery:
    """Static discovery snapshot of one rendered surface."""

    surface: str
    controls: tuple[ControlRecord, ...]
    slot_accesses: tuple[SlotAccess, ...]
    fingerprint: RenderFingerprint
    state_mutated: bool


@dataclass(frozen=True, slots=True)
class CrawlReport:
    """Aggregated crawl across panels, HUD, and context actions."""

    registered_panels: tuple[str, ...]
    discoveries: tuple[SurfaceDiscovery, ...]
    probes: tuple[ControlProbeResult, ...]

    @property
    def controls(self) -> tuple[ControlRecord, ...]:
        return tuple(c for d in self.discoveries for c in d.controls)

    @property
    def slot_accesses(self) -> tuple[SlotAccess, ...]:
        return tuple(s for d in self.discoveries for s in d.slot_accesses)

    @property
    def navigation_edges(self) -> tuple[tuple[str, str, str], ...]:
        edges: list[tuple[str, str, str]] = []
        seen: set[tuple[str, str, str]] = set()
        for probe in self.probes:
            for target in (
                *probe.effects.opened_panels,
                *probe.effects.toggled_panels,
            ):
                edge = (probe.control.surface, probe.control.test_id, target)
                if edge not in seen:
                    seen.add(edge)
                    edges.append(edge)
        return tuple(edges)

    @property
    def action_edges(self) -> tuple[tuple[str, str, GameAction], ...]:
        return tuple(
            (probe.control.surface, probe.control.test_id, action)
            for probe in self.probes
            for action in probe.effects.dispatched_actions
        )

    @property
    def broken_panel_links(self) -> tuple[tuple[str, str, str], ...]:
        valid = frozenset(self.registered_panels)
        return tuple(edge for edge in self.navigation_edges if edge[2] not in valid)

    @property
    def dead_controls(self) -> tuple[ControlProbeResult, ...]:
        return tuple(probe for probe in self.probes if not probe.has_observable_effect)

    @property
    def mutated_on_render(self) -> tuple[str, ...]:
        return tuple(d.surface for d in self.discoveries if d.state_mutated)


class RecordingCommands:
    """In-memory Commands double that logs every dispatched GameAction."""

    def __init__(self, player_id: str) -> None:
        self._player_id = player_id
        self.actions: list[GameAction] = []

    @property
    def player_id(self) -> str:
        return self._player_id

    def send_action(self, action: GameAction) -> str:
        self.actions.append(action)
        return f"headless-cmd-{len(self.actions)}"


class RecordingSettingsEditor:
    """Minimal SettingsEditor double for headless settings panel crawls."""

    def __init__(self) -> None:
        self.rendered = False
        self.applied = False
        self.discarded = False

    def render(self, *, profile_controls: Callable[[bool], None] | None = None) -> None:
        first = not self.rendered
        self.rendered = True
        if profile_controls is not None:
            profile_controls(first)

    def apply(self) -> bool | None:
        self.applied = True
        return True

    def discard(self) -> None:
        self.discarded = True


@dataclass(slots=True)
class _RenderRecorder:
    surface: str
    trigger: ActivationTrigger | None = None
    open_panel_cb: Callable[[str], None] | None = None
    active_template: str | None = None
    active_popups: set[str] = field(default_factory=set)
    windows: list[str] = field(default_factory=list)
    controls: list[ControlRecord] = field(default_factory=list)
    values: list[tuple[str, str]] = field(default_factory=list)
    slot_accesses: list[SlotAccess] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    opened_guides: list[str] = field(default_factory=list)
    opened_popups: list[str] = field(default_factory=list)
    closed_popups: int = 0
    trigger_consumed: bool = False

    def record_slot(
        self,
        slot_path: str,
        kind: str,
        *,
        row_template: str | None = None,
    ) -> None:
        self.slot_accesses.append(
            SlotAccess(
                surface=self.surface,
                template=self.active_template,
                slot_path=slot_path,
                kind=kind,
                row_template=row_template,
            )
        )

    def record_control(
        self,
        test_id: str,
        kind: str,
        label: str,
        *,
        enabled: bool,
        slot: str | None = None,
        options: tuple[str, ...] = (),
    ) -> None:
        self.controls.append(
            ControlRecord(
                surface=self.surface,
                test_id=test_id,
                kind=kind,
                label=label,
                enabled=enabled,
                slot=slot,
                template=self.active_template,
                options=options,
            )
        )

    def matches(self, test_id: str, *, enabled: bool = True) -> bool:
        if (
            not enabled
            or self.trigger is None
            or self.trigger_consumed
            or self.trigger.test_id != test_id
        ):
            return False
        self.trigger_consumed = True
        return True

    def record_value(self, test_id: str, value: object) -> None:
        self.values.append((test_id, repr(value)))

    def fingerprint(self) -> RenderFingerprint:
        return RenderFingerprint(
            windows=tuple(self.windows),
            controls=tuple(
                (c.test_id, c.kind, c.label, c.enabled) for c in self.controls
            ),
            values=tuple(self.values),
            texts=tuple(self.texts),
            popups=tuple(sorted(self.active_popups)),
        )


class RecordingLayoutSlots:
    """Headless LayoutSlots implementation recording accesses and triggers."""

    def __init__(
        self,
        recorder: _RenderRecorder,
        root: str,
        *,
        row_template: str | None = None,
    ) -> None:
        self._recorder = recorder
        self._root = root
        self._row_template = row_template

    def _slot(self, slot: str, kind: str) -> str:
        full = _join_slot(self._root, slot)
        self._recorder.record_slot(full, kind, row_template=self._row_template)
        return full

    def input_float(
        self,
        slot: str,
        label: str,
        value: float,
        test_id: str,
        *,
        format: str = "%.1f",
        step: float = 0.0,
        step_fast: float = 0.0,
        enabled: bool = True,
        font_size: float | None = None,
    ) -> tuple[bool, float]:
        _unused(format, step, step_fast, font_size)
        full = self._slot(slot, "input_float")
        self._recorder.record_control(
            test_id, "input_float", label, enabled=enabled, slot=full
        )
        self._recorder.record_value(test_id, value)
        if self._recorder.matches(test_id, enabled=enabled):
            trigger = self._recorder.trigger
            target = (
                trigger.float_value
                if trigger is not None and trigger.float_value is not None
                else (value + 1.0 if value < 1.0 else max(0.0, value - 0.1))
            )
            return True, target
        return False, value

    def meter(
        self,
        slot: str,
        fraction: float,
        color: Color,
        *,
        cursor: bool = False,
        max_width: float | None = None,
        background_color: Color | None = None,
        marker_slot: str | None = None,
    ) -> None:
        _unused(fraction, color, cursor, max_width, background_color)
        self._slot(slot, "meter")
        if marker_slot is not None:
            self._slot(marker_slot, "meter_marker")

    def meter_slider(
        self,
        slot: str,
        fraction: float,
        test_id: str,
        color: Color,
        *,
        enabled: bool = True,
        tooltip: str | None = None,
        show_cursor: bool = True,
    ) -> tuple[bool, float]:
        _unused(color, show_cursor)
        full = self._slot(slot, "meter_slider")
        self._recorder.record_control(
            test_id,
            "meter_slider",
            tooltip or slot,
            enabled=enabled,
            slot=full,
        )
        self._recorder.record_value(test_id, round(fraction, 4))
        if self._recorder.matches(test_id, enabled=enabled):
            trigger = self._recorder.trigger
            if trigger is not None and trigger.float_value is not None:
                return True, trigger.float_value
            return True, 0.25 if fraction >= 0.5 else 0.75
        return False, fraction

    def segmented_meter(
        self,
        slot: str,
        fraction: float,
        color: Color,
        test_id: str,
        *,
        tooltip: str | None = None,
    ) -> None:
        _unused(fraction, color, tooltip)
        self._slot(slot, "segmented_meter")
        self._recorder.texts.append(f"{test_id}:{fraction:.3f}")

    def combo_at(
        self,
        slot: str,
        label: str,
        current_item: int,
        items: Sequence[str],
        test_id: str,
        *,
        enabled: bool = True,
    ) -> tuple[bool, int]:
        full = self._slot(slot, "combo_at")
        options = tuple(str(item) for item in items)
        self._recorder.record_control(
            test_id,
            "combo_at",
            label,
            enabled=enabled and len(options) > 1,
            slot=full,
            options=options,
        )
        self._recorder.record_value(test_id, current_item)
        if self._recorder.matches(test_id, enabled=enabled and len(options) > 1):
            trigger = self._recorder.trigger
            if (
                trigger is not None
                and trigger.option_index is not None
                and 0 <= trigger.option_index < len(options)
            ):
                return True, trigger.option_index
            return True, (current_item + 1) % len(options)
        return False, current_item

    def hitbox(
        self,
        slot: str,
        test_id: str,
        *,
        enabled: bool = True,
        tooltip: str | None = None,
    ) -> bool:
        full = self._slot(slot, "hitbox")
        self._recorder.record_control(
            test_id, "hitbox", tooltip or slot, enabled=enabled, slot=full
        )
        return self._recorder.matches(test_id, enabled=enabled)

    def rule(self, slot: str, color: Color | None = None) -> None:
        _unused(color)
        self._slot(slot, "rule")

    def frame(self, slot: str) -> None:
        self._slot(slot, "frame")

    def text(
        self,
        slot: str,
        value: object,
        *,
        right: bool = False,
        max_width: float | None = None,
        tooltip: str | None = None,
        color: tuple[float, float, float, float] | None = None,
        test_id: str | None = None,
        font_size: float | None = None,
    ) -> None:
        _unused(right, max_width, tooltip, color, test_id, font_size)
        self._slot(slot, "text")
        self._recorder.texts.append(str(value))

    def toggle(
        self,
        slot: str,
        value: bool,
        test_id: str,
        *,
        icon: str,
        color: tuple[float, float, float, float],
        tooltip: str | None = None,
        enabled: bool = True,
    ) -> tuple[bool, bool]:
        _unused(icon, color)
        full = self._slot(slot, "toggle")
        self._recorder.record_control(
            test_id, "toggle", tooltip or slot, enabled=enabled, slot=full
        )
        self._recorder.record_value(test_id, value)
        if self._recorder.matches(test_id, enabled=enabled):
            trigger = self._recorder.trigger
            next_val = (
                trigger.bool_value
                if trigger is not None and trigger.bool_value is not None
                else not value
            )
            return True, next_val
        return False, value

    def text_at(
        self,
        slot: str,
        value: object,
        *,
        offset: tuple[float, float] = (0, 0),
        max_width: float | None = None,
        color: Color | None = None,
        tooltip: str | None = None,
        test_id: str | None = None,
        font_size: float | None = None,
        fallback_font_sizes: tuple[float, ...] = (),
    ) -> None:
        _unused(
            offset,
            max_width,
            color,
            tooltip,
            test_id,
            font_size,
            fallback_font_sizes,
        )
        self._slot(slot, "text_at")
        self._recorder.texts.append(str(value))

    def button(
        self,
        slot: str,
        label: str,
        test_id: str,
        *,
        enabled: bool = True,
        tooltip: str | None = None,
    ) -> bool:
        _unused(tooltip)
        full = self._slot(slot, "button")
        self._recorder.record_control(
            test_id, "button", label, enabled=enabled, slot=full
        )
        return self._recorder.matches(test_id, enabled=enabled)

    def button_at(
        self,
        slot: str,
        label: str,
        test_id: str,
        *,
        offset: tuple[float, float],
        size: tuple[float, float],
        enabled: bool = True,
        tooltip: str | None = None,
    ) -> bool:
        _unused(offset, size, tooltip)
        full = self._slot(slot, "button_at")
        self._recorder.record_control(
            test_id, "button_at", label, enabled=enabled, slot=full
        )
        return self._recorder.matches(test_id, enabled=enabled)

    def button_state(
        self,
        slot: str,
        label: str,
        test_id: str,
        *,
        enabled: bool = True,
    ) -> tuple[bool, bool]:
        full = self._slot(slot, "button_state")
        self._recorder.record_control(
            test_id, "button_state", label, enabled=enabled, slot=full
        )
        clicked = self._recorder.matches(test_id, enabled=enabled)
        return clicked, clicked


class RecordingWidgets:
    """Headless Widgets implementation recording controls, slots, and texts."""

    def __init__(
        self,
        recorder: _RenderRecorder,
        *,
        viewport: tuple[float, float] = (1280.0, 720.0),
    ) -> None:
        self._recorder = recorder
        self._viewport = viewport

    def settings(self) -> None:
        self._recorder.texts.append("__settings__")

    def ranked_legend(
        self,
        title: str,
        rows: tuple[tuple[str, str, str, float | None, bool], ...],
        colors: tuple[tuple[int, int, int], ...],
        labels: tuple[str, str] | tuple[str, str, str] = ("HIGH", "LOW"),
        *,
        translate: Callable[[str], str] = str,
    ) -> str | None:
        _unused(colors, labels, translate)
        self._recorder.texts.append(title)
        options = tuple(row[0] for row in rows)
        test_id = f"legend.{title.lower().replace(' ', '_')}"
        self._recorder.record_control(
            test_id,
            "ranked_legend",
            title,
            enabled=bool(options),
            options=options,
        )
        if self._recorder.matches(test_id, enabled=bool(options)):
            trigger = self._recorder.trigger
            if trigger is not None and trigger.option_key in options:
                return trigger.option_key
            return options[0]
        return None

    def viewport_height(self) -> float:
        return self._viewport[1]

    def viewport_width(self) -> float:
        return self._viewport[0]

    def combo(
        self,
        label: str,
        current_index: int,
        items: tuple[str, ...],
        *,
        test_id: str,
    ) -> tuple[bool, int]:
        enabled = len(items) > 1
        self._recorder.record_control(
            test_id, "combo", label, enabled=enabled, options=items
        )
        self._recorder.record_value(test_id, current_index)
        if self._recorder.matches(test_id, enabled=enabled):
            trigger = self._recorder.trigger
            if (
                trigger is not None
                and trigger.option_index is not None
                and 0 <= trigger.option_index < len(items)
            ):
                return True, trigger.option_index
            return True, (current_index + 1) % len(items)
        return False, current_index

    def input_text(
        self,
        label: str,
        value: str,
        *,
        test_id: str,
        anchor: str | None = None,
    ) -> tuple[bool, str]:
        if anchor is not None:
            self._recorder.record_slot(anchor, "input_text")
        self._recorder.record_control(
            test_id, "input_text", label, enabled=True, slot=anchor
        )
        self._recorder.record_value(test_id, value)
        if self._recorder.matches(test_id, enabled=True):
            trigger = self._recorder.trigger
            next_text = (
                trigger.text_value
                if trigger is not None and trigger.text_value is not None
                else (value + " X" if value else "Sample")
            )
            return True, next_text
        return False, value

    def shortcut_strip(
        self, spec: ShortcutStrip, *, disabled: frozenset[int]
    ) -> int | None:
        previous = self._recorder.active_template
        self._recorder.active_template = spec.template
        try:
            self._recorder.record_slot(spec.template, "shortcut_strip")
            self._recorder.record_slot(
                _join_slot(spec.template, spec.toggle_slot),
                "shortcut_strip_toggle",
            )
            for item in spec.slots:
                btn_path = _join_slot(spec.template, item.button_slot)
                lbl_path = _join_slot(spec.template, item.label_slot)
                self._recorder.record_slot(btn_path, "shortcut_strip_button")
                self._recorder.record_slot(lbl_path, "shortcut_strip_label")
                is_enabled = item.key not in disabled
                self._recorder.record_control(
                    item.test_id,
                    "shortcut_strip",
                    item.tooltip or item.caption,
                    enabled=is_enabled,
                    slot=btn_path,
                )
                if self._recorder.matches(item.test_id, enabled=is_enabled):
                    return item.key
            return None
        finally:
            self._recorder.active_template = previous

    def header(self, label: str, show_bg: bool = True) -> None:
        _unused(show_bg)
        self._recorder.texts.append(label)

    def meter(self, label: str, pct: float, color: Color) -> None:
        _unused(color)
        self._recorder.texts.append(f"{label}:{pct:.3f}")

    def right_align_text(self, value: str, color: Color | None = None) -> None:
        _unused(color)
        self._recorder.texts.append(value)

    def gap(self, height: float) -> None:
        _unused(height)

    def scroll_text(self, anchor: str, value: str, *, test_id: str) -> None:
        _unused(test_id)
        self._recorder.record_slot(anchor, "scroll_text")
        self._recorder.texts.append(value)

    def row_list(
        self,
        anchor: str,
        template: str | RowLayout,
        identities: tuple[str, ...],
        draw: Callable[[int, LayoutSlots], None],
    ) -> None:
        row_name = template if isinstance(template, str) else template.name
        self._recorder.record_slot(anchor, "row_list", row_template=row_name)
        slots = RecordingLayoutSlots(self._recorder, "", row_template=row_name)
        for index in range(len(identities)):
            draw(index, slots)

    def table(
        self,
        test_id: str,
        headers: tuple[str, ...],
        rows: tuple[tuple[str, ...], ...],
        *,
        anchor: str | None = None,
        height: float = 180,
        row_ids: tuple[str, ...] = (),
    ) -> int | None:
        _unused(headers, height)
        if anchor is not None:
            self._recorder.record_slot(anchor, "table")
        options = row_ids if row_ids else tuple(str(i) for i in range(len(rows)))
        self._recorder.record_control(
            test_id,
            "table",
            test_id,
            enabled=bool(rows),
            slot=anchor,
            options=options,
        )
        self._recorder.record_value(test_id, len(rows))
        if self._recorder.matches(test_id, enabled=bool(rows)):
            trigger = self._recorder.trigger
            if (
                trigger is not None
                and trigger.option_index is not None
                and 0 <= trigger.option_index < len(rows)
            ):
                return trigger.option_index
            return 1 if len(rows) > 1 else 0
        return None

    def choice(self, test_id: str, items: Sequence[str], index: int) -> int:
        options = tuple(str(item) for item in items)
        enabled = len(options) > 1
        self._recorder.record_control(
            test_id, "choice", test_id, enabled=enabled, options=options
        )
        self._recorder.record_value(test_id, index)
        if self._recorder.matches(test_id, enabled=enabled):
            trigger = self._recorder.trigger
            if (
                trigger is not None
                and trigger.option_index is not None
                and 0 <= trigger.option_index < len(options)
            ):
                return trigger.option_index
            return (index + 1) % len(options)
        return index

    def trend(
        self,
        anchor: str,
        points: tuple[tuple[int, float], ...],
        start: int,
        end: int,
        *,
        step: bool,
        test_id: str,
        value_range: tuple[float, float] | None = None,
    ) -> None:
        _unused(points, start, end, step, test_id, value_range)
        self._recorder.record_slot(anchor, "trend")

    def open_guide(self, key: str, title: str, steps: tuple[TutorialStep, ...]) -> None:
        _unused(title, steps)
        self._recorder.opened_guides.append(key)

    def popup_menu(
        self,
        test_id: str,
        opened: bool,
        items: tuple[tuple[str, str], ...],
    ) -> str | None:
        if opened:
            self._recorder.opened_popups.append(test_id)
            self._recorder.active_popups.add(test_id)
        for key, label in items:
            item_id = f"{test_id}:{key}"
            self._recorder.record_control(
                item_id, "popup_menu", label, enabled=True, options=(key,)
            )
            if self._recorder.matches(item_id, enabled=True):
                return key
        return None

    def menu_item(self, label: str, /, *, test_id: str) -> bool:
        self._recorder.record_control(test_id, "menu_item", label, enabled=True)
        return self._recorder.matches(test_id, enabled=True)

    def submenu(
        self,
        label: str,
        items: tuple[tuple[str, str], ...],
        *,
        test_id: str,
        selected: str | None = None,
        children: Mapping[str, tuple[tuple[str, str], ...]] | None = None,
    ) -> str | None:
        self._recorder.record_value(test_id, selected)
        for key, item_label in items:
            child_entries = children.get(key) if children else None
            if child_entries:
                for child_key, child_label in child_entries:
                    cid = f"{test_id}:{child_key}"
                    self._recorder.record_control(
                        cid,
                        "submenu",
                        f"{label}/{item_label}/{child_label}",
                        enabled=True,
                        options=(child_key,),
                    )
                    if self._recorder.matches(cid, enabled=True):
                        return child_key
            else:
                cid = f"{test_id}:{key}"
                self._recorder.record_control(
                    cid,
                    "submenu",
                    f"{label}/{item_label}",
                    enabled=True,
                    options=(key,),
                )
                if self._recorder.matches(cid, enabled=True):
                    return key
        return None

    @contextmanager
    def popup(self, test_id: str, opened: bool) -> Generator[bool, None, None]:
        if opened:
            self._recorder.opened_popups.append(test_id)
            self._recorder.active_popups.add(test_id)
        is_open = test_id in self._recorder.active_popups
        yield is_open

    def close_popup(self) -> None:
        self._recorder.closed_popups += 1
        self._recorder.active_popups.clear()

    def region_preview(
        self, anchor: str, region_ids: tuple[int, ...], *, test_id: str
    ) -> None:
        _unused(region_ids, test_id)
        self._recorder.record_slot(anchor, "region_preview")

    def adjust_layout(
        self,
        anchor: str,
        *,
        y: float = 0,
        height: float | None = None,
        width: float | None = None,
    ) -> None:
        _unused(y, height, width)
        self._recorder.record_slot(anchor, "adjust_layout")

    def image_at(self, anchor: str, tag: str) -> None:
        _unused(tag)
        self._recorder.record_slot(anchor, "image_at")

    def image_selector(
        self,
        anchor: str,
        image_anchor: str,
        options: tuple[tuple[str, str], ...],
        active: str,
        test_id: str,
    ) -> str | None:
        self._recorder.record_slot(anchor, "image_selector")
        self._recorder.record_slot(image_anchor, "image_selector_image")
        keys = tuple(key for key, _ in options)
        enabled = len(keys) > 1
        self._recorder.record_control(
            test_id,
            "image_selector",
            test_id,
            enabled=enabled,
            slot=anchor,
            options=keys,
        )
        self._recorder.record_value(test_id, active)
        if self._recorder.matches(test_id, enabled=enabled):
            trigger = self._recorder.trigger
            if trigger is not None and trigger.option_key in keys:
                return trigger.option_key
            for key in keys:
                if key != active:
                    return key
        return active if active in keys else (keys[0] if keys else None)

    def band_background(self, divider: str) -> None:
        self._recorder.record_slot(divider, "band_background")

    def panel_meter(
        self,
        panel: str,
        anchor: str,
        fraction: float,
        color: Color,
        test_id: str,
        *,
        tooltip: str | None = None,
    ) -> None:
        _unused(fraction, color)
        self._recorder.record_slot(anchor, "panel_meter")
        self._recorder.record_control(
            test_id,
            "panel_meter",
            tooltip or panel,
            enabled=True,
            slot=anchor,
            options=(panel,),
        )
        if (
            self._recorder.matches(test_id, enabled=True)
            and self._recorder.open_panel_cb is not None
        ):
            self._recorder.open_panel_cb(panel)

    def function_key(self, number: int) -> bool:
        _unused(number)
        return False

    @contextmanager
    def dock(
        self,
        template: str,
        test_id: str,
        *,
        top_right: bool = False,
        collapsed: bool = False,
        content_origin: tuple[str, float, float] | None = None,
    ) -> Generator[LayoutSlots | None, None, None]:
        _unused(top_right, collapsed)
        previous = self._recorder.active_template
        self._recorder.active_template = template
        self._recorder.windows.append(test_id)
        self._recorder.record_slot(template, "dock")
        if content_origin is not None:
            self._recorder.record_slot(
                _join_slot(template, content_origin[0]), "dock_origin"
            )
        try:
            yield RecordingLayoutSlots(self._recorder, template)
        finally:
            self._recorder.active_template = previous

    def slots(self, root: str) -> LayoutSlots:
        self._recorder.record_slot(root, "slots_root")
        return RecordingLayoutSlots(self._recorder, root)

    @contextmanager
    def window(
        self,
        title: str,
        *,
        x: int,
        y: int,
        w: int,
        h: int,
        closable: bool = True,
        test_id: str | None = None,
        layout_template: str | None = None,
        horizontal_anchor: Literal["left", "right"] = "left",
        horizontal_margin: float = 0,
        frameless: bool = False,
        size_override: tuple[float, float] | None = None,
        fit_layout_width: bool = False,
    ) -> Generator[bool, None, None]:
        _unused(
            x,
            y,
            w,
            h,
            closable,
            horizontal_anchor,
            horizontal_margin,
            frameless,
            size_override,
            fit_layout_width,
        )
        previous = self._recorder.active_template
        if layout_template is not None:
            self._recorder.active_template = layout_template
            self._recorder.record_slot(layout_template, "window_template")
        self._recorder.windows.append(test_id or title)
        try:
            yield True
        finally:
            self._recorder.active_template = previous

    def text(self, label: str, /) -> None:
        self._recorder.texts.append(label)

    def text_disabled(self, label: str, /) -> None:
        self._recorder.texts.append(label)

    def text_wrapped(self, label: str, /) -> None:
        self._recorder.texts.append(label)

    def separator(self) -> None:
        pass

    def same_line(self) -> None:
        pass

    def small_button(self, label: str, /, *, test_id: str | None = None) -> bool:
        key = test_id or f"small_button:{label}"
        self._recorder.record_control(key, "small_button", label, enabled=True)
        return self._recorder.matches(key, enabled=True)

    def layout_text(self, component: str, text: str, *, right: bool = False) -> None:
        _unused(right)
        self._recorder.record_slot(component, "layout_text")
        self._recorder.texts.append(text)

    def currency(self, value: float) -> str:
        return f"${value:,.0f}"

    def confirm_close(self, test_id: str, message: str) -> bool | None:
        self._recorder.record_control(test_id, "confirm_close", message, enabled=True)
        if self._recorder.matches(test_id, enabled=True):
            trigger = self._recorder.trigger
            if trigger is not None and trigger.bool_value is not None:
                return trigger.bool_value
            return True
        return None

    def button(
        self,
        label: str,
        *,
        test_id: str,
        enabled: bool = True,
        size: tuple[float, float] | None = None,
    ) -> bool:
        _unused(size)
        self._recorder.record_control(test_id, "button", label, enabled=enabled)
        return self._recorder.matches(test_id, enabled=enabled)

    def layout_cursor(self, anchor: str, *, x: float = 0, y: float = 0) -> None:
        _unused(x, y)
        self._recorder.record_slot(anchor, "layout_cursor")

    def allocation_meter(
        self,
        label: str,
        value: float,
        *,
        test_id: str,
        anchor: str,
        enabled: bool,
    ) -> tuple[bool, float]:
        self._recorder.record_slot(anchor, "allocation_meter")
        self._recorder.record_control(
            test_id,
            "allocation_meter",
            label,
            enabled=enabled,
            slot=anchor,
        )
        self._recorder.record_value(test_id, round(value, 4))
        if self._recorder.matches(test_id, enabled=enabled):
            trigger = self._recorder.trigger
            if trigger is not None and trigger.float_value is not None:
                return True, trigger.float_value
            return True, 0.25 if value >= 0.5 else 0.75
        return False, value

    def slider_float(
        self,
        label: str,
        value: float,
        minimum: float,
        maximum: float,
        format_string: str,
        *,
        test_id: str,
        enabled: bool,
        width: float,
        anchor: str,
        offset: float = 0,
    ) -> tuple[bool, float]:
        _unused(format_string, width, offset)
        self._recorder.record_slot(anchor, "slider_float")
        self._recorder.record_control(
            test_id,
            "slider_float",
            label,
            enabled=enabled,
            slot=anchor,
        )
        self._recorder.record_value(test_id, round(value, 4))
        if self._recorder.matches(test_id, enabled=enabled):
            trigger = self._recorder.trigger
            if trigger is not None and trigger.float_value is not None:
                return True, trigger.float_value
            midpoint = (minimum + maximum) / 2.0
            next_val = maximum if abs(value - midpoint) < 1e-6 else midpoint
            return True, next_val
        return False, value

    def map_line(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        color: int,
        width: float = 1.0,
    ) -> None:
        _unused(start, end, color, width)


@dataclass(frozen=True, slots=True)
class CrawlContext:
    """Session context passed into each headless render pass."""

    player_id: str = "player"
    target_tag: str = "1"
    is_own_country: bool = True
    selected_region_id: int | None = None
    selected_unit_id: str | None = None
    selected_unit_ids: frozenset[str] = frozenset()
    context_unit_id: str | None = None
    activated_unit_id: str | None = None
    activated_battle_id: str | None = None
    unit_drop: UnitDrop | None = None
    context_geo: tuple[float, float] | None = None
    item_drop: Callable[[], SurfaceDrop | None] | None = None
    ctrl_down: bool = False
    visible_panels: frozenset[str] = frozenset()


def _snapshot_revisions(state: Snapshot) -> dict[str, int]:
    raw = getattr(state, "table_revisions", None)
    if isinstance(raw, Mapping):
        return {str(k): int(v) for k, v in raw.items()}
    return {name: frame.height for name, frame in state.tables.items()}


class _FrameHarness:
    """Wires Frame callbacks to observable effect logs for one render pass."""

    def __init__(
        self,
        surface: str,
        registered_panels: frozenset[str],
        context: CrawlContext,
        trigger: ActivationTrigger | None = None,
        active_popups: set[str] | None = None,
        settings_editor: SettingsEditor | None = None,
    ) -> None:
        self.commands = RecordingCommands(context.player_id)
        self.settings_editor: SettingsEditor = (
            settings_editor
            if settings_editor is not None
            else RecordingSettingsEditor()
        )
        self.opened_panels: list[str] = []
        self.toggled_panels: list[str] = []
        self.selected_targets: list[tuple[str, bool]] = []
        self.selected_regions: list[int] = []
        self.focused_points: list[tuple[float, float]] = []
        self.messages: list[tuple[str, str]] = []
        self.returned_to_menu = False
        self.toggled_load = False
        self.toggled_save = False
        self.cleared_unit_selection = False
        self._visible = set(context.visible_panels)
        self._registered = registered_panels
        self.recorder = _RenderRecorder(
            surface=surface,
            trigger=trigger,
            open_panel_cb=self._open_panel,
            active_popups=set(active_popups) if active_popups else set(),
        )
        self.widgets: Widgets = RecordingWidgets(self.recorder)
        self.frame = Frame(
            ui=self.widgets,
            net_client=self.commands,
            open_panel=self._open_panel,
            target_tag=context.target_tag,
            is_own_country=context.is_own_country,
            selected_region_id=context.selected_region_id,
            return_to_menu=self._return_to_menu,
            has_panel=self._has_panel,
            panel_visible=self._panel_visible,
            toggle_panel=self._toggle_panel,
            select_target=self._select_target,
            focus_point=self._focus_point,
            selected_unit_id=context.selected_unit_id,
            toggle_checkpoint_load=self._toggle_load,
            selected_unit_ids=context.selected_unit_ids,
            show_message=self._show_message,
            context_unit_id=context.context_unit_id,
            select_region=self._select_region,
            ctrl_down=context.ctrl_down,
            activated_unit_id=context.activated_unit_id,
            clear_unit_selection=self._clear_unit_selection,
            toggle_checkpoint_save=self._toggle_save,
            activated_battle_id=context.activated_battle_id,
            unit_drop=context.unit_drop,
            context_geo=context.context_geo,
            item_drop=context.item_drop,
            settings_editor=self.settings_editor,
        )

    def _open_panel(self, panel_id: str) -> None:
        self.opened_panels.append(panel_id)
        self._visible.add(panel_id)

    def _has_panel(self, panel_id: str) -> bool:
        return panel_id in self._registered

    def _panel_visible(self, panel_id: str) -> bool:
        return panel_id in self._visible

    def _toggle_panel(self, panel_id: str) -> None:
        self.toggled_panels.append(panel_id)
        if panel_id in self._visible:
            self._visible.remove(panel_id)
        else:
            self._visible.add(panel_id)

    def _select_target(self, tag: str, is_own: bool) -> None:
        self.selected_targets.append((tag, is_own))

    def _select_region(self, region_id: int) -> None:
        self.selected_regions.append(region_id)

    def _focus_point(self, lat: float, lon: float) -> None:
        self.focused_points.append((lat, lon))

    def _show_message(self, title: str, message: str) -> None:
        self.messages.append((title, message))

    def _return_to_menu(self) -> None:
        self.returned_to_menu = True

    def _toggle_load(self) -> None:
        self.toggled_load = True

    def _toggle_save(self, on_save: Callable[[str], None]) -> None:
        _unused(on_save)
        self.toggled_save = True

    def _clear_unit_selection(self) -> None:
        self.cleared_unit_selection = True

    def effects(
        self, *, render_returned_open: bool, state_mutated: bool
    ) -> FrameEffects:
        return FrameEffects(
            opened_panels=tuple(self.opened_panels),
            toggled_panels=tuple(self.toggled_panels),
            dispatched_actions=tuple(self.commands.actions),
            selected_targets=tuple(self.selected_targets),
            selected_regions=tuple(self.selected_regions),
            focused_points=tuple(self.focused_points),
            messages=tuple(self.messages),
            opened_guides=tuple(self.recorder.opened_guides),
            opened_popups=tuple(self.recorder.opened_popups),
            closed_popups=self.recorder.closed_popups,
            returned_to_menu=self.returned_to_menu,
            toggled_load=self.toggled_load,
            toggled_save=self.toggled_save,
            cleared_unit_selection=self.cleared_unit_selection,
            render_returned_open=render_returned_open,
            state_mutated=state_mutated,
        )


def _dedupe_controls(
    controls: Sequence[ControlRecord],
) -> tuple[ControlRecord, ...]:
    seen: set[str] = set()
    unique: list[ControlRecord] = []
    for ctrl in controls:
        if ctrl.test_id not in seen:
            seen.add(ctrl.test_id)
            unique.append(ctrl)
    return tuple(unique)


class HeadlessUICrawler:
    """Automatically discovers and probes every control across composed UIFeatures."""

    def __init__(
        self,
        features: Sequence[UIFeature],
        *,
        features_factory: Callable[[], Sequence[UIFeature]] | None = None,
    ) -> None:
        self._features = tuple(features)
        self._features_factory = features_factory
        self._panels, self._huds, self._context_actions = self._index_features(
            self._features
        )
        self._registered = frozenset(self._panels.keys())

    @classmethod
    def from_factory(
        cls, features_factory: Callable[[], Sequence[UIFeature]]
    ) -> HeadlessUICrawler:
        """Create a crawler that isolates each probe on a freshly composed UI tree."""
        return cls(features_factory(), features_factory=features_factory)

    @staticmethod
    def _index_features(
        features: Sequence[UIFeature],
    ) -> tuple[
        dict[str, PanelContribution],
        tuple[Callable[[Snapshot, Frame], None], ...],
        tuple[Callable[[Snapshot, Frame], None], ...],
    ]:
        panels: dict[str, PanelContribution] = {}
        huds: list[Callable[[Snapshot, Frame], None]] = []
        context_actions: list[Callable[[Snapshot, Frame], None]] = []
        for feature in features:
            for contribution in feature.panels:
                panels[contribution.id] = contribution
            if feature.hud is not None:
                huds.append(feature.hud)
            if feature.context_actions is not None:
                context_actions.append(feature.context_actions)
        return panels, tuple(huds), tuple(context_actions)

    @property
    def panel_ids(self) -> tuple[str, ...]:
        return tuple(self._panels.keys())

    def _build_renderer(self, surface: str) -> Callable[[Snapshot, Frame], bool]:
        if self._features_factory is not None:
            panels, huds, actions = self._index_features(self._features_factory())
        else:
            panels, huds, actions = (
                self._panels,
                self._huds,
                self._context_actions,
            )
        if surface == HUD_SURFACE:

            def _render_hud(state: Snapshot, frame: Frame) -> bool:
                for draw in huds:
                    draw(state, frame)
                return True

            return _render_hud
        if surface == CONTEXT_SURFACE:

            def _render_ctx(state: Snapshot, frame: Frame) -> bool:
                for draw in actions:
                    draw(state, frame)
                return True

            return _render_ctx
        panel: Panel = panels[surface].factory()
        return panel.render

    def discover_surface(
        self,
        surface: str,
        state: Snapshot,
        *,
        context: CrawlContext | None = None,
    ) -> SurfaceDiscovery:
        ctx = context or CrawlContext()
        renderer = self._build_renderer(surface)
        before = _snapshot_revisions(state)
        harness = _FrameHarness(surface, self._registered, ctx)
        renderer(state, harness.frame)
        mutated = _snapshot_revisions(state) != before
        return SurfaceDiscovery(
            surface=surface,
            controls=_dedupe_controls(harness.recorder.controls),
            slot_accesses=tuple(harness.recorder.slot_accesses),
            fingerprint=harness.recorder.fingerprint(),
            state_mutated=mutated,
        )

    def probe_control(
        self,
        surface: str,
        control: ControlRecord,
        state: Snapshot,
        *,
        context: CrawlContext | None = None,
        trigger: ActivationTrigger | None = None,
    ) -> ControlProbeResult:
        ctx = context or CrawlContext()
        active_trigger = trigger or ActivationTrigger(test_id=control.test_id)
        renderer = self._build_renderer(surface)

        settings_editor = RecordingSettingsEditor()

        # Pass 1: warm up panel state cleanly to capture the baseline fingerprint.
        warm = _FrameHarness(
            surface,
            self._registered,
            ctx,
            settings_editor=settings_editor,
        )
        renderer(state, warm.frame)
        baseline_fp = warm.recorder.fingerprint()

        # Pass 2: activate the target control on the same panel instance.
        before = _snapshot_revisions(state)
        act = _FrameHarness(
            surface,
            self._registered,
            ctx,
            trigger=active_trigger,
            active_popups=warm.recorder.active_popups,
            settings_editor=settings_editor,
        )
        still_open = bool(renderer(state, act.frame))
        mutated = _snapshot_revisions(state) != before
        effects = act.effects(render_returned_open=still_open, state_mutated=mutated)

        # Pass 3: observe post-click UI transitions (tabs, drafts, sub-dialogs).
        after = _FrameHarness(
            surface,
            self._registered,
            ctx,
            active_popups=act.recorder.active_popups,
            settings_editor=settings_editor,
        )
        if still_open:
            renderer(state, after.frame)
        after_fp = after.recorder.fingerprint()
        changed = after_fp != baseline_fp or act.recorder.fingerprint() != baseline_fp
        return ControlProbeResult(
            control=control,
            trigger=active_trigger,
            effects=effects,
            surface_changed=changed,
            discovered_after=_dedupe_controls(after.recorder.controls),
        )

    def probe_sequence(
        self,
        surface: str,
        triggers: Sequence[ActivationTrigger],
        state: Snapshot,
        *,
        context: CrawlContext | None = None,
    ) -> tuple[ControlProbeResult, ...]:
        """Run a multi-step interaction sequence on a single panel instance."""
        ctx = context or CrawlContext()
        renderer = self._build_renderer(surface)
        settings_editor = RecordingSettingsEditor()
        active_popups: set[str] = set()

        # Initial warmup to capture the baseline before step 0.
        warm = _FrameHarness(
            surface,
            self._registered,
            ctx,
            settings_editor=settings_editor,
        )
        renderer(state, warm.frame)
        prev_fp = warm.recorder.fingerprint()
        prev_controls = {c.test_id: c for c in _dedupe_controls(warm.recorder.controls)}
        active_popups = set(warm.recorder.active_popups)

        results: list[ControlProbeResult] = []
        for trigger in triggers:
            control = prev_controls.get(
                trigger.test_id,
                ControlRecord(
                    surface=surface,
                    test_id=trigger.test_id,
                    kind="sequence",
                    label=trigger.test_id,
                    enabled=True,
                ),
            )
            before = _snapshot_revisions(state)
            act = _FrameHarness(
                surface,
                self._registered,
                ctx,
                trigger=trigger,
                active_popups=active_popups,
                settings_editor=settings_editor,
            )
            still_open = bool(renderer(state, act.frame))
            mutated = _snapshot_revisions(state) != before
            effects = act.effects(
                render_returned_open=still_open, state_mutated=mutated
            )
            active_popups = set(act.recorder.active_popups)

            after = _FrameHarness(
                surface,
                self._registered,
                ctx,
                active_popups=active_popups,
                settings_editor=settings_editor,
            )
            if still_open:
                renderer(state, after.frame)
            after_fp = after.recorder.fingerprint()
            discovered = _dedupe_controls(after.recorder.controls)
            changed = after_fp != prev_fp or act.recorder.fingerprint() != prev_fp
            results.append(
                ControlProbeResult(
                    control=control,
                    trigger=trigger,
                    effects=effects,
                    surface_changed=changed,
                    discovered_after=discovered,
                )
            )
            prev_fp = after_fp
            prev_controls = {c.test_id: c for c in discovered}
            active_popups = set(after.recorder.active_popups)
        return tuple(results)

    def crawl_all(
        self,
        state: Snapshot,
        *,
        context: CrawlContext | None = None,
        panel_ids: Sequence[str] | None = None,
        include_hud: bool = True,
        include_context: bool = True,
        probe_enabled: bool = True,
    ) -> CrawlReport:
        ctx = context or CrawlContext()
        surfaces: list[str] = []
        if include_hud and self._huds:
            surfaces.append(HUD_SURFACE)
        if include_context and self._context_actions:
            surfaces.append(CONTEXT_SURFACE)
        targets = list(panel_ids) if panel_ids is not None else list(self._panels)
        surfaces.extend(targets)

        discoveries: list[SurfaceDiscovery] = []
        probes: list[ControlProbeResult] = []
        for surface in surfaces:
            discovery = self.discover_surface(surface, state, context=ctx)
            discoveries.append(discovery)
            if not probe_enabled:
                continue
            for control in discovery.controls:
                if not control.enabled:
                    continue
                probes.append(self.probe_control(surface, control, state, context=ctx))
        return CrawlReport(
            registered_panels=self.panel_ids,
            discoveries=tuple(discoveries),
            probes=tuple(probes),
        )


@dataclass(frozen=True, slots=True)
class SlotValidationIssue:
    """Missing template or unknown layout slot referenced by a UI surface."""

    surface: str
    template: str | None
    slot_path: str
    reason: str


def _collect_window_paths(
    windows: Mapping[str, Mapping[str, object]],
) -> dict[str, frozenset[str]]:
    indexed: dict[str, frozenset[str]] = {}
    for name, payload in windows.items():
        raw_components = payload.get("components", ())
        paths: set[str] = {name}
        if isinstance(raw_components, Sequence):
            for entry in raw_components:
                if isinstance(entry, Mapping):
                    path = entry.get("path")
                    if isinstance(path, str) and path:
                        paths.add(path)
        indexed[name] = frozenset(paths)
    return indexed


def _walk_row_children(node: Mapping[str, object], prefix: str, out: set[str]) -> None:
    children = node.get("children", ())
    if not isinstance(children, Sequence):
        return
    for child in children:
        if not isinstance(child, Mapping):
            continue
        name = child.get("name")
        if not isinstance(name, str) or not name:
            continue
        rel = f"{prefix}/{name}" if prefix else name
        out.add(rel)
        _walk_row_children(child, rel, out)


def _collect_row_paths(
    row_layouts: Mapping[str, Mapping[str, object]],
) -> dict[str, frozenset[str]]:
    indexed: dict[str, frozenset[str]] = {}
    for name, payload in row_layouts.items():
        paths: set[str] = set()
        raw_slots = payload.get("slots")
        if isinstance(raw_slots, Sequence):
            for entry in raw_slots:
                if isinstance(entry, Mapping):
                    path = entry.get("path")
                    if isinstance(path, str) and path:
                        paths.add(path)
        _walk_row_children(payload, "", paths)
        indexed[name] = frozenset(paths)
    return indexed


def _check_slot_access(
    access: SlotAccess,
    window_paths: Mapping[str, frozenset[str]],
    row_paths: Mapping[str, frozenset[str]],
) -> SlotValidationIssue | None:
    if access.row_template is not None and access.kind != "row_list":
        if (
            access.row_template in row_paths
            and access.slot_path not in row_paths[access.row_template]
        ):
            return SlotValidationIssue(
                surface=access.surface,
                template=access.row_template,
                slot_path=access.slot_path,
                reason="unknown_row_slot",
            )
        return None

    head = access.slot_path.split("/", 1)[0]
    if head in window_paths and access.slot_path in window_paths[head]:
        return None

    template = access.template
    if template is None:
        if head not in window_paths:
            return None
        template = head

    if template not in window_paths:
        return SlotValidationIssue(
            surface=access.surface,
            template=template,
            slot_path=access.slot_path,
            reason="missing_template",
        )

    candidate = _join_slot(template, access.slot_path)
    if candidate not in window_paths[template]:
        return SlotValidationIssue(
            surface=access.surface,
            template=template,
            slot_path=candidate,
            reason="unknown_slot",
        )
    return None


def validate_slot_accesses(
    slot_accesses: Sequence[SlotAccess],
    windows: Mapping[str, Mapping[str, object]],
    row_layouts: Mapping[str, Mapping[str, object]] | None = None,
) -> tuple[SlotValidationIssue, ...]:
    """Check every recorded slot access against compiled window and row templates."""
    window_paths = _collect_window_paths(windows)
    row_paths = _collect_row_paths(row_layouts or {})
    issues: list[SlotValidationIssue] = []
    seen: set[SlotValidationIssue] = set()
    for access in slot_accesses:
        issue = _check_slot_access(access, window_paths, row_paths)
        if issue is not None and issue not in seen:
            seen.add(issue)
            issues.append(issue)
    return tuple(issues)
