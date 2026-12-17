"""Render the original score and effects into two YM2610 V chips."""

from __future__ import annotations

import hashlib
import json
import struct
import sys
from pathlib import Path

import ngsong
import numpy as np
import race_sfx
from scipy.io import wavfile
from voices import HZ

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sdk/forge68/tools"))
from ngaudio import ADPCM_A_ADJUST, ADPCM_A_STEPS

OUT = ROOT / "build/audio"
GEN = OUT / "gen"
PAGE = 256
BANK_PAGES = 4096
CHIP = 2 * BANK_PAGES * PAGE


def compress(raw):
    """Quantize against reconstructed 12-bit samples. Round the whole
    delta at once to match the chip, and never let its accumulator wrap."""
    # Each table entry stores a signed sample delta and the next step.
    levels = []
    for i, step in enumerate(ADPCM_A_STEPS):
        levels.append(
            [(min(48, max(0, i + ADPCM_A_ADJUST[k])), (2 * k + 1) * step // 8) for k in range(8)]
        )
    src = np.rint(raw * 2047).astype(np.int16)
    src = np.pad(src, (0, (-len(src)) % 512))
    pcm = src.tolist()
    nyb = bytearray(len(pcm))
    step = predictor = 0
    for i, target in enumerate(pcm):
        diff = target - predictor
        k = min(7, abs(diff) * 4 // ADPCM_A_STEPS[step])
        options = levels[step]
        step, delta = options[k]
        if diff < 0:
            delta = -delta
            k += 8
        if not -2048 <= predictor + delta <= 2047:
            raise ValueError("ADPCM predictor overflow")
        predictor += delta
        pcm[i] = predictor
        nyb[i] = k
    n = np.frombuffer(nyb, dtype=np.uint8)
    encoded = ((n[::2] << 4) | n[1::2]).tobytes()
    reconstructed = np.asarray(pcm, dtype=float)
    snr = 10 * np.log10(
        np.mean(src.astype(float) ** 2) / max(1.0e-6, np.mean((src - reconstructed) ** 2))
    )
    return encoded, round(float(snr), 2)


def emit_bytes(buf):
    return [
        "        .db " + ", ".join(f"0x{x:02x}" for x in buf[i : i + 12])
        for i in range(0, len(buf), 12)
    ]


def build():
    GEN.mkdir(parents=True, exist_ok=True)
    wav = OUT / "score"
    wav.mkdir(exist_ok=True)
    clips = {}
    records = {}

    def store(name, x):
        data, snr = compress(x)
        clips[name] = data
        records[name] = {
            "name": name,
            "size": len(data),
            "pages": len(data) // PAGE,
            "snr_db": snr,
            "encoded_sha256": hashlib.sha256(data).hexdigest(),
        }

    songs = []
    for i, (name, bpm, bars) in enumerate(ngsong.SONGS):
        pcm = ngsong.render(i)
        assert pcm.shape[1] == 2 and len(pcm) % 512 == 0
        wavfile.write(wav / f"{i + 1:02} {name}.wav", round(HZ), np.rint(pcm * 32767).astype("<i2"))
        for j, side in enumerate("LR"):
            store(name + " " + side, pcm[:, j])
        songs.append(
            {
                "name": name,
                "command": i + 0x21,
                "bpm": bpm,
                "bars": bars,
                "pages": len(pcm) // 512,
                "length": round(len(pcm) / HZ, 3),
                "loop": i not in (4, 6),
                "correlation": round(float(np.corrcoef(pcm.T)[0, 1]), 3),
            }
        )
    for name, ch, level, pan in race_sfx.CUES:
        store(name, race_sfx.render(name))
        records[name].update(channel=ch, level=level, pan=pan)

    for band in range(16):
        store(f"motor_{band}", race_sfx.exhaust(band))

    # ADPCM-A cannot carry into the next 1 MiB address window. Music
    # halves need equal duration but can live in different windows.
    free = [BANK_PAGES] * 4
    image = bytearray(CHIP * 2)
    for name, data in sorted(clips.items(), key=lambda item: -len(item[1])):
        n = len(data) // PAGE
        bank = max(range(4), key=free.__getitem__)
        if free[bank] < n:
            raise ValueError(f"Cannot fit {name} ({n} pages). Remaining {free}")
        page = (bank + 1) * BANK_PAGES - free[bank]
        free[bank] -= n
        image[page * PAGE : page * PAGE + len(data)] = data
        records[name].update(start_page=page, end_page=page + n - 1)

    def addresses(name):
        info = records[name]
        return struct.pack("<HH", info["start_page"], info["end_page"])

    # Stereo tracks: two pairs of inclusive start/end pages, repeat
    # interval and padding to a 16-byte record. Key both sides together.
    asm = ["; Generated from the V-ROM allocations.", "tracks:"]
    for song in songs:
        name = song["name"]
        ticks = song["pages"] * 3 if song["loop"] else 0
        asm += emit_bytes(
            addresses(name + " L") + addresses(name + " R") + struct.pack("<H", ticks) + bytes(6)
        )
    asm += ["effect_table:"]
    for name, ch, level, pan in race_sfx.CUES:
        asm += emit_bytes(bytes((1 << ch, level | (pan << 6))) + addresses(name))
    asm += ["exhaust_table:"]
    for band in range(16):
        asm += emit_bytes(addresses(f"motor_{band}"))
    asm += ["EXHAUST_TICKS = " + str(race_sfx.EXHAUST_PAGES * 3)]
    # Two frequency pairs per step. Exhaust and intake have independent
    # ratios, so the sound changes colour as the engine climbs.
    asm += ["engine_pitch_table:"]
    for step in range(64):
        f = race_sfx.motor_hz(step)
        for ratio in (1, 1.508):
            block = 2 if ratio == 1 else 3
            fn = round(f * ratio * 144 * (1 << 20) / 8000000 / (1 << (block - 1)))
            asm += emit_bytes(bytes([(block << 3) | (fn >> 8), fn & 255]))
    # Bank B, channels 1 and 2. Operator order on the bus is 1,3,2,4.
    patches = [
        ([0x01, 0x13, 0x02, 0x24], [0x14, 0x1C, 0x09, 0x15], 0x2C),
        ([0x02, 0x14, 0x01, 0x23], [0x1A, 0x24, 0x14, 0x20], 0x24),
    ]
    # Use instant attack. The driver controls the envelope with total level.
    patch = []
    for offset, (mul, tl, algo) in enumerate(patches, 1):
        for base, vals in [
            (0x30, mul),
            (0x40, tl),
            (0x50, [0x1F] * 4),
            (0x60, [0] * 4),
            (0x70, [0] * 4),
            (0x80, [0x0F] * 4),
            (0x90, [0] * 4),
        ]:
            for j, v in enumerate(vals):
                patch += [base + offset + j * 4, v]
        patch += [0xB0 + offset, algo, 0xB4 + offset, 0xC0]
    asm += ["motor_patch:"] + emit_bytes(bytes(patch + [0]))
    (OUT / "songdata.s").write_text("\n".join(asm) + "\n")
    (GEN / "v1.bin").write_bytes(image[:CHIP])
    (GEN / "v2.bin").write_bytes(image[CHIP:])
    used = sum(map(len, clips.values()))
    result = {
        "passed": True,
        "bytes_used": used,
        "rate": HZ,
        "free_pages": free,
        "exhaust_bands": 16,
        "songs": songs,
        "effects": [c[0] for c in race_sfx.CUES],
        "samples": list(records.values()),
    }
    (GEN / "audio_report.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        f"Audio: {len(songs)} stereo cues, {len(race_sfx.CUES)} effects, {used:,}/{len(image):,} bytes"
    )


if __name__ == "__main__":
    build()
