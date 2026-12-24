/* Host check of the native HiPIMS menu (src/hipims_menu.c) and its glue.
 *
 * Drives the same loop as main.c with synthetic encoder events, records both
 * LCD rows after every step plus the storage/sync journal, and compares the
 * result with menu_host.golden. Both golden files were captured from the
 * MenuCraft-generated menu before it was replaced by the native table menu;
 * the transcript and the item table must stay the same.
 *
 * The old simulation/lcd-enable-test, lcd-menu-nav and menucraft-review
 * checks are folded in here: glue commit rules and the stored-Enable check as
 * transcript lines plus assertions in boot(), navigation boundaries and
 * extreme encoder steps as assertions in edge_cases().
 *
 * Usage:
 *     menu_host <menu_host.golden>                  compare the transcript
 *     menu_host --print                             print the transcript
 *     menu_host --fields [<menu_host.fields>]       item table (compare or print)
 *
 * The hardware modules are stubbed here: flash storage, hipims_sync, fault
 * flags, SPI counters and the LCD. Only the menu and its glue run for real.
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "hipims_fault.h"
#include "hipims_lcd1602.h"
#include "hipims_menu.h"
#include "hipims_menu_glue.h"
#include "hipims_spi.h"
#include "hipims_storage.h"
#include "hipims_sync.h"

#define LEN 16

/* --- fake flash + journal ------------------------------------------------ */
static int32_t g_flash[HIPIMS_NUM_REGS];
static char g_journal[128];

static void journal(const char *entry)
{
    strncat(g_journal, " ", sizeof g_journal - strlen(g_journal) - 1);
    strncat(g_journal, entry, sizeof g_journal - strlen(g_journal) - 1);
}

int32_t storage_get(uint16_t addr)
{
    return addr < HIPIMS_NUM_REGS ? g_flash[addr] : 0;
}

void storage_set(uint16_t addr, int32_t value)
{
    char buf[40];
    if (addr >= HIPIMS_NUM_REGS || g_flash[addr] == value) { return; }
    g_flash[addr] = value;
    snprintf(buf, sizeof buf, "st(%u,%ld)", (unsigned)addr, (long)value);
    journal(buf);
}

/* --- fake synchronisation layer ------------------------------------------ */
static enable_mode_t g_mode = ENABLE_OFF;
static bool g_ready = true;
static bool g_accept = true;
static bool g_settings_ok = true;
static uint32_t g_losses;
static uint32_t g_reboots;

void hipims_sync_select(enable_mode_t requested)
{
    char buf[24];
    snprintf(buf, sizeof buf, "sel(%d)", (int)requested);
    journal(buf);
    if (g_ready && requested == g_mode) { return; }
    g_mode = ENABLE_OFF;
    if (g_accept) { g_mode = requested; }
}

void hipims_sync_update(uint8_t addr)
{
    char buf[24];
    snprintf(buf, sizeof buf, "up(%u)", (unsigned)addr);
    journal(buf);
}

enable_mode_t hipims_sync_mode(void) { return g_mode; }
bool hipims_sync_ready(void) { return g_ready; }
bool hipims_sync_settings_ok(void) { return g_settings_ok; }
uint32_t hipims_sync_losses(void) { return g_losses; }
uint32_t hipims_sync_reboots(void) { return g_reboots; }
void hipims_sync_reset_fault(void) { journal("rst"); }
void hipims_sync_precommit_check(void) {} /* no-op; the real stop is covered in menu_sync_host */

/* --- fake fault flags and SPI counters ----------------------------------- */
static bool g_fault_a;
static bool g_fault_b;
static uint32_t g_tx_failures;

bool hipims_fault_a(void) { return g_fault_a; }
bool hipims_fault_b(void) { return g_fault_b; }
uint32_t hipims_spi_tx_failures(void) { return g_tx_failures; }
void hipims_spi_clear_failures(void)
{
    g_tx_failures = 0;
    journal("clr");
}

/* --- fake LCD ------------------------------------------------------------ */
static bool g_lcd_ok = true;
static bool g_lcd_recover = true;
static char g_lcd[2][LEN + 1] = { "                ", "                " };
static unsigned g_lcd_row;

bool lcd1602_frame_ok(void) { return g_lcd_ok; }
bool lcd1602_recover(void) { return g_lcd_recover; }

void lcd1602_set_cursor(uint8_t col, uint8_t row)
{
    (void)col;
    g_lcd_row = row ? 1u : 0u;
}

void lcd1602_print(const char *str)
{
    size_t n = strlen(str);
    if (n > LEN) { n = LEN; }
    memcpy(g_lcd[g_lcd_row], str, n);
    memset(g_lcd[g_lcd_row] + n, ' ', LEN - n);
    g_lcd[g_lcd_row][LEN] = '\0';
}

/* --- transcript ---------------------------------------------------------- */
#define TRACE_MAX 400
static char g_trace[TRACE_MAX][96];
static int g_trace_len;

static void record(const char *action)
{
    const char *j = g_journal[0] ? g_journal + 1 : "-";
    if (g_trace_len >= TRACE_MAX) {
        puts("transcript overflow");
        exit(2);
    }
    snprintf(g_trace[g_trace_len], sizeof g_trace[0], "%-12s|%s|%s|%s",
             action, g_lcd[0], g_lcd[1], j);
    g_trace_len++;
    g_journal[0] = '\0';
}

/* --- input steps --------------------------------------------------------- */
static void do_rot(int delta)
{
    char label[16];
    snprintf(label, sizeof label, "rot%+d", delta);
    hipims_menu_position((int8_t)delta);
    hipims_menu_glue_draw();
    record(label);
}

static void do_click(void)
{
    hipims_menu_enter();
    hipims_menu_glue_draw();
    record("click");
}

static void do_long(void)
{
    hipims_menu_back();
    hipims_menu_glue_draw();
    record("long");
}

static void do_draw(const char *label)
{
    hipims_menu_glue_draw();
    record(label);
}

static void do_tick(const char *label)
{
    hipims_menu_glue_tick();
    hipims_menu_glue_draw();
    record(label);
}

/* --- scenarios ----------------------------------------------------------- */
static void boot(void)
{
    memset(g_flash, 0, sizeof g_flash);
    g_flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    g_flash[HIPIMS_REG_LEGA_ENABLE] = 1; /* storage_init default */
    /* v2-era flash could still hold Enable=On; loading must ignore it. */
    g_flash[HIPIMS_REG_ENABLE] = ENABLE_ON;

    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ENABLE) == ENABLE_OFF);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_PERIOD) == HIPIMS_DEFAULT_PERIOD_CYCLES);
    hipims_menu_set_dirty();
    hipims_menu_glue_draw();
    record("boot");
}

static void walk_tree(void)
{
    do_rot(+1);                 /* Options */
    do_rot(+1);                 /* Errors */
    do_rot(+1);                 /* Enable: the top level is cyclic */
    do_rot(-1);                 /* Errors */
    do_rot(-1);                 /* Options */
    do_click();                 /* Period: the first item of Options */
    do_rot(-1);                 /* stays: the Options list is not cyclic */
    do_rot(+1);                 /* Leg A */
    do_click();                 /* Enable */
    do_rot(+1);                 /* Width */
    do_rot(+1);                 /* Enable: the submenu is cyclic */
    do_rot(-1);                 /* Width */
    do_long();                  /* back to Leg A */
    do_rot(+1);                 /* Leg B */
    do_click();                 /* Leg B Enable */
    do_rot(+1);                 /* Leg B Delay */
    do_rot(+1);                 /* Leg B Width */
    do_rot(+1);                 /* Leg B Enable: the submenu is cyclic */
    do_rot(-1);                 /* Leg B Width */
    do_long();                  /* Leg B */

    do_rot(+1);                 /* Channel 0 */
    for (int ch = 0; ch < 12; ++ch) {
        do_click();             /* Enable */
        do_rot(+1);             /* Delay */
        do_rot(+1);             /* Width */
        do_rot(+1);             /* Enable: cyclic */
        do_long();              /* Channel ch */
        if (ch < 11) {
            do_rot(+1);         /* Channel ch+1 */
        }
    }

    do_rot(+1);                 /* HP2 - Anode */
    do_click();                 /* Enable */
    do_rot(+1);                 /* Period */
    do_rot(+1);                 /* Delay */
    do_rot(+1);                 /* Duration */
    do_rot(+1);                 /* Deadtime */
    do_rot(+1);                 /* Enable: cyclic */
    do_rot(-1);                 /* Deadtime */
    do_long();                  /* HP2 - Anode */
    do_rot(+1);                 /* stays: last item of the Options list */
    do_rot(-1);                 /* Channel 11 */
    do_long();                  /* Options */
    do_long();                  /* stays: parent is the invisible root */
    do_rot(-1);                 /* Enable */
}

static void edit_period(void)
{
    do_rot(+1);                 /* Options */
    do_click();                 /* Period */
    do_click();                 /* edit */
    do_rot(+1);                 /* +50 cycles */
    do_click();                 /* step 500 */
    do_rot(+1);
    do_click();                 /* step 5000 */
    do_rot(+1);
    do_click();                 /* step 50000 */
    do_rot(+1);
    do_click();                 /* step wraps back to 50 */
    do_long();                  /* commit: st(2, 505550) up(2) */
    do_long();                  /* Options */
    do_long();                  /* stays at Options */
    do_rot(-1);                 /* Enable */
}

static void edit_legb_delay(void)
{
    do_rot(+1);                 /* Options */
    do_click();                 /* Period */
    do_rot(+1);                 /* Leg A */
    do_rot(+1);                 /* Leg B */
    do_click();                 /* Leg B Enable */
    do_rot(+1);                 /* Leg B Delay */
    do_click();                 /* edit */
    do_rot(-128);
    do_rot(-128);
    do_rot(-128);
    do_rot(-128);               /* clamps to -25000 */
    do_rot(-1);                 /* stays at the lower bound */
    do_long();                  /* commit: st(5, -25000) up(5) */
    do_long();                  /* Leg B */
    do_long();                  /* Options */
    do_rot(-1);                 /* Enable */
}

static void edit_enable(void)
{
    do_click();                 /* edit */
    do_rot(+1);                 /* On */
    do_rot(+1);                 /* Test */
    do_rot(+1);                 /* Off: cyclic */
    do_rot(-1);                 /* Test: cyclic back */
    do_rot(-1);                 /* On */
    do_rot(-1);                 /* Off */
    do_rot(-1);                 /* Test */
    do_rot(-5);                 /* stays: |delta| is larger than the list */
    do_rot(+2);                 /* Off */
    do_rot(+2);                 /* Test */
    do_click();                 /* click inside edit: Test -> Off */
    do_rot(+1);                 /* On */
    do_long();                  /* commit: sel(1) accepted, mode On */
    g_accept = false;
    do_click();                 /* edit */
    do_rot(+1);                 /* Test */
    do_long();                  /* sel(2) refused: falls back to Off */
    g_accept = true;
    do_click();                 /* edit */
    do_rot(+1);                 /* On */
    do_long();                  /* sel(1) -> On */
    do_click();                 /* edit */
    do_rot(-1);                 /* Off */
    do_long();                  /* sel(0) -> Off */
}

static void edit_channel_8(void)
{
    do_rot(+1);                 /* Options */
    do_click();                 /* Period */
    for (int i = 0; i < 11; ++i) {
        do_rot(+1);             /* Leg A, Leg B, Channel 0 .. 8 */
    }
    do_click();                 /* Channel 8 Enable (tag 36) */
    do_click();                 /* edit */
    do_rot(+1);                 /* On */
    do_long();                  /* commit: st(36, 1) up(36) */
    do_rot(+1);                 /* Channel 8 Delay (tag 37) */
    do_click();                 /* edit */
    do_rot(+1);                 /* +50 cycles */
    do_long();                  /* commit: st(37, 50) up(37) */
    do_long();                  /* Channel 8 */
    do_long();                  /* Options */
}

static void edit_deadtime(void)
{
    do_click();                 /* Period, entered from the Options screen */
    do_rot(+15);                /* walks the list: Leg A .. HP2 - Anode */
    do_click();                 /* Enable */
    do_rot(+1);                 /* Period */
    do_rot(+1);                 /* Delay */
    do_rot(+1);                 /* Duration */
    do_rot(+1);                 /* Deadtime */
    do_click();                 /* edit */
    do_rot(+127);               /* clamps to 100 -> 2000ns */
    do_rot(-128);               /* clamps to 0 */
    do_rot(+1);                 /* 1 -> 20ns */
    do_rot(-1);                 /* 0 */
    do_rot(-1);                 /* stays at the lower bound */
    do_long();                  /* commit: value unchanged, up(35) only */
    do_long();                  /* HP2 - Anode */
    do_long();                  /* Options */
    do_long();                  /* stays at Options */
    do_rot(-1);                 /* Enable */
}

static void errors_screen(void)
{
    do_rot(-1);                 /* Errors: the top level is cyclic */
    g_fault_a = true;
    do_tick("tick fltA");
    g_tx_failures = 1;
    do_tick("tick S!");
    g_ready = false;
    do_tick("tick ready0");
    g_reboots = 1234;
    do_tick("tick R1234");
    g_reboots = 1000001;
    do_tick("tick Rmax");
    do_click();                 /* enter edit */
    do_click();                 /* action: reset, link not ready -> no clr */
    g_ready = true;
    g_fault_a = false;
    do_tick("tick ok");
    do_click();                 /* action: reset and clear SPI failures */
    do_long();                  /* leave edit */
    do_rot(+1);                 /* Enable: cyclic */
}

static void tick_during_edit(void)
{
    do_click();                 /* edit */
    do_rot(+1);                 /* On, not confirmed yet */
    g_mode = ENABLE_OFF;
    g_losses = 1;
    g_ready = false;
    do_tick("tick lost");       /* mode mirror overwrites the pending On */
    do_long();                  /* commit sends Off, never a hidden On */
    g_ready = true;
}

static void lcd_recovery(void)
{
    g_lcd_ok = false;
    g_lcd_recover = false;
    do_draw("lcd lost");        /* nothing is printed, rows keep old text */
    g_lcd_ok = false;
    g_lcd_recover = true;
    do_rot(+1);                 /* glue recovers the panel, then redraws */
    g_lcd_ok = true;
    do_rot(-1);                 /* Enable */
}

/* --- item table: register addresses, ranges, steps and choices ----------- */
typedef struct {
    unsigned id;
    const char *title;
    char kind;              /* b branch, c choices, t time, d deadtime, a action */
    int tag;                /* -1 when the item is not register-backed */
    int32_t min, max, step;
    const int32_t *factors;
    unsigned nfactors;
    const char *const *choices;
    unsigned nchoices;
} item_row_t;

static char g_items[80][128];
static int g_items_len;

static void item_text(char *out, size_t size, const item_row_t *row)
{
    int n = snprintf(out, size, "%2u %c %-15.15s", row->id, row->kind, row->title);
    if (row->kind == 'c') {
        n += snprintf(out + n, size - (size_t)n, " choice");
        for (unsigned i = 0; i < row->nchoices; ++i) {
            n += snprintf(out + n, size - (size_t)n, " %s", row->choices[i]);
        }
    } else if (row->kind == 't') {
        n += snprintf(out + n, size - (size_t)n, " %ld..%ld factor",
                      (long)row->min, (long)row->max);
        for (unsigned i = 0; i < row->nfactors; ++i) {
            n += snprintf(out + n, size - (size_t)n, " %ld", (long)row->factors[i]);
        }
    } else if (row->kind == 'd') {
        n += snprintf(out + n, size - (size_t)n, " %ld..%ld step %ld",
                      (long)row->min, (long)row->max, (long)row->step);
    } else if (row->kind == 'a') {
        n += snprintf(out + n, size - (size_t)n, " action");
    } else {
        n += snprintf(out + n, size - (size_t)n, " branch");
    }
    if (row->tag >= 0) {
        snprintf(out + n, size - (size_t)n, " tag %d", row->tag);
    }
}

static void collect_items(void)
{
    for (unsigned id = 0; id < hipims_menu_item_count(); ++id) {
        hipims_menu_info_t info;
        item_row_t row = {0};
        if (!hipims_menu_item_info((uint8_t)id, &info)) { continue; }
        row.id = id;
        row.title = info.title;
        row.tag = info.tag == HIPIMS_MENU_NO_TAG ? -1 : (int)info.tag;
        row.min = info.min;
        row.max = info.max;
        row.step = info.step;
        row.factors = info.factors;
        row.nfactors = info.factor_count;
        row.choices = info.choices;
        row.nchoices = info.choice_count;
        if (info.kind == HIPIMS_MENU_BRANCH) { row.kind = 'b'; }
        else if (info.kind == HIPIMS_MENU_CHOICE) { row.kind = 'c'; }
        else if (info.kind == HIPIMS_MENU_TIME) { row.kind = 't'; }
        else if (info.kind == HIPIMS_MENU_DEADTIME) { row.kind = 'd'; }
        else if (info.kind == HIPIMS_MENU_ACTION) { row.kind = 'a'; }
        else { row.kind = '?'; }
        item_text(g_items[g_items_len], sizeof g_items[0], &row);
        g_items_len++;
    }
}

/* Boundary checks migrated from the old host checks (lcd-menu-nav,
 * menucraft-review): list edges, cyclic submenus and extreme encoder steps.
 * No transcript lines — these are plain assertions. */
static void edge_cases(void)
{
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);

    hipims_menu_position(0);            /* zero delta is a no-op */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);

    hipims_menu_position(+1);           /* Options: top level is cyclic */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_OPTIONS);
    hipims_menu_position(+127);         /* 127 % 3: back to Errors */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS);
    hipims_menu_position(-128);         /* -128 % 3: net +1 -> Enable */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);

    hipims_menu_position(+1);           /* Options */
    hipims_menu_enter();                /* Period: first Options item */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_PERIOD);
    hipims_menu_position(-1);           /* Options list is not cyclic */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_PERIOD);
    hipims_menu_position(+127);         /* stops at the last Options item */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ANODE);
    hipims_menu_position(+1);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ANODE);
    hipims_menu_position(-128);         /* back edge stops at Period */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_PERIOD);
    hipims_menu_position(-1);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_PERIOD);

    hipims_menu_position(+3);           /* Leg A, Leg B, Channel 0 */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH0);
    hipims_menu_enter();                /* Channel 0 Enable */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH0_ENABLE);
    hipims_menu_position(INT8_MIN);     /* cyclic submenu: 128 % 3 == 2 */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH0_DELAY);
    hipims_menu_position(INT8_MAX);     /* 127 % 3 == 1 */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH0_WIDTH);
    hipims_menu_position(+1);           /* wraps back to Enable */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH0_ENABLE);

    /* Back from a branch child returns to the branch; at Options it stays. */
    hipims_menu_back();
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH0);
    hipims_menu_back();
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_OPTIONS);
    hipims_menu_back();
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_OPTIONS);

    /* Top level cycles both ways. */
    hipims_menu_position(-1);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);
    hipims_menu_position(-1);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS);
    hipims_menu_position(-1);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_OPTIONS);
    hipims_menu_position(+1);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS);
}

static uint8_t item_by_tag(uint8_t tag)
{
    for (unsigned i = 0; i < hipims_menu_item_count(); ++i) {
        hipims_menu_info_t info;
        if (hipims_menu_item_info((uint8_t)i, &info) && info.tag == tag) {
            return (uint8_t)i;
        }
    }
    return HIPIMS_MENU_NO_ITEM;
}

/* Out-of-range values for the binary enables (old flash, corruption) must
 * read as Off and never become On; only exactly 1 is On. */
static void invalid_enable_values(void)
{
    static const int32_t values[] = { 0, 1, 2, -1, INT32_MIN, INT32_MAX };
    uint8_t tags[15];
    unsigned n = 0;
    tags[n++] = HIPIMS_REG_LEGA_ENABLE;
    tags[n++] = HIPIMS_REG_LEGB_ENABLE;
    for (unsigned ch = 0; ch < HIPIMS_NUM_PROBE_CH; ++ch) {
        tags[n++] = (uint8_t)HIPIMS_REG_CH_ENABLE(ch);
    }
    tags[n++] = HIPIMS_REG_ANODE_ENABLE;

    for (unsigned t = 0; t < n; ++t) {
        uint8_t item = item_by_tag(tags[t]);
        assert(item != HIPIMS_MENU_NO_ITEM);
        for (unsigned v = 0; v < sizeof values / sizeof values[0]; ++v) {
            memset(g_flash, 0, sizeof g_flash);
            g_flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
            g_flash[tags[t]] = values[v];
            hipims_menu_init();
            hipims_menu_glue_load_from_storage();
            assert(hipims_menu_get_value(item) == (values[v] == 1 ? 1 : 0));
            assert(hipims_menu_get_value(item_by_tag(HIPIMS_REG_ENABLE)) == ENABLE_OFF);
        }
    }
}

/* Goes from Enable to HP2 - Anode -> Enable through the same UI paths. */
static void goto_anode_enable(void)
{
    hipims_menu_position(+1);   /* Options */
    hipims_menu_enter();        /* Period */
    hipims_menu_position(+15);  /* Leg A .. HP2 - Anode */
    hipims_menu_enter();        /* Enable */
}

/* Review reproduction: flash Anode enable = 2, load, open the item, confirm
 * without rotating: the display is Off and the commit writes 0 (st + up). */
static void invalid_anode_enable_flow(void)
{
    memset(g_flash, 0, sizeof g_flash);
    g_flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    g_flash[HIPIMS_REG_ANODE_ENABLE] = 2;
    g_journal[0] = '\0';
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_menu_set_dirty();
    hipims_menu_glue_draw();
    goto_anode_enable();
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ANODE_ENABLE);
    hipims_menu_set_dirty();
    hipims_menu_glue_draw();
    assert(strncmp(g_lcd[1], "Off", 3) == 0);
    hipims_menu_enter();        /* edit */
    hipims_menu_back();         /* confirm without rotation */
    assert(g_flash[HIPIMS_REG_ANODE_ENABLE] == 0);
    assert(strcmp(g_journal, " st(31,0) up(31)") == 0);
    hipims_menu_set_dirty();
    hipims_menu_glue_draw();
    assert(strncmp(g_lcd[1], "Off", 3) == 0);
}

/* Goes from Enable to HP2 - Anode -> Delay. */
static void goto_anode_delay(void)
{
    hipims_menu_position(+1);   /* Options */
    hipims_menu_enter();        /* Period */
    hipims_menu_position(+15);  /* HP2 - Anode */
    hipims_menu_enter();        /* Enable */
    hipims_menu_position(+1);   /* Period */
    hipims_menu_position(+1);   /* Delay */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ANODE_DELAY);
}

static void init_delay_flash(int32_t value)
{
    memset(g_flash, 0, sizeof g_flash);
    g_flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    g_flash[HIPIMS_REG_ANODE_DELAY] = value;
    g_journal[0] = '\0';
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
}

/* One non-zero rotation from an old stored value, then commit. The result
 * must be clamped on both sides whatever the direction of rotation. */
static void delay_rotate_case(int32_t stored, int8_t delta, int32_t expected)
{
    uint8_t item = item_by_tag(HIPIMS_REG_ANODE_DELAY);
    assert(item != HIPIMS_MENU_NO_ITEM);
    init_delay_flash(stored);
    assert(hipims_menu_get_value(item) == stored);
    goto_anode_delay();
    hipims_menu_enter();
    hipims_menu_position(delta);
    assert(hipims_menu_get_value(item) == expected);
    hipims_menu_back();
    assert(g_flash[HIPIMS_REG_ANODE_DELAY] == expected);
    if (expected != stored) {
        char journal[48];
        snprintf(journal, sizeof journal, " st(33,%ld) up(33)", (long)expected);
        assert(strcmp(g_journal, journal) == 0);
    } else {
        assert(strcmp(g_journal, " up(33)") == 0);
    }
}

/* Old values outside the delay range are kept as stored on load and shown;
 * any non-zero step clamps the result to [min, max] on both sides. */
static void invalid_delay_edit_flow(void)
{
    static const int32_t old_high[] = { 8380000, 8413607, INT32_MAX };
    static const int32_t old_low[] = { -26000, INT32_MIN };
    uint8_t item = item_by_tag(HIPIMS_REG_ANODE_DELAY);
    assert(item != HIPIMS_MENU_NO_ITEM);

    for (unsigned i = 0; i < sizeof old_high / sizeof old_high[0]; ++i) {
        delay_rotate_case(old_high[i], -1, HIPIMS_TIME_DELAY_MAX);
        delay_rotate_case(old_high[i], +1, HIPIMS_TIME_DELAY_MAX);
    }
    for (unsigned i = 0; i < sizeof old_low / sizeof old_low[0]; ++i) {
        delay_rotate_case(old_low[i], +1, HIPIMS_TIME_DELAY_MIN);
        delay_rotate_case(old_low[i], -1, HIPIMS_TIME_DELAY_MIN);
    }
    /* Within one step of the bound the sum itself is valid and is kept. */
    delay_rotate_case(8363608, -1, 8363608 - 50);
    delay_rotate_case(8363608, +1, HIPIMS_TIME_DELAY_MAX);
    delay_rotate_case(-25001, +1, -25001 + 50);
    delay_rotate_case(-25001, -1, HIPIMS_TIME_DELAY_MIN);

    /* Opening, a zero step and leaving without rotation must not touch flash. */
    init_delay_flash(8380000);
    goto_anode_delay();
    hipims_menu_enter();
    hipims_menu_position(0);
    hipims_menu_back();
    assert(g_flash[HIPIMS_REG_ANODE_DELAY] == 8380000);
    assert(hipims_menu_get_value(item) == 8380000);
    assert(strcmp(g_journal, " up(33)") == 0);

    init_delay_flash(INT32_MIN);
    goto_anode_delay();
    hipims_menu_enter();
    hipims_menu_position(0);
    hipims_menu_back();
    assert(g_flash[HIPIMS_REG_ANODE_DELAY] == INT32_MIN);
    assert(hipims_menu_get_value(item) == INT32_MIN);
    assert(strcmp(g_journal, " up(33)") == 0);

    /* At the upper bound further rotation stays inside the limits. */
    init_delay_flash(HIPIMS_TIME_DELAY_MAX);
    goto_anode_delay();
    hipims_menu_enter();
    hipims_menu_position(+127);
    assert(hipims_menu_get_value(item) == HIPIMS_TIME_DELAY_MAX);
    hipims_menu_position(-128);
    assert(hipims_menu_get_value(item) == HIPIMS_TIME_DELAY_MAX - 128 * 50);
    hipims_menu_back();
}

static void check_delay_lcd(int32_t stored, const char *expected)
{
    init_delay_flash(stored);
    goto_anode_delay();
    hipims_menu_set_dirty();
    hipims_menu_glue_draw();
    assert(strcmp(g_lcd[1], expected) == 0);
}

/* Broken signed delays on the LCD: exact magnitude without signed overflow,
 * explicit overflow token for values that do not fit, normal format kept for
 * values that fit (including corrupt but displayable magnitudes). */
static void broken_delay_display(void)
{
    check_delay_lcd(HIPIMS_TIME_DELAY_MAX, "167272.140us 1u>");
    check_delay_lcd(8380000, "167600.000us 1u>");
    check_delay_lcd(INT32_MAX, "!OVER          >");
    check_delay_lcd(1073741824, "!OVER          >");
    check_delay_lcd(INT32_MIN, "-!OVER         >");
}

/* Errors row: D! marks unrepresentable delays; with S! present it is written
 * as S!D! so A:FLT B:FLT S!D! fits exactly 16 characters. */
static void errors_delay_flag(void)
{
    g_settings_ok = true;
    g_ready = true;
    g_tx_failures = 0;
    g_fault_a = false;
    g_fault_b = false;
    memset(g_flash, 0, sizeof g_flash);
    g_flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    g_journal[0] = '\0';
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_menu_position(-1);   /* Errors: previous top-level item */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS);
    hipims_menu_set_dirty();
    hipims_menu_glue_draw();

    g_settings_ok = false;
    hipims_menu_glue_tick();
    hipims_menu_glue_draw();
    assert(strcmp(g_lcd[1], "A:OK B:OK D!    ") == 0);

    g_fault_a = true;
    g_fault_b = true;
    g_tx_failures = 1;
    hipims_menu_glue_tick();
    hipims_menu_glue_draw();
    assert(strcmp(g_lcd[1], "A:FLT B:FLT S!D!") == 0);

    /* Fixing the last bad delay clears D! (S! is also gone here). */
    g_settings_ok = true;
    g_fault_a = false;
    g_fault_b = false;
    g_tx_failures = 0;
    hipims_menu_glue_tick();
    hipims_menu_glue_draw();
    assert(strcmp(g_lcd[1], "A:OK B:OK       ") == 0);
}

/* --- golden comparison --------------------------------------------------- */
static char *read_line(FILE *fh, char *buf, size_t size)
{
    size_t n = 0;
    int c;
    while ((c = fgetc(fh)) != EOF && c != '\n') {
        if (n + 1 < size) { buf[n++] = (char)c; }
    }
    if (c == EOF && n == 0) { return NULL; }
    buf[n] = '\0';
    return buf;
}

static int compare_lines(const char *what, char *const *lines, int count, const char *path)
{
    FILE *fh = fopen(path, "r");
    char line[128];
    int i = 0;
    if (fh == NULL) {
        fprintf(stderr, "cannot open %s\n", path);
        return 2;
    }
    while (read_line(fh, line, sizeof line) != NULL) {
        if (i >= count) {
            fprintf(stderr, "%s: golden has more lines: %s\n", what, line);
            fclose(fh);
            return 1;
        }
        if (strcmp(line, lines[i]) != 0) {
            fprintf(stderr, "%s: line %d differs:\n  golden: [%s]\n  actual: [%s]\n",
                    what, i + 1, line, lines[i]);
            fclose(fh);
            return 1;
        }
        i++;
    }
    fclose(fh);
    if (i != count) {
        fprintf(stderr, "%s: golden has %d lines, actual has %d\n", what, i, count);
        return 1;
    }
    printf("PASS: %s matches %s (%d lines)\n", what, path, i);
    return 0;
}

int main(int argc, char **argv)
{
    char *ptrs[TRACE_MAX];

    if (argc > 1 && strcmp(argv[1], "--fields") == 0) {
        collect_items();
        for (int i = 0; i < g_items_len; ++i) { ptrs[i] = g_items[i]; }
        if (argc > 2) {
            return compare_lines("menu item table", ptrs, g_items_len, argv[2]);
        }
        for (int i = 0; i < g_items_len; ++i) { puts(g_items[i]); }
        return 0;
    }

    boot();
    walk_tree();
    edit_period();
    edit_legb_delay();
    edit_enable();
    edit_channel_8();
    edit_deadtime();
    errors_screen();
    tick_during_edit();
    lcd_recovery();
    edge_cases();
    invalid_enable_values();
    invalid_anode_enable_flow();
    invalid_delay_edit_flow();
    broken_delay_display();
    errors_delay_flag();

    for (int i = 0; i < g_trace_len; ++i) { ptrs[i] = g_trace[i]; }
    if (argc > 1 && strcmp(argv[1], "--print") == 0) {
        for (int i = 0; i < g_trace_len; ++i) { puts(g_trace[i]); }
        return 0;
    }
    if (argc < 2) {
        fprintf(stderr, "usage: %s <menu_host.golden> | --print | --fields [menu_host.fields]\n", argv[0]);
        return 2;
    }
    return compare_lines("menu transcript", ptrs, g_trace_len, argv[1]);
}
