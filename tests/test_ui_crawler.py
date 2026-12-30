"""Unit tests for the headless src.shared.ui_testing UI crawler."""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl
from _synthetic_layouts import component_dict, window_dict

from src.shared.actions import ActionSetPaused, GameAction
from src.shared.state import GameState
from src.shared.ui_sdk import Frame, PanelContribution, Snapshot, UIFeature
from src.shared.ui_testing import (
    ActivationTrigger,
    CrawlContext,
    HeadlessUICrawler,
    validate_slot_accesses,
)


def _check(condition: bool, message: str = "assertion failed") -> None:
    if not condition:
        raise AssertionError(message)


@dataclass
class _SampleAction(GameAction):
    value: int


class _NavAndActionPanel:
    def __init__(self) -> None:
        self.tab = 0

    def render(self, state: Snapshot, context: Frame) -> bool:
        with context.ui.window(
            "MAIN",
            x=0,
            y=0,
            w=300,
            h=200,
            test_id="main.panel",
            layout_template="Main_Window",
        ) as opened:
            if not opened:
                return False
            slots = context.ui.slots("Main_Window/frmInner")
            if slots.button("btnSub", "Sub", "main.open_sub"):
                context.open_panel("SUB")
            if slots.button("btnBroken", "Broken", "main.open_missing"):
                context.open_panel("DOES_NOT_EXIST")
            if slots.button("btnDead", "Dead", "main.dead_btn"):
                pass
            if slots.button(
                "btnApply",
                "Apply",
                "main.apply",
                enabled=context.is_own_country,
            ):
                context.net_client.send_action(
                    _SampleAction(context.net_client.player_id, 42)
                )
            self.tab = context.ui.choice("main.tabs", ("Overview", "Details"), self.tab)
            context.ui.text(f"Tab:{self.tab} Countries:{len(state.tables)}")
            return True


class _SubPanel:
    def render(self, _state: Snapshot, context: Frame) -> bool:
        with context.ui.window(
            "SUB",
            x=0,
            y=0,
            w=200,
            h=120,
            test_id="sub.panel",
            layout_template="Sub_Window",
        ) as opened:
            if not opened:
                return False
            return not context.ui.button("Close", test_id="sub.close")


class _MutatingPanel:
    def render(self, state: Snapshot, context: Frame) -> bool:
        if isinstance(state, GameState):
            state.update_table("demo", pl.DataFrame({"id": [1]}))
        with context.ui.window("BAD", x=0, y=0, w=100, h=100, test_id="bad.panel"):
            context.ui.text("mutated")
        return True


def _hud(state: Snapshot, frame: Frame) -> None:
    with frame.ui.dock("Hud_Bar", "hud.bar") as bar:
        if bar is None:
            return
        opened = bar.button("btnClock", "Clock", "hud.clock")
        choice = frame.ui.popup_menu(
            "hud.clock.menu",
            opened,
            (("pause", "Pause"),),
        )
        if choice == "pause":
            frame.net_client.send_action(
                ActionSetPaused(frame.net_client.player_id, not state.time.is_paused)
            )


def test_crawler_discovers_navigation_actions_dead_controls_and_broken_links() -> None:
    feature = UIFeature(
        "demo",
        panels=(
            PanelContribution("MAIN", _NavAndActionPanel, "Main"),
            PanelContribution("SUB", _SubPanel, "Sub"),
        ),
        hud=_hud,
    )
    crawler = HeadlessUICrawler((feature,))
    state = GameState(tables={"demo": pl.DataFrame({"id": [1]})})
    report = crawler.crawl_all(state, context=CrawlContext(is_own_country=True))

    _check(("MAIN", "main.open_sub", "SUB") in report.navigation_edges)
    _check(("MAIN", "main.open_missing", "DOES_NOT_EXIST") in report.broken_panel_links)
    _check([p.control.test_id for p in report.dead_controls] == ["main.dead_btn"])
    _check(
        any(
            surface == "MAIN"
            and control_id == "main.apply"
            and isinstance(action, _SampleAction)
            and action.value == 42
            for surface, control_id, action in report.action_edges
        )
    )
    _check(
        any(
            control_id == "hud.clock.menu:pause" and isinstance(action, ActionSetPaused)
            for _, control_id, action in report.action_edges
        )
    )
    # Local tab switch and close button must NOT be flagged as dead controls.
    dead_ids = {p.control.test_id for p in report.dead_controls}
    _check("main.tabs" not in dead_ids)
    _check("sub.close" not in dead_ids)


def test_crawler_enforces_foreign_read_only_and_render_purity() -> None:
    feature = UIFeature(
        "demo",
        panels=(
            PanelContribution("MAIN", _NavAndActionPanel, "Main"),
            PanelContribution("BAD", _MutatingPanel, "Bad"),
        ),
    )
    crawler = HeadlessUICrawler((feature,))
    state = GameState(tables={"demo": pl.DataFrame({"id": [1]})})
    report = crawler.crawl_all(
        state,
        context=CrawlContext(is_own_country=False),
        panel_ids=("MAIN", "BAD"),
        include_hud=False,
        include_context=False,
    )

    _check(report.action_edges == ())
    _check(report.mutated_on_render == ("BAD",))


def test_validate_slot_accesses_flags_unknown_slots_and_missing_templates() -> None:
    feature = UIFeature(
        "demo",
        panels=(PanelContribution("MAIN", _NavAndActionPanel, "Main"),),
    )
    crawler = HeadlessUICrawler((feature,))
    state = GameState()
    discovery = crawler.discover_surface("MAIN", state)

    windows = {
        "Main_Window": window_dict(
            300,
            200,
            [
                component_dict("Main_Window", "Main_Window", rect=(0, 0, 300, 200)),
                component_dict(
                    "Main_Window/frmInner",
                    "frmInner",
                    parent="Main_Window",
                    rect=(0, 0, 300, 200),
                ),
                component_dict(
                    "Main_Window/frmInner/btnSub",
                    "btnSub",
                    parent="Main_Window/frmInner",
                    kind="button",
                    rect=(10, 10, 60, 24),
                ),
            ],
        )
    }
    issues = validate_slot_accesses(discovery.slot_accesses, windows)
    missing_paths = {issue.slot_path for issue in issues}
    _check("Main_Window/frmInner/btnSub" not in missing_paths)
    _check("Main_Window/frmInner/btnBroken" in missing_paths)
    _check("Main_Window/frmInner/btnDead" in missing_paths)
    _check("Main_Window/frmInner/btnApply" in missing_paths)


class _CounterModalPanel:
    def __init__(self) -> None:
        self.count = 0
        self.modal_open = False

    def render(self, _state: Snapshot, context: Frame) -> bool:
        with context.ui.window("CTR", x=0, y=0, w=200, h=120, test_id="ctr.panel"):
            if context.ui.button("+", test_id="ctr.inc"):
                self.count += 1
            if context.ui.button("-", test_id="ctr.dec"):
                self.count = max(0, self.count - 1)
            if context.ui.button("Modal", test_id="ctr.open_modal"):
                self.modal_open = True
            context.ui.text(f"Count={self.count}")
            if self.modal_open and context.ui.button("Confirm", test_id="ctr.confirm"):
                self.modal_open = False
        return True


def test_probe_sequence_tracks_stateful_and_nested_modal_transitions() -> None:
    feature = UIFeature(
        "seq",
        panels=(PanelContribution("CTR", _CounterModalPanel, "Counter"),),
    )
    crawler = HeadlessUICrawler.from_factory(lambda: (feature,))
    results = crawler.probe_sequence(
        "CTR",
        (
            ActivationTrigger("ctr.inc"),
            ActivationTrigger("ctr.dec"),
            ActivationTrigger("ctr.open_modal"),
            ActivationTrigger("ctr.confirm"),
        ),
        GameState(),
    )
    _check(all(step.surface_changed for step in results))
    modal_ids = {ctrl.test_id for ctrl in results[2].discovered_after}
    _check("ctr.confirm" in modal_ids)
    after_confirm_ids = {ctrl.test_id for ctrl in results[3].discovered_after}
    _check("ctr.confirm" not in after_confirm_ids)
