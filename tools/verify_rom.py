#!/usr/bin/env python3
"""Static release checks for the BAJANEW cartridge set.

BAJANEW authors no static Forge68 scenes, so the SDK's scene budget gate does
not apply and is deliberately not reported here.  The sprite budget is measured
instead from a real run of the game's own renderer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FAILURES: list[str] = []


def require(condition: bool, message: str) -> None:
    if not condition:
        FAILURES.append(message)


def check_samples(rom: Path, audio: dict) -> None:
    """Validate the actual V-ROM bytes, including both halves of every loop."""
    with zipfile.ZipFile(rom) as archive:
        data = archive.read("213-v1.v1") + archive.read("213-v2.v2")
    occupied = set()
    by_name = {}
    for sample in audio["samples"]:
        name = sample["name"]
        first, last = sample["start_page"], sample["end_page"]
        require(first >= 0 and first <= last < len(data) // 256, f"invalid range for {name}")
        require(first // 4096 == last // 4096, f"{name} crosses a 1 MiB window")
        pages = range(first, last + 1)
        require(occupied.isdisjoint(pages), f"overlap at {name}")
        occupied.update(pages)
        blob = data[first * 256:(last + 1) * 256]
        require(len(blob) == sample["size"] == sample["pages"] * 256, f"wrong length for {name}")
        require(hashlib.sha256(blob).hexdigest() == sample["encoded_sha256"], f"bad audio data for {name}")
        by_name[name] = sample
    require(len(occupied) * 256 == audio["bytes_used"], "sample byte count mismatch")
    require(len(audio["songs"]) == 9, "missing theme")
    for i, song in enumerate(audio["songs"]):
        name = song["name"]
        left, right = (by_name[name + side] for side in (" L", " R"))
        require(song["command"] == 0x21 + i, f"{name} is in the wrong command slot")
        require(left["pages"] == song["pages"] == right["pages"], f"{name} has unequal sides")
        require(left["encoded_sha256"] != right["encoded_sha256"], f"{name} collapsed to mono")
    require(len(audio["effects"]) == 32, "incomplete effect table")
    for index, name in ((5, "lets_go"), (10, "cruz"), (12, "max")):
        require(audio["effects"][index] == name and by_name[name]["channel"] == 2,
                f"incorrect announcer mapping for {name}")
    for index, name in ((8, "first"), (9, "second"), (28, "third"), (29, "fourth")):
        require(audio["effects"][index] == name and by_name[name]["channel"] == 5,
                f"wrong finish announcement for {name}")
    for name in audio["effects"]:
        require(by_name[name]["channel"] in {2, 3, 5}, f"{name} would cut off music or exhaust")
    require(audio["exhaust_bands"] == 16 and
            len({by_name[f"motor_{band}"]["pages"] for band in range(16)}) == 1,
            "exhaust samples need a common loop period")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rom-dir", type=Path, required=True)
    parser.add_argument("--elf", type=Path, required=True)
    parser.add_argument("--asset-report", type=Path, required=True)
    parser.add_argument("--audio-report", type=Path, required=True)
    parser.add_argument("--render-report", type=Path, required=True)
    parser.add_argument("--size-tool", default="m68k-elf-size")
    args = parser.parse_args()

    rom = args.rom_dir / "neodrift.zip"
    require(rom.is_file(), "cartridge zip is missing")
    if rom.is_file():
        with zipfile.ZipFile(rom) as archive:
            sizes = {"p1": 2048, "s1": 128, "m1": 128, "v1": 2048,
                     "v2": 2048, "c1": 4096, "c2": 4096}
            expected = {f"213-{k}.{k}": v * 1024 for k, v in sizes.items()}
            regions = {item.filename: item.file_size for item in archive.infolist()}
            require(regions == expected and len(archive.infolist()) == len(sizes),
                    "unexpected cartridge regions or sizes")
            require(archive.testzip() is None, "corrupt cartridge region")

    assets = json.loads(args.asset_report.read_text(encoding="utf-8"))
    require(assets["c_bytes_used_per_chip"] <= assets["c_bytes_capacity_per_chip"],
            "sprite data exceeds the C-ROM budget")
    palettes: dict[int, str] = {}
    for asset in assets["assets"]:
        require(asset["soft_alpha_pixels"] == 0,
                f"{asset['name']} ships soft alpha")
        require(asset["opaque_colors"] <= 15,
                f"{asset['name']} exceeds fifteen opaque colours")
        palettes.setdefault(asset["palette"], asset["name"])
    require(len(palettes) >= 10, "the scene collapsed onto too few palettes")
    by_name = {item["name"]: item for item in assets["assets"]}
    # Frame counts and strip dimensions are indexed directly by game.c.
    # Check the final compiler report, including generated animation sheets.
    for name, count in {
        "player": 60, "cruz_buggy": 60, "driver_max": 5, "driver_cruz": 5,
        "spray": 8, "plume": 3, "impact": 8, "shadow": 9,
        "logo": 23, "panel": 4, "medal": 32, "cup": 32,
        "helicopter": 4, "hawks": 8, "searchlight": 8,
        "flag": 4, "beacon": 4, "crowd_big": 4,
    }.items():
        require(by_name.get(name, {}).get("frames") == count,
                f"unexpected animation length for {name}")
    for prefix in ("", "valle_", "ojos_", "felipe_"):
        for layer, width, height in (("sky", 736, 48), ("coast", 1344, 32), ("ground", 736, 144)):
            name = prefix + layer
            info = by_name.get(name, {})
            require((info.get("width_pixels"), info.get("height_pixels")) == (width, height),
                    f"unexpected strip dimensions in {name}")
    roads = [a for a in assets["assets"] if a["name"].startswith("road")]
    road_bands = len(roads)
    require(road_bands == 4 * 19 and all(a["frames"] == 32 for a in roads),
            "all four sets of 19 road bands must each have all 32 travel phases")
    tables = (ROOT / "build/assets/generated/bajanew_assets.c").read_text(encoding="utf-8")
    for table in ("bajanew_road_palette", "bajanew_road_shade"):
        words = tables.split(table, 1)[1].split("};", 1)[0]
        pairs = re.findall(r"\{\{([^}]*)\},\s*\{([^}]*)\}\}", words)
        require(len(pairs) == road_bands, f"{table} needs both phases for every band")
        require(all(a.strip() != b.strip() for a, b in pairs),
                f"{table} contains a missing surface phase")

    audio = json.loads(args.audio_report.read_text(encoding="utf-8"))
    require(audio["passed"], "audio content report failed")
    if rom.is_file() and not FAILURES:
        check_samples(rom, audio)

    render = json.loads(args.render_report.read_text(encoding="utf-8"))
    require(render["dropped_columns"] == 0, "the renderer dropped sprite columns")
    require(render["dropped_commands"] == 0, "the renderer dropped draw commands")
    require(render["overloaded_scanlines"] == 0, "a scanline exceeded its column budget")
    require(render["active_columns"] <= render["column_capacity"],
            "the sprite table overflowed")
    require(render["peak_scanline_columns"] <= render["scanline_capacity"],
            "peak scanline pressure exceeded the hardware contract")
    require(render["moving_frames"] > 400, "the run never moved")
    require(render["offroad_frames"] > 0, "the run never left the road")
    require(render["far_road_x"][1] - render["far_road_x"][0] >= 40,
            "the distant road never swung with a bend")
    require(render["far_road_y"][1] - render["far_road_y"][0] >= 8,
            "the distant road never rose or fell with the terrain")
    require(render["phases_seen"] & 0x1f == 0x1f,
            "the run did not pass through splash, title, select, countdown and race")

    if args.elf.is_file():
        try:
            size = subprocess.run([args.size_tool, str(args.elf)],
                                  capture_output=True, text=True, check=True)
            print(size.stdout.strip())
        except (OSError, subprocess.CalledProcessError) as error:
            FAILURES.append(f"could not size the ELF: {error}")
    else:
        FAILURES.append("linked ELF is missing")

    if FAILURES:
        for failure in FAILURES:
            print(f"FAIL: {failure}", file=sys.stderr)
        raise SystemExit(1)
    print(f"PASS: cartridge set verified "
          f"({assets['unique_tiles']} tiles, "
          f"{render['active_columns']}/{render['column_capacity']} columns, "
          f"peak {render['peak_scanline_columns']}/{render['scanline_capacity']} "
          f"on line {render['peak_scanline']})")


if __name__ == "__main__":
    main()
