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
cd "$core"
status=0
go test -overlay="$dest/overlay.json" -count=1 ./internal/neogeo -run '^TestBajaTour$' -v -args -cart "$rom" -bios "$bios" -shots "$dest" >"$dest/run.log" 2>&1 || status=$?
grep '^GONEO' "$dest/run.log" || true
if [ "$status" -ne 0 ]; then tail -10 "$dest/run.log"; exit "$status"; fi
grep -q '^GONEO completed=4' "$dest/run.log"
