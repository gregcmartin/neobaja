"""Compile the pinned Forge68 sheets and transpose road maps for the LSPC."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdk/forge68/tools"))
import ngasset
import tour_polish

# The shipping sheets already contain their exact hardware colours. Avoid
# searching a 15-colour palette for each of several million identical pixels.
nearest = ngasset.nearest_color
metadata = ngasset.write_c_metadata


class DirectTiles(ngasset.TileStore):
    """Spend ROM to give every frame the same unflipped attributes."""

    def intern(self, tile):
        if tile in self.lookup:
            self.exact_reuses += 1
        else:
            self.lookup[tile] = len(self.tiles)
            self.tiles.append(tile)
        return ngasset.TileReference(self.lookup[tile], 0)


def exact(rgb, palette):
    try:
        return palette.index(rgb) + 1
    except ValueError:
        return nearest(rgb, palette)


def quality(image, palette):
    """Compute the SDK's colour error once per unique RGBA value."""
    import math

    colors = set()
    total = pixels = soft = maximum = 0
    hardware = [ngasset.neo_rgb(ngasset.neo_color(c)) for c in palette]
    for count, value in image.getcolors(image.width * image.height):
        if value[3] not in (0, 255):
            soft += count
        if value[3] < 128:
            continue
        color = value[:3]
        colors.add(color)
        match = hardware[exact(color, palette) - 1]
        error = sum((a - b) ** 2 for a, b in zip(color, match))
        maximum = max(maximum, error)
        total += count * error
        pixels += count
    return (
        len(colors),
        soft,
        round(math.sqrt(total / max(1, pixels) / 3), 3),
        math.ceil(math.sqrt(maximum / 3)),
    )


def moonlit(slot, rgb):
    # Reflective arrows, brake lights and marker lamps keep their own light.
    r, g, b = rgb
    if (r > 180 and g < 85) or (slot == 46 and r > 155):
        return (255, g, b)
    if slot in (4, 5, 6, 7, 24, 110):
        return (int(0.80 * r), int(0.87 * g), min(255, int(1.08 * b + 0.22 * g + 10)))
    if slot in (8, 25, 27, 60):
        return (int(0.69 * r), int(0.78 * g), min(255, int(0.85 * b + 0.44 * r + 15)))
    return (int(0.38 * r), int(0.46 * g), min(255, int(0.51 * b + 0.38 * r + 22)))


def with_road_maps(output, assets, palette, events):
    metadata(output, assets, palette, events)
    # Compile shared daylight sprites into cool night palettes. Preserve the
    # original entries so backing out or retrying never accumulates a tint.
    slots = (4, 5, 6, 7, 24, 27, 40, 41, 42, 43, 46, 47, 48, 54, 55, 56, 57, 58, 60, 110)
    colors = {a.palette_index: a.palette for a in assets}
    with (output / "assets.c").open("a") as out:
        print("void bajanew_set_moonlight(uint8_t enabled) {", file=out)
        for slot in slots:
            words = [0x8000] + [ngasset.neo_color(moonlit(slot, c)) for c in colors[slot]]
            literals = ",".join(hex(w) for w in words)
            print(f"    static const uint16_t night_{slot}[16] = {{{literals}}};", file=out)
            print(
                f"    ng_platform_palette_load({slot}, enabled ? night_{slot} : ng_palette_{slot});",
                file=out,
            )
        print("}", file=out)
        # Dust follows the local geology even on a direct stage selection.
        # This also restores the coast on a return from any results screen.
        print("void bajanew_dust_palette(uint8_t stage) {", file=out)
        print("    static const uint16_t dust[4][16] = {", file=out)
        dust = [
            colors[8],
            [
                tuple(bytes.fromhex(v))
                for v in "47122b 7e3035 9f3f30 c25531 d77139 eb8c50 ffb665 ffe5ab".split()
            ],
            [moonlit(8, c) for c in colors[8]],
            [
                tuple(bytes.fromhex(v))
                for v in "763324 993f1e be5621 de7f2c eda73e ffc859 ffde83 fffff0".split()
            ],
        ]
        for ramp in dust:
            words = [0x8000] + [ngasset.neo_color(c) for c in ramp]
            print("        {" + ",".join(map(hex, words)) + "},", file=out)
        print("    };", file=out)
        for slot in (8, 25):
            print(f"    ng_platform_palette_load({slot}, dust[stage]);", file=out)
        print("}", file=out)
        # Local reflections change ink, leaving all tilemaps in place. Ramp
        # entries 11..13 are the sea blues / lamps in the two horizon banks.
        print("void bajanew_glint(uint8_t stage, uint8_t phase) {", file=out)
        for slot, stage, gain in ((29, 0, (0.06, 0.10, 0.20)), (90, 2, (0.15, 0.42, 0.20))):
            print(f"    static const uint16_t light_{slot}[8][16] = {{", file=out)
            for phase in range(8):
                glow = [0, 0.5, 1, 0.5, 0, -0.5, -1, -0.5]
                ramp = colors[slot].copy()
                for i, k in enumerate(gain):
                    scale = 1 + k * glow[(phase + 3 * i) % 8]
                    ramp[i + 10] = tuple(min(255, round(c * scale)) for c in ramp[i + 10])
                words = [0x8000] + [ngasset.neo_color(c) for c in ramp]
                print("        {" + ",".join(map(hex, words)) + "},", file=out)
            print("    };", file=out)
            print(
                f"    if (stage == {stage}) ng_platform_palette_load({slot},light_{slot}[phase]);",
                file=out,
            )
        print("}", file=out)
    # SCB1 words at the same height in adjacent columns are 64 words
    # apart. Store them consecutively in program ROM for a single burst.
    with (output / "road_maps.inc").open("w") as out:
        roads = [a for a in assets if a.name.startswith("road")]
        for a in roads:
            print(f"static const uint16_t {a.name}_map[] = {{", file=out)
            for frame in a.frames:
                for y in range(a.height_tiles):
                    row = frame[y :: a.height_tiles]
                    assert all(r.tile < 65536 and r.flags == 0 for r in row)
                    print(",".join(str(r.tile) for r in row) + ",", file=out)

            print("};", file=out)
        print(
            "static const uint16_t *const road_map[BAJA_STAGE_COUNT * BAJA_ROAD_BANDS] = {",
            file=out,
        )
        print(",".join(a.name + "_map" for a in roads) + "};", file=out)


if __name__ == "__main__":
    ngasset.TileStore = DirectTiles
    ngasset.nearest_color = exact
    ngasset.image_quality = quality
    ngasset.write_c_metadata = with_road_maps
    manifest = tour_polish.prepare(ROOT / "assets", ROOT / "build/assets/polished")
    print(json.dumps(ngasset.compile_manifest(manifest, ROOT / "build/assets/generated")))
