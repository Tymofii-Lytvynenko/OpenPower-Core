"""Place passive strength labels beside their own stack without masking map input."""

from collections.abc import Iterable, Iterator

Rect = tuple[float, float, float, float]
_ROW_HEIGHT = 24


class UnitBadgeLayout:
    def __init__(self, width: int, height: int, obstacles: Iterable[Rect]) -> None:
        self.width = width
        self.height = height
        self._rows: dict[int, list[Rect]] = {}
        for rect in obstacles:
            self._reserve(rect)

    @staticmethod
    def _bands(top: float, bottom: float) -> range:
        return range(int(top // _ROW_HEIGHT), int(bottom // _ROW_HEIGHT) + 1)

    def _reserve(self, rect: Rect) -> None:
        for row in self._bands(rect[1], rect[3]):
            self._rows.setdefault(row, []).append(rect)

    def _overlaps(self, rect: Rect) -> bool:
        left, top, right, bottom = rect
        return any(
            left < x2 and right > x1 and top < y2 and bottom > y1
            for row in self._bands(top, bottom)
            for x1, y1, x2, y2 in self._rows.get(row, ())
        )

    def _candidates(self, flag: Rect, width: float, height: float) -> Iterator[Rect]:
        left, top, right, bottom = flag
        center = (left + right) / 2
        for y in (top - height - 2, bottom + 2):
            if y < 1 or y + height > self.height - 1:
                continue
            for origin in (center - width / 2, right - width, left):
                x = min(max(1.0, origin), self.width - width - 1)
                yield x, y, x + width, y + height
        y = (top + bottom - height) / 2
        if y >= 1 and y + height <= self.height - 1:
            for x in (right + 2, left - width - 2):
                if x >= 1 and x + width <= self.width - 1:
                    yield x, y, x + width, y + height

    def place(self, flag: Rect, width: float, height: float) -> Rect | None:
        left, top, right, bottom = flag
        if (
            width + 2 > self.width
            or right <= 0
            or left >= self.width
            or bottom <= 0
            or top >= self.height
        ):
            return None
        # A detached counter on a crowded map can be mistaken for another
        # army. Reconsider it on the next projection instead of moving it away.
        for rect in self._candidates(flag, width, height):
            if not self._overlaps(rect):
                self._reserve(rect)
                return rect
        return None
