"""Unit tests for src.shared.system_auditor runtime SystemAccess checks."""

from __future__ import annotations

import polars as pl

from src.shared.state import GameState
from src.shared.system_auditor import audit_system_update, audit_systems_step
from src.shared.system_interfaces import SystemAccess


def _check(condition: bool, message: str = "assertion failed") -> None:
    if not condition:
        raise AssertionError(message)


class _CompliantSystem:
    access = SystemAccess(
        reads=frozenset({"alpha"}),
        writes=frozenset({"beta"}),
    )

    @property
    def id(self) -> str:
        return "demo.compliant"

    @property
    def dependencies(self) -> list[str]:
        return []

    def update(self, state: GameState, delta_time: float) -> None:
        _ = delta_time
        src = state.tables["alpha"]
        state.update_table("beta", src.clone())


class _LeakySystem:
    access = SystemAccess(
        reads=frozenset({"alpha"}),
        writes=frozenset(),
    )

    @property
    def id(self) -> str:
        return "demo.leaky"

    @property
    def dependencies(self) -> list[str]:
        return []

    def update(self, state: GameState, delta_time: float) -> None:
        _ = delta_time
        _ = state.tables.get("secret")
        state.update_table("beta", state.tables["alpha"].clone())


def test_auditor_accepts_compliant_system_and_restores_plain_dict() -> None:
    state = GameState(
        tables={
            "alpha": pl.DataFrame({"id": [1]}),
            "beta": pl.DataFrame({"id": [0]}),
        }
    )
    report = audit_system_update(_CompliantSystem(), state, 1.0)
    _check(report.is_compliant)
    _check(report.observed_reads == frozenset({"alpha"}))
    _check(report.observed_writes == frozenset({"beta"}))
    _check(type(state.tables) is dict)


def test_auditor_flags_undeclared_reads_and_writes() -> None:
    state = GameState(
        tables={
            "alpha": pl.DataFrame({"id": [1]}),
            "secret": pl.DataFrame({"id": [2]}),
            "beta": pl.DataFrame({"id": [0]}),
        }
    )
    reports = audit_systems_step((_CompliantSystem(), _LeakySystem()), state, 1.0)
    _check(reports[0].is_compliant)
    _check(not reports[1].is_compliant)
    _check(reports[1].undeclared_reads == frozenset({"secret"}))
    _check(reports[1].undeclared_writes == frozenset({"beta"}))
