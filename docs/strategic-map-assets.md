# Strategic map asset contract v1

A module can contribute a single MapPresentation through UIExtension. The
presentation loader rejects multiple providers and legacy layout conflicts.
A mapless module needs no assets. ModuleView passes a profile-local cache root
to the provider once per gameplay view. The provider returns MapAssets with
three paths belonging to one immutable generation. Keep proprietary inputs,
generated images, manifests and GPU caches outside the source tree.

## Raster and metadata

* regions.png is an RGB8 lossless equirectangular image, twice as wide as high.
  The top left is 180 degrees west, 90 north. Longitude increases right and
  latitude decreases down. Wrap at the antimeridian and clamp polar indices.
  Use the stored pixels without EXIF rotation. The real ID is
  `(R << 16) | (G << 8) | B`. Zero is unselectable background. Never filter
  categorical IDs or bake owner colors into them.
* terrain.png is a 2:1 RGB8 image registered to the same geographic extent.
  Its sampling can be continuous. The reference assets are 16000 by 8000.
  The format permits other resolutions. The reference TSV hex field encodes
  identity, while descriptive names, centroids and ownership are separate.
* metadata.json declares version 1, width and height of the region grid,
  encoding `rgb24be`, projection `equirectangular`, origin `north-west`,
  sorted positive integer region_ids, and sha256 mapping both filenames to
  lowercase hex digests. These fields describe a generated pair. Existing
  standalone map callers retain their original contracts.

RegionMapData decodes BGR storage into packed real IDs. validate_map_assets
checks PNG headers, dimensions, digests and the observed ID set. The contributed
grid must fit TextureManager's full resolution limit. MapIndexer converts IDs
to dense lookup indices. TextureManager flips the encoded image for GL, stores
boundary information in alpha and uses nearest filtering. The globe shader
uses the central texel for coloring and selection. When fragments span multiple
texels it compares adjacent screen samples for boundaries. A single alpha
sample left visible gaps in the native 8192 by 4096 test.

## Ownership, input and teardown

region_colors(snapshot) returns one RGB tuple per positive real ID. The
client verifies set equality before upload. The existing lookup texture uses
alpha for blend and selection. A camera drag never selects, and a stationary
land click uses MapRenderer.get_region_id_at_screen_pos. Ocean clears the
highlight and selection. ImGui retains pointer capture over UI windows.

The renderer belongs to one ModuleView. Hiding the view waits for background
cache writes, unbinds the active program before ImGui can restore it, releases
geometry, buffers and textures and drops cached snapshot references. Returning
to gameplay creates a new renderer. Only disk artifacts persist.

## Review and verification

Reviewed dfc3bb14 and 6c99714 together. They already called MapRenderer but
also projected movement nodes every frame and fell back to point picking.
The atlas builder read a hardcoded Base terrain image, then unrelated GPU
caches or a placeholder, and recomputed its inputs for each path. The prior
probe failed while waiting for a report. A rolling 120-frame history alone
cannot prove warm-up exclusion. The replacement probe measures actual flips
after the interactive view is stable. See the sibling SP2 native specification
for the audit and native commands.

The full engine verify command reaches the Repowise health gate. Its default
origin/main...HEAD range includes three earlier commits and exceeds the
300-file ceiling (567 scored of 1188 changed). The single WIP commit passes
the narrower health comparison. That comparison excludes uncommitted changes.
Run the full pytest suite and Repowise security check separately while the
range remains blocked. The optional legacy GPU test fixture also requires
GameView._draw_game on its test double. No verification threshold changed.

## Handoff before HUD integration

- Resolve the Repowise comparison ceiling through repository maintenance and rerun the unchanged engine verify gate. Engine pytest passed 2630 tests separately. SP2 passed 152.
- Repair the optional legacy HiDPI test double and repeat GPU coverage. Check tiny territory picking and Budget overlap at multiple resolutions.
- Repeat the native smoke on target hardware. Final local run measured 16.746 ms median and 18.624 ms p95 over 120 steady frames. All 2604 IDs passed GPU checks twice.
- Keep HUD migration on hold until quality sign-off. Base remains deferred. No commits made.
