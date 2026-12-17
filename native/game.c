#include "game/bajanew.h"

#include "ng/platform.h"
#include "road_maps.inc"

/* ----------------------------------------------------------- presentation --
 * The player rides a fixed screen berth: its sprite frame spans the same world
 * width as a rival's, at the depth that makes the two match when they touch.
 */
#define PLAYER_GROUND_Y 204
#define PLAYER_SCALE_Q8 BAJA_PLAYER_SCALE_Q8

/* Hardware sprite columns each backdrop layer's window needs: the screen's
 * twenty plus a partial column at each edge. */
#define BACKDROP_WINDOW 21

/* Draw order among the renderer's objects: sorted by the band they stand on,
 * far to near, then dust, then the player.  The backdrop and the road sit
 * below all of them in fixed hardware sprites, so an object is always over the
 * road; an object the road should hide - one whose feet fall behind a crest -
 * is simply not drawn. */

/* Hardware sprite columns the scenery may use in one frame.  The road claims
 * most of the table, so the field is budgeted nearest first rather than left
 * to drop columns at the worst possible moment. */
#define SCENERY_COLUMN_BUDGET 22
#define SUN_X 84
#define SUN_Y 33
/* Baseline the selection portraits stand on. */
#define DRIVER_BASE_Y 169

#define SHADE_AMBER 0x80U
/* Lime digits on the LCD's dark ground, at the third small set. */
#define SHADE_GREEN 0x200U
/* Big numeral variants: ivory, amber, blue chrome. */
#define BIG_IVORY 0U
#define BIG_AMBER 1U
#define BIG_BLUE 2U
/* LCD green on the LCD's dark ground, in its own block of the FIX sheet. */
#define BIG_GREEN 3U
#define BIG_GREEN_BASE 0x300U
/* Tachometer frames occupy 49 FIX tiles each. */
#define GAUGE_TILE_BASE 0x400U
#define PANEL 0xd00U
#define GOLD 0xd80U
#define CYAN 0xe00U
#define GAUGE_COLUMN 1
#define GAUGE_ROW 21
#define GAUGE_SIZE 7
#define NEEDLE_FRAMES 24

enum {
    POSE_NEUTRAL = 0,
    POSE_LEFT,
    POSE_RIGHT,
    POSE_AIR,
    POSE_SETTLED
};

/* Development instrument: a debugger or MAME script can raise this to peel
 * layers off the frame and find what the 68000 is actually spending time on.
 * Zero is the shipping scene and nothing in the game ever writes it. */
volatile uint8_t bajanew_render_level = 0;

/* Development timing marker.  Each stage of the frame writes its number here;
 * a MAME script taps the address and turns the gaps into 68000 cycles, which
 * is the only way to see costs smaller than a whole 60 Hz field. */
volatile uint8_t bajanew_stage __attribute__((aligned(2))) = 0;
#define STAGE(n) do { bajanew_stage = (uint8_t)(n); } while (0)

static const char *const stage_names[BAJA_STAGE_COUNT] = {
    "ENSENADA", "VALLE DE GUADALUPE", "OJOS NEGROS", "SAN FELIPE"
};
static const char *const bonuses[BAJA_STAGE_COUNT] = {
    "PACIFIC RUN", "SLIDE BONUS", "JUMP BONUS", "DRAFT BONUS"
};
static const uint8_t stage_half[] = {4,9,5,5};
volatile uint8_t bajanew_leg = 0;

static uint8_t map_input(NgPad pad)
{
    uint8_t input = 0;
    if (pad.held & NG_INPUT_UP) input |= BAJA_INPUT_UP;
    if (pad.held & NG_INPUT_DOWN) input |= BAJA_INPUT_DOWN;
    if ((pad.held & NG_INPUT_LEFT) != 0U) input |= BAJA_INPUT_LEFT;
    if ((pad.held & NG_INPUT_RIGHT) != 0U) input |= BAJA_INPUT_RIGHT;
    if ((pad.held & NG_INPUT_A) != 0U) input |= BAJA_INPUT_THROTTLE;
    if ((pad.held & NG_INPUT_B) != 0U) input |= BAJA_INPUT_BRAKE;
    if ((pad.held & NG_INPUT_START) != 0U) input |= BAJA_INPUT_START;
    if ((pad.held & NG_INPUT_C) != 0U) input |= BAJA_INPUT_BOOST;
    return input;
}

/* ------------------------------------------------------------- FIX layer -- */

/* FIX rows 0 and 1 sit above the visible picture and rows 30 and 31 below it,
 * so the HUD lives in rows 2..29. */
#define FIX_FIRST_ROW 2
#define FIX_LAST_ROW 29
#define FIX_BLANK 0x0020U
/* Tile codes of the 16x16 numerals, four tiles each, ivory then amber. */
#define BIG_BASE 0x100U
#define BIG_VARIANT 0x40U

/* Only the rows the HUD actually writes are cleared and compared.  Walking
 * all 1120 cells twice a frame cost the 68000 a measurable slice of its
 * budget for rows that are blank all game. */
#define INSTRUMENT_ROWS (0x7fUL << GAUGE_ROW)
static void clear_next(BajanewGame *game)
{
    uint32_t dirty = game->fix_dirty;
    uint8_t row;
    /* Rows 21 through 27 belong entirely to the tachometer and map in
     * chase view. Both cover the same rectangle on every update. */
    game->hold_instruments = 0;
    if (game->sim.phase != BAJA_PHASE_RACING && game->sim.phase != BAJA_PHASE_COUNTDOWN)
        game->dial_key = 0;
    else if (game->dial_key) dirty &= ~INSTRUMENT_ROWS;
    for (row = 0; row < BAJANEW_FIX_ROWS; ++row) {
        if ((dirty & (1UL << row)) != 0UL) {
            uint32_t *cells = (uint32_t *)(void *)&game->fix_next[row][0];
            for (uint8_t word = 0; word < BAJANEW_FIX_COLUMNS / 2U; word += 5) {
                *cells++ = 0x00200020UL;
                *cells++ = 0x00200020UL;
                *cells++ = 0x00200020UL;
                *cells++ = 0x00200020UL;
                *cells++ = 0x00200020UL;
            }
        }
    }
    game->fix_written = 0;
}

/* Text helpers resolve the row once and then walk it.  Indexing a two
 * dimensional FIX buffer per character costs the 68000 a 16-bit multiply
 * every time, and the HUD writes a few hundred characters a frame. */
static uint16_t *fix_row(BajanewGame *game, int16_t row)
{
    if (row < FIX_FIRST_ROW || row > FIX_LAST_ROW) return 0;
    game->fix_written |= (uint32_t)1UL << row;
    return &game->fix_next[row][0];
}

static void put_text(BajanewGame *game, int16_t column, int16_t row,
                     uint16_t shade, const char *text)
{
    uint16_t *cells = fix_row(game, row);
    if (cells == 0) return;
    while (*text != '\0' && column < BAJANEW_FIX_COLUMNS) {
        if (column >= 0) cells[column] = (uint16_t)((uint8_t)*text + shade);
        ++column;
        ++text;
    }
}

/* Big numerals: digits, the time marks, a point and a slash, two cells wide
 * and two tall, anchored at their top-left cell. */
static uint16_t big_code(char ch)
{
    /* The clock and speed are redrawn every frame. */
    if (ch >= '0' && ch <= '9') return (uint16_t)(BIG_BASE + (ch - '0') * 4U);
    if (ch == 39) return BIG_BASE + 40U;
    if (ch == '"') return BIG_BASE + 44U;
    if (ch == '.') return BIG_BASE + 48U;
    if (ch == ':') return BIG_BASE + 52U;
    if (ch == '/') return BIG_BASE + 56U;
    return 0;
}

static void put_big(BajanewGame *game, int16_t column, int16_t row,
                    uint8_t variant, const char *text)
{
    uint16_t *top = fix_row(game, row);
    uint16_t *bottom = fix_row(game, (int16_t)(row + 1));
    if (top == 0 || bottom == 0) return;
    while (*text != '\0' && column + 1 < BAJANEW_FIX_COLUMNS) {
        uint16_t code = big_code(*text);
        if (code != 0U && column >= 0) {
            if (variant == BIG_GREEN) code = (uint16_t)(code - BIG_BASE + BIG_GREEN_BASE);
            else code = (uint16_t)(code + (uint16_t)variant * BIG_VARIANT);
            top[column] = code;
            top[column + 1] = (uint16_t)(code + 1U);
            bottom[column] = (uint16_t)(code + 2U);
            bottom[column + 1] = (uint16_t)(code + 3U);
        }
        column = (int16_t)(column + 2);
        ++text;
    }
}

/* Exact for every 16-bit value, and one 16x16 multiply instead of the 68000's
 * software division.  The HUD extracts about thirty digits a frame, which was
 * sixty divide calls. */
static uint16_t divide_by_ten(uint16_t value)
{
    return (uint16_t)(((uint32_t)value * 52429UL) >> 19);
}

static uint16_t divide_by_three(uint16_t value)
{
    return (uint16_t)(((uint32_t)value * 43691UL) >> 17);
}

/* Decimal digits of a value into a buffer, most significant first, blank
 * padded unless zero padded; the buffer gets a terminator. */
static void format_uint(char *out, uint16_t value, uint8_t digits, uint8_t pad_zero)
{
    uint8_t index;
    out[digits] = '\0';
    for (index = 0; index < digits; ++index) {
        uint16_t next = divide_by_ten(value);
        char glyph = (char)('0' + (char)(value - (uint16_t)(next * 10U)));
        if (!pad_zero && index > 0U && value == 0U) glyph = ' ';
        out[digits - index - 1U] = glyph;
        value = next;
    }
}

static void put_uint(BajanewGame *game, int16_t column, int16_t row, uint16_t shade,
                     uint16_t value, uint8_t digits, uint8_t pad_zero)
{
    char text[8];
    if (digits > 7U) digits = 7U;
    format_uint(text, value, digits, pad_zero);
    put_text(game, column, row, shade, text);
}

static void charge_rail(BajanewGame *game)
{
    const BajaSim *sim = &game->sim;
    uint16_t *dst = fix_row(game, 29) + 12;
    uint16_t tone = sim->boost_timer ? 3 : sim->boost == BAJA_BOOST_FULL ? 1 :
                    sim->exit_boost || sim->drafting ? 2 : 0;
    uint16_t ink = (uint16_t)(0xf40 + tone * 5);
    int16_t fill = (int16_t)(sim->boost_timer ?
        (sim->boost_timer * 64U) / BAJA_BOOST_TICKS(sim->driver) : (sim->boost * 4U) / 15U);
    for (uint8_t i = 0; i < 16; ++i, fill -= 4)
        *dst++ = (uint16_t)(ink + (fill >= 4 ? 4 : fill <= 0 ? 0 : fill));
}

/* A block of consecutive art tiles, `wide` by `high`, from `base`. */
static void put_art(BajanewGame *game, int16_t column, int16_t row,
                    uint8_t wide, uint8_t high, uint16_t base)
{
    /* All art rectangles have fixed, fully on-screen destinations. */
    for (uint8_t y = 0; y < high; ++y) {
        uint16_t *dst = fix_row(game, (int16_t)(row + y)) + column;
        for (uint8_t x = 0; x < wide; ++x) *dst++ = base++;
    }
}

/* A flat walk with running row/column counters.  The nested version indexed a
 * two dimensional array 1280 times a frame and cost the 68000 a full frame. */
#if defined(NG_POOL_ASM)
/* native/fix_m68k.S: the row compare below in assembly. */
uint16_t bajanew_fix_flush_row(uint16_t *shadow, const uint16_t *next, uint16_t address);
#endif

static void flush_fix(BajanewGame *game)
{
    uint32_t dirty = game->fix_dirty | game->fix_written;
    if (game->hold_instruments) dirty &= ~INSTRUMENT_ROWS;
    uint8_t row;

    for (row = 0; row < BAJANEW_FIX_ROWS; ++row) {
        uint32_t *shadow_words;
        const uint32_t *next_words;
        uint8_t word;
        if ((dirty & (1UL << row)) == 0UL) continue;
#if defined(NG_POOL_ASM)
        (void)bajanew_fix_flush_row(&game->fix_shadow[row][0], &game->fix_next[row][0],
                                    (uint16_t)(NG_VRAM_FIX + row));
        continue;
#endif
        shadow_words = (uint32_t *)(void *)&game->fix_shadow[row][0];
        next_words = (const uint32_t *)(const void *)&game->fix_next[row][0];
        /* Two cells at a time: only a pair that actually changed is worth
         * looking at cell by cell. */
        for (word = 0; word < BAJANEW_FIX_COLUMNS / 2U; ++word) {
            if (shadow_words[word] != next_words[word]) {
                uint16_t *shadow = &game->fix_shadow[row][word * 2U];
                const uint16_t *next = &game->fix_next[row][word * 2U];
                uint8_t offset;
                for (offset = 0; offset < 2U; ++offset) {
                    if (shadow[offset] != next[offset]) {
                        shadow[offset] = next[offset];
                        ng_fix_put_tile((uint8_t)(word * 2U + offset), row, 0, next[offset]);
                    }
                }
            }
        }
    }
    game->fix_dirty = game->fix_written;
}

/* ---------------------------------------------------------------- sprites -- */

/* Place a sprite straight into the pool: no sorting, so the caller draws
 * nearest first. */
static void place(BajanewGame *game, const NgSpriteFrame *frame,
                  int16_t x, int16_t y, uint8_t zoom_x, uint8_t zoom_y, uint8_t flags)
{
    uint16_t columns = ng_pool_draw(&game->pool, frame, x, y, zoom_x, zoom_y, flags,
                                    frame->palette);
    if (columns != 0U) {
        int16_t shown_rows = (int16_t)((frame->height_tiles * (zoom_y + 1) + 255) >> 8);
        if (shown_rows < 1) shown_rows = 1;
        ng_renderer_mark_span_inline(&game->renderer,
                                     (int16_t)(y - (int16_t)((frame->origin_y * (zoom_y + 1)) >> 8)),
                                     (int16_t)(shown_rows * 16), columns);
    }
}

/* Queue a world object, keeping the queue ordered nearest first.  Scenery
 * arrives already ordered, so a rival or a prop out of turn only shuffles the
 * few entries behind it. */
static void queue_item(BajanewGame *game, const NgSpriteFrame *frame, int16_t x, int16_t y,
                       uint16_t depth, uint8_t zoom_x, uint8_t zoom_y, uint8_t flags)
{
    BajanewDrawItem *items = game->items;
    uint16_t at = game->item_count;
    if (at >= BAJANEW_DRAW_ITEMS) return;
    while (at > 0U && items[at - 1U].depth > depth) {
        items[at] = items[at - 1U];
        --at;
    }
    items[at].frame = frame;
    items[at].x = x;
    items[at].y = y;
    items[at].depth = depth;
    items[at].zoom_x = zoom_x;
    items[at].zoom_y = zoom_y;
    items[at].flags = flags;
    items[at].priority = ((frame->palette >= 5 && frame->palette <= 7) ||
                          frame->palette == 52 || frame->palette == 53 || frame->palette == 109)
                         ? 0 : (frame->palette == 25 || frame->palette == 111) ? 2 : 1;
    ++game->item_count;
}

/* Reserve the worst occupied line of each 16-pixel interval before
 * spending any spare columns on trackside props. A crest can squeeze three
 * road strips into the same line. Rivals get first choice, then the nearest
 * props, then effects. Accepted objects retain their true depth order. */
static void draw_items(BajanewGame *game)
{
    int16_t free_cols[BAJA_SCREEN_HEIGHT / 16];
    const int16_t *edge = game->renderer.scanline_edges;
    int16_t active = 0;
    int16_t slots = (int16_t)(BAJANEW_POOL_SLOTS - game->pool.used);
    uint16_t n;
    uint8_t pass;
    if (!game->item_count) return;
    for (n = 0; n < BAJA_SCREEN_HEIGHT / 16; ++n) {
        uint8_t line;
        /* A wide sprite can occupy all sixteen lines without producing a
         * single edge inside this bucket. Include the carried occupancy. */
        active += *edge++;
        int16_t peak = active;
        for (line = 1; line < 16; ++line) {
            int16_t delta = *edge++;
            if (delta) {
                active += delta;
                if (active > peak) peak = active;
            }
        }
        free_cols[n] = (int16_t)(NG_SCANLINE_COLUMN_CAPACITY - peak);
    }
    for (pass = 0; pass < 3; ++pass) {
        for (n = 0; n < game->item_count; ++n) {
            BajanewDrawItem *item = &game->items[n];
            const NgSpriteFrame *frame = item->frame;
            int16_t first, last, cols, row;
            uint16_t z;
            if (item->priority != pass) continue;
            z = item->zoom_y + 1U;
            first = (int16_t)(item->y - ((frame->origin_y * z) >> 8));
            last = (int16_t)((first + (((frame->height_tiles * z + 255) >> 8) << 4) - 1) >> 4);
            first = first < 0 ? 0 : (int16_t)(first >> 4);
            if (last > 13) last = 13;
            cols = (int16_t)frame->width_tiles;
            for (row = first; row <= last && free_cols[row] >= cols; ++row) {}
            if (row <= last || cols > slots || first > last) {
                item->frame = 0;
                continue;
            }
            slots -= cols;
            for (row = first; row <= last; ++row) free_cols[row] -= cols;
        }
    }
    for (n = 0; n < game->item_count; ++n) {
        const BajanewDrawItem *item = &game->items[n];
        if (item->frame) place(game, item->frame, item->x, item->y,
                               item->zoom_x, item->zoom_y, item->flags);
    }
    game->item_count = 0;
}

/* 65536 / n for the tile counts a sprite frame can have, so sizing an object
 * costs multiplies instead of the 68000's software division. */
static const uint16_t reciprocal_tiles[17] = {
    0, 65535, 32768, 21845, 16384, 13107, 10923, 9362, 8192,
    7282, 6554, 5958, 5461, 5041, 4681, 4369, 4096
};

/* Size a world object from the shared projection scale and queue it standing
 * on the road surface.  Choosing a nearer LOD keeps the shrink factor mild,
 * which is what stops a distant vehicle turning into sparkling noise. */
static void queue_world_sprite(BajanewGame *game, const BajanewSpriteDef *def,
                               const BajaObjectProjection *projection, uint8_t flags)
{
    uint32_t pixels;
    uint16_t width_tiles;
    int32_t zoom_x;
    int32_t zoom_y;

    if (def->frame == 0) return;
    width_tiles = def->frame->width_tiles;
    if (width_tiles == 0U || width_tiles > 16U) return;
    /* Both products are 16 by 16: the hardware multiply, not libgcc's. */
    pixels = ((uint32_t)(uint16_t)def->world_width_q8 * (uint16_t)projection->scale_q8) >> 16;
    if (pixels < 2U) return;
    if (pixels > 2048U) pixels = 2048U;

    zoom_x = (int32_t)(((uint32_t)(uint16_t)pixels * reciprocal_tiles[width_tiles]) >> 16) - 1;
    if (zoom_x < 0) zoom_x = 0;
    if (zoom_x > 15) zoom_x = 15;
    /* Uniform scale: shrinking each tile column to zoom_x+1 pixels means the
     * rows must shrink by the same fraction, and that fraction is the whole of
     * zoom_y regardless of how many tile rows the frame has. */
    zoom_y = ((zoom_x + 1) << 4) - 1;
    const NgSpriteFrame *frame = def->frame;
    if (frame == ng_asset_flag_frames || frame == ng_asset_beacon_frames ||
        frame == ng_asset_crowd_big_frames)
        frame += (game->frame >> 2) & 3U;
    queue_item(game, frame, projection->screen_x, projection->ground_y,
               projection->depth, (uint8_t)zoom_x, (uint8_t)zoom_y, flags);
}

static const BajanewSpriteDef *rival_lod(uint8_t livery, uint16_t pixels)
{
    uint8_t lod = 0;
    uint8_t i;
    for (i = 0; i < BAJANEW_RIVAL_LODS; ++i) {
        if (bajanew_rival_lod_width[i] >= pixels) lod = i;
    }
    return &bajanew_rival[livery][lod];
}

/* Register a placed layer's hardware footprint with the renderer's scanline
 * accounting: every tile row it maps counts against the per-line limit, even
 * the rows a shrink leaves transparent. */
static void mark_layer(BajanewGame *game, const NgStripLayer *layer, int16_t y)
{
    if (layer->head_y_control == 0U) return;
    ng_renderer_mark_span_inline(&game->renderer, y, (int16_t)(layer->height_rows * 16),
                                 layer->shown_columns);
}

static int16_t approach_pan(int16_t pan, int16_t target, int16_t limit)
{
    if (target > limit) target = limit;
    if (target < -limit) target = -limit;
    return (int16_t)(pan + (int16_t)((target - pan) / 8));
}

static void draw_backdrop(BajanewGame *game, const BajaView *view, const BajaRoadBand *bands)
{
    /* The horizon leans against the bend the road is taking, the near ground
     * twice as far as the sky, which is the only parallax cue above the
     * funnel. */
    int16_t offset = (int16_t)(BAJA_SCREEN_CENTER - bands[4].center_x);
    int16_t ground_y = bajanew_ground_y;
    /* Follow the land beyond the shoulder. Distant clouds move only with
     * heading. One near-horizon pixel passes every 5 1/3 metres. */
    int16_t travel = (int16_t)((game->sim.player_s >> 19) + (game->sim.player_s >> 20));
    int16_t needed = 0;
    uint8_t b;
    game->sky_pan = approach_pan(game->sky_pan, (int16_t)(offset / 2), bajanew_sky_pan);
    game->ground_pan = approach_pan(game->ground_pan, offset, bajanew_ground_pan);
    /* Sky and coast meet at the same source longitude. Keep the top
     * scanline covered even on a hard landing. */
    game->strip_words += ng_strip_place(&game->sky,
        (int16_t)(game->sky_pan - bajanew_backdrop_origin_x), 0, 0xffU);
    mark_layer(game, &game->sky, 0);
    if ((game->frame & 3U) == 0 && !(game->sim.stage & 1U))
        bajanew_glint(game->sim.stage, (uint8_t)((game->frame >> 2) & 7U));
    game->strip_words += ng_strip_place(&game->coast,
        (int16_t)(game->sky_pan - bajanew_backdrop_origin_x - travel), 48, 0xffU);
    mark_layer(game, &game->coast, 48);
    (void)view;
    /* The ground only needs to reach the first band wide enough to cover the
     * screen on its own; every row below that would count against the
     * scanline limit for nothing. */
    for (b = 0; b < BAJA_ROAD_BANDS; ++b) {
        if (bands[b].visible && (int16_t)(baja_band_half_width[b] * 14 / 10) >=
            BAJA_SCREEN_CENTER + (bands[b].center_x > BAJA_SCREEN_CENTER ?
            bands[b].center_x - BAJA_SCREEN_CENTER : BAJA_SCREEN_CENTER - bands[b].center_x)) {
            needed = (int16_t)(bands[b].top_y - ground_y);
            break;
        }
    }
    if (b == BAJA_ROAD_BANDS) needed = (int16_t)(BAJA_SCREEN_HEIGHT - ground_y);
    if (needed < 1) needed = 1;
    /* A sprite counts its whole tile rows against the scanline limit whatever
     * the shrink shows, so the ground's last row is a full row either way. */
    ng_strip_set_height(&game->ground, (uint8_t)((needed + 15) >> 4));
    game->strip_words = (uint16_t)(game->strip_words + ng_strip_place(
        &game->ground, (int16_t)(game->ground_pan - bajanew_backdrop_origin_x),
        ground_y, 0xffU));
    mark_layer(game, &game->ground, ground_y);
}

/* Stage flyovers share the same three sky columns. Shift animation rates
 * per aircraft and keep the rotor fast as the ground scrolls past. */
static void draw_flyover(BajanewGame *game)
{
    static const NgSpriteFrame *const flights[BAJA_STAGE_COUNT] = {
        [BAJA_ENSENADA] = ng_asset_helicopter_frames,
        [BAJA_OJOS_NEGROS] = ng_asset_searchlight_frames,
        [BAJA_SAN_FELIPE] = ng_asset_hawks_frames
    };
    uint8_t stage = game->sim.stage;
    const NgSpriteFrame *flight = flights[stage];
    if (!flight) return;
    uint32_t t = game->sim.race_frames >> 1;
    uint16_t sweep = (uint16_t)((t >> 1) & 1023U);
    uint8_t flip = (uint8_t)(sweep >= 512);
    uint8_t frame = (uint8_t)(t & 3U);
    if (flip) sweep = (uint16_t)(1023 - sweep);
    if (stage == BAJA_OJOS_NEGROS) frame = (uint8_t)((t >> 1) & 7U);
    if (stage == BAJA_SAN_FELIPE) frame = (uint8_t)((t >> 2) & 7U);
    int16_t x = (int16_t)(20 + (((uint32_t)sweep * 280) >> 9) + game->sky_pan);
    int16_t y = (int16_t)(40 + ((t >> 4) & 3U));
    if (t & 64U) y = (int16_t)(83 - y);
    queue_item(game, &flight[frame], x, y, 0xfffeU, 15, 255,
               flip ? NG_RENDER_FLIP_X : 0);
}

/* The sun hangs over the coast between the position and time readouts,
 * pans with the sky and sits behind everything else in the scene. */
static void draw_sun(BajanewGame *game)
{
    queue_item(game, &ng_asset_sun_frames[0], (int16_t)(SUN_X + game->sky_pan), SUN_Y,
               0xffffU, 0x0fU, 0xffU, 0U);
}

static void hide_layers(BajanewGame *game)
{
    uint8_t b;
    (void)ng_strip_hide(&game->sky);
    (void)ng_strip_hide(&game->ground);
    (void)ng_strip_hide(&game->coast);
    for (b = 0; b < BAJA_ROAD_BANDS; ++b) (void)ng_strip_hide(&game->road[b]);
}

static void draw_road(BajanewGame *game, const BajaRoadBand *bands)
{
    /* Levels 16 and up draw only the first N bands, so the sprite budget can
     * be measured against real hardware instead of guessed at. */
    uint8_t limit = bajanew_render_level >= 16U ?
                    (uint8_t)(bajanew_render_level - 16U) : BAJA_ROAD_BANDS;
    int16_t merge_top = 0;
    uint8_t merge_height = 0;
    uint16_t atlas = (uint16_t)(game->sim.stage * BAJA_ROAD_BANDS);
    uint8_t b;
    uint16_t phase = (uint16_t)((game->sim.player_s >> 15) & 31U);
    if (limit > BAJA_ROAD_BANDS) limit = BAJA_ROAD_BANDS;
    for (b = 0; b < BAJA_ROAD_BANDS; ++b) {
        const BajaRoadBand *band = &bands[b];
        const BajanewStripDef *def = &bajanew_road_strip[b];
        NgStripLayer *layer = &game->road[b];
        int16_t top;
        uint16_t height;
        int16_t zoom_y;
        if (b >= limit || !band->visible || band->height == 0U) {
            game->strip_words = (uint16_t)(game->strip_words + ng_strip_hide(layer));
            merge_height = 0;
            continue;
        }
        top = band->top_y;
        height = band->height;
        if (merge_height != 0U) {
            top = merge_top;
            height = (uint16_t)(height + merge_height);
            merge_height = 0;
        }
        /* Over a crest the bands squeeze to a few rows each, yet every one
         * still counts sixteen scanlines of sprite budget: a band thinner
         * than half a tile hands its rows to the next one, which stretches a
         * little to cover both. */
        if (height < (b < 7U ? 3U : 8U) && b + 1U < BAJA_ROAD_BANDS && b + 1U < limit &&
            bands[b + 1U].visible && bands[b + 1U].height != 0U) {
            game->strip_words = (uint16_t)(game->strip_words + ng_strip_hide(layer));
            merge_top = top;
            merge_height = (uint8_t)height;
            continue;
        }
        /* Shrink from the authored height.  A sprite shrunk below a sixteenth
         * of its tile rows would read past its tile map and draw a ghost of
         * itself further down, so the shrink is floored there; the nearer band
         * covers the few extra rows. */
        if (def->rows == 1U) zoom_y = (int16_t)(height << 4);
        else if (def->rows == 2U) zoom_y = (int16_t)(height << 3);
        else zoom_y = (int16_t)divide_by_three((uint16_t)(height << 4));
        zoom_y -= 1;
        if (zoom_y < (int16_t)(def->rows * 8 - 1)) zoom_y = (int16_t)(def->rows * 8 - 1);
        if (zoom_y > 255) zoom_y = 255;
        uint8_t ink = (uint8_t)(band->phase | (band->shaded << 1));
        if (game->road_phase[b] != ink) {
            const uint16_t (*palette)[BAJANEW_ROAD_PHASES][16] =
                band->shaded ? bajanew_road_shade : bajanew_road_palette;
            ng_platform_palette_load(def->palette, palette[atlas + b][band->phase]);
            game->road_phase[b] = ink;
        }
        /* Each chain owns fixed columns with its palette preinstalled.
         * Only the visible tile IDs stream from ROM, in 64-word strides.
         * The full chain (including clipped ends) counts against the limit. */
        {
            uint16_t stride = def->strip_columns;
            uint16_t columns = layer->max_columns;
            int16_t x = (int16_t)(band->center_x - (int16_t)(stride * 8U));
            uint16_t first = x < 0 ? (uint16_t)(-x >> 4) : 0;
            uint16_t head = (uint16_t)(layer->first_slot + 1);
            uint16_t zoom = (uint16_t)(0x0f00U | zoom_y);
            uint16_t y_ctrl, x_ctrl;
            const uint16_t *map;
            if (first > stride - columns) first = (uint16_t)(stride - columns);
            map = road_map[atlas + b] + phase * (uint16_t)(stride * def->rows) + first;
            if (map != layer->words) {
                uint16_t addr = (uint16_t)(head << 6);
                ng_platform_vram_write_stride(addr, map, columns, 64);
                if (def->rows == 2)
                    ng_platform_vram_write_stride(addr + 2, map + stride, columns, 64);
                layer->words = map;
                game->strip_words += columns * def->rows;
            }
            layer->height_rows = (uint8_t)(height > 16 && def->rows > 1 ? 2 : 1);
            y_ctrl = (uint16_t)(((uint16_t)(496 - top) << 7) | layer->height_rows);
            x_ctrl = (uint16_t)((uint16_t)(x + first * 16) << 7);
            if (layer->head_zoom != zoom) {
                ng_platform_vram_write(NG_VRAM_SCB2 + head, zoom);
                layer->head_zoom = zoom;
                ++game->strip_words;
            }
            if (layer->head_x_control != x_ctrl) {
                ng_platform_vram_write(NG_VRAM_SCB4 + head, x_ctrl);
                layer->head_x_control = x_ctrl;
                ++game->strip_words;
            }
            if (layer->head_y_control != y_ctrl) {
                ng_platform_vram_write(NG_VRAM_SCB3 + head, y_ctrl);
                layer->head_y_control = y_ctrl;
                ++game->strip_words;
            }
        }
        mark_layer(game, layer, top);
    }
}

/* An object stands on the road; if the row its feet project to lies below the
 * visible bottom of its band, a nearer crest is in front of it. */
static uint8_t behind_crest(const BajaRoadBand *bands, const BajaObjectProjection *projection)
{
    const BajaRoadBand *band = &bands[projection->band];
    if (!band->visible) return 1;
    /* The object's own projection and the band edges round differently, and
     * the gap grows with the band, so the tolerance scales with its height:
     * tight for the thin far bands where crests actually hide things. */
    return (uint8_t)(projection->ground_y >
                     band->top_y + (int16_t)band->height + 3 + (int16_t)(band->height >> 1));
}

/* How far each kind of prop is drawn, in quarter metres.  Small scrub is a
 * pixel or two beyond a hundred metres and not worth a sprite; tall props and
 * signs read from the far end of the funnel. */
static const uint8_t scenery_reach_q[BAJA_SCENERY_KINDS] = {
    18, 18, 20, 16, 32, 30, 30, 24, 30, 34, 34, 34, 48, 48,
    18, 18, 28, 34, 30, 24, 26, 28, 22, 26, 32, 32, 32, 48
};

static void draw_scenery(BajanewGame *game, const BajaView *view, const BajaRoadBand *bands,
                         uint8_t with_actors)
{
    const BajaFp near_edge = game->sim.player_s;
    const BajaFp far_edge = game->sim.player_s + baja_fp_from_int(68);
    int16_t columns_left = SCENERY_COLUMN_BUDGET;
    /* Spend the projection budget on nearby opponents first. In a dense
     * pack only the furthest roadside dressing gives way. */
    uint8_t props_left = game->item_count < 3 ? 7 : (uint8_t)(9 - game->item_count);
    uint16_t i;
    /* The course list is sorted by distance, so a cursor that only ever moves
     * forward finds the items in view without a walk from the start; it
     * rewinds when a restart puts the player behind it. */
    if (game->scenery_cursor > 0U &&
        game->sim.scenery[game->scenery_cursor - 1U].s >= near_edge) {
        game->scenery_cursor = 0;
    }
    while (game->scenery_cursor < BAJA_SCENERY_COUNT &&
           game->sim.scenery[game->scenery_cursor].s < near_edge) {
        ++game->scenery_cursor;
    }
    for (i = game->scenery_cursor; i < BAJA_SCENERY_COUNT; ++i) {
        const BajaScenery *item = &game->sim.scenery[i];
        const BajanewSpriteDef *def = &bajanew_scenery[item->kind];
        BajaObjectProjection projection;
        uint32_t pixels;
        int16_t columns;
        if (item->s > far_edge || item->s >= game->sim.track.total_length) break;
        /* The menus look down the course from the line; the start gantry
         * would stand across the logo and the portraits, so it waits for the
         * race. */
        if (!with_actors && item->kind == BAJA_SCENERY_GANTRY_START) continue;
        /* Beyond the middle distance a prop is a few pixels: its far frame is
         * one column wide, so a busy horizon costs one sprite a prop. */
        uint8_t gate = item->kind == BAJA_SCENERY_SPLIT ||
            item->kind == BAJA_SCENERY_GANTRY_FINISH || item->kind == BAJA_SCENERY_GANTRY_START;
        if (item->s - near_edge > baja_fp_from_int(32) && !gate)
            def = &bajanew_scenery_far[item->kind];
        if ((item->s - near_edge) >> 18 > (BajaFp)scenery_reach_q[item->kind]) continue;
        /* Past forty-eight metres a prop is a few pixels wide and the course
         * lists one every seven metres; drawing every other one keeps the
         * horizon busy for half the projections. */
        if ((i & 1U) != 0U && item->s - near_edge > baja_fp_from_int(42) &&
            !gate) continue;
        if ((columns_left <= 0 || !props_left) && !gate) continue;
        baja_project_object_in(&game->sim, view, item->s, item->e, &projection);
        if (!projection.visible || behind_crest(bands, &projection)) continue;
        pixels = ((uint32_t)(uint16_t)def->world_width_q8 * (uint16_t)projection.scale_q8) >> 16;
        columns = (int16_t)((pixels + 15U) >> 4);
        if (columns < (int16_t)def->frame->width_tiles) columns = def->frame->width_tiles;
        if (gate && pixels >= 160) {
            static const BajanewSpriteDef large[] = {
                {ng_asset_gantry_start_close_frames, 2560},
                {ng_asset_gantry_finish_close_frames, 2560},
                {ng_asset_split_gate_close_frames, 2560}
            };
            def = &large[item->kind == BAJA_SCENERY_SPLIT ? 2 :
                         item->kind == BAJA_SCENERY_GANTRY_FINISH ? 1 : 0];
            columns = 16;
        }
        if (columns > columns_left && !gate) continue;
        queue_world_sprite(game, def, &projection,
            (item->kind == BAJA_SCENERY_CHEVRON ? item->e > 0 :
              (item->e < 0 && item->kind < BAJA_SCENERY_CHEVRON)) ? NG_RENDER_FLIP_X : 0U);
        if (props_left) --props_left;
        columns_left = (int16_t)(columns_left - columns);
    }
}

static void draw_rivals(BajanewGame *game, const BajaView *view, const BajaRoadBand *bands)
{
    uint8_t i;
    for (i = 0; i < BAJA_RIVAL_COUNT; ++i) {
        const BajaRival *rival = &game->sim.rivals[i];
        BajaObjectProjection projection;
        const BajanewSpriteDef *def;
        uint32_t pixels;
        if (!rival->active || rival->finished) continue;
        baja_project_object_in(&game->sim, view, rival->s, rival->e, &projection);
        if (!projection.visible || behind_crest(bands, &projection)) continue;
        pixels = ((uint32_t)(uint16_t)bajanew_rival[0][0].world_width_q8 *
                  (uint16_t)projection.scale_q8) >> 16;
        if (pixels > 255U) pixels = 255U;
        def = rival_lod(i, (uint16_t)pixels);
        queue_world_sprite(game, def, &projection, 0U);
        if (pixels >= 32U && rival->speed > BAJA_FP_ONE / 4 && !game->sim.paused) {
            uint16_t tick = (uint16_t)(divide_by_three((uint16_t)game->frame) + i);
            uint8_t plume = (uint8_t)(tick - divide_by_three(tick)*3);
            uint8_t z = pixels > 64 ? 12 : 7;
            queue_item(game, &ng_asset_plume_frames[plume], projection.screen_x,
                       (int16_t)(projection.ground_y + 4), (uint16_t)(projection.depth + 1),
                       z, (uint8_t)(z * 16 + 15), i == 0 ? NG_RENDER_FLIP_X : 0);
        }
    }
}

static void draw_player(BajanewGame *game, const BajaView *view)
{
    const BajaSim *sim = &game->sim;
    int16_t lean = (int16_t)((sim->steer * (sim->slide ? 10 : 5)) / BAJA_FP_ONE);
    int16_t x = (int16_t)(view->player_x + lean);
    /* Airborne travel is negative. Keep the contact shadow on the track
     * instead of moving the entire horizon when the suspension unloads. */
    int16_t y = (int16_t)(PLAYER_GROUND_Y + ((sim->bounce * 32) >> BAJA_FP_SHIFT));
    uint8_t pose = POSE_NEUTRAL;
    uint8_t wheels = (uint8_t)((sim->player_s >> 15) & 3U);
    uint8_t heavy = sim->surface || sim->slide || sim->boost_timer || sim->exit_boost || sim->launch || sim->landing_event;
    if (sim->air_timer) pose = POSE_AIR;
    else if (sim->bounce > BAJA_FP_ONE / 7 || sim->speed < BAJA_FP_ONE / 10) pose = POSE_SETTLED;
    else if (sim->steer < -(BAJA_FP_ONE / 2)) pose = POSE_LEFT;
    else if (sim->steer > (BAJA_FP_ONE / 2)) pose = POSE_RIGHT;
    if ((sim->previous_input & BAJA_INPUT_BRAKE) && sim->phase == BAJA_PHASE_RACING)
        pose += 20;
    else if ((sim->boost_timer || sim->exit_boost) && (sim->previous_input & BAJA_INPUT_THROTTLE))
        pose += 40;
    const NgSpriteFrame *livery = sim->driver == BAJA_DRIVER_MAX ?
        ng_asset_player_frames : ng_asset_cruz_buggy_frames;
    place(game, &livery[pose + wheels * 5], x, y, 15, 255, 0);
    if (sim->speed > BAJA_FP_ONE / 7 && !sim->air_timer) {
        uint16_t tick = (uint16_t)(game->frame >> 1);
        uint8_t frame = (uint8_t)(tick - divide_by_three(tick)*3);
        int16_t shift = (int16_t)(x - (sim->slide ? lean * 2 : lean));
        uint8_t z = sim->speed > BAJA_FP_ONE / 2 ? 12 : 8;
        uint8_t zy = (uint8_t)(z * 16 + 15);
        if (heavy) {
            uint8_t spray = (uint8_t)((sim->player_s >> 16) & 7U);
            place(game, &ng_asset_spray_frames[spray], (int16_t)(shift - 67), 215,
                  15, 255, 0);
            place(game, &ng_asset_spray_frames[(spray + 3) & 7], (int16_t)(shift + 67),
                  215, 15, 255, NG_RENDER_FLIP_X);
        } else {
            place(game, &ng_asset_plume_frames[frame], (int16_t)(shift - 51), 215, z, zy, 0);
            place(game, &ng_asset_plume_frames[frame == 2 ? 0 : frame + 1], (int16_t)(shift + 51), 216,
                  z, zy, NG_RENDER_FLIP_X);
        }
    }
    uint8_t shadow = (sim->air_timer || pose < 20) ? 0 :
        (uint8_t)((pose >= 40 ? 5 : 1) + (game->frame & 3U));
    place(game, &ng_asset_shadow_frames[shadow], x, PLAYER_GROUND_Y, sim->air_timer ? 12 : 15, 255, 0);
}

/* The chosen racer stands full height; the other one steps back.  A frame's
 * origin is its centre-bottom and the pool anchors it there at any shrink,
 * so both portraits stand on the same line, centred on the same spot. */
static void draw_driver(BajanewGame *game, const NgSpriteFrame *frame,
                        int16_t x, uint8_t chosen)
{
    uint8_t zoom_x = chosen ? 0x0fU : 0x0bU;
    uint8_t zoom_y = (uint8_t)(((zoom_x + 1U) << 4) - 1U);
    place(game, frame, x, DRIVER_BASE_Y, zoom_x, zoom_y, 0U);
}

/* ------------------------------------------------------------------- HUD -- */

static void format_time(char *out, uint32_t frames)
{
    uint16_t seconds, minutes;
    if (frames > 35999U) frames = 35999U;
    seconds = divide_by_three((uint16_t)(divide_by_ten((uint16_t)frames) >> 1));
    minutes = divide_by_three((uint16_t)(divide_by_ten(seconds) >> 1));
    out[0] = (char)('0' + minutes);
    out[1] = 39;
    format_uint(&out[2], (uint16_t)(seconds - minutes * 60U), 2, 1);
    out[4] = '"';
    format_uint(&out[5], divide_by_three((uint16_t)((frames - seconds * 60U) * 5U)), 2, 1);
    out[7] = 0;
}

static void rule(BajanewGame *game, int16_t column, int16_t row,
                 uint8_t width, uint16_t tile)
{
    uint16_t *cells = fix_row(game, row);
    if (!cells) return;
    while (width-- && column < BAJANEW_FIX_COLUMNS) cells[column++] = tile;
}

static void panel(BajanewGame *game, int16_t first, int16_t last)
{
    int16_t y;
    rule(game, 7, first, 26, 0xf00);
    for (y = first + 1; y < last; ++y) {
        rule(game, 8, y, 24, PANEL + ' ');
        uint16_t *row = fix_row(game, y);
        row[7] = 0xf04;
        row[32] = 0xf05;
    }
    rule(game, 7, last, 26, 0xf01);
    rule(game, 7, first, 4, 0xf03);
    rule(game, 29, first, 4, 0xf03);
}

static uint8_t revs(const BajaSim *sim)
{
    int32_t delta = sim->speed * 5 - (sim->gear - 1) * 49152;
    if (delta < 0) return 0;
    if (delta >= 49152) return 255;
    return (uint8_t)divide_by_three((uint16_t)(delta >> 6));
}

static void draw_hud(BajanewGame *game)
{
    const BajaSim *sim = &game->sim;
    char text[8];
    uint16_t speed = (uint16_t)((sim->speed * 216) / BAJA_FP_ONE);
    uint16_t progress = (uint16_t)baja_fp_to_int(baja_fp_mul(sim->player_s, game->progress_scale));
    uint16_t slice = (uint16_t)(sim->player_s >> (BAJA_FP_SHIFT + 7));
    uint8_t needle = (uint8_t)(3 + ((revs(sim) * 19) >> 8));
    if (sim->speed < BAJA_FP_ONE / 40) needle = 1;
    if (sim->phase == BAJA_PHASE_COUNTDOWN && (sim->previous_input & BAJA_INPUT_THROTTLE))
        needle = (uint8_t)((sim->launch ? 18 : 10) + (game->frame & 3U));
    if (sim->air_timer) needle += 2;
    if (needle >= NEEDLE_FRAMES) needle = NEEDLE_FRAMES - 1;
    uint16_t key = (uint16_t)(1 + needle + (slice << 5) + (sim->stage << 11));
#if defined(NG_RENDERER_NO_RUN_REUSE)
    game->dial_key = 0;
#endif
    if (key == game->dial_key) {
        game->hold_instruments = 1;
        game->fix_written |= INSTRUMENT_ROWS;
    } else {
        game->dial_key = key;
        /* The dial never clips. Streaming each row avoids 49 cell bounds
         * checks and multiplications in the middle of the busy race frame. */
        uint16_t dial = (uint16_t)(GAUGE_TILE_BASE + needle * 49);
        for (uint8_t row = 0; row < GAUGE_SIZE; ++row) {
            uint16_t *dst = fix_row(game, GAUGE_ROW + row) + GAUGE_COLUMN;
            dst[0] = dial++;
            dst[1] = dial++;
            dst[2] = dial++;
            dst[3] = dial++;
            dst[4] = dial++;
            dst[5] = dial++;
            dst[6] = dial++;
        }
        {
            const uint16_t *route = bajanew_routes[sim->stage * (BAJANEW_MAP_POINTS + 1) + slice];
            uint8_t row;
            for (row = 0; row < 4; ++row) {
                uint16_t *dst = fix_row(game, (int16_t)(24 + row)) + 31;
                uint8_t x;
                for (x = 0; x < 8; ++x) *dst++ = *route++;
            }
        }
    }
    put_art(game, 1, 3, 10, 1, 0x3a0);
    format_uint(text, sim->position, 1, 1);
    put_big(game, 1, 4, BIG_AMBER, text);
    put_text(game, 3, 5, 0, "/4");
    put_uint(game, 6, 5, SHADE_AMBER, progress, 3, 0);
    put_text(game, 9, 5, SHADE_AMBER, "%");
    if (sim->phase == BAJA_PHASE_RACING) {
        /* Distance to the next car ahead, or the closest pursuer while
         * leading. The latter stays useful when nobody is in the lens. */
        uint16_t gap = 999;
        uint8_t i, side = 0;
        for (i = 0; i < BAJA_RIVAL_COUNT; ++i) {
            const BajaRival *r = &sim->rivals[i];
            BajaFp d = r->s - sim->player_s;
            if (!r->active) continue;
            if (d < 0 && d > -baja_fp_from_int(8) && !r->finished)
                side |= r->e < sim->player_e ? 1U : 2U;
            if (sim->position == 1) d = -d;
            if (d >= 0 && (d >> BAJA_FP_SHIFT) < gap) gap = (uint16_t)(d >> BAJA_FP_SHIFT);
        }
        if (side & 1) put_art(game, 1, 16, 2, 1, 0xf60);
        if (side & 2) put_art(game, 37, 16, 2, 1, 0xf62);
        if (sim->turn && !sim->air_timer)
            put_art(game, 10, 4, 3, 2, (uint16_t)(0xf10U + (sim->turn-1)*6));
        if (!gap) put_text(game, 1, 7, CYAN, "EVEN     ");
        else {
            put_text(game, 1, 7, PANEL, sim->position == 1 ? "LEAD " : "GAP  ");
            put_uint(game, 6, 7, CYAN, gap, 3, 0);
            put_text(game, 9, 7, PANEL, "M");
        }
    }
    put_art(game, 17, 3, 6, 1, 0x3aa);
    format_time(text, sim->race_frames);
    put_big(game, 13, 4, BIG_IVORY, text);
    put_art(game, 29, 3, 10, 1, 0x3b0);
    if (game->best_frames[sim->stage]) {
        format_time(text, game->best_frames[sim->stage]);
        put_text(game, 32, 4, SHADE_GREEN, text);
    } else put_text(game, 32, 4, SHADE_GREEN, "-'--\"--");

    if (sim->split_count) {
        uint8_t n = sim->split_count - 1;
        uint32_t split = sim->split_frames[n];
        uint32_t best = game->best_splits[sim->stage][n];
        put_text(game, 28, 6, GOLD, "S");
        put_uint(game, 29, 6, GOLD, sim->split_count, 1, 1);
        if (best) {
            put_text(game, 31, 6, best >= split ? CYAN : GOLD, best >= split ? "-" : "+");
            format_time(text, best >= split ? best - split : split - best);
        } else format_time(text, split);
        put_text(game, 32, 6, PANEL, text);
    }
    format_uint(text, speed, 3, 1);
    put_big(game, 1, 28, BIG_GREEN, text);
    put_text(game, 7, 29, SHADE_GREEN, "KMH");
    put_text(game, 7, 28, PANEL, "AT");
    put_uint(game, 9, 28, GOLD, sim->gear, 1, 1);
    if (sim->stage == BAJA_GUADALUPE) {
        put_text(game, 30, 28, PANEL, " VALLE DE");
        put_text(game, 30, 29, GOLD, "GUADALUPE");
    } else {
        put_text(game, 28, 28, PANEL, stage_names[sim->stage]);
        put_text(game, 28, 29, GOLD, bonuses[sim->stage]);
    }

    put_text(game, 12, 28, sim->boost == BAJA_BOOST_FULL ? GOLD : CYAN,
             sim->boost_timer ? "   OVERDRIVE    " :
             sim->exit_boost ? "  DRIFT TURBO   " :
             sim->drift_steps >= 10 ? " RELEASE STEER  " :
             sim->boost == BAJA_BOOST_FULL ? " C  BOOST READY " :
             sim->drafting ? (sim->stage == BAJA_SAN_FELIPE ? "  DOUBLE DRAFT  " : "  SLIPSTREAM    ") :
             sim->slide && sim->stage == BAJA_GUADALUPE ? "  SLIDE BONUS   " : "    C  BOOST    ");
    charge_rail(game);
    if ((sim->boost_timer || sim->exit_boost) && (sim->previous_input & BAJA_INPUT_THROTTLE)) {
        uint16_t anim = (uint16_t)((game->frame & 3U) * 15U);
        put_art(game, 0, 17, 5, 3, (uint16_t)(0xe80U + anim));
        put_art(game, 35, 17, 5, 3, (uint16_t)(0xebcU + anim));
    }

    if (sim->hazard_event || sim->collision_event || sim->pass_event || sim->landing_event) {
        game->message_kind = sim->hazard_event ? 1 : sim->collision_event ? 2 :
                             sim->pass_event ? 3 : 4;
        game->message_timer = 19;
    }
    if (game->message_timer) {
        --game->message_timer;
        put_text(game, 15, 7, GOLD,
                 game->message_kind == 1 ? "  IMPACT  " :
                 game->message_kind == 2 ? " CONTACT! " :
                 game->message_kind == 3 ? "   PASS   " : " TOUCHDOWN");
    } else if (sim->surface) put_text(game, 15, 7, GOLD,
                    sim->surface == BAJA_SURFACE_DIRT ? " OFF ROAD " : " SHOULDER ");
    else if (sim->launch && sim->phase == BAJA_PHASE_RACING)
        put_text(game, 13, 7, GOLD, " PERFECT START ");
    else if (sim->slide) put_text(game, 15, 7, CYAN, "   SLIDE  ");
    else if (sim->turn == 5 && !sim->air_timer) put_text(game, 16, 7, CYAN, " CREST! ");
    else if (sim->race_frames < 42 && sim->phase == BAJA_PHASE_RACING)
        put_text(game, 17, 7, CYAN, " GO!  ");
    if (sim->paused) {
        static const char *const mixes[] = {"OFF", "LOW", "MID", "HIGH"};
        /* Keep the panel clear of the cached instrument rows at 21..27. */
        panel(game, 8, 20);
        put_text(game, 14, 10, GOLD, "RACE PAUSED");
        put_text(game, 12, 12, PANEL, "START    RESUME");
        put_text(game, 12, 14, PANEL, "B        RETRY");
        put_text(game, 12, 16, PANEL, "UP       COURSES");
        put_text(game, 12, 18, CYAN, "MUSIC  <       >");
        put_text(game, 22, 18, GOLD, mixes[game->music_mix]);
    }
}

static void draw_race(BajanewGame *game, uint8_t with_actors)
{
    BajaRoadBand bands[BAJA_ROAD_BANDS];
    BajaView view;
    uint8_t level = bajanew_render_level;
    if (level >= 16U) level = 0U;
    if (level >= 5U) return;
    baja_view_init(&game->sim, &view);
    (void)baja_project_bands_in(&game->sim, &view, bands);
    STAGE(4);
    if (level >= 4U) return;
    draw_backdrop(game, &view, bands);
    if (level >= 3U) return;
    draw_road(game, bands);
    STAGE(5);
    if (level >= 2U) return;
    if (with_actors) {
        draw_player(game, &view);
    }
    STAGE(6);
#ifndef NG_HOST
    /* The full chase view spans two fields. Keep short presses from the
     * other field for the next tick. A held button adds no new edges. */
    if (with_actors) game->tap_edges |= ng_platform_read_pad(1).pressed;
#endif
    if (level >= 1U) return;
    if (with_actors) draw_rivals(game, &view, bands);
    STAGE(7);
    if (with_actors) {
        draw_scenery(game, &view, bands, with_actors);
        /* The burst is optional. Reserve the car and gate columns first. */
        if (game->impact_time) {
            int16_t x = (int16_t)(view.player_x + (game->impact_left ? -66 : 66));
            queue_item(game, &ng_asset_impact_frames[8-game->impact_time], x,
                       PLAYER_GROUND_Y-45, 0, 15, 255,
                       game->impact_left ? NG_RENDER_FLIP_X : 0U);
        }
        if (game->sim.stage == BAJA_ENSENADA) draw_sun(game);
        draw_flyover(game);
    }
    STAGE(8);
    draw_items(game);
}

static uint32_t tour_total(const BajaSim *sim)
{
    uint32_t total = 0;
    for (uint8_t i = 0; i < BAJA_STAGE_COUNT; ++i) {
        if (!sim->leg_times[i]) return 0;
        total += sim->leg_times[i];
    }
    return total;
}

static void put_tour_time(BajanewGame *game, uint8_t row, uint32_t total)
{
    char text[8];
    uint8_t tens = 0;
    if (total >= 360000U) {
        put_text(game, 23, row, CYAN, "99 MIN+");
        return;
    }
    while (total >= 36000U) {
        total -= 36000U;
        ++tens;
    }
    if (tens) put_uint(game, 22, row, CYAN, tens, 1, 1);
    format_time(text, total);
    put_text(game, 23, row, CYAN, text);
}

/* Idle portrait motion is independent of either controller. */
static uint8_t portrait_frame(uint8_t tick)
{
    static const uint8_t shine[] = {2,3,4,3,2};
    if (tick < 5) return shine[tick];
    if ((tick >= 41 && tick < 44) || (tick >= 154 && tick < 157)) return 1;
    return 0;
}

static void draw_frame(BajanewGame *game)
{
    const BajaSim *sim = &game->sim;
    uint8_t level = bajanew_render_level;
    if (level >= 16U) level = 0U;
    if (level >= 7U) return;
    clear_next(game);
    ng_renderer_begin(&game->renderer);
    ng_pool_begin(&game->pool);
    game->item_count = 0;
    game->strip_words = 0;
    STAGE(3);
    if (level >= 6U) {
        ng_pool_end(&game->pool);
        game->last_render = ng_renderer_flush(&game->renderer);
        flush_fix(game);
        return;
    }

    switch ((BajaPhase)sim->phase) {
    case BAJA_PHASE_SPLASH:
        /* The developer mark stands alone for its five seconds and ignores
         * every input, exactly as the packet requires. */
        hide_layers(game);
        place(game, &ng_asset_splash_frames[0], 0, 0, 0x0fU, 0xffU, 0U);
        break;
    case BAJA_PHASE_TITLE: {
        /* The title tableau has no steering, throttle or race progression. */
        uint8_t sweep = (uint8_t)(game->frame & 127U);
        uint8_t dust = (uint8_t)((game->frame >> 1) & 7);
        place(game, ng_asset_driver_max_frames + portrait_frame(game->frame), 47, 209, 14, 239, 0);
        place(game, ng_asset_driver_cruz_frames + portrait_frame(game->frame+67), 273, 209, 14, 239, 0);
        place(game, &ng_asset_logo_frames[sweep <= 22 ? sweep : 0], 154, 0, 14, 223, 0);
        place(game, &ng_asset_player_frames[5 * (dust & 3)], 160, 195, 14, 239, 0);
        place(game, &ng_asset_spray_frames[dust], 100, 197, 15, 255, 0);
        place(game, &ng_asset_spray_frames[(dust+3)&7], 220, 197, 15, 255, NG_RENDER_FLIP_X);
        place(game, ng_asset_shadow_frames, 160, 193, 14, 239, 0);
        draw_race(game, 0);
        if (level < 5U) {
            put_art(game, 9, 14, 22, 2, 0xf78);
            put_art(game, 9, 26, 22, 2, (sim->phase_frame & 32U) ? 0xfd0 : 0xfa4);
            rule(game, 0, 28, 40, 0xf03);
            rule(game, 0, 29, 40, PANEL + ' ');
            put_text(game, 10, 29, PANEL, "MAX CRUZ RACING TEAM");
        }
        break;
    }
    case BAJA_PHASE_SELECT: {
        uint8_t is_max = (uint8_t)(sim->driver == BAJA_DRIVER_MAX);
        put_text(game, 5, 3, PANEL, "   STAGE  /4                  ");
        put_uint(game, 14, 3, GOLD, sim->stage + 1, 1, 1);
        put_text(game, 20, 3, CYAN, bonuses[sim->stage]);
        put_text(game, 5, 4, PANEL, "                              ");
        put_text(game, 20 - (int16_t)stage_half[sim->stage], 4, GOLD, stage_names[sim->stage]);
        static const char *const tips[] = {
            " PRESS A ON AMBER FOR A FAST START ",
            " TAP BRAKE WHILE TURNING TO SLIDE  ",
            " RELEASE STEER FOR A DRIFT TURBO   ",
            " FOLLOW A RIVAL TO CHARGE BOOST    "
        };
        put_text(game, 2, 6, PANEL, tips[(sim->phase_frame >> 7) & 3U]);
        rule(game, 4, 23, 13, is_max ? 0xf00 : 0xf01);
        rule(game, 23, 23, 13, is_max ? 0xf01 : 0xf00);
        put_text(game, 4, 24, is_max ? GOLD : PANEL, is_max ? " > MAX    08 " : "   MAX    08 ");
        put_text(game, 23, 24, is_max ? PANEL : GOLD, is_max ? "   CRUZ   06 " : " > CRUZ   06 ");
        put_text(game, 4, 25, is_max ? CYAN : PANEL, " LONG BOOST  ");
        put_text(game, 23, 25, is_max ? PANEL : CYAN, " DIRT GRIP   ");
        put_text(game, 2, 27, PANEL, " UP/DOWN STAGE   LEFT/RIGHT DRIVER ");
        put_text(game, 2, 29, CYAN, " A START / GAS   B BRAKE   C BOOST  ");
        /* Commit the new header alongside the sky before drawing the lower
         * road and portraits. Otherwise the old name lingers for a field. */
        flush_fix(game);
        draw_race(game, 0);
        draw_driver(game, ng_asset_driver_max_frames + portrait_frame(game->frame), 84, is_max);
        draw_driver(game, ng_asset_driver_cruz_frames + portrait_frame(game->frame+67), 236, (uint8_t)!is_max);
        place(game, &ng_asset_panel_frames[is_max], 84, 44, 15, 255, 0);
        place(game, &ng_asset_panel_frames[3 - is_max], 236, 44, 15, 255, 0);
        break;
    }
    case BAJA_PHASE_COUNTDOWN: {
        uint32_t remaining = 3U - (sim->phase_frame / 60U);
        draw_race(game, 1);
        draw_hud(game);
        uint8_t window = sim->phase_frame >= 156U;
        uint16_t *lights = fix_row(game, 12);
        put_text(game, 13, 7, GOLD, sim->launch ? " LAUNCH ARMED " :
                 window ? "  HIT A NOW!  " : "  GET READY   ");
        put_text(game, 20 - (int16_t)stage_half[sim->stage], 9, PANEL, stage_names[sim->stage]);
        for (uint8_t i=0; i<5; ++i) {
            lights[18+i] = (uint16_t)(0xf30U + (sim->launch ? 3 : window ? 2 :
                         sim->phase_frame >= (uint32_t)i*32 ? 1 : 0));
        }
        put_art(game, 17, 13, 6, 5, (uint16_t)(0x340 + (remaining - 1) * 30));
        break;
    }
    case BAJA_PHASE_RACING:
        draw_race(game, 1);
        draw_hud(game);
        break;
    case BAJA_PHASE_FINISHED: {
        char text[8];
        uint8_t final = (uint8_t)(sim->stage == BAJA_STAGE_COUNT - 1);
        draw_race(game, 0);
        panel(game, 4, 28);
        uint8_t medal = (uint8_t)((sim->position-1)*8 + ((sim->phase_frame >> 3) & 7));
        place(game, &ng_asset_cup_frames[medal], 0, 19, 15, 255, 0);
        place(game, &ng_asset_medal_frames[medal], 264, 19, 15, 255, 0);
        put_text(game, 9, 6, GOLD, stage_names[sim->stage]);
        put_text(game, 9, 8, PANEL, sim->driver ? "CRUZ" : "MAX");
        put_text(game, 17, 8, sim->position == 1 ? GOLD : CYAN,
                 sim->position == 1 ? "STAGE WINNER" : "POSITION");
        if (sim->position != 1) {
            put_uint(game, 26, 8, CYAN, sim->position, 1, 1);
            put_text(game, 27, 8, CYAN, "/4");
        }
        put_text(game, 9, 10, PANEL, "RACE TIME");
        format_time(text, sim->race_frames);
        put_text(game, 23, 10, CYAN, text);
        put_text(game, 9, 11, PANEL, game->best_now ? "NEW BEST" : "BEST LEG");
        format_time(text, game->best_frames[sim->stage]);
        put_text(game, 23, 11, GOLD, text);
        if (final && sim->leg_times[0]) {
            static const char *const short_names[] = {"ENSENADA", "GUADALUPE", "OJOS NEGROS", "SAN FELIPE"};
            uint8_t i;
            uint8_t wins = 0;
            put_text(game, 9, 13, CYAN, "STAGE       P     TIME");
            for (i = 0; i < BAJA_STAGE_COUNT; ++i) {
                if (sim->leg_places[i] == 1) ++wins;
                put_text(game, 9, 14+i, PANEL, short_names[i]);
                put_uint(game, 21, 14+i, GOLD, sim->leg_places[i], 1, 1);
                format_time(text, sim->leg_times[i]);
                put_text(game, 23, 14+i, PANEL, text);
            }
            if (wins == BAJA_STAGE_COUNT) {
                put_text(game, 9, 19, GOLD, "PERFECT TOUR");
            } else {
                put_text(game, 9, 19, GOLD, "TOUR   /4 WON");
                put_uint(game, 15, 19, GOLD, wins, 1, 1);
            }
            put_tour_time(game, 19, tour_total(sim));
            put_text(game, 9, 20, PANEL, "BEST TOUR");
            put_tour_time(game, 20, game->best_tour);
        } else {
            put_text(game, 9, 13, PANEL, "TOP SPEED");
            put_uint(game, 23, 13, GOLD, (uint16_t)(((uint32_t)sim->max_speed * 216U) >> 16), 3, 0);
            put_text(game, 27, 13, PANEL, "KMH");
            put_text(game, 9, 14, PANEL, "CLEAN PASSES");
            put_uint(game, 27, 14, CYAN, sim->clean_passes, 3, 0);
            put_text(game, 9, 15, PANEL, "DRIFT TURBOS");
            put_uint(game, 27, 15, CYAN, sim->drift_exits, 3, 0);
            put_text(game, 9, 16, PANEL, "ON ROAD");
            put_uint(game, 26, 16, CYAN, (uint16_t)(sim->on_road * 100UL / sim->race_frames), 3, 0);
            put_text(game, 29, 16, PANEL, "%");
            put_text(game, 9, 17, PANEL, "CONTACTS");
            put_uint(game, 27, 17, GOLD, (uint16_t)sim->collisions, 3, 0);
            put_text(game, 9, 18, PANEL, "OBSTACLES HIT");
            put_uint(game, 27, 18, GOLD, (uint16_t)sim->hazards, 3, 0);
        }
        if (sim->phase_frame > 60U) {
            put_text(game, 9, final ? 22 : 21, CYAN, final ? "A   NEW TOUR" : "A   NEXT STAGE");
            if (!final) put_text(game, 13, 22, GOLD, stage_names[sim->stage + 1]);
            put_text(game, 9, 24, PANEL, "START   RETRY STAGE");
            put_text(game, 9, 26, PANEL, "B       SETUP");
        }
        break;
    }
    default:
        break;
    }

    STAGE(9);
    ng_pool_end(&game->pool);
    game->last_render = ng_renderer_flush(&game->renderer);
    /* Every sprite is placed directly, so the report is the pool's and the
     * strips', not the command list's. */
    game->last_render.active_columns = (uint16_t)(BAJANEW_STRIP_SLOTS + game->pool.used);
    game->last_render.dropped_columns = game->pool.dropped_columns;
    game->last_render.vram_writes = (uint16_t)(game->pool.vram_writes + game->strip_words);
    STAGE(10);
    if (sim->phase != BAJA_PHASE_SELECT) flush_fix(game);
    STAGE(11);
}

void bajanew_game_init(BajanewGame *game)
{
    uint8_t row;
    uint8_t column;
    uint16_t slot = 0;
    uint16_t *words = game->strip_table;
    uint8_t b;
    baja_sim_init_cooperative(&game->sim, ng_platform_kick_watchdog);
    ng_renderer_init(&game->renderer);
    ng_assets_load_palettes();
    /* Sky, ground, then every road band far to near, each in its own run of
     * hardware sprites; the renderer's objects start above them all. */
    ng_strip_init(&game->sky, slot, BACKDROP_WINDOW, ng_asset_sky_frames[0].tiles,
                  ng_asset_sky_frames[0].width_tiles,
                  (uint8_t)ng_asset_sky_frames[0].height_tiles,
                  ng_asset_sky_frames[0].palette);
    ng_strip_build_words(&game->sky, words);
    words += ng_strip_word_count(&game->sky);
    slot = (uint16_t)(slot + BACKDROP_WINDOW);
    ng_strip_init(&game->coast, slot, BACKDROP_WINDOW, ng_asset_coast_frames[0].tiles,
                  ng_asset_coast_frames[0].width_tiles, 2U, ng_asset_coast_frames[0].palette);
    ng_strip_build_words(&game->coast, words);
    words += ng_strip_word_count(&game->coast);
    slot = (uint16_t)(slot + BACKDROP_WINDOW);
    ng_strip_init(&game->ground, slot, BACKDROP_WINDOW, ng_asset_ground_frames[0].tiles,
                  ng_asset_ground_frames[0].width_tiles,
                  (uint8_t)ng_asset_ground_frames[0].height_tiles,
                  ng_asset_ground_frames[0].palette);
    ng_strip_build_words(&game->ground, words);
    words += ng_strip_word_count(&game->ground);
    slot = (uint16_t)(slot + BACKDROP_WINDOW);
    for (b = 0; b < BAJA_ROAD_BANDS; ++b) {
        const BajanewStripDef *def = &bajanew_road_strip[b];
        ng_strip_init(&game->road[b], slot, def->window_columns, def->frame->tiles,
                      def->strip_columns, def->rows, def->palette);
        {
            uint16_t c;
            NgStripLayer *strip = &game->road[b];
            strip->shown_columns = strip->max_columns;
            strip->valid = 1;
            strip->head_zoom = 0x0fffU;
            for (c = 0; c < strip->max_columns; ++c) {
                uint16_t id = (uint16_t)(slot + c + 1U);
                if (c) ng_platform_vram_write(NG_VRAM_SCB3 + id, 0x40);
                ng_platform_vram_write((uint16_t)(id * 64 + 1), def->palette << 8);
                if (def->rows == 2)
                    ng_platform_vram_write((uint16_t)(id * 64 + 3), def->palette << 8);
            }
        }
        ng_platform_kick_watchdog();
        ng_platform_palette_load(def->palette, bajanew_road_palette[b][0]);
        game->road_phase[b] = 0;
        slot = (uint16_t)(slot + def->window_columns);
    }
    game->road_slots = slot;
    /* The renderer keeps only the scanline accounting; the pool owns every
     * slot above the strips. */
    ng_renderer_set_first_slot(&game->renderer, NG_HW_SPRITE_CAPACITY);
    ng_pool_init(&game->pool, game->pool_cache, slot, (uint16_t)(NG_HW_SPRITE_CAPACITY - slot));

    game->item_count = 0;
    game->strip_words = 0;
    game->scenery_cursor = 0;
    game->impact_left = game->impact_time = 0;
    game->message_kind = 0;
    game->message_timer = 0;
    game->audio_engine_step = 0;
    game->audio_load = game->audio_paused = 0;
    game->music_mix = game->audio_mix = 2;
    game->audio_pending = 0;
    game->charged = game->last_driver = 0;
    game->audio_phase = 0xffU;
    game->frame = 0;
    game->sky_pan = 0;
    game->ground_pan = 0;
    /* Hundred percent of the course as a 16.16 scale, so the HUD never divides
     * by the track length. */
    game->progress_scale = baja_fp_div(baja_fp_from_int(100), game->sim.track.total_length);
    game->fix_dirty = 0xffffffffUL;
    game->fix_written = 0;
    game->loaded_stage = BAJA_ENSENADA;
    game->best_tour = 0;
    game->best_now = game->last_slide = game->last_boost = 0;
    for (b = 0; b < BAJA_STAGE_COUNT; ++b) {
        uint8_t i;
        game->best_frames[b] = 0;
        for (i = 0; i < 3; ++i) game->best_splits[b][i] = 0;
    }
    game->initialized = 1;
    game->tap_edges = 0;
    game->dial_key = 0;
    for (row = 0; row < BAJANEW_FIX_ROWS; ++row) {
        for (column = 0; column < BAJANEW_FIX_COLUMNS; ++column) {
            game->fix_shadow[row][column] = FIX_BLANK;
            game->fix_next[row][column] = FIX_BLANK;
        }
    }
    ng_platform_backdrop(0x1119U);
    ng_fix_clear();
    draw_frame(game);
}

/* ----------------------------------------------------------------- sound -- */

/* Indices match tools/race_sfx.py. The sound latch carries one byte per
 * draw, so keep simultaneous events until the Z80 has received each cue. */
enum Effect {
    CONTACT, CRASH, SLIDE, LAND, RED_LIGHT, LETS_GO, OVERDRIVE, PASS_RIGHT,
    FIRST_PLACE, SECOND_PLACE, SAY_CRUZ, READY, SAY_MAX, BRUSH, GATE, DRIFT, PASS_LEFT, SHIFT,
    JUMP, GRAVEL, BRAKE, LAUNCH, PAUSE, RESUME, DRAFT, STAGE_SELECT, CLUTCH, SAND,
    THIRD_PLACE, FOURTH_PLACE
};
#define CUE(n) (1UL << (n))

static uint8_t engine_step(const BajanewGame *game)
{
    const BajaSim *sim = &game->sim;
    uint32_t step;
    if (sim->phase == BAJA_PHASE_COUNTDOWN && (sim->previous_input & BAJA_INPUT_THROTTLE))
        return (uint8_t)((sim->launch ? 39 : 23) + (game->frame & 3U));
    if (sim->speed < BAJA_FP_ONE / 40) return 3U;
    /* Closer ratios in the top gears. Leave headroom for wheelspin. */
    if (sim->gear == 5 && sim->speed >= (3 * BAJA_FP_ONE + 4) / 5)
        step = 34U + (((uint32_t)(sim->speed - (3 * BAJA_FP_ONE + 4) / 5) * 5U) >> 12);
    else
        step = 6U + (sim->gear - 1U) * 6U + ((revs(sim) * (39U - sim->gear * 3U)) >> 8);
    if (sim->boost_timer || sim->exit_boost) step += 3U;
    if (sim->air_timer) step += 10U;
    if (sim->surface == BAJA_SURFACE_DIRT && ((game->frame >> 2) & 1U)) step += 2U;
    return step > 62U ? 62U : (uint8_t)step;
}

static void announce_driver(BajanewGame *game)
{
    /* A quick change of mind supersedes a name still waiting on the latch. */
    game->audio_pending &= ~(CUE(SAY_MAX) | CUE(SAY_CRUZ));
    game->last_driver = game->sim.driver;
    game->audio_pending |= game->last_driver == BAJA_DRIVER_MAX ? CUE(SAY_MAX) : CUE(SAY_CRUZ);
}

static uint8_t audio_scene(BajanewGame *game)
{
    const BajaSim *sim = &game->sim;
    uint8_t old = game->audio_phase;
    game->audio_phase = sim->phase;
    game->audio_pending = 0;
    game->audio_paused = 0;
    game->last_driver = sim->driver;
    game->last_gear = sim->gear;
    game->last_surface = game->last_air = game->last_brake = 0;
    game->last_draft = game->last_slide = game->last_boost = 0;
    game->last_split = game->draft_delay = game->road_delay = game->shift_delay = 0;
    game->charged = sim->boost == BAJA_BOOST_FULL;
    if (sim->phase != BAJA_PHASE_RACING) {
        game->audio_engine_step = game->audio_load = 0;
    }
    switch (sim->phase) {
    case BAJA_PHASE_SPLASH: return 0x25;
    case BAJA_PHASE_TITLE: return 0x26;
    case BAJA_PHASE_SELECT:
        announce_driver(game);
        return old == BAJA_PHASE_TITLE ? 0 : 0x26;
    case BAJA_PHASE_COUNTDOWN:
        game->audio_pending = CUE(RED_LIGHT);
        return 0x27;
    case BAJA_PHASE_RACING:
        game->audio_pending = CUE(LETS_GO);
        if (sim->perfect_start) {
            game->audio_pending |= CUE(LAUNCH);
            game->shift_delay = 22;
        }
        return (uint8_t)(0x21 + sim->stage);
    case BAJA_PHASE_FINISHED:
        game->audio_pending = sim->position == 1 ? CUE(FIRST_PLACE) :
            sim->position == 2 ? CUE(SECOND_PLACE) : sim->position == 3 ?
            CUE(THIRD_PLACE) : CUE(FOURTH_PLACE);
        return sim->position == 1 ? 0x28 : 0x29;
    }
    return 0;
}

static uint32_t pass_sound(const BajaSim *sim)
{
    BajaFp nearest = 3 * BAJA_FP_ONE;
    uint32_t cue = CUE(PASS_RIGHT);
    uint8_t i;
    for (i = 0; i < BAJA_RIVAL_COUNT; ++i) {
        const BajaRival *r = &sim->rivals[i];
        BajaFp gap = sim->player_s - r->s;
        if (r->active && gap >= 0 && gap < nearest) {
            cue = r->e < sim->player_e ? CUE(PASS_LEFT) : CUE(PASS_RIGHT);
            nearest = gap;
        }
    }
    return cue;
}

static void race_sounds(BajanewGame *game)
{
    const BajaSim *sim = &game->sim;
    uint8_t brake = (sim->previous_input & BAJA_INPUT_BRAKE) != 0;
    uint8_t boost = sim->boost_timer ? 2 : (sim->exit_boost ? 1 : 0);
    uint32_t cues = 0;
    if (game->road_delay) --game->road_delay;
    if (game->draft_delay) --game->draft_delay;
    if (game->shift_delay) --game->shift_delay;

    /* The ground sounds share one voice. Give impacts a tail before
     * allowing small stones or braking to take it back. */
    if (sim->hazard_event == BAJA_HAZARD_SOLID) cues = CUE(CRASH);
    else if (sim->collision_event) cues = CUE(CONTACT);
    else if (sim->landing_event) cues = CUE(LAND);
    else if (sim->hazard_event) cues = CUE(BRUSH);
    else if (sim->air_timer && !game->last_air) cues = CUE(JUMP);
    else if (sim->slide && !game->last_slide) cues = CUE(SLIDE);
    else if (!game->road_delay && !sim->air_timer && sim->speed > BAJA_FP_ONE / 6) {
        if (brake && !game->last_brake) cues = CUE(BRAKE);
        else if (sim->surface && (!game->last_surface || sim->surface == BAJA_SURFACE_DIRT))
            cues = sim->stage == BAJA_SAN_FELIPE ? CUE(SAND) : CUE(GRAVEL);
    }
    if (cues) game->road_delay = cues == CUE(CONTACT) || cues == CUE(BRAKE) ? 9 : 21;
    if (boost && boost != game->last_boost) {
        cues |= boost == 2 ? CUE(OVERDRIVE) : CUE(DRIFT);
        game->shift_delay = boost == 2 ? 44 : 18;
    } else if (sim->gear != game->last_gear && !game->shift_delay) {
        cues |= sim->gear > game->last_gear ? CUE(SHIFT) : CUE(CLUTCH);
        game->shift_delay = 6;
    }
    if (sim->pass_event) {
        cues |= pass_sound(sim);
        game->draft_delay = 30;
    } else if (sim->drafting && !game->last_draft && !game->draft_delay) {
        cues |= CUE(DRAFT);
        game->draft_delay = 45;
    }
    if (!game->shift_delay) {
        if (sim->boost == BAJA_BOOST_FULL && !game->charged) cues |= CUE(READY);
        else if (sim->split_count > game->last_split) cues |= CUE(GATE);
    }
    game->charged = sim->boost == BAJA_BOOST_FULL;
    game->last_gear = sim->gear;
    game->last_split = sim->split_count;
    game->last_slide = sim->slide;
    game->last_boost = boost;
    game->last_draft = sim->drafting;
    game->last_surface = sim->surface;
    game->last_air = sim->air_timer != 0;
    game->last_brake = brake;
    game->audio_pending |= cues;
}

uint8_t bajanew_game_audio(BajanewGame *game)
{
    const BajaSim *sim = &game->sim;
    if (game->audio_phase != sim->phase) {
        uint8_t command = audio_scene(game);
        if (command) return command;
    } else if (sim->phase == BAJA_PHASE_RACING) {
        if (sim->paused != game->audio_paused) {
            game->audio_paused = sim->paused;
            game->audio_engine_step = game->audio_load = 0;
            game->audio_pending = sim->paused ? CUE(PAUSE) : CUE(RESUME);
            return sim->paused ? 0x2a : 0x2b;
        }
        if (game->music_mix != game->audio_mix) {
            game->audio_mix = game->music_mix;
            return (uint8_t)(0x0c + game->audio_mix);
        }
        if (!sim->paused) race_sounds(game);
    } else if (sim->phase == BAJA_PHASE_COUNTDOWN) {
        uint32_t f = sim->phase_frame;
        if ((f >= 60 && f < 62) || (f >= 120 && f < 122))
            game->audio_pending |= CUE(RED_LIGHT);
    } else if (sim->phase == BAJA_PHASE_SELECT && game->last_driver != sim->driver) {
        announce_driver(game);
    }

    if (game->audio_pending) {
        uint32_t mask = game->audio_pending;
        uint8_t index = 0;
        if (!(mask & 0xffffU)) { index = 16; mask >>= 16; }
        while (!(mask & 1U)) { mask >>= 1; ++index; }
        game->audio_pending &= game->audio_pending - 1U;
        return (uint8_t)(index < 16 ? 0x10 + index : 0x60 + index);
    }
    if (!sim->paused && (sim->phase == BAJA_PHASE_COUNTDOWN || sim->phase == BAJA_PHASE_RACING)) {
        uint8_t load = sim->air_timer ? 0x2f : (sim->boost_timer || sim->exit_boost) ? 0x2e :
            (sim->previous_input & BAJA_INPUT_THROTTLE) && !(sim->previous_input & BAJA_INPUT_BRAKE)
            ? 0x2d : 0x2c;
        uint8_t step;
        if (load != game->audio_load) {
            game->audio_load = load;
            return load;
        }
        step = (uint8_t)(engine_step(game) + 1U);
        if (step != game->audio_engine_step) {
            game->audio_engine_step = step;
            return (uint8_t)(0x30 + step);
        }
    }
    return 0;
}

void bajanew_game_set_autoplay(BajanewGame *game, uint8_t enabled)
{
    /* BAJANEW has no attract mode: normal play is never driven by a timer. */
    (void)game;
    (void)enabled;
}

static void change_course(BajanewGame *game)
{
    static const NgSpriteFrame *const scenes[][3] = {
        {ng_asset_sky_frames, ng_asset_coast_frames, ng_asset_ground_frames},
        {ng_asset_valle_sky_frames, ng_asset_valle_coast_frames, ng_asset_valle_ground_frames},
        {ng_asset_ojos_sky_frames, ng_asset_ojos_coast_frames, ng_asset_ojos_ground_frames},
        {ng_asset_felipe_sky_frames, ng_asset_felipe_coast_frames, ng_asset_felipe_ground_frames}
    };
    NgStripLayer *layers[] = {&game->sky, &game->coast, &game->ground};
    uint16_t *words = game->strip_table;
    uint8_t i;
    if (game->loaded_stage == BAJA_OJOS_NEGROS || game->sim.stage == BAJA_OJOS_NEGROS)
        bajanew_set_moonlight(game->sim.stage == BAJA_OJOS_NEGROS);
    game->loaded_stage = game->sim.stage;
    bajanew_dust_palette(game->loaded_stage);
    game->audio_pending |= CUE(STAGE_SELECT);
    game->sky_pan = game->ground_pan = 0;
    game->scenery_cursor = 0;
    for (i = 0; i < 3; ++i) {
        const NgSpriteFrame *frame = scenes[game->loaded_stage][i];
        ng_strip_set_tiles(layers[i], frame->tiles, frame->width_tiles, frame->palette);
        ng_strip_build_words(layers[i], words);
        words += ng_strip_word_count(layers[i]);
        ng_platform_kick_watchdog();
    }
    for (i = 0; i < BAJA_ROAD_BANDS; ++i) game->road_phase[i] = 255;
}

void bajanew_game_tick(BajanewGame *game, NgPad pad)
{
    uint8_t was_racing, was_paused, old_mix;
    if (game->initialized == 0U) return;
    STAGE(1);
    old_mix = game->music_mix;
    was_paused = game->sim.paused;
    was_racing = (uint8_t)(game->sim.phase == BAJA_PHASE_RACING);
    {
        BajaFp prior_e = game->sim.player_e;
        uint8_t input = map_input(pad);
        uint8_t step, impact = 0, hit = 0, pass = 0, landed = 0;
        if (was_paused && !(input & (BAJA_INPUT_UP | BAJA_INPUT_BRAKE | BAJA_INPUT_START))) {
            uint8_t edge = input & (uint8_t)~game->sim.previous_input;
            if (edge & BAJA_INPUT_LEFT) game->music_mix = (old_mix + 3U) & 3U;
            else if (edge & BAJA_INPUT_RIGHT) game->music_mix = (old_mix + 1U) & 3U;
        }
        for (step = 0; step < BAJANEW_SIM_STEPS_PER_FRAME; ++step) {
            baja_sim_step(&game->sim, input);
            impact |= game->sim.hazard_event;
            hit |= game->sim.collision_event;
            pass |= game->sim.pass_event;
            landed |= game->sim.landing_event;
        }
        /* A sound or flash on the first physics step must survive the second. */
        if (game->sim.phase != BAJA_PHASE_RACING) game->impact_time = 0;
        else if (hit || impact == BAJA_HAZARD_SOLID) {
            game->impact_time = 8;
            game->impact_left = game->sim.player_e > prior_e;
        } else if (game->impact_time && !game->sim.paused) --game->impact_time;
        game->sim.hazard_event = impact;
        game->sim.collision_event = hit;
        game->sim.pass_event = pass;
        game->sim.landing_event = landed;
    }
    STAGE(2);
    if (game->loaded_stage != game->sim.stage) change_course(game);
    bajanew_leg = game->sim.stage;
    if (game->sim.phase == BAJA_PHASE_COUNTDOWN) game->message_timer = 0;
    if (was_racing && game->sim.phase == BAJA_PHASE_FINISHED) {
        uint32_t frames = game->sim.race_frames;
        uint8_t leg = game->sim.stage;
        if (leg == BAJA_SAN_FELIPE) {
            uint32_t total = tour_total(&game->sim);
            if (total && (!game->best_tour || total < game->best_tour))
                game->best_tour = total;
        }
        game->best_now = !game->best_frames[leg] || frames < game->best_frames[leg];
        if (game->best_now) {
            uint8_t i;
            game->best_frames[leg] = frames;
            for (i = 0; i < 3; ++i) game->best_splits[leg][i] = game->sim.split_frames[i];
        }
    }
    ++game->frame;
    if (was_racing && game->sim.phase == BAJA_PHASE_RACING &&
        (was_paused || game->sim.paused)) {
        /* The pause card uses FIX alone. The world in VRAM stays intact
         * while the board opens and closes, including the frame underneath. */
        if (was_paused != game->sim.paused || old_mix != game->music_mix) {
            clear_next(game);
            draw_hud(game);
            flush_fix(game);
        }
    } else draw_frame(game);
}
