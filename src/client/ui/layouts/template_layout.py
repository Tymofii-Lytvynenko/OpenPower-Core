"""Python runtime support for module-supplied declarative UI template layouts."""

from __future__ import annotations

import contextvars
import json
import math
import os
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

_LAYOUT_DIRECTORY: Path | None = None
_CACHE_CLEAR_CALLBACKS: list[Callable[[], None]] = []
_ACTIVE_LAYOUT: contextvars.ContextVar[TemplateLayoutSession | None] = (
    contextvars.ContextVar("openpower_template_layout", default=None)
)


def register_layout_cache_clear(callback: Callable[[], None]) -> None:
    """Register a cache invalidator invoked whenever the active layout directory changes."""
    if callback not in _CACHE_CLEAR_CALLBACKS:
        _CACHE_CLEAR_CALLBACKS.append(callback)


def set_layout_directory(directory: Path | None) -> None:
    """Set the profile-local directory holding module-provided declarative UI layouts."""
    global _LAYOUT_DIRECTORY
    _LAYOUT_DIRECTORY = directory.resolve() if directory is not None else None
    _load_layout_payload.cache_clear()
    all_template_layouts.cache_clear()
    for clear in _CACHE_CLEAR_CALLBACKS:
        clear()


def get_layout_directory() -> Path | None:
    """Return the active runtime layout directory, or an env override if configured."""
    if _LAYOUT_DIRECTORY is not None:
        return _LAYOUT_DIRECTORY
    env_dir = os.getenv("OPENPOWER_UI_LAYOUT_DIR", "").strip()
    if env_dir:
        return Path(env_dir).resolve()
    return None


_API_KINDS = {
    "button": {"button"},
    "small_button": {"button"},
    "invisible_button": {"meter", "button", "trackbar", "slider"},
    "checkbox": {"toggle"},
    "radio_button": {"toggle", "button"},
    "selectable": {"button", "list_item"},
    "combo": {"combobox"},
    "begin_combo": {"combobox"},
    # Charts and dynamic rows must use their authored bounds instead of
    # inheriting the cursor left by the previous control.
    "begin_child": {"frame", "custom", "label", "combobox", "listbox", "graph"},
    "begin_table": {"listbox", "frame"},
    "list_box": {"combobox", "listbox"},
    # Numeric edit controls are catalogued as `input`, not as text boxes.
    # Leaving that kind unmatched makes their ImGui fields fall back to flow layout.
    "input_text": {"textbox", "text_input", "input"},
    "input_text_multiline": {"textbox", "text_input", "input"},
    "input_int": {"textbox", "text_input", "input"},
    "input_float": {"textbox", "text_input", "input"},
    "slider_int": {"slider", "trackbar"},
    "slider_float": {"slider", "trackbar"},
    "progress_bar": {"meter", "progressbar"},
    "text": {"label"},
    "text_unformatted": {"label"},
    "text_colored": {"label"},
    "text_disabled": {"label"},
    "text_wrapped": {"label"},
    "bullet_text": {"label"},
    "label_text": {"label"},
}


@dataclass(frozen=True, slots=True)
class TemplateRect:
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True, slots=True)
class TemplateTabLayout:
    button_type: str
    button_width: float
    button_height: float
    button_distance: float
    button_offset_left: float
    frame_offset_top: float
    active_tab: int
    tab_names: tuple[str, ...]

    @property
    def page_offset_y(self) -> float:
        return self.button_height - self.frame_offset_top


@dataclass(frozen=True, slots=True)
class TemplateComponent:
    path: str
    component_id: str
    kind: str
    component_type: str
    parent: str
    order: int
    sequence: int
    z_order: int | None
    rect: TemplateRect
    local_rect: TemplateRect
    anchor: str
    text_token: str
    tooltip_token: str
    enabled: bool
    visible: bool
    text_offset: tuple[float, float] = (0.0, 0.0)
    text_align: str = ""
    font_size: float | None = None
    tab_layout: TemplateTabLayout | None = None


@dataclass(frozen=True, slots=True)
class TemplateWindowLayout:
    template: str
    width: int
    height: int
    sections: tuple[str, ...]
    components: tuple[TemplateComponent, ...]
    component_template_sizes: dict[str, tuple[float, float]] = field(
        default_factory=dict
    )
    titlebar_close: TemplateComponent | None = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        # Both title selection and rendering query this on every frame.
        object.__setattr__(self, "titlebar_close", _resolve_titlebar_close(self))

    def components_named(self, component_id: str) -> tuple[TemplateComponent, ...]:
        wanted = component_id.casefold()
        return tuple(
            component
            for component in self.components
            if component.component_id.casefold() == wanted
        )

    def component(self, path_or_id: str) -> TemplateComponent | None:
        for component in self.components:
            if component.path == path_or_id:
                return component
        matches = self.components_named(path_or_id)
        return matches[0] if matches else None


def _rect(payload: dict) -> TemplateRect:
    return TemplateRect(
        float(payload.get("x", 0)),
        float(payload.get("y", 0)),
        float(payload.get("width", 0)),
        float(payload.get("height", 0)),
    )


@lru_cache(maxsize=1)
def _load_layout_payload() -> dict:
    directory = get_layout_directory()
    if directory is None:
        return {}
    data_path = directory / "ui_layouts.json"
    if not data_path.is_file():
        return {}
    with data_path.open("r", encoding="utf-8") as source:
        return json.load(source)


@lru_cache(maxsize=1)
def all_template_layouts() -> dict[str, TemplateWindowLayout]:
    payload = _load_layout_payload()
    if not payload or "windows" not in payload:
        return {}

    component_template_sizes = {
        name: (float(size["width"]), float(size["height"]))
        for name, size in payload.get("component_template_sizes", {}).items()
    }
    layouts = {}
    for window_id, raw in payload["windows"].items():
        components = tuple(
            TemplateComponent(
                path=item["path"],
                component_id=item["id"],
                kind=item["kind"],
                component_type=item["type"],
                parent=item["parent"],
                order=int(item["order"]),
                sequence=int(item["sequence"]),
                z_order=(
                    int(item["z_order"]) if item.get("z_order") is not None else None
                ),
                rect=_rect(item["rect"]),
                local_rect=_rect(item["local_rect"]),
                anchor=item["anchor"],
                text_token=item["text_token"],
                tooltip_token=item.get("tooltip_token", ""),
                enabled=bool(item["enabled"]),
                visible=bool(item["visible"]),
                text_offset=tuple(item.get("text_offset", (0.0, 0.0))),
                text_align=item.get("text_align", ""),
                font_size=(
                    float(item["font_size"])
                    if item.get("font_size") is not None
                    else None
                ),
                tab_layout=(
                    TemplateTabLayout(
                        button_type=str(item["tab_layout"].get("button_type", "")),
                        button_width=float(item["tab_layout"]["button_width"]),
                        button_height=float(item["tab_layout"]["button_height"]),
                        button_distance=float(
                            item["tab_layout"].get("button_distance", 0)
                        ),
                        button_offset_left=float(
                            item["tab_layout"].get("button_offset_left", 0)
                        ),
                        frame_offset_top=float(
                            item["tab_layout"].get("frame_offset_top", 0)
                        ),
                        active_tab=int(item["tab_layout"].get("active_tab", 1)),
                        tab_names=tuple(
                            str(name)
                            for name in item["tab_layout"].get("tab_names", ())
                        ),
                    )
                    if item.get("tab_layout") is not None
                    else None
                ),
            )
            for item in raw["components"]
        )
        layouts[window_id] = TemplateWindowLayout(
            template=raw["template"],
            width=int(raw["width"]),
            height=int(raw["height"]),
            sections=tuple(raw["sections"]),
            components=components,
            component_template_sizes=component_template_sizes,
        )
    return layouts


def get_template_layout(template: str) -> TemplateWindowLayout:
    try:
        return all_template_layouts()[template]
    except KeyError as error:
        raise KeyError(
            f"No reachable template window layout is registered for {template!r}."
        ) from error


def resolve_template_layout(
    template: str | None,
    *,
    test_id: str | None = None,
    title: str = "",
) -> TemplateWindowLayout | None:
    payload = _load_layout_payload()
    by_test_id = payload.get("window_template_by_test_id", {})
    by_title = payload.get("window_template_by_title", {})
    resolved_template = template or by_test_id.get(test_id or "")
    if resolved_template is None:
        resolved_template = by_title.get(
            title.split("###", 1)[0].strip().casefold()
        )
    if not resolved_template:
        return None
    return all_template_layouts().get(resolved_template)


class TemplateLayoutSession:
    """Places explicitly bound Python widgets into their source template rectangles."""

    def __init__(
        self,
        layout: TemplateWindowLayout,
        window_position: tuple[float, float],
        window_size: tuple[float, float],
    ) -> None:
        self.layout = layout
        self.window_position = window_position
        self.window_size = window_size
        self._used: set[str] = set()
        self._tab_page_offsets_applied: set[str] = set()
        self._rects = self._resolve_anchored_rects()

    def _resolve_anchored_rects(self) -> dict[str, TemplateRect]:
        rects: dict[str, TemplateRect] = {}
        components_by_path = {
            component.path: component for component in self.layout.components
        }
        root = TemplateRect(0.0, 0.0, self.window_size[0], self.window_size[1])

        for component in self.layout.components:
            if not component.parent:
                rects[component.path] = root
                continue

            parent = components_by_path.get(component.parent)
            parent_rect = rects.get(component.parent, root)
            template_size = (
                self.layout.component_template_sizes.get(parent.component_type)
                if parent is not None
                else None
            )
            source_parent_width = (
                template_size[0]
                if template_size is not None
                else self.layout.width
                if parent is None
                else parent.local_rect.width
            )
            source_parent_height = (
                template_size[1]
                if template_size is not None
                else self.layout.height
                if parent is None
                else parent.local_rect.height
            )
            delta_width = parent_rect.width - source_parent_width
            delta_height = parent_rect.height - source_parent_height
            x = component.local_rect.x
            y = component.local_rect.y
            width = component.local_rect.width
            height = component.local_rect.height
            anchors = {
                part.strip().casefold()
                for part in component.anchor.split(",")
                if part.strip()
            }
            # template omits Anchor for default-anchored controls; WinForms defaults to Top|Left.
            # https://learn.microsoft.com/en-us/dotnet/api/system.windows.forms.control.anchor
            if not anchors:
                anchors = {"top", "left"}

            if "left" in anchors and "right" in anchors:
                width = max(0.0, width + delta_width)
            elif "right" in anchors:
                x += delta_width
            elif "left" not in anchors:
                x += delta_width / 2.0

            if "top" in anchors and "bottom" in anchors:
                height = max(0.0, height + delta_height)
            elif "bottom" in anchors:
                y += delta_height
            elif "top" not in anchors:
                y += delta_height / 2.0

            rects[component.path] = TemplateRect(
                parent_rect.x + x,
                parent_rect.y + y,
                width,
                height,
            )
        return rects

    def rect_for(self, component: TemplateComponent | str) -> TemplateRect:
        path = component.path if isinstance(component, TemplateComponent) else component
        return self._rects.get(path, TemplateRect(0.0, 0.0, 0.0, 0.0))

    def resize_component(
        self, path: str, *, width: float | None = None, height: float | None = None
    ) -> None:
        """Apply verified source Update geometry only to this rendered instance."""
        rect = self.rect_for(path)
        self._rects[path] = replace(
            rect,
            width=rect.width if width is None else max(0, width),
            height=rect.height if height is None else max(0, height),
        )

    def move_component(self, path: str, *, x: float = 0.0, y: float = 0.0) -> None:
        """Apply a verified source runtime offset without mutating shared layout data."""
        rect = self.rect_for(path)
        self._rects[path] = replace(rect, x=rect.x + x, y=rect.y + y)

    def move_subtree(self, path: str, *, x: float = 0.0, y: float = 0.0) -> None:
        """Apply one source runtime offset to a component and all of its descendants."""
        prefix = f"{path.rstrip('/')}/"
        paths = [
            component.path
            for component in self.layout.components
            if component.path == path or component.path.startswith(prefix)
        ]
        if not paths:
            raise KeyError(f"No template component exists at {path!r}.")
        for component_path in paths:
            rect = self.rect_for(component_path)
            self._rects[component_path] = replace(
                rect,
                x=rect.x + x,
                y=rect.y + y,
            )

    def tab_button_rect(self, path: str, index: int) -> TemplateRect | None:
        component = self.layout.component(path)
        if component is None or component.tab_layout is None:
            return None
        tab = component.tab_layout
        if index < 0 or index >= len(tab.tab_names):
            return None
        group_rect = self.rect_for(component)
        return TemplateRect(
            group_rect.x
            + tab.button_offset_left
            + index * (tab.button_width + tab.button_distance),
            group_rect.y,
            tab.button_width,
            tab.button_height,
        )

    def apply_tab_page_runtime_geometry(self, path: str) -> TemplateTabLayout | None:
        """Place template tab pages below their auto-generated selector row."""
        component = self.layout.component(path)
        if component is None or component.tab_layout is None:
            return None
        if path not in self._tab_page_offsets_applied:
            for page in self.layout.components:
                if page.parent == path:
                    self.move_subtree(page.path, y=component.tab_layout.page_offset_y)
            self._tab_page_offsets_applied.add(path)
        return component.tab_layout

    def apply_base_window_titlebar_rules(self) -> None:
        """Mirror the inherited GBaseWindow title Apply relocation for this instance."""
        apply_path = f"{self.layout.template}/frmTitle/btnApply"
        lock_path = f"{self.layout.template}/frmTitle/togLockWindow"
        if (
            self.layout.component(apply_path) is None
            or self.layout.component(lock_path) is None
        ):
            return

        apply_rect = self.rect_for(apply_path)
        lock_rect = self.rect_for(lock_path)
        # GBaseWindow::OnCreate hides the lock toggle, then places Apply in its title slot.
        self.move_component(apply_path, x=lock_rect.x - apply_rect.x)

    def scale_subtree_x(self, path: str, scale: float) -> None:
        """Scale a rendered component subtree around its left edge."""
        factor = float(scale)
        if not math.isfinite(factor) or factor <= 0.0:
            raise ValueError("Horizontal layout scale must be finite and positive.")

        root_rect = self._rects.get(path)
        virtual_root = root_rect is None and path == self.layout.template
        if root_rect is None:
            if not virtual_root:
                raise KeyError(f"No template component or layout root has path {path!r}.")
            root_rect = TemplateRect(0.0, 0.0, self.window_size[0], self.window_size[1])

        for component in self.layout.components:
            rect = self._rects.get(component.path)
            if rect is None:
                continue
            if component.path == path:
                self._rects[component.path] = replace(rect, width=rect.width * factor)
            elif component.path.startswith(f"{path}/"):
                self._rects[component.path] = replace(
                    rect,
                    x=root_rect.x + (rect.x - root_rect.x) * factor,
                    width=rect.width * factor,
                )

        if virtual_root:
            self.window_size = (self.window_size[0] * factor, self.window_size[1])

    def place_widget(
        self,
        api_name: str,
        args: Sequence,
        *,
        explicit_id: str | None = None,
        align: str | None = None,
        enabled_override: bool | None = None,
    ) -> tuple[tuple, TemplateComponent] | None:
        if api_name not in _API_KINDS:
            return None

        # Display text and call order depend on live country data. They cannot
        # identify a layout slot: guessing here moved unrelated widgets and
        # corrupted the cursor used by the surrounding ImGui flow layout.
        if not explicit_id:
            return None
        component = self.layout.component(explicit_id)
        source_control_compatibility = component is not None and (
            (
                component.component_type == "frmGradientBar"
                and api_name in {"slider_float", "progress_bar"}
            )
            # The source technology meter is an interactive value control, so it hosts the OpenPower bounded slider.
            or (
                component.component_type == "frmTechnologyMeterBlue"
                and api_name == "slider_float"
            )
            # The source meter shares a row with both quantity fields; a flow-positioned slider would overflow the fixed popup.
            or (component.component_type == "frmSplitMeter" and api_name == "slider_int")
            or (component.component_type == "lstComboArrowUp" and api_name == "begin_child")
            or (component.component_type == "g_def_lstbx" and api_name == "begin_child")
            # The scenario details tab control is the source-sized host for OpenPower's read-only tabs.
            or (component.component_type == "g_def_tabbd" and api_name == "begin_child")
            or (component.component_type == "g_def_toggl" and api_name == "invisible_button")
            # Normal template toggles also use this custom-drawn, source-sized hit box.
            or (component.kind == "toggle" and api_name == "invisible_button")
            # Unit-list row frames are the source selection targets; the frame carries the click area.
            or (
                component.component_type == "g_def_frame"
                and api_name == "invisible_button"
                and component.path.startswith(
                    "Unit_List_Window_New/frmInner/frmList/frmList/frm"
                )
            )
            # REFERENCE implements this vertical scroll track as a custom template object rather than a native widget.
            or (component.component_type == "vscrNormal" and api_name == "invisible_button")
            # The country selector uses a custom popup over the source listbox slot.
            or (component.component_type == "cboListboxLess" and api_name == "button")
            # The create window reuses its source-rendered cost label as an editable value.
            or (
                component.path
                == (
                    "Unit_New_Design/frmDesignSpecs/frm1stLvlInner1/"
                    "frmUnitInfo1/txtCost"
                )
                and api_name == "input_float"
            )
            # OpenPower exposes training selection and points in the source's value-label slots.
            or (
                component.path
                == ("Covert_Actions_Cell_Training/frmInner/frmCell/txtName")
                and api_name == "combo"
            )
            or (
                component.path
                == ("Covert_Actions_Cell_Training/frmInner/frmCell/txtTraining")
                and api_name == "slider_float"
            )
        )
        if (
            component is None
            or component.path in self._used
            or not component.visible
            or self._is_native_chrome(component)
            or (
                component.kind not in _API_KINDS[api_name]
                and not source_control_compatibility
            )
        ):
            return None
        self._used.add(component.path)
        # template enabled flags are initial states. Verified Python selection
        # handlers may enable a control without mutating the shared catalog.
        if enabled_override is not None:
            component = replace(component, enabled=bool(enabled_override))
        return self._place(component, api_name, args, align=align)

    @staticmethod
    def _is_native_chrome(component: TemplateComponent) -> bool:
        if component.path.endswith("/frmTitle"):
            return True
        return "/frmTitle/" in component.path and component.component_id in {
            "btnExit",
            "togLockWindow",
            "lblTitle",
        }

    @staticmethod
    def _label(api_name: str, args: Sequence) -> str:
        index = 1 if api_name == "text_colored" else 0
        if len(args) <= index:
            return ""
        value = args[index]
        return value.split("##", 1)[0] if isinstance(value, str) else ""

    def _place(
        self,
        component: TemplateComponent,
        api_name: str,
        args: Sequence,
        *,
        align: str | None = None,
    ) -> tuple[tuple, TemplateComponent]:
        from src.client.ui.core.instrumented_imgui import imgui

        rect = self.rect_for(component)
        x = self.window_position[0] + rect.x - imgui.get_scroll_x()
        y = self.window_position[1] + rect.y - imgui.get_scroll_y()
        width = rect.width
        height = rect.height
        x, y = self._label_position(component, api_name, args, align, rect, x, y)
        imgui.set_cursor_screen_pos((x, y))
        return self._size_widget(api_name, tuple(args), width, height), component

    def _label_position(
        self,
        component: TemplateComponent,
        api_name: str,
        args: Sequence,
        align: str | None,
        rect: TemplateRect,
        x: float,
        y: float,
    ) -> tuple[float, float]:
        from src.client.ui.core.instrumented_imgui import imgui

        width, height = rect.width, rect.height
        text_apis = {
            "text",
            "text_unformatted",
            "text_colored",
            "text_disabled",
            "text_wrapped",
            "bullet_text",
            "label_text",
        }
        if align is None:
            if component.text_align.endswith("Right"):
                align = "right"
            elif component.text_align.endswith("Center"):
                align = "center"
        if align in {"right", "center"} and api_name in text_apis:
            text_width = float(imgui.calc_text_size(self._label(api_name, args)).x)
            if align == "right":
                x += max(0.0, width - text_width)
            else:
                x += max(0.0, (width - text_width) / 2.0)
        if api_name in text_apis:
            # Some source labels overlap neighboring controls geometrically;
            # their TextOffset keeps the actual text clear of those controls.
            x += component.text_offset[0]
            y += component.text_offset[1]
            if component.text_align.startswith("Middle"):
                text_height = (
                    float(
                        imgui.calc_text_size(
                            self._label(api_name, args),
                            wrap_width=max(1.0, width - abs(component.text_offset[0])),
                        ).y
                    )
                    if api_name == "text_wrapped"
                    else float(imgui.get_font_size())
                )
                y += max(0.0, (height - text_height) / 2.0)
        return x, y

    @staticmethod
    def _size_widget(api_name: str, args: tuple, width: float, height: float) -> tuple:
        from src.client.ui.core.instrumented_imgui import imgui

        size = (width, height)
        if api_name in {"button", "invisible_button"}:
            return (*args[:1], size, *args[2:])
        if api_name in {"combo", "begin_combo", "list_box"} or api_name.startswith(
            ("input_", "slider_")
        ):
            imgui.set_next_item_width(width)
        index = {
            "begin_child": 1,
            "progress_bar": 1,
            "begin_table": 3,
            "input_text_multiline": 2,
        }.get(api_name)
        if index is not None and len(args) > index:
            return (*args[:index], size, *args[index + 1 :])
        return args


@contextmanager
def use_template_layout(session: TemplateLayoutSession) -> Iterator[TemplateLayoutSession]:
    token = _ACTIVE_LAYOUT.set(session)
    try:
        yield session
    finally:
        _ACTIVE_LAYOUT.reset(token)


@contextmanager
def template_style() -> Iterator[None]:
    """Use logical metrics that fit the source's 12–18 px control slots."""
    from src.client.ui.core.instrumented_imgui import imgui

    style = imgui.get_style()
    scale = max(0.1, float(style.font_scale_main) * float(style.font_scale_dpi))
    # The general theme's 10px vertical padding made 16px source inputs overlap.
    imgui.push_font(None, 12.0 / scale)
    imgui.push_style_var(imgui.StyleVar_.frame_padding, (3.0, 1.0))
    imgui.push_style_var(imgui.StyleVar_.item_spacing, (4.0, 3.0))
    try:
        yield
    finally:
        imgui.pop_style_var(2)
        imgui.pop_font()


def active_template_layout() -> TemplateLayoutSession | None:
    return _ACTIVE_LAYOUT.get()


def suspend_template_layout() -> contextvars.Token | None:
    if _ACTIVE_LAYOUT.get() is None:
        return None
    return _ACTIVE_LAYOUT.set(None)


def resume_template_layout(token: contextvars.Token | None) -> None:
    if token is not None:
        _ACTIVE_LAYOUT.reset(token)


def draw_template_separator(
    component_path: str, *, color: tuple, thickness: float = 1.0
) -> bool:
    """Draw a template divider along the source rectangle's longer axis."""
    session = active_template_layout()
    component = session.layout.component(component_path) if session else None
    if component is None or not component.visible:
        return False

    rect = session.rect_for(component)
    if rect.width <= 0 or rect.height <= 0:
        return False

    from src.client.ui.core.instrumented_imgui import imgui

    x = session.window_position[0] + rect.x
    y = session.window_position[1] + rect.y
    if rect.height > rect.width:
        start = (x + rect.width / 2.0, y)
        end = (start[0], y + rect.height)
    else:
        start = (x, y + rect.height / 2.0)
        end = (x + rect.width, start[1])
    imgui.get_window_draw_list().add_line(
        start, end, imgui.get_color_u32(color), thickness
    )
    return True


def create_template_layout_session(
    template: str,
    window_position: tuple[float, float],
    window_size: tuple[float, float],
) -> TemplateLayoutSession:
    return TemplateLayoutSession(get_template_layout(template), window_position, window_size)


@contextmanager
def template_child_frame(
    component_path: str,
    *,
    padding: tuple[float, float] = (2.0, 1.0),
    bordered: bool = True,
    window_flags: int = 0,
    test_id: str | None = None,
) -> Iterator[bool]:
    """Render a child region at a named template frame's exact rectangle."""
    from src.client.ui.core.instrumented_imgui import imgui

    session = active_template_layout()
    component = session.layout.component(component_path) if session else None
    if component is None:
        yield False
        return

    child_flags = imgui.ChildFlags_.borders if bordered else 0
    imgui.push_style_var(imgui.StyleVar_.window_padding, padding)
    rect = session.rect_for(component)
    opened = imgui.begin_child(
        f"{component.component_id}##template:{component.path}",
        (rect.width, rect.height),
        child_flags=child_flags,
        window_flags=window_flags,
        layout_slot=component.path,
        test_id=test_id,
    )
    imgui.pop_style_var()
    try:
        yield opened
    finally:
        imgui.end_child()


def render_template_title(
    layout: TemplateWindowLayout,
    title: str,
    session: TemplateLayoutSession | None = None,
) -> None:
    """Draw the title text in the source title-label rectangle using OpenPower styling."""
    title_frame = next(
        (
            component
            for component in layout.components
            if component.path.endswith("/frmTitle")
        ),
        None,
    )
    title_label = next(
        (
            component
            for component in layout.components
            if component.component_id == "lblTitle"
            and component.parent.endswith("/frmTitle")
        ),
        None,
    )
    if title_frame is None or title_label is None:
        return

    from src.client.ui.core.instrumented_imgui import imgui
    from src.client.ui.core.theme import GAMETHEME

    session = session or TemplateLayoutSession(
        layout,
        (0.0, 0.0),
        (float(layout.width), float(layout.height)),
    )
    window_position = imgui.get_window_pos()
    old_cursor = imgui.get_cursor_screen_pos()
    frame = session.rect_for(title_frame)
    frame_min = (
        float(window_position.x) + frame.x,
        float(window_position.y) + frame.y,
    )
    frame_max = (
        frame_min[0] + frame.width,
        frame_min[1] + frame.height,
    )
    imgui.get_window_draw_list().add_rect_filled(
        frame_min,
        frame_max,
        imgui.get_color_u32(GAMETHEME.colors.bg_popup),
    )

    label = session.rect_for(title_label)
    imgui.set_cursor_screen_pos(
        (
            float(window_position.x) + label.x,
            float(window_position.y) + label.y,
        )
    )
    # Native ImGui hides ID suffixes; custom source title bars must do the same.
    imgui.text_colored(GAMETHEME.colors.text_main, title.split("##", 1)[0])
    inner_frame = next(
        (
            component
            for component in layout.components
            if component.component_id == "frmInner"
        ),
        None,
    )
    if inner_frame is None:
        imgui.set_cursor_screen_pos(old_cursor)
    else:
        inner_rect = session.rect_for(inner_frame)
        imgui.set_cursor_screen_pos(
            (
                float(window_position.x) + inner_rect.x,
                float(window_position.y) + inner_rect.y,
            )
        )


def template_titlebar_close(layout: TemplateWindowLayout) -> TemplateComponent | None:
    return layout.titlebar_close


def _resolve_titlebar_close(layout: TemplateWindowLayout) -> TemplateComponent | None:
    close = next(
        (
            component
            for component in layout.components
            if component.component_id == "btnExit" and "/frmTitle/" in component.path
        ),
        None,
    )
    if close is None:
        return None
    # The base window stores btnExit at its original width. A derived
    # window can be narrower and still fit the right-anchored button.
    session = TemplateLayoutSession(layout, (0, 0), (layout.width, layout.height))
    rect = session.rect_for(close)
    if (
        rect.x < 0
        or rect.y < 0
        or rect.x + rect.width > layout.width
        or rect.y + rect.height > layout.height
    ):
        return None
    return close
