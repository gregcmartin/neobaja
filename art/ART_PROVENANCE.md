# Vertical-slice art provenance

## Clean-room reset status

Greg approved this artwork while rejecting the game implementation and
playability. The raw images, prompts, and hashes below are intentionally
preserved. The converter, generated cartridge assets, palette/tile layout,
runtime dimensions, build tooling, and ROM were part of the rejected
implementation and were deleted. A future rebuild must create a new conversion
and integration pipeline rather than recovering the old one.

All shipping illustrative raster sources in this vertical slice are new outputs
from the built-in OpenAI `image_gen` provider. The tool did not expose a model
identifier, so none is invented here. No reference image was supplied to the
generator or used as an edit base. The unchanged raw outputs are under
`art/raw/openai/01a05452-0194-7532-93b8-bca5bd770d7c/`.

The prompt specifications are recorded in `art/PROMPTS.md`; the final
environment prompt is retained verbatim. Raw and converted hashes,
tile offsets, and the deterministic conversion description are emitted to
`build/assets/manifest.json` by `tools/prepare_assets.py`.

The second Ensenada environment pass is retained unchanged as
`ensenada-full-environment.png` (SHA-256
`a5597b831fba7e3d1bf5c9e201d6bc956ebf6b048b3d8b36be2f8a6ccc095fdc`).
It was generated from text only. No mockup or copyrighted screenshot was
attached to the generation request.

The revised racer-selection source is retained as `max-cruz-select-v2.png`
(SHA-256
`1669c99ad3bc25e45002d4e1f07358ae061da9074257630871b17184e04dc891`).
It is a built-in `image_gen` edit of the original project-owned portrait:
Max's outfit changed to red and number 2, while Cruz's changed to blue and
number 17. The original raw remains alongside it unchanged.

The Max Cruz Racing developer splash is the sole user-provided shipping image.
Its pinned source remains unchanged at
`02_REFERENCE_LIBRARY/developer-splash/devsplashlogo.jpg` and is converted with
aspect ratio preserved into a 320x224 matte presentation.

The bitmap font source is public-domain Unscii from the official ngdevkit
example package. Its local notice is in `third_party/unscii/README.md`.


## Grok Build additions (2026-09-02)

Greg widened the art boundary on 2026-09-02 to allow his Grok Build account.
Seventeen raws under `art/raw/grok/` were generated headlessly (grok-4.6, Imagine
`image_gen`) from the text prompts in `art/PROMPTS.md`; no reference image,
mockup or screenshot was supplied to the generator.  They are kept exactly as
the tool saved them and hashed in `art/raw/grok/SHA256SUMS`.

Conversion (`tools/grok_props.py`, `tools/build_assets.py`): the generator's
painted checkerboard or sky background is recovered by flood filling from the
image edge through background-coloured pixels, the cut-out is area-averaged
into its frame and quantised to a fifteen colour palette.  Four raws whose
painted sky could not be separated from the subject were repainted by Grok
onto a flat magenta field (`*_keyed.jpg`, prompt in `art/PROMPTS.md`) and
keyed from that.  The billboard face
and the arch banner are lettered with the game's own bitmap typeface.  The
rival buggy is cut once and shrunk to four levels of detail.

The road strips are rectified from the Grok Build road plate rather than the
environment plate since 2026-09-02; the environment plate remains the backdrop
source.  The tachometer face is converted into FIX tiles on the fifteen colour
HUD palette; its needle is drawn by `tools/build_assets.py` as a rotating
pointer, a UI element rather than illustration.

Two more Grok Build raws on 2026-09-03, generated the same headless way from
the prompts in `art/PROMPTS.md` with no reference image: the sun over the
coast (`sun.jpg`, a 32 by 32 sprite with its own palette so the sky keeps its
colours) and the wide dust bank (`dust_wide.jpg`, three sizes as the dust
behind the player and the near rivals).

The tachometer face is drawn by `tools/build_assets.py` since 2026-09-03 (a
dial with rim, ticks, red line and numerals from the game's typeface, the
needle sprite carrying the dark centre); the Grok Build gauge face is no
longer converted.  The road surface takes a warm colour grade in
`tools/road_strips.py` (`WARM_GAIN`, `WARM_GAMMA`) after rectification.

## Ensenada rework, 2026-12-16

This revision converts the already approved artwork again. There were no
new image generation sessions. Original prompt records, provider names,
raw images and raw hashes remain unchanged. Historical converter names
above describe earlier work. The active entry points are
`tools/build_assets.py` and `tools/compile_cartridge.py`.

- The OpenAI directory named above provides `player-xr22-sheet.png`,
  `rival-orange-sheet.png`, `max-cruz-select-v2.png`,
  `ensenada-props.png` and `ensenada-full-environment.png`.
  The latter supplies separate sky, coast and hillside layers. The sky
  replaces a baked sun with sky from the same plate so the sun can move
  independently. Max and Cruz have hand-set 8 and 6 race bibs.
- The existing Grok Build set under `art/raw/grok/` supplies the logo,
  road plate, red rival, trackside props, sun and dust. The splash alone
  comes from the developer-supplied `devsplashlogo.jpg`.
- `tools/road_strips.py` rectifies eight metres of the approved road and
  builds a sixteen-metre travel cycle with seeded gravel, six ruts, loose
  berms and depth filtering. Seed 8106 fixes the stone pattern. The
  converter emits 19 bands with 32 different offsets per band.
- Five vehicle poses combine with four tread phases and two brake states.
  Contact shadow, tire motion, brake lights, dial, map, bibs and typography
  use deterministic conversion or code. These additions have no separate
  model or prompt. The fixed layer stores 24 dial angles and 33 route states.
- `assets/manifest.json` declares the sheets, dimensions, palettes and
  clips. The build emits `build/assets/CONVERSION.json` and
  `build/assets/generated/asset_report.json`. Exact tile reuse keeps
  unflipped tile attributes stable for streaming the road from program ROM.

From the project root, `shasum -a 256 -c art/ENSENADA.sha256` checks the
developer JPEG, the manifest and every input sheet used in this build.
The two provider directories retain their respective `SHA256SUMS` files.
No primary mockup or secondary screenshot is a conversion input.

## Baja Tour expansion, 2026-12-17

The three added legs use original procedural pixel art. No image model,
external art provider, screenshot or mockup supplied the new pixels. Existing
vehicles, character art, effects and shared scenery use the approved sources
documented above. The team splash is the same supplied JPEG, now under
`art/raw/user/devsplashlogo.jpg`. Its SHA-256 is
`6e01d4f3fdb9daaa6feb90b52ab0497e3f26b5191c6ac205b0efeed1ed6eeba1`.

- `tools/tour_art.py` draws the three new sky, panorama and ground layers
  in indexed colour, plus roadside vegetation, markers and course signs.
  The deterministic generators use seeds 910 and 411 plus the scene index.
- `tools/road_strips.py` builds 19 road bands with 32 travel offsets per
  course. Its gravel seed is 8106 plus 197 times the zero-based stage.
- `tools/build_assets.py` converts the layers, near and far props and FIX
  tiles. It derives 33 map states for each of the four course layouts from
  their own bend tables. `tools/compile_cartridge.py` packs the tiles and
  generates moonlit palettes for shared sprites. Daylight restores their
  original palette words.
- `art/TOUR.sha256` covers the current manifest, developer JPEG and all
  sheet inputs to the cartridge compiler. `art/ENSENADA.sha256` records the
  earlier single-stage build and its original paths.

## Baja Tour race detail and title, 2026-12-17

The title view combines the approved logo, portraits and vehicle art with
original lettering, gravel and checkered strips. The pictures in `docs/`
are unretouched 320 × 224 frames from this cartridge in goneo. The game
never loads a screenshot as artwork.

- `tools/race_detail.py` draws the new ribbon lettering, turn and jump
  symbols, launch lamps, charge meter, speed lines, flags, rear warnings,
  gate assemblies, harbor details and gravel spray. The spray and harbor
  use fixed seeds 2890 and 366. The third opponent uses the first rival's
  shape with a separate turquoise and lime paint scheme. The exhaust art
  uses individual mounting points for each approved vehicle pose.
- `tools/road_strips.py` adds tread impressions and a raised, broken edge
  to the gravel. `tools/build_assets.py` computes sunlight and shade for both
  phases of every strip, packs large and small gate sheets, and composites
  24 tachometer frames with rev lamps into the FIX sheet.
- `art/TOUR.sha256` records the revised compiler inputs. The ROM checksum
  is in `roms/SHA256SUMS`. No external illustrations or prompts were added.
