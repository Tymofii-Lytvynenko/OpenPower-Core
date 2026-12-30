from __future__ import annotations

from src.client.services.game_settings_service import GameSettingsService
from src.client.ui.components.reference_options_window_content import (
    REFERENCEOptionsWindowContent,
)
from src.client.ui.components.settings_content import GameSettingsContent
from src.client.ui.core.containers import WindowManager
from src.client.ui.core.instrumented_imgui import imgui
from src.client.ui.core.panel_context import PanelRenderContext


class SettingsPanel:
    def __init__(self, settings_service: GameSettingsService | None, window):
        self._content = (
            REFERENCEOptionsWindowContent(
                GameSettingsContent(settings_service, window, staged=True),
                "settings",
            )
            if settings_service is not None and window is not None
            else None
        )

    def render(self, state, context: PanelRenderContext) -> bool:
        with WindowManager.window("SETTINGS", x=800, y=90, w=460, h=480) as is_open:
            if not is_open:
                if self._content is not None:
                    self._content.discard()
                return False
            if self._content is None:
                imgui.text_disabled("Settings unavailable.")
                return True
            if imgui.is_window_appearing():
                self._content.begin_session()
            self._content.render()
            if imgui.button("APPLY", test_id="settings.apply"):
                return self._content.apply() is False
            imgui.same_line()
            if imgui.button("CANCEL", test_id="settings.cancel"):
                self._content.discard()
                return False
            return True
