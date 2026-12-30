from pathlib import Path
from unittest.mock import Mock

import pytest
from test_autosave_scheduler import Client, Settings
from test_reference_options_window_content_coverage import (
    FakeSession,
    FakeWidgets,
    install,
)

from src.client.services.autosave_scheduler import AutosaveScheduler
from src.client.services.game_settings_service import GameSettingsService
from src.client.ui.components.reference_options_window_content import (
    REFERENCEOptionsWindowContent,
)
from src.client.ui.components.settings_content import GameSettingsContent
from src.shared.actions import ActionSaveGame
from src.shared.ui_sdk import SessionSetup


def test_profile_hook_tracks_visibility_and_local_name_is_staged(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    content = GameSettingsContent(
        GameSettingsService.from_path(path), None, staged=True
    )
    editor = REFERENCEOptionsWindowContent(content, "settings", source_tabs_only=True)
    imgui = install(monkeypatch, session=FakeSession())
    imgui.is_window_appearing.side_effect = [True, False, False, True]
    imgui.input_int.return_value = False, 15
    imgui.input_text.side_effect = lambda label, value, *args, **kwargs: (
        (True, "Олена") if label == "##player_name" else (False, value)
    )
    controls = Mock()
    editor.render(profile_controls=controls)
    controls.assert_called_once_with(True)
    if GameSettingsService.from_path(path).settings.player_name:
        raise AssertionError("Draft leaked into the local profile")
    editor.discard()
    if content.options.player_name:
        raise AssertionError("Name survived discard")
    editor.render(profile_controls=controls)
    controls.assert_called_with(False)
    FakeWidgets.clicks = {"settings.options.tab.sound"}
    editor.render(profile_controls=controls)
    if controls.call_count != 2:
        raise AssertionError("Profile controls rendered on a different tab")
    if (
        editor.apply() is not True
        or GameSettingsService.from_path(path).settings.player_name != "Олена"
    ):
        raise AssertionError("Local name did not persist")
    FakeWidgets.clicks.clear()
    editor.render(profile_controls=controls)
    controls.assert_called_with(True)


def test_factory_is_optional_and_drafts_validate_the_final_name(tmp_path):
    setup = SessionSetup(lambda state: (), "checkpoints")
    if setup.autosave_action is not None:
        raise AssertionError("Unexpected module autosave")
    with pytest.raises(TypeError, match="factory"):
        SessionSetup(lambda state: (), "checkpoints", autosave_action=object())

    def validate(name):
        if len(name) > 10:
            raise ValueError("Too long")

    service = GameSettingsService.from_path(tmp_path / "settings.json")
    content = GameSettingsContent(
        service, None, staged=True, validate_autosave=validate
    )
    content.update_options(
        autosave_enabled=True, autosave_incremental=True, autosave_name="Example"
    )
    if content.apply() is not False or content.autosave_validation_error != "Too long":
        raise AssertionError("Missing suffix validation")
    content.discard()
    if content.options != service.settings or service.settings.autosave_enabled:
        raise AssertionError("Unexpected draft commit")
    content.update_options(autosave_enabled=False, autosave_name="LongUnusedName")
    if content.apply() is not True:
        raise AssertionError("Unused slot names should not block disabling autosave")


@pytest.mark.parametrize("failure", ["timeout", "rejected", "invalid", "offline"])
def test_module_sends_once_and_reports_failure_once_per_interval(failure):
    clock = Mock(return_value=0)
    client = Client()
    factory = Mock(side_effect=ActionSaveGame)
    errors = []
    if failure == "invalid":
        factory.side_effect = ValueError("Reserved")
    if failure == "offline":
        client.send_action = Mock(return_value=None)
    scheduler = AutosaveScheduler(
        Settings(),
        client,
        clock=clock,
        pending_timeout_seconds=5,
        make_action=factory,
        report_error=errors.append,
    )
    clock.return_value = 60
    scheduler.update([])
    factory.assert_called_once_with("local", "Autosave0000")
    records = (
        [{"command_id": "save-1", "status": "rejected", "message": "Manual slot"}]
        if failure == "rejected"
        else []
    )
    clock.return_value = 65
    scheduler.update(records)
    scheduler.update(records)
    if len(errors) != 1 or factory.call_count != 1:
        raise AssertionError(errors)
    if failure == "rejected" and errors != ["Manual slot"]:
        raise AssertionError(errors)
    clock.return_value = 125
    scheduler.update([])
    if factory.call_count != 2:
        raise AssertionError("Retry stalled")


def test_write_failure_preserves_profile_and_pending_receipt(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    service = GameSettingsService.from_path(path)
    errors = []
    content = GameSettingsContent(
        service, None, staged=True, report_error=errors.append
    )
    content.update_options(
        autosave_enabled=True, autosave_incremental=True, autosave_interval_minutes=1
    )
    content.apply()
    original = path.read_bytes()
    monkeypatch.setattr(Path, "replace", Mock(side_effect=OSError("read only")))
    content.update_options(autosave_enabled=False)
    if content.apply() is not False or not service.settings.autosave_enabled:
        raise AssertionError("Unpersisted draft became active")
    clock = Mock(return_value=0)
    client = Client()
    scheduler = AutosaveScheduler(
        service, client, clock=clock, report_error=errors.append
    )
    clock.return_value = 60
    if scheduler.update([]) != {"save-1"} or len(errors) != 2:
        raise AssertionError(errors)
    clock.return_value = 180
    scheduler.update([])
    scheduler.update([{"command_id": "save-1", "status": "executed"}])
    if len(client.actions) != 1 or scheduler.update([]):
        raise AssertionError("Lost pending request")
    if path.read_bytes() != original or list(tmp_path.iterdir()) != [path]:
        raise AssertionError("Profile corruption or leaked temporary file")
