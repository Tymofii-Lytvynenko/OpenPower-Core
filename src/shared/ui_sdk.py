"""UI API v1. Safe to import during headless module discovery."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

import polars as pl

from src.shared.actions import GameAction
from src.shared.capabilities import (
    CapabilityProvider,
    CapabilityRegistry,
    CapabilitySpec,
)
from src.shared.shortcut_strip import ShortcutStrip

UI_API_VERSION = 1
UI_PLAN = "engine.ui.plan"


class CommandJournal(Protocol):
    @property
    def command_results(self) -> Sequence[Mapping[str, object]]: ...


class SnapshotTime(Protocol):
    @property
    def total_minutes(self) -> int: ...

    @property
    def is_paused(self) -> bool: ...

    @property
    def speed_level(self) -> int: ...


class Snapshot(Protocol):
    @property
    def time(self) -> SnapshotTime: ...

    @property
    def globals(self) -> Mapping[str, object]: ...

    @property
    def journal(self) -> CommandJournal: ...

    @property
    def tables(self) -> Mapping[str, pl.DataFrame]: ...


class AudioPort(Protocol):
    def play_sfx(self, file_path: Path, volume_scale: float = 1.0) -> bool: ...
    def play_music(self, file_path: Path, loop: bool = True) -> None: ...
    def play_playlist(self, tracks: Sequence[Path]) -> None: ...
    def stop_music(self) -> None: ...


class Commands(Protocol):
    @property
    def player_id(self) -> str: ...

    def send_action(self, action: GameAction) -> str: ...


Color = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class RowSlot:
    """A row-relative control rectangle in logical pixels."""

    path: str
    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class RowLayout:
    name: str
    width: int
    height: int
    slots: tuple[RowSlot, ...]


class LayoutSlots(Protocol):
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
    ) -> tuple[bool, float]: ...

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
    ) -> None: ...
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
    ) -> tuple[bool, float]: ...
    def segmented_meter(
        self,
        slot: str,
        fraction: float,
        color: Color,
        test_id: str,
        *,
        tooltip: str | None = None,
    ) -> None: ...
    def combo_at(
        self,
        slot: str,
        label: str,
        current_item: int,
        items: Sequence[str],
        test_id: str,
        *,
        enabled: bool = True,
    ) -> tuple[bool, int]: ...
    def hitbox(
        self,
        slot: str,
        test_id: str,
        *,
        enabled: bool = True,
        tooltip: str | None = None,
    ) -> bool: ...
    def rule(self, slot: str, color: Color | None = None) -> None: ...

    def frame(self, slot: str) -> None: ...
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
    ) -> None: ...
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
    ) -> tuple[bool, bool]: ...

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
    ) -> None: ...
    def button(
        self,
        slot: str,
        label: str,
        test_id: str,
        *,
        enabled: bool = True,
        tooltip: str | None = None,
    ) -> bool: ...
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
    ) -> bool: ...

    def button_state(
        self,
        slot: str,
        label: str,
        test_id: str,
        *,
        enabled: bool = True,
    ) -> tuple[bool, bool]: ...


@dataclass(frozen=True, slots=True)
class TutorialStep:
    title: str
    body: str
    required_panel_states: tuple[tuple[str, bool], ...] = ()
    arrow_target: str | None = None
    auto_advance: bool = True
    fallback_arrow_target: str | None = None
    advance_on_interaction: str | None = None


class Widgets(Protocol):
    def settings(self) -> None: ...
    def ranked_legend(
        self,
        title: str,
        rows: tuple[tuple[str, str, str, float | None, bool], ...],
        colors: tuple[tuple[int, int, int], ...],
        labels: tuple[str, str] | tuple[str, str, str] = ("HIGH", "LOW"),
        *,
        translate: Callable[[str], str] = str,
    ) -> str | None: ...
    def viewport_height(self) -> float: ...
    def combo(
        self, label: str, current_index: int, items: tuple[str, ...], *, test_id: str
    ) -> tuple[bool, int]: ...
    def input_text(
        self, label: str, value: str, *, test_id: str, anchor: str | None = None
    ) -> tuple[bool, str]: ...

    def shortcut_strip(
        self, spec: ShortcutStrip, *, disabled: frozenset[int]
    ) -> int | None: ...
    def header(self, label: str, show_bg: bool = True) -> None: ...
    def meter(self, label: str, pct: float, color: Color) -> None: ...
    def right_align_text(self, value: str, color: Color | None = None) -> None: ...
    def gap(self, height: float) -> None: ...
    def viewport_width(self) -> float: ...
    def scroll_text(self, anchor: str, value: str, *, test_id: str) -> None: ...
    def row_list(
        self,
        anchor: str,
        template: str | RowLayout,
        identities: tuple[str, ...],
        draw: Callable[[int, LayoutSlots], None],
    ) -> None: ...
    def table(
        self,
        test_id: str,
        headers: tuple[str, ...],
        rows: tuple[tuple[str, ...], ...],
        *,
        anchor: str | None = None,
        height: float = 180,
        row_ids: tuple[str, ...] = (),
    ) -> int | None: ...
    def choice(self, test_id: str, items: Sequence[str], index: int) -> int: ...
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
    ) -> None: ...
    def open_guide(
        self, key: str, title: str, steps: tuple[TutorialStep, ...]
    ) -> None: ...
    def popup_menu(
        self, test_id: str, opened: bool, items: tuple[tuple[str, str], ...]
    ) -> str | None: ...
    def menu_item(self, label: str, /, *, test_id: str) -> bool: ...
    def submenu(
        self,
        label: str,
        items: tuple[tuple[str, str], ...],
        *,
        test_id: str,
        selected: str | None = None,
        children: Mapping[str, tuple[tuple[str, str], ...]] | None = None,
    ) -> str | None: ...
    def popup(self, test_id: str, opened: bool) -> AbstractContextManager[bool]: ...
    def close_popup(self) -> None: ...
    def region_preview(
        self, anchor: str, region_ids: tuple[int, ...], *, test_id: str
    ) -> None: ...
    def adjust_layout(
        self,
        anchor: str,
        *,
        y: float = 0,
        height: float | None = None,
        width: float | None = None,
    ) -> None: ...
    def image_at(self, anchor: str, tag: str) -> None: ...
    def image_selector(
        self,
        anchor: str,
        image_anchor: str,
        options: tuple[tuple[str, str], ...],
        active: str,
        test_id: str,
    ) -> str | None: ...
    def band_background(self, divider: str) -> None: ...
    def panel_meter(
        self,
        panel: str,
        anchor: str,
        fraction: float,
        color: Color,
        test_id: str,
        *,
        tooltip: str | None = None,
    ) -> None: ...

    def function_key(self, number: int) -> bool: ...
    def dock(
        self,
        template: str,
        test_id: str,
        *,
        top_right: bool = False,
        collapsed: bool = False,
        content_origin: tuple[str, float, float] | None = None,
    ) -> AbstractContextManager[LayoutSlots | None]: ...
    def slots(self, root: str) -> LayoutSlots: ...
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
    ) -> AbstractContextManager[bool]: ...
    def text(self, label: str, /) -> None: ...
    def text_disabled(self, label: str, /) -> None: ...
    def text_wrapped(self, label: str, /) -> None: ...
    def separator(self) -> None: ...
    def same_line(self) -> None: ...
    def small_button(self, label: str, /, *, test_id: str | None = None) -> bool: ...
    def layout_text(
        self, component: str, text: str, *, right: bool = False
    ) -> None: ...
    def currency(self, value: float) -> str: ...
    def confirm_close(self, test_id: str, message: str) -> bool | None:
        """Return True to apply, False to discard, or None while awaiting a choice."""
        ...

    def button(
        self,
        label: str,
        *,
        test_id: str,
        enabled: bool = True,
        size: tuple[float, float] | None = None,
    ) -> bool: ...
    def layout_cursor(self, anchor: str, *, x: float = 0, y: float = 0) -> None: ...
    def allocation_meter(
        self, label: str, value: float, *, test_id: str, anchor: str, enabled: bool
    ) -> tuple[bool, float]: ...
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
    ) -> tuple[bool, float]: ...
    def map_line(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        color: int,
        width: float = 1.0,
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class SurfaceDrop:
    """A drag from the last rendered widget released on the map surface."""

    region_id: int
    geo: tuple[float, float]


@dataclass(frozen=True, slots=True)
class UnitDrop:
    """A release on the globe, bound to the IDs selected during the gesture."""

    unit_ids: frozenset[str]
    region_id: int
    geo: tuple[float, float] | None = None


class SettingsEditor(Protocol):
    """Edit a private draft until the containing panel confirms or cancels."""

    def render(self, *, profile_controls: Callable[[bool], None] | None = None) -> None:
        """Call profile_controls on the profile tab, passing true on first appearance."""
        ...

    def apply(self) -> bool | None: ...
    def discard(self) -> None: ...


@dataclass(frozen=True, slots=True)
class PresentationPreferences:
    """Committed local choices for rendering a module, independent of its save."""

    language_code: str = "en"
    geo_language_code: str = "en"
    reduce_motion: bool = False


@dataclass(frozen=True, slots=True)
class Frame:
    ui: Widgets
    net_client: Commands
    open_panel: Callable[[str], None]
    target_tag: str
    is_own_country: bool
    selected_region_id: int | None = None
    pointer: tuple[float, float] | None = None
    return_to_menu: Callable[[], None] | None = None
    has_panel: Callable[[str], bool] = lambda _: False
    panel_visible: Callable[[str], bool] = lambda _: False
    toggle_panel: Callable[[str], None] = lambda _: None
    select_target: Callable[[str, bool], None] = lambda *_: None
    focus_point: Callable[[float, float], None] = lambda *_: None
    selected_unit_id: str | None = None
    toggle_checkpoint_load: Callable[[], None] | None = None
    selected_unit_ids: frozenset[str] = frozenset()
    show_message: Callable[[str, str], None] | None = None
    context_unit_id: str | None = None
    select_region: Callable[[int], None] = lambda _: None
    ctrl_down: bool = False
    activated_unit_id: str | None = None
    clear_unit_selection: Callable[[], None] | None = None
    toggle_checkpoint_save: Callable[[Callable[[str], None]], None] | None = None
    activated_battle_id: str | None = None
    unit_drop: UnitDrop | None = None
    context_geo: tuple[float, float] | None = None
    item_drop: Callable[[], SurfaceDrop | None] | None = None
    settings_editor: SettingsEditor | None = None
    audio: AudioPort | None = None
    audio_directory: Path | None = None
    preferences: PresentationPreferences = PresentationPreferences()


class Panel(Protocol):
    def render(self, state: Snapshot, context: Frame) -> bool: ...


@dataclass(frozen=True)
class PanelContribution:
    id: str
    factory: Callable[[], Panel]
    title: str
    category: str = "general"
    default_visible: bool = False
    show_in_toggle_bar: bool = True
    hotkey: str = ""
    icon: str = ""
    color: tuple[float, float, float, float] | None = None


@dataclass(frozen=True)
class Navigation:
    title: str
    panel_id: str


Draw = Callable[[Snapshot, Frame], None]


@dataclass(frozen=True)
class UIFeature:
    id: str
    panels: tuple[PanelContribution, ...] = ()
    navigation: tuple[Navigation, ...] = ()
    hud: Draw | None = None
    context_actions: Draw | None = None
    map_overlay: Draw | None = None
    provides_menu: bool = False
    image_directory: Callable[[Path], Path] | None = None
    layout_directory: Callable[[Path], Path] | None = None
    audio_directory: Callable[[Path], Path] | None = None


@dataclass(frozen=True)
class Resources:
    root: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", self.root.resolve())

    def resolve(self, relative: str) -> Path:
        if Path(relative).anchor:
            raise ValueError(f"Resource outside module: {relative}")
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError(f"Resource outside module: {relative}")
        return path


@dataclass(frozen=True, slots=True)
class NewGameToggle:
    """Encode a new-world preference in the module-owned selection token."""

    label: str
    encode: Callable[[str, bool], str]
    default: bool = False
    tooltip: str = ""

    def __post_init__(self) -> None:
        if type(self.label) is not str or not self.label.strip():
            raise ValueError("Expected a non-empty toggle label")
        if not callable(self.encode) or type(self.default) is not bool:
            raise TypeError("Expected a selection encoder and boolean default")


@dataclass(frozen=True, slots=True)
class SessionSetup:
    """Project choices from a read-only preview. The server revalidates selection."""

    choices: Callable[[Snapshot], tuple[tuple[str, str], ...]]
    checkpoint_directory: str
    direct_launch: bool = False
    start_label: str = "Start New Game"
    autosave_action: Callable[[str, str], GameAction] | None = None
    new_game_toggle: NewGameToggle | None = None

    def __post_init__(self) -> None:
        name = self.checkpoint_directory
        if not name or not name.replace("-", "").replace("_", "").isalnum():
            raise ValueError("Expected a single checkpoint directory name")
        if not callable(self.choices):
            raise TypeError("Expected a setup choices callback")
        if self.autosave_action is not None and not callable(self.autosave_action):
            raise TypeError("Expected an autosave action factory")
        if not isinstance(self.start_label, str) or not self.start_label.strip():
            raise ValueError("Expected a non-empty session start label")
        if (
            self.new_game_toggle is not None
            and type(self.new_game_toggle) is not NewGameToggle
        ):
            raise TypeError("Expected a NewGameToggle")


@dataclass(frozen=True)
class MapAssets:
    """One immutable generation of the engine's north-up map textures."""

    regions: Path
    terrain: Path
    metadata: Path


@dataclass(frozen=True, slots=True)
class MapRoute:
    """One active unit movement path projected onto the map in (longitude, latitude) degrees."""

    unit_id: str
    owner: str
    affiliation: str
    action_label: str
    status_label: str
    waypoints: tuple[tuple[float, float], ...]

    def __post_init__(self) -> None:
        if self.affiliation not in ("own", "allied", "hostile", "neutral"):
            raise ValueError(f"Unsupported route affiliation: {self.affiliation}")
        if len(self.waypoints) < 2:
            raise ValueError("MapRoute requires at least two waypoints")


@dataclass(frozen=True)
class MapPresentation:
    """Resolve local assets once and project political colors from snapshots."""

    assets: Callable[[Path], MapAssets]
    region_colors: Callable[[Snapshot], Mapping[int, tuple[int, ...]]]
    unit_groups: Callable[[Snapshot], pl.DataFrame] | None = None
    overlay_key: Callable[[], object] | None = None
    unit_key: Callable[[], object] | None = None
    battles: Callable[[Snapshot], pl.DataFrame] | None = None
    unit_drag_owner: Callable[[Snapshot], str | None] | None = None
    unit_routes: Callable[[Snapshot, frozenset[str]], Sequence[MapRoute]] | None = None
    country_focus: Callable[[Snapshot, str], tuple[float, float] | None] | None = None
    globe_time: Callable[[Snapshot], float | None] | None = None

    def __post_init__(self) -> None:
        if not callable(self.assets) or not callable(self.region_colors):
            raise TypeError("Map presentation requires assets and region colors")
        if self.unit_groups is not None and not callable(self.unit_groups):
            raise TypeError("Map unit groups must be callable")
        if self.overlay_key is not None and not callable(self.overlay_key):
            raise TypeError("Map overlay key must be callable")
        if self.unit_key is not None and not callable(self.unit_key):
            raise TypeError("Map unit key must be callable")
        if self.battles is not None and not callable(self.battles):
            raise TypeError("Map battles must be callable")
        if self.unit_drag_owner is not None and (
            not callable(self.unit_drag_owner) or self.unit_groups is None
        ):
            raise TypeError("Unit gestures require an owner callback and unit groups")
        if self.unit_routes is not None and (
            not callable(self.unit_routes) or self.unit_groups is None
        ):
            raise TypeError("Unit routes require a routes callback and unit groups")
        if self.globe_time is not None and not callable(self.globe_time):
            raise TypeError("Globe time callback must be callable")
        if self.country_focus is not None and not callable(self.country_focus):
            raise TypeError("Country focus callback must be callable")


@dataclass(frozen=True)
class UIExtension:
    build: Callable[[Resources], tuple[UIFeature, ...]]
    api_version: int = UI_API_VERSION
    legacy_layout: bool = False
    setup: SessionSetup | None = None
    map_presentation: MapPresentation | None = None


UI_FEATURES = CapabilitySpec(
    "client.ui.features.v1",
    contract=UIFeature,
    semantics="ordered",
    description="Session-local UI features in manifest dependency and declaration order.",
)


@dataclass(frozen=True)
class UIPlan:
    extensions: tuple[tuple[str, Resources, UIExtension], ...] = ()

    @property
    def legacy_layout(self) -> bool:
        return any(ext.legacy_layout for _, _, ext in self.extensions)

    @property
    def setup(self) -> SessionSetup | None:
        contributions = [
            ext.setup for _, _, ext in self.extensions if ext.setup is not None
        ]
        if not contributions:
            return None
        if len(contributions) != 1 or self.legacy_layout:
            raise ValueError("Only one independent session setup is allowed")
        if not isinstance(contributions[0], SessionSetup):
            raise TypeError("Invalid session setup")
        return contributions[0]

    @property
    def map_presentation(self) -> MapPresentation | None:
        contributions = [
            ext.map_presentation
            for _, _, ext in self.extensions
            if ext.map_presentation is not None
        ]
        if not contributions:
            return None
        if len(contributions) != 1 or self.legacy_layout:
            raise ValueError("Only one independent map presentation is allowed")
        if not isinstance(contributions[0], MapPresentation):
            raise TypeError("Invalid map presentation")
        return contributions[0]

    def compose(self) -> tuple[UIFeature, ...]:
        # Factories keep closures, presenters and panel instances local to a view.
        registry = CapabilityRegistry((UI_FEATURES,))
        order = 0
        owners: dict[tuple[str, str], str] = {}

        for owner, resources, extension in self.extensions:
            if extension.api_version != UI_API_VERSION:
                raise ValueError(f"{owner}: unsupported UI API {extension.api_version}")
            if extension.legacy_layout:
                _claim(owners, "layout", "legacy", owner)
            for feature in extension.build(resources):
                _validate_feature(feature)
                _claim_feature_owners(owners, feature, owner)
                registry.register_provider(
                    CapabilityProvider(
                        UI_FEATURES.id,
                        feature,
                        owner_mod=owner,
                        owner_feature=feature.id,
                        provider_id=feature.id,
                        order=order,
                    )
                )
                order += 1
        features = registry.resolve_all(UI_FEATURES.id)
        _validate_navigation(features, owners)
        return features


def _claim_feature_owners(
    owners: dict[tuple[str, str], str], feature: UIFeature, owner: str
) -> None:
    _claim(owners, "feature", feature.id, owner)
    if feature.image_directory is not None:
        _claim(owners, "image directory", "session", owner)
    if feature.layout_directory is not None:
        _claim(owners, "layout directory", "session", owner)
    if feature.audio_directory is not None:
        _claim(owners, "audio directory", "session", owner)
    if feature.provides_menu:
        _claim(owners, "menu", "return", owner)
    for panel in feature.panels:
        _claim(owners, "panel", panel.id, owner)
        if panel.hotkey:
            _claim(owners, "shortcut", panel.hotkey.upper(), owner)
    for item in feature.navigation:
        _claim(owners, "navigation", item.title, owner)


def _validate_feature(feature: object) -> None:
    if not isinstance(feature, UIFeature):
        raise TypeError("Expected a UIFeature")
    if type(feature.provides_menu) is not bool or (
        feature.provides_menu and feature.hud is None
    ):
        raise ValueError(f"{feature.id}: menu provider requires a HUD")
    for draw in (
        feature.hud,
        feature.context_actions,
        feature.map_overlay,
        feature.image_directory,
        feature.layout_directory,
        feature.audio_directory,
    ):
        if draw is not None and not callable(draw):
            raise TypeError(f"{feature.id}: invalid draw callback")
    for panel in feature.panels:
        if not callable(panel.factory) or not isinstance(panel.hotkey, str):
            raise TypeError(f"{feature.id}: invalid panel binding")


def _validate_navigation(
    features: tuple[UIFeature, ...], owners: dict[tuple[str, str], str]
) -> None:
    for feature in features:
        for item in feature.navigation:
            if ("panel", item.panel_id) not in owners:
                raise ValueError(f"Unknown panel {item.panel_id}")


def _claim(owners: dict[tuple[str, str], str], kind: str, key: str, owner: str) -> None:
    if not isinstance(key, str) or not key or key != key.strip():
        raise ValueError(f"{owner}: invalid {kind} identifier")
    previous = owners.get((kind, key))
    if previous is not None:
        raise ValueError(f"Duplicate {kind} {key}: {previous}, {owner}")
    owners[kind, key] = owner
