# Modular client and public UI SDK v1

The engine owns the application loop, IPC, read-only snapshot views, input routing,
camera, rendering, panel lifetime and instrumentation. A module owns the meaning of
a click, its presentation queries, data names, layouts and command construction.
Simulation registration and presentation discovery are separate. Keep server
systems in ModFeature and load client factories only from client_presentation.py.
A feature may share its stable ID across those two entry points. Neither entry
point calls the other. No new simulation capability or save format is required.

## Stabilization status

SP2 is the reference consumer. ModuleView owns gameplay frames for every
NavigationService launch. Base development and compatibility are deferred.
The [native slice and current gates](sp2-first-client.md) supersede the
[stabilization baseline](ui-sdk-stabilization.md).

## Public contract

Import from `src.shared.ui_sdk` and `src.shared.mod_api`. The UI version is
independent of the existing presentation API. Version 1 accepts the optional
`ui` field alongside existing helper values. Keep client, graphics, server,
modding and engine implementation imports out of module code.

```python
from src.shared.mod_api import ClientPresentationContribution
from src.shared.ui_sdk import (
    Frame, Navigation, PanelContribution, Resources, Snapshot, UIExtension, UIFeature,
)


class Overview:
    def render(self, state: Snapshot, context: Frame) -> bool:
        with context.ui.window("Overview", x=20, y=40, w=300, h=180) as opened:
            if opened:
                context.ui.text(f"Visible tables: {len(state.tables)}")
            return opened


def build(resources: Resources) -> tuple[UIFeature, ...]:
    panel = PanelContribution("demo.overview", Overview, "Overview", default_visible=True)
    return (UIFeature("demo.inspect", panels=(panel,),
                      navigation=(Navigation("Inspect", panel.id),)),)


def contribute_client_presentation() -> ClientPresentationContribution:
    return ClientPresentationContribution(1, {}, ui=UIExtension(build))
```

Place the file next to mod.toml under a Python identifier in a modules directory.
Declare direct dependencies in the manifest and select the module explicitly.
Use OPENPOWER_MOD_DIRS for external module roots. An independent game contributes
a visible starting surface. A module without UI contributes no default gameplay.
New Session is the shared startup surface. Independent modules continue
to contribute their own SessionSetup, including checkpoint namespace and
selection tokens. The explicitly legacy-layout compatibility path adapts
the authoritative preview's playable countries, uses the existing strategic
freeplay and load tasks and keeps old profile saves in `user_data/saves`.
Scenario and multiplayer launch are unavailable in this release, even if the
preview contains scenario records. The old strategic custom-game, tutorials
and menus remain reachable as secondary options.
This does not re-enable GameView or migrate the deferred Base gameplay HUD.

### Capabilities and lifetime

| Surface | Contract and conflict policy |
| --- | --- |
| client.ui.features.v1 | Ordered CapabilitySpec of UIFeature. Manifest dependencies precede dependents. Siblings follow requested and declaration order. Feature IDs are unique across the plan. |
| Panels | PanelContribution adapts to PanelSpec and PanelManager. Each view creates its own instances. Return false to close. Duplicate panel IDs and conflicting letter shortcuts fail before registration. Use stable namespaced IDs for new panels. |
| Navigation | Navigation maps a unique button title to a declared panel ID. Unknown targets fail composition. Frame.open_panel opens a panel by ID. |
| HUD | Optional hud callback uses the instrumented widget port. Author windows and local visibility in the feature. |
| Context | context_actions draws inside the active popup. The legacy host supplies the targeted region and ownership. The independent view supplies the right-click position in Arcade window coordinates. |
| Overlay | map_overlay draws in the frame. map_line accepts ImGui screen coordinates, packed color and pixel width. MapPresentation supplies the [strategic map assets](strategic-map-assets.md) and snapshot colors. Camera projection and picking use the engine renderer. Modules supply the map modes and legend rows. ranked_legend accepts two endpoint labels or three labels in top, middle, bottom order. |
| Legacy layout | At most one extension opts in. The flag retains legacy map and pregame boot behavior only. Navigation always creates ModuleView. |
| Resources | Build receives the owning manifest directory. Resources.resolve rejects traversal and symlink escape. Create caches in the factory or presenter. Python modules are trusted and process-cached. Restart to switch packages with the same import name. |

Both views call ModuleUI.render_frame for contributions and panel dispatch.
The host supplies reserved shortcut keys. Factories are checked before any
contributed panel is installed. Avoid side effects in factories. Scope data and
resource handles to a view and release temporary handles with context managers.
There is no asynchronous teardown hook in v1. Features needing long-lived
subscriptions must wait for a tested teardown contract. Navigation owns a
nonclosable window. The popup alone receives the click coordinates.
Widgets.window accepts test_id and gml_template, and small_button accepts test_id.
Authored labels and IDs remain stable. Replacing a game clears transient window
placements and pending close requests. The user profile still owns ImGui settings.

A module repository exposes a modules directory. During discovery, the engine
makes active package roots available in dependency order and restores the
temporary entries on success or failure. Import module dependencies at entry
point load time. Do not rely on temporary paths during later callbacks. Python
packages are cached, and a mismatched entry point fails closed. Hot replacement
of a package under the same name requires restarting the process. Module code
is trusted. Resource checks prevent accidental traversal and do not sandbox Python.

The loader reserves engine.ui.plan and rejects duplicate helper keys or API
mismatches. ClientSessionProxy extracts the plan before constructing snapshots.
The client presents ClientGameStateView tables through Snapshot. Frame.net_client
exposes player_id and send_action. Command identity, authorization, validation and
application stay with the existing transport and server. Never retain frame data
as authoritative state. Module UI is a contract boundary, not a security sandbox.

## Checkpoint dialogs

The optional `Frame.toggle_checkpoint_save(submit)` opens the shared save
picker for the session profile. Its callback receives the selected name
after validation and any overwrite confirmation. The module sends the
command and tracks its receipt. `Frame.toggle_checkpoint_load()` opens
the load picker. The host rechecks the slot before replacing the session
after rendering. Both ports are available in panels and map context menus.

An optional `SessionSetup.autosave_action(player_id, name)` supplies the
module's action factory. It must be side-effect free. The staged settings
editor calls it for validation, including a four-digit suffix when enabled.
Raise `ValueError` for reserved or invalid names. The authoritative handler
must independently validate ownership and overwrite rules for every request.

With a factory and a settings service, `Frame.settings_editor` provides
`render()`, `apply()` and `discard()` for the module's options window.
Keep the window open when Apply returns false. The host uses a real-time
timer, including paused play, and waits for a matching receipt or a 120 s
timeout before starting a new interval. An incremental number is reserved
on successful queueing. Errors go to the existing message dialog. Without
a factory the host does not schedule a save.

The module editor stages the local display name in `GameSettings.player_name`.
It never changes the command principal. A panel can supply
`editor.render(profile_controls=callback)` to bind module-owned controls in
the profile tab. The callback receives `True` on opening so it can discard
abandoned input. It runs only on the visible profile page. The panel sends
gameplay commands after local validation and handles their receipts.

## Ownership inventory

| Area | Reusable mechanism | Remaining game policy |
| --- | --- | --- |
| ui/core and components/hud | WindowManager, UIComposer, instrumentation, PanelManager, close handling and generic placement | GAMETHEME role colors, authored GML bindings, shortcut IDs, toggle groups and central bar |
| ui/layouts and views | View lifecycle, navigation service and input router | build_game_panel_specs, GameLayout, GameView, concrete dialogs, dispatch targets, battle and unit workflows |
| Data and commands | ClientGameStateView, NetworkClient and snapshot transport | ClientPresentationKeys base.* defaults, countries, regions.id, authority, country tags, military policies and action classes |
| Map | MapRenderer, camera, viewport and draw primitives | Political overlay default, terrain.png, flag lookup, region ownership, unit targeting and ContextMenu actions |
| Setup and assets | GameConfig layered lookup and session factory | base fallback, scenario selection, NewGameView, save assumptions, fonts, localization and tutorial content |

The earlier Base pilot moved the regional infrastructure panel, presenter, cached projections
and action construction into OpenPower-Base. It keeps REGIONAL_INFRASTRUCTURE,
the original window geometry, hidden toggle-bar setting, category, button labels,
and ownership checks. Base still consumes shared action DTOs. Old private Python
imports were removed. Its source is retained for recovery.

## Convergence and migration gates

1. **Native income pilot (verified).** Keep the exclusive session provider
   separate from additive UI features. Exercise native Apply, save, restore and
   rejected commands before expanding the surface.
2. **Setup and isolation.** Contribute a country and checkpoint chooser. Validate
   failed boot, switching profiles and two consecutive worlds, including resource,
   window, shortcut and draft teardown. Keep the startup selection server-validated.
3. **World presentation (native slice verified).** Use the existing renderer,
   camera, texture cache and picking contract. Recheck the BYOD audit and native
   lifecycle after any asset, input or GL resource change.
4. **HUD and workflows.** Contribute SP2 navigation, time controls and overlays
   only after the authoritative scheduling contract is proven. Verify AI separation,
   native traces, checkpoint replay and frame timings. Then port one authored
   window at a time with its presenter, layout, IDs and policy tests.
5. **Retirement.** Remove legacy_layout, legacy pregame fallback, unused positioning
   parameters, GameView, GameLayout and registry after remaining callers, fixtures
   and resources have explicit owners and recovery copies. Keep Base deferred.
   Require full quality gates and native performance comparisons before bulk work.

## Verification scope

The pilot timing comparison uses the HEAD panel and presenter versus the
contributed panel rendering the same read-only Base fixture for USA region 101.
Use one ImGui context, a warmed presenter, 20 warmup frames, then 12 alternating
batches of 500 frames per implementation. Include begin_frame, dispatch,
panel drawing and ImGui render. Compare median CPU time and vertex count.
This excludes GPU presentation, map rendering and IPC. Full application timing
remains a migration gate.

## Phase 4.1 authored HUDs

A UI extension builds fresh callable presenters per session. Bind an authored
window with `Widgets.window` and `Widgets.slots`. Use `Widgets.dock` for a
bottom-centred strip or top-right system row in logical coordinates. Slots
use the existing GML layout sessions, instrumentation and controls. The engine
reserves the requested dock dimensions for the existing ToggleBar and mounts
only contributions with icons and show_in_toggle_bar enabled. The original
strategic layout and panel classes remain outside ModuleView's dependency tree.
Use GNU Unifont as the primary in-game typeface for multilingual coverage
and consistent cell widths. Supply its TrueType file through the active
module's `assets/fonts/main_font.ttf`. Keep Font Awesome merged for icons.
The bundled DroidSans remains the fallback for installations missing the
font. Allow for double-width glyphs and verify compact controls at 100%,
125% and 150%. Record any deferral in Repowise with a reproducible severe
layout failure and why it cannot be corrected promptly.

One HUD may declare `provides_menu`. Its presenter can call
`Frame.return_to_menu` to request a transition after ImGui finishes the frame.
Plans reject duplicate owners or an owner without a HUD. Other modules retain
the generic return button. Generic navigation entries remain optional. Use
`Frame.open_panel` when a HUD supplies its own launcher. Function keys respect
text entry, modifiers and modal popups.

Read `Snapshot.time`, tables and globals through the snapshot interface.
UI feedback can retain a pending command ID until a corresponding authoritative
journal record arrives. Every command uses the session principal. Neither the
HUD nor the server transport advances the campaign in Phase 4.1.

### Authored controls and view lifetime

The module owns shortcut definitions, callback destinations, visual groupings
and snapshot queries. The host owns strip transitions, input, clipped table
rows, GML anchors, semantic test instrumentation and GPU handles. Bind stable
row IDs when filters or sorting change row indices. Table cells are display
strings and selection returns a row index in the supplied sequence.

A single image_directory contribution resolves local textures beneath the
session cache. The country selector consumes explicit identifiers and labels.
Frame.select_target changes presentation only. Never derive command authority
from a selected row or the own-country UI flag. Widgets.region_preview takes
an anchor and region IDs and uses the current renderer's picking raster and
existing silhouette cache. Release images and previews before dropping the
view. A queued Arcade update after shutdown must see no live session.

The regular widget frame reports `Frame.ctrl_down` for multi-row
selection. The module owns the meaning of a modified click and the
identities that remain selected when a table changes.

Two consecutive plain clicks on the same map marker within 350 ms and
nine logical pixels deliver `Frame.activated_unit_id` to HUD and overlay
callbacks for one render. Dragging, changing markers or modifying a
selection interrupts the pair. A module decides which detail view to
open after checking the current snapshot and owner.

An optional `MapPresentation.battles` callback projects the current snapshot
into the existing globe battle renderer. Each row has a unique string
`id`, `region_id`, `anchor_source` (contact or region_center),
`anchor_latitude`, `anchor_longitude`, `attacker_side`, `defender_side`,
`status` and `round`. Omit contacts without a reliable location.
When a unit layer is present, battle labels use the current frame's
projected flags, stack counts and selection plate as occupied space.
Only labels move. The leader lines still point to the contact coordinates.
If every candidate is occupied the renderer retains its default position.
Battle effects draw on the map background. Opening a new encounter while
a panel is visible leaves both its text and its input area unobstructed.
A plain left press and release on the same visible marker or label emits
`Frame.activated_battle_id` once and clears the unit selection. Flags win
over contacts. The module rechecks the active encounter and player role
before opening the appropriate view. This input sends no command.

For a narrower GML window, pass the logical `size_override` to
`frame.ui.window` and set `fit_layout_width=True` to fit the original
horizontal anchors to the frame. Dynamic offsets and button sizes
remain in logical pixels. Modules must fit them within the adjusted
component. Other windows keep their original layout.

For a marker with `unit_type="group"`, the existing composition plate
uses four integer columns in the `MapPresentation.unit_groups` result.
Supply `infantry_count`, `ground_count`, `naval_count` and `air_count`.
The four nonnegative values must sum to `strength`. A group with no
verified breakdown remains selectable without a composition plate.
Single-type markers retain their type-based fallback. Projection cache
keys include all four counts, even if total strength stays constant.

Stack numbers summarize nearby flags on screen. They do not change the
selected marker's composition. The renderer tries adjacent spaces above,
below and beside the stack after the flag and plate pass. When all are
occupied, the counter waits for space on another frame.

Stack membership uses projected anchors before any screen adjustments.
When a flag would cover another center, projection looks for the nearest
free center within 2.5 flag widths. Both render paths, pointer picking and
rectangle selection share the adjusted positions. The target area is five
pixels square where space permits. Movement, engagement zones and saved
positions retain their geographic coordinates. Clipped centers remain
outside the viewport. At saturation markers may overlap until zoomed in.

When a module supplies map unit groups, both regular and context frames
expose the primary marker in `Frame.selected_unit_id` and the immutable
selection in `Frame.selected_unit_ids`. A click selects one marker, Shift
adds and Ctrl toggles. A plain click on empty terrain clears the selection.
The optional `Frame.clear_unit_selection()` callback clears all markers
and any pending activation. Both HUD and context actions can use it.
It preserves the territory and country target and sends no command.

Modules opt in to group gestures with `MapPresentation.unit_drag_owner`.
Return the owner string used by the local player's projected groups.
Returning `None` leaves the standard camera controls enabled. With an owner,
right-drag rotates the globe and a short right-click opens the context menu
on release. Left-drag across the surface previews a box of owner-matched
marker centers. Shift adds to the original set and Ctrl toggles relative
to it. Alt with a left drag fits the picked area on the globe.

Dragging a selected flag preserves the group set. Releasing over a region
delivers one immutable `Frame.unit_drop` to the HUD with the IDs and target
region. `UnitDrop.geo` supplies (longitude, latitude) in degrees; region ID 0
identifies a regionless surface. The engine never issues an order for a drop. Check that the IDs
still match the selection, then validate live ownership and eligibility
before dispatching through the module's normal command path. Cancelling
with the right button, losing focus or missing the surface emits no drop.

For a drag that starts in a panel, call the optional `Frame.item_drop()`
immediately after drawing the source widget. A left drag released on an
uncovered map surface returns a `SurfaceDrop` with the picked region ID
and geographic coordinates. Zero is a valid region ID. A click, release
over another window or missed surface returns `None`. The module checks
the selected rows and destination before requesting an authoritative
command. The gesture itself cannot move units or change the selection.

Right-click supplies the destination region to context actions while
preserving the selection. The context frame exposes the marker under
the original click in `Frame.context_unit_id`, and `Frame.context_geo` holds
the original surface point as (longitude, latitude) in degrees, or `None`
when the click misses the surface. This is independent of the
region underneath it. Validate the marker against the latest snapshot
before issuing commands. New snapshots drop absent selections. Modules
choose how to dispatch orders and the server validates each command.
Supply `MapPresentation.unit_key` when a local visibility filter can change
between snapshots. Its value invalidates only the unit projection, including
while paused. Return a stable immutable value for unchanged filters.
Use `Frame.select_region` to commit the clicked territory on inspection.
Opening a context menu alone leaves the current highlight unchanged.
`Widgets.menu_item` draws the same full-width action as the engine HUD.
`Widgets.submenu` marks the active key and returns the chosen semantic
identifier. Its optional `children` mapping turns a row into a nested
menu of (key, label) pairs. A branch only opens its children. Only a
leaf returns a selection. Empty branches stay hidden. Both controls
use native popup dismissal.
For authored dialogs that already contain the title and confirmation
buttons, `Widgets.window(frameless=True, closable=False, ...)` removes
the extra native title bar and outer padding.

`Widgets.image_at(anchor, tag)` draws a read-only picture from the same
module directory as the image selector. `Widgets.adjust_layout(anchor,
y=delta, height=h, width=w)` moves that subtree and optionally changes
either root dimension for the current frame. Apply it before drawing children so inputs
and pictures share one rectangle. The template remains unchanged.

`Widgets.scroll_text(anchor, value, test_id=...)` wraps plain text in the
named child rectangle. Supply the full display string, including line
breaks. An unchanged field keeps its scroll position. Reopening the
window or replacing its contents returns to the top. The child owns
scrolling and the text retains the supplied telemetry identifier.

`Widgets.row_list` renders visible instances of a named GML row template
or an immutable module-owned `RowLayout` inside an existing list frame.
Each `RowSlot` uses a relative control path and logical pixel coordinates
from the row origin, including any inherited parent offset. The cache
key includes the full declaration so modules may share template names.
Supply stable row identifiers and a draw
callback that receives the source index and row slots. Use
`Frame.show_message` to enqueue text in the host's existing generic
message dialog when available.

For a narrow cell, `LayoutSlots.text_at` accepts an optional sequence
of smaller logical sizes such as `font_size=12, fallback_font_sizes=(11, 10)`.
The renderer measures the full string at the current display scale and
uses the first size that fits. Only the last size may show an ellipsis.
Omitting the sequence keeps the original single-size behavior. Supply a
tooltip for information a player must be able to read even at minimum size.

### Dialogs and guided navigation

Use Widgets.popup as a context manager. Send the opening edge once and enter
the same scope every frame. Widgets.popup_menu returns the selected semantic
identifier. The host balances popup scopes even on early return. Widgets.trend
accepts observations with explicit horizontal positions and a range. It draws
inside the authored anchor without generating additional history. Pass
`value_range=(low, high)` for a fixed vertical scale with finite, increasing
bounds. Values beyond those limits draw at the nearest edge. Omitting the
argument keeps automatic scaling, with a flat series centered vertically.

Widgets.open_guide takes a key, title and ordered TutorialStep records. Supply
only reachable targets and panel requirements. The host renders the existing
guided tutorial and arrow windows after panel composition, then clears anchor
targets on close or session teardown. Module content replaces the legacy guide
catalogue for that view. See Repowise decision 707de462.

## Anchored inputs and meters in v1

For a dock that omits leading controls, pass `content_origin=(slot, pad_x, pad_y)`
to `Widgets.dock`. The direct child defines the new top-left corner after padding.
The visible window, input bounds and reserved dimensions shrink together.
Inside the dock, `Widgets.panel_meter` binds an authored segmented meter
to a panel ID for the current frame. ToggleBar draws it beneath that
panel's icon in either launcher position. Dock templates remain unchanged.

Use `Widgets.input_text(label, value, test_id=..., anchor=...)` when a text
field must occupy an authored GML rectangle. Omitting the anchor retains
normal flow layout. Use `LayoutSlots.meter_slider(slot, fraction, test_id,
color, enabled=..., tooltip=..., show_cursor=...)` for interactive fraction
meters in a template. Both return a changed flag and a value. They reuse the
existing controls and semantic input bridge. The module owns draft values,
validation feedback and Apply. Display committed values from the next
snapshot after the matching command receipt. Do not import a client panel
or attach a gameplay table name to a widget. See Repowise 1895c9de.
