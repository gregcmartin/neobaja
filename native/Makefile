ROOT := ..
FORGE68 := $(ROOT)/sdk/forge68
BUILD := $(ROOT)/build/native
GEN := $(ROOT)/build/assets/generated
AUDIO := $(ROOT)/build/audio
ROMDIR := $(BUILD)/roms

PYTHON ?= python3
HOST_CC ?= cc
M68K_CC ?= m68k-elf-gcc
M68K_OBJCOPY ?= m68k-elf-objcopy
M68K_SIZE ?= m68k-elf-size
M68K_NM ?= m68k-elf-nm
# 1 links the SDK's 68000 sprite pool routines; 0 keeps the C twins, for
# proving the two agree with tools/mame_vram_digest.lua.
POOL_ASM ?= 1
Z80_AS ?= sdasz80
Z80_LD ?= sdldz80
Z80_BIN ?= makebin
LEVEL ?= 0
MAME ?= mame
MAME_BIOS_DIR ?=

WARNINGS := -Wall -Wextra -Werror -Wshadow
INCLUDES := -I$(ROOT)/include -I$(ROOT)/native/include -I$(FORGE68)/include -I$(GEN)
# -MMD/-MP: without generated header dependencies a changed struct layout
# silently links stale objects together, which is exactly how a game boots
# and then reads its own state at the wrong offsets.
DEPFLAGS := -MMD -MP
HOST_CFLAGS := -std=c11 -O2 $(WARNINGS) $(INCLUDES) $(DEPFLAGS) -DNG_HOST
M68K_CFLAGS := -m68000 -std=c11 -O2 -g3 -gdwarf-2 -ffreestanding -fno-builtin \
	-ffunction-sections -fdata-sections -fomit-frame-pointer $(WARNINGS) $(INCLUDES) \
	$(DEPFLAGS) $(if $(filter 1,$(POOL_ASM)),-DNG_POOL_ASM,)
M68K_LDFLAGS := -m68000 -nostdlib -Wl,-T,$(ROOT)/native/link.ld \
	-Wl,-Map,$(BUILD)/m68k/bajanew.map -Wl,--gc-sections

ENGINE_REL := animation audio bank camera collision crash entity fix gameplay strip pool \
	persistence renderer scene system timing
HOST_ENGINE_OBJECTS := $(addprefix $(BUILD)/host/engine/,$(addsuffix .o,$(ENGINE_REL)))
HOST_OBJECTS := $(HOST_ENGINE_OBJECTS) $(BUILD)/host/engine/platform_host.o \
	$(BUILD)/host/game/sim.o $(BUILD)/host/game/game.o \
	$(BUILD)/host/game/host_main.o $(BUILD)/host/generated/assets.o \
	$(BUILD)/host/generated/bajanew_assets.o
HOST_BINARY := $(BUILD)/bajanew-host

TARGET_ENGINE_OBJECTS := $(addprefix $(BUILD)/m68k/engine/,$(addsuffix .o,$(ENGINE_REL)))
TARGET_OBJECTS := $(TARGET_ENGINE_OBJECTS) $(BUILD)/m68k/game/sim.o \
	$(BUILD)/m68k/game/game.o $(BUILD)/m68k/target/platform.o \
	$(BUILD)/m68k/target/memory.o $(if $(filter 1,$(POOL_ASM)),$(BUILD)/m68k/target/pool_m68k.o $(BUILD)/m68k/game/fix_m68k.o,) $(BUILD)/m68k/game/target_main.o \
	$(BUILD)/m68k/generated/assets.o $(BUILD)/m68k/generated/bajanew_assets.o
TARGET_CRT := $(BUILD)/m68k/crt0.o
TARGET_ELF := $(BUILD)/m68k/bajanew.elf
TARGET_RAW := $(BUILD)/m68k/bajanew.p
ROM_ZIP := $(ROMDIR)/neodrift.zip

.PHONY: all assets audio host rom verify renderer-check course-check stress mame-smoke mame-keyboard mame-controls mame-race mame-tour mame-profile play clean

all: host rom verify

# BAJANEW compiles its own approved artwork, its own Z80 driver and its own
# V-ROM content.
assets: $(GEN)/.compiled

# On a clean checkout make must know how to create these before it searches
# for a generated object rule, including when using parallel builds.
$(GEN)/assets.c $(GEN)/bajanew_assets.c $(GEN)/road_maps.inc $(GEN)/assets.h $(GEN)/bajanew_assets_config.h: $(GEN)/.compiled
	@test -f $@

# The checked-in sheets are sufficient for a fresh cartridge build.
# Original art can be converted separately with tools/build_assets.py.
$(GEN)/.compiled: $(addprefix $(ROOT)/tools/,build_assets.py compile_cartridge.py road_strips.py tour_art.py tour_scenery.py tour_polish.py tour_interface.py tour_trackside.py bajaart.py fixfont.py) $(ROOT)/src/sim.c $(ROOT)/include/baja/sim.h $(FORGE68)/tools/ngasset.py $(ROOT)/assets/manifest.json $(wildcard $(ROOT)/assets/source/*.png)
	@mkdir -p $(GEN)
	$(PYTHON) $(ROOT)/tools/build_assets.py --from-sheets
	@$(PYTHON) $(ROOT)/tools/compile_cartridge.py > $(GEN)/asset_compile.json
	@touch $@

# Generate the complete V-ROM and the Z80 address tables in one pass.
AUDIO_INPUTS := $(addprefix $(ROOT)/tools/,make_audio.py ngsong.py voices.py race_sfx.py) $(FORGE68)/tools/ngaudio.py \
	$(addprefix $(ROOT)/assets/voice/,max.wav cruz.wav lets_go.wav first.wav second.wav third.wav fourth.wav)
AUDIO_OUTPUTS := $(AUDIO)/songdata.s $(AUDIO)/gen/v1.bin $(AUDIO)/gen/v2.bin $(AUDIO)/gen/audio_report.json
# A missing member invalidates the whole set even with parallel GNU make 3.81.
ifneq ($(words $(wildcard $(AUDIO_OUTPUTS))),$(words $(AUDIO_OUTPUTS)))
.PHONY: rebuild-audio
AUDIO_INPUTS += rebuild-audio
endif

$(AUDIO)/gen/audio_report.json: $(AUDIO_INPUTS)
	$(PYTHON) $(ROOT)/tools/make_audio.py

$(AUDIO)/songdata.s $(AUDIO)/gen/v1.bin $(AUDIO)/gen/v2.bin: $(AUDIO)/gen/audio_report.json
	@test -f $@

$(AUDIO)/m1.bin: $(ROOT)/native/audio/driver.s $(AUDIO)/songdata.s
	@mkdir -p $(AUDIO)/z80
	cd $(AUDIO) && $(Z80_AS) -plosgff -o z80/bajanew_audio.rel $(abspath $(ROOT)/native/audio/driver.s)
	cd $(AUDIO) && $(Z80_LD) -n -i -m -w z80/bajanew_audio z80/bajanew_audio.rel
	$(Z80_BIN) -s 131072 $(AUDIO)/z80/bajanew_audio.ihx $@

audio: $(AUDIO)/m1.bin

host: $(HOST_BINARY)
	@mkdir -p $(BUILD)/evidence
	$(HOST_BINARY) > $(BUILD)/evidence/bajanew-host.json

rom: $(ROM_ZIP)
	@ls -lh $(ROM_ZIP) $(TARGET_ELF)

# The flush optimisation is only allowed to skip work the hardware would not
# have noticed, so prove it against a build with the fast paths compiled out.
renderer-check: $(GEN)/courses.inc | assets
	$(PYTHON) $(ROOT)/tools/verify_renderer.py

$(BUILD)/host/game/test_race_render.o: $(ROOT)/tests/test_race_render.c | assets
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) -c $< -o $@

$(BUILD)/test_race_render: $(filter-out $(BUILD)/host/game/host_main.o,$(HOST_OBJECTS)) $(BUILD)/host/game/test_race_render.o
	$(HOST_CC) $(HOST_CFLAGS) $^ -o $@

stress: $(BUILD)/test_race_render
	$(BUILD)/test_race_render

$(BUILD)/host/test_packed: $(ROOT)/tests/test_sim.c $(ROOT)/src/sim.c $(GEN)/courses.inc
	@mkdir -p $(dir $@)
	$(HOST_CC) -std=c11 -O2 $(WARNINGS) $(INCLUDES) -DBAJA_PACKED_COURSES $(filter %.c,$^) -o $@

course-check: $(BUILD)/host/test_packed
	$(BUILD)/host/test_packed

verify: $(ROM_ZIP) host renderer-check course-check stress
	$(PYTHON) $(ROOT)/tools/verify_rom.py --rom-dir $(ROMDIR) \
		--elf $(TARGET_ELF) --asset-report $(GEN)/asset_report.json \
		--audio-report $(AUDIO)/gen/audio_report.json \
		--render-report $(BUILD)/evidence/bajanew-host.json \
		--size-tool $(M68K_SIZE)

# The SDK smoke checker hardcodes its demo driver and its archive name.
# Adapt those two strings in the build directory, keeping the SDK pinned.
$(BUILD)/tour_smoke.py: $(FORGE68)/tools/run_mame_smoke.py
	@mkdir -p $(BUILD)
	sed 's/puzzledp/neodrift/g' $< > $@

mame-smoke: verify $(BUILD)/tour_smoke.py
	@test -n "$(MAME_BIOS_DIR)" || (echo "Set MAME_BIOS_DIR to the directory containing neogeo.zip" && exit 2)
	$(PYTHON) $(BUILD)/tour_smoke.py --mame "$(MAME)" \
		--rom-dir $(ROMDIR) --bios-dir "$(MAME_BIOS_DIR)" \
		--script $(FORGE68)/tools/mame_smoke.lua \
		--screenshot $(BUILD)/evidence/bajanew-mame.png \
		--audio $(BUILD)/evidence/bajanew-mame.wav
	$(PYTHON) $(ROOT)/tools/verify_screen_alignment.py \
		--capture $(BUILD)/evidence/bajanew-mame.png \
		--asset $(ROOT)/assets/source/splash.png

mame-keyboard: verify
	@test -n "$(MAME_BIOS_DIR)" || (echo "Set MAME_BIOS_DIR to the directory containing neogeo.zip" && exit 2)
	$(PYTHON) $(ROOT)/tools/verify_mame_keyboard.py --mame "$(MAME)" \
		--rom-dir $(ROMDIR) --bios-dir "$(MAME_BIOS_DIR)" \
		--ctrlr-dir $(ROOT)/mame/ctrlr --script $(ROOT)/tools/mame_verify_keyboard.lua \
		--output $(BUILD)/evidence/bajanew-keyboard.json

mame-controls: verify
	@test -n "$(MAME_BIOS_DIR)" || (echo "Set MAME_BIOS_DIR to the directory containing neogeo.zip" && exit 2)
	$(PYTHON) $(ROOT)/tools/run_mame_controls.py --mame "$(MAME)" \
		--rom-dir $(ROMDIR) --bios-dir "$(MAME_BIOS_DIR)" \
		--script $(ROOT)/tools/mame_bajanew_controls.lua \
		--screenshot $(BUILD)/evidence/bajanew-controls.png \
		--output $(BUILD)/evidence/bajanew-controls.json

RACE_DIR := $(abspath $(BUILD)/evidence/race)
mame-race: $(ROM_ZIP)
	@test -n "$(MAME_BIOS_DIR)" || (echo "Set MAME_BIOS_DIR to the directory containing neogeo.zip" && exit 2)
	@mkdir -p "$(RACE_DIR)"
	@BAJA_RACE_DIR="$(RACE_DIR)" $(MAME) neodrift -rompath "$(abspath $(ROMDIR));$(abspath $(MAME_BIOS_DIR))" \
		-bios euro -skip_gameinfo -video none -sound none -nothrottle -seconds_to_run 390 \
		-autoboot_script $(ROOT)/tools/mame_race.lua -ctrlrpath "$(abspath $(ROOT)/mame/ctrlr)" -ctrlr bajanew \
		-cfg_directory "$(RACE_DIR)/cfg" -nvram_directory "$(RACE_DIR)/nvram" >"$(RACE_DIR)/log" 2>&1 || \
		{ tail -20 "$(RACE_DIR)/log"; exit 1; }
	@grep '^RACE' "$(RACE_DIR)/log" || tail -12 "$(RACE_DIR)/log"
	@grep -q '^RACE_PASS ' "$(RACE_DIR)/log"

TOUR_DIR := $(abspath $(BUILD)/evidence/tour)
mame-tour: $(ROM_ZIP)
	@test -n "$(MAME_BIOS_DIR)" || (echo "Set MAME_BIOS_DIR to the directory containing neogeo.zip" && exit 2)
	@mkdir -p "$(TOUR_DIR)"
	@BAJA_LEG_ADDR=0x$$($(M68K_NM) $(TARGET_ELF) | awk '/ bajanew_leg$$/{print $$1}') \
		BAJA_TOUR_DIR="$(TOUR_DIR)" $(MAME) neodrift -rompath "$(abspath $(ROMDIR));$(abspath $(MAME_BIOS_DIR))" \
		-bios euro -skip_gameinfo -video none -sound none -wavwrite "$(TOUR_DIR)/tour.wav" -nothrottle -seconds_to_run 500 \
		-autoboot_script $(ROOT)/tools/mame_tour.lua -ctrlrpath "$(abspath $(ROOT)/mame/ctrlr)" -ctrlr bajanew \
		-cfg_directory "$(TOUR_DIR)/cfg" -nvram_directory "$(TOUR_DIR)/nvram" >"$(TOUR_DIR)/log" 2>&1 || \
		{ tail -20 "$(TOUR_DIR)/log"; exit 1; }
	@grep '^TOUR' "$(TOUR_DIR)/log" || tail -12 "$(TOUR_DIR)/log"
	@grep -q '^TOUR_PASS ' "$(TOUR_DIR)/log"

# Price each stage of the frame in 68000 cycles while racing.  LEVEL peels
# layers off the scene (see bajanew_render_level in game.c).
mame-profile: $(ROM_ZIP)
	@test -n "$(MAME_BIOS_DIR)" || (echo "Set MAME_BIOS_DIR to the directory containing neogeo.zip" && exit 2)
	BAJANEW_STAGE_ADDR=0x$$($(M68K_NM) $(TARGET_ELF) | awk '/ bajanew_stage$$/{print $$1}') \
	BAJANEW_LEVEL=$(LEVEL) $(MAME) neodrift -rompath "$(abspath $(ROMDIR));$(abspath $(MAME_BIOS_DIR))" \
		-bios euro -skip_gameinfo -sound none -video none -nothrottle -seconds_to_run 90 \
		-autoboot_script $(ROOT)/tools/mame_stages.lua 2>&1 | grep -E "^STAGE"

play: verify
	@test -n "$(MAME_BIOS_DIR)" || (echo "Set MAME_BIOS_DIR to the directory containing neogeo.zip" && exit 2)
	$(MAME) neodrift -rompath "$(abspath $(ROMDIR));$(abspath $(MAME_BIOS_DIR))" \
		-bios euro -skip_gameinfo -ctrlrpath "$(abspath $(ROOT)/mame/ctrlr)" \
		-ctrlr bajanew

$(BUILD)/host/engine/%.o: $(FORGE68)/engine/%.c | assets
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) -c $< -o $@

$(BUILD)/host/game/sim.o: $(ROOT)/src/sim.c | assets
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) -c $< -o $@

$(BUILD)/host/game/game.o: $(ROOT)/native/game.c | assets
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) -c $< -o $@

$(BUILD)/host/game/host_main.o: $(ROOT)/native/host_main.c | assets
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) -c $< -o $@

$(BUILD)/host/generated/%.o: $(GEN)/%.c | assets
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) -c $< -o $@

$(HOST_BINARY): $(HOST_OBJECTS)
	@mkdir -p $(dir $@)
	$(HOST_CC) $(HOST_CFLAGS) $^ -o $@

$(BUILD)/m68k/engine/%.o: $(FORGE68)/engine/%.c | assets
	@mkdir -p $(dir $@)
	$(M68K_CC) $(M68K_CFLAGS) -c $< -o $@

$(GEN)/courses.inc: $(ROOT)/src/sim.c $(ROOT)/include/baja/sim.h $(ROOT)/tools/pack_courses.c
	@mkdir -p $(GEN) $(BUILD)/host
	$(HOST_CC) -std=c11 -O2 $(WARNINGS) -I$(ROOT)/include $(ROOT)/tools/pack_courses.c $< -o $(BUILD)/host/pack_courses
	$(BUILD)/host/pack_courses > $@.tmp && mv $@.tmp $@

$(BUILD)/m68k/game/sim.o: $(ROOT)/src/sim.c $(GEN)/courses.inc | assets
	@mkdir -p $(dir $@)
	$(M68K_CC) $(M68K_CFLAGS) -DBAJA_PACKED_COURSES -c $< -o $@

$(BUILD)/m68k/game/game.o: $(ROOT)/native/game.c | assets
	@mkdir -p $(dir $@)
	$(M68K_CC) $(M68K_CFLAGS) -c $< -o $@

$(BUILD)/m68k/game/target_main.o: $(ROOT)/native/target_main.c | assets
	@mkdir -p $(dir $@)
	$(M68K_CC) $(M68K_CFLAGS) -c $< -o $@

$(BUILD)/m68k/target/platform.o: $(FORGE68)/target/neogeo/platform.c | assets
	@mkdir -p $(dir $@)
	$(M68K_CC) $(M68K_CFLAGS) -c $< -o $@

$(BUILD)/m68k/target/pool_m68k.o: $(FORGE68)/target/neogeo/pool_m68k.S
	@mkdir -p $(dir $@)
	$(M68K_CC) -m68000 -c $< -o $@

$(BUILD)/m68k/game/fix_m68k.o: fix_m68k.S
	@mkdir -p $(dir $@)
	$(M68K_CC) -m68000 -c $< -o $@

$(BUILD)/m68k/target/memory.o: $(FORGE68)/target/neogeo/memory.c | assets
	@mkdir -p $(dir $@)
	$(M68K_CC) $(M68K_CFLAGS) -c $< -o $@

$(BUILD)/m68k/generated/%.o: $(GEN)/%.c | assets
	@mkdir -p $(dir $@)
	$(M68K_CC) $(M68K_CFLAGS) -c $< -o $@

$(TARGET_CRT): $(FORGE68)/target/neogeo/crt0.S
	@mkdir -p $(dir $@)
	$(M68K_CC) -m68000 -g3 -gdwarf-2 -c $< -o $@

$(TARGET_ELF): $(TARGET_CRT) $(TARGET_OBJECTS) $(ROOT)/native/link.ld
	$(M68K_CC) $(M68K_LDFLAGS) $(TARGET_CRT) $(TARGET_OBJECTS) -lgcc -o $@

$(TARGET_RAW): $(TARGET_ELF)
	$(M68K_OBJCOPY) -O binary -S $< $@

$(ROM_ZIP): $(TARGET_RAW) $(AUDIO)/m1.bin $(AUDIO_OUTPUTS) $(GEN)/.compiled $(ROOT)/tools/pack_tour.py
	$(PYTHON) $(ROOT)/tools/pack_tour.py $(TARGET_RAW) $(GEN) $(AUDIO) $@

-include $(BUILD)/host/game/test_race_render.d $(HOST_OBJECTS:.o=.d) $(TARGET_OBJECTS:.o=.d)

clean:
	rm -rf $(BUILD)
