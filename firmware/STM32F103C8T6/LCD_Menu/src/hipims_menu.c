#include "hipims_menu.h"

#include <string.h>

#include "hipims_spi.h"

/* ---------------------------------------------------------------------------
 * Table
 *
 * One row per screen / leaf. Field order and ids match the generated menu
 * this replaces; test/menu_host.fields pins every row and test/menu_host.golden
 * pins the navigation/edit behaviour. Registers are taken from hipims_spi.h,
 * so channels 8..11 automatically skip the anode block 31..35.
 * ------------------------------------------------------------------------- */

typedef struct {
    const char *title;
    const int32_t *factors;
    const char *const *choices;
    int32_t init;
    int32_t min;
    int32_t max;
    int32_t step;
    uint8_t kind;            /* hipims_menu_kind_t */
    uint8_t tag;             /* register / flash slot, or HIPIMS_MENU_NO_TAG */
    uint8_t parent;
    uint8_t child;           /* HIPIMS_MENU_NO_ITEM for leaves */
    uint8_t prev;            /* HIPIMS_MENU_NO_ITEM: stop at the edge */
    uint8_t next;
    uint8_t factor_count;
    uint8_t choice_count;
} menu_entry_t;

static const int32_t k_factors_4[] = { 50, 500, 5000, 50000 };
static const int32_t k_factors_3[] = { 50, 500, 5000 };

static const char *const k_choice_enable[] = { "Off", "On", "Test" };
static const char *const k_choice_switch[] = { "Off", "On" };

/* Time fields store raw 20 ns cycles. Delays are signed cycles relative to
 * the leg A start with no bias in the register; the FPGA adds
 * MARGIN_PRE_CYCLES (25000) inside resolve_start_time(), so the delay must
 * stay inside HIPIMS_TIME_DELAY_MIN..HIPIMS_TIME_DELAY_MAX (hipims_spi.h).
 * Old flash values outside that range are shown as stored and can be fixed
 * by editing; hipims_sync refuses to start with them. */
#define HIPIMS_DEADTIME_MAX   100 /* raw cycles: 0..2000 ns */

/* The four rows of channel n, built once for all 12 channels. The tag
 * expressions are the register map macros, so CH7 -> CH8 jumps over the
 * anode block (31..35) instead of colliding with it. */
#define HIPIMS_CH_ITEMS(n, prev_item, next_item) \
    [HIPIMS_MENU_ITEM_CH##n] = { \
        .title = "Channel " #n, \
        .kind = HIPIMS_MENU_BRANCH, \
        .tag = HIPIMS_MENU_NO_TAG, \
        .parent = HIPIMS_MENU_ITEM_OPTIONS, \
        .child = HIPIMS_MENU_ITEM_CH##n##_ENABLE, \
        .prev = prev_item, \
        .next = next_item, \
    }, \
    [HIPIMS_MENU_ITEM_CH##n##_ENABLE] = { \
        .title = "Enable", \
        .kind = HIPIMS_MENU_CHOICE, \
        .tag = HIPIMS_REG_CH_ENABLE(n), \
        .parent = HIPIMS_MENU_ITEM_CH##n, \
        .child = HIPIMS_MENU_NO_ITEM, \
        .prev = HIPIMS_MENU_ITEM_CH##n##_WIDTH, \
        .next = HIPIMS_MENU_ITEM_CH##n##_DELAY, \
        .choices = k_choice_switch, \
        .choice_count = 2, \
    }, \
    [HIPIMS_MENU_ITEM_CH##n##_DELAY] = { \
        .title = "Delay", \
        .kind = HIPIMS_MENU_TIME, \
        .tag = HIPIMS_REG_CH_DELAY(n), \
        .parent = HIPIMS_MENU_ITEM_CH##n, \
        .child = HIPIMS_MENU_NO_ITEM, \
        .prev = HIPIMS_MENU_ITEM_CH##n##_ENABLE, \
        .next = HIPIMS_MENU_ITEM_CH##n##_WIDTH, \
        .min = HIPIMS_TIME_DELAY_MIN, \
        .max = HIPIMS_TIME_DELAY_MAX, \
        .step = 1, \
        .factors = k_factors_4, \
        .factor_count = 4, \
    }, \
    [HIPIMS_MENU_ITEM_CH##n##_WIDTH] = { \
        .title = "Width", \
        .kind = HIPIMS_MENU_TIME, \
        .tag = HIPIMS_REG_CH_WIDTH(n), \
        .parent = HIPIMS_MENU_ITEM_CH##n, \
        .child = HIPIMS_MENU_NO_ITEM, \
        .prev = HIPIMS_MENU_ITEM_CH##n##_DELAY, \
        .next = HIPIMS_MENU_ITEM_CH##n##_ENABLE, \
        .min = 0, \
        .max = HIPIMS_TIME_WIDTH_MAX, \
        .step = 1, \
        .factors = k_factors_4, \
        .factor_count = 4, \
    }

static const menu_entry_t s_menu_items[HIPIMS_MENU_ITEM_COUNT] = {
    [HIPIMS_MENU_ITEM_ROOT] = {
        .title = "root",
        .kind = HIPIMS_MENU_BRANCH,
        .tag = HIPIMS_MENU_NO_TAG,
        .parent = HIPIMS_MENU_NO_ITEM,
        .child = HIPIMS_MENU_ITEM_ENABLE,
        .prev = HIPIMS_MENU_NO_ITEM,
        .next = HIPIMS_MENU_NO_ITEM,
    },
    [HIPIMS_MENU_ITEM_ENABLE] = {
        .title = "Enable",
        .kind = HIPIMS_MENU_CHOICE,
        .tag = HIPIMS_REG_ENABLE,
        .parent = HIPIMS_MENU_ITEM_ROOT,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_ERRORS,
        .next = HIPIMS_MENU_ITEM_OPTIONS,
        .choices = k_choice_enable,
        .choice_count = 3,
    },
    [HIPIMS_MENU_ITEM_OPTIONS] = {
        .title = "Options",
        .kind = HIPIMS_MENU_BRANCH,
        .tag = HIPIMS_MENU_NO_TAG,
        .parent = HIPIMS_MENU_ITEM_ROOT,
        .child = HIPIMS_MENU_ITEM_PERIOD,
        .prev = HIPIMS_MENU_ITEM_ENABLE,
        .next = HIPIMS_MENU_ITEM_ERRORS,
    },
    [HIPIMS_MENU_ITEM_PERIOD] = {
        .title = "Period (>=1ms)",
        .kind = HIPIMS_MENU_TIME,
        .tag = HIPIMS_REG_PERIOD,
        .parent = HIPIMS_MENU_ITEM_OPTIONS,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_NO_ITEM,
        .next = HIPIMS_MENU_ITEM_LEG_A,
        .init = HIPIMS_DEFAULT_PERIOD_CYCLES,
        .min = HIPIMS_PERIOD_OFFSET_CYCLES,
        .max = HIPIMS_TIME_WIDTH_MAX,
        .step = 1,
        .factors = k_factors_4,
        .factor_count = 4,
    },
    [HIPIMS_MENU_ITEM_LEG_A] = {
        .title = "Leg A",
        .kind = HIPIMS_MENU_BRANCH,
        .tag = HIPIMS_MENU_NO_TAG,
        .parent = HIPIMS_MENU_ITEM_OPTIONS,
        .child = HIPIMS_MENU_ITEM_LEG_A_ENABLE,
        .prev = HIPIMS_MENU_ITEM_PERIOD,
        .next = HIPIMS_MENU_ITEM_LEG_B,
    },
    [HIPIMS_MENU_ITEM_LEG_A_WIDTH] = {
        .title = "Width",
        .kind = HIPIMS_MENU_TIME,
        .tag = HIPIMS_REG_LEGA_WIDTH,
        .parent = HIPIMS_MENU_ITEM_LEG_A,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_LEG_A_ENABLE,
        .next = HIPIMS_MENU_ITEM_LEG_A_ENABLE,
        .min = 0,
        .max = HIPIMS_TIME_WIDTH_MAX,
        .step = 1,
        .factors = k_factors_3,
        .factor_count = 3,
    },
    [HIPIMS_MENU_ITEM_LEG_A_ENABLE] = {
        .title = "Enable",
        .kind = HIPIMS_MENU_CHOICE,
        .tag = HIPIMS_REG_LEGA_ENABLE,
        .parent = HIPIMS_MENU_ITEM_LEG_A,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_LEG_A_WIDTH,
        .next = HIPIMS_MENU_ITEM_LEG_A_WIDTH,
        .choices = k_choice_switch,
        .choice_count = 2,
    },
    [HIPIMS_MENU_ITEM_LEG_B] = {
        .title = "Leg B",
        .kind = HIPIMS_MENU_BRANCH,
        .tag = HIPIMS_MENU_NO_TAG,
        .parent = HIPIMS_MENU_ITEM_OPTIONS,
        .child = HIPIMS_MENU_ITEM_LEG_B_ENABLE,
        .prev = HIPIMS_MENU_ITEM_LEG_A,
        .next = HIPIMS_MENU_ITEM_CH0,
    },
    [HIPIMS_MENU_ITEM_LEG_B_ENABLE] = {
        .title = "Enable",
        .kind = HIPIMS_MENU_CHOICE,
        .tag = HIPIMS_REG_LEGB_ENABLE,
        .parent = HIPIMS_MENU_ITEM_LEG_B,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_LEG_B_WIDTH,
        .next = HIPIMS_MENU_ITEM_LEG_B_DELAY,
        .choices = k_choice_switch,
        .choice_count = 2,
    },
    [HIPIMS_MENU_ITEM_LEG_B_DELAY] = {
        .title = "Delay",
        .kind = HIPIMS_MENU_TIME,
        .tag = HIPIMS_REG_LEGB_DELAY,
        .parent = HIPIMS_MENU_ITEM_LEG_B,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_LEG_B_ENABLE,
        .next = HIPIMS_MENU_ITEM_LEG_B_WIDTH,
        .min = HIPIMS_TIME_DELAY_MIN,
        .max = HIPIMS_TIME_DELAY_MAX,
        .step = 1,
        .factors = k_factors_4,
        .factor_count = 4,
    },
    [HIPIMS_MENU_ITEM_LEG_B_WIDTH] = {
        .title = "Width",
        .kind = HIPIMS_MENU_TIME,
        .tag = HIPIMS_REG_LEGB_WIDTH,
        .parent = HIPIMS_MENU_ITEM_LEG_B,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_LEG_B_DELAY,
        .next = HIPIMS_MENU_ITEM_LEG_B_ENABLE,
        .min = 0,
        .max = HIPIMS_TIME_WIDTH_MAX,
        .step = 1,
        .factors = k_factors_4,
        .factor_count = 4,
    },

    HIPIMS_CH_ITEMS(0, HIPIMS_MENU_ITEM_LEG_B, HIPIMS_MENU_ITEM_CH1),
    HIPIMS_CH_ITEMS(1, HIPIMS_MENU_ITEM_CH0, HIPIMS_MENU_ITEM_CH2),
    HIPIMS_CH_ITEMS(2, HIPIMS_MENU_ITEM_CH1, HIPIMS_MENU_ITEM_CH3),
    HIPIMS_CH_ITEMS(3, HIPIMS_MENU_ITEM_CH2, HIPIMS_MENU_ITEM_CH4),
    HIPIMS_CH_ITEMS(4, HIPIMS_MENU_ITEM_CH3, HIPIMS_MENU_ITEM_CH5),
    HIPIMS_CH_ITEMS(5, HIPIMS_MENU_ITEM_CH4, HIPIMS_MENU_ITEM_CH6),
    HIPIMS_CH_ITEMS(6, HIPIMS_MENU_ITEM_CH5, HIPIMS_MENU_ITEM_CH7),
    HIPIMS_CH_ITEMS(7, HIPIMS_MENU_ITEM_CH6, HIPIMS_MENU_ITEM_CH8),
    HIPIMS_CH_ITEMS(8, HIPIMS_MENU_ITEM_CH7, HIPIMS_MENU_ITEM_CH9),
    HIPIMS_CH_ITEMS(9, HIPIMS_MENU_ITEM_CH8, HIPIMS_MENU_ITEM_CH10),
    HIPIMS_CH_ITEMS(10, HIPIMS_MENU_ITEM_CH9, HIPIMS_MENU_ITEM_CH11),
    HIPIMS_CH_ITEMS(11, HIPIMS_MENU_ITEM_CH10, HIPIMS_MENU_ITEM_ANODE),

    [HIPIMS_MENU_ITEM_ANODE] = {
        .title = "HP2 - Anode",
        .kind = HIPIMS_MENU_BRANCH,
        .tag = HIPIMS_MENU_NO_TAG,
        .parent = HIPIMS_MENU_ITEM_OPTIONS,
        .child = HIPIMS_MENU_ITEM_ANODE_ENABLE,
        .prev = HIPIMS_MENU_ITEM_CH11,
        .next = HIPIMS_MENU_NO_ITEM,
    },
    [HIPIMS_MENU_ITEM_ANODE_ENABLE] = {
        .title = "Enable",
        .kind = HIPIMS_MENU_CHOICE,
        .tag = HIPIMS_REG_ANODE_ENABLE,
        .parent = HIPIMS_MENU_ITEM_ANODE,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_ANODE_DEADTIME,
        .next = HIPIMS_MENU_ITEM_ANODE_PERIOD,
        .choices = k_choice_switch,
        .choice_count = 2,
    },
    [HIPIMS_MENU_ITEM_ANODE_PERIOD] = {
        .title = "Period",
        .kind = HIPIMS_MENU_TIME,
        .tag = HIPIMS_REG_ANODE_PERIOD,
        .parent = HIPIMS_MENU_ITEM_ANODE,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_ANODE_ENABLE,
        .next = HIPIMS_MENU_ITEM_ANODE_DELAY,
        .min = 0,
        .max = HIPIMS_TIME_WIDTH_MAX,
        .step = 1,
        .factors = k_factors_4,
        .factor_count = 4,
    },
    [HIPIMS_MENU_ITEM_ANODE_DELAY] = {
        .title = "Delay",
        .kind = HIPIMS_MENU_TIME,
        .tag = HIPIMS_REG_ANODE_DELAY,
        .parent = HIPIMS_MENU_ITEM_ANODE,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_ANODE_PERIOD,
        .next = HIPIMS_MENU_ITEM_ANODE_DURATION,
        .min = HIPIMS_TIME_DELAY_MIN,
        .max = HIPIMS_TIME_DELAY_MAX,
        .step = 1,
        .factors = k_factors_4,
        .factor_count = 4,
    },
    [HIPIMS_MENU_ITEM_ANODE_DURATION] = {
        .title = "Duration",
        .kind = HIPIMS_MENU_TIME,
        .tag = HIPIMS_REG_ANODE_DURATION,
        .parent = HIPIMS_MENU_ITEM_ANODE,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_ANODE_DELAY,
        .next = HIPIMS_MENU_ITEM_ANODE_DEADTIME,
        .min = 0,
        .max = HIPIMS_TIME_WIDTH_MAX,
        .step = 1,
        .factors = k_factors_4,
        .factor_count = 4,
    },
    [HIPIMS_MENU_ITEM_ANODE_DEADTIME] = {
        .title = "Deadtime",
        .kind = HIPIMS_MENU_DEADTIME,
        .tag = HIPIMS_REG_ANODE_DEADTIME,
        .parent = HIPIMS_MENU_ITEM_ANODE,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_ANODE_DURATION,
        .next = HIPIMS_MENU_ITEM_ANODE_ENABLE,
        .min = 0,
        .max = HIPIMS_DEADTIME_MAX,
        .step = 1,
    },
    [HIPIMS_MENU_ITEM_ERRORS] = {
        .title = "Errors",
        .kind = HIPIMS_MENU_ACTION,
        .tag = HIPIMS_MENU_NO_TAG,
        .parent = HIPIMS_MENU_ITEM_ROOT,
        .child = HIPIMS_MENU_NO_ITEM,
        .prev = HIPIMS_MENU_ITEM_OPTIONS,
        .next = HIPIMS_MENU_ITEM_ENABLE,
    },
};

/* ---------------------------------------------------------------------------
 * State
 * ------------------------------------------------------------------------- */

#define HIPIMS_MENU_BUF_LEN 32 /* LCD_STRING_LEN in the generated code */

static struct {
    uint8_t current;
    uint8_t state; /* 0 = navigation, 1 = editing */
    bool dirty;
    bool update;
    bool edit_changed; /* operator changed the current edit draft */
    int32_t value[HIPIMS_MENU_ITEM_COUNT];  /* choice index or raw cycles */
    uint8_t factor[HIPIMS_MENU_ITEM_COUNT]; /* step index for TIME items */
    char title[HIPIMS_MENU_BUF_LEN];
    char value_line[HIPIMS_MENU_BUF_LEN];
} s_menu;

/* ---------------------------------------------------------------------------
 * Formatting (integer only, byte-for-byte the same text as the old glue)
 * ------------------------------------------------------------------------- */

static void append_uint32(char *buf, size_t *pos, uint32_t value, uint8_t min_digits)
{
    char tmp[12];
    uint8_t n = 0;
    do
    {
        tmp[n++] = (char)('0' + (value % 10));
        value /= 10;
    } while (value != 0 || n < min_digits);

    while (n > 0) { buf[(*pos)++] = tmp[--n]; }
}

/* Raw register cycles (1 LSB = 20 ns) as "us.nnn". The magnitude is formed
 * by unsigned subtraction so INT32_MIN is handled without signed overflow;
 * 50 cycles = 1 us and the remainder (0..49) * 20 ns is exact nanoseconds. */
static void append_us(char *buf, size_t *pos, int32_t raw_cycles)
{
    bool neg = (raw_cycles < 0);
    uint32_t mag = neg ? (uint32_t)0 - (uint32_t)raw_cycles : (uint32_t)raw_cycles;
    uint32_t us = mag / 50u;
    uint32_t ns = (mag % 50u) * 20u;

    if (neg) { buf[(*pos)++] = '-'; }
    append_uint32(buf, pos, us, 1);
    buf[(*pos)++] = '.';
    append_uint32(buf, pos, ns, 3);
}

/* Step size shown next to the value: factor cycles -> "1u"/"100u"/"1m" . */
static void append_step_label(char *buf, size_t *pos, int32_t factor_raw_cycles)
{
    uint32_t ns = (uint32_t)factor_raw_cycles * 20u;
    if (ns < 1000000u)
    {
        append_uint32(buf, pos, ns / 1000u, 1);
        buf[(*pos)++] = 'u';
    }
    else
    {
        append_uint32(buf, pos, ns / 1000000u, 1);
        buf[(*pos)++] = 'm';
    }
}

/* Right-edge marker: '>' in navigation, '*' while editing. The historical
 * truncation rule is kept on purpose: a value line longer than 15 columns is
 * cut to 15 and the marker overwrites the 16th column. */
static void pad_marker(void)
{
    int len = (int)strlen(s_menu.value_line);
    if (len > HIPIMS_MENU_LINE_LEN - 1) { len = HIPIMS_MENU_LINE_LEN - 1; }
    while (len < HIPIMS_MENU_LINE_LEN - 1) { s_menu.value_line[len++] = ' '; }
    s_menu.value_line[len] = (s_menu.state != 0) ? '*' : '>';
    s_menu.value_line[len + 1] = '\0';
}

/* ---------------------------------------------------------------------------
 * Navigation and editing
 * ------------------------------------------------------------------------- */

static bool is_leaf(uint8_t item)
{
    return s_menu_items[item].child == HIPIMS_MENU_NO_ITEM;
}

static void go_to(uint8_t item)
{
    if (item >= HIPIMS_MENU_ITEM_COUNT || item == s_menu.current) { return; }
    s_menu.current = item;
    s_menu.dirty = true;
}

static uint8_t sibling(uint8_t item, int8_t delta)
{
    bool back = delta < 0;
    int steps = back ? -(int)delta : (int)delta;
    uint8_t cur = item;

    for (int i = 0; i < steps; ++i)
    {
        uint8_t next = back ? s_menu_items[cur].prev : s_menu_items[cur].next;
        if (next == HIPIMS_MENU_NO_ITEM) { return cur; } /* edge: stop */
        cur = next;
    }
    return cur;
}

static int32_t clamp_choice(const menu_entry_t *e, int32_t value)
{
    /* Out-of-range data (old or corrupt flash) must never promote a choice
     * to an active one: anything outside the list reads as index 0. For the
     * On/Off switches that is Off (the FPGA enables only at exactly 1). */
    if (value < 0 || value >= (int32_t)e->choice_count) { return 0; }
    return value;
}

static void edit_position(uint8_t item, int8_t delta)
{
    const menu_entry_t *e = &s_menu_items[item];
    int32_t old_value = s_menu.value[item];

    /* A delay stored value may have changed behind the menu RAM cache right
     * before the first rotation, before any draw/tick could refresh it. While
     * the draft is still untouched, start from the fresh value. */
    if (!s_menu.edit_changed)
    {
        int32_t fresh = hipims_menu_on_read_value(item, old_value);
        if (fresh != old_value)
        {
            old_value = fresh;
            s_menu.value[item] = fresh;
            s_menu.dirty = true;
        }
    }

    int32_t value = old_value;

    switch ((hipims_menu_kind_t)e->kind)
    {
    case HIPIMS_MENU_CHOICE:
    {
        int32_t count = (int32_t)e->choice_count;
        if (count == 0) { return; }
        if (delta > 0)
        {
            if ((int32_t)delta + value < count) { value += delta; }
            else { value = 0; }
        }
        else if (delta < 0)
        {
            if (value >= -(int32_t)delta) { value += delta; }
            else { value = count - 1; }
        }
        break;
    }
    case HIPIMS_MENU_TIME:
    {
        /* 64-bit intermediate: delta*factor may be applied to an old
         * out-of-range int32 value (e.g. INT32_MIN/MAX from flash). The
         * result is clamped on both sides, whatever the rotation direction. */
        int32_t factor = e->factors[s_menu.factor[item]];
        int64_t next = (int64_t)value + (int64_t)delta * factor;
        if (next > e->max) { next = e->max; }
        if (next < e->min) { next = e->min; }
        value = (int32_t)next;
        break;
    }
    case HIPIMS_MENU_DEADTIME:
    {
        int64_t next = (int64_t)value + (int64_t)delta * e->step;
        if (next > e->max) { next = e->max; }
        if (next < e->min) { next = e->min; }
        value = (int32_t)next;
        break;
    }
    default:
        return;
    }

    if (value != old_value)
    {
        s_menu.value[item] = value;
        s_menu.edit_changed = true;
        s_menu.dirty = true;
    }
}

void hipims_menu_init(void)
{
    memset(&s_menu, 0, sizeof s_menu);
    for (uint8_t i = 0; i < HIPIMS_MENU_ITEM_COUNT; ++i)
    {
        s_menu.value[i] = s_menu_items[i].init;
    }
    s_menu.current = HIPIMS_MENU_ITEM_ENABLE;
    s_menu.state = 0;
}

void hipims_menu_position(int8_t delta)
{
    if (delta == 0) { return; }

    if (s_menu.state == 0)
    {
        go_to(sibling(s_menu.current, delta));
    }
    else
    {
        edit_position(s_menu.current, delta);
    }
}

void hipims_menu_enter(void)
{
    uint8_t item = s_menu.current;
    const menu_entry_t *e = &s_menu_items[item];

    if (!is_leaf(item))
    {
        go_to(e->child);
        return;
    }

    if (s_menu.state == 0)
    {
        int32_t fresh = hipims_menu_on_read_value(item, s_menu.value[item]);
        if (fresh != s_menu.value[item])
        {
            s_menu.value[item] = fresh;
        }
        s_menu.state = 1;
        s_menu.edit_changed = false;
        s_menu.dirty = true;
        return;
    }

    switch ((hipims_menu_kind_t)e->kind)
    {
    case HIPIMS_MENU_CHOICE:
    {
        int32_t count = (int32_t)e->choice_count;
        if (count > 0)
        {
            int32_t before = s_menu.value[item];
            int32_t idx = clamp_choice(e, before);
            if (idx + 1 < count) { s_menu.value[item] = idx + 1; }
            else { s_menu.value[item] = 0; }
            if (s_menu.value[item] != before) { s_menu.edit_changed = true; }
        }
        break;
    }
    case HIPIMS_MENU_TIME:
    {
        uint8_t idx = s_menu.factor[item];
        if ((uint8_t)(idx + 1) >= e->factor_count) { s_menu.factor[item] = 0; }
        else { s_menu.factor[item] = (uint8_t)(idx + 1); }
        break;
    }
    case HIPIMS_MENU_ACTION:
        hipims_menu_on_action(item);
        break;
    case HIPIMS_MENU_DEADTIME:
    default:
        break; /* no click action */
    }
    s_menu.dirty = true;
}

void hipims_menu_back(void)
{
    uint8_t item = s_menu.current;

    if (s_menu.state != 0)
    {
        bool changed = s_menu.edit_changed;
        s_menu.state = 0;
        s_menu.edit_changed = false;
        s_menu.dirty = true;
        const menu_entry_t *e = &s_menu_items[item];
        if (e->tag != HIPIMS_MENU_NO_TAG)
        {
            hipims_menu_on_commit(item, s_menu.value[item], changed);
        }
    }
    else
    {
        uint8_t parent = s_menu_items[item].parent;
        if (parent != HIPIMS_MENU_ITEM_ROOT && parent != HIPIMS_MENU_NO_ITEM)
        {
            go_to(parent);
        }
    }
}

void hipims_menu_set_dirty(void)
{
    s_menu.dirty = true;
}

bool hipims_menu_update(void)
{
    if (!s_menu.dirty) { return false; }

    memset(s_menu.title, 0, sizeof s_menu.title);
    memset(s_menu.value_line, 0, sizeof s_menu.value_line);

    uint8_t item = s_menu.current;
    const menu_entry_t *e = &s_menu_items[item];
    strncpy(s_menu.title, e->title, sizeof s_menu.title - 1);

    if (is_leaf(item))
    {
        switch ((hipims_menu_kind_t)e->kind)
        {
        case HIPIMS_MENU_CHOICE:
        {
            const char *text = e->choices[clamp_choice(e, s_menu.value[item])];
            strncpy(s_menu.value_line, text, HIPIMS_MENU_BUF_LEN - 1);
            s_menu.value_line[HIPIMS_MENU_BUF_LEN - 1] = '\0';
            pad_marker();
            break;
        }
        case HIPIMS_MENU_TIME:
        {
            size_t pos = 0;
            int32_t raw = s_menu.value[item];
            bool neg = raw < 0;
            uint32_t mag = neg ? (uint32_t)0 - (uint32_t)raw : (uint32_t)raw;
            uint32_t us = mag / 50u;
            /* Usable bounds are at most 167772.140 us (6 digits); a negative
             * value with 6 digits plus " 1u" would exceed 15 columns. Such
             * corrupt magnitudes get an explicit token instead of a cut-off
             * number. Normal values (including a long step label) keep the
             * historical truncation rule in pad_marker(). */
            bool fits = (us <= (neg ? 99999u : 999999u));
            if (!fits)
            {
                if (neg) { s_menu.value_line[pos++] = '-'; }
                s_menu.value_line[pos++] = '!';
                s_menu.value_line[pos++] = 'O';
                s_menu.value_line[pos++] = 'V';
                s_menu.value_line[pos++] = 'E';
                s_menu.value_line[pos++] = 'R';
            }
            else
            {
                append_us(s_menu.value_line, &pos, raw);
                s_menu.value_line[pos++] = 'u';
                s_menu.value_line[pos++] = 's';
                s_menu.value_line[pos++] = ' ';
                append_step_label(s_menu.value_line, &pos,
                                  e->factors[s_menu.factor[item]]);
            }
            pad_marker();
            break;
        }
        case HIPIMS_MENU_DEADTIME:
        {
            size_t pos = 0;
            uint32_t ns = (uint32_t)s_menu.value[item] * 20u;
            append_uint32(s_menu.value_line, &pos, ns, 1);
            s_menu.value_line[pos++] = 'n';
            s_menu.value_line[pos++] = 's';
            pad_marker();
            break;
        }
        case HIPIMS_MENU_ACTION:
            hipims_menu_on_action_text(s_menu.title, s_menu.value_line);
            break;
        default:
            break;
        }
    }
    else
    {
        s_menu.value_line[0] = '>';
    }

    s_menu.dirty = false;
    s_menu.update = true;
    return true;
}

bool hipims_menu_ack_redraw(void)
{
    bool ack = s_menu.update;
    s_menu.update = false;
    return ack;
}

const char *hipims_menu_title(void)
{
    return s_menu.title;
}

const char *hipims_menu_value(void)
{
    return s_menu.value_line;
}

uint8_t hipims_menu_current(void)
{
    return s_menu.current;
}

uint8_t hipims_menu_item_count(void)
{
    return (uint8_t)HIPIMS_MENU_ITEM_COUNT;
}

bool hipims_menu_item_info(uint8_t item, hipims_menu_info_t *info)
{
    if (item >= HIPIMS_MENU_ITEM_COUNT || info == NULL) { return false; }
    const menu_entry_t *e = &s_menu_items[item];
    info->title = e->title;
    info->kind = (hipims_menu_kind_t)e->kind;
    info->tag = e->tag;
    info->min = e->min;
    info->max = e->max;
    info->step = e->step;
    info->factors = e->factors;
    info->factor_count = e->factor_count;
    info->choices = e->choices;
    info->choice_count = e->choice_count;
    return true;
}

uint8_t hipims_menu_tag(uint8_t item)
{
    if (item >= HIPIMS_MENU_ITEM_COUNT) { return HIPIMS_MENU_NO_TAG; }
    return s_menu_items[item].tag;
}

int32_t hipims_menu_get_value(uint8_t item)
{
    if (item >= HIPIMS_MENU_ITEM_COUNT) { return 0; }
    return s_menu.value[item];
}

void hipims_menu_set_value(uint8_t item, int32_t value)
{
    if (item >= HIPIMS_MENU_ITEM_COUNT) { return; }
    const menu_entry_t *e = &s_menu_items[item];

    switch ((hipims_menu_kind_t)e->kind)
    {
    case HIPIMS_MENU_CHOICE:
        s_menu.value[item] = clamp_choice(e, value);
        break;
    case HIPIMS_MENU_TIME:
    case HIPIMS_MENU_DEADTIME:
        s_menu.value[item] = value;
        break;
    default:
        break; /* branches and the action leaf hold no value */
    }
}

bool hipims_menu_edit_changed(uint8_t item)
{
    return s_menu.state != 0 && s_menu.current == item && s_menu.edit_changed;
}
