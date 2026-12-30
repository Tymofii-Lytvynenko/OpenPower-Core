# Native module gameplay contract and evidence

## Boot and authority

The repository profile in mods.json selects the sibling SP2 modules directory.
The engine contains no SP2 switch. A nonlegacy UIPlan with extensions skips
strategic map loading and enters ModuleView after READY and the first snapshot.
Navigation has a single gameplay destination. Import Linter prohibits routes
back to GameView or GameLayout. Legacy pregame and map paths remain recoverable.

A module registers the exclusive session.interactive.v1 capability defined in
src/shared/headless.py. The server resolves a SessionProvider before legacy
world creation. Its start function receives SessionRequest (profile directory,
optional slot, authenticated principal and optional selection) and HeadlessServices.
It returns InteractiveSession with authoritative state and an execute callback.
The transport owns sequencing, duplicate detection, local actor validation,
finite payload validation, receipts and snapshot publication. The provider
validates domain authority and returns ActionOutcome. Transport ticks order
inputs independently of simulated time. No graphics are required on the server.

Providers can supply an optional `InteractiveSession.advance(seconds)` callback.
The server calls it once per positive finite fixed step after command receipts
if the resulting authoritative clock is running. A pause applies before that
step. A checkpoint command saves the state at its position in the batch.
Modules own pacing, persistence and simulation rules. Modules without a
callback retain command-only behavior. The setup view uses the module's
`SessionSetup.start_label`, defaulting to Start New Game.

## Ownership and SDK v1

| Owner | Retained implementation |
| --- | --- |
| Engine | ModuleView, ModuleUI, PanelManager, NetworkClient, instrumented ImGui widgets, GML placement, styling, currency formatting and dirty-close dialogs |
| SP2 | sp2.budget contribution, Budget_Window bindings, income projection, draft, command construction, country selection, production world and checkpoint policy |
| Deferred | Strategic registry, GameLayout, GameView, legacy setup, Base region, expense, military and diplomacy workflows |

Widgets exposes layout_text, an anchored slider, instrumented buttons and
confirm_close. A panel can request_close and retain visibility while waiting
for a decision or receipt. A view owns widget preferences and confirmation state.
Commands return an ID. Match it against immutable Snapshot.journal.command_results
before clearing a draft. Never mutate the snapshot. Add panels through UIFeature,
without registering another session provider.

## Verification on 2026-12-17

From an engine checkout with the development environment activated, a sibling
SP2 checkout and local BYOD installation, use a fresh shell without a resume slot.

```powershell
$env:PYTHONPATH = "$PWD"
python ../OpenPower-SP2/tests/native_client_smoke.py
```

A separate main.main([]) launch with a temporary OPENPOWER_USER_DATA_DIR
reached ModuleView with 194 countries, then shut down cleanly. Neither base
nor modules.base was discoverable in the engine environment.

The opt-in probe runs MainWindow.setup, Arcade and real ImGui input with a
temporary profile. It observes widget bounds, drives the slider, Apply and
Save, and starts a fresh server to reload. Country 1 changed from 0.135297333
to 0.76 across 194 countries and 2,604 territories. Both receipts executed.
Reload returned 0.76. Only sp2 resolved. No Base, legacy gameplay view, layout
or private budget panel appeared in the client import check. This exercises the
window and session factory directly. It does not measure full campaign performance.

SP2 check-fast passed 48 tests and verify passed 142. The synthetic IPC test
uses mock widgets and real server processes, including rejection, draft discard
and a new order after resume. Engine focused tests passed 289 with two subtests.
The slow save property passed separately. The opt-in legacy save performance
benchmark was skipped. Two temporary profiles verified separate save listings.
Custom architecture checks passed and Import Linter kept all 13 contracts with
the engine and SP2 roots on PYTHONPATH.

## Remaining gates and technical debt

Both python -m tools.quality check-fast and python -m tools.quality verify
stop at the changed-file Ruff check. Repository-wide critical Ruff passed.
Of 183 findings, 168 matched engine HEAD 1ae1621d by path, code and message
with multiplicity. The other 15 match the pre-milestone working tree.
Reproduce with the gate's printed --select and file list, comparing each
path with git show HEAD:<path> piped to ruff check --stdin-filename <path> -
using the same selectors. See the [earlier ledger](ui-sdk-stabilization.md)
and the current inventory below. Focused basedpyright across 14 engine files
reported zero errors and eight warnings in the legacy inspection clock and
simulation save tick. Full engine verification remains blocked.

Keep large-scale migration on hold. Follow the [ordered SDK roadmap](client-ui-sdk.md).
Country selection and [strategic rendering](strategic-map-assets.md) now work. Campaign time and AI controls remain deferred. Prior Base compatibility is deferred. Existing headless SP2
system assembly must be reconciled with additive system providers before
supporting mixed simulation extensions.

### Changed-file Ruff inventory

Each entry lists file, diagnostic code and working-tree lines. An asterisk
marks findings present only in the inherited working tree.

- `src/client/client_session.py` BLE001 `93`
- `src/client/client_session.py` UP045 `56, 218`
- `src/client/services/snapshot_inbox.py` BLE001 `90, 114*`
- `src/client/services/snapshot_inbox.py` SIM105 `133`
- `src/client/services/snapshot_inbox.py` SIM117 `129`
- `src/client/ui/components/hud/context_menu.py` C901 `75`
- `src/client/ui/components/hud/context_menu.py` SIM102 `104, 122, 150`
- `src/client/ui/components/hud/context_menu.py` UP045 `38`
- `src/client/ui/layouts/game_layout.py` BLE001 `472`
- `src/client/ui/layouts/game_layout.py` C901 `359`
- `src/client/ui/layouts/game_layout.py` UP045 `204, 209, 458`
- `src/core/ai_framework.py` C901 `109*`
- `src/core/cache_service.py` BLE001 `105, 135`
- `src/core/cache_service.py` S324 `48`
- `src/core/cache_service.py` SIM105 `107, 138`
- `src/core/cache_service.py` UP006 `143`
- `src/core/cache_service.py` UP035 `8`
- `src/core/cache_service.py` UP045 `23, 98, 99*, 143*`
- `src/engine/command_pipeline.py` UP035 `5`
- `src/engine/simulator.py` UP006 `46, 47, 166`
- `src/engine/simulator.py` UP035 `9, 9, 9`
- `src/shared/config.py` BLE001 `87, 95`
- `src/shared/config.py` C901 `23*`
- `src/shared/config.py` UP006 `38, 69, 72, 109*`
- `src/shared/config.py` UP035 `3*, 3`
- `src/shared/mods.py` C901 `121*`
- `src/shared/mods.py` UP006 `20, 26, 45, 57, 64, 124, 145, 237, 239*, 272*, 274*, 291*`
- `src/shared/mods.py` UP015 `37, 76, 257*`
- `src/shared/mods.py` UP035 `6, 6, 6`
- `src/shared/schema.py` UP035 `4`
- `src/shared/schema.py` UP037 `108, 146, 156`
- `src/shared/snapshots.py` C901 `189*`
- `src/shared/snapshots.py` PERF401 `268*`
- `src/simulation/ui_testing/fixtures.py` C408 `53`
- `tests/architecture/helpers.py` S603 `88, 127`
- `tests/architecture/helpers.py` SIM114 `37`
- `tests/architecture/test_layer_contracts.py` S101 `33, 34, 52, 53, 68, 69, 84, 85, 86, 87, 103, 104, 105, 121`
- `tests/test_autosave_scheduler.py` RET501 `71`
- `tests/test_autosave_scheduler.py` S101 `39, 40, 41, 43, 44, 45, 48, 59, 80, 81, 82, 98, 99, 100, 101, 102, 105, 113, 114, 115, 118, 119, 120, 121, 135, 136, 137, 165, 166, 167, 168, 170, 172`
- `tests/test_cache_service_coverage.py` S101 `29, 42, 51, 52, 53, 54, 68, 69, 70, 88, 98, 99, 100, 101, 111, 121, 122, 134, 135, 140, 143, 144, 157, 158, 165, 173, 187, 188, 189, 209, 210, 245, 246, 247, 248, 261, 281, 282, 309, 317, 322, 323, 336, 351, 353, 373, 374, 402, 403`
- `tests/test_mod_manager.py` SIM117 `91, 107, 126, 142, 174, 239, 308, 328`
- `tests/test_navigation_service.py` S101 `55, 56, 79, 81`

## Phase 4.1

ModuleView hosts the module's system and central bars, icon launcher,
economic overview and budget through [SDK v1](client-ui-sdk.md).
The SP2 repository's docs/ui_port_inventory.md links all 36 registered
panels to source files and callback targets. All 36 have SP2 bindings with partial workflow coverage.
Phase 4.2 starts with SP2 Free Play. The world starts paused and advances
only after an authorized resume. The module inventory
tracks each unresolved interaction and the difference between command support,
snapshot availability and visual equivalence. GML structure and a native
manager sweep cannot establish full parity.

### Architecture and verification

The architecture command resolves external `modules` namespace parents with
the same mods.json and OPENPOWER_MOD_DIRS loader as runtime. Unconfigured
siblings stay outside the search. No fallback module is created.

Repowise 0.64.1 refuses two-sided analysis beyond 300 eligible files. The
current origin/main...HEAD range contains 571. The harness retries only this
capacity error through .github/scripts/repowise_large_change.py using the
Repowise tool interpreter. It retains one comparison, CLI merge base,
base rules, severity thresholds and diff-risk checks. The head includes
local fixes and untracked files. The worker raises its in-memory capacity
to the size of the change. Failures propagate. Missing interpreter,
incompatible API or unsupported review head fail closed. This adapter
depends on the tool's Git change reader and capacity constant. Retest on
upgrade and retire when upstream supports large live ranges.

Phase 4.1 local verification on 2026-12-19 used check-fast (44 architecture
tests) and verify with RUN_MAP_RENDERER_GPU_CHECKS=1 (2,634 passed, 13
skipped, 2 deselected). Ruff passed. Basedpyright reported 0 errors and
5,690 warnings. All 13 Import Linter contracts and AST checks passed. Repowise
evaluated the live range with warnings and passed the security gate. The
focused globe and rendering pipeline run passed 24 tests with one skip.
