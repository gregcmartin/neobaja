#!/bin/zsh
# Run the local Baja Tour build in goneo. Keep this homebrew's saves
# separate from the cartridge that shares its socket layout.
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
emulator="${GONEO:-$HOME/Desktop/goneogeo/goneo}"
bios="${GONEO_BIOS:-$HOME/Downloads/neogeo.zip}"
rom="$PWD/build/native/roms/neodrift.zip"
if [[ ! -x "$emulator" ]]; then
    print -u2 "Set GONEO to the location of the goneo executable."
    exit 1
fi
if [[ ! -s "$rom" ]]; then
    rom="$PWD/roms/neodrift.zip"
    if [[ ! -s "$rom" ]]; then
        make -j4 native-rom
        rom="$PWD/build/native/roms/neodrift.zip"
    fi
fi
profile="$PWD/build/goneo/home"
settings="$profile/Library/Application Support/goneo"
mkdir -p "$settings"
if [[ ! -e "$settings/config.json" ]]; then
    print -r '{"upscale":1,"scale":4,"resume":false,"keys":{"p1.a":["A","Z"],"p1.b":["B","X"]}}' >"$settings/config.json"
fi
args=()
if [[ -s "$bios" ]]; then
    args=(-bios "$bios" -region euro)
else
    print "Press Z at the NeoOpenBIOS menu to launch the cartridge."
fi
print "BAJA TOUR   /   1 or Enter starts. Up/Down selects a course."
print "Arrows steer. A or Z accelerates. B or X brakes. C boosts."
print "The window title comes from the neodrift cartridge layout."
HOME="$profile" exec "$emulator" "${args[@]}" "$@" "$rom"
