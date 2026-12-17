#include "game/bajanew.h"
#include "game/telemetry.h"
#include "ng/audio.h"
#include "ng/bank.h"
#include "ng/crash.h"
#include "ng/platform.h"
#include "ng/system.h"
#include "ng/telemetry.h"
#include "ng/timing.h"

volatile NgTelemetry ng_telemetry __attribute__((section(".telemetry")));
volatile BajanewTelemetry bajanew_telemetry __attribute__((section(".game_telemetry")));
static BajanewGame ng_game;
static NgAudio ng_audio;
static NgProgramBanks ng_banks;
static NgRasterSchedule ng_raster;

extern volatile uint32_t ng_vblank_counter;
extern volatile uint8_t bajanew_stage;

static void clear_telemetry(void)
{
    volatile uint8_t *bytes = (volatile uint8_t *)&ng_telemetry;
    uint16_t index;
    for (index = 0; index < (uint16_t)sizeof(ng_telemetry); ++index) bytes[index] = 0U;
    ng_telemetry.abi_version = NG_TELEMETRY_ABI_VERSION;
    ng_telemetry.abi_size = NG_TELEMETRY_ABI_SIZE;

    bytes = (volatile uint8_t *)&bajanew_telemetry;
    for (index = 0; index < (uint16_t)sizeof(bajanew_telemetry); ++index) bytes[index] = 0U;
    bajanew_telemetry.abi_version = BAJANEW_TELEMETRY_ABI_VERSION;
    bajanew_telemetry.abi_size = BAJANEW_TELEMETRY_ABI_SIZE;
}

static void update_game_telemetry(NgPad pad)
{
    bajanew_telemetry.player_s = ng_game.sim.player_s;
    bajanew_telemetry.player_e = ng_game.sim.player_e;
    bajanew_telemetry.speed = ng_game.sim.speed;
    bajanew_telemetry.rival0_s = ng_game.sim.rivals[0].s;
    bajanew_telemetry.rival0_e = ng_game.sim.rivals[0].e;
    bajanew_telemetry.rival0_speed = ng_game.sim.rivals[0].speed;
    bajanew_telemetry.rival1_s = ng_game.sim.rivals[1].s;
    bajanew_telemetry.rival1_e = ng_game.sim.rivals[1].e;
    bajanew_telemetry.rival1_speed = ng_game.sim.rivals[1].speed;
    bajanew_telemetry.collisions = ng_game.sim.collisions;
    bajanew_telemetry.overtakes = ng_game.sim.overtakes;
    bajanew_telemetry.input = pad.held;
    bajanew_telemetry.phase = ng_game.sim.phase;
    bajanew_telemetry.driver = ng_game.sim.driver;
    bajanew_telemetry.surface = ng_game.sim.surface;
    bajanew_telemetry.position = ng_game.sim.position;
    bajanew_telemetry.steer = ng_game.sim.steer;
    /* Publish the new tick only once all its fields have been written. */
    bajanew_telemetry.frame = ng_game.frame;
}

static void update_telemetry(uint32_t input_field)
{
    const NgSystemState *system = ng_system_state();
    ng_telemetry.frames = ng_game.frame;
    /* Timestamp the sample, including the short pause-card frames. Timing
     * the end of the draw aliases different render costs into false stalls. */
    ng_telemetry.vblanks = input_field;
    ng_telemetry.active_columns = ng_game.last_render.active_columns;
    ng_telemetry.vram_writes = ng_game.last_render.vram_writes;
    ng_telemetry.dropped_columns = ng_game.last_render.dropped_columns;
    ng_telemetry.dropped_commands = ng_game.last_render.dropped_commands;
    ng_telemetry.culled_commands = ng_game.last_render.culled_commands;
    ng_telemetry.peak_scanline_columns = ng_game.last_render.peak_scanline_columns;
    ng_telemetry.peak_scanline = ng_game.last_render.peak_scanline;
    ng_telemetry.overloaded_scanlines = ng_game.last_render.overloaded_scanlines;
    ng_telemetry.scene_missing_chunk = 0;
    ng_telemetry.scene_chunk = 0;
    ng_telemetry.system_hardware = system->hardware;
    ng_telemetry.system_user_request = system->user_request;
    ng_telemetry.system_user_mode = system->user_mode;
    ng_telemetry.system_start_flags = system->start_flags;
    ng_telemetry.audio_driver_ready = ng_audio.driver_ready;
    ng_telemetry.audio_last_command = ng_audio.last_sent;
    ng_telemetry.audio_last_result = ng_audio.last_result;
    ng_telemetry.audio_queued = ng_audio.count;
    ng_telemetry.audio_dropped = ng_audio.dropped;
    ng_telemetry.program_bank = ng_banks.active;
    ng_telemetry.raster_event_count = ng_raster.count;
    ng_telemetry.raster_conflicts = ng_raster.conflicts;
    ng_telemetry.raster_overflow = ng_raster.overflow;
    ng_telemetry.crash_valid = ng_crash_valid();
    ng_telemetry.player_starts = (uint16_t)system->player_start_count;
    ng_telemetry.coins = (uint16_t)system->coin_count;
    ng_telemetry.demo_ends = system->demo_end_count;
    ng_telemetry.bank_switches = ng_banks.switches;
    ng_telemetry.bank_invalid_switches = ng_banks.invalid_switches;
    ng_telemetry.raster_events_fired = ng_raster.fired;
}

/* Start the chase view in the lower half of the field. The 68000
 * prepares the road by blanking, then streams the strips and car ahead
 * of the beam. The tall arches used to change halfway down their sign.
 * LSPC mode bits 15..7 count from 0x100 on NTSC line 0. After a vblank
 * the counter wraps once before the target line. */
static void wait_chase_line(uint32_t field)
{
    volatile const uint16_t *mode = (volatile const uint16_t *)0x3c0006UL;
    while (ng_vblank_counter == field) {
        uint16_t line = (uint16_t)(*mode >> 7);
        if (line >= 0x100U + 146U && line < 0x100U + 240U) break;
        ng_platform_kick_watchdog();
    }
}

void ng_target_main(void)
{
    uint32_t deadline;
    clear_telemetry();
    ng_system_init();
    ng_system_set_user_mode(1);
    ng_audio_init(&ng_audio);
    ng_program_banks_init(&ng_banks, 4);
    ng_raster_init(&ng_raster);
    /* No mid-screen backdrop change: BAJANEW covers the whole frame with its
     * own layers, and the SDK demo's raster event only ever showed through as
     * black where something was missing. */
    bajanew_game_init(&ng_game);
    update_game_telemetry((NgPad){0, 0, 0});
    bajanew_telemetry.magic = BAJANEW_TELEMETRY_MAGIC;
    ng_telemetry.magic = NG_TELEMETRY_MAGIC;
    ng_platform_enable_interrupts();

    deadline = ng_vblank_counter + BAJANEW_FIELDS_PER_FRAME;
    for (;;) {
        NgPad pad;
        uint16_t edges = ng_game.tap_edges;
        ng_game.tap_edges = 0;
        /* Pace on the vblank counter rather than counting waits: a frame that
         * runs long must not push the next one a whole field further out. */
        for (;;) {
            uint32_t observed = ng_vblank_counter;
            if ((int32_t)(observed - deadline) >= 0) break;
            /* Use the same sample for the deadline test and wait. A vblank
             * during the pad read must not cost us another whole field. */
            edges |= ng_platform_read_pad(1).pressed;
            while (ng_vblank_counter == observed) ng_platform_kick_watchdog();
        }
        if (ng_game.sim.phase == BAJA_PHASE_RACING || ng_game.sim.phase == BAJA_PHASE_COUNTDOWN)
            wait_chase_line(deadline);
        deadline = ng_vblank_counter + BAJANEW_FIELDS_PER_FRAME;
        (void)ng_raster_activate(&ng_raster, ng_timing_profile(NG_VIDEO_NTSC), 0);
        pad = ng_platform_read_pad(1);
        pad.held |= edges;
        bajanew_game_tick(&ng_game, pad);
        {
            uint8_t command = bajanew_game_audio(&ng_game);
            if (command != 0U) (void)ng_audio_enqueue(&ng_audio, command);
        }
        ng_audio_update(&ng_audio);
        update_telemetry(deadline - BAJANEW_FIELDS_PER_FRAME);
        update_game_telemetry(pad);
        /* Frame, telemetry and sound all settled: probes key on this. */
        bajanew_stage = 12;
        if (ng_system_state()->return_requested) {
            ng_audio_stop_all(&ng_audio);
            ng_audio_update(&ng_audio);
            ng_system_return_to_bios();
        }
    }
}
