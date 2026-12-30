import json
from types import SimpleNamespace
from unittest.mock import Mock

import src.client.views.module_view as module_view
from src.client.ui.components.shared.generic_message_dialog import GenericMessageDialog
from src.client.ui.components.shared.save_game_dialog import SaveGameDialog
from src.client.ui.core.panel_context import PanelRenderContext
from src.client.ui.module_ui import ModuleUI
from src.client.views.module_view import ModuleView
from src.shared.config import GameConfig
from src.shared.ui_sdk import SessionSetup


def check(condition):
    if not condition:
        raise AssertionError("checkpoint load check failed")


def make_view(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENPOWER_MOD_DIRS", raising=False)
    view = ModuleView.__new__(ModuleView)
    view._checkpoint_config = GameConfig(
        tmp_path, requested_mods=[], user_data_dir=tmp_path / "profile"
    )
    view._checkpoint_setup = SessionSetup(lambda _: (), "sp2")
    view._pending_checkpoint = None
    view._checkpoint_message = GenericMessageDialog()
    view._checkpoint_dialog = SaveGameDialog(
        view._list_checkpoints,
        None,
        view._queue_checkpoint,
        view._checkpoint_message.enqueue,
    )
    return view


def save(root, profile, name, metadata):
    directory = root / profile / "saves" / name
    directory.mkdir(parents=True)
    (directory / "meta.json").write_text(json.dumps(metadata), encoding="utf-8")


def test_dialog_lists_only_profile_and_revalidates_selected_slot(tmp_path, monkeypatch):
    view = make_view(tmp_path, monkeypatch)
    save(tmp_path / "profile", "sp2", "valid", {})
    save(tmp_path / "profile", "other", "foreign", {})
    save(tmp_path / "profile", "sp2", "incompatible", {"active_mods": ["other"]})
    dialog = view._checkpoint_dialog
    dialog.toggle("load")
    check({row["name"] for row in dialog._rows} == {"valid", "incompatible"})
    dialog._selected = "incompatible"
    dialog.submit()
    check(view._pending_checkpoint is None and view._checkpoint_message.is_open)
    view._checkpoint_message.dismiss()
    dialog._selected = "valid"
    dialog.submit()
    check(view._pending_checkpoint == "valid")


def test_named_save_requires_consent_only_for_current_profile(tmp_path, monkeypatch):
    view = make_view(tmp_path, monkeypatch)
    save(tmp_path / "profile", "other", "Київ 01", {})
    dialog = view._checkpoint_dialog
    submit = Mock()
    dialog.toggle_save(submit)
    dialog._name = "Київ 01"
    dialog.submit()
    submit.assert_called_once_with("Київ 01")
    submit.reset_mock()
    dialog.toggle_save(submit)
    save(tmp_path / "profile", "sp2", "Київ 01", {})
    dialog._name = "Київ 01"
    dialog.submit()
    dialog.cancel_overwrite()
    dialog.confirm_overwrite()
    dialog.submit()
    submit.assert_not_called()
    dialog.confirm_overwrite()
    dialog.confirm_overwrite()
    submit.assert_called_once_with("Київ 01")
    check(view._pending_checkpoint is None)


def test_slot_metadata_overrides_only_display_values(tmp_path, monkeypatch):
    view = make_view(tmp_path, monkeypatch)
    root = tmp_path / "profile"
    for name, display in (
        ("original", None),
        ("invalid", {"country": [], "game_time": 12}),
        ("custom", {"country": "Two", "game_time": "12:30", "name": "wrong"}),
    ):
        save(
            root,
            "sp2",
            name,
            {
                "globals": {"player_tag": "1", "checkpoint_display": display},
                "time": {"date_str": "12:00"},
            },
        )
    rows = {row["name"]: row for row in view._list_checkpoints()}
    check(rows["custom"]["country_tag"] == "Two")
    check(rows["custom"]["game_time"] == "12:30")
    for name in ("invalid", "original"):
        check(rows[name]["country_tag"] == "1" and rows[name]["game_time"] == "12:00")


def test_removed_and_invalid_slots_never_queue(tmp_path, monkeypatch):
    view = make_view(tmp_path, monkeypatch)
    save(tmp_path / "profile", "sp2", "gone", {})
    dialog = view._checkpoint_dialog
    dialog.toggle("load")
    dialog._selected = "gone"
    (tmp_path / "profile" / "sp2" / "saves" / "gone" / "meta.json").unlink()
    dialog.submit()
    check(view._pending_checkpoint is None and view._checkpoint_message.is_open)
    view._queue_checkpoint("../foreign")
    check(view._pending_checkpoint is None)


def test_load_navigation_happens_after_imgui_render(tmp_path, monkeypatch):
    view = make_view(tmp_path, monkeypatch)
    events = []
    view.window = SimpleNamespace(
        imgui=SimpleNamespace(new_frame=Mock(), render=lambda: events.append("render")),
        nav=SimpleNamespace(
            start_module_session=lambda *a, **kw: events.append(("load", kw))
        ),
    )
    view.net = SimpleNamespace(get_state=lambda: None)
    view.renderer = None
    view.ui = SimpleNamespace(menu_requested=False, provides_menu=True)
    view._pending_checkpoint = "valid"
    view._checkpoint_dialog = Mock()
    view._checkpoint_message = Mock()
    monkeypatch.setattr(view, "clear", lambda: None)
    monkeypatch.setattr(view, "_refresh_surface_overlay", lambda _: None)
    monkeypatch.setattr(view, "_render_units", lambda _: None)
    monkeypatch.setattr(module_view.GAMETHEME, "apply", lambda: None)
    monkeypatch.setattr(module_view.WindowManager, "begin_frame", lambda: None)
    view.on_draw()
    check(events == ["render", ("load", {"save_name": "valid"})])
    check(view._pending_checkpoint is None)


def test_callback_is_exposed_in_both_frame_paths():
    ui = ModuleUI.__new__(ModuleUI)
    ui.widgets = Mock()
    ui.commands = Mock()
    ui.manager = Mock()
    ui.target = None
    ui.focus_point = Mock()
    ui.select_region = Mock()
    ui.selected_unit_id = None
    ui.selected_unit_ids = frozenset()
    ui.show_message = None
    callback = Mock()
    ui.toggle_checkpoint_load = callback
    save_callback = Mock()
    ui.toggle_checkpoint_save = save_callback
    action = Mock()
    ui.context_actions = (action,)
    check(ui.frame(PanelRenderContext("1", True)).toggle_checkpoint_load is callback)
    check(
        ui.frame(PanelRenderContext("1", True)).toggle_checkpoint_save is save_callback
    )
    ui.render_context(Mock(), "1", True, None)
    check(action.call_args.args[1].toggle_checkpoint_load is callback)
    check(action.call_args.args[1].toggle_checkpoint_save is save_callback)
