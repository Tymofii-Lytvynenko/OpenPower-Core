# Private multiplayer prototype (MVP)

This development-only transport exercises two player seats against one
synthetic module-owned `InteractiveSession`. The normal local IPC and
game menu are unchanged. It does **not** enable SP2 multiplayer.

`PrivateMultiplayerHost` accepts up to two distinct country seats, exactly
one marked host, and an explicit table allowlist for public data.
`PrivateMultiplayerServer` binds only to IPv4 loopback (127.0.0.1), with an
OS-assigned TCP port by default. The caller owns the simulation tick and
listener lifecycle. Each connection uses its host-issued token; receipts,
snapshot acknowledgments and reconnect baselines belong to that seat.
The only supported commands are tax updates on one's own country and
host-only pause/speed controls. All travel through the authoritative
command pipeline. The versioned, length-bounded JSON-line protocol sends
Arrow table bytes as base64; it does not deserialize Python objects.

Run the local integration and existing session regression tests:

```sh
python -m pytest -q tests/test_private_multiplayer.py tests/test_module_session_advance.py
```

These tests use synthetic data and real loopback TCP connections; no
original game files or external services. The prototype is not designed
for hostile networks or large snapshots: remote transport security,
production client/host lifecycle, SP2 seat-aware AI and authorization,
visibility policy, persistence UX, and public multiplayer remain separate
milestones. Do not expose this listener outside the local machine.
