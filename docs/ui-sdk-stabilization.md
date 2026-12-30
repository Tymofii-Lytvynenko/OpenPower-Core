# UI SDK stabilization evidence, 2026-12-17

**Historical gate.** See [current SP2-first evidence](sp2-first-client.md). The isolated composition and server
boundaries now pass focused tests. Independent menu and setup, convergence of
the two native view loops, profile-level UI isolation and a full green engine
verification remain release gates. See [the roadmap](client-ui-sdk.md).

## Evidence and limits

- Engine checkout 1ae1621d and SP2 checkout a5c8ae6 had local changes. The Base
  repository was uncommitted. The earlier SDK implementation was also uncommitted.
  No history can assign every local difference to an author.
- Engine focused run passed 235 tests and two subtests. It included architecture,
  mod registration, snapshot IPC, command policy, navigation, UI harness, window
  placement and views. Base passed 47 tests across the client extension,
  infrastructure presenter, panel, integration, command pipeline, headless server
  and server process suites. SP2 passed 48 fast checks and 141 full tests.
  The fast run is a subset.
- With all three checkouts on PYTHONPATH, python tools/architecture_check.py
  passed the custom checks and all 12 Import Linter contracts. The external
  registration path now uses the existing audited literal expression. No
  contract exception was added. Use a directory named modules for each
  repository. The empty engine-only namespace does not give Import Linter
  a concrete modules package to analyze.
- The first native run found that process startup discarded explicit module
  roots. After forwarding the configuration the real MainWindow, Arcade, ImGui,
  map renderer and spawned server reached the main menu. An isolated run then
  navigated to GameView for USA, selected region 4436518 and opened
  REGIONAL_INFRASTRUCTURE via the manager. Injected mouse input on the authored
  industrial investment button issued one ActionInvestRegionalInfrastructure
  at target level 0.25 through the real transport. The returned command ID
  establishes dispatch only. Server acceptance and a changed world were not
  observed. Tests cover authorization separately.
- A second native MainWindow used a temporary independent module, real ImGui and
  OpenGL, injected mouse input and a recording transport. It dispatched one action
  with the transport identity and loaded no Base package. This bypassed the
  strategic startup flow. The automated synthetic test uses a mocked Arcade window
  and real ImGui draw data. Neither run proves a complete independent campaign.
  Native runs used temporary user data. No new game content or BYOD assets were added.
- The initial 82 BasedPyright warnings concerned the five SDK files below.
  The warning mix included explicit Any, telemetry bindings and untyped mock
  call chains. The stabilized seven-file check has zero errors and warnings.
  A separate 14-file integration scan has zero errors and 89 warnings detailed
  below. Its warning set is contained in the earlier integration scan. Save
  requests now retain their narrowed type across command partitioning.
  The checked-in baseline is unchanged.
- The mandatory engine check-fast and verify both stopped at changed-file Ruff.
  The initial verify lint pass for import and syntax failures passed. Later
  aggregate checks including full tests, coverage and whole-project type checking
  were not reached. The focused commands do not substitute for them.

## Reproduction

Run from OpenPower with its virtual environment activated. Use separate shells
for the sibling projects to avoid shadowing their test packages.

```powershell
python -m tools.quality check-fast
python -m tools.quality verify
$env:PYTHONPATH = "$PWD;$PWD/../OpenPower-Base;$PWD/../OpenPower-SP2"
python tools/architecture_check.py
python -m basedpyright --outputjson src/shared/ui_sdk.py src/client/ui/module_ui.py src/client/views/module_view.py src/modding/client_extensions.py tests/test_ui_sdk.py src/core/module_paths.py src/shared/headless.py
python -m basedpyright --outputjson src/server/launcher.py src/server/server_process.py src/server/session.py src/engine/mod_manager.py src/client/ui/layouts/game_layout.py src/client/ui/components/hud/context_menu.py src/client/services/navigation_service.py src/client/client_session.py src/shared/mod_api.py src/simulation/ui_testing/fixtures.py tests/architecture/test_layer_contracts.py tests/architecture/helpers.py src/client/ui/core/containers.py src/client/ui/components/hud/panel_manager.py
python -m pytest -q tests/architecture tests/test_mod_manager.py tests/test_session_factory_composition.py tests/test_window_placement.py tests/test_ui_harness_coverage.py tests/test_session_startup.py tests/test_main_launch.py tests/test_command_policy.py tests/test_snapshot_protocol.py tests/test_snapshot_inbox.py tests/test_snapshot_journal_regression.py tests/test_state_snapshot_builder_coverage.py tests/test_ui_sdk.py tests/test_context_menu_coverage.py tests/test_panel_close_requests.py tests/test_client_state_view.py tests/test_client_session_coverage.py tests/test_client_snapshot_performance.py tests/test_game_panel_registry_coverage.py tests/test_panel_manager_coverage.py tests/test_game_layout_branch_coverage.py tests/test_game_view_coverage.py tests/test_navigation_service.py
```

Run BasedPyright in a disposable copy if auto-pruning is enabled. The focused
command can rewrite the default baseline even when no new diagnostics appear.

From OpenPower-Base set PYTHONPATH to the engine directory and run
`python -m pytest -q tests/test_client_extensions.py tests/test_server_process_coverage.py tests/test_headless_server.py tests/test_command_pipeline.py tests/test_infrastructure_integration.py tests/test_infrastructure_presenter.py tests/test_region_infrastructure_panel_coverage.py`.
From OpenPower-SP2 run `./quality.ps1 check-fast` and `./quality.ps1 verify`.

## Ruff ledger

The original 197 findings included 177 matches against HEAD and 20 working-tree
differences. Four were in SDK work, two import-order findings and two test
assert diagnostics. They were corrected. The other 16 were already in the
unrelated local changes listed below. Editing the launcher and server entry
point also exposed nine existing findings. The final 202 consist of 186 HEAD
matches and the same 16 pre-existing local findings.

For each file use the Ruff selection from the gate, matching by file, rule and
message with multiplicity. Line numbers refer to the final working tree. HEAD
matches do not prove identical source lines. Local means present in the
initial working tree and unmatched in HEAD. Newly scanned means a HEAD match
outside the earlier gate's file set.

```powershell
$path = "src/server/launcher.py"
$rules = "E7,I,B,C901,S,BLE,UP,SIM,C4,RET,PGH,PERF"
python -m ruff check --select $rules --output-format json $path
git show "1ae1621d:$path" | python -m ruff check --select $rules --stdin-filename $path --output-format json -
```

| File and line | Origin | Rule | Diagnostic |
| --- | --- | --- | --- |
| src/client/client_session.py:56 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/client/client_session.py:93 | HEAD | BLE001 | Do not catch blind exception: `Exception` |
| src/client/client_session.py:218 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/client/services/snapshot_inbox.py:90 | HEAD | BLE001 | Do not catch blind exception: `Exception` |
| src/client/services/snapshot_inbox.py:114 | Local | BLE001 | Do not catch blind exception: `Exception` |
| src/client/services/snapshot_inbox.py:129 | HEAD | SIM117 | Use a single `with` statement with multiple contexts instead of nested `with` statements |
| src/client/services/snapshot_inbox.py:133 | HEAD | SIM105 | Use `contextlib.suppress(Full)` instead of `try`-`except`-`pass` |
| src/client/ui/components/hud/context_menu.py:38 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/client/ui/components/hud/context_menu.py:75 | HEAD | C901 | `_render_target_actions` is too complex (14 > 10) |
| src/client/ui/components/hud/context_menu.py:104 | HEAD | SIM102 | Use a single `if` statement instead of nested `if` statements |
| src/client/ui/components/hud/context_menu.py:122 | HEAD | SIM102 | Use a single `if` statement instead of nested `if` statements |
| src/client/ui/components/hud/context_menu.py:150 | HEAD | SIM102 | Use a single `if` statement instead of nested `if` statements |
| src/client/ui/layouts/game_layout.py:204 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/client/ui/layouts/game_layout.py:209 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/client/ui/layouts/game_layout.py:359 | HEAD | C901 | `_open_dispatch` is too complex (14 > 10) |
| src/client/ui/layouts/game_layout.py:458 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/client/ui/layouts/game_layout.py:472 | HEAD | BLE001 | Do not catch blind exception: `Exception` |
| src/core/ai_framework.py:109 | Local | C901 | `evaluate` is too complex (11 > 10) |
| src/core/cache_service.py:8 | HEAD | UP035 | `typing.Dict` is deprecated, use `dict` instead |
| src/core/cache_service.py:23 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/core/cache_service.py:48 | HEAD | S324 | Probable use of insecure hash functions in `hashlib`: `md5` |
| src/core/cache_service.py:98 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/core/cache_service.py:99 | Local | UP045 | Use `X &#124; None` for type annotations |
| src/core/cache_service.py:105 | HEAD | BLE001 | Do not catch blind exception: `Exception` |
| src/core/cache_service.py:107 | HEAD | SIM105 | Use `contextlib.suppress(OSError)` instead of `try`-`except`-`pass` |
| src/core/cache_service.py:135 | HEAD | BLE001 | Do not catch blind exception: `Exception` |
| src/core/cache_service.py:138 | HEAD | SIM105 | Use `contextlib.suppress(OSError)` instead of `try`-`except`-`pass` |
| src/core/cache_service.py:143 | Local | UP045 | Use `X &#124; None` for type annotations |
| src/core/cache_service.py:143 | HEAD | UP006 | Use `dict` instead of `Dict` for type annotation |
| src/engine/command_pipeline.py:5 | HEAD | UP035 | Import from `collections.abc` instead: `Callable`, `Iterable` |
| src/engine/simulator.py:9 | HEAD | UP035 | Import from `collections.abc` instead: `Iterable` |
| src/engine/simulator.py:9 | HEAD | UP035 | `typing.Dict` is deprecated, use `dict` instead |
| src/engine/simulator.py:9 | HEAD | UP035 | `typing.List` is deprecated, use `list` instead |
| src/engine/simulator.py:46 | HEAD | UP006 | Use `dict` instead of `Dict` for type annotation |
| src/engine/simulator.py:47 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/engine/simulator.py:166 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/server/io/save_writer.py:6 | HEAD | UP035 | `typing.Dict` is deprecated, use `dict` instead |
| src/server/io/save_writer.py:6 | HEAD | UP035 | `typing.List` is deprecated, use `list` instead |
| src/server/io/save_writer.py:71 | HEAD | BLE001 | Do not catch blind exception: `Exception` |
| src/server/io/save_writer.py:79 | Local | C901 | `_commit_staged_save` is too complex (12 > 10) |
| src/server/io/save_writer.py:189 | HEAD | BLE001 | Do not catch blind exception: `Exception` |
| src/server/io/save_writer.py:194 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/server/io/save_writer.py:194 | HEAD | UP006 | Use `dict` instead of `Dict` for type annotation |
| src/server/launcher.py:29 | Newly scanned | UP045 | Use `X &#124; None` for type annotations |
| src/server/launcher.py:30 | Newly scanned | UP045 | Use `X &#124; None` for type annotations |
| src/server/server_process.py:24 | Newly scanned | PERF203 | `try`-`except` within a loop incurs performance overhead |
| src/server/server_process.py:32 | Newly scanned | C901 | `run_server_process` is too complex (29 > 10) |
| src/server/server_process.py:37 | Newly scanned | UP045 | Use `X &#124; None` for type annotations |
| src/server/server_process.py:38 | Newly scanned | UP045 | Use `X &#124; None` for type annotations |
| src/server/server_process.py:39 | Newly scanned | UP045 | Use `X &#124; None` for type annotations |
| src/server/server_process.py:60 | Newly scanned | BLE001 | Do not catch blind exception: `Exception` |
| src/server/server_process.py:141 | Newly scanned | BLE001 | Do not catch blind exception: `Exception` |
| src/server/session.py:7 | HEAD | UP035 | Import from `collections.abc` instead: `Callable` |
| src/server/session.py:138 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/server/session.py:139 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/server/session.py:145 | HEAD | UP037 | Remove quotes from type annotation |
| src/server/session.py:202 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/server/session.py:203 | HEAD | UP045 | Use `X &#124; None` for type annotations |
| src/server/session.py:208 | HEAD | UP037 | Remove quotes from type annotation |
| src/shared/config.py:3 | Local | UP035 | Import from `collections.abc` instead: `Sequence` |
| src/shared/config.py:3 | HEAD | UP035 | `typing.List` is deprecated, use `list` instead |
| src/shared/config.py:23 | Local | C901 | `__init__` is too complex (12 > 10) |
| src/shared/config.py:38 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/config.py:69 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/config.py:72 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/config.py:87 | HEAD | BLE001 | Do not catch blind exception: `Exception` |
| src/shared/config.py:95 | HEAD | BLE001 | Do not catch blind exception: `Exception` |
| src/shared/config.py:109 | Local | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/mods.py:6 | HEAD | UP035 | Import from `collections.abc` instead: `Mapping`, `Sequence` |
| src/shared/mods.py:6 | HEAD | UP035 | `typing.Dict` is deprecated, use `dict` instead |
| src/shared/mods.py:6 | HEAD | UP035 | `typing.List` is deprecated, use `list` instead |
| src/shared/mods.py:20 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/mods.py:26 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/mods.py:37 | HEAD | UP015 | Unnecessary mode argument |
| src/shared/mods.py:45 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/mods.py:57 | HEAD | UP006 | Use `dict` instead of `Dict` for type annotation |
| src/shared/mods.py:64 | HEAD | UP006 | Use `dict` instead of `Dict` for type annotation |
| src/shared/mods.py:76 | HEAD | UP015 | Unnecessary mode argument |
| src/shared/mods.py:121 | Local | C901 | `resolve_mod_load_order` is too complex (11 > 10) |
| src/shared/mods.py:124 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/mods.py:145 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/mods.py:237 | HEAD | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/mods.py:239 | Local | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/mods.py:257 | Local | UP015 | Unnecessary mode argument |
| src/shared/mods.py:272 | Local | UP006 | Use `dict` instead of `Dict` for type annotation |
| src/shared/mods.py:274 | Local | UP006 | Use `dict` instead of `Dict` for type annotation |
| src/shared/mods.py:291 | Local | UP006 | Use `list` instead of `List` for type annotation |
| src/shared/schema.py:4 | HEAD | UP035 | Import from `collections.abc` instead: `Iterable`, `Mapping` |
| src/shared/schema.py:108 | HEAD | UP037 | Remove quotes from type annotation |
| src/shared/schema.py:146 | HEAD | UP037 | Remove quotes from type annotation |
| src/shared/schema.py:156 | HEAD | UP037 | Remove quotes from type annotation |
| src/shared/snapshots.py:189 | Local | C901 | `_decode_delta` is too complex (11 > 10) |
| src/shared/snapshots.py:268 | Local | PERF401 | Use `list.extend` to create a transformed list |
| src/simulation/ui_testing/fixtures.py:53 | HEAD | C408 | Unnecessary `dict()` call (rewrite as a literal) |
| tests/architecture/helpers.py:37 | HEAD | SIM114 | Combine `if` branches using logical `or` operator |
| tests/architecture/helpers.py:88 | HEAD | S603 | `subprocess` call: check for execution of untrusted input |
| tests/architecture/helpers.py:127 | HEAD | S603 | `subprocess` call: check for execution of untrusted input |
| tests/architecture/test_layer_contracts.py:33 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:34 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:52 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:53 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:68 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:69 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:84 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:85 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:86 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:87 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:103 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:104 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:105 | HEAD | S101 | Use of `assert` detected |
| tests/architecture/test_layer_contracts.py:121 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:39 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:40 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:41 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:43 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:44 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:45 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:48 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:59 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:71 | HEAD | RET501 | Do not explicitly `return None` in function if it is the only possible return value |
| tests/test_autosave_scheduler.py:80 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:81 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:82 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:98 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:99 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:100 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:101 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:102 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:105 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:113 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:114 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:115 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:118 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:119 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:120 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:121 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:135 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:136 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:137 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:165 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:166 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:167 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:168 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:170 | HEAD | S101 | Use of `assert` detected |
| tests/test_autosave_scheduler.py:172 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:29 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:42 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:51 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:52 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:53 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:54 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:68 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:69 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:70 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:88 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:98 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:99 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:100 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:101 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:111 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:121 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:122 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:134 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:135 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:140 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:143 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:144 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:157 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:158 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:165 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:173 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:187 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:188 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:189 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:209 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:210 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:245 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:246 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:247 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:248 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:261 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:281 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:282 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:309 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:317 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:322 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:323 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:336 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:351 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:353 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:373 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:374 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:402 | HEAD | S101 | Use of `assert` detected |
| tests/test_cache_service_coverage.py:403 | HEAD | S101 | Use of `assert` detected |
| tests/test_mod_manager.py:91 | HEAD | SIM117 | Use a single `with` statement with multiple contexts instead of nested `with` statements |
| tests/test_mod_manager.py:107 | HEAD | SIM117 | Use a single `with` statement with multiple contexts instead of nested `with` statements |
| tests/test_mod_manager.py:126 | HEAD | SIM117 | Use a single `with` statement with multiple contexts instead of nested `with` statements |
| tests/test_mod_manager.py:142 | HEAD | SIM117 | Use a single `with` statement with multiple contexts instead of nested `with` statements |
| tests/test_mod_manager.py:174 | HEAD | SIM117 | Use a single `with` statement with multiple contexts instead of nested `with` statements |
| tests/test_mod_manager.py:239 | HEAD | SIM117 | Use a single `with` statement with multiple contexts instead of nested `with` statements |
| tests/test_mod_manager.py:308 | HEAD | SIM117 | Use a single `with` statement with multiple contexts instead of nested `with` statements |
| tests/test_mod_manager.py:328 | HEAD | SIM117 | Use a single `with` statement with multiple contexts instead of nested `with` statements |


## Integration type warnings

Repeated diagnostics at one line are counted separately. None is a type error.
The earlier SDK warning count refers to a different file selection.

| File and line | Rule | Diagnostic |
| --- | --- | --- |
| src/client/client_session.py:207 | reportAny | Argument type is Any В В Argument corresponds to parameter "x" in function "__new__" |
| src/client/ui/components/hud/context_menu.py:56 | reportAny | Type of "open_popup" is Any |
| src/client/ui/components/hud/context_menu.py:77 | reportAny | Type of "text_disabled" is Any |
| src/client/ui/components/hud/context_menu.py:89 | reportAny | Type of "separator" is Any |
| src/client/ui/components/hud/context_menu.py:102 | reportAny | Type of "separator" is Any |
| src/client/ui/components/hud/context_menu.py:109 | reportAny | Type of "menu_item" is Any |
| src/client/ui/components/hud/context_menu.py:114 | reportAny | Type of "menu_item" is Any |
| src/client/ui/components/hud/context_menu.py:128 | reportAny | Type of "separator" is Any |
| src/client/ui/components/hud/context_menu.py:136 | reportAny | Type of "menu_item" is Any |
| src/client/ui/components/hud/context_menu.py:146 | reportAny | Type of "separator" is Any |
| src/client/ui/components/hud/context_menu.py:148 | reportAny | Type of "menu_item" is Any |
| src/client/ui/components/hud/context_menu.py:151 | reportAny | Type of "menu_item" is Any |
| src/client/ui/components/hud/context_menu.py:160 | reportAny | Type of "separator" is Any |
| src/client/ui/components/hud/context_menu.py:163 | reportAny | Type of "menu_item" is Any |
| src/client/ui/components/hud/context_menu.py:168 | reportAny | Type of "separator" is Any |
| src/client/ui/layouts/game_layout.py:340 | reportAny | Type of "viewport" is Any |
| src/client/ui/layouts/game_layout.py:340 | reportAny | Type of "get_main_viewport" is Any |
| src/client/ui/layouts/game_layout.py:341 | reportAny | Type of "size" is Any |
| src/client/ui/layouts/game_layout.py:341 | reportAny | Type of "x" is Any |
| src/client/ui/layouts/game_layout.py:341 | reportAny | Argument type is Any В В Argument corresponds to parameter "x" in function "__new__" |
| src/client/ui/layouts/game_layout.py:341 | reportAny | Type of "size" is Any |
| src/client/ui/layouts/game_layout.py:341 | reportAny | Type of "y" is Any |
| src/client/ui/layouts/game_layout.py:341 | reportAny | Argument type is Any В В Argument corresponds to parameter "x" in function "__new__" |
| src/client/ui/layouts/game_layout.py:411 | reportAny | Type of "set_next_window_pos" is Any |
| src/client/ui/layouts/game_layout.py:412 | reportAny | Type of "flags" is Any |
| src/client/ui/layouts/game_layout.py:413 | reportAny | Type of "WindowFlags_" is Any |
| src/client/ui/layouts/game_layout.py:413 | reportAny | Type of "no_decoration" is Any |
| src/client/ui/layouts/game_layout.py:414 | reportAny | Type of "WindowFlags_" is Any |
| src/client/ui/layouts/game_layout.py:414 | reportAny | Type of "no_inputs" is Any |
| src/client/ui/layouts/game_layout.py:415 | reportAny | Type of "WindowFlags_" is Any |
| src/client/ui/layouts/game_layout.py:415 | reportAny | Type of "no_background" is Any |
| src/client/ui/layouts/game_layout.py:416 | reportAny | Type of "WindowFlags_" is Any |
| src/client/ui/layouts/game_layout.py:416 | reportAny | Type of "always_auto_resize" is Any |
| src/client/ui/layouts/game_layout.py:419 | reportAny | Type of "begin" is Any |
| src/client/ui/layouts/game_layout.py:420 | reportAny | Type of "text_colored" is Any |
| src/client/ui/layouts/game_layout.py:421 | reportAny | Type of "end" is Any |
| src/client/ui/layouts/game_layout.py:424 | reportAny | Type of "set_next_window_pos" is Any |
| src/client/ui/layouts/game_layout.py:424 | reportAny | Type of "get_io" is Any |
| src/client/ui/layouts/game_layout.py:424 | reportAny | Type of "display_size" is Any |
| src/client/ui/layouts/game_layout.py:424 | reportAny | Type of "x" is Any |
| src/client/ui/layouts/game_layout.py:425 | reportAny | Type of "set_next_window_size" is Any |
| src/client/ui/layouts/game_layout.py:426 | reportAny | Type of "flags" is Any |
| src/client/ui/layouts/game_layout.py:427 | reportAny | Type of "WindowFlags_" is Any |
| src/client/ui/layouts/game_layout.py:427 | reportAny | Type of "no_collapse" is Any |
| src/client/ui/layouts/game_layout.py:428 | reportAny | Type of "WindowFlags_" is Any |
| src/client/ui/layouts/game_layout.py:428 | reportAny | Type of "always_auto_resize" is Any |
| src/client/ui/layouts/game_layout.py:430 | reportAny | Type of "push_style_color" is Any |
| src/client/ui/layouts/game_layout.py:430 | reportAny | Type of "Col_" is Any |
| src/client/ui/layouts/game_layout.py:430 | reportAny | Type of "window_bg" is Any |
| src/client/ui/layouts/game_layout.py:431 | reportAny | Type of "push_style_color" is Any |
| src/client/ui/layouts/game_layout.py:431 | reportAny | Type of "Col_" is Any |
| src/client/ui/layouts/game_layout.py:431 | reportAny | Type of "title_bg" is Any |
| src/client/ui/layouts/game_layout.py:432 | reportAny | Type of "push_style_color" is Any |
| src/client/ui/layouts/game_layout.py:432 | reportAny | Type of "Col_" is Any |
| src/client/ui/layouts/game_layout.py:432 | reportAny | Type of "title_bg_active" is Any |
| src/client/ui/layouts/game_layout.py:434 | reportAny | Type of "begin" is Any |
| src/client/ui/layouts/game_layout.py:435 | reportAny | Type of "text_wrapped" is Any |
| src/client/ui/layouts/game_layout.py:436 | reportAny | Type of "separator" is Any |
| src/client/ui/layouts/game_layout.py:438 | reportAny | Type of "text_colored" is Any |
| src/client/ui/layouts/game_layout.py:439 | reportAny | Type of "separator" is Any |
| src/client/ui/layouts/game_layout.py:440 | reportAny | Type of "button" is Any |
| src/client/ui/layouts/game_layout.py:450 | reportAny | Type of "set_next_window_focus" is Any |
| src/client/ui/layouts/game_layout.py:451 | reportAny | Type of "same_line" is Any |
| src/client/ui/layouts/game_layout.py:452 | reportAny | Type of "button" is Any |
| src/client/ui/layouts/game_layout.py:454 | reportAny | Type of "end" is Any |
| src/client/ui/layouts/game_layout.py:456 | reportAny | Type of "pop_style_color" is Any |
| src/engine/mod_manager.py:41 | reportExplicitAny | Type `Any` is not allowed |
| src/engine/mod_manager.py:81 | reportExplicitAny | Type `Any` is not allowed |
| src/engine/mod_manager.py:129 | reportExplicitAny | Type `Any` is not allowed |
| src/engine/mod_manager.py:147 | reportAny | Argument type is Any В В Argument corresponds to parameter "o" in function "getattr" |
| src/engine/mod_manager.py:147 | reportAny | Argument type is Any В В Argument corresponds to parameter "o" in function "__init__" |
| src/engine/mod_manager.py:147 | reportAny | Type of "p" is Any |
| src/engine/mod_manager.py:186 | reportExplicitAny | Type `Any` is not allowed |
| src/engine/mod_manager.py:239 | reportAny | Type of parameter "registration_module" is Any |
| src/engine/mod_manager.py:239 | reportExplicitAny | Type `Any` is not allowed |
| src/engine/mod_manager.py:241 | reportAny | Argument type is Any В В Argument corresponds to parameter "o" in function "getattr" |
| src/engine/mod_manager.py:252 | reportAny | Argument type is Any В В Argument corresponds to parameter "o" in function "getattr" |
| src/engine/mod_manager.py:263 | reportAny | Type of parameter "registered" is Any |
| src/engine/mod_manager.py:263 | reportExplicitAny | Type `Any` is not allowed |
| src/engine/mod_manager.py:271 | reportExplicitAny | Type `Any` is not allowed |
| src/engine/mod_manager.py:272 | reportAny | Argument type is Any В В Argument corresponds to parameter "systems" in function "mod" |
| src/engine/mod_manager.py:274 | reportAny | Argument type is Any В В Argument corresponds to parameter "iterable" in function "__new__" |
| src/engine/mod_manager.py:277 | reportAny | Argument type is Any В В Argument corresponds to parameter "systems" in function "mod" |
| src/server/session.py:112 | reportAny | Argument type is Any В В Argument corresponds to parameter "object" in function "__new__" |
| src/server/session.py:251 | reportAny | Argument type is Any В В Argument corresponds to parameter "x" in function "__new__" |
| src/shared/mod_api.py:67 | reportExplicitAny | Type `Any` is not allowed |
| src/shared/mod_api.py:85 | reportExplicitAny | Type `Any` is not allowed |
| src/shared/mod_api.py:104 | reportExplicitAny | Type `Any` is not allowed |
| src/shared/mod_api.py:143 | reportExplicitAny | Type `Any` is not allowed |

## Baseline recovery (2026-12-17, phase 1)

- The interrupted quality/session-lifecycle session left eight files failing `ruff format`
  and fifteen basedpyright errors on active contracts (autosave settings optional access,
  simulator unbound failure id, `GameSession | ModuleSession` unions in the mod-validation
  and headless runner paths, optional presentation state in UI fixtures). All were fixed
  behavior-preservingly: early returns mirroring the previous disabled path, a pre-loop
  failure-id sentinel, zero-runtime `cast` on the two composition sites, and narrowed
  fixture conditions. The checked-in baseline is unchanged.
- `git checkout pyproject.toml` during triage accidentally reverted the uncommitted
  contract additions; the two missing contracts ("Independent UI composition cannot pull
  in legacy gameplay" and "Gameplay navigation cannot select legacy hosts") were restored
  from the test expectations and docs, keeping 13 contracts kept, 0 broken.
- The engine ships no gameplay modules: `base` and `energy_crisis` live in the sibling
  OpenPower-Base checkout and SP2 gameplay modules in OpenPower-SP2. Import Linter and
  basedpyright resolve the `modules` root from sibling checkouts on PYTHONPATH, so no
  engine-side `modules` stub is added (a stub would shadow external module packages,
  because regular packages outrank namespace portions regardless of path order).
- Verify environment: run `tools.quality verify` with PYTHONPATH pointing at the engine
  and OpenPower-SP2 only. Including OpenPower-Base puts its regular `utils` package
  ahead of the engine's namespace `utils` in pyright auto-search paths and produces
  five false `reportMissingImports` errors on the reference-source utilities.
- Focused verification after recovery: engine verify exit 0 (2615 passed), SP2 verify
  142 passed, and the native SP2 smoke test reached the restored slot with load order
  `['sp2']` and no Base on the path.
