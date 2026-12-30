"""Shared double-click recognition for releases on projected map markers."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class UnitClick:
    unit_id: str
    x: float
    y: float
    timestamp: float

    def completes_pair(self, previous: "UnitClick | None") -> bool:
        return (
            previous is not None
            and self.unit_id == previous.unit_id
            and 0 <= self.timestamp - previous.timestamp <= 0.35
            and (self.x - previous.x) ** 2 + (self.y - previous.y) ** 2 <= 9**2
        )
