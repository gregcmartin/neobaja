#!/usr/bin/env python3
"""Convert the approved BAJANEW artwork into Forge68 asset sources.

Use --from-sheets to build runtime tables from the checked-in sources.
The optional full conversion requires the separately held original artwork.
"""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))

import fixfont
import grok_props
import road_strips
import tour_art
import race_detail
from bajaart import (ASSETS, ENV_K, ENV_VX, ENV_VY, FUNNEL_K, HORIZON_Y, RAW, ROOT, SOURCE, TEX_U_SPAN,
                     TEX_W, band_tables, box_resize, hard_alpha, hex_rgb, load_rgba,
                     neo_quantise, neo_word, pick_palette, save_sheet, sha256,
                     write_json)

SPLASH_SOURCE = ROOT / "art/raw/user/devsplashlogo.jpg"

# ---------------------------------------------------------------- geometry --

# The frame of every vehicle sheet spans this much world width, so one shared
# projection sizes the player and the rivals identically.
VEHICLE_FRAME_M = 2.6
PLAYER_FRAME = (128, 96)
RIVAL_LODS = [(96, 96), (64, 64), (32, 32), (16, 16)]

SCREEN_W, SCREEN_H = 320, 224
# Backdrop layers.  Both are cut from one scaling of the plate so the join at
# the horizon is seamless: the sky layer pans a little with the bends and the
# ground layer, being nearer, pans more.
BACKDROP_SCALE = 0.50
# The sky stops a few rows above the horizon and the ground layer, cut from
# the same rows of the plate, takes over there: the join is invisible and the
# sky's hardware footprint ends where its pixels do.
GROUND_ABOVE_HORIZON = 4
SKY_H = HORIZON_Y - GROUND_ABOVE_HORIZON
GROUND_H = 144
SKY_PAN = 42
GROUND_PAN = 60
# Palette slots: scenery kinds from 40, dust at 60, one per road band from 64.
SCENERY_PALETTE_BASE = 40
DUST_PALETTE = 60
ROAD_PALETTE_BASE = 64
ROAD_HAZE = (214, 196, 170)

PLAYER_BOXES = [(6, 169, 383, 586), (420, 191, 840, 592), (877, 255, 1283, 586),
                (1317, 176, 1725, 592), (1755, 70, 2143, 587)]
# Sheet order the game indexes: neutral, left, right, air, settled.
PLAYER_ORDER = [0, 3, 1, 4, 2]

RIVAL_BOXES = [(1423, 98, 2042, 665), (838, 114, 1374, 623),
               (373, 211, 766, 588), (31, 322, 297, 564)]

PROPS_COLUMNS = [(29, 294), (342, 619), (657, 938), (997, 1245)]
PROPS_ROWS = [(35, 279), (355, 571), (601, 881), (941, 1189)]

# name, (props column, props row), frame size, world width in metres
SCENERY = [
    ("rock_pale", (0, 1), (48, 32), 3.0),
    ("rock_grey", (1, 1), (48, 32), 3.2),
    ("agave", (2, 1), (48, 48), 2.6),
    ("bush", (3, 1), (48, 32), 2.6),
    ("palm", (0, 2), (64, 96), 7.0),
    ("cactus", (1, 2), (48, 80), 4.0),
    ("chevron", (2, 2), (48, 48), 2.2),
    ("flag", (3, 2), (32, 64), 1.8),
    ("crowd", (0, 3), (64, 48), 4.2),
]
# Signs are the Grok Build billboard with its blank face lettered in the
# game's own typeface; gantries are the Grok Build checkpoint arch with its
# banner lettered.  name, lines, frame, world width.
SIGNS = [
    ("sign_ensenada", ("ENSENADA",), (80, 64), 4.0),
    ("sign_pacific", ("PACIFIC", "RUN"), (80, 64), 4.0),
    ("sign_baja", ("BAJA", "1000"), (80, 64), 4.0),
]
GANTRIES = [
    ("gantry_start", ("START",), (144, 80), 10.0),
    ("gantry_finish", ("FINISH",), (144, 80), 10.0),
]
# Grok Build props: raw name, keying, frame, world width, in the order of
# BajaSceneryKind after the gantries.
GROK_PROPS = [
    ("tyres", "test_tyres", "checker", "all", (48, 32), 2.4),
    ("drums", "drums", "checker", "all", (32, 48), 1.5),
    ("boulders", "boulders_keyed", "magenta", "all", (64, 48), 4.5),
    ("pit_tent", "pit_tent_keyed", "magenta", "all", (96, 80), 6.0),
    ("crowd_big", "spectators_keyed", "magenta", "all", (64, 64), 3.6),
]
HELICOPTER_FRAME = (48, 32)
HELICOPTER_PALETTE_INDEX = 24
BOARD_FACE = (242, 230, 200)
BOARD_EDGE = (70, 40, 20)
BOARD_INK = (18, 20, 31)
BOARD_ACCENT = (200, 40, 30)
DUST_CELLS = [(1, 3), (2, 3)]
DUST_FRAME = (32, 32)
DUST_WORLD_M = 3.6
# The big plume behind the player's wheels: the Grok Build dust cloud, cut
# clear of the tyre the generator added, in three sizes as an animation.
PLUME_FRAME = (64, 64)
PLUME_PALETTE_INDEX = 25
# The dust bank rolling out behind a truck at speed: the Grok Build wide dust
# cloud in three sizes as an animation, shared by the player and the rivals.
DUSTWIDE_FRAME = (128, 64)
DUSTWIDE_PALETTE_INDEX = 27
DUSTWIDE_WORLD_M = 5.6
# The sun over the coast: a sprite of its own so the sky keeps its colours.
SUN_FRAME = (32, 32)
SUN_PALETTE_INDEX = 28

FIX_PALETTE = ["#%02X%02X%02X" % c for c in fixfont.FIX_PALETTE]
GAUGE_TILES = (7, 7)       # tachometer face, 56x56
NEEDLE_FRAME = (48, 48)
NEEDLE_DISC = 19.5         # the dial's clear centre, filled by the needle sprite
NEEDLE_FRAMES = 24
NEEDLE_PALETTE_INDEX = 26

record: dict = {"sheets": [], "sources": {}}


def note_source(name: str) -> None:
    record["sources"].setdefault(name, sha256(RAW / name))


# ------------------------------------------------------------- quantisation --

def quantise_to(rgba: np.ndarray, palette: list[str]) -> np.ndarray:
    """Snap every opaque pixel to the declared palette."""
    colours = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in palette],
                       dtype=np.int32)
    solid = rgba[..., 3] >= 128
    pixels = neo_quantise(rgba[..., :3])
    distance = ((pixels[..., None, :] - colours[None, None, :, :]) ** 2).sum(axis=3)
    nearest = colours[np.argmin(distance, axis=2)]
    out = rgba.copy()
    out[..., :3] = np.where(solid[..., None], nearest, 0)
    out[..., 3] = np.where(solid, 255, 0)
    return out


def emit(name: str, rgba: np.ndarray, frame: tuple[int, int], origin: tuple[int, int],
         palette_index: int, palette: list[str], extra: dict | None = None) -> dict:
    rgba = quantise_to(hard_alpha(rgba), palette)
    path = save_sheet(rgba, f"{name}.png")
    entry = {
        "name": name,
        "source": f"source/{name}.png",
        "frame_width": frame[0],
        "frame_height": frame[1],
        "origin": [origin[0], origin[1]],
        "palette": palette_index,
        "palette_colors": palette,
        "clips": [{"name": "still", "frames": [0], "durations": [1], "loop": True}],
    }
    frames = (rgba.shape[1] // frame[0]) * (rgba.shape[0] // frame[1])
    if frames > 1:
        entry["clips"] = [{
            "name": "all",
            "frames": list(range(frames)),
            "durations": [8] * frames,
            "loop": True,
        }]
    summary = {"name": name, "frames": frames, "sheet": list(rgba.shape[1::-1]),
               "frame": list(frame), "palette": palette_index,
               "sha256": sha256(path)}
    if extra:
        summary.update(extra)
    record["sheets"].append(summary)
    return entry


def fit_sprite(rgba: np.ndarray, frame: tuple[int, int], pad: float = 0.98,
               anchor: str = "bottom") -> np.ndarray:
    """Place a cut-out inside a frame, bottom-anchored and centred."""
    solid = rgba[..., 3] >= 128
    ys, xs = np.where(solid)
    if len(xs) == 0:
        return np.zeros((frame[1], frame[0], 4), dtype=np.int32)
    cut = rgba[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    scale = min(frame[0] * pad / cut.shape[1], frame[1] * pad / cut.shape[0])
    width = max(1, int(round(cut.shape[1] * scale)))
    height = max(1, int(round(cut.shape[0] * scale)))
    small = box_resize(cut, width, height)
    out = np.zeros((frame[1], frame[0], 4), dtype=np.int32)
    x0 = (frame[0] - width) // 2
    y0 = frame[1] - height if anchor == "bottom" else (frame[1] - height) // 2
    out[y0:y0 + height, x0:x0 + width] = small
    return out


# -------------------------------------------------------------------- road --

def shade(colours: list[tuple[int, int, int]], gain: float) -> list[tuple[int, int, int]]:
    return [tuple(int(round(min(255.0, c * gain))) for c in rgb) for rgb in colours]  # type: ignore[misc]


def haze(colours: list[tuple[int, int, int]], depth_m: float) -> list[tuple[int, int, int]]:
    """Aerial perspective: the far road fades toward the dust in the air."""
    t = min(0.5, max(0.0, (depth_m - 30.0) / 260.0))
    return [tuple(int(round(c * (1.0 - t) + h * t)) for c, h in zip(rgb, ROAD_HAZE))  # type: ignore[misc]
            for rgb in colours]


def palette_words(colours: list[tuple[int, int, int]]) -> list[int]:
    words = [0x8000] + [neo_word(neo_quantise(np.array(c)).tolist()) for c in colours]  # type: ignore[arg-type]
    while len(words) < 16:
        words.append(0x8000)
    return words


def road_palette(geometry: dict, stage: int, palette: list[str]) -> dict:
    base = [hex_rgb(c) for c in palette]
    depth = geometry["depth_mid_m"]
    if stage == 1:
        base = [(min(255, round(r*1.10)), round(g*.87), min(255,b+16)) for r,g,b in base]
    elif stage == 2:
        night = tour_art.rgb("090b21 0d132f 141a3f 1a2249 232c56 28386a 354477 435682 566898 7485ab 91a5c6 afbede c6d9ee dbe9ff ffffff")[:,:3]
        beam = np.clip((26-depth)/20, 0, 1)
        base = (night * (1 - beam*.60) + np.array(base)*beam*.68).clip(0,255).astype(int).tolist()
    elif stage == 3:
        base = [(min(255, r+23), min(255, int(g*1.11+19)), min(255,b+20)) for r,g,b in base]
    phase_a = haze(base, depth) if stage != 2 else base
    phase_b = shade(phase_a, .94)
    # Slopes facing away from the light shift toward the colour of
    # the local sky. Keep a little warmth in the headlight beam.
    tint = [(29,42,76), (59,19,74), (21,40,105), (118,53,51)][stage]
    gain = (.20,.23,.16,.19)[stage]
    shadow = [tuple(round(c*(1-gain)+t*gain) for c,t in zip(rgb,tint)) for rgb in phase_a]
    return {"band": geometry["band"],
                     "shadow_a": palette_words(shadow),
                     "shadow_b": palette_words(shade(shadow,.94)),
                     "phase_a": palette_words(phase_a),
                     "phase_b": palette_words(phase_b)}


def build_road(sprites: list[dict], stage: int) -> dict:
    strips, report = road_strips.build_sheets(stage)
    prefix = ("", "_valle", "_ojos", "_felipe")[stage]
    report["plate_source"] = "art/raw/grok/road_plate.jpg"
    palettes = []
    total_columns = 0
    for name, strip, geometry in strips:
        solid = strip
        name = "road" + prefix + name[4:]
        palette = ["#%02X%02X%02X" % tuple(c) for c in road_strips.SAND]
        palettes.append(road_palette(geometry, stage, palette))
        sprites.append(emit(name, solid, (geometry["width"], geometry["height"]),
                            (geometry["width"] // 2, 0),
                            ROAD_PALETTE_BASE + geometry["band"], palette,
                            {"band": geometry["band"], "phases": geometry["phases"],
                             "columns_on_screen": geometry["columns_on_screen"],
                             "strip_columns": geometry["tiles_x"],
                             "tile_rows": geometry["tiles_y"]}))
        total_columns += geometry["columns_on_screen"]
    report["on_screen_columns"] = total_columns
    report["palettes"] = palettes
    report["palette_base"] = ROAD_PALETTE_BASE
    report["haze"] = list(ROAD_HAZE)
    report["phase_gain"] = {"road": 0.94, "verge": 0.94}
    return report


def build_splash(sprites: list[dict]) -> dict:
    """The user-supplied developer mark, letterboxed at native resolution.

    Aspect ratio is preserved and the source stays byte-for-byte untouched; the
    matte is the logo's own background colour so the plate reads as one image.
    """
    logo = np.array(Image.open(SPLASH_SOURCE).convert("RGBA")).astype(np.int32)
    height = SCREEN_H
    width = int(round(logo.shape[1] * height / logo.shape[0]))
    small = box_resize(logo, width, height)
    matte = np.zeros((SCREEN_H, SCREEN_W, 4), dtype=np.int32)
    corner = small[2, 2, :3]
    matte[..., :3] = corner
    matte[..., 3] = 255
    x0 = (SCREEN_W - width) // 2
    matte[:, x0:x0 + width] = small
    palette = pick_palette(matte)
    sprites.append(emit("splash", matte, (SCREEN_W, SCREEN_H), (0, 0), 17, palette))
    return {"source": str(SPLASH_SOURCE.relative_to(ROOT)),
            "source_sha256": sha256(SPLASH_SOURCE),
            "letterbox": [x0, 0, width, height], "aspect_preserved": True}


DRIVER_SOURCE = "max-cruz-select-v2.png"
DRIVER_BOXES = [(30, 31, 738, 990), (840, 151, 1492, 990)]
DRIVER_FRAME = (96, 128)


def build_drivers(sprites: list[dict]) -> dict:
    """Max and Cruz for the selection screen.

    The source ships its transparency as a near-white matte, so it is keyed out
    rather than trusted as alpha.
    """
    note_source(DRIVER_SOURCE)
    plate = np.array(Image.open(RAW / DRIVER_SOURCE).convert("RGB")).astype(np.int32)
    low, high = plate.min(axis=2), plate.max(axis=2)
    matte = (low >= 235) & ((high - low) <= 14)
    rgba = np.dstack([plate, np.where(matte, 0, 255).astype(np.int32)])

    out = []
    for index, (name, box) in enumerate(zip(("driver_max", "driver_cruz"), DRIVER_BOXES)):
        x0, y0, x1, y1 = box
        art = fit_sprite(rgba[y0:y1 + 1, x0:x1 + 1], DRIVER_FRAME)
        # The raw jerseys carried placeholder digits. A dark stitched race
        # bib with a gold rim and native glyph keeps 8 and 6 legible at 1x.
        x, y = [(48, 61), (21, 63)][index]
        art[y:y+25, x:x+23] = (26, 20, 36, 255)
        art[y+1:y+24, x+1:x+22] = (247, 183, 58, 255)
        art[y+2:y+23, x+2:x+21] = (26, 20, 36, 255)
        letter(art, "86"[index], x+4, y+5, 2, (255, 245, 208))
        palette = pick_palette(art)
        sprites.append(emit(name, art, DRIVER_FRAME,
                            (DRIVER_FRAME[0] // 2, DRIVER_FRAME[1] - 1),
                            18 + index, palette))
        out.append(name)
    return {"source": DRIVER_SOURCE, "frame": list(DRIVER_FRAME), "drivers": out}


# ---------------------------------------------------------------- backdrop --

def build_backdrop(sprites: list[dict]) -> dict:
    """Sky and ground layers from one scaling of the Ensenada plate.

    The plate is composed with its road vanishing at PLATE_VX, PLATE_VY.  Scaled
    so its vanishing point lands on the horizon at the neutral pan, its top
    becomes the sky layer (sea, cliffs, mountains, clouds) and the band below
    the horizon becomes the ground layer, with the plate's own road painted
    out by mirroring the hillside inward so no second road ever shows behind
    the real bands.  Neither layer is mirrored end to end: each is simply wide
    enough for its pan.
    """
    note_source(road_strips.ENVIRONMENT_PLATE)
    plate = load_rgba(road_strips.ENVIRONMENT_PLATE)
    width = int(round(plate.shape[1] * BACKDROP_SCALE))
    height = int(round(plate.shape[0] * BACKDROP_SCALE))
    fitted = box_resize(plate, width, height).astype(np.float64)
    vp_x = ENV_VX * BACKDROP_SCALE
    vp_y = int(round(ENV_VY * BACKDROP_SCALE))

    # Preserve the blue sky and high cloud bank above the mountains. Clear
    # the painted aircraft in the approved raw so the moving one flies alone.
    plate[24:118, 882:1082] = plate[24:118, 648:848]
    sky = box_resize(plate[:int(ENV_VY - GROUND_ABOVE_HORIZON / BACKDROP_SCALE)],
                     width, SKY_H)
    # A second palette for the coastline keeps whitecaps, turquoise surf
    # and rock highlights separate from the blues in the sky.
    coast = race_detail.coastal_skyline(sky[48:])
    sky = sky[:48].copy()
    sky[..., 3] = 255.0

    ground = fitted[vp_y - GROUND_ABOVE_HORIZON:vp_y - GROUND_ABOVE_HORIZON + GROUND_H].copy()
    plate_slope = ENV_K
    for row in range(GROUND_H):
        source = ground[row].copy()
        half = plate_slope * float(row) + 14.0
        left_edge = int(round(vp_x - half))
        right_edge = int(round(vp_x + half))
        for x in range(max(0, left_edge), min(width, right_edge + 1)):
            mirrored = 2 * right_edge - x if row < 42 or x > vp_x else 2 * left_edge - x
            ground[row, x] = source[int(np.clip(mirrored, 0, width - 1))]
    ground[..., 3] = 255.0

    # Where the neutral window starts on each strip: the vanishing point sits
    # at the screen centre when the road runs straight.
    strip_w = (width // 16) * 16
    sky_palette = pick_palette(sky.astype(np.int32))
    sprites.append(emit("coast", coast[:, :strip_w], (strip_w, 32), (0, 0), 29,
                        pick_palette(coast)))
    sprites.append(emit("sky", sky[:, :strip_w].astype(np.int32), (strip_w, 48), (0, 0), 1, sky_palette))
    ground_palette = pick_palette(ground.astype(np.int32))
    sprites.append(emit("ground", ground[:, :strip_w].astype(np.int32), (strip_w, GROUND_H), (0, 0), 2,
                        ground_palette))
    return backdrop_layout(strip_w)


def backdrop_layout(strip_w: int) -> dict:
    sky_origin = int(round(ENV_VX * BACKDROP_SCALE)) - SCREEN_W // 2
    if sky_origin - SKY_PAN < 0 or sky_origin + SCREEN_W + GROUND_PAN > strip_w:
        raise SystemExit("backdrop strip is too narrow for its pan")
    return {"scale": BACKDROP_SCALE, "strip_width": strip_w, "sky_height": SKY_H,
            "ground_height": GROUND_H, "origin_x": sky_origin,
            "ground_y": HORIZON_Y - GROUND_ABOVE_HORIZON,
            "sky_pan": SKY_PAN, "ground_pan": GROUND_PAN, "horizon_row": HORIZON_Y}


# ------------------------------------------------------------------ actors --

def build_player(sprites: list[dict]) -> dict:
    note_source("player-xr22-sheet.png")
    sheet_src = load_rgba("player-xr22-sheet.png")
    frames = []
    # Equal tyre span throughout the turn. Different sheet cuts have
    # radically different antenna heights, so anchor on the axle instead.
    for index in PLAYER_ORDER:
        x0, y0, x1, y1 = PLAYER_BOXES[index]
        cut = sheet_src[y0:y1 + 1, x0:x1 + 1]
        mask = (cut[..., 3] >= 128).sum(axis=1)
        cut = cut[np.where(mask > 22)[0][0]:]
        sprite = box_resize(cut, 112, 90 if index != 2 else 86)
        frame = np.zeros((96, 128, 4), dtype=np.int32)
        frame[-len(sprite):, 8:120] = sprite
        frames.append(frame)
    # Four tyre phases, keyed to metres travelled. Only the tread blocks
    # move, preserving the sidewalls, shocks and underbody.
    for phase in range(1, 4):
        for base in frames[:5]:
            frame = base.copy()
            for x in (13, 99):
                tyre = base[66:91, x:x+16]
                moving = np.roll(tyre, phase * 2, axis=0)
                keep = (tyre[..., 3] > 0) & (moving[..., 3] > 0)
                frame[66:91, x:x+16][keep] = moving[keep]
            frames.append(frame)
    # A low dithered contact patch. Its width changes independently in air.
    y, x = np.mgrid[:16, :112]
    patch = np.zeros((16, 112, 4), dtype=np.int32)
    d = ((x-55)/54)**2 + ((y-7)/7)**2
    patch[(d < 1) & (((x+y)%2 == 0) | (d < .58))] = (65, 32, 24, 255)
    patch[(d < .30)] = (41, 24, 24, 255)
    sprites.append(emit("shadow", patch, (112, 16), (56, 8), 30, pick_palette(patch)))
    # Lit brake lenses share the base tiles everywhere except at the lamps.
    lights = []
    for frame in frames:
        lit = frame.copy()
        red = (lit[..., 0] > 148) & (lit[..., 1] < 104) & (lit[..., 2] < 90)
        halo = red | np.roll(red, 1, 0) | np.roll(red, -1, 0)
        lit[halo] = (252, 48, 16, 255)
        lit[red] = (255, 205, 107, 255)
        lights.append(lit)
    burn = race_detail.thrust(frames)
    sheet = np.concatenate([*frames, *lights, burn], axis=1)
    palette = ["#080808","#FFF2C6","#FF2710","#9BA3A5","#493530","#44C8FF","#102B50",
               "#005BCD","#743E25","#08101C","#D08A44","#575559","#0C3E8D","#292027","#996446"]
    sprites.append(emit("player", sheet, PLAYER_FRAME,
                        (PLAYER_FRAME[0] // 2, PLAYER_FRAME[1] - 2), 4, palette,
                        {"poses": ["neutral", "left", "right", "air", "settled"],
                         "tread_phases": 4, "brake_variants": 2, "thrust_frames": 20}))
    return {"frame_world_metres": VEHICLE_FRAME_M, "source_order": PLAYER_ORDER}


def build_rivals(sprites: list[dict]) -> dict:
    note_source("rival-orange-sheet.png")
    plate = np.array(Image.open(RAW / "rival-orange-sheet.png").convert("RGB")).astype(np.int32)
    low, high = plate.min(axis=2), plate.max(axis=2)
    # The sheet ships its transparency as a light checkerboard; key it out.
    background = (low >= 228) & ((high - low) <= 16)
    rgba = np.dstack([plate, np.where(background, 0, 255).astype(np.int32)])

    cuts = []
    for x0, y0, x1, y1 in RIVAL_BOXES:
        cuts.append(rgba[y0:y1 + 1, x0:x1 + 1])

    lods = []
    for index, frame in enumerate(RIVAL_LODS):
        lods.append(fit_sprite(cuts[min(index, len(cuts) - 1)], frame))

    base = pick_palette(np.concatenate([l.reshape(1, -1, 4) for l in lods], axis=1))
    for index, (frame, art) in enumerate(zip(RIVAL_LODS, lods)):
        sprites.append(emit(f"rival_a{index}", art, frame,
                            (frame[0] // 2, frame[1] - 1), 5, base,
                            {"lod": index}))

    team = [race_detail.livery(img) for img in lods]
    paint = pick_palette(np.concatenate([l.reshape(1,-1,4) for l in team],axis=1))
    for index,(frame,art) in enumerate(zip(RIVAL_LODS, team)):
        sprites.append(emit(f"rival_c{index}",art,frame,(frame[0]//2,frame[1]-1),7,paint,
                            {"lod":index,"source":"original turquoise livery"}))
    # The second rival is a different machine: the Grok Build red-and-white
    # buggy, cut once and shrunk to each level of detail.
    maverick = grok_props.key_raw("rival_maverick", "checker", "all")
    lods_b = [fit_sprite(maverick, frame) for frame in RIVAL_LODS]
    base_b = pick_palette(np.concatenate([l.reshape(1, -1, 4) for l in lods_b], axis=1))
    for index, (frame, art) in enumerate(zip(RIVAL_LODS, lods_b)):
        sprites.append(emit(f"rival_b{index}", art, frame,
                            (frame[0] // 2, frame[1] - 1), 6, base_b,
                            {"lod": index, "source": "art/raw/grok/rival_maverick.jpg"}))
    return {"frame_world_metres": VEHICLE_FRAME_M,
            "lods": [list(f) for f in RIVAL_LODS]}


def letter(canvas: np.ndarray, text: str, x: int, y: int, scale: int,
           ink: tuple[int, int, int]) -> None:
    """Blit the HUD typeface onto a sprite, seven columns per glyph."""
    for index, ch in enumerate(text):
        rows = fixfont.GLYPHS.get(ch, fixfont.GLYPHS[" "])
        for gy, row in enumerate(rows):
            for gx, cell in enumerate(row[:7]):
                if cell != "#":
                    continue
                x0 = x + (index * 7 + gx) * scale
                y0 = y + gy * scale
                canvas[y0:y0 + scale, x0:x0 + scale, :3] = ink
                canvas[y0:y0 + scale, x0:x0 + scale, 3] = 255


def bright_face(art: np.ndarray, top_fraction: float) -> tuple[int, int, int, int]:
    """Bounding box of the pale face in the top part of a sprite: the blank
    board of the billboard or the banner strip of the arch."""
    solid = art[..., 3] >= 128
    pale = solid & (art[..., :3].min(axis=2) >= 190)
    limit = int(art.shape[0] * top_fraction)
    pale[limit:] = False
    ys, xs = np.where(pale)
    if len(xs) == 0:
        raise SystemExit("no pale face to letter")
    # Trim to the dense core: rows and columns where the face dominates.
    rows = np.where(pale.sum(axis=1) >= pale.sum(axis=1).max() * 0.6)[0]
    cols = np.where(pale.sum(axis=0) >= pale.sum(axis=0).max() * 0.6)[0]
    return cols.min(), rows.min(), cols.max(), rows.max()


def letter_face(art: np.ndarray, lines: tuple[str, ...], face: tuple[int, int, int, int],
                scale: int, ink: tuple[int, int, int]) -> None:
    x0, y0, x1, y1 = face
    face_w, face_h = x1 - x0 + 1, y1 - y0 + 1
    text_h = len(lines) * 8 * scale + (len(lines) - 1) * scale
    ty = y0 + max(0, (face_h - text_h) // 2)
    for line in lines:
        tx = x0 + max(0, (face_w - len(line) * 7 * scale) // 2)
        letter(art, line, tx, ty, scale, ink)
        ty += 9 * scale


def build_sign(lines: tuple[str, ...], frame: tuple[int, int]) -> np.ndarray:
    art = fit_sprite(grok_props.key_raw("billboard_keyed", "magenta", "all"), frame)
    letter_face(art, lines, bright_face(art, 0.75), 1, BOARD_INK)
    return art


def far_frame(frame: tuple[int, int]) -> tuple[int, int]:
    """One column wide, keeping the prop's proportions in tile rows."""
    height = max(16, min(48, (frame[1] * 16 // frame[0] + 15) // 16 * 16))
    return (16, height)


def emit_prop(sprites: list[dict], name: str, art: np.ndarray, frame: tuple[int, int],
              palette_index: int, world: float, extra: dict) -> None:
    """A prop and its far frame, sharing one palette so both quantise alike."""
    palette = pick_palette(art)
    sprites.append(emit(name, art, frame, (frame[0] // 2, frame[1] - 1),
                        palette_index, palette, dict(extra, world_metres=world)))
    # Large steel arches pass through the camera's near plane. Continue
    # scaling after the normal nine-column sprite reaches full size.
    if name in ("gantry_start", "gantry_finish", "split_gate"):
        close = np.repeat(np.repeat(art, 2, axis=0), 2, axis=1)
        close = close[np.arange(144)*160//144][:,np.arange(256)*288//256]
        sprites.append(emit(f"{name}_close", close, (256, 144), (128, 143),
                            palette_index, palette, dict(extra, world_metres=world)))
    far = far_frame(frame)
    small = fit_sprite(art, far, pad=1.0)
    sprites.append(emit(f"{name}_far", small, far, (far[0] // 2, far[1] - 1),
                        palette_index, palette, dict(extra, world_metres=world, far=True)))


def build_scenery(sprites: list[dict]) -> dict:
    note_source("ensenada-props.png")
    props = load_rgba("ensenada-props.png")
    out = []
    for index, (name, (col, row), frame, world) in enumerate(SCENERY):
        x0, x1 = PROPS_COLUMNS[col]
        y0, y1 = PROPS_ROWS[row]
        art = fit_sprite(props[y0:y1 + 1, x0:x1 + 1], frame)
        emit_prop(sprites, name, art, frame, SCENERY_PALETTE_BASE + index, world, {})
        out.append({"name": name, "frame": list(frame), "world_metres": world})
    palette_index = SCENERY_PALETTE_BASE + len(SCENERY)
    for name, lines, frame, world in SIGNS:
        art = build_sign(lines, frame)
        emit_prop(sprites, name, art, frame, palette_index, world,
                  {"text": list(lines), "source": "art/raw/grok/billboard_keyed.jpg"})
        out.append({"name": name, "frame": list(frame), "world_metres": world, "text": list(lines)})
        palette_index += 1
    for name, lines, frame, world in GANTRIES:
        art = race_detail.race_gate(lines[0])
        emit_prop(sprites, name, art, frame, palette_index, world,
                  {"text": list(lines), "source": "race_detail.py"})
        out.append({"name": name, "frame": list(frame), "world_metres": world, "text": list(lines)})
        palette_index += 1
    for name, raw, background, seeds, frame, world in GROK_PROPS:
        art = fit_sprite(grok_props.key_raw(raw, background, seeds), frame)
        emit_prop(sprites, name, art, frame, palette_index, world,
                  {"source": f"art/raw/grok/{raw}"})
        out.append({"name": name, "frame": list(frame), "world_metres": world, "grok_raw": raw})
        palette_index += 1
    for i, (name, frame, world) in enumerate(tour_art.PROPS):
        emit_prop(sprites, name, tour_art.prop(name, frame), frame, 100+i, world, {"source": "tour_art.py"})
    for i, (name, lines) in enumerate(tour_art.SIGNS):
        emit_prop(sprites, name, build_sign(lines, (80,64)), (80,64), 106+i, 4.0,
                  {"source": "art/raw/grok/billboard_keyed.jpg", "text": list(lines)})
    emit_prop(sprites, "split_gate", race_detail.race_gate("SPLIT"), (144,80), 109, 10.0,
              {"source":"race_detail.py"})
    spray = race_detail.spray()
    sprites.append(emit("spray",spray,(80,48),(40,46),8,pick_palette(spray),{"source":"race_detail.py"}))
    heli = fit_sprite(grok_props.key_raw("helicopter", "checker", "all"), HELICOPTER_FRAME)
    sprites.append(emit("helicopter", heli, HELICOPTER_FRAME,
                        (HELICOPTER_FRAME[0] // 2, HELICOPTER_FRAME[1] // 2),
                        HELICOPTER_PALETTE_INDEX, pick_palette(heli)))

    dust_frames = []
    for col, row in DUST_CELLS:
        x0, x1 = PROPS_COLUMNS[col]
        y0, y1 = PROPS_ROWS[row]
        dust_frames.append(fit_sprite(props[y0:y1 + 1, x0:x1 + 1], DUST_FRAME))
    # A third step fades the puff out so the trail has a tail, not a pop.
    fade = dust_frames[1].copy()
    fade[..., 3] = np.where(
        (fade[..., 3] > 0) & (((np.arange(DUST_FRAME[1])[:, None]
                                + np.arange(DUST_FRAME[0])[None, :]) % 2) == 0), 255, 0)
    dust_frames.append(fade)
    plume_raw = grok_props.key_raw("dust_cloud", "checker", "all")
    plume_raw = plume_raw[:, : int(plume_raw.shape[1] * 0.68)]
    plumes = []
    for scale, flip in ((1.0, False), (0.86, True), (0.72, False)):
        frame = fit_sprite(plume_raw[:, ::-1] if flip else plume_raw, PLUME_FRAME, pad=scale)
        plumes.append(frame)
    plume = np.concatenate(plumes, axis=1)
    sprites.append(emit("plume", plume, PLUME_FRAME, (PLUME_FRAME[0] // 2, PLUME_FRAME[1] - 2),
                        PLUME_PALETTE_INDEX, pick_palette(plume),
                        {"source": "art/raw/grok/dust_cloud.jpg"}))
    dust = np.concatenate(dust_frames, axis=1)
    dust_palette = pick_palette(dust)
    sprites.append(emit("dust", dust, DUST_FRAME, (DUST_FRAME[0] // 2, DUST_FRAME[1] - 4),
                        DUST_PALETTE, dust_palette, {"world_metres": DUST_WORLD_M}))
    wide_raw = grok_props.key_raw("dust_wide", "magenta_soft", "all")
    wides = []
    for scale, flip in ((1.0, False), (0.9, True), (0.8, False)):
        wides.append(fit_sprite(wide_raw[:, ::-1] if flip else wide_raw, DUSTWIDE_FRAME, pad=scale))
    wide = np.concatenate(wides, axis=1)
    sprites.append(emit("dustwide", wide, DUSTWIDE_FRAME,
                        (DUSTWIDE_FRAME[0] // 2, DUSTWIDE_FRAME[1] - 2),
                        DUSTWIDE_PALETTE_INDEX, pick_palette(wide),
                        {"source": "art/raw/grok/dust_wide.jpg", "world_metres": DUSTWIDE_WORLD_M}))
    sun = fit_sprite(grok_props.key_raw("sun", "magenta_soft", "all"), SUN_FRAME, pad=1.0,
                     anchor="middle")
    sprites.append(emit("sun", sun, SUN_FRAME, (SUN_FRAME[0] // 2, SUN_FRAME[1] // 2),
                        SUN_PALETTE_INDEX, pick_palette(sun), {"source": "art/raw/grok/sun.jpg"}))
    return {"scenery": out, "dust_world_metres": DUST_WORLD_M,
            "dustwide_world_metres": DUSTWIDE_WORLD_M}


# --------------------------------------------------------------------- FIX --

def gauge_tiles() -> dict[int, np.ndarray]:
    """The tachometer face drawn as a UI element on the FIX palette: a dark
    dial with a white rim, ticks, a red line from eight, and the numerals
    0 to 10 from the game's own typeface, legible at the size the HUD has.
    The Grok Build face read as a smudge at this size."""
    size = GAUGE_TILES[0] * 8
    cx = cy = size / 2.0 - 0.5
    art = np.zeros((size, size, 4), dtype=np.int32)
    pal = fixfont.MARKERS
    navy, shadow, white, grey, red, ivory = (pal[9], pal[6], pal[7], pal[8], pal[4], pal[1])
    yy, xx = np.mgrid[0:size, 0:size]
    r = np.hypot(xx - cx, yy - cy)
    angle = np.degrees(np.arctan2(cy - yy, xx - cx))      # 0 right, 90 up
    sweep = (225.0 - angle) % 360.0                       # 0 at "0", 270 at "10"
    on_arc = sweep <= 270.0
    art[r <= 27.5] = (*shadow, 255)
    art[r <= 25.5] = (*navy, 255)
    art[(r >= 25.5) & (r <= 27.5)] = (*white, 255)
    # The FIX layer draws over every sprite, so the centre the needle sweeps
    # is left clear: the needle's own frames carry the dark face there.
    art[r < NEEDLE_DISC] = (0, 0, 0, 0)
    # Red line: the last fifth of the sweep, just inside the rim.
    art[(r >= 21.0) & (r < 25.0) & on_arc & (sweep >= 216.0)] = (*red, 255)
    # Ticks: a minor every tenth, a major every fifth.
    for k in range(51):
        t = k / 50.0
        a = math.radians(225.0 - 270.0 * t)
        major = k % 5 == 0
        r0, r1 = (19.0, 25.0) if major else (22.0, 25.0)
        colour = white if major else grey
        for rr in np.arange(r0, r1, 0.5):
            x = int(round(cx + math.cos(a) * rr))
            y = int(round(cy - math.sin(a) * rr))
            if 0 <= x < size and 0 <= y < size:
                art[y, x] = (*colour, 255)
    # Numerals 0 2 4 6 8 10 inside the ticks.
    for k in range(6):
        t = k / 5.0
        a = math.radians(225.0 - 270.0 * t)
        label = str(k * 2)
        width = 6 * len(label) - 1
        x0 = int(round(cx + math.cos(a) * 14.0 - width / 2.0))
        y0 = int(round(cy - math.sin(a) * 14.0 - 3.5))
        for i, ch in enumerate(label):
            rows = fixfont.GLYPHS[ch]
            for gy, row in enumerate(rows):
                for gx, pixel in enumerate(row):
                    if pixel == ".":
                        continue
                    px, py = x0 + i * 6 + gx, y0 + gy
                    if 0 <= px < size and 0 <= py < size:
                        art[py, px] = (*ivory, 255)
    tiles = {}
    for ty in range(GAUGE_TILES[1]):
        for tx in range(GAUGE_TILES[0]):
            tiles[fixfont.ART_BASE + ty * GAUGE_TILES[0] + tx] = art[ty * 8:(ty + 1) * 8, tx * 8:(tx + 1) * 8]
    return tiles


def build_needle(sprites: list[dict]) -> dict:
    """The tachometer needle: one pointer swept through the dial's arc in
    NEEDLE_FRAMES frames, from rest at the lower left to the red line."""
    frames = []
    cx, cy = NEEDLE_FRAME[0] // 2, NEEDLE_FRAME[1] // 2
    for index in range(NEEDLE_FRAMES):
        angle = math.radians(225.0 - 270.0 * index / (NEEDLE_FRAMES - 1))
        frame = np.zeros((NEEDLE_FRAME[1], NEEDLE_FRAME[0], 4), dtype=np.int32)
        yy, xx = np.mgrid[0:NEEDLE_FRAME[1], 0:NEEDLE_FRAME[0]]
        frame[np.hypot(xx - cx, yy - cy) < NEEDLE_DISC] = (42, 36, 64, 255)
        for r in range(-4, 20):
            x = int(round(cx + math.cos(angle) * r))
            y = int(round(cy - math.sin(angle) * r))
            colour = (255, 91, 69) if r >= 15 else (255, 255, 255)
            for dx, dy in ((0, 0), (1, 0), (0, 1)):
                if 0 <= x + dx < NEEDLE_FRAME[0] and 0 <= y + dy < NEEDLE_FRAME[1]:
                    frame[y + dy, x + dx] = (*colour, 255)
        frame[cy - 1:cy + 2, cx - 1:cx + 2] = (18, 20, 31, 255)
        frames.append(frame)
    sheet = np.concatenate(frames, axis=1)
    palette = ["#FFFFFF", "#FF5B45", "#12141F"]
    sprites.append(emit("needle", sheet, NEEDLE_FRAME, (cx, cy), NEEDLE_PALETTE_INDEX, palette))
    return {"frames": NEEDLE_FRAMES}


def stamp_routes(course_map: list[dict], tiles: dict) -> None:
    # Reuse identical tiles across 132 route frames. The 128 KiB fixed
    # ROM still has room for the full tachometer and all text variants.
    index = {}
    for route_map in course_map:
        route = route_map.pop("pixels")
        route_map["tiles"] = []
        for x, y in route_map["points"]:
            frame = route.copy()
            frame[y-3:y+4, x-3:x+4] = (*fixfont.MARKERS[6], 255)
            frame[y-2:y+3, x-2:x+3] = (*fixfont.MARKERS[2], 255)
            frame[y-1:y+1, x-1:x+1] = (*fixfont.MARKERS[7], 255)
            codes = []
            for sy in range(0,32,8):
                for sx in range(0,64,8):
                    tile = frame[sy:sy+8,sx:sx+8]
                    code = index.setdefault(tile.tobytes(), 0x900 + len(index))
                    if code >= 0xd00:
                        raise ValueError("route tile overflow")
                    tiles[code] = tile
                    codes.append(code)
            route_map["tiles"].append(codes)


def build_fix(course_map: list[dict]) -> dict:
    # Bake the changing HUD directly into S-ROM. No racing sprite slots or
    # per-line columns are spent on the pointer, route or position marker.
    tiles = {}
    def stamp(image, start):
        for y in range(0, len(image), 8):
            for x in range(0, image.shape[1], 8):
                tiles[start] = image[y:y+8, x:x+8]
                start += 1

    dial = np.zeros((56, 56, 4), dtype=np.int32)
    for code, value in gauge_tiles().items():
        y, x = divmod(code - fixfont.ART_BASE, 7)
        dial[y*8:y*8+8, x*8:x*8+8] = value
    needles = np.asarray(Image.open(SOURCE / "needle.png").convert("RGBA"))
    for step in range(NEEDLE_FRAMES):
        frame = np.zeros_like(dial)
        frame[4:52, 4:52] = needles[:, step*48:step*48+48]
        solid = dial[..., 3] > 0
        frame[solid] = dial[solid]
        # Bezel and rev lamps wrap the dial. All 24 needle states share
        # these tiles across both race and countdown.
        y,x=np.mgrid[:56,:56]
        rr=np.hypot(y-27.5,x-27.5)
        frame[(rr>26)&(rr<=27.5)] = (*fixfont.MARKERS[6],255)
        frame[(rr>25)&(rr<=26)] = (*fixfont.MARKERS[8],255)
        for i in range(10):
            phase=math.radians(222-i*29)
            cx,cy=round(27.5+25*math.cos(phase)),round(27.5-25*math.sin(phase))
            col = (3 if i<6 else 2 if i<8 else 4) if step>i*2+2 else 9
            frame[cy-1:cy+2,cx-1:cx+2] = (*fixfont.MARKERS[col],255)
        stamp(frame, 0x400 + step * 49)
    stamp_routes(course_map, tiles)
    # Native graphic furniture for the results board and menu strips.
    y, x = np.mgrid[:8,:8]
    for code, marker in enumerate([2, 3, 4]):
        tile = np.zeros((8, 8, 4), dtype=np.int32)
        tile[:] = (*fixfont.MARKERS[6], 255)
        tile[2:6] = (*fixfont.MARKERS[marker], 255)
        tiles[0xf00 + code] = tile
    check = np.zeros((8, 8, 4), dtype=np.int32)
    check[:] = (*fixfont.MARKERS[6], 255)
    check[((y//4 + x//4) % 2) == 0] = (*fixfont.MARKERS[1], 255)
    tiles[0xf03] = check
    race_detail.instrument_art(stamp, tiles)
    sheet = fixfont.build_sheet(tiles)
    SOURCE.mkdir(parents=True, exist_ok=True)
    path = SOURCE / "font.png"
    Image.fromarray(sheet.astype(np.uint8), "RGBA").save(path)
    return {"glyphs": len(fixfont.GLYPHS) + len(fixfont.BLOCKS) + len(fixfont.BIG),
            "sha256": sha256(path), "shades": ["ivory", "amber", "cyan"]}


# ------------------------------------------------------------ title and map --

LOGO_PALETTE_INDEX = 22
MAP_FRAME = (64, 32)
MAP_PALETTE_INDEX = 23
MAP_POINTS = 32


def glyph_mask(text: str, scale: int, pitch: int = 8) -> np.ndarray:
    """Boolean mask of a string in the HUD typeface at an integer scale."""
    width = len(text) * pitch * scale
    mask = np.zeros((8 * scale, width), dtype=bool)
    for index, ch in enumerate(text):
        rows = fixfont.GLYPHS.get(ch, fixfont.GLYPHS[" "])
        for gy, row in enumerate(rows):
            for gx, cell in enumerate(row[:7]):
                if cell == "#":
                    x0 = (index * pitch + gx) * scale
                    y0 = gy * scale
                    mask[y0:y0 + scale, x0:x0 + scale] = True
    return mask


def dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    out = mask.copy()
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            shifted = np.zeros_like(mask)
            ys = slice(max(0, dy), mask.shape[0] + min(0, dy))
            xs = slice(max(0, dx), mask.shape[1] + min(0, dx))
            ys_src = slice(max(0, -dy), mask.shape[0] + min(0, -dy))
            xs_src = slice(max(0, -dx), mask.shape[1] + min(0, -dx))
            shifted[ys, xs] = mask[ys_src, xs_src]
            out |= shifted
    return out


LOGO_FRAME = (256, 144)


def build_logo(sprites: list[dict]) -> dict:
    """The painted BAJA OUTRUN title from Grok Build, keyed and fitted."""
    art = fit_sprite(grok_props.key_raw("logo", "checker", "all"), LOGO_FRAME, anchor="centre")
    palette = pick_palette(art)
    sprites.append(emit("logo", art, LOGO_FRAME, (LOGO_FRAME[0] // 2, 0),
                        LOGO_PALETTE_INDEX, palette, {"source": "art/raw/grok/logo.jpg"}))
    return {"frame": list(LOGO_FRAME), "source": "art/raw/grok/logo.jpg"}


def course_points(course) -> list[tuple[float, float]]:
    """Top-down course line from the gameplay core's own piece table."""
    text = (ROOT / "src/sim.c").read_text(encoding="utf-8")
    match = re.search(r"static const TrackPiece " + course + r"\[\] = \{(.*?)\};", text, re.S)
    if not match:
        raise SystemExit("cannot find the track pieces in src/sim.c")
    pieces = [tuple(int(v) for v in item.split(","))
              for item in re.findall(r"\{([^}]*)\}", match.group(1))]
    heading = 0.0
    curve = 0.0
    x = 0.0
    points = [(0.0, 0.0)]
    for count, curve_milli, _grade in pieces:
        start, target = curve, curve_milli / 1000.0
        for i in range(count):
            t = (i + 1) / count
            curve = start + (target - start) * (t * t * (3.0 - 2.0 * t))
            heading += curve
            x += heading
            points.append((x, len(points) * 8.0))
    return points


def build_map(sprites: list[dict] | None, course: str) -> dict:
    """Course minimap: start to finish left to right with bends exaggerated."""
    points = course_points(course)
    if len(points) != 513:
        raise ValueError(f"{course}: {len(points)-1} segments, expected 512")
    # Remove the overall bearing. Reading accumulated heading on a winding
    # sprint makes the line nearly diagonal and hides the individual bends.
    slope = points[-1][0] / points[-1][1]
    points = [(x - slope * s, s) for x, s in points]
    xs = [p[0] for p in points]
    length = points[-1][1]
    w, h = MAP_FRAME
    span = max(1.0, max(xs) - min(xs))
    canvas = np.zeros((h, w, 4), dtype=np.int32)
    line = np.zeros((h, w), dtype=bool)
    mapped = []
    for x, s in points:
        px = int(round(4 + s / length * (w - 9)))
        py = int(round(h - 4 - (x - min(xs)) / span * (h - 8)))
        mapped.append((px, py))
    for (x0, y0), (x1, y1) in zip(mapped, mapped[1:]):
        steps = max(abs(x1 - x0), abs(y1 - y0), 1)
        for i in range(steps + 1):
            line[y0 + (y1 - y0) * i // steps, x0 + (x1 - x0) * i // steps] = True
    line = dilate(line, 1)
    shadow = dilate(line, 1)
    canvas[shadow] = (18, 20, 31, 255)
    canvas[line] = (242, 237, 223, 255)
    # start and finish marks
    sx, sy = mapped[0]
    fx, fy = mapped[-1]
    canvas[max(0, sy - 1):sy + 2, max(0, sx - 1):sx + 2] = (123, 223, 134, 255)
    canvas[max(0, fy - 1):fy + 2, max(0, fx - 1):fx + 2] = (255, 91, 69, 255)
    palette = pick_palette(canvas) + ["#FFC132", "#FFF0C8"]
    if sprites is not None and course == "ensenada":
        sprites.append(emit("course_map", canvas, MAP_FRAME, (0, 0), MAP_PALETTE_INDEX, palette))
    dot = np.zeros((16, 16, 4), dtype=np.int32)
    dot[6:10, 6:10] = (255, 193, 50, 255)
    dot[7:9, 7:9] = (255, 240, 200, 255)
    dot[10:11, 6:10] = (18, 20, 31, 255)
    if sprites is not None and course == "ensenada":
        sprites.append(emit("map_dot", dot, (16, 16), (8, 8), MAP_PALETTE_INDEX, palette))
    # one map point per slice of the course, for the runtime marker
    table = []
    for i in range(MAP_POINTS + 1):
        s = length * i / MAP_POINTS
        index = min(len(points) - 1, int(s / 8.0))
        table.append(mapped[index])
    return {"frame": list(MAP_FRAME), "points": table, "length_m": length, "pixels": canvas}


# -------------------------------------------------------------------- main --

def c_identifier(name: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in name)


def emit_c_tables(road: list[dict], backdrop: dict, course_map: list[dict], out_dir: Path) -> None:
    """Emit the frame tables the renderer indexes, so art and code cannot drift."""
    bands = road_strips.strip_geometry()
    lines = [
        "/* Generated by tools/build_assets.py.  Do not edit. */",
        '#include "game/bajanew_assets.h"',
        "",
        "const BajanewStripDef bajanew_road_strip[BAJA_ROAD_BANDS] = {",
    ]
    for geometry in bands:
        name = f"road{geometry['band']:02d}"
        lines.append(f"    {{&ng_asset_{name}_frames[0], {geometry['tiles_x']}, "
                     f"{geometry['columns_on_screen']}, {geometry['tiles_y']}, "
                     f"{ROAD_PALETTE_BASE + geometry['band']}, {geometry['height']}}},")
    lines[-1] = lines[-1].rstrip(",")
    for table, prefix in (("palette", "phase"), ("shade", "shadow")):
        lines += ["};", "",
                  f"const uint16_t bajanew_road_{table}[BAJA_STAGE_COUNT * BAJA_ROAD_BANDS][2][16] = {{"]
        for entry in [p for r in road for p in r["palettes"]]:
            a = ", ".join(f"0x{w:04x}" for w in entry[prefix + "_a"])
            b = ", ".join(f"0x{w:04x}" for w in entry[prefix + "_b"])
            lines.append(f"    {{{{{a}}},")
            lines.append(f"     {{{b}}}}},")
        lines[-1] = lines[-1].rstrip(",")
    lines += ["};", "",
              f"const int16_t bajanew_backdrop_origin_x = {backdrop['origin_x']};",
              f"const int16_t bajanew_ground_y = {backdrop['ground_y']};",
              "",
              "/* Minimap pixel of each thirty-second of the course, x then y. */",
              "const uint16_t bajanew_routes[BAJA_STAGE_COUNT * (BAJANEW_MAP_POINTS + 1)][32] = {",
              *("    {" + ",".join(map(str, t)) + "}," for m in course_map for t in m["tiles"]),
              "};",
              f"const int16_t bajanew_sky_pan = {backdrop['sky_pan']};",
              f"const int16_t bajanew_ground_pan = {backdrop['ground_pan']};",
              "",
              "const BajanewSpriteDef bajanew_scenery[BAJA_SCENERY_KINDS] = {"]
    for name, _cell, _frame, world in SCENERY:
        lines.append(f"    {{&ng_asset_{c_identifier(name)}_frames[0], {int(round(world * 256))}}},")
    for name, _text, _frame, world in SIGNS + GANTRIES:
        lines.append(f"    {{&ng_asset_{c_identifier(name)}_frames[0], {int(round(world * 256))}}},")
    for name, _raw, _bg, _seeds, _frame, world in GROK_PROPS:
        lines.append(f"    {{&ng_asset_{c_identifier(name)}_frames[0], {int(round(world * 256))}}},")
    for name, _, world in tour_art.PROPS + [(n, t, 4.0) for n,t in tour_art.SIGNS]:
        lines.append(f"    {{&ng_asset_{name}_frames[0], {int(round(world * 256))}}},")
    lines.append("    {&ng_asset_split_gate_frames[0], 2560}")
    lines += ["};", "", "const BajanewSpriteDef bajanew_scenery_far[BAJA_SCENERY_KINDS] = {"]
    for name, _cell, _frame, world in SCENERY:
        lines.append(f"    {{&ng_asset_{c_identifier(name)}_far_frames[0], {int(round(world * 256))}}},")
    for name, _text, _frame, world in SIGNS + GANTRIES:
        lines.append(f"    {{&ng_asset_{c_identifier(name)}_far_frames[0], {int(round(world * 256))}}},")
    for name, _raw, _bg, _seeds, _frame, world in GROK_PROPS:
        lines.append(f"    {{&ng_asset_{c_identifier(name)}_far_frames[0], {int(round(world * 256))}}},")
    for name, _, world in tour_art.PROPS + [(n, t, 4.0) for n,t in tour_art.SIGNS]:
        lines.append(f"    {{&ng_asset_{name}_far_frames[0], {int(round(world * 256))}}},")
    lines.append("    {&ng_asset_split_gate_far_frames[0], 2560}")
    lines += ["};", "",
              "const BajanewSpriteDef bajanew_rival[3][BAJANEW_RIVAL_LODS] = {"]
    for side in ("a", "b", "c"):
        entries = ", ".join(
            f"{{&ng_asset_rival_{side}{i}_frames[0], {int(round(VEHICLE_FRAME_M * 256))}}}"
            for i in range(len(RIVAL_LODS)))
        lines.append(f"    {{{entries}}},")
    lines[-1] = lines[-1].rstrip(",")
    lines += ["};", "",
              "const uint8_t bajanew_rival_lod_width[BAJANEW_RIVAL_LODS] = {"]
    lines.append("    " + ", ".join(str(f[0]) for f in RIVAL_LODS))
    lines += ["};", "",
              f"const BajanewSpriteDef bajanew_player_def = "
              f"{{&ng_asset_player_frames[0], {int(round(VEHICLE_FRAME_M * 256))}}};",
              f"const BajanewSpriteDef bajanew_dust_def = "
              f"{{&ng_asset_dust_frames[0], {int(round(DUST_WORLD_M * 256))}}};",
              "const BajanewSpriteDef bajanew_dust_wide_def[3] = {",
              "    " + ", ".join(
                  f"{{&ng_asset_dustwide_frames[{i}], {int(round(DUSTWIDE_WORLD_M * 256))}}}"
                  for i in range(3)),
              "};",
              ""]
    (out_dir / "bajanew_assets.c").write_text("\n".join(lines), encoding="utf-8")
    # RAM the strip layers need for their prebuilt tile map words.
    words = 0  # Road maps now stream directly from program ROM.
    words += backdrop["strip_width"] // 16 * (backdrop["sky_height"] // 16) * 2
    words += backdrop["strip_width"] // 16 * (backdrop["ground_height"] // 16) * 2
    words += (tour_art.PANORAMA_WIDTH - backdrop["strip_width"]) // 16 * 2 * 2
    road_slots = 21 * 3 + sum(g["columns_on_screen"] for g in bands)
    (out_dir / "bajanew_assets_config.h").write_text(
        "/* Generated by tools/build_assets.py.  Do not edit. */\n"
        "#ifndef BAJANEW_ASSETS_CONFIG_H\n#define BAJANEW_ASSETS_CONFIG_H\n"
        f"#define BAJANEW_STRIP_WORDS {words}\n"
        "/* Hardware sprites the sky, ground and road bands own; objects use the rest. */\n"
        f"#define BAJANEW_STRIP_SLOTS {road_slots}\n#endif\n", encoding="utf-8")


def tables_from_sheets() -> None:
    """Rebuild the matching palette, minimap and layout tables without raw art."""
    manifest = json.loads((ASSETS / "manifest.json").read_text())
    sheets = {entry["name"]: entry for entry in manifest["sprites"]}
    road = []
    for stage, prefix in enumerate(("", "_valle", "_ojos", "_felipe")):
        palettes = []
        for band in road_strips.strip_geometry():
            name = f"road{prefix}{band['band']:02d}"
            sheet = sheets[name]
            if (sheet["frame_width"], sheet["frame_height"]) != (band["width"], band["height"]):
                raise ValueError(f"{name} no longer matches the road geometry")
            palettes.append(road_palette(band, stage, sheet["palette_colors"]))
        road.append({"palettes": palettes})
    backdrop = backdrop_layout(sheets["sky"]["frame_width"])
    maps = [build_map(None, name) for name in ("ensenada", "guadalupe", "ojos", "felipe")]
    stamp_routes(maps, {})
    generated = ROOT / "build/assets/generated"
    generated.mkdir(parents=True, exist_ok=True)
    emit_c_tables(road, backdrop, maps, generated)


def main() -> None:
    if sys.argv[1:] == ["--from-sheets"]:
        tables_from_sheets()
        return
    sprites: list[dict] = []
    road = [build_road(sprites, i) for i in range(4)]
    backdrop = build_backdrop(sprites)
    for i,name in enumerate(tour_art.NAMES):
        for j, (layer, pixels) in enumerate(zip(("sky", "coast", "ground"), tour_art.panorama(name))):
            sprites.append(emit(name+"_"+layer, pixels, (pixels.shape[1], pixels.shape[0]),
                                (0,0), 86+i*3+j, pick_palette(pixels), {"source":"tour_art.py"}))
    splash = build_splash(sprites)
    drivers = build_drivers(sprites)
    player = build_player(sprites)
    rivals = build_rivals(sprites)
    scenery = build_scenery(sprites)
    logo = build_logo(sprites)
    course_map = [build_map(sprites, name) for name in ("ensenada","guadalupe","ojos","felipe")]
    needle = build_needle(sprites)
    fix = build_fix(course_map)

    manifest = {
        "format": 2,
        "art_policy": {
            "mode": "bajanew_approved_originals",
            "note": "The approved raws under art/ and the hand-authored FIX "
                    "glyphs are combined with original procedural terrain and roadside sprites.",
            "native_resolution": "320x224",
            "resampling": "area_average_downscale_then_exact_palette_index",
        },
        "c_rom_bytes_per_chip": 4194304,
        "s_rom_bytes": 131072,
        "fix_source": "source/font.png",
        "fix_palette": FIX_PALETTE,
        "sprites": sprites,
    }
    write_json(ASSETS / "manifest.json", manifest)
    generated = ROOT / "build/assets/generated"
    generated.mkdir(parents=True, exist_ok=True)
    emit_c_tables(road, backdrop, course_map, generated)
    write_json(ROOT / "build/assets/CONVERSION.json", {
        "road": road, "backdrop": backdrop, "splash": splash, "drivers": drivers,
        "player": player, "rivals": rivals,
        "scenery": scenery, "logo": logo, "course_map": course_map, "needle": needle, "fix": fix,
        "sources": record["sources"], "sheets": record["sheets"],
    })
    columns = road[0]["on_screen_columns"]
    print(json.dumps({"sprites": len(sprites),
                      "road_columns_on_screen": columns,
                      "fix_glyphs": fix["glyphs"]}, sort_keys=True))


if __name__ == "__main__":
    main()
