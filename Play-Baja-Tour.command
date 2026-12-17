#!/bin/zsh
# Interactive launch. The regression harness is a separate Make target.
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
bios="${MAME_BIOS_DIR:-$HOME/Downloads}"
if [[ ! -f "$bios/neogeo.zip" ]]; then
    print -u2 "Set MAME_BIOS_DIR to the folder containing your Neo Geo BIOS (neogeo.zip)."
    exit 1
fi
roms="$PWD/build/native/roms"
if [[ -s "$PWD/roms/neodrift.zip" && ! -s "$roms/neodrift.zip" ]]; then
    roms="$PWD/roms"
elif [[ ! -s "$roms/neodrift.zip" ]]; then
    make -j4 native-rom
fi
mkdir -p build/play/{cfg,nvram}
print "BAJA OUTRUN   /   BAJA TOUR"
print "1 starts or pauses. Up/Down selects a stage. Left/Right steers. Hold A for gas. B brakes. Tap C with A to boost."
print "MAME will report checksum differences for the homebrew cartridge."
exec "${MAME:-mame}" neodrift -rompath "$roms;$bios" \
    -bios euro -skip_gameinfo -ctrlrpath "$PWD/mame/ctrlr" -ctrlr bajanew \
    -cfg_directory "$PWD/build/play/cfg" -nvram_directory "$PWD/build/play/nvram" \
    -joystick -nofilter -window -resolution 1280x896 "$@"
