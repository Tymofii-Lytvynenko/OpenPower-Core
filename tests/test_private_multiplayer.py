"""Real loopback TCP milestone; no external address or original game data."""

from __future__ import annotations

import base64
import json
import socket
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Thread
from typing import BinaryIO

import polars as pl
import pytest

from src.server.private_multiplayer import (
    MAX_REQUEST_BYTES,
    PlayerSeat,
    PrivateMultiplayerHost,
    PrivateMultiplayerServer,
)
from src.shared.actions import (
    ActionSetGameSpeed,
    ActionSetPaused,
    ActionSetTax,
    GameAction,
)
from src.shared.headless import ActionOutcome, InteractiveSession
from src.shared.snapshots import StateSnapshotDecoder
from src.shared.state import GameState

SEATS = (PlayerSeat("alice", "AAA", host=True), PlayerSeat("bob", "BBB"))


def _expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _fixture() -> tuple[GameState, InteractiveSession]:
    state = GameState(
        tables={
            "countries": pl.DataFrame({"id": ["AAA", "BBB"], "tax": [0.1, 0.2]}),
            "private_fixture": pl.DataFrame({"value": ["not public"]}),
        }
    )
    state.globals["private_fixture"] = "not public"

    def execute(action: GameAction) -> ActionOutcome:
        if isinstance(action, ActionSetTax):
            state.update_table(
                "countries",
                state.tables["countries"].with_columns(
                    pl.when(pl.col("id") == action.country_tag)
                    .then(pl.lit(action.new_tax_rate))
                    .otherwise(pl.col("tax"))
                    .alias("tax")
                ),
            )
        elif isinstance(action, ActionSetPaused):
            state.time.is_paused = action.is_paused
        elif isinstance(action, ActionSetGameSpeed):
            state.time.speed_level = action.speed_level
        else:
            raise AssertionError("Unsupported action reached fixture")
        return ActionOutcome(True, "")

    return state, InteractiveSession(state, execute)


@contextmanager
def _server(game: InteractiveSession) -> Iterator[PrivateMultiplayerServer]:
    host = PrivateMultiplayerHost(game, SEATS, public_tables=frozenset({"countries"}))
    with PrivateMultiplayerServer(host) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            _expect(
                server.server_address[0] == "127.0.0.1",
                "Expectation failed: server.server_address[0] == '127.0.0.1'",
            )
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=3)


class _Client:
    def __init__(self, stream: BinaryIO):
        self.stream = stream
        self.decoder = StateSnapshotDecoder()

    def request(self, kind: str, **fields: object) -> dict:
        self.stream.write(
            json.dumps({"version": 1, "type": kind, **fields}).encode() + b"\n"
        )
        self.stream.flush()
        return json.loads(self.stream.readline())

    def snapshot(self) -> tuple[dict, GameState]:
        message = self.request("snapshot")
        _expect(
            message["type"] == "snapshot",
            "Expectation failed: message['type'] == 'snapshot'",
        )
        packet = message["packet"]
        packet["tables"] = {
            name: base64.b64decode(data, validate=True)
            for name, data in packet["tables"].items()
        }
        for item in packet["appended_tables"].values():
            item["data"] = base64.b64decode(item["data"], validate=True)
        return packet, self.decoder.decode(packet)


@contextmanager
def _client(server: PrivateMultiplayerServer, actor: str) -> Iterator[_Client]:
    with (
        socket.create_connection(server.server_address, timeout=3) as sock,
        sock.makefile("rwb") as stream,
    ):
        client = _Client(stream)
        _expect(
            client.request("hello", token=server.host.token_for(actor))["type"]
            == "welcome",
            "Expectation failed: client.request('hello', token=server.host.token_for(actor))['type'] == 'welcome'",
        )
        yield client
        # Explicit EOF to let the handler release the seat.
        sock.shutdown(socket.SHUT_WR)
        _expect(
            stream.readline() == b"", "Expectation failed: stream.readline() == b''"
        )


def test_real_two_clients_share_world_and_keep_independent_receipts_and_ack() -> None:
    state, game = _fixture()
    with (
        _server(game) as server,
        _client(server, "alice") as alice,
        _client(server, "bob") as bob,
    ):
        a0, a_state = alice.snapshot()
        b0, b_state = bob.snapshot()
        _expect(
            a_state.globals == {"player_tag": "AAA"},
            "Expectation failed: a_state.globals == {'player_tag': 'AAA'}",
        )
        _expect(
            b_state.globals == {"player_tag": "BBB"},
            "Expectation failed: b_state.globals == {'player_tag': 'BBB'}",
        )
        _expect(
            set(a_state.tables) == set(b_state.tables) == {"countries"},
            "Expectation failed: set(a_state.tables) == set(b_state.tables) == {'countries'}",
        )
        _expect(
            alice.request("ack", sequence=a0["sequence"])["type"] == "acknowledged",
            "Expectation failed: alice.request('ack', sequence=a0['sequence'])['type'] == 'acknowledged'",
        )
        a_id = alice.request("tax", country="AAA", rate=0.33)["command_id"]
        b_id = bob.request("tax", country="BBB", rate=0.44)["command_id"]
        server.host.tick(0)
        a1, a_state = alice.snapshot()
        b1, b_state = bob.snapshot()
        _expect(
            (a1["kind"], a1["base_sequence"]) == ("delta", a0["sequence"]),
            "Expectation failed: (a1['kind'], a1['base_sequence']) == ('delta', a0['sequence'])",
        )
        _expect(
            (b1["kind"], b1["base_sequence"]) == ("full", 0),
            "Expectation failed: (b1['kind'], b1['base_sequence']) == ('full', 0)",
        )
        for player_state in (a_state, b_state):
            _expect(
                player_state.tables["countries"]["tax"].to_list() == [0.33, 0.44],
                "Expectation failed: player_state.tables['countries']['tax'].to_list() == [0.33, 0.44]",
            )
        _expect(
            [r["command_id"] for r in a_state.journal.command_results] == [a_id],
            "Expectation failed: [r['command_id'] for r in a_state.journal.command_results] == [a_id]",
        )
        _expect(
            [r["command_id"] for r in b_state.journal.command_results] == [b_id],
            "Expectation failed: [r['command_id'] for r in b_state.journal.command_results] == [b_id]",
        )
        _expect(
            [r["command_id"] for r in state.journal.command_results] == [a_id, b_id],
            "Expectation failed: [r['command_id'] for r in state.journal.command_results] == [a_id, b_id]",
        )
        _expect(
            bob.request("ack", sequence=b1["sequence"])["type"] == "acknowledged",
            "Expectation failed: bob.request('ack', sequence=b1['sequence'])['type'] == 'acknowledged'",
        )
        _expect(
            bob.snapshot()[0]["base_sequence"] == b1["sequence"],
            "Expectation failed: bob.snapshot()[0]['base_sequence'] == b1['sequence']",
        )
        _expect(
            alice.snapshot()[0]["base_sequence"] == a0["sequence"],
            "Expectation failed: alice.snapshot()[0]['base_sequence'] == a0['sequence']",
        )


def test_wire_identity_country_and_global_control_policy() -> None:
    state, game = _fixture()
    with (
        _server(game) as server,
        _client(server, "alice") as alice,
        _client(server, "bob") as bob,
    ):
        _expect(
            bob.request("tax", actor="alice", country="AAA", rate=0.99)["type"]
            == "error",
            "Expectation failed: bob.request('tax', actor='alice', country='AAA', rate=0.99)['type'] == 'error'",
        )
        _expect(
            bob.request("tax", country="AAA", rate=0.99)["type"] == "queued",
            "Expectation failed: bob.request('tax', country='AAA', rate=0.99)['type'] == 'queued'",
        )
        _expect(
            bob.request("pause", paused=True)["type"] == "queued",
            "Expectation failed: bob.request('pause', paused=True)['type'] == 'queued'",
        )
        _expect(
            bob.request("tax", country="BBB", rate=float("nan"))["type"] == "error",
            "Expectation failed: bob.request('tax', country='BBB', rate=float('nan'))['type'] == 'error'",
        )
        _expect(
            bob.request("unknown")["type"] == "error",
            "Expectation failed: bob.request('unknown')['type'] == 'error'",
        )
        _expect(
            alice.request("speed", level=2)["type"] == "queued",
            "Expectation failed: alice.request('speed', level=2)['type'] == 'queued'",
        )
        server.host.tick(0)
        _expect(
            state.tables["countries"]["tax"].to_list() == [0.1, 0.2],
            "Expectation failed: state.tables['countries']['tax'].to_list() == [0.1, 0.2]",
        )
        _expect(
            not state.time.is_paused, "Expectation failed: not state.time.is_paused"
        )
        _expect(
            state.time.speed_level == 2,
            "Expectation failed: state.time.speed_level == 2",
        )
        records = bob.snapshot()[1].journal.command_results
        _expect(
            [r["sequence"] for r in records] == [1, 2],
            "Expectation failed: [r['sequence'] for r in records] == [1, 2]",
        )
        _expect(
            all(r["status"] == "rejected" for r in records),
            "Expectation failed: all((r['status'] == 'rejected' for r in records))",
        )
        _expect(
            len(state.journal.command_results) == 3,
            "Expectation failed: len(state.journal.command_results) == 3",
        )
        # An invalid credential cannot obtain a player snapshot.
        with (
            socket.create_connection(server.server_address, timeout=3) as sock,
            sock.makefile("rwb") as stream,
        ):
            stream.write(b'{"version":1,"type":"hello","token":"invalid"}\n')
            stream.flush()
            _expect(
                stream.readline() == b"", "Expectation failed: stream.readline() == b''"
            )


def test_rejoin_fresh_projection_and_sequence_after_disconnect() -> None:
    state, game = _fixture()
    with _server(game) as server, _client(server, "alice") as alice:
        with _client(server, "bob") as bob:
            bob.request("tax", country="BBB", rate=0.3)
            server.host.tick(0)
            bob.snapshot()
            bob.request("ack", sequence=1)
        alice.request("tax", country="AAA", rate=0.4)
        server.host.tick(0)
        with _client(server, "bob") as rejoined:
            full, recovered = rejoined.snapshot()
            _expect(
                full["kind"] == "full" and full["sequence"] == 1,
                "Expectation failed: full['kind'] == 'full' and full['sequence'] == 1",
            )
            _expect(
                recovered.tables["countries"]["tax"].to_list() == [0.4, 0.3],
                "Expectation failed: recovered.tables['countries']['tax'].to_list() == [0.4, 0.3]",
            )
            _expect(
                [r["sequence"] for r in recovered.journal.command_results] == [1],
                "Expectation failed: [r['sequence'] for r in recovered.journal.command_results] == [1]",
            )
            _expect(
                rejoined.request("tax", country="BBB", rate=0.5)["sequence"] == 2,
                "Expectation failed: rejoined.request('tax', country='BBB', rate=0.5)['sequence'] == 2",
            )
            server.host.tick(0)
            _expect(
                state.tables["countries"]["tax"].to_list() == [0.4, 0.5],
                "Expectation failed: state.tables['countries']['tax'].to_list() == [0.4, 0.5]",
            )
            _expect(
                [
                    r["sequence"]
                    for r in state.journal.command_results
                    if r["actor_id"] == "bob"
                ]
                == [1, 2],
                "Expectation failed: [r['sequence'] for r in state.journal.command_results if r['actor_id'] == 'bob'] == [1, 2]",
            )


def test_seat_limit_and_bounded_frames() -> None:
    _, game = _fixture()
    with pytest.raises(ValueError, match="two"):
        PrivateMultiplayerHost(
            game, (*SEATS, PlayerSeat("third", "CCC")), public_tables=frozenset()
        )
    with _server(game) as server, _client(server, "alice") as alice:
        _expect(
            alice.request("snapshot", version=2)["type"] == "error",
            "Expectation failed: alice.request('snapshot', version=2)['type'] == 'error'",
        )
        _expect(
            alice.request("ack", sequence=999)["type"] == "error",
            "Expectation failed: alice.request('ack', sequence=999)['type'] == 'error'",
        )
    with (
        _server(game) as server,
        socket.create_connection(server.server_address, timeout=3) as sock,
    ):
        sock.sendall(b"x" * (MAX_REQUEST_BYTES + 1))
        _expect(sock.recv(1) == b"", "Expectation failed: sock.recv(1) == b''")
