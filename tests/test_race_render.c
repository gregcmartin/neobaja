/* Exercise the real submission path at both road edges, across the full
 * steering range, under braking, and in packs. No input here reaches a ROM. */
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

int main(void)
{
    static BajanewGame game;
    unsigned peak = 0, slots = 0, frames = 0;
    ng_platform_early_init();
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
