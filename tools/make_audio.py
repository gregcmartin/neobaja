#!/usr/bin/env python3
"""Synthesise BAJANEW's sample content and compile it into the V-ROM.

Every sample is generated deterministically here - contact
and crash noise, the landing thump, the countdown beeps - then encoded by the
SDK's ADPCM compiler.  Nothing is recorded from a third party.
"""
from __future__ import annotations

import json
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sdk/forge68/tools"))
import ngaudio  # noqa: E402

RATE = 18518
OUT = ROOT / "build/audio"
WAV = OUT / "wav"

# Command numbers shared with the driver and the game.
EFFECT_BASE = 0x10


def normalise(pcm: list[float], peak: float) -> list[int]:
    top = max(1e-6, max(abs(v) for v in pcm))
    return [int(round(v / top * peak * 32767)) for v in pcm]


def noise_burst(seconds: float, decay: float, seed: int, lowpass: int = 1,
                thump_hz: float = 0.0, thump_gain: float = 0.0) -> list[int]:
    rng = random.Random(seed)
    count = int(RATE * seconds)
    raw = [rng.random() * 2 - 1 for _ in range(count)]
    if lowpass > 1:
        acc = 0.0
        smooth = []
        for v in raw:
            acc += (v - acc) / lowpass
            smooth.append(acc)
        raw = smooth
    out = []
    for i, v in enumerate(raw):
        t = i / RATE
        env = math.exp(-t * decay)
        sample = v * env
        if thump_gain > 0.0:
            sample += thump_gain * math.exp(-t * decay * 1.5) * math.sin(2 * math.pi * thump_hz * t)
        out.append(sample)
    return normalise(out, 0.9)


def tone(seconds: float, hz: float, attack: float = 0.004, release: float = 0.03) -> list[int]:
    count = int(RATE * seconds)
    out = []
    for i in range(count):
        t = i / RATE
        env = min(1.0, t / attack) * min(1.0, (seconds - t) / release)
        out.append(env * (0.8 * math.sin(2 * math.pi * hz * t) + 0.2 * math.sin(2 * math.pi * hz * 2 * t)))
    return normalise(out, 0.8)


def motor_sweep(seconds: float, overtaking: bool) -> list[int]:
    """Pitch bend from an adjacent exhaust, or a rising intake under boost."""
    rng = random.Random(82)
    signal = []
    phase = hiss = 0.0
    for i in range(int(seconds * RATE)):
        u = i / (seconds * RATE)
        hz = 108 + 140 / (1 + math.exp(18 * (u - .48))) if overtaking else 88 + 210 * u
        phase += 2 * math.pi * hz / RATE
        hiss += (rng.uniform(-1, 1) - hiss) * (.23 + .16 * u)
        env = math.sin(math.pi * u) ** (3 if overtaking else .75)
        motor = math.sin(phase) + .44 * math.sin(phase * 2) + .19 * math.sin(phase * 5)
        signal.append(env * (motor + (1.4 if overtaking else 3.0) * hiss))
    return normalise(signal, .80)


def chime(notes: list[int], seconds: float) -> list[int]:
    """Short two-voice arpeggios for menus, charging and the chequered flag."""
    out = []
    for n, midi in enumerate(notes):
        duration = seconds * (2.4 if n == len(notes) - 1 else 1)
        hz = 440 * 2 ** ((midi - 69) / 12)
        for i in range(int(RATE * duration)):
            t = i / RATE
            env = min(t * 230, 1) * (1 - t / duration) ** 1.35
            w = 2 * math.pi * hz * t
            out.append(env * (math.sin(w) + .33 * math.sin(1.5 * w) + .2 * math.sin(2 * w)))
    return normalise(out, .64)


EFFECTS = [
    ("contact", lambda: noise_burst(0.16, 22.0, 11, lowpass=2, thump_hz=140.0, thump_gain=0.6)),
    ("crash", lambda: noise_burst(0.38, 9.0, 13, lowpass=3, thump_hz=60.0, thump_gain=0.9)),
    ("skid", lambda: noise_burst(0.32, 8.0, 17, lowpass=6)),
    ("land", lambda: noise_burst(0.14, 26.0, 19, lowpass=8, thump_hz=70.0, thump_gain=1.0)),
    ("beep", lambda: tone(0.09, 880.0)),
    ("go", lambda: tone(0.28, 1318.5)),
    ("boost", lambda: motor_sweep(1.10, False)),
    ("pass", lambda: motor_sweep(.48, True)),
    ("winner", lambda: chime([69, 73, 76, 81, 76, 78, 81, 85], .126)),
    ("finish", lambda: chime([76, 73, 69, 64, 69], .145)),
    ("choose", lambda: chime([71, 76], .044)),
    ("charged", lambda: chime([76, 81, 88], .055)),
]


def main() -> None:
    WAV.mkdir(parents=True, exist_ok=True)
    samples = []
    for index, (name, make) in enumerate(EFFECTS):
        ngaudio.write_wav(WAV / f"{name}.wav", make(), RATE)
        samples.append({"name": name, "codec": "adpcm_a", "source": f"wav/{name}.wav",
                        "sample_rate_hz": RATE, "command": EFFECT_BASE + index})
    manifest = {"format_version": 1, "v_rom_bytes": 524288, "samples": samples,
                "synth_commands": {"stop_all": 2, "music_stop": 0x20, "music_ensenada": 0x21,
                                   "engine_off": 0x30}}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    report = ngaudio.compile_manifest(OUT / "manifest.json", OUT / "gen")
    print(f"AUDIO PASS: {len(report['samples'])} samples, {report['bytes_used']} V-ROM bytes")


if __name__ == "__main__":
    main()
