# Baja Tour announcer

These seven mono 24 kHz PCM lines were synthesized locally with
[Kokoro-82M v1.0](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/tree/1939ad2a8e416c0acfeecc08a694d14ef25f2231)
using the full ONNX model on CPU. The style is a blend of 66% `am_fenrir`
and 34% `am_michael`. Speed is 0.96. The source WAVs are included so
rebuilding the ROM requires no speech model or network access.

| Spoken line | Phoneme input | Trigger |
| --- | --- | --- |
| Max! | `mˈæks!` | Max highlighted |
| Cruz! (sounds like “Cruise”) | `kɹˈuz!` | Cruz highlighted |
| Let's go! | `lˈɛts ɡˈO!` | Green light on every stage |
| First place! | `fˈɜɹst plˈAs!` | Finish in first |
| Second place! | `sˈɛkənd plˈAs!` | Finish in second |
| Third place! | `θˈɜɹd plˈAs!` | Finish in third |
| Fourth place! | `fˈɔɹθ plˈAs!` | Finish in fourth |

For each line, the tokenizer maps characters to IDs between two zero
tokens. The style row uses the phoneme string length before padding.
Leading and trailing silence were trimmed at 0.006 amplitude with 16 ms
of lead and 18 ms of tail retained. The second-place take was peak-normalized to fit PCM16.
The build applies EQ, compression and a short room reflection. Each finish
call shares a sample with the crowd. See `tools/race_sfx.py` for processing
and `tools/make_audio.py` for the V-ROM layout.
