"""Runtime SystemAccess read/write contract auditor for ISystem implementations."""

from __future__ import annotations

from collections.abc import Iterator, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from typing import cast

import polars as pl

from src.shared.state import GameState
from src.shared.system_interfaces import ISystem, system_access


class _TrackedTableStore(MutableMapping[str, pl.DataFrame]):
    """MutableMapping proxy recording runtime table reads and writes."""

    def __init__(self, initial: Mapping[str, pl.DataFrame]) -> None:
        self._data: dict[str, pl.DataFrame] = dict(initial)
        self.reads: set[str] = set()
        self.writes: set[str] = set()

    def __getitem__(self, key: str) -> pl.DataFrame:
        value = self._data[key]
        self.reads.add(key)
        return value

    def __setitem__(self, key: str, value: pl.DataFrame) -> None:
        self.writes.add(key)
        self._data[key] = value

    def __delitem__(self, key: str) -> None:
        self.writes.add(key)
        del self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __contains__(self, key: object) -> bool:
        return key in self._data

    def snapshot_dict(self) -> dict[str, pl.DataFrame]:
        return dict(self._data)


@dataclass(frozen=True, slots=True)
class SystemAccessReport:
    """Observed vs declared table access for one system update."""

    system_id: str
    declared_reads: frozenset[str]
    declared_writes: frozenset[str]
    observed_reads: frozenset[str]
    observed_writes: frozenset[str]

    @property
    def undeclared_reads(self) -> frozenset[str]:
        return self.observed_reads - self.declared_reads - self.declared_writes

    @property
    def undeclared_writes(self) -> frozenset[str]:
        return self.observed_writes - self.declared_writes

    @property
    def is_compliant(self) -> bool:
        return not self.undeclared_reads and not self.undeclared_writes


def audit_system_update(
    system: ISystem,
    state: GameState,
    delta_time: float,
) -> SystemAccessReport:
    """Execute one system update under table tracking and compare to SystemAccess."""
    access = system_access(system)
    tracked = _TrackedTableStore(state.tables)
    # Temporarily bind the tracking mapping; restore a plain dict before returning.
    state.tables = cast(dict[str, pl.DataFrame], tracked)
    try:
        system.update(state, delta_time)
    finally:
        state.tables = tracked.snapshot_dict()
    return SystemAccessReport(
        system_id=system.id,
        declared_reads=access.reads,
        declared_writes=access.writes,
        observed_reads=frozenset(tracked.reads),
        observed_writes=frozenset(tracked.writes),
    )


def audit_systems_step(
    systems: Sequence[ISystem],
    state: GameState,
    delta_time: float,
) -> tuple[SystemAccessReport, ...]:
    """Audit every system in order over a single simulation step."""
    return tuple(audit_system_update(system, state, delta_time) for system in systems)
