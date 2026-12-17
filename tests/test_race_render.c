/* Exercise the real submission path at both road edges, across the full
 * steering range, under braking, and in packs. No input here reaches a ROM. */
#include <assert.h>
#include <stdio.h>
#include "game/bajanew.h"
#include "ng/host_platform.h"

static uint32_t state = 8106u;

static uint32_t roll(void)
{
    state = state * 1664525u + 1013904223u;
    return state >> 8;
}

static uint16_t controls(const BajaSim *sim, unsigned mode, unsigned frame)
{
    uint16_t pad = NG_INPUT_A;
    if (frame % 90 == 0) pad |= NG_INPUT_C;
    if (mode == 1) pad |= NG_INPUT_LEFT;
    else if (mode == 2) pad |= NG_INPUT_RIGHT;
    else if (mode >= 3 && mode <= 8)
        pad |= (frame / (mode * 6)) % 2 ? NG_INPUT_RIGHT : NG_INPUT_LEFT;
    else if (mode > 8) {
        if (roll() % 3 == 0) pad |= roll() % 2 ? NG_INPUT_LEFT : NG_INPUT_RIGHT;
        else if (sim->player_e > BAJA_FP_ONE / 12) pad |= NG_INPUT_LEFT;
        else if (sim->player_e < -BAJA_FP_ONE / 12) pad |= NG_INPUT_RIGHT;
        if (mode > 11 && roll() % 60 == 0) pad |= NG_INPUT_B;
    }
    return pad;
}

static void sound_commands(void)
{
    static BajanewGame g;
    BajaSim *s = &g.sim;
    bajanew_game_init(&g);
    assert(bajanew_game_audio(&g) == 0x25);
    s->phase = BAJA_PHASE_TITLE;
    assert(bajanew_game_audio(&g) == 0x26);
    assert(bajanew_game_audio(&g) == 0);
    s->phase = BAJA_PHASE_SELECT;
    assert(s->driver == BAJA_DRIVER_MAX && bajanew_game_audio(&g) == 0x1c);
    assert(bajanew_game_audio(&g) == 0); /* no idle repeat */
    s->driver = BAJA_DRIVER_CRUZ;
    assert(bajanew_game_audio(&g) == 0x1a);
    assert(bajanew_game_audio(&g) == 0);
    s->driver = BAJA_DRIVER_MAX;
    assert(bajanew_game_audio(&g) == 0x1c);
    s->phase = BAJA_PHASE_COUNTDOWN;
    assert(bajanew_game_audio(&g) == 0x27);
    assert(bajanew_game_audio(&g) == 0x14);
    assert(bajanew_game_audio(&g) == 0x2c);
    assert(bajanew_game_audio(&g) == 0x34); /* idle */
    s->phase = BAJA_PHASE_RACING;
    s->perfect_start = 1;
    assert(bajanew_game_audio(&g) == 0x21);
    assert(bajanew_game_audio(&g) == 0x15);
    assert(bajanew_game_audio(&g) == 0x75);
    s->collision_event = s->pass_event = 1;
    s->rivals[0].active = 1;
    s->rivals[0].e = -BAJA_FP_ONE;
    s->rivals[0].s = s->player_s;
    assert(bajanew_game_audio(&g) == 0x10);
    s->collision_event = s->pass_event = 0;
    assert(bajanew_game_audio(&g) == 0x70); /* pass survives impact */
    s->hazard_event = BAJA_HAZARD_SOLID;
    assert(bajanew_game_audio(&g) == 0x11);
    s->hazard_event = 0;
    s->boost_timer = 90;
    assert(bajanew_game_audio(&g) == 0x16);
    assert(bajanew_game_audio(&g) == 0x2e);
    s->air_timer = 30;
    assert(bajanew_game_audio(&g) == 0x72);
    assert(bajanew_game_audio(&g) == 0x2f);
    s->air_timer = 0;
    s->landing_event = 1;
    assert(bajanew_game_audio(&g) == 0x13);
    s->landing_event = 0;
    s->paused = 1;
    assert(bajanew_game_audio(&g) == 0x2a);
    assert(bajanew_game_audio(&g) == 0x76);
    assert(bajanew_game_audio(&g) == 0);
    g.music_mix = 0;
    assert(bajanew_game_audio(&g) == 0x0c);
    s->paused = 0;
    assert(bajanew_game_audio(&g) == 0x2b);
    assert(bajanew_game_audio(&g) == 0x77);
    assert(bajanew_game_audio(&g) == 0x2e);
    assert(bajanew_game_audio(&g) == 0x34);
    s->phase = BAJA_PHASE_FINISHED;
    s->position = 3;
    assert(bajanew_game_audio(&g) == 0x29);
    assert(bajanew_game_audio(&g) == 0x7c);
    for (unsigned place = 2; place <= 4; place += 2) {
        s->phase = BAJA_PHASE_RACING;
        assert(bajanew_game_audio(&g) == 0x21);
        s->phase = BAJA_PHASE_FINISHED;
        s->position = place;
        assert(bajanew_game_audio(&g) == 0x29);
        assert(bajanew_game_audio(&g) == (place == 2 ? 0x19 : 0x7d));
    }
    s->phase = BAJA_PHASE_COUNTDOWN;
    assert(bajanew_game_audio(&g) == 0x27);
    s->stage = BAJA_SAN_FELIPE;
    s->phase = BAJA_PHASE_RACING;
    assert(bajanew_game_audio(&g) == 0x24);
    s->position = 1;
    s->phase = BAJA_PHASE_FINISHED;
    assert(bajanew_game_audio(&g) == 0x28);
    assert(bajanew_game_audio(&g) == 0x18);
    assert(bajanew_game_audio(&g) == 0);
    puts("PASS: scene, engine, collision, pass, boost, pause and retry commands");
}

int main(void)
{
    static BajanewGame game;
    unsigned peak = 0, slots = 0, frames = 0;
    ng_platform_early_init();
    sound_commands();
    bajanew_game_init(&game);
    for (uint8_t leg = 0; leg < BAJA_STAGE_COUNT; ++leg) {
        baja_sim_set_stage(&game.sim, leg);
        for (unsigned mode = 0; mode < 16; ++mode) {
            game.sim.driver = mode % 2 ? BAJA_DRIVER_CRUZ : BAJA_DRIVER_MAX;
            baja_sim_begin_race(&game.sim);
            for (unsigned i = 0; i < 16000 && game.sim.phase == BAJA_PHASE_RACING; ++i) {
                const NgRenderStats *stats = &game.last_render;
                ng_host_set_pad(1, controls(&game.sim, mode, i));
                bajanew_game_tick(&game, ng_platform_read_pad(1));
                ++frames;
                if (stats->peak_scanline_columns > peak) peak = stats->peak_scanline_columns;
                if (stats->active_columns > slots) slots = stats->active_columns;
                if (stats->overloaded_scanlines || stats->dropped_columns || stats->dropped_commands ||
                    peak > NG_SCANLINE_COLUMN_CAPACITY || slots > NG_HW_SPRITE_CAPACITY) {
                    fprintf(stderr, "Render overflow stage %u mode %u frame %u peak %u slots %u\n", leg, mode, i, peak, slots);
                    return 1;
                }
            }
            if (game.sim.phase != BAJA_PHASE_FINISHED) {
                fprintf(stderr, "Did not finish stage %u mode %u\n", leg, mode);
                return 1;
            }
        }
    }
    printf("Render stress passed for %u frames, peak %u, slots %u\n", frames, peak, slots);
    return 0;
}
