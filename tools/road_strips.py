"""Build the perspective road band strips from the approved Ensenada plate.

The plate is a perspective view of a ground plane.  Rectifying it into a
top-down road texture and re-projecting that texture onto BAJANEW's own funnel
gives strips whose ruts, stones and shoulder wear are the approved artwork,
drawn at exactly the scale the projection expects.

Detail is depth dependent on purpose.  A metre of road near the camera crosses
the band in well under one frame, so near strips carry only what survives that
speed: the lengthwise ruts, the shoulder, and the colour of the surface.  Fine
speckle is kept for the middle distance, where it can actually be resolved.
"""
from __future__ import annotations

import re

import numpy as np
from PIL import Image

from bajaart import (FUNNEL_K, PLATE_K, PLATE_VX, PLATE_VY, RAW, ROAD_PHASES,
                     ROAD_PLATE, ROOT, STRIP_U_SPAN, TEX_LEN_M, TEX_U_SPAN, TEX_W,
                     VERGE_U, band_tables)

PLATE = ROAD_PLATE
ENVIRONMENT_PLATE = "ensenada-full-environment.png"

# The plate's own near row and the depth it stands for.  Everything else is
# derived, so the rectification is one fit with no hidden constants.
PLATE_DY_NEAR = 792.0
PLATE_NEAR_DEPTH = 3.5
PLATE_DEPTH_C = PLATE_DY_NEAR * PLATE_NEAR_DEPTH
# Lateral reach available before a sample leaves the plate.
PLATE_HALF_REACH = 570.0
# Length blended across the wrap so the texture tiles without a visible seam.
WRAP_BLEND_M = 4.0
# No pixel of the road surface may fall below this luminance, and anything
# already flat black becomes dirt rather than being scaled up from nothing.
SHADOW_FLOOR = 90.0
SHADOW_TONE = (70.0, 46.0, 26.0)
# The colour grade on the rectified surface: per-channel gain then a gamma
# lift of the midtones.
WARM_GAIN = (1.10, 1.02, 0.88)
WARM_GAMMA = 0.92


def _plate() -> np.ndarray:
    if PLATE.startswith("grok:"):
        path = ROOT / "art/raw/grok" / PLATE[5:]
    else:
        path = RAW / PLATE
    return np.array(Image.open(path).convert("RGB")).astype(np.float64)


def rectify_road_texture(rows: int = 384) -> tuple[np.ndarray, np.ndarray]:
    """Return (texture, depths) sampled top-down from the plate.

    Rows are spaced by the plate's own resolution, so the near end keeps the
    detail the plate actually holds instead of being averaged flat.
    """
    plate = _plate()
    height, width, _ = plate.shape
    total_len = TEX_LEN_M + WRAP_BLEND_M
    depths = PLATE_NEAR_DEPTH * np.exp(
        np.linspace(0.0, np.log((PLATE_NEAR_DEPTH + total_len) / PLATE_NEAR_DEPTH), rows))
    texture = np.zeros((rows, TEX_W, 3), dtype=np.float64)
    us = np.linspace(-TEX_U_SPAN, TEX_U_SPAN, TEX_W, endpoint=False) + TEX_U_SPAN / TEX_W

    for index, depth in enumerate(depths):
        dy_ideal = PLATE_DEPTH_C / depth
        # A sample that would leave the plate is taken from further up it
        # instead; only the deep off-road margin is affected.
        reach = PLATE_HALF_REACH / (PLATE_K * np.maximum(np.abs(us), 0.05))
        dy = np.minimum(dy_ideal, reach)
        y = np.clip(np.round(PLATE_VY + dy).astype(int), 0, height - 1)
        x = np.clip(np.round(PLATE_VX + us * PLATE_K * dy).astype(int), 0, width - 1)
        texture[index] = plate[y, x]

    # Sharpen the road edge.  The plate already changes here; lifting the
    # packed berm and dropping the loose dirt just beyond it makes the boundary
    # readable at 1x before the player crosses it.
    edge = np.abs(us)
    gain = np.ones_like(edge)
    gain[(edge >= 0.90) & (edge < 1.03)] = 1.20
    gain[(edge >= 1.03) & (edge < 1.24)] = 0.84
    texture *= gain[None, :, None]
    np.clip(texture, 0, 255, out=texture)

    # Lift the deepest shadows.  The plate's far verge carries near-black
    # scrub, and a strip's outer columns clamp onto it and smear it into solid
    # blocks; a sunlit Baja road has no true black in it anyway.  Hue is kept
    # and only the level is raised.
    luminance = texture.sum(axis=2) / 3.0
    # Blend toward the shadow tone rather than scaling: scaling a near-black
    # pixel with a faint blue cast turns it saturated blue.
    weight = np.clip((SHADOW_FLOOR - luminance) / SHADOW_FLOOR, 0.0, 1.0)[:, :, None]
    tone = np.array(SHADOW_TONE, dtype=np.float64)[None, None, :]
    texture = texture * (1.0 - weight) + tone * weight
    np.clip(texture, 0, 255, out=texture)

    # Warm the whole surface a little: sunlit Baja dirt reads orange-tan on
    # screen, and the plate as painted leans cool and dark once the haze and
    # the phase palettes have had their say.
    texture *= np.array(WARM_GAIN, dtype=np.float64)[None, None, :]
    texture = 255.0 * np.power(np.clip(texture / 255.0, 0.0, 1.0), WARM_GAMMA)
    np.clip(texture, 0, 255, out=texture)

    # Cross-fade the tail back over the head so v wraps cleanly.
    keep = int(np.searchsorted(depths, PLATE_NEAR_DEPTH + TEX_LEN_M))
    tail = rows - keep
    if tail > 4:
        blend = np.linspace(1.0, 0.0, tail)[:, None, None]
        head = texture[:tail]
        texture[:tail] = head * blend + texture[keep:keep + tail] * (1.0 - blend)
    return texture[:keep], depths[:keep]


def strip_geometry() -> list[dict]:
    """Pixel size of every band strip, tile aligned."""
    dy, half = band_tables()
    out = []
    for b in range(len(half)):
        dy0, dy1 = dy[b], dy[b + 1]
        rows = dy1 - dy0
        # Near bands carry the full verge with its rocks; middle bands stack
        # on the same scanlines and keep a narrower one.
        span = STRIP_U_SPAN if dy1 >= 48 else STRIP_U_SPAN * 0.82
        width = int(round(2.0 * span * FUNNEL_K * dy1))
        width = max(32, min(640, (width + 15) // 16 * 16))
        # Author tall enough that a downhill stretch never opens a seam.
        height = 32 if 7 <= b <= 10 or b == 18 else 16
        depth_far = 480.0 / dy0
        depth_near = 480.0 / dy1
        out.append({
            "band": b, "dy0": dy0, "dy1": dy1, "rows": rows,
            "width": width, "height": height,
            "tiles_x": width // 16, "tiles_y": height // 16,
            # A window straddles a partial column at each edge.
            "columns_on_screen": min(21, width // 16),
            "depth_span_m": round(depth_far - depth_near, 3),
            "depth_mid_m": round(480.0 / ((dy0 + dy1) / 2.0), 3),
            "phases": ROAD_PHASES if stripe_shifts()[b] else 1,
        })
    return out


def stripe_shifts() -> list[int]:
    """Per-band surface phase wavelength, read from the gameplay core."""
    text = (ROOT / "src/sim.c").read_text(encoding="utf-8")
    match = re.search(r"const uint8_t baja_band_stripe_shift\[[^\]]*\] = \{([^}]*)\}", text)
    if not match:
        raise SystemExit("cannot find baja_band_stripe_shift in src/sim.c")
    return [int(v) for v in match.group(1).replace("\n", " ").split(",") if v.strip()]


# A single value ramp across the funnel keeps the tyre tracks continuous
# as they pass from one hardware strip to the next.
SAND = np.array([
    (49, 32, 32), (73, 40, 32), (90, 49, 32), (107, 57, 32),
    (123, 65, 33), (140, 74, 33), (157, 90, 41), (173, 99, 41),
    (189, 115, 49), (206, 132, 58), (222, 148, 66), (230, 165, 82),
    (239, 181, 99), (247, 197, 123), (255, 222, 156)
], dtype=np.int32)


def gravel(texture: np.ndarray, depths: np.ndarray, stage: int) -> np.ndarray:
    """Wrap the rectified dirt with world-space ruts and clusters of scree.

    One texel is 2cm across by 5cm long. Longitudinal detail is prefiltered
    at projection, so the horizon does not shimmer at race pace.
    """
    rng = np.random.default_rng(8106 + stage * 197)
    z, x = np.mgrid[0:320, 0:1024]
    angle = z * (2 * np.pi / 320)
    u = (x - 512) / 200
    edge = np.abs(u)
    q = u + .039 * np.sin(angle + u * 3) + .012 * np.sin(angle * 3 - u * 10)
    row = np.searchsorted(depths, depths[0] + (z % 160) / 20).clip(0, len(depths)-1)
    col = ((u / TEX_U_SPAN + 1) * TEX_W / 2).astype(int)
    raw = texture[row, col].mean(axis=-1)
    grit = rng.normal(0, 1, x.shape)
    streaks = sum(np.roll(grit, i, axis=0) for i in range(8)) * .29
    v = 9.8 + np.clip((raw - 145) * .014, -1.3, 1.2)
    v += .38 * np.cos(angle * 2 + 4 * u) + .32 * np.sin(angle * 4 + 9 * u)
    v += .72 * streaks + .54 * grit
    if stage == 1:  # packed red earth, woven ruts and scattered leaf litter
        q += .037 * np.sin(angle * 2 - u*4)
        v += .53*np.sin(7*u+np.sin(3*angle)) + .52*(grit>1.35)
    elif stage == 2:  # stony high country, reflective limestone chips
        v += .38*grit + 2.1*(grit>1.36)
        q -= .023*np.sin(4*angle+u*8)
    elif stage == 3:  # corrugated sand, broad shallows between tyre channels
        v += .56*np.sin(angle*13 + np.cos(u*4)) - .25*grit
        q += .02*np.cos(angle*3)
    grooves = [(-.79, -.54, -.15, .14, .46, .76), (-.74,-.5,-.21,.22,.53,.78),
               (-.82, -.48, -.34, .07, .4, .74), (-.65, -.59, -.17, .16, .59, .65)]
    for rut in grooves[stage]:
        d = np.abs(q - rut)
        v -= 2.65 * np.exp(-((d / .052) ** 2))
        v += .88 * np.exp(-(((d - .058) / .018) ** 2))
        v -= .95 * (d < .009)
    # Old tyre marks cross the racing line. Use the same coordinates
    # as the grooves, including at the seam in the 16 m texture loop.
    arc = u - .33*np.sin(angle-.43*stage)
    for path in (-.26,.26):
        dt = arc - path
        tread = (np.cos(angle*28 + dt*120) > .3) & (np.abs(dt)<.038)
        v -= (.74+np.sin(angle)*.65) * (np.exp(-(dt/.042)**2) + tread)
    berm = edge + .012 * np.cos(angle * 4) + .013 * streaks
    v += (berm > .91) * 1.15
    v -= (berm > .97) * 3.5
    v = np.where(berm > 1.03, 4.6 + 1.65 * streaks + 1.95 * grit, v)
    # A broken lip catches sunlight on the safe side of the loose gravel.
    v += (np.abs(berm-.935)<.017) * (1.75+.86*np.cos(angle*8))
    v -= (np.abs(berm-1.015)<.024) * 1.3
    for _ in range(2100):
        cx = rng.integers(6, 1018)
        cy = rng.integers(3, 317)
        r = int(rng.integers(1, 6 if abs(cx-512) > 202 else 3))
        v[cy:cy+2, cx-r:cx+r] -= 3.7
        v[cy-1:cy, cx-r+1:cx+r] += 3.0
    return v.clip(0, 14)


def render_strip(surface: np.ndarray, geometry: dict, stage: int) -> np.ndarray:
    width, height = geometry["width"], geometry["height"]
    dy0, dy1 = geometry["dy0"], geometry["dy1"]
    dy = dy0 + (dy1 - dy0) * (np.arange(height) + .5) / height
    u = (np.arange(width) - (width - 1) / 2)[None, :] / (FUNNEL_K * dy[:, None])
    column = np.rint(512 + u * 200).astype(int).clip(0, 1023)
    steps = np.arange(ROAD_PHASES)[:, None, None] * (320 // ROAD_PHASES)
    depth = 480.0 / dy[None, :, None]
    row = np.rint(depth * 20 + steps).astype(int) % 320
    blur = int(np.clip(geometry["depth_span_m"] * 16 / geometry["rows"], 1, 48))
    smooth = sum(np.roll(surface, i - blur//2, axis=0) for i in range(blur)) / blur
    # Far gravel shares a broader highlight than the near stones.
    value = smooth[row, column] * .7 + surface[row, column] * .30
    if stage == 2:
        # Cool shoulders with a warmer driving lane under the light beam.
        value = np.clip(value - np.maximum(0, np.abs(u) - .68) * 6, 0, 14)
    alpha = np.abs(u) < (1.43 + .037 * value)
    return np.concatenate([SAND[np.rint(value).astype(int)],
                           alpha[..., None] * 255], axis=3).reshape(-1, width, 4)


def build_sheets(stage=0) -> tuple[list[tuple[str, np.ndarray, dict]], dict]:
    texture, depths = rectify_road_texture()
    surface = gravel(texture, depths, stage)
    sheets = [(f"road{g['band']:02d}", render_strip(surface, g, stage), g)
              for g in strip_geometry()]
    report = {
        "plate": PLATE,
        "vanishing_point": [PLATE_VX, PLATE_VY],
        "half_width_pixels_per_row": PLATE_K,
        "near_depth_m": PLATE_NEAR_DEPTH,
        "texture_rows": int(len(depths)),
        "texture_columns": TEX_W,
        "base_texture_length_m": TEX_LEN_M,
        "travel_length_m": 16.0,
        "surface_seed": 8106 + stage * 197,
        "lateral_span_road_half_widths": TEX_U_SPAN,
        "strip_span_road_half_widths": STRIP_U_SPAN,
        "shadow_floor": SHADOW_FLOOR,
        "shadow_tone": list(SHADOW_TONE),
        "warm_gain": list(WARM_GAIN),
        "warm_gamma": WARM_GAMMA,
        "bands": [dict(g) for g in strip_geometry()],
    }
    return sheets, report
