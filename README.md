# BAJA Outrun · Baja Tour

<p align="center">
  <img src="docs/title.png" width="640" alt="BAJA Outrun title screen with Max, Cruz and their blue buggy above the Pacific coast">
</p>

<p align="center">
  <strong><a href="https://github.com/gregcmartin/neobaja/raw/main/roms/neodrift.zip">Download the Neo Geo ROM</a></strong>
  &nbsp; · &nbsp; <a href="roms/SHA256SUMS">SHA-256</a>
  &nbsp; · &nbsp; <a href="#play-in-goneo">How to play</a>
  &nbsp; · &nbsp; <a href="#the-four-stages">Stages</a>
</p>

Race three rivals from the Pacific coast to the desert in this single-player
Neo Geo homebrew. Sit in the slipstream, pull alongside, then spend your
boost before the next bend. Win all four legs for a **Perfect Tour**.

## Play in goneo

**Just racing?** [Get goneo](https://github.com/gregcmartin/goneogeo), keep
`neodrift.zip` zipped and open it with the emulator. With goneo on your path,
run `goneo roms/neodrift.zip` from this checkout. The prebuilt game needs
no compiler, SDK or original arcade cartridge.

**On macOS**, open [Play-Goneo.command](Play-Goneo.command) or run
`make play`. The launcher looks for `~/Desktop/goneogeo/goneo`. Set `GONEO`
to use another executable. It uses a separate settings folder, disables
automatic resume and prefers a local build when one exists.

- The launcher uses your own `~/Downloads/neogeo.zip` if present. Set
  `GONEO_BIOS` to point to a different BIOS file. With goneo's built-in
  NeoOpenBIOS, press **Z** on the BIOS menu. No BIOS is included here.
- The emulator may show **Neo Drift Out** in its window title. That name
  identifies the cartridge layout. All seven ROM regions in this archive
  come from the homebrew build. Keep this ZIP separate from other games
  with the same filename.
- After the team splash, press **1** on the title screen. Choose **Ensenada**
  for the complete 16.384 km tour, or start directly on any 4.096 km stage.

| Neo Geo | goneo keyboard | On the track |
| --- | --- | --- |
| Start | **1** or **Enter** | Start, pause or resume. Retry a finished leg. |
| Stick | **Arrow keys** | Left and right steer or pick a driver. Up and down preview courses. |
| A | **Z** | Confirm, hold for gas, lift to coast. Press again at results to advance. |
| B | **X** | Brake. Tap as you turn at speed to slide. |
| C | **C** | Tap with the gas held when the charge meter turns gold. |

The Mac launcher also binds **A** and **B** to their matching buttons.
While paused, **B** retries and **Up** returns to setup. At results, **B**
returns to setup. Confirming a course there starts a fresh run.

## The four stages

| 01 · Ensenada | 02 · Valle de Guadalupe |
| :---: | :---: |
| ![Boosting past a rival above Ensenada Bay](docs/ensenada.png) | ![Sliding through a vineyard bend at sunset](docs/valle-de-guadalupe.png) |
| Draft along the cliffs and look for a clear exit before boosting. | Slide through the switchbacks for double charge. |
| **03 · Ojos Negros** | **04 · San Felipe** |
| ![Approaching a moonlit crest in Ojos Negros](docs/ojos-negros.png) | ![Chasing two buggies through the desert](docs/san-felipe.png) |
| Aim before the crest. Land on the road for extra charge. | Drafting earns double charge. Save a full meter for the open washes. |

All five screenshots were captured in goneo at the game's native 320 × 224 resolution.

## Finding time

- **Choose your driver.** Max gets longer boosts. Cruz has more grip on loose ground.
- **Time the start.** Release the gas before the countdown. Press and hold
  A when the lights turn amber for extra acceleration and charge.
- **Read the next bend.** Yellow arrows signal sweepers, red arrows warn
  of tighter turns and the blue ramp marks a crest. Red chevrons at the
  edges warn of a rival just behind you.
- **Drive out of a slide.** Tap B as you turn into a bend, keep A down
  and release B. When **RELEASE STEER** appears, straighten the wheels
  on the road for a short turbo. Braking or running wide cuts the boost.
- **Watch the splits.** Three gates time each leg. On your next run the
  HUD compares each split with your best run of that course. Retrying
  replaces the current leg and keeps earlier results. Records last for
  the session.

## Building and testing

Building the cartridge requires access to the pinned **private Forge68 SDK**
in [sdk/forge68](.gitmodules). Use a host C compiler, Clang, Make, Python 3
with NumPy and Pillow, the `m68k-elf` and `m68k-neogeo-elf` toolchains, and
SDCC's Z80 tools. For a host-only simulation test, run `make test` without
the SDK.

```sh
git submodule update --init sdk/forge68
make check
make -j6 native-verify
make goneo-tour
```

- `make native-rom` writes `build/native/roms/neodrift.zip`. The game uses
  two fixed simulation steps per rendered frame, 19 perspective road bands,
  32 travel phases per band and a separate YM2610 soundtrack for each course.
  A continuous FM engine voice follows revs and gear changes.
- `make native-verify` checks the packed courses, cartridge regions, renderer
  equivalence and sprite limits across 64 stress races.
- `make goneo-tour` uses Go, the goneo source tree at `GONEO_DIR` (default
  `~/Desktop/goneogeo`) and the launcher's BIOS selection. A temporary Go
  overlay drives the input ports, checks engine pitch and audio levels,
  and saves timings and screenshots to `build/goneo/evidence/`. The
  interactive launcher never runs that input script.
- `make goneo-bundle` packages the Mac launcher and ROM. The optional
  [MAME setup](mame/HOW-TO-PLAY.txt) is available through `make play-mame`.
- Check the download with `shasum -a 256 -c roms/SHA256SUMS`.
- Cartridge builds use the [prepared sprite sheets](assets/source/) and
  [manifest](assets/manifest.json). The raw artwork is kept separately.

This is a playable development build for emulators. Human playtesting
remains the release gate. The [Forge68 MIT notice](roms/Forge68-LICENSE.txt)
applies to the SDK code in the ROM. This independent homebrew is unaffiliated
with SNK.
