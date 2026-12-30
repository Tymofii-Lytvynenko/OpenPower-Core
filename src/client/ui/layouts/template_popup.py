"""Source-sized modal scope shared by composed question dialogs."""
from contextlib import contextmanager

from src.client.ui.core.instrumented_imgui import imgui
from src.client.ui.core.testability import semantic_region
from src.client.ui.layouts.template_layout import (
    create_template_layout_session,
    get_template_layout,
    render_template_title,
    template_style,
    template_titlebar_close,
    use_template_layout,
)
from src.client.ui.layouts.template_message_geometry import (
    TemplateMessageGeometry,
    apply_template_message_geometry,
)


@contextmanager
def template_popup_modal(
    popup_id,
    template,
    *,
    title=None,
    test_id=None,
    message_geometry: TemplateMessageGeometry | None = None,
    movable=False,
):
    layout = get_template_layout(template)
    viewport = imgui.get_main_viewport()
    imgui.set_next_window_pos(viewport.get_center(), imgui.Cond_.appearing, imgui.ImVec2(.5, .5))
    window_height = message_geometry.window_height if message_geometry is not None else layout.height
    imgui.set_next_window_size((layout.width, window_height), imgui.Cond_.appearing)
    flags = (imgui.WindowFlags_.no_title_bar | imgui.WindowFlags_.no_resize
             | imgui.WindowFlags_.no_saved_settings)
    if not movable:
        flags |= imgui.WindowFlags_.no_move
    with template_style():
        imgui.push_style_var(imgui.StyleVar_.window_padding, (0, 0))
        try:
            opened, _ = imgui.begin_popup_modal(popup_id, None, flags)
        finally:
            imgui.pop_style_var()
        popup_begun = bool(opened)
        try:
            if not opened:
                if test_id:
                    with semantic_region(test_id, title or template, visible=False):
                        yield False
                else:
                    yield False
            else:
                position, size = imgui.get_window_pos(), imgui.get_window_size()
                session = create_template_layout_session(template, (position.x, position.y), (size.x, size.y))
                if message_geometry is not None:
                    apply_template_message_geometry(session, message_geometry)
                with use_template_layout(session):
                    if title:
                        render_template_title(layout, title, session)
                        close_component = template_titlebar_close(layout)
                        if close_component is None:
                            close_component = next(
                                (
                                    component for component in layout.components
                                    if component.component_id == "btnExit"
                                    and "/frmTitle/" in component.path
                                ),
                                None,
                            )
                        if close_component is not None:
                            close_rect = session.rect_for(close_component)
                            # Some source dialogs retain a shared title-bar slot wider than their content root.
                            # Keep the template root dimensions exact and bring only that close hitbox into the popup.
                            close_x = min(
                                max(float(close_rect.x), 0.0),
                                max(0.0, float(size.x) - float(close_rect.width)),
                            )
                            close_y = min(
                                max(float(close_rect.y), 0.0),
                                max(0.0, float(size.y) - float(close_rect.height)),
                            )
                            imgui.set_cursor_screen_pos((
                                float(position.x) + close_x,
                                float(position.y) + close_y,
                            ))
                            close_id = f"{test_id}.close" if test_id else f"template.{template}.close"
                            if imgui.button("×", (close_rect.width, close_rect.height), test_id=close_id):
                                imgui.close_current_popup()
                                opened = False
                            inner_frame = layout.component("frmInner")
                            if inner_frame is not None:
                                inner_rect = session.rect_for(inner_frame)
                                imgui.set_cursor_screen_pos((
                                    float(position.x) + inner_rect.x,
                                    float(position.y) + inner_rect.y,
                                ))
                    if test_id:
                        with semantic_region(test_id, title or template, visible=opened):
                            yield opened
                    else:
                        yield opened
        finally:
            if popup_begun:
                if title:
                    # Absolute template title coordinates need a submitted item to finalize popup bounds.
                    imgui.dummy((1.0, 1.0))
                imgui.end_popup()
