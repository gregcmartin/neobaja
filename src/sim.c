#include "baja/sim.h"

#include <stddef.h>

#define FP_RATIO(n, d) ((BajaFp)(((int32_t)(n) * BAJA_FP_ONE) / (d)))

/* MAME Neo Geo renders 59.1856 fields/s. Nearest whole field to 5 s. */
#define SPLASH_FRAMES 296u
#define COUNTDOWN_FRAMES 180u

/* World units are metres.  The road is eight metres across, the camera rides
 * three metres above the surface, and the projection uses a 160 unit focal
 * length so the near edge of the funnel lands on the bottom scanline. */
#define SEGMENT_LENGTH ((BajaFp)1 << BAJA_SEGMENT_SHIFT)
#define SEGMENT_T_SHIFT (BAJA_SEGMENT_SHIFT - BAJA_FP_SHIFT)
#define WORLD_ROAD_HALF FP_RATIO(4, 1)
#define CAMERA_HEIGHT FP_RATIO(3, 1)

#define ROAD_EDGE FP_RATIO(78, 100)
#define SHOULDER_EDGE FP_RATIO(105, 100)
#define MAX_LATERAL FP_RATIO(165, 100)

#define ROAD_SPEED_CAP FP_RATIO(75, 100)
#define DIRT_SPEED_CAP FP_RATIO(42, 100)
#define DRIVE_BASE FP_RATIO(26, 10000)
#define COAST_BASE FP_RATIO(8, 10000)
#define BRAKE_BASE FP_RATIO(8, 1000)
#define DIRT_DRAG FP_RATIO(12, 10000)

#define STEER_INPUT_RATE FP_RATIO(1, 10)
#define STEER_BASE_RESPONSE FP_RATIO(54, 10000)
#define STEER_SPEED_RESPONSE FP_RATIO(185, 10000)
#define CURVE_PULL FP_RATIO(37, 1000)

#define VEHICLE_HALF_LENGTH FP_RATIO(3, 2)
#define VEHICLE_HALF_WIDTH FP_RATIO(245, 1000)
/* A crest throws the vehicle when the grade ahead drops this much per segment
 * relative to the grade under it, at more than half of top speed. */
#define CREST_DROP FP_RATIO(9, 100)
#define CREST_SPEED FP_RATIO(55, 100)
#define AIR_FRAMES 34u
/* Roadside props reach this far across and along the course when struck. */
#define HAZARD_REACH FP_RATIO(38, 100)
#define HAZARD_LENGTH FP_RATIO(3, 2)
/* Screen pixels of camera shake per world unit of suspension travel. */
#define SHAKE_PIXELS FP_RATIO(16, 1)
/* Pixels from centre beyond which the player's berth is compressed. */
#define PLAYER_SOFT_EDGE 100

typedef struct TrackPiece {
    int16_t count;
    int16_t curve_milli;
    int16_t grade_milli;
} TrackPiece;

const int16_t baja_band_dy[BAJA_ROAD_BANDS + 1] = {
    2, 3, 4, 6, 8, 10, 13, 17, 22, 28, 37, 48, 60, 71, 82, 94, 106, 117, 128,
    140
};

/* Surface phase half wavelength per band, as a fixed-point shift.  It is
 * never shorter than the band's own depth span, so a band shows one phase at a
 * time, and it grows with depth so the pattern keeps a readable size on screen
 * instead of aliasing into flicker.  Eight metres at the near end streams past
 * at about eleven flips a second at top speed, which is the speed cue. */
const uint8_t baja_band_stripe_shift[BAJA_ROAD_BANDS] = {
    23, 22, 22, 21, 20, 20, 20, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19, 19,
    19
};

const int16_t baja_band_half_width[BAJA_ROAD_BANDS] = {
    3, 5, 7, 9, 12, 15, 20, 26, 33, 43, 57, 72, 87, 102, 117, 133, 149, 163,
    179
};

/* depth = camera_height * focal / dy_mid */
static const BajaFp band_depth_fp[BAJA_ROAD_BANDS] = {
    12582912, 8987794, 6291456, 4493897, 3495253, 2735416, 2097152, 1613194,
    1258291, 967916, 740171, 582542, 480264, 411206, 357469, 314573, 282128,
    256794, 234756
};

/* screen pixels per world unit at the middle of each band */
static const BajaFp band_scale_fp[BAJA_ROAD_BANDS] = {
    54613, 76459, 109227, 152917, 196608, 251221, 327680, 425984, 546133,
    709973, 928427, 1179648, 1430869, 1671168, 1922389, 2184533, 2435755,
    2676053, 2927275
};

/* screen pixels per world unit, and the depth, at each band boundary */
static const BajaFp band_edge_scale_fp[BAJA_ROAD_BANDS + 1] = {
    39719, 63716, 89951, 127431, 172032, 220585, 284402, 370421, 478634,
    617368, 804636, 1039068, 1293171, 1541711, 1787997, 2045095, 2303314,
    2550256, 2796032, 3252527
};

static const BajaFp band_edge_depth_fp[BAJA_ROAD_BANDS + 1] = {
    17301504, 10785353, 7639625, 5392677, 3994575, 3115334, 2416284, 1855173,
    1435743, 1113104, 854044, 661357, 531403, 445735, 384338, 336021, 298350,
    269461, 245775, 211280
};

/* Pixels per metre at each depth the object projection handles, in 8.8: one
 * eighth of a metre apart up to 32 metres, then a metre apart to the far end
 * of the funnel.  Filled once so no object ever costs a division. */
#define SCALE_FINE_ENTRIES 256
#define SCALE_FINE_SHIFT (BAJA_FP_SHIFT - 3)
#define SCALE_FAR_ENTRIES 240
static uint16_t scale_by_depth[SCALE_FINE_ENTRIES + SCALE_FAR_ENTRIES];
/* Which band owns each whole metre of depth, for draw order and crests. */
static uint8_t band_by_depth[SCALE_FAR_ENTRIES + 32];
static uint8_t depth_tables_ready = 0;

static void build_depth_tables(BajaServiceHook service_hook)
{
    uint32_t i;
    if (depth_tables_ready) return;
    for (i = 1; i < SCALE_FINE_ENTRIES; ++i) {
        uint32_t scale = (40960UL * 8UL) / i;
        scale_by_depth[i] = (uint16_t)(scale > 65535UL ? 65535UL : scale);
        if ((i & 63U) == 0U && service_hook != NULL) service_hook();
    }
    scale_by_depth[0] = 65535U;
    for (i = 0; i < SCALE_FAR_ENTRIES; ++i) {
        scale_by_depth[SCALE_FINE_ENTRIES + i] = (uint16_t)(40960UL / (32U + i));
        if ((i & 63U) == 0U && service_hook != NULL) service_hook();
    }
    for (i = 0; i < SCALE_FAR_ENTRIES + 32; ++i) {
        BajaFp depth = baja_fp_from_int((int32_t)i);
        uint8_t band = BAJA_ROAD_BANDS - 1;
        while (band > 0 && depth > band_depth_fp[band]) --band;
        band_by_depth[i] = band;
    }
    depth_tables_ready = 1;
}

static void zero_bytes(void *memory, uint32_t bytes)
{
    uint8_t *cursor = (uint8_t *)memory;
    uint32_t index;
    for (index = 0; index < bytes; ++index) cursor[index] = 0U;
}

static BajaFp fp_abs(BajaFp value)
{
    return value < 0 ? -value : value;
}

static BajaFp fp_clamp(BajaFp value, BajaFp low, BajaFp high)
{
    if (value < low) return low;
    if (value > high) return high;
    return value;
}

static BajaFp fp_approach(BajaFp value, BajaFp target, BajaFp rate)
{
    if (value < target) {
        value += rate;
        return value > target ? target : value;
    }
    if (value > target) {
        value -= rate;
        return value < target ? target : value;
    }
    return value;
}

BajaFp baja_fp_div(BajaFp a, BajaFp b)
{
    if (b == 0) return 0;
    return (BajaFp)(((int64_t)a * BAJA_FP_ONE) / b);
}

static BajaFp smoothstep(BajaFp t)
{
    BajaFp t2 = baja_fp_mul(t, t);
    return baja_fp_mul(t2, (3 * BAJA_FP_ONE) - (2 * t));
}

/* Deterministic value noise over course distance.  It never advances on its
 * own, so a parked vehicle cannot be shaken into moving. */
static int32_t course_noise(BajaFp s, uint32_t salt)
{
    uint32_t n = (uint32_t)(s >> 14) + (salt * 0x9e3779b9UL);
    n ^= n >> 15;
    n *= 0x85ebca6bUL;
    n ^= n >> 13;
    n *= 0xc2b2ae35UL;
    n ^= n >> 16;
    return (int32_t)((n >> 20) & 0x1ffU) - 256;
}

static void build_track(BajaTrack *track, uint8_t stage, BajaServiceHook service_hook)
{
    /* Ensenada: a fast coastal opening, a pair of cliff-side bends, a crest,
     * then a technical descent into the finish straight. */
    static const TrackPiece ensenada[] = {
        {24, 0, 0},
        {26, 250, 240},
        {16, 0, 700},
        {12, -385, -560},
        {24, -240, -880},
        {18, 0, -160},
        {26, 430, 160},
        {16, -160, 950},
        {12, 0, -720},
        {28, -350, -240},
        {20, 190, 320},
        {18, -250, 800},
        {12, 320, -950},
        {26, 140, -320},
        {20, -200, 240},
        {24, 0, 0},
        {28, 240, -160},
        {22, -300, 160},
        {26, 160, 400},
        {30, 0, -240},
        {24, -260, 0},
        {14, 0, 680},
        {10, 370, -730},
        {14, -285, -80},
        {22, 0, 0}
    };
    /* The vineyard road threads tight switchbacks between long rows of
     * vines. Each line below is a 1024 m sector. */
    static const TrackPiece guadalupe[] = {
        {16,0,0}, {22,-330,190}, {24,405,350}, {20,-395,-260}, {26,275,230}, {20,0,-80},
        {30,-210,350}, {16,390,580}, {14,180,-320}, {20,-455,-320}, {24,425,150}, {24,-150,0},
        {22,310,200}, {22,-370,150}, {24,0,-180}, {14,-440,100}, {24,395,340}, {22,0,-80},
        {26,-290,280}, {16,270,500}, {12,410,-360}, {24,-410,-210}, {20,210,0}, {30,0,0}
    };
    /* Ojos Negros: steep ridges, a double crest and a downhill slalom. */
    static const TrackPiece ojos[] = {
        {20,0,0}, {18,230,720}, {14,0,-730}, {28,-300,10}, {24,80,970}, {12,0,-860}, {12,120,-400},
        {28,265,200}, {18,-210,890}, {14,0,-670}, {22,-350,-300}, {24,265,830}, {12,50,-700}, {10,0,-130},
        {24,-210,250}, {16,0,905}, {12,0,-780}, {16,0,890}, {12,0,-900}, {28,340,-220}, {20,-320,170},
        {22,-170,800}, {14,60,-810}, {20,410,-250}, {22,-390,210}, {16,0,720}, {12,0,-800}, {22,0,0}
    };
    /* San Felipe: long exposed washes linked by broad, fast sweepers. */
    static const TrackPiece felipe[] = {
        {42,0,10}, {28,190,140}, {26,-235,-80}, {32,0,40},
        {32,0,60}, {36,-260,130}, {26,285,230}, {34,0,-130},
        {34,205,70}, {22,0,610}, {12,-20,-620}, {32,-255,-100}, {28,165,110},
        {28,0,0}, {24,-300,270}, {22,340,-160}, {18,-180,80}, {36,0,0}
    };
    static const TrackPiece *const courses[] = {ensenada, guadalupe, ojos, felipe};
    static const uint8_t sizes[] = {
        sizeof(ensenada)/sizeof(*ensenada), sizeof(guadalupe)/sizeof(*guadalupe),
        sizeof(ojos)/sizeof(*ojos), sizeof(felipe)/sizeof(*felipe)
    };
    const TrackPiece *pieces = courses[stage];
    BajaFp heading = 0;
    BajaFp current_curve = 0;
    BajaFp current_grade = 0;
    uint16_t segment = 0;
    uint16_t piece;

    zero_bytes(track, (uint32_t)sizeof(*track));
    track->segment_length = SEGMENT_LENGTH;
    track->total_length = SEGMENT_LENGTH * BAJA_TRACK_SEGMENTS;

    for (piece = 0; piece < sizes[stage]; ++piece) {
        BajaFp target_curve = FP_RATIO(pieces[piece].curve_milli, 1000);
        BajaFp target_grade = FP_RATIO(pieces[piece].grade_milli, 1000);
        BajaFp start_curve = current_curve;
        BajaFp start_grade = current_grade;
        int16_t i;

        for (i = 0; i < pieces[piece].count && segment < BAJA_TRACK_SEGMENTS; ++i) {
            BajaFp t = (BajaFp)(((int32_t)(i + 1) * BAJA_FP_ONE) / pieces[piece].count);
            BajaFp blend = smoothstep(t);
            current_curve = start_curve + baja_fp_mul(target_curve - start_curve, blend);
            current_grade = start_grade + baja_fp_mul(target_grade - start_grade, blend);
            track->curvature[segment] = current_curve;
            track->grade[segment] = current_grade;
            heading += current_curve;
            track->center_x[segment + 1] = track->center_x[segment] + heading;
            track->height[segment + 1] = track->height[segment] + current_grade;
            ++segment;
            if (service_hook != NULL && (segment & 7U) == 0U) service_hook();
        }
    }
    /* Any unclaimed tail runs straight and level so the finish reads clearly. */
    while (segment < BAJA_TRACK_SEGMENTS) {
        track->curvature[segment] = 0;
        track->grade[segment] = 0;
        track->center_x[segment + 1] = track->center_x[segment] + heading;
        track->height[segment + 1] = track->height[segment];
        ++segment;
    }
    /* Grade the next bend by its peak, not the nearly straight turn-in.
     * Warn about a jump over the last 64 metres before the takeoff. */
    for (segment = 0; segment + 10 < BAJA_TRACK_SEGMENTS; ++segment) {
        BajaFp turn = track->curvature[segment+7];
        BajaFp next = track->curvature[segment+10];
        if (fp_abs(next)>fp_abs(turn) && (turn ^ next)>=0) turn=next;
        if (fp_abs(turn)>FP_RATIO(14,100))
            track->note[segment] = (uint8_t)((turn<0 ? 1 : 2) + (fp_abs(turn)>FP_RATIO(29,100) ? 2 : 0));
        if ((segment & 63U)==0 && service_hook) service_hook();
    }
    for (segment = 8; segment+2 < BAJA_TRACK_SEGMENTS; ++segment) {
        if (track->grade[segment]>0 && track->grade[segment+1]<=0 &&
            track->grade[segment]-track->grade[segment+1]>CREST_DROP) {
            for (uint16_t j=1;j<=8;++j) track->note[segment-j]=5;
        }
        if ((segment & 63U)==0 && service_hook) service_hook();
    }
}

void baja_track_init_cooperative(BajaTrack *track, BajaServiceHook service_hook)
{
    build_track(track, BAJA_ENSENADA, service_hook);
}

void baja_track_init(BajaTrack *track)
{
    baja_track_init_cooperative(track, NULL);
}

void baja_track_sample(const BajaTrack *track, BajaFp s, BajaFp *x,
                       BajaFp *y, BajaFp *curve)
{
    int32_t segment;
    BajaFp local;
    BajaFp t;

    if (s < 0) s = 0;
    if (s >= track->total_length) s = track->total_length - 1;
    segment = (int32_t)(s >> BAJA_SEGMENT_SHIFT);
    if (segment >= BAJA_TRACK_SEGMENTS) segment = BAJA_TRACK_SEGMENTS - 1;
    local = s & (SEGMENT_LENGTH - 1);
    t = local >> SEGMENT_T_SHIFT;
    if (x != NULL) {
        *x = track->center_x[segment] +
             baja_fp_mul(track->center_x[segment + 1] - track->center_x[segment], t);
    }
    if (y != NULL) {
        *y = track->height[segment] +
             baja_fp_mul(track->height[segment + 1] - track->height[segment], t);
    }
    if (curve != NULL) *curve = track->curvature[segment];
}

BajaFp baja_track_heading(const BajaTrack *track, BajaFp s)
{
    int32_t segment;
    if (s < 0) s = 0;
    if (s >= track->total_length) s = track->total_length - 1;
    segment = (int32_t)(s >> BAJA_SEGMENT_SHIFT);
    if (segment >= BAJA_TRACK_SEGMENTS) segment = BAJA_TRACK_SEGMENTS - 1;
    return track->center_x[segment + 1] - track->center_x[segment];
}

/* The camera looks along the road, not along a fixed world axis.  Everything
 * the renderer sees is therefore measured against the tangent taken at the
 * player: only real curvature and real grade bend the view.  Without this the
 * accumulated heading would drag the whole course sideways under the car. */
void baja_track_frame_init(const BajaTrack *track, BajaFp base_s, BajaTrackFrame *frame)
{
    int32_t segment;
    if (frame == NULL) return;
    if (base_s < 0) base_s = 0;
    if (base_s >= track->total_length) base_s = track->total_length - 1;
    segment = (int32_t)(base_s >> BAJA_SEGMENT_SHIFT);
    if (segment >= BAJA_TRACK_SEGMENTS) segment = BAJA_TRACK_SEGMENTS - 1;
    frame->base_s = base_s;
    baja_track_sample(track, base_s, &frame->base_x, &frame->base_y, NULL);
    frame->heading = track->center_x[segment + 1] - track->center_x[segment];
    frame->grade = track->height[segment + 1] - track->height[segment];
}

void baja_track_frame_sample(const BajaTrack *track, const BajaTrackFrame *frame,
                             BajaFp s, BajaFp *lateral, BajaFp *rise)
{
    BajaFp x = 0;
    BajaFp y = 0;
    BajaFp segments;

    if (s >= track->total_length) s = track->total_length - 1;
    baja_track_sample(track, s, &x, &y, NULL);
    segments = (s - frame->base_s) >> SEGMENT_T_SHIFT;
    if (lateral != NULL) {
        *lateral = x - frame->base_x - baja_fp_mul(frame->heading, segments);
    }
    if (rise != NULL) {
        *rise = y - frame->base_y - baja_fp_mul(frame->grade, segments);
    }
}

BajaHazard baja_scenery_hazard(uint8_t kind)
{
    switch ((BajaSceneryKind)kind) {
    case BAJA_SCENERY_ROCK_PALE:
    case BAJA_SCENERY_ROCK_GREY:
    case BAJA_SCENERY_CYPRESS:
    case BAJA_SCENERY_PINE:
    case BAJA_SCENERY_VALLE_SIGN:
    case BAJA_SCENERY_OJOS_SIGN:
    case BAJA_SCENERY_FELIPE_SIGN:
    case BAJA_SCENERY_PALM:
    case BAJA_SCENERY_CACTUS:
    case BAJA_SCENERY_CHEVRON:
    case BAJA_SCENERY_CROWD:
    case BAJA_SCENERY_SIGN_ENSENADA:
    case BAJA_SCENERY_SIGN_PACIFIC:
    case BAJA_SCENERY_SIGN_BAJA:
    case BAJA_SCENERY_TYRES:
    case BAJA_SCENERY_DRUMS:
    case BAJA_SCENERY_BOULDERS:
    case BAJA_SCENERY_PIT_TENT:
    case BAJA_SCENERY_CROWD_BIG:
        return BAJA_HAZARD_SOLID;
    case BAJA_SCENERY_VINES:
    case BAJA_SCENERY_BEACON:
    case BAJA_SCENERY_YUCCA:
    case BAJA_SCENERY_AGAVE:
    case BAJA_SCENERY_BUSH:
    case BAJA_SCENERY_FLAG:
        return BAJA_HAZARD_SOFT;
    default:
        return BAJA_HAZARD_NONE;
    }
}

/* Append a prop, keeping the list strictly ordered by course distance so the
 * renderer can window it with one cursor. */
static void place_scenery(BajaSim *sim, uint16_t *count, BajaFp s, BajaFp e, uint8_t kind)
{
    BajaScenery *item;
    if (*count >= BAJA_SCENERY_COUNT) return;
    if (*count > 0U && s <= sim->scenery[*count - 1U].s) {
        s = sim->scenery[*count - 1U].s + FP_RATIO(1, 2);
    }
    if (s >= sim->track.total_length) return;
    item = &sim->scenery[*count];
    item->s = s;
    item->e = e;
    item->kind = kind;
    item->reserved[0] = 0;
    item->reserved[1] = 0;
    item->reserved[2] = 0;
    ++*count;
}

/* Ensenada's roadside: the sea side to the left is palms, pale rock, agave
 * and flags; the hillside to the right is cactus, grey rock and scrub.
 * Chevrons line the outside of every real bend, crowds gather at the start
 * and the finish, a sign passes every few hundred metres, and gantries stand
 * over the road at each end.  Everything is read from the course, so the
 * same course always dresses the same way. */
static void reset_scenery(BajaSim *sim, BajaServiceHook service_hook)
{
    static const uint8_t sea_kinds[8] = {
        BAJA_SCENERY_PALM, BAJA_SCENERY_ROCK_PALE, BAJA_SCENERY_AGAVE,
        BAJA_SCENERY_TYRES, BAJA_SCENERY_BUSH, BAJA_SCENERY_FLAG,
        BAJA_SCENERY_DRUMS, BAJA_SCENERY_ROCK_GREY
    };
    static const uint8_t hill_kinds[8] = {
        BAJA_SCENERY_CACTUS, BAJA_SCENERY_BOULDERS, BAJA_SCENERY_AGAVE,
        BAJA_SCENERY_BUSH, BAJA_SCENERY_CACTUS, BAJA_SCENERY_ROCK_GREY,
        BAJA_SCENERY_BUSH, BAJA_SCENERY_BOULDERS
    };
    static const uint8_t terrain[3][8] = {
        {BAJA_SCENERY_VINES, BAJA_SCENERY_CYPRESS, BAJA_SCENERY_BUSH, BAJA_SCENERY_VINES,
         BAJA_SCENERY_ROCK_PALE, BAJA_SCENERY_VINES, BAJA_SCENERY_CYPRESS, BAJA_SCENERY_VINES},
        {BAJA_SCENERY_PINE, BAJA_SCENERY_BEACON, BAJA_SCENERY_ROCK_GREY, BAJA_SCENERY_PINE,
         BAJA_SCENERY_BOULDERS, BAJA_SCENERY_BEACON, BAJA_SCENERY_PINE, BAJA_SCENERY_AGAVE},
        {BAJA_SCENERY_YUCCA, BAJA_SCENERY_ROCK_PALE, BAJA_SCENERY_CACTUS, BAJA_SCENERY_AGAVE,
         BAJA_SCENERY_CACTUS, BAJA_SCENERY_BUSH, BAJA_SCENERY_YUCCA, BAJA_SCENERY_CACTUS}
    };
    const uint8_t *west = sim->stage ? terrain[sim->stage - 1] : sea_kinds;
    const uint8_t *east = sim->stage ? terrain[sim->stage - 1] : hill_kinds;
    /* Both ends of the course are busy: spectators, flags, a pit awning. */
    static const uint8_t crowd_kinds[4] = {
        BAJA_SCENERY_CROWD, BAJA_SCENERY_FLAG, BAJA_SCENERY_CROWD_BIG, BAJA_SCENERY_PIT_TENT
    };
    static const uint8_t sign_kinds[3] = {
        BAJA_SCENERY_SIGN_ENSENADA, BAJA_SCENERY_SIGN_PACIFIC, BAJA_SCENERY_SIGN_BAJA
    };
    const BajaFp total = sim->track.total_length;
    const BajaFp step = sim->stage == BAJA_SAN_FELIPE ? FP_RATIO(9, 1) : FP_RATIO(7, 1);
    BajaFp s = FP_RATIO(6, 1);
    uint16_t count = 0;
    uint16_t slot = 0;
    uint8_t signs = 0;
    BajaFp checkpoint = FP_RATIO(1024,1);

    place_scenery(sim, &count, FP_RATIO(12, 1), 0, BAJA_SCENERY_GANTRY_START);
    while (s < total - FP_RATIO(24, 1)) {
        int32_t noise = course_noise(s, 7U + slot);
        int32_t pick = course_noise(s, 31U + slot + 17U * sim->stage);
        BajaFp curve;
        BajaFp offset = FP_RATIO(125, 100) + ((BajaFp)(noise + 256) * 90);
        uint8_t left = (uint8_t)((slot & 1U) == 0U);
        baja_track_sample(&sim->track, s, NULL, NULL, &curve);

        if (s>=checkpoint && count < BAJA_SCENERY_COUNT-1) {
            place_scenery(sim, &count, checkpoint, 0, BAJA_SCENERY_SPLIT);
            checkpoint += FP_RATIO(1024,1);
        }
        if (count >= BAJA_SCENERY_COUNT - 1U) break;
        if (curve > FP_RATIO(15, 100) || curve < -FP_RATIO(15, 100)) {
            /* The outside of a bend is lined with chevrons the player can
             * read before arriving; the inside keeps its scrub. */
            BajaFp outside = curve > 0 ? -FP_RATIO(13, 10) : FP_RATIO(13, 10);
            BajaFp inside = -outside + (curve > 0 ? (BajaFp)(noise + 256) * 60
                                                  : -(BajaFp)(noise + 256) * 60);
            if ((slot & 1U) == 0U) {
                place_scenery(sim, &count, s, outside, BAJA_SCENERY_CHEVRON);
            } else {
                place_scenery(sim, &count, s, inside,
                              curve > 0 ? east[pick & 7] : west[pick & 7]);
            }
        } else if (s < FP_RATIO(110, 1) || s > total - FP_RATIO(170, 1)) {
            /* Spectators and flags crowd both ends of the course. */
            place_scenery(sim, &count, s, left ? -FP_RATIO(14, 10) : FP_RATIO(14, 10),
                          crowd_kinds[(slot >> 1) & 3U]);
        } else if ((slot % 26U) == 20U) {
            place_scenery(sim, &count, s, left ? -FP_RATIO(15, 10) : FP_RATIO(15, 10),
                          sim->stage ? BAJA_SCENERY_VALLE_SIGN + sim->stage - 1 : sign_kinds[signs % 3U]);
            ++signs;
        } else if ((slot % 40U) == 7U) {
            /* A knot of spectators on the hill side now and then. */
            place_scenery(sim, &count, s, FP_RATIO(16, 10),
                          (slot & 0x40U) ? BAJA_SCENERY_CROWD_BIG : BAJA_SCENERY_CROWD);
        } else {
            place_scenery(sim, &count, s, left ? -offset : offset,
                          left ? west[pick & 7] : east[pick & 7]);
            /* Leave the timed gate at its exact course distance. A second
             * prop beyond it would force the sorted inserter to move it. */
            if ((pick & 0x30) == 0x30 && s + FP_RATIO(3, 1) < checkpoint) {
                place_scenery(sim, &count, s + FP_RATIO(3, 1),
                              left ? offset + FP_RATIO(2, 10) : -offset - FP_RATIO(2, 10),
                              left ? east[(pick >> 3) & 7] : west[(pick >> 3) & 7]);
            }
        }
        s += step + (BajaFp)noise * 8;
        ++slot;
        /* Several hundred props with two hashes each is longer than a
         * hardware watchdog period on the 68000. */
        if ((slot & 31U) == 0U && service_hook != NULL) service_hook();
    }
    place_scenery(sim, &count, total - 1, 0, BAJA_SCENERY_GANTRY_FINISH);
    while (count < BAJA_SCENERY_COUNT) {
        /* Unused entries park past the finish where nothing draws them. */
        BajaScenery *item = &sim->scenery[count];
        item->s = total + (BajaFp)count;
        item->e = FP_RATIO(2, 1);
        item->kind = BAJA_SCENERY_BUSH;
        item->reserved[0] = 0;
        item->reserved[1] = 0;
        item->reserved[2] = 0;
        ++count;
    }
}

static void reset_rivals(BajaSim *sim)
{
    static const BajaFp start_s[BAJA_RIVAL_COUNT] = {
        FP_RATIO(5, 1), FP_RATIO(10, 1), FP_RATIO(18, 1)
    };
    static const BajaFp start_e[BAJA_RIVAL_COUNT] = {
        FP_RATIO(-55, 100), FP_RATIO(53, 100), FP_RATIO(-14, 100)
    };
    static const BajaFp pace[BAJA_RIVAL_COUNT] = {
        FP_RATIO(708, 1000), FP_RATIO(754, 1000), FP_RATIO(777, 1000)
    };
    static const uint8_t profiles[BAJA_RIVAL_COUNT] = {0, 1, 0};
    uint8_t i;

    zero_bytes(sim->rivals, (uint32_t)sizeof(sim->rivals));
    for (i = 0; i < BAJA_RIVAL_COUNT; ++i) {
        BajaRival *rival = &sim->rivals[i];
        rival->s = start_s[i];
        rival->e = start_e[i];
        rival->target_e = start_e[i];
        rival->speed = 0;
        rival->decision_timer = 135;
        rival->preferred_speed = pace[i];
        if (sim->stage == BAJA_GUADALUPE) rival->preferred_speed += FP_RATIO(65,10000);
        if (sim->stage == BAJA_SAN_FELIPE && i != 2) rival->preferred_speed += FP_RATIO(9,1000);
        rival->profile = profiles[i];
        rival->was_ahead = 1;
        rival->active = 1;
    }
}

void baja_sim_init_cooperative(BajaSim *sim, BajaServiceHook service_hook)
{
    zero_bytes(sim, (uint32_t)sizeof(*sim));
    sim->service_hook = service_hook;
    build_depth_tables(service_hook);
    baja_track_init_cooperative(&sim->track, service_hook);
    reset_scenery(sim, service_hook);
    sim->phase = BAJA_PHASE_SPLASH;
    sim->driver = BAJA_DRIVER_MAX;
    sim->surface = BAJA_SURFACE_ROAD;
    sim->position = BAJA_RIVAL_COUNT + 1;
    sim->gear = 1;
    reset_rivals(sim);
}

void baja_sim_init(BajaSim *sim)
{
    baja_sim_init_cooperative(sim, NULL);
}

static void reset_run(BajaSim *sim)
{
    sim->player_s = 0;
    sim->player_e = 0;
    sim->speed = 0;
    sim->steer = 0;
    sim->bounce = 0;
    sim->bounce_rate = 0;
    sim->surface = BAJA_SURFACE_ROAD;
    sim->position = BAJA_RIVAL_COUNT + 1;
    sim->collision_cooldown = 0;
    sim->rough_timer = 0;
    sim->air_timer = 0;
    sim->air_height = 0;
    sim->hazard_cooldown = 0;
    sim->scenery_cursor = 0;
    sim->hazards = 0;
    sim->collision_event = 0;
    sim->dust_event = 0;
    sim->hazard_event = 0;
    sim->jump_event = 0;
    sim->collisions = 0;
    sim->overtakes = 0;
    sim->race_frames = 0;
    sim->lateral_speed = 0;
    sim->boost = BAJA_BOOST_FULL / 2;
    sim->boost_timer = sim->slide = sim->drafting = sim->paused = 0;
    sim->pass_event = sim->landing_event = sim->turn = 0;
    sim->clean_steps = sim->split_count = 0;
    sim->boost_window = sim->brake_window = sim->drift_lock = 0;
    sim->launch = sim->drift_steps = sim->exit_boost = 0;
    sim->clean_passes = sim->drift_exits = sim->perfect_start = 0;
    sim->max_speed = sim->on_road = 0;
    zero_bytes(sim->split_frames, sizeof(sim->split_frames));
    sim->gear = 1;
    reset_rivals(sim);
}

#ifdef BAJA_PACKED_COURSES
#include "courses.inc"
#endif

void baja_sim_set_stage(BajaSim *sim, uint8_t stage)
{
    if (stage >= BAJA_STAGE_COUNT || sim->stage == stage) return;
    sim->stage = stage;
#ifdef BAJA_PACKED_COURSES
    /* Copy the precomputed tables from program ROM on a selector change.
     * Use word-sized copies so the 68000 can keep polling between taps. */
    const BajaTrack *t = &courses[stage].track;
    for (uint16_t i = 0; i < BAJA_TRACK_SEGMENTS; ++i) {
        sim->track.center_x[i] = t->center_x[i];
        sim->track.height[i] = t->height[i];
        sim->track.grade[i] = t->grade[i];
        sim->track.note[i] = t->note[i];
        sim->track.curvature[i] = t->curvature[i];
    }
    sim->track.center_x[BAJA_TRACK_SEGMENTS] = t->center_x[BAJA_TRACK_SEGMENTS];
    sim->track.height[BAJA_TRACK_SEGMENTS] = t->height[BAJA_TRACK_SEGMENTS];
    sim->track.segment_length = t->segment_length;
    sim->track.total_length = t->total_length;
    for (uint16_t i = 0; i < BAJA_SCENERY_COUNT; ++i)
        sim->scenery[i] = courses[stage].scenery[i];
#else
    build_track(&sim->track, stage, sim->service_hook);
    reset_scenery(sim, sim->service_hook);
#endif
    reset_run(sim);
}

void baja_sim_begin_race(BajaSim *sim)
{
    reset_run(sim);
    sim->phase = BAJA_PHASE_RACING;
    sim->phase_frame = 0;
}

static void update_surface(BajaSim *sim)
{
    BajaFp lateral = fp_abs(sim->player_e);
    if (lateral <= ROAD_EDGE) sim->surface = BAJA_SURFACE_ROAD;
    else if (lateral <= SHOULDER_EDGE) sim->surface = BAJA_SURFACE_SHOULDER;
    else sim->surface = BAJA_SURFACE_DIRT;
}

static void earn_boost(BajaSim *sim, uint16_t amount)
{
    uint16_t total = (uint16_t)(sim->boost + amount);
    if (!sim->boost_timer) sim->boost = total > BAJA_BOOST_FULL ? BAJA_BOOST_FULL : (uint8_t)total;
}

/* All four cars respond to the same terrain under their own wheels.
 * The vineyard's loose turns scrub speed, the night ridges load the
 * engine, and the dry lake beds let fifth gear stretch its legs. */
static BajaFp terrain_pace(const BajaSim *sim, uint16_t section)
{
    BajaFp bend;
    switch (sim->stage) {
    case BAJA_GUADALUPE:
        bend = fp_abs(sim->track.curvature[section]) - FP_RATIO(16,100);
        return bend > 0 ? -(bend >> 1) : 0;
    case BAJA_OJOS_NEGROS:
        return -(sim->track.grade[section] >> 4);
    case BAJA_SAN_FELIPE:
        bend = fp_abs(sim->track.curvature[section]);
        return FP_RATIO(7,100) - (bend >> 3);
    default:
        return 0;
    }
}

static void update_player(BajaSim *sim, uint8_t input)
{
    BajaFp target_steer = 0;
    BajaFp speed_ratio, lateral_response, curve_force, roughness, curve;
    BajaFp speed_cap = ROAD_SPEED_CAP;
    int32_t noise;
    int32_t index = sim->player_s >> BAJA_SEGMENT_SHIFT;
    uint8_t brake = input & BAJA_INPUT_BRAKE;
    uint8_t power = input & BAJA_INPUT_THROTTLE;
    uint8_t i;
    update_surface(sim);
    sim->drafting = 0;
    if (sim->boost_timer) --sim->boost_timer;
    if (sim->launch) --sim->launch;
    if (sim->exit_boost) --sim->exit_boost;
    if (sim->drift_lock) --sim->drift_lock;
    if (sim->brake_window) --sim->brake_window;
    if (sim->boost_window) --sim->boost_window;
    if (brake || sim->surface != BAJA_SURFACE_ROAD) {
        sim->launch = sim->boost_timer = sim->boost_window = sim->exit_boost = 0;
    }
    if (!power) sim->boost_window = sim->launch = 0;
    if (sim->surface == BAJA_SURFACE_ROAD && !brake && power) {
        /* Allow C just before a charge completes. A release, B or a wide
         * exit clears the request and holding C never triggers a second one. */
        if ((input & BAJA_INPUT_BOOST) && !(sim->previous_input & BAJA_INPUT_BOOST)
            && sim->speed > FP_RATIO(2,10) && !sim->boost_timer)
            sim->boost_window = 12;
        if (sim->boost == BAJA_BOOST_FULL && sim->boost_window) {
            sim->boost_window = 0;
            sim->boost = 0;
            sim->boost_timer = BAJA_BOOST_TICKS(sim->driver);
        }
        for (i = 0; i < BAJA_RIVAL_COUNT; ++i) {
            const BajaRival *r = &sim->rivals[i];
            BajaFp gap = r->s - sim->player_s;
            if (r->active && !r->finished && gap > baja_fp_from_int(3) &&
                gap < baja_fp_from_int(20) && sim->speed > FP_RATIO(35, 100) &&
                fp_abs(r->e - sim->player_e) < FP_RATIO(31, 100)) {
                sim->drafting = 1;
                earn_boost(sim, sim->stage == BAJA_SAN_FELIPE ? 4 : 2);
                break;
            }
        }
        if (++sim->clean_steps >= 12U) {
            sim->clean_steps = 0;
            earn_boost(sim, 1);
        }
    } else sim->clean_steps = 0;
    /* A controlled slide conserves momentum around the vineyard hairpins. */
    speed_cap += terrain_pace(sim, (uint16_t)index) >>
                 (sim->stage == BAJA_GUADALUPE && sim->slide);
    if (sim->boost_timer && power) speed_cap += FP_RATIO(17, 100);
    else if (sim->exit_boost && power) speed_cap += FP_RATIO(10, 100);
    else if (sim->drafting) speed_cap += FP_RATIO(28, 1000);
    /* Max holds boost for longer. Cruz can cut a tighter line across
     * loose shoulders and bring a slide back under control on the dirt. */
    if (sim->surface == BAJA_SURFACE_SHOULDER)
        speed_cap = sim->driver == BAJA_DRIVER_CRUZ ? FP_RATIO(68, 100) : FP_RATIO(61, 100);
    if (sim->surface == BAJA_SURFACE_DIRT)
        speed_cap = DIRT_SPEED_CAP + (sim->driver == BAJA_DRIVER_CRUZ ? FP_RATIO(5,100) : 0);
    if (brake) sim->speed -= BRAKE_BASE + (sim->speed >> 7);
    else if (!power) sim->speed -= COAST_BASE + (sim->speed >> 9);
    else if (sim->speed < speed_cap) {
        BajaFp drive = DRIVE_BASE + ((speed_cap - sim->speed) >> 6);
        if (sim->boost_timer) drive += FP_RATIO(9, 1000);
        else if (sim->launch || sim->exit_boost) drive += FP_RATIO(65,10000);
        sim->speed = fp_approach(sim->speed, speed_cap, drive);
    }
    /* Bleed momentum across the berm instead of snapping to dirt speed. */
    if (sim->speed > speed_cap) {
        BajaFp scrub = sim->surface == BAJA_SURFACE_DIRT ? FP_RATIO(11, 1000) : FP_RATIO(45, 10000);
        sim->speed = fp_approach(sim->speed, speed_cap, scrub);
    }
    if (sim->surface == BAJA_SURFACE_DIRT) sim->speed -= DIRT_DRAG;
    if (sim->speed < 0) sim->speed = 0;
    speed_ratio = sim->speed + sim->speed / 3;

    if ((input & 3U) == BAJA_INPUT_LEFT) target_steer = -BAJA_FP_ONE;
    if ((input & 3U) == BAJA_INPUT_RIGHT) target_steer = BAJA_FP_ONE;
    /* Bite sooner on a tap, lose a little less time changing lock, and
     * stop winding the steering in once the stick goes neutral. */
    {
        BajaFp rate = !target_steer ? FP_RATIO(17,100) :
            (sim->steer ^ target_steer) < 0 ? FP_RATIO(34,100) :
            fp_abs(sim->steer) < BAJA_FP_ONE / 3 ? FP_RATIO(13,100) : STEER_INPUT_RATE;
        sim->steer = fp_approach(sim->steer, target_steer, rate);
    }
    curve = sim->track.curvature[index];
    /* One press, one slide. Accept steering slightly after the brake tap.
     * A clean, timed release into the exit gives a short speed kick. */
    if (brake && !(sim->previous_input & BAJA_INPUT_BRAKE) && !sim->drift_lock
        && !sim->air_timer && sim->surface == BAJA_SURFACE_ROAD
        && sim->speed > FP_RATIO(46, 100)) sim->brake_window = 7;
    if (sim->slide) {
        --sim->slide;
        if (!target_steer || (sim->steer ^ target_steer) < 0) {
            if (sim->drift_steps >= 10 && sim->slide && power && !brake &&
                !sim->air_timer && sim->surface == BAJA_SURFACE_ROAD) {
                sim->exit_boost = 32;
                ++sim->drift_exits;
            }
            sim->slide = 0;
        }
        if (sim->speed < FP_RATIO(3,10) || sim->surface || sim->air_timer)
            sim->slide = 0;
    }
    if (sim->brake_window && target_steer && !sim->slide && !sim->air_timer
        && sim->surface == BAJA_SURFACE_ROAD && (sim->steer ^ target_steer) >= 0) {
        sim->slide = 32;
        sim->brake_window = sim->drift_steps = 0;
        sim->drift_lock = 45;
    }
    if (!sim->slide) sim->drift_steps = 0;
    sim->turn = sim->track.note[index];
    lateral_response = STEER_BASE_RESPONSE + baja_fp_mul_q8(STEER_SPEED_RESPONSE, speed_ratio);
    if (sim->surface == BAJA_SURFACE_DIRT)
        lateral_response -= lateral_response >> (sim->driver == BAJA_DRIVER_CRUZ ? 3 : 2);
    /* Give the front tyres purchase when steering back in from loose
     * ground. Releasing the stick never centres the car automatically. */
    if (sim->surface && target_steer && (target_steer ^ sim->player_e) < 0)
        lateral_response += lateral_response >> 2;
    if (sim->slide) {
        lateral_response += lateral_response >> 2;
        if ((curve ^ target_steer) >= 0 && fp_abs(curve) > FP_RATIO(14, 100)) {
            ++sim->drift_steps;
            earn_boost(sim, sim->stage == BAJA_GUADALUPE ? 6 : 3);
        }
    }
    if (sim->speed < FP_RATIO(1, 8))
        lateral_response = baja_fp_mul(lateral_response, sim->speed * 8);
    curve_force = baja_fp_mul_q8(baja_fp_mul_q8(speed_ratio, speed_ratio), curve);
    curve_force = baja_fp_mul(curve_force, CURVE_PULL);
    if (sim->slide) curve_force >>= 1;
    {
        BajaFp desired = baja_fp_mul(sim->steer, lateral_response) - curve_force;
        BajaFp difference = desired - sim->lateral_speed;
        if (sim->air_timer) sim->lateral_speed += difference / 16;
        else if (target_steer && (target_steer ^ sim->lateral_speed) < 0)
            sim->lateral_speed += difference / 2;
        else if (sim->surface) sim->lateral_speed += difference / 4;
        else sim->lateral_speed += difference / 3;
        if (sim->speed == 0 || fp_abs(sim->lateral_speed) < 4) sim->lateral_speed = 0;
        sim->player_e += sim->lateral_speed;
        sim->player_e = fp_clamp(sim->player_e, -MAX_LATERAL, MAX_LATERAL);
    }

    /* Suspension travel is read from the course, never from wall time. */
    roughness = sim->surface == BAJA_SURFACE_ROAD ? FP_RATIO(1, 40) : FP_RATIO(9, 100);
    if (sim->surface == BAJA_SURFACE_SHOULDER) roughness = FP_RATIO(5, 100);
    noise = course_noise(sim->player_s, 3U);
    sim->bounce_rate = baja_fp_mul(roughness, speed_ratio) * noise / 256;
    sim->bounce += sim->bounce_rate;
    sim->bounce = baja_fp_mul(sim->bounce, FP_RATIO(3, 5));
    sim->bounce = fp_clamp(sim->bounce, -FP_RATIO(1, 2), FP_RATIO(1, 2));

    /* A crest at speed throws the vehicle: the grade ahead falls away under
     * it, it flies for a moment with the steering gone light, and lands on
     * compressed suspension in a burst of dust. */
    if (sim->air_timer > 0U) {
        --sim->air_timer;
        /* Parabolic flight, with a separate spring impulse on touchdown. */
        sim->bounce = -baja_fp_mul(sim->air_height,
            FP_RATIO((int32_t)sim->air_timer * (AIR_FRAMES - sim->air_timer), AIR_FRAMES * AIR_FRAMES / 4));
        if (sim->air_timer == 0U) {
            sim->bounce = FP_RATIO(3, 10);
            sim->bounce_rate = FP_RATIO(1, 10);
            sim->landing_event = 1;
            if (sim->surface == BAJA_SURFACE_ROAD) earn_boost(sim, sim->stage == BAJA_OJOS_NEGROS ? 88 : 48);
            else sim->speed -= sim->speed >> 3;
        }
    } else if (speed_ratio > CREST_SPEED) {
        BajaFp grade_here = 0;
        BajaFp grade_ahead = 0;
        int32_t segment = (int32_t)(sim->player_s >> BAJA_SEGMENT_SHIFT);
        if (segment < BAJA_TRACK_SEGMENTS - 2) {
            grade_here = sim->track.grade[segment];
            grade_ahead = sim->track.grade[segment + 1];
        }
        if (grade_here > 0 && grade_ahead <= 0 && grade_here - grade_ahead > CREST_DROP) {
            sim->air_timer = AIR_FRAMES;
            sim->air_height = baja_fp_mul(speed_ratio, FP_RATIO(8, 10));
            sim->jump_event = 1;
        }
    }

    sim->dust_event = (uint8_t)(sim->speed > FP_RATIO(1, 10) &&
                                (sim->surface != BAJA_SURFACE_ROAD ||
                                 sim->speed > baja_fp_mul(ROAD_SPEED_CAP, FP_RATIO(1, 2))));
    if (sim->surface != BAJA_SURFACE_ROAD && sim->speed > FP_RATIO(1, 5)) {
        if (sim->rough_timer < 60U) ++sim->rough_timer;
    } else if (sim->rough_timer > 0U) {
        --sim->rough_timer;
    }

    sim->player_s += sim->speed;
    if (sim->split_count < 3 && sim->player_s >= baja_fp_from_int((sim->split_count + 1) * 1024)) {
        sim->split_frames[sim->split_count++] = sim->race_frames;
    }
    if (sim->player_s >= sim->track.total_length) {
        sim->phase = BAJA_PHASE_FINISHED;
        sim->phase_frame = 0;
    }
    update_surface(sim);

    {
        int32_t gear = baja_fp_to_int(baja_fp_mul(speed_ratio, baja_fp_from_int(5))) + 1;
        if (gear < 1) gear = 1;
        if (gear > 5) gear = 5;
        sim->gear = (uint8_t)gear;
    }
}

/* Rivals commit to a line before reaching a bend. A defender gets one
 * move, then holds the door open while the player is alongside. */
static void update_rival(BajaSim *sim, BajaRival *r)
{
    BajaFp gap, target, curve;
    uint16_t section;
    uint8_t j;
    if (!r->active || r->finished) return;
    gap = r->s - sim->player_s;
    section = (uint16_t)(r->s >> BAJA_SEGMENT_SHIFT);
    curve = sim->track.curvature[section + 6 < BAJA_TRACK_SEGMENTS ? section + 6 : section];
    if (r->collision_cooldown) --r->collision_cooldown;
    if (r->decision_timer) --r->decision_timer;
    else {
        int32_t noise = course_noise(r->s, (uint32_t)(r - sim->rivals) + 11U);
        r->target_e = fp_clamp(curve + noise * 105, -FP_RATIO(56,100), FP_RATIO(56,100));
        if (gap > baja_fp_from_int(6) && gap < baja_fp_from_int(20)) {
            if (r->profile) r->target_e = fp_clamp(sim->player_e, -FP_RATIO(48,100), FP_RATIO(48,100));
            else if (fp_abs(r->e - sim->player_e) < FP_RATIO(4,10))
                r->target_e = r->e > sim->player_e ? FP_RATIO(58,100) : -FP_RATIO(58,100);
        }
        if (r == &sim->rivals[2] && (gap < -baja_fp_from_int(10) || gap > baja_fp_from_int(20))) {
            BajaFp at = sim->track.curvature[section];
            r->target_e = fp_clamp(at + at - curve, -FP_RATIO(54,100), FP_RATIO(54,100));
        }
        r->decision_timer = r->profile ? 64 : (r == &sim->rivals[2] ? 48 : 90);
    }
    target = r->preferred_speed - baja_fp_mul_q8(fp_abs(curve), FP_RATIO(12,100));
    /* Pursuit runs have a finite duration and end before the final sprint.
     * Nobody can teleport to the leader or get a free finishing position. */
    if (gap < -baja_fp_from_int(38) && !r->recovery) r->recovery = 825;
    if (gap > baja_fp_from_int(13)) r->recovery = 0;
    if (r->recovery) {
        --r->recovery;
        if (r->s < sim->track.total_length - baja_fp_from_int(430))
            target = FP_RATIO(855,1000) - (fp_abs(curve) >> 3);
    } else if (gap > baja_fp_from_int(85)) target -= FP_RATIO(9,100);
    else if (gap > baja_fp_from_int(20)) target -= FP_RATIO(38,1000);

    if (gap < baja_fp_from_int(6) && gap > -baja_fp_from_int(8)
        && fp_abs(r->e - sim->player_e) < FP_RATIO(55,100)) {
        /* Commit to the nearer open side. A driver straddling the centre
         * must not make a pursuer change its mind on every tick. */
        if (sim->player_e > FP_RATIO(20,100)) r->target_e = -FP_RATIO(64,100);
        else if (sim->player_e < -FP_RATIO(20,100)) r->target_e = FP_RATIO(64,100);
        else r->target_e = r->e > 0 ? FP_RATIO(64,100) : -FP_RATIO(64,100);
        if (gap < 0 && r->speed > sim->speed) target = sim->speed;
    }
    for (j = 0; j < BAJA_RIVAL_COUNT; ++j) {
        const BajaRival *other = &sim->rivals[j];
        BajaFp lead = other->s - r->s;
        if (other == r || !other->active || other->finished || lead < 0 ||
            lead > baja_fp_from_int(10) || fp_abs(other->e - r->e) > FP_RATIO(53,100)) continue;
        /* Once alongside the player, follow traffic on this side instead
         * of swerving straight back into the player at every overlap. */
        if (gap > baja_fp_from_int(6) || gap < -baja_fp_from_int(8))
            r->target_e = other->e > 0 ? -FP_RATIO(62,100) : FP_RATIO(62,100);
        if (lead < baja_fp_from_int(4) && target > other->speed) target = other->speed;
    }
    r->e = fp_approach(r->e, r->target_e, r->profile ? FP_RATIO(85,10000) : FP_RATIO(12,1000));
    target += terrain_pace(sim, section);
    r->speed = fp_approach(r->speed, target, r->speed < target ?
        FP_RATIO(19,10000) + ((target - r->speed) >> 6) : FP_RATIO(44,10000));
    r->s += r->speed;
    if (r->s >= sim->track.total_length) {
        /* If both crossed on this physics step, compare the fractions of
         * the step each had left. A true tie favours the player. */
        BajaFp overshoot = r->s - sim->track.total_length;
        r->finished = sim->phase != BAJA_PHASE_FINISHED ||
            (uint32_t)overshoot * (uint16_t)sim->speed >
            (uint32_t)(sim->player_s - sim->track.total_length) * (uint16_t)r->speed;
        r->s = sim->track.total_length;
    }
    if (!r->finished && r->was_ahead && r->s < sim->player_s) {
        r->was_ahead = 0;
        ++sim->overtakes;
        sim->pass_event = 1;
        if (!r->collision_cooldown && sim->surface == BAJA_SURFACE_ROAD) {
            ++sim->clean_passes;
            earn_boost(sim, 60);
        }
    } else if (!r->was_ahead && r->s > sim->player_s + baja_fp_from_int(4)) r->was_ahead = 1;
}

static void check_collisions(BajaSim *sim)
{
    uint8_t i;
    sim->collision_event = 0;
    if (sim->collision_cooldown > 0) {
        --sim->collision_cooldown;
        return;
    }

    for (i = 0; i < BAJA_RIVAL_COUNT; ++i) {
        BajaRival *rival = &sim->rivals[i];
        BajaFp ds;
        BajaFp de;
        BajaFp contact_speed;
        if (!rival->active || rival->finished || rival->collision_cooldown != 0 ||
            rival->s < sim->player_s || sim->air_timer || !sim->speed) continue;
        ds = fp_abs(rival->s - sim->player_s);
        de = fp_abs(rival->e - sim->player_e);
        if (ds >= (VEHICLE_HALF_LENGTH * 2) || de >= (VEHICLE_HALF_WIDTH * 2)) continue;

        /* Contact scrubs speed toward the rival's pace and pushes the player
         * off the contact side without taking control away. */
        contact_speed = rival->speed;
        sim->speed = baja_fp_mul(sim->speed, FP_RATIO(86, 100));
        if (sim->speed > contact_speed) sim->speed -= (sim->speed - contact_speed) >> 1;
        sim->boost_timer = sim->launch = sim->exit_boost = sim->slide = 0;
        sim->drift_steps = sim->boost_window = sim->brake_window = 0;
        sim->bounce = FP_RATIO(15,100);
        rival->target_e = rival->e >= sim->player_e ? FP_RATIO(66,100) : -FP_RATIO(66,100);
        rival->decision_timer = 85;
        if (rival->e >= sim->player_e) sim->player_e -= FP_RATIO(11, 100);
        else sim->player_e += FP_RATIO(11, 100);
        sim->player_e = fp_clamp(sim->player_e, -MAX_LATERAL, MAX_LATERAL);

        sim->collision_cooldown = 40;
        rival->collision_cooldown = 90;
        sim->collision_event = 1;
        ++sim->collisions;
        break;
    }
}

/* Roadside props are real.  Off the road the player can strike them: a solid
 * one stops the vehicle almost dead and shoves it back toward the road, a soft
 * one scrubs speed.  The course list is ordered, so a cursor finds the props
 * alongside the player without a search. */
static void check_hazards(BajaSim *sim)
{
    uint16_t i;
    sim->hazard_event = 0;
    if (sim->air_timer || !sim->speed) return;
    if (sim->hazard_cooldown > 0U) {
        --sim->hazard_cooldown;
        return;
    }
    if (sim->scenery_cursor > 0U &&
        sim->scenery[sim->scenery_cursor - 1U].s >= sim->player_s - HAZARD_LENGTH) {
        sim->scenery_cursor = 0;
    }
    while (sim->scenery_cursor < BAJA_SCENERY_COUNT &&
           sim->scenery[sim->scenery_cursor].s < sim->player_s - HAZARD_LENGTH) {
        ++sim->scenery_cursor;
    }
    for (i = sim->scenery_cursor; i < BAJA_SCENERY_COUNT; ++i) {
        const BajaScenery *item = &sim->scenery[i];
        BajaHazard hazard;
        if (item->s > sim->player_s + HAZARD_LENGTH) break;
        if (fp_abs(item->e - sim->player_e) >= HAZARD_REACH) continue;
        hazard = baja_scenery_hazard(item->kind);
        if (hazard == BAJA_HAZARD_NONE) continue;
        if (hazard == BAJA_HAZARD_SOLID) {
            sim->speed = baja_fp_mul(sim->speed, FP_RATIO(30, 100));
            sim->player_e += item->e > 0 ? -FP_RATIO(25, 100) : FP_RATIO(25, 100);
            sim->bounce = FP_RATIO(4, 10);
            sim->bounce_rate = -FP_RATIO(1, 10);
            sim->hazard_cooldown = 45;
        } else {
            sim->speed = baja_fp_mul(sim->speed, FP_RATIO(70, 100));
            sim->bounce = FP_RATIO(15, 100);
            sim->hazard_cooldown = 20;
        }
        sim->player_e = fp_clamp(sim->player_e, -MAX_LATERAL, MAX_LATERAL);
        sim->hazard_event = (uint8_t)hazard;
        ++sim->hazards;
        break;
    }
}

static void update_position(BajaSim *sim)
{
    uint8_t position = 1;
    uint8_t i;
    for (i = 0; i < BAJA_RIVAL_COUNT; ++i) {
        if (sim->rivals[i].active && (sim->rivals[i].finished || sim->rivals[i].s > sim->player_s)) ++position;
    }
    sim->position = position;
}

void baja_sim_step(BajaSim *sim, uint8_t input)
{
    uint8_t pressed = (uint8_t)(input & (uint8_t)~sim->previous_input);
    ++sim->frame;
    ++sim->phase_frame;
    sim->collision_event = 0;
    sim->dust_event = 0;
    sim->hazard_event = 0;
    sim->jump_event = 0;
    sim->pass_event = sim->landing_event = 0;

    switch ((BajaPhase)sim->phase) {
    case BAJA_PHASE_SPLASH:
        if (sim->phase_frame >= SPLASH_FRAMES) {
            sim->phase = BAJA_PHASE_TITLE;
            sim->phase_frame = 0;
        }
        break;
    case BAJA_PHASE_TITLE:
        if ((pressed & BAJA_INPUT_START) != 0) {
            sim->phase = BAJA_PHASE_SELECT;
            sim->phase_frame = 0;
        }
        break;
    case BAJA_PHASE_SELECT:
        if (pressed & BAJA_INPUT_DOWN)
            baja_sim_set_stage(sim, (uint8_t)((sim->stage + 1) % BAJA_STAGE_COUNT));
        else if (pressed & BAJA_INPUT_UP)
            baja_sim_set_stage(sim, (uint8_t)((sim->stage + BAJA_STAGE_COUNT - 1) % BAJA_STAGE_COUNT));
        if ((pressed & (BAJA_INPUT_LEFT | BAJA_INPUT_RIGHT)) != 0) {
            sim->driver = (uint8_t)(sim->driver == BAJA_DRIVER_MAX ?
                                    BAJA_DRIVER_CRUZ : BAJA_DRIVER_MAX);
        }
        if ((pressed & (BAJA_INPUT_START | BAJA_INPUT_THROTTLE)) != 0) {
            zero_bytes(sim->leg_times, sizeof(sim->leg_times));
            zero_bytes(sim->leg_places, sizeof(sim->leg_places));
            reset_run(sim);
            sim->phase = BAJA_PHASE_COUNTDOWN;
            sim->phase_frame = 0;
        }
        break;
    case BAJA_PHASE_COUNTDOWN:
        if (!(input & BAJA_INPUT_THROTTLE) || (input & BAJA_INPUT_BRAKE)) sim->launch = 0;
        else if (sim->phase_frame >= COUNTDOWN_FRAMES - 24 && (pressed & BAJA_INPUT_THROTTLE))
            sim->launch = 40;
        if (sim->phase_frame >= COUNTDOWN_FRAMES) {
            if (sim->launch) {
                sim->perfect_start = 1;
                earn_boost(sim, 30);
            }
            sim->phase = BAJA_PHASE_RACING;
            sim->phase_frame = 0;
        }
        break;
    case BAJA_PHASE_RACING: {
        uint8_t i;
        if (pressed & BAJA_INPUT_START) {
            sim->paused ^= 1U;
            break;
        }
        if (sim->paused) {
            if (pressed & BAJA_INPUT_UP) {
                reset_run(sim);
                sim->phase = BAJA_PHASE_SELECT;
                sim->phase_frame = 0;
            } else if (pressed & BAJA_INPUT_BRAKE) {
                reset_run(sim);
                sim->phase = BAJA_PHASE_COUNTDOWN;
                sim->phase_frame = 0;
            }
            break;
        }
        ++sim->race_frames;
        update_player(sim, input);
        if (!sim->surface && sim->on_road < 65535) ++sim->on_road;
        if (sim->speed > sim->max_speed) sim->max_speed = (uint16_t)sim->speed;
        for (i = 0; i < BAJA_RIVAL_COUNT; ++i) update_rival(sim, &sim->rivals[i]);
        if (sim->phase == BAJA_PHASE_RACING) {
            check_collisions(sim);
            check_hazards(sim);
        } else {
            sim->player_s = sim->track.total_length;
            sim->speed = 0;
            sim->boost_timer = 0;
        }
        update_position(sim);
        if (sim->phase == BAJA_PHASE_FINISHED) {
            sim->leg_times[sim->stage] = sim->race_frames;
            sim->leg_places[sim->stage] = sim->position;
        }
        break;
    }
    case BAJA_PHASE_FINISHED:
        if ((pressed & BAJA_INPUT_BRAKE) && sim->phase_frame > 60U) {
            reset_run(sim);
            sim->phase = BAJA_PHASE_SELECT;
            sim->phase_frame = 0;
        } else if ((pressed & BAJA_INPUT_THROTTLE) && sim->phase_frame > 60U) {
            if (sim->stage == BAJA_STAGE_COUNT - 1) {
                baja_sim_set_stage(sim, BAJA_ENSENADA);
                sim->phase = BAJA_PHASE_SELECT;
            } else {
                baja_sim_set_stage(sim, (uint8_t)(sim->stage + 1));
                sim->phase = BAJA_PHASE_COUNTDOWN;
            }
            sim->phase_frame = 0;
        } else if ((pressed & BAJA_INPUT_START) != 0 && sim->phase_frame > 60U) {
            reset_run(sim);
            sim->phase = BAJA_PHASE_COUNTDOWN;
            sim->phase_frame = 0;
        }
        break;
    default:
        baja_sim_init(sim);
        break;
    }
    sim->previous_input = input;
}

void baja_view_init(const BajaSim *sim, BajaView *view)
{
    const BajaTrack *track = &sim->track;
    int32_t player_x;
    int32_t segment;
    BajaFp lateral;
    BajaFp rise;
    uint8_t k;
    if (view == NULL) return;
    baja_track_frame_init(track, sim->player_s, &view->frame);
    /* The camera follows the player only part of the way across the road.  A
     * band is drawn by translating one strip, and a translation cannot shear:
     * the further the camera sits from the road's centre line, the more each
     * near band's edge is wrong across its own height.  Tracking at sixty
     * percent keeps that error under a few pixels while the car still crosses
     * the screen visibly. */
    view->camera_lateral = (baja_fp_mul(sim->player_e, WORLD_ROAD_HALF) *
                            BAJA_CAMERA_TRACK_Q8) >> 8;
    view->camera_rise = CAMERA_HEIGHT;
    view->shake = sim->air_timer ? 0 :
        (int16_t)baja_fp_to_int(fp_clamp(baja_fp_mul(sim->bounce, SHAKE_PIXELS),
                                         -baja_fp_from_int(3), baja_fp_from_int(3)));
    /* Where the player's berth lands on screen: the rest of the lateral offset
     * the camera did not absorb, at the berth's own scale.  Beyond the road's
     * edge the excess is halved so the car never leaves the frame. */
    player_x = (baja_fp_mul(sim->player_e, WORLD_ROAD_HALF) - view->camera_lateral);
    /* 8.8 metres times 8.8 pixels per metre stays inside 32 bits. */
    player_x = ((player_x >> 8) * BAJA_PLAYER_SCALE_Q8) >> 16;
    if (player_x > PLAYER_SOFT_EDGE) {
        player_x = PLAYER_SOFT_EDGE + ((player_x - PLAYER_SOFT_EDGE) >> 1);
    } else if (player_x < -PLAYER_SOFT_EDGE) {
        player_x = -PLAYER_SOFT_EDGE + ((player_x + PLAYER_SOFT_EDGE) >> 1);
    }
    view->player_x = (int16_t)(BAJA_SCREEN_CENTER + player_x);

    /* Walk the segments ahead once.  In the road-tangent frame the road's
     * lateral offset and rise are both piecewise linear between segment
     * boundaries, and each boundary's value follows from the last with two
     * additions, so every later sample is a single interpolation. */
    segment = (int32_t)(view->frame.base_s >> BAJA_SEGMENT_SHIFT);
    if (segment >= BAJA_TRACK_SEGMENTS) segment = BAJA_TRACK_SEGMENTS - 1;
    view->local = view->frame.base_s & (SEGMENT_LENGTH - 1);
    lateral = track->center_x[segment] - view->frame.base_x +
              baja_fp_mul(view->frame.heading, view->local >> SEGMENT_T_SHIFT);
    rise = track->height[segment] - view->frame.base_y +
           baja_fp_mul(view->frame.grade, view->local >> SEGMENT_T_SHIFT);
    /* A chase camera lags the change in bearing. Ramp that yaw up over
     * the first 48m of visible road, leaving the tyre contact patch fixed.
     * Objects and road vertices sample the same bowed centre line. */
    BajaFp yaw = track->curvature[segment];
    if (segment + 3 < BAJA_TRACK_SEGMENTS)
        yaw = (yaw + track->curvature[segment + 3]) >> 1;
    int16_t start = (int16_t)(-12 * 136 - ((view->local >> 8) * 136 >> 8));
    int16_t yaw_q8 = (int16_t)(yaw >> 8);
    BajaFp far_offset = (int32_t)yaw_q8 * (48 * 136);
    for (k = 0; k <= BAJA_VIEW_SEGMENTS; ++k) {
        int32_t index = segment + k;
        BajaFp offset = far_offset;
        if (k <= 8) {
            offset = start < 0 ? 0 : start < 48 * 136 ? (int32_t)yaw_q8 * start : far_offset;
            start += 8 * 136;
        }
        view->seg_lateral[k] = lateral + offset;
        view->seg_rise[k] = rise;
        /* Past the end the course runs on straight and level. */
        if (index < BAJA_TRACK_SEGMENTS) {
            lateral += track->center_x[index + 1] - track->center_x[index] - view->frame.heading;
            rise += track->height[index + 1] - track->height[index] - view->frame.grade;
        }
    }
}

void baja_view_sample(const BajaView *view, BajaFp depth, BajaFp *lateral, BajaFp *rise)
{
    BajaFp ahead = view->local + depth;
    uint32_t k = (uint32_t)ahead >> BAJA_SEGMENT_SHIFT;
    int32_t t8;
    if (ahead < 0) { k = 0; ahead = 0; }
    if (k >= BAJA_VIEW_SEGMENTS) {
        if (lateral != NULL) *lateral = view->seg_lateral[BAJA_VIEW_SEGMENTS];
        if (rise != NULL) *rise = view->seg_rise[BAJA_VIEW_SEGMENTS];
        return;
    }
    /* Eight bits of fraction: one 16 by 16 multiply per interpolation. */
    t8 = (int32_t)(((uint32_t)ahead >> (BAJA_SEGMENT_SHIFT - 8)) & 0xffU);
    if (lateral != NULL) {
        *lateral = view->seg_lateral[k] +
                   (int32_t)(int16_t)((view->seg_lateral[k + 1] - view->seg_lateral[k]) >> 8) * t8;
    }
    if (rise != NULL) {
        *rise = view->seg_rise[k] +
                (int32_t)(int16_t)((view->seg_rise[k + 1] - view->seg_rise[k]) >> 8) * t8;
    }
}

/* Fraction of a segment as eight bits, so an interpolation is one 16 by 16
 * multiply: the segment delta in 8.8 metres times the fraction in 256ths. */
#define SEGMENT_T8_SHIFT (BAJA_SEGMENT_SHIFT - 8)

uint8_t baja_project_bands_in(const BajaSim *sim, const BajaView *view,
                              BajaRoadBand *bands)
{
    int16_t edge_y[BAJA_ROAD_BANDS + 1];
    BajaFp edge_lateral[BAJA_ROAD_BANDS + 1];
    const BajaFp *seg_lateral;
    const BajaFp *seg_rise;
    BajaFp local;
    BajaFp camera_lateral;
    int32_t camera_rise;
    int16_t horizon;
    int16_t limit;
    int32_t i;
    int32_t b;

    if (bands == NULL || view == NULL) return 0;
    seg_lateral = view->seg_lateral;
    seg_rise = view->seg_rise;
    local = view->local;
    camera_lateral = view->camera_lateral;
    camera_rise = view->camera_rise;
    horizon = (int16_t)(BAJA_HORIZON_Y + view->shake);

    /* One interpolation per band boundary gives both the row it projects to
     * and the road's lateral position there.  A band's centre is the mean of
     * its two boundaries, which is the translation that halves the shear
     * error at each end of the band. */
    for (i = 0; i <= BAJA_ROAD_BANDS; ++i) {
        BajaFp ahead = local + band_edge_depth_fp[i];
        uint32_t k = (uint32_t)ahead >> BAJA_SEGMENT_SHIFT;
        int32_t t8 = (int32_t)(((uint32_t)ahead >> SEGMENT_T8_SHIFT) & 0xffU);
        int32_t lateral = seg_lateral[k] +
            (int32_t)(int16_t)((seg_lateral[k + 1] - seg_lateral[k]) >> 8) * t8;
        int32_t rise = seg_rise[k] +
            (int32_t)(int16_t)((seg_rise[k + 1] - seg_rise[k]) >> 8) * t8;
        int32_t drop = (int32_t)(int16_t)((camera_rise - rise) >> 8) *
                       (int32_t)(int16_t)(band_edge_scale_fp[i] >> 8);
        edge_lateral[i] = lateral;
        edge_y[i] = (int16_t)(horizon + (int16_t)(drop >> 16));
    }

    limit = BAJA_SCREEN_HEIGHT;
    for (b = BAJA_ROAD_BANDS - 1; b >= 0; --b) {
        BajaRoadBand *band = &bands[b];
        int32_t lateral;
        int16_t top = edge_y[b];
        int16_t bottom = edge_y[b + 1];

        band->shaded = 0;
        if (bottom > limit) bottom = limit;
        if (top < 0) top = 0;
        if (top >= bottom || bottom <= 0) {
            band->visible = 0;
            band->height = 0;
            band->top_y = (int16_t)BAJA_SCREEN_HEIGHT;
            band->center_x = BAJA_SCREEN_CENTER;
            band->phase = 0;
            continue;
        }
        lateral = ((edge_lateral[b] + edge_lateral[b + 1]) >> 1) - camera_lateral;
        /* Keep a very distant hairpin from wrapping a signed 8.8
         * coordinate back onto the opposite side of the picture. */
        lateral = fp_clamp(lateral, -baja_fp_from_int(126), baja_fp_from_int(126));
        lateral = (int32_t)(int16_t)(lateral >> 8) * (int32_t)(int16_t)(band_scale_fp[b] >> 8);
        band->center_x = (int16_t)(BAJA_SCREEN_CENTER + (int16_t)(lateral >> 16));
        band->top_y = top;
        band->height = (uint8_t)((bottom - top) > 255 ? 255 : (bottom - top));
        uint32_t s = (uint32_t)(sim->player_s + band_depth_fp[b]);
        uint16_t section = (uint16_t)(s >> BAJA_SEGMENT_SHIFT);
        band->phase = (uint8_t)((s >> baja_band_stripe_shift[b]) & 1U);
        if (section < BAJA_TRACK_SEGMENTS)
            band->shaded = sim->track.grade[section] < -FP_RATIO(14,100);
        band->visible = 1;
        limit = top;
    }
    return BAJA_ROAD_BANDS;
}

uint8_t baja_project_bands(const BajaSim *sim, BajaRoadBand *bands)
{
    BajaView view;
    baja_view_init(sim, &view);
    return baja_project_bands_in(sim, &view, bands);
}

void baja_project_object_in(const BajaSim *sim, const BajaView *view,
                            BajaFp object_s, BajaFp object_e,
                            BajaObjectProjection *projection)
{
    BajaFp depth;
    BajaFp lateral = 0;
    BajaFp rise = 0;
    int32_t scale;
    int32_t x;
    int32_t y;
    uint8_t band;

    if (projection == NULL) return;
    projection->visible = 0;
    projection->reserved[0] = 0;
    projection->reserved[1] = 0;
    projection->band = BAJA_ROAD_BANDS - 1;
    projection->screen_x = 0;
    projection->ground_y = 0;
    projection->depth = 0;
    projection->scale_q8 = 0;
    /* The lens is four metres behind the rear axle. A rival alongside
     * therefore projects to the same contact line as the player's tyres. */
    depth = object_s - sim->player_s + BAJA_CAMERA_GAP;
    if (depth <= band_depth_fp[BAJA_ROAD_BANDS - 1] || depth >= baja_fp_from_int(260)) {
        return;
    }

    baja_view_sample(view, depth, &lateral, &rise);
    lateral += object_e * 4 - view->camera_lateral;
    /* Anything more than a hundred metres to the side is off screen at every
     * depth this projection handles, and would overflow the 8.8 products. */
    if (lateral >= baja_fp_from_int(120) || lateral <= -baja_fp_from_int(120)) return;

    /* Screen pixels per metre at this depth, from the table. */
    if (depth < baja_fp_from_int(32)) {
        scale = scale_by_depth[(uint32_t)depth >> SCALE_FINE_SHIFT];
    } else {
        scale = scale_by_depth[SCALE_FINE_ENTRIES + ((uint32_t)depth >> BAJA_FP_SHIFT) - 32U];
    }
    /* Half the scale keeps both factors signed 16-bit for one hardware
     * multiply; the shift takes the half back out. */
    x = (int32_t)(int16_t)(lateral >> 8) * (int32_t)(int16_t)(scale >> 1);
    y = (int32_t)(int16_t)((view->camera_rise - rise) >> 8) * (int32_t)(int16_t)(scale >> 1);
    projection->screen_x = (int16_t)(BAJA_SCREEN_CENTER + (x >> 15));
    projection->ground_y = (int16_t)(BAJA_HORIZON_Y + view->shake + (y >> 15));
    projection->depth = (uint16_t)(depth >> BAJA_FP_SHIFT);
    projection->scale_q8 = (uint16_t)scale;

    band = band_by_depth[(uint32_t)depth >> BAJA_FP_SHIFT];
    projection->band = band;
    projection->visible = (uint8_t)(projection->screen_x > -96 &&
                                    projection->screen_x < 416 &&
                                    projection->ground_y > BAJA_HORIZON_Y - 8 &&
                                    projection->ground_y < BAJA_SCREEN_HEIGHT + 64);
}

void baja_project_object(const BajaSim *sim, BajaFp object_s, BajaFp object_e,
                         BajaObjectProjection *projection)
{
    BajaView view;
    baja_view_init(sim, &view);
    baja_project_object_in(sim, &view, object_s, object_e, projection);
}
