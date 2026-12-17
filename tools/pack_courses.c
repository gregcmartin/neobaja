/* Emit portable C literals from the same fixed-point builder used by the
 * physics tests. The target compiler handles byte order and structure layout. */
#include "baja/sim.h"
#include <stdio.h>

static void emit_values(const BajaFp *p, unsigned count)
{
    putchar('{');
    for (unsigned i = 0; i < count; ++i) {
        if (!(i % 12)) putchar('\n');
        printf("%ld,", (long)p[i]);
    }
    puts("},");
}

int main(void)
{
    BajaSim sim;
    baja_sim_init(&sim);
    puts("static const struct { BajaTrack track; BajaScenery scenery[BAJA_SCENERY_COUNT]; }");
    puts("courses[BAJA_STAGE_COUNT] = {");
    for (uint8_t i = 0; i < BAJA_STAGE_COUNT; ++i) {
        baja_sim_set_stage(&sim, i);
        const BajaTrack *t = &sim.track;
        puts("{{");
        emit_values(t->center_x, BAJA_TRACK_SEGMENTS + 1);
        emit_values(t->height, BAJA_TRACK_SEGMENTS + 1);
        emit_values(t->curvature, BAJA_TRACK_SEGMENTS);
        emit_values(t->grade, BAJA_TRACK_SEGMENTS);
        printf("%ld,%ld,{\n", (long)t->segment_length, (long)t->total_length);
        for (unsigned j = 0; j < BAJA_TRACK_SEGMENTS; ++j) printf("%u,", t->note[j]);
        puts("}}, {");
        for (unsigned j = 0; j < BAJA_SCENERY_COUNT; ++j) {
            const BajaScenery *p = &sim.scenery[j];
            printf("{%ld,%ld,%u,{0}},\n", (long)p->s, (long)p->e, p->kind);
        }
        puts("}},");
    }
    puts("};");
    return ferror(stdout) || fflush(stdout) != 0;
}
