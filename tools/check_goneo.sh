#!/bin/sh
# Use goneo's own cartridge loader, input ports, video and YM2610 emulation.
set -eu
cd "$(dirname "$0")/.."
core="${GONEO_DIR:-$HOME/Desktop/goneogeo}"
bios="${GONEO_BIOS:-$HOME/Downloads/neogeo.zip}"
if [ ! -s "$bios" ]; then bios=""; fi
rom="$PWD/build/native/roms/neodrift.zip"
dest="${BAJA_OUTPUT:-$PWD/build/goneo/evidence}"
mkdir -p "$dest"
dest="$(cd "$dest" && pwd)"
BAJA_LEG=$(m68k-elf-nm build/native/m68k/bajanew.elf | awk '/ bajanew_leg$/{print $1}')
: "${BAJA_LEG:?missing course marker in cartridge ELF}"
export BAJA_LEG
python3 - "$core" "$dest" <<'PY'
from pathlib import Path
import json,sys
t=Path("tools/goneo_tour_test.go").absolute()
(Path(sys.argv[2])/"overlay.json").write_text(json.dumps({"Replace":{str(Path(sys.argv[1]).absolute()/"internal/neogeo"/t.name):str(t)}}))
PY
report="$PWD/build/audio/gen/audio_report.json"
cd "$core"
status=0
go test -overlay="$dest/overlay.json" -count=1 ./internal/neogeo -run '^TestBajaTour$' -v -args -cart "$rom" -bios "$bios" -shots "$dest" >"$dest/run.log" 2>&1 || status=$?
grep '^GONEO' "$dest/run.log" || true
if [ "$status" -ne 0 ]; then tail -10 "$dest/run.log"; exit "$status"; fi
if [ -n "${BAJA_PLACE:-}" ]; then
    grep -q '^GONEO rank=pass' "$dest/run.log"
elif [ -n "${BAJA_MIX_CHECK:-}" ]; then
    grep -q '^GONEO mix=pass' "$dest/run.log"
else
    grep -q '^GONEO completed=4' "$dest/run.log"
fi

# Compare the YM2610 channel addresses with the packed sample labels.
python3 - "$report" "$dest/run.log" <<'PYTHON'
import json, re, sys
from pathlib import Path

samples = json.loads(Path(sys.argv[1]).read_text())["samples"]
page = {s["name"]: s["start_page"] for s in samples}
log = Path(sys.argv[2]).read_text()
calls = re.findall(r"voicePages max=(\d+) cruz=(\d+) go=(\d+)", log)
if not calls or any([int(v) for v in c] != [page[n] for n in ("max","cruz","lets_go")] for c in calls):
    raise SystemExit("Announcer page mismatch at driver select or green light")
for place, actual in re.findall(r"finishVoice place=(\d+) page=(\d+)", log):
    name = ("first","second","third","fourth")[int(place)-1]
    if page[name] != int(actual):
        raise SystemExit(f"Expected {name} at page {page[name]}, played page {actual}")
PYTHON
