"""Client-side preview for modules with box selection and unit drops."""

from dataclasses import dataclass
from math import cos, radians, sin, sqrt, tan
from typing import TYPE_CHECKING

import arcade

from src.client.renderers.unit_projection import ProjectedUnit
from src.client.renderers.unit_renderer import UnitDragPreview

if TYPE_CHECKING:
    from src.client.renderers.map_renderer import MapRenderer


def focus_box(
    renderer: MapRenderer, rectangle: tuple[float, float, float, float]
) -> None:
    """Fit a screen rectangle around its picked center on a perspective globe."""
    width, height = renderer.window.get_size()
    if width <= 0 or height <= 0 or renderer.projection_mode != "globe":
        return
    x1, y1, x2, y2 = rectangle
    x, y = (x1 + x2) / 2, (y1 + y2) / 2
    pixel = renderer.get_pixel_at_screen_pos(x, y)
    if pixel is None:
        return
    camera = renderer.camera
    radius = renderer.globe_radius
    # Use the depth of the picked surface. Treating the entire globe as a
    # plane at its nearest point clips regions near the silhouette.
    focal = height / (2 * tan(radians(camera.fov_deg) / 2))
    slope = ((x - width / 2) ** 2 + (y - height / 2) ** 2) / focal**2
    discriminant = radius**2 - slope * (camera.distance**2 - radius**2)
    depth = (camera.distance - sqrt(max(0, discriminant))) / (1 + slope)

    def fit(span: float, viewport: int) -> float:
        half_arc = min(abs(span) * depth / (2 * focal * radius), radians(90))
        return radius * (cos(half_arc) + sin(half_arc) * 1.25 * 2 * focal / viewport)

    distance = max(fit(x2 - x1, width), fit(y2 - y1, height))
    camera.look_at_pixel_coords(*pixel, renderer.width, renderer.height)
    camera.distance = min(camera.max_distance, max(camera.min_distance, distance))


def combined_selection(
    original: frozenset[str], hits: frozenset[str], modifiers: int
) -> frozenset[str]:
    if modifiers & arcade.key.MOD_CTRL:
        return original ^ hits
    if modifiers & arcade.key.MOD_SHIFT:
        return original | hits
    return hits


@dataclass(slots=True)
class UnitDrag:
    owner: str
    origin: tuple[float, float]
    original: frozenset[str]
    primary: str | None
    source: ProjectedUnit | None
    zooming: bool = False
    selection: frozenset[str] = frozenset()
    rectangle: tuple[float, float, float, float] | None = None
    preview: UnitDragPreview | None = None

    def update(
        self, units: list[ProjectedUnit], x: float, y: float, modifiers: int
    ) -> None:
        if self.zooming:
            self.rectangle = (*self.origin, x, y)
            self.selection = self.original
            return
        source = self.source
        if source is not None:
            # A click can collapse a multi-selection. Dragging a member keeps it.
            extend = modifiers & (arcade.key.MOD_CTRL | arcade.key.MOD_SHIFT)
            base = (
                self.original
                if extend or source.unit_id in self.original
                else frozenset()
            )
            self.selection = base | {source.unit_id}
            self.preview = UnitDragPreview(
                source.unit_id, self.owner, source.screen_x, source.screen_y, x, y
            )
            return
        self.rectangle = (*self.origin, x, y)
        left, right = sorted((self.origin[0], x))
        bottom, top = sorted((self.origin[1], y))
        hits = frozenset(
            unit.unit_id
            for unit in units
            if unit.owner == self.owner
            and left < unit.screen_x < right
            and bottom < unit.screen_y < top
        )
        # Repeated motion events must never toggle the same hit twice.
        self.selection = combined_selection(self.original, hits, modifiers)

    @property
    def selected_id(self) -> str | None:
        if self.zooming:
            return self.primary
        if self.source is not None:
            return self.source.unit_id
        if self.primary in self.selection:
            return self.primary
        return min(self.selection, default=None)
