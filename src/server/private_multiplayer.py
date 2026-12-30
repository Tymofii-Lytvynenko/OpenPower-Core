"""Experimental localhost TCP session for a synthetic public-state module.

No production entry point, public listener, discovery, or remote setup. The
host supplies seats and public tables; ordinary local IPC is unchanged.
"""

from __future__ import annotations

import base64
import json
import math
import secrets
import socketserver
from dataclasses import dataclass, replace
from threading import RLock
from typing import cast

from src.server.session import ModuleSession
from src.shared.actions import (
    ActionSetGameSpeed,
    ActionSetPaused,
    ActionSetTax,
    GameAction,
)
from src.shared.commands import CommandEnvelope, command_id_for
from src.shared.events import JournalState
from src.shared.headless import InteractiveSession
from src.shared.snapshots import StateSnapshotEncoder
from src.shared.state import GameState

PROTOCOL_VERSION = 1
MAX_REQUEST_BYTES = 4096
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_PLAYER_SEATS = 2


@dataclass(frozen=True)
class PlayerSeat:
    actor_id: str
    country_tag: str
    host: bool = False


@dataclass
class _Peer:
    seat: PlayerSeat
    encoder: StateSnapshotEncoder


class PrivateMultiplayerHost:
    """One authoritative session and one independent projection per connection."""

    def __init__(
        self,
        game: InteractiveSession,
        seats: tuple[PlayerSeat, ...],
        *,
        public_tables: frozenset[str],
    ):
        if (
            not 1 <= len(seats) <= MAX_PLAYER_SEATS
            or len({seat.actor_id for seat in seats}) != len(seats)
            or len({seat.country_tag for seat in seats}) != len(seats)
            or any(not seat.actor_id or not seat.country_tag for seat in seats)
            or sum(seat.host for seat in seats) != 1
        ):
            raise ValueError("Provide one host and up to two distinct player seats.")
        self._seats = {seat.actor_id: seat for seat in seats}
        self._tokens = {secrets.token_urlsafe(32): seat for seat in seats}
        self._peers: dict[str, _Peer] = {}
        self._lock = RLock()
        self._session = ModuleSession(game, authorize=self._authorize)
        self._sequences = {
            seat.actor_id: self._session.last_sequence(seat.actor_id) for seat in seats
        }
        self._public_tables = public_tables

    def token_for(self, actor_id: str) -> str:
        """Host-only access to credentials, never returned on the wire."""
        return next(
            token for token, seat in self._tokens.items() if seat.actor_id == actor_id
        )

    def _authorize(self, command: CommandEnvelope, _state: GameState) -> str | None:
        seat = self._seats.get(command.actor_id)
        if seat is None:
            return "Actor has no seat."
        action = command.action
        if isinstance(action, ActionSetTax):
            if action.country_tag != seat.country_tag:
                return "Country is outside the assigned seat."
            return None
        if isinstance(action, (ActionSetPaused, ActionSetGameSpeed)) and seat.host:
            return None
        return "Action is unavailable to this seat."

    def tick(self, delta_seconds: float) -> None:
        with self._lock:
            self._session.tick(delta_seconds)

    def _connect(self, token: str) -> _Peer:
        with self._lock:
            seat = self._tokens.get(token)
            if seat is None or seat.actor_id in self._peers:
                raise ValueError("Connection unavailable.")
            peer = _Peer(seat, StateSnapshotEncoder())
            self._peers[seat.actor_id] = peer
            return peer

    def _disconnect(self, peer: _Peer) -> None:
        with self._lock:
            if self._peers.get(peer.seat.actor_id) is peer:
                del self._peers[peer.seat.actor_id]

    def _submit(self, peer: _Peer, action: GameAction) -> dict[str, object]:
        actor = peer.seat.actor_id
        sequence = self._sequences[actor] + 1
        self._sequences[actor] = sequence
        command_id = command_id_for(actor, sequence)
        self._session.receive_command(
            CommandEnvelope(command_id, actor, sequence, action)
        )
        return {"type": "queued", "command_id": command_id, "sequence": sequence}

    def _snapshot(self, peer: _Peer) -> dict[str, object]:
        state = self._session.state
        # Deliberately project only explicitly public tables and own receipts.
        # No module globals, events, RNG, other players' receipts, or system state.
        projected = GameState(
            tables={
                name: state.tables[name]
                for name in self._public_tables
                if name in state.tables
            },
            time=replace(state.time),
            globals={"player_tag": peer.seat.country_tag},
            journal=JournalState(
                command_results=[
                    record
                    for record in state.journal.command_results
                    if record.get("actor_id") == peer.seat.actor_id
                ]
            ),
        )
        projected._table_revisions = {
            name: state.table_revisions.get(name, 0) for name in projected.tables
        }
        packet = peer.encoder.encode(projected)
        return {"type": "snapshot", "packet": packet}

    def _request(self, peer: _Peer, request: dict[str, object]) -> dict[str, object]:
        with self._lock:
            if self._peers.get(peer.seat.actor_id) is not peer:
                raise ValueError("Connection unavailable.")
            action = _parse_action(peer.seat.actor_id, request)
            if action is not None:
                return self._submit(peer, action)
            kind = request.get("type")
            if kind == "snapshot":
                _require_fields(request, {"version", "type"})
                return self._snapshot(peer)
            if kind == "ack":
                _require_fields(request, {"version", "type", "sequence"})
                seq = request.get("sequence")
                if type(seq) is not int or not 0 < seq <= peer.encoder.sequence:
                    raise ValueError("Invalid acknowledgment.")
                peer.encoder.acknowledge(seq)
                return {"type": "acknowledged"}
            raise ValueError("Unknown request.")


def _require_fields(request: dict[str, object], fields: set[str]) -> None:
    if request.keys() != fields:
        raise ValueError("Invalid request fields.")


def _parse_action(actor: str, request: dict[str, object]) -> GameAction | None:
    kind = request.get("type")
    if kind == "tax":
        _require_fields(request, {"version", "type", "country", "rate"})
        country, rate = request.get("country"), request.get("rate")
        if (
            not isinstance(country, str)
            or not isinstance(rate, (int, float))
            or isinstance(rate, bool)
        ):
            raise ValueError("Invalid tax payload.")
        if not 0 <= rate <= 1 or not math.isfinite(rate):
            raise ValueError("Tax rate must be between zero and one.")
        return ActionSetTax(actor, country, float(rate))
    if kind == "pause":
        _require_fields(request, {"version", "type", "paused"})
        paused = request.get("paused")
        if not isinstance(paused, bool):
            raise ValueError("Invalid pause payload.")
        return ActionSetPaused(actor, paused)
    if kind == "speed":
        _require_fields(request, {"version", "type", "level"})
        level = request.get("level")
        if type(level) is not int or not 1 <= level <= 5:
            raise ValueError("Invalid speed payload.")
        return ActionSetGameSpeed(actor, level)
    return None


def _decode_request(raw: bytes) -> dict[str, object]:
    if len(raw) > MAX_REQUEST_BYTES or not raw.endswith(b"\n"):
        raise ValueError("Invalid frame length.")
    message = cast(object, json.loads(raw))
    if not isinstance(message, dict):
        raise ValueError("Request must be an object.")
    request = cast(dict[str, object], message)
    version = request.get("version")
    if type(version) is not int or version != PROTOCOL_VERSION:
        raise ValueError("Unsupported protocol version.")
    return request


def _encode_bytes(value: object) -> str:
    # Arrow payloads are the sole binary wire type. No Python object decoder.
    if not isinstance(value, bytes):
        raise TypeError("Unexpected wire value.")
    return base64.b64encode(value).decode("ascii")


def _encode_response(response: dict[str, object]) -> bytes:
    payload = (
        json.dumps(
            {"version": PROTOCOL_VERSION, **response},
            default=_encode_bytes,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
        + b"\n"
    )
    if len(payload) > MAX_RESPONSE_BYTES:
        raise ValueError("Response exceeds prototype frame limit.")
    return payload


class _Connection(socketserver.StreamRequestHandler):
    timeout = 10

    def _handle_frame(
        self, host: PrivateMultiplayerHost, peer: _Peer, raw: bytes
    ) -> bool:
        try:
            response = host._request(peer, _decode_request(raw))
            self.wfile.write(_encode_response(response))
        except (ValueError, UnicodeError, RecursionError):
            self.wfile.write(_encode_response({"type": "error"}))
            return len(raw) <= MAX_REQUEST_BYTES and raw.endswith(b"\n")
        return True

    def handle(self) -> None:
        server = cast(PrivateMultiplayerServer, self.server)
        peer: _Peer | None = None
        try:
            hello = _decode_request(self.rfile.readline(MAX_REQUEST_BYTES + 1))
            _require_fields(hello, {"version", "type", "token"})
            token = hello.get("token")
            if hello.get("type") != "hello" or not isinstance(token, str):
                raise ValueError("Connection unavailable.")
            peer = server.host._connect(token)
            self.wfile.write(_encode_response({"type": "welcome"}))
            while raw := self.rfile.readline(MAX_REQUEST_BYTES + 1):
                if not self._handle_frame(server.host, peer, raw):
                    break
        except (OSError, ValueError, UnicodeError, RecursionError):
            # Unauthenticated or malformed connections receive no state.
            return
        finally:
            if peer is not None:
                server.host._disconnect(peer)


class PrivateMultiplayerServer(socketserver.ThreadingTCPServer):
    """Explicit opt-in loopback listener; the caller owns tick and shutdown."""

    daemon_threads = True

    def __init__(self, host: PrivateMultiplayerHost, port: int = 0):
        self.host = host
        super().__init__(("127.0.0.1", port), _Connection)
