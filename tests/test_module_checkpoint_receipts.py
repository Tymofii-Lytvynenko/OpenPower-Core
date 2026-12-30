"""Module save receipts must be committed with the persisted world and cursor."""

from copy import deepcopy

import pytest

from src.engine.command_pipeline import CommandPipeline
from src.server.session import ModuleSession
from src.shared.actions import ActionSaveGame, ActionSetGameSpeed
from src.shared.commands import LOCAL_SESSION_ACTOR_ID as PLAYER
from src.shared.commands import CommandEnvelope
from src.shared.headless import ActionOutcome, InteractiveSession
from src.shared.state import GameState


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def _command(sequence, action, *, command_id=None, actor=PLAYER, tick=None):
    return CommandEnvelope(
        command_id or f"{actor}-{sequence}", actor, sequence, action, tick
    )


def test_batch_order_keeps_rejections_and_ready_commands_interleaved():
    pipeline = CommandPipeline(
        validators=(lambda command, _: "rejected" if command.sequence == 2 else None,)
    )
    state = GameState()
    first = _command(1, ActionSetGameSpeed(PLAYER, 2))
    second = _command(2, ActionSetGameSpeed(PLAYER, 3))
    third = _command(3, ActionSaveGame(PLAYER, "slot"), tick=2)
    fourth = _command(4, ActionSetGameSpeed(PLAYER, 4))
    for command in (first, second, third, fourth):
        pipeline.submit(command)
    prepared = pipeline.prepare(state, 1)
    check(prepared.ready == (first,), "Deferred save must block later actor commands")
    check(len(prepared.rejected) == 1, "Expected second command rejection")
    check(
        prepared.ordered == (first, prepared.rejected[0]),
        "Order must include each ready command and rejection once",
    )
    prepared = pipeline.prepare(state, 2)
    check(prepared.ready == (third, fourth), "Deferred actor sequence was reordered")
    check(prepared.ordered == (third, fourth), "Order must preserve deferred commands")


def test_module_save_stages_receipt_until_success():
    state = GameState()
    saved = []

    def execute(action):
        if isinstance(action, ActionSaveGame):
            saved.extend(deepcopy(state.journal.command_results))
            return ActionOutcome(True, "Module-specific wording")
        return ActionOutcome(True, "Ordinary result")

    session = ModuleSession(InteractiveSession(state, execute))
    session.receive_command(_command(1, ActionSaveGame(PLAYER, "slot")))
    session.receive_command(_command(2, ActionSetGameSpeed(PLAYER, 3)))
    session.tick(0.0)
    check(
        saved == state.journal.command_results[:1],
        "Saved success receipt and live success receipt must match",
    )
    check(
        saved[0]["message"] == "Checkpoint saved",
        "Save success uses a canonical host receipt",
    )
    check(
        state.journal.command_results[-1]["message"] == "Ordinary result",
        "Ordinary module messages must not change",
    )


def test_module_rejected_save_has_only_final_rejection():
    state = GameState()
    session = ModuleSession(
        InteractiveSession(state, lambda _: ActionOutcome(False, "Could not save"))
    )
    session.receive_command(_command(1, ActionSaveGame(PLAYER, "slot")))
    session.tick(0.0)
    records = state.journal.command_results
    check(len(records) == 1, "A rejected save must have exactly one receipt")
    check(
        records[0]["status"] == "rejected"
        and records[0]["message"] == "Could not save",
        "The rejection must replace provisional success",
    )


def test_module_save_exception_rolls_back_provisional_success():
    state = GameState()
    original = {"command_id": "prior", "actor_id": PLAYER, "sequence": 1, "tick": 1}
    state.journal.append_command_result(original)

    def execute(_):
        check(
            state.journal.command_results[-1]["status"] == "executed",
            "Save path must stage receipt before calling module",
        )
        raise OSError("writer failed unexpectedly")

    session = ModuleSession(InteractiveSession(state, execute))
    session.receive_command(_command(2, ActionSaveGame(PLAYER, "slot")))
    with pytest.raises(OSError, match="writer failed"):
        session.tick(0.0)
    check(
        state.journal.command_results == [original],
        "An exception must not leave a staged success receipt",
    )
