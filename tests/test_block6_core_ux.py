"""Block 6 Core UX tests: AudioService SFX/playlists, audio settings, and ESC hierarchy."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import arcade
import pytest

from src.client.services.audio_service import AudioService
from src.client.services.game_settings_service import GameSettingsService
from src.client.ui.components.hud.panel_manager import PanelManager
from src.client.ui.components.shared.save_game_dialog import SaveGameDialog
from src.client.views.module_view import ModuleView


def check(condition: object) -> None:
    if not condition:
        raise AssertionError("Check failed")


def test_audio_service_sfx_caching_and_separate_volumes(tmp_path: Path) -> None:
    sfx = tmp_path / "click.wav"
    sfx.write_bytes(b"RIFF")
    sound_obj = object()
    service = AudioService()
    service.set_sfx_volume(0.6)

    with (
        patch(
            "src.client.services.audio_service.arcade.load_sound",
            return_value=sound_obj,
        ) as load_sound,
        patch(
            "src.client.services.audio_service.arcade.play_sound",
            return_value=object(),
        ) as play_sound,
    ):
        check(service.play_sfx(sfx) is True)
        check(service.play_sfx(sfx, volume_scale=0.5) is True)

    # Cached Sound handle is loaded only once across repeated plays.
    load_sound.assert_called_once_with(sfx)
    check(play_sound.call_count == 2)
    check(play_sound.call_args_list[0].kwargs["volume"] == 0.6)
    check(abs(play_sound.call_args_list[1].kwargs["volume"] - 0.3) < 1e-9)

    # Muted SFX channel or missing file returns False without touching arcade.
    service.set_sfx_volume(0.0)
    check(service.play_sfx(sfx) is False)
    service.set_sfx_volume(0.8)
    check(service.play_sfx(tmp_path / "absent.wav") is False)


def test_audio_service_adaptive_playlist_advances_on_update(tmp_path: Path) -> None:
    t1 = tmp_path / "stem1.wav"
    t2 = tmp_path / "stem2.wav"
    t1.write_bytes(b"1")
    t2.write_bytes(b"2")
    s1 = SimpleNamespace(playing=True, volume=0.5)
    s2 = SimpleNamespace(playing=True, volume=0.5)
    service = AudioService()

    with (
        patch(
            "src.client.services.audio_service.arcade.load_sound",
            side_effect=[object(), object()],
        ),
        patch(
            "src.client.services.audio_service.arcade.play_sound",
            side_effect=[s1, s2],
        ),
        patch("src.client.services.audio_service.arcade.stop_sound"),
    ):
        service.play_playlist([t1, t2])
        check(service.current_track_path == str(t1.resolve()))
        service.update_music()
        check(service.current_track_path == str(t1.resolve()))

        s1.playing = False
        service.update_music()
        check(service.current_track_path == str(t2.resolve()))


def test_game_settings_persists_audio_volumes_and_applies_to_window(
    tmp_path: Path,
) -> None:
    path = tmp_path / "settings.json"
    svc = GameSettingsService.from_path(path)
    window = SimpleNamespace(audio=AudioService())

    updated = replace(svc.settings, music_volume=0.25, sound_volume=0.9)
    svc.apply_options(updated, window)

    check(window.audio.volume == 0.25)
    check(window.audio.sfx_volume == 0.9)

    reloaded = GameSettingsService.from_path(path)
    check(reloaded.settings.music_volume == 0.25)
    check(reloaded.settings.sound_volume == 0.9)


def test_module_view_escape_hierarchy() -> None:
    view = ModuleView.__new__(ModuleView)
    manager = PanelManager()
    dirty_requests: list[str] = []

    class _CleanPanel:
        def render(self, state, context):
            return True

    class _DirtyPanel:
        def render(self, state, context):
            return True

        def request_close(self):
            dirty_requests.append("requested")

    manager.register("FIRST", _CleanPanel(), visible=True)
    manager.register("DIRTY", _DirtyPanel(), visible=True)

    dialog = SaveGameDialog(lambda: [], lambda _: None, lambda _: None, Mock())
    dialog.toggle("load")

    cleared = Mock()
    view._esc_menu_open = False
    view._checkpoint_dialog = dialog
    view.open_context = True
    view.ui = SimpleNamespace(
        manager=manager,
        selected_unit_ids=frozenset(("g1",)),
        clear_unit_selection=cleared,
    )

    # 1. Closes open save/load dialog first.
    view.on_game_key_press(arcade.key.ESCAPE, 0)
    check(dialog.is_open is False)
    check(view.open_context is True)

    # 2. Closes open context menu next.
    view.on_game_key_press(arcade.key.ESCAPE, 0)
    check(view.open_context is False)

    # 3. Closes most recently opened panel (dirty panel triggers request_close).
    view.on_game_key_press(arcade.key.ESCAPE, 0)
    check(dirty_requests == ["requested"])
    manager._panels["DIRTY"].visible = False

    # 4. Closes remaining visible panel.
    view.on_game_key_press(arcade.key.ESCAPE, 0)
    check(manager.is_visible("FIRST") is False)

    # 5. Clears selected units before opening ESC menu.
    view.on_game_key_press(arcade.key.ESCAPE, 0)
    cleared.assert_called_once()
    view.ui.selected_unit_ids = frozenset()

    # 6. Opens ESC pause menu when nothing else is open, and toggles it closed.
    view.on_game_key_press(arcade.key.ESCAPE, 0)
    check(view._esc_menu_open is True)
    view.on_game_key_press(arcade.key.ESCAPE, 0)
    check(view._esc_menu_open is False)


@pytest.mark.parametrize(
    ("panel_ids", "expected_id"),
    [
        (("SETTINGS",), "SETTINGS"),
        (("OPTIONS",), "OPTIONS"),
        (("OPTIONS", "SETTINGS"), "SETTINGS"),
        (("UNRELATED",), None),
    ],
)
def test_module_view_escape_menu_opens_registered_settings_panel(
    panel_ids: tuple[str, ...], expected_id: str | None
) -> None:
    view = ModuleView.__new__(ModuleView)
    manager = PanelManager()
    for panel_id in panel_ids:
        manager.register(panel_id, Mock())
    view._esc_menu_open = True
    view.ui = SimpleNamespace(manager=manager, toggle_checkpoint_load=None)

    # Exercise the actual menu dispatch without requiring an OpenGL window.
    with (
        patch("src.client.views.module_view.imgui") as imgui,
        patch("src.client.views.module_view.UIPrimitives.button") as button,
    ):
        imgui.get_main_viewport.return_value.size = SimpleNamespace(x=1280, y=720)
        imgui.begin.return_value = (True, True)
        button.side_effect = lambda _label, *, test_id, size: (
            test_id == "esc_menu.options"
        )

        check(view._render_esc_menu() is False)

    offered_options = any(
        call.kwargs["test_id"] == "esc_menu.options" for call in button.call_args_list
    )
    check(offered_options == (expected_id is not None))
    check(view._esc_menu_open == (expected_id is None))
    check(
        [p.id for p in manager.get_entries() if p.visible]
        == ([expected_id] if expected_id is not None else [])
    )
