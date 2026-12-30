import pytest

from src.server.session import ModuleSession
from src.shared.actions import ActionSetPaused
from src.shared.commands import LOCAL_SESSION_ACTOR_ID, CommandEnvelope
from src.shared.headless import ActionOutcome, InteractiveSession
from src.shared.state import GameState
from src.shared.ui_sdk import SessionSetup


def test_module_start_label():
    def choices(_preview):
        return ()

    if SessionSetup(choices, "demo").start_label != "Start New Game":
        raise AssertionError("Default launch label changed")
    with pytest.raises(ValueError):
        SessionSetup(choices, "demo", start_label="  ")


def test_advance_obeys_pause_commands_and_receipt_order():
    state = GameState()
    calls = []

    def execute(action):
        state.time.is_paused = action.is_paused
        return ActionOutcome(True, "")

    def advance(delta):
        calls.append((delta, len(state.journal.command_results)))

    session = ModuleSession(InteractiveSession(state, execute, advance))
    actor = LOCAL_SESSION_ACTOR_ID
    session.receive_command(
        CommandEnvelope("pause", actor, 1, ActionSetPaused(actor, True))
    )
    session.tick(0.1)
    if calls:
        raise AssertionError("Pause must apply before simulation")
    session.receive_command(
        CommandEnvelope("resume", actor, 2, ActionSetPaused(actor, False))
    )
    session.tick(0.1)
    if calls != [(0.1, 2)]:
        raise AssertionError(calls)
    session.receive_command(
        CommandEnvelope("resume", actor, 2, ActionSetPaused(actor, False))
    )
    session.tick(0.1)
    if (
        calls != [(0.1, 2), (0.1, 3)]
        or state.journal.command_results[-1]["status"] != "rejected"
    ):
        raise AssertionError((calls, state.journal.command_results))


@pytest.mark.parametrize(
    "delta", [0.0, -1.0, float("nan"), float("inf"), float("-inf")]
)
def test_invalid_delta_does_not_advance(delta):
    calls = []
    session = ModuleSession(
        InteractiveSession(GameState(), lambda _: ActionOutcome(True, ""), calls.append)
    )
    session.tick(delta)
    if calls:
        raise AssertionError(calls)


def test_advance_is_optional():
    session = ModuleSession(
        InteractiveSession(GameState(), lambda _: ActionOutcome(True, ""))
    )
    session.tick(0.1)
