CC ?= cc
MAME ?= mame
MAME_BIOS_DIR ?=
CFLAGS ?= -std=c99 -O2 -Wall -Wextra -Werror -pedantic
CPPFLAGS ?= -Iinclude

HOST_BUILD := build/host
SIM_OBJECT := $(HOST_BUILD)/sim.o
TEST_BIN := $(HOST_BUILD)/test_sim
TRACE_BIN := $(HOST_BUILD)/sim_trace
TRACE_CSV := $(HOST_BUILD)/sim_trace.csv

.PHONY: all check test sanitize m68k-check trace native-host native-rom native-verify renderer-check mame-smoke mame-keyboard mame-controls mame-profile mame-race mame-tour mame-bundle goneo-tour goneo-bundle play play-mame clean

all: check

check: test sanitize m68k-check trace

test: $(TEST_BIN)
	$(TEST_BIN)

sanitize: $(HOST_BUILD)/test_sim_sanitize
	ASAN_OPTIONS=detect_leaks=0 $(HOST_BUILD)/test_sim_sanitize

m68k-check: build/m68k/sim.o
	m68k-neogeo-elf-size $<

trace: $(TRACE_CSV)

native-host:
	$(MAKE) -C native host

native-rom:
	$(MAKE) -C native rom

native-verify:
	$(MAKE) -C native verify

renderer-check:
	$(MAKE) -C native renderer-check

mame-smoke:
	$(MAKE) -C native mame-smoke MAME_BIOS_DIR="$(MAME_BIOS_DIR)" MAME="$(MAME)"

mame-keyboard:
	$(MAKE) -C native mame-keyboard MAME_BIOS_DIR="$(MAME_BIOS_DIR)" MAME="$(MAME)"

mame-controls:
	$(MAKE) -C native mame-controls MAME_BIOS_DIR="$(MAME_BIOS_DIR)" MAME="$(MAME)"

mame-race:
	$(MAKE) -C native mame-race MAME_BIOS_DIR="$(MAME_BIOS_DIR)" MAME="$(MAME)"

mame-tour:
	$(MAKE) -C native mame-tour MAME_BIOS_DIR="$(MAME_BIOS_DIR)" MAME="$(MAME)"

goneo-tour: native-rom
	./tools/check_goneo.sh

goneo-bundle: native-verify
	mkdir -p build/Baja-Tour-Goneo/roms
	cp build/native/roms/neodrift.zip roms/Forge68-LICENSE.txt build/Baja-Tour-Goneo/roms/
	cp -p Play-Goneo.command docs/Play.txt build/Baja-Tour-Goneo/
	cd build && zip -Xq -FS Baja-Tour-Goneo.zip Baja-Tour-Goneo/Play-Goneo.command \
		Baja-Tour-Goneo/Play.txt Baja-Tour-Goneo/roms/neodrift.zip Baja-Tour-Goneo/roms/Forge68-LICENSE.txt

mame-bundle: native-verify
	mkdir -p build/Baja-Tour/roms build/Baja-Tour/mame/ctrlr
	cp build/native/roms/neodrift.zip roms/Forge68-LICENSE.txt build/Baja-Tour/roms/
	cp mame/ctrlr/bajanew.cfg build/Baja-Tour/mame/ctrlr/
	cp -p Play-Baja-Tour.command mame/HOW-TO-PLAY.txt build/Baja-Tour/
	cd build && zip -Xq -FS Baja-Tour-MAME.zip Baja-Tour/Play-Baja-Tour.command \
		Baja-Tour/HOW-TO-PLAY.txt Baja-Tour/roms/Forge68-LICENSE.txt Baja-Tour/roms/neodrift.zip Baja-Tour/mame/ctrlr/bajanew.cfg

mame-profile:
	$(MAKE) -C native mame-profile MAME_BIOS_DIR="$(MAME_BIOS_DIR)" MAME="$(MAME)" LEVEL="$(LEVEL)"

play:
	./Play-Goneo.command

play-mame:
	$(MAKE) -C native play MAME_BIOS_DIR="$(MAME_BIOS_DIR)" MAME="$(MAME)"

$(TRACE_CSV): $(TRACE_BIN)
	$(TRACE_BIN) > $@
	@test "$$(wc -l < $@)" -gt 20

$(TEST_BIN): tests/test_sim.c $(SIM_OBJECT) | $(HOST_BUILD)
	$(CC) $(CPPFLAGS) $(CFLAGS) $^ -o $@

$(TRACE_BIN): tools/sim_trace.c $(SIM_OBJECT) | $(HOST_BUILD)
	$(CC) $(CPPFLAGS) $(CFLAGS) $^ -o $@

$(HOST_BUILD)/test_sim_sanitize: tests/test_sim.c src/sim.c include/baja/sim.h | $(HOST_BUILD)
	clang $(CPPFLAGS) -std=c99 -O1 -g -Wall -Wextra -Werror -pedantic \
		-fsanitize=address,undefined src/sim.c tests/test_sim.c -o $@

build/m68k/sim.o: src/sim.c include/baja/sim.h
	mkdir -p $(dir $@)
	m68k-neogeo-elf-gcc $(CPPFLAGS) -std=c99 -Os -Wall -Wextra -Werror \
		-pedantic -c $< -o $@

$(SIM_OBJECT): src/sim.c include/baja/sim.h | $(HOST_BUILD)
	$(CC) $(CPPFLAGS) $(CFLAGS) -c $< -o $@

$(HOST_BUILD):
	mkdir -p $@

clean:
	rm -rf build
