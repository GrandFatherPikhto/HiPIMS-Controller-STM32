/* Integration host test: the real menu (hipims_menu.c), its glue
 * (hipims_menu_glue.c) and the real synchronisation state machine
 * (hipims_sync.c) with stubbed flash, SPI, LCD and fault inputs.
 *
 * Covers the edge where the menu, flash and sync meet: D! appears and clears
 * on the Errors screen, On is refused while one or two stored delays are
 * unrepresentable, fixing the last delay leaves the state machine in Off and
 * requires a manual On, and the Errors reset stops a corrupted cache instead
 * of sending a new ENABLE=1 front.
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "hipims_fault.h"
#include "hipims_lcd1602.h"
#include "hipims_menu.h"
#include "hipims_menu_glue.h"
#include "hipims_spi.h"
#include "hipims_storage.h"
#include "hipims_sync.h"

#define LEN 16

static int32_t flash[HIPIMS_NUM_REGS];
static unsigned storage_changes; /* real data changes, not repeated writes */

static const uint8_t k_delay_addrs[] = {
    HIPIMS_REG_LEGB_DELAY,
    HIPIMS_REG_CH_DELAY(0), HIPIMS_REG_CH_DELAY(1), HIPIMS_REG_CH_DELAY(2),
    HIPIMS_REG_CH_DELAY(3), HIPIMS_REG_CH_DELAY(4), HIPIMS_REG_CH_DELAY(5),
    HIPIMS_REG_CH_DELAY(6), HIPIMS_REG_CH_DELAY(7), HIPIMS_REG_CH_DELAY(8),
    HIPIMS_REG_CH_DELAY(9), HIPIMS_REG_CH_DELAY(10), HIPIMS_REG_CH_DELAY(11),
    HIPIMS_REG_ANODE_DELAY,
};

static bool is_delay_addr(uint8_t addr)
{
    for (unsigned i = 0; i < sizeof k_delay_addrs / sizeof k_delay_addrs[0]; ++i)
        if (k_delay_addrs[i] == addr) return true;
    return false;
}

/* What hipims_sync.c uploads: a temporary 0 instead of an invalid delay. */
static int32_t expected_upload(uint8_t addr)
{
    int32_t value = flash[addr];
    if (is_delay_addr(addr) &&
        (value < HIPIMS_TIME_DELAY_MIN || value > HIPIMS_TIME_DELAY_MAX)) return 0;
    return value;
}

/* --- stubbed flash ------------------------------------------------------- */
int32_t storage_get(uint16_t addr)
{
    return addr < HIPIMS_NUM_REGS ? flash[addr] : 0;
}

void storage_set(uint16_t addr, int32_t value)
{
    if (addr < HIPIMS_NUM_REGS && flash[addr] != value)
    {
        flash[addr] = value;
        ++storage_changes;
    }
}

/* --- stubbed FPGA SPI state machine -------------------------------------- */
static uint8_t spi_state, spi_status;
static bool spi_fresh = true, spi_uploading, spi_old46;
static uint8_t spi_next;
static unsigned spi_starts;

static void spi_reset(void)
{
    spi_state = 0;
    spi_status = 0;
    spi_fresh = true;
    spi_uploading = false;
    spi_old46 = false;
    spi_next = 0;
    spi_starts = 0;
}

bool hipims_spi_write_reg(uint8_t addr, int32_t value)
{
    spi_status = (uint8_t)(spi_state | HIPIMS_STATUS_ACK);
    if (addr == HIPIMS_REG_BOOT_INFO)
        spi_status = spi_fresh ? HIPIMS_BOOT_FRESH : HIPIMS_BOOT_SEEN;
    else if (addr == HIPIMS_REG_BEGIN_CONFIG)
    {
        assert(value == HIPIMS_BEGIN_CONFIG_KEY);
        spi_state = 0;
        spi_fresh = false;
        spi_uploading = true;
        spi_next = 2;
    }
    else if (addr == HIPIMS_REG_STATUS)
    {
        /* status byte is already in spi_status */
    }
    else if (addr == HIPIMS_REG_ENABLE)
    {
        if (value == 0) spi_state &= (uint8_t)~HIPIMS_STATUS_RUN_ACTIVE;
        else
        {
            assert(spi_state & HIPIMS_STATUS_CONFIG_VALID);
            assert(value == ((spi_state & HIPIMS_STATUS_TEST_ACTIVE) ? HIPIMS_TEST_COMMAND : 1));
            ++spi_starts;
            spi_state |= HIPIMS_STATUS_RUN_ACTIVE;
        }
    }
    else if (addr == HIPIMS_REG_TEST)
    {
        assert(spi_state == HIPIMS_STATUS_CONFIG_VALID);
        if (value == HIPIMS_TEST_COMMAND) spi_state |= HIPIMS_STATUS_TEST_ACTIVE;
    }
    else if (spi_uploading)
    {
        assert(addr == spi_next && value == expected_upload(addr));
        if (++spi_next == HIPIMS_NUM_REGS ||
            (spi_old46 && spi_next == HIPIMS_REG_LEGA_ENABLE))
        {
            spi_uploading = false;
            spi_state = HIPIMS_STATUS_CONFIG_VALID;
        }
    }
    return true;
}

uint8_t hipims_spi_last_status(void) { return spi_status; }
uint32_t hipims_spi_tx_failures(void) { return 0; }
void hipims_spi_clear_failures(void) {}

/* --- stubbed fault inputs ------------------------------------------------- */
bool hipims_fault_a(void) { return false; }
bool hipims_fault_b(void) { return false; }

/* --- stubbed LCD ---------------------------------------------------------- */
static char lcd[2][LEN + 1];
static unsigned lcd_row;

bool lcd1602_frame_ok(void) { return true; }
bool lcd1602_recover(void) { return true; }

void lcd1602_set_cursor(uint8_t col, uint8_t row)
{
    (void)col;
    lcd_row = row ? 1u : 0u;
}

void lcd1602_print(const char *str)
{
    size_t n = strlen(str);
    if (n > LEN) n = LEN;
    memcpy(lcd[lcd_row], str, n);
    memset(lcd[lcd_row] + n, ' ', LEN - n);
    lcd[lcd_row][LEN] = '\0';
}

static void redraw(void)
{
    hipims_menu_set_dirty();
    hipims_menu_glue_draw();
}

/* Navigation helpers: the test walks the real menu tree, so every path is
 * asserted at its destination. */

/* From Enable to HP2 - Anode -> Delay. */
static void enable_to_anode_delay(void)
{
    hipims_menu_position(+1);   /* Options */
    hipims_menu_enter();        /* Period */
    hipims_menu_position(+15);  /* HP2 - Anode */
    hipims_menu_enter();        /* Enable */
    hipims_menu_position(+1);   /* Period */
    hipims_menu_position(+1);   /* Delay */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ANODE_DELAY);
}

/* From Enable to Channel 0 -> Delay. */
static void enable_to_ch0_delay(void)
{
    hipims_menu_position(+1);   /* Options */
    hipims_menu_enter();        /* Period */
    hipims_menu_position(+3);   /* Leg A, Leg B, Channel 0 */
    hipims_menu_enter();        /* Enable */
    hipims_menu_position(+1);   /* Delay */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH0_DELAY);
}

/* From Anode Delay in navigation to Channel 0 -> Delay. */
static void anode_delay_to_ch0_delay(void)
{
    hipims_menu_back();         /* HP2 - Anode */
    hipims_menu_back();         /* Options */
    hipims_menu_enter();        /* Period */
    hipims_menu_position(+3);   /* Leg A, Leg B, Channel 0 */
    hipims_menu_enter();        /* Enable */
    hipims_menu_position(+1);   /* Delay */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH0_DELAY);
}

/* From Channel 0 Delay in navigation to HP2 - Anode -> Delay. */
static void ch0_delay_to_anode_delay(void)
{
    hipims_menu_back();         /* Channel 0 */
    hipims_menu_back();         /* Options */
    hipims_menu_enter();        /* Period */
    hipims_menu_position(+15);  /* HP2 - Anode */
    hipims_menu_enter();        /* Enable */
    hipims_menu_position(+1);   /* Period */
    hipims_menu_position(+1);   /* Delay */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ANODE_DELAY);
}

/* From a delay leaf in navigation to the Errors screen. */
static void delay_to_errors(void)
{
    hipims_menu_back();         /* branch */
    hipims_menu_back();         /* Options */
    hipims_menu_position(+1);   /* Errors */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS);
}

/* Continues after the reset-fault scenario: D! is set and storage Anode
 * Delay is 8 380 000. A stale RAM copy is forced here to exercise the
 * direct-navigation refresh. */
static void cache_divergence_flow(void)
{
    unsigned changes;

    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);
    assert(!hipims_sync_settings_ok() && hipims_sync_mode() == ENABLE_OFF);
    assert(spi_starts == 1);
    assert(flash[HIPIMS_REG_ANODE_DELAY] == 8380000);
    hipims_menu_set_value(HIPIMS_MENU_ITEM_ANODE_DELAY, HIPIMS_TIME_DELAY_MAX);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == HIPIMS_TIME_DELAY_MAX);

    /* Direct navigation shows the stored delay, not the stale cache. */
    enable_to_anode_delay();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == 8380000);
    assert(strcmp(lcd[1], "167600.000us 1u>") == 0);

    /* View and confirm without rotation must not write the stale value. */
    changes = storage_changes;
    hipims_menu_enter();
    redraw();
    assert(strcmp(lcd[1], "167600.000us 1u*") == 0);
    hipims_menu_position(0);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_ANODE_DELAY] == 8380000);
    assert(storage_changes == changes);
    assert(!hipims_sync_settings_ok() && hipims_sync_mode() == ENABLE_OFF && spi_starts == 1);

    /* A second corrupted delay while D! is already set. */
    flash[HIPIMS_REG_CH_DELAY(0)] = 8413607;
    hipims_sync_poll();
    assert(!hipims_sync_settings_ok() && hipims_sync_mode() == ENABLE_OFF && spi_starts == 1);
    assert(storage_changes == changes);

    anode_delay_to_ch0_delay();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == 8413607);
    assert(strcmp(lcd[1], "168272.140us 1u>") == 0);

    changes = storage_changes;
    hipims_menu_enter();
    hipims_menu_position(0);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_CH_DELAY(0)] == 8413607);
    assert(storage_changes == changes);
    assert(!hipims_sync_settings_ok() && hipims_sync_mode() == ENABLE_OFF && spi_starts == 1);

    /* Fix CH0 by rotation: D! stays while the anode delay is still bad. */
    hipims_menu_enter();
    hipims_menu_position(+1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == HIPIMS_TIME_DELAY_MAX);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_CH_DELAY(0)] == HIPIMS_TIME_DELAY_MAX);
    assert(storage_changes == changes + 1);
    assert(!hipims_sync_settings_ok() && hipims_sync_mode() == ENABLE_OFF && spi_starts == 1);

    /* Fix the anode delay last: D! clears and the state machine stays Off. */
    ch0_delay_to_anode_delay();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == 8380000);
    assert(strcmp(lcd[1], "167600.000us 1u>") == 0);
    changes = storage_changes;
    hipims_menu_enter();
    hipims_menu_position(+1);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_ANODE_DELAY] == HIPIMS_TIME_DELAY_MAX);
    assert(storage_changes == changes + 1);
    assert(hipims_sync_settings_ok());
    assert(hipims_sync_mode() == ENABLE_OFF && spi_starts == 1);
    delay_to_errors();
    hipims_menu_glue_tick();
    redraw();
    assert(strcmp(lcd[0], "Errors R0       ") == 0);
    assert(strcmp(lcd[1], "A:OK B:OK       ") == 0);

    /* Manual On still works after the last fix. */
    hipims_menu_position(+1);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);
    hipims_menu_enter();
    hipims_menu_position(+1);
    hipims_menu_back();
    assert(hipims_sync_mode() == ENABLE_ON && spi_starts == 2);
    hipims_menu_glue_tick();
    redraw();
    assert(strncmp(lcd[1], "On", 2) == 0);

    /* Already-open screen: corrupt the anode delay while its Delay screen is
     * displayed; the poll detects D! and the open screen refreshes. */
    enable_to_anode_delay();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == HIPIMS_TIME_DELAY_MAX);
    assert(strcmp(lcd[1], "167272.140us 1u>") == 0);
    assert(hipims_sync_mode() == ENABLE_ON && spi_starts == 2);
    flash[HIPIMS_REG_ANODE_DELAY] = 8380000;
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && spi_starts == 2);
    assert(!hipims_sync_settings_ok());
    hipims_menu_glue_tick();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == 8380000);
    assert(strcmp(lcd[1], "167600.000us 1u>") == 0);

    /* An untouched edit draft follows storage when the error appears.
     * Cycling the TIME step factor alone does not count as a value change. */
    anode_delay_to_ch0_delay();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == HIPIMS_TIME_DELAY_MAX);
    hipims_menu_enter();
    assert(!hipims_menu_edit_changed(HIPIMS_MENU_ITEM_CH0_DELAY));
    for (int i = 0; i < 4; ++i)
    {
        hipims_menu_enter();
        assert(!hipims_menu_edit_changed(HIPIMS_MENU_ITEM_CH0_DELAY));
        assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == HIPIMS_TIME_DELAY_MAX);
    }
    flash[HIPIMS_REG_CH_DELAY(0)] = 8413607;
    hipims_sync_poll();
    changes = storage_changes;
    hipims_menu_glue_tick();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == 8413607);
    assert(!hipims_menu_edit_changed(HIPIMS_MENU_ITEM_CH0_DELAY));
    assert(strcmp(lcd[1], "168272.140us 1u*") == 0);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_CH_DELAY(0)] == 8413607);
    assert(storage_changes == changes);
    assert(!hipims_sync_settings_ok() && hipims_sync_mode() == ENABLE_OFF && spi_starts == 2);

    /* Corruption right before the first rotation, before any draw/tick:
     * editing must start from storage_get, not from the stale Ram copy. */
    hipims_menu_enter();
    flash[HIPIMS_REG_CH_DELAY(0)] = HIPIMS_TIME_DELAY_MAX;
    changes = storage_changes;
    hipims_menu_position(-1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == HIPIMS_TIME_DELAY_MAX - 50);
    assert(hipims_menu_edit_changed(HIPIMS_MENU_ITEM_CH0_DELAY));
    redraw();
    assert(strcmp(lcd[1], "167271.140us 1u*") == 0);
    hipims_menu_position(+1);   /* back to the starting value */
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == HIPIMS_TIME_DELAY_MAX);
    assert(hipims_menu_edit_changed(HIPIMS_MENU_ITEM_CH0_DELAY));
    hipims_menu_position(-1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == HIPIMS_TIME_DELAY_MAX - 50);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_CH_DELAY(0)] == HIPIMS_TIME_DELAY_MAX - 50);
    assert(storage_changes == changes + 1);
    assert(!hipims_sync_settings_ok() && hipims_sync_mode() == ENABLE_OFF && spi_starts == 2);

    /* A changed draft is preserved across a storage divergence and poll. */
    hipims_menu_enter();
    hipims_menu_position(-1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == HIPIMS_TIME_DELAY_MAX - 100);
    assert(hipims_menu_edit_changed(HIPIMS_MENU_ITEM_CH0_DELAY));
    flash[HIPIMS_REG_CH_DELAY(0)] = 8413607;
    hipims_sync_poll();
    changes = storage_changes;
    hipims_menu_glue_tick();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == HIPIMS_TIME_DELAY_MAX - 100);
    assert(strcmp(lcd[1], "167270.140us 1u*") == 0);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_CH_DELAY(0)] == HIPIMS_TIME_DELAY_MAX - 100);
    assert(storage_changes == changes + 1);
    assert(!hipims_sync_settings_ok() && hipims_sync_mode() == ENABLE_OFF && spi_starts == 2);

    /* Confirm without any refresh in between: the commit guard realigns the
     * cache instead of writing the stale draft over storage. */
    flash[HIPIMS_REG_CH_DELAY(0)] = HIPIMS_TIME_DELAY_MAX;
    hipims_menu_enter();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == HIPIMS_TIME_DELAY_MAX);
    flash[HIPIMS_REG_CH_DELAY(0)] = 8413607;
    changes = storage_changes;
    hipims_menu_back();
    assert(flash[HIPIMS_REG_CH_DELAY(0)] == 8413607);
    assert(storage_changes == changes);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == 8413607);
    assert(!hipims_sync_settings_ok() && hipims_sync_mode() == ENABLE_OFF && spi_starts == 2);
}

/* A delay corrupted behind an open edit draft, committed before the periodic
 * FPGA poll. The menu must validate the OLD stored settings before replacing
 * them, so an active On/Test still stops instead of being masked by the fix. */
static void delay_before_confirm_case(enable_mode_t target, bool poll_first)
{
    memset(flash, 0, sizeof flash);
    flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    flash[HIPIMS_REG_ANODE_DELAY] = 200;
    spi_reset();
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_sync_init();
    hipims_sync_select(target);
    assert(hipims_sync_mode() == target && spi_starts == 1);
    assert((hipims_spi_last_status() & 0xE0) == (target == ENABLE_ON ? 0xA0 : 0xE0));

    enable_to_anode_delay();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == 200);
    hipims_menu_enter();
    hipims_menu_position(+1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == 250);

    unsigned changes = storage_changes;
    flash[HIPIMS_REG_ANODE_DELAY] = 8380000; /* corrupt the stored delay */

    if (poll_first)
    {
        hipims_sync_poll();
        assert(hipims_sync_mode() == ENABLE_OFF && hipims_sync_ready());
        assert((hipims_spi_last_status() & 0xE0) == 0x20);
    }
    else
    {
        hipims_menu_glue_draw();
        hipims_menu_glue_tick();
    }

    hipims_menu_back(); /* confirm the 250 draft */
    assert(flash[HIPIMS_REG_ANODE_DELAY] == 250);
    assert(storage_changes == changes + 1);
    assert(spi_starts == 1);
    assert(hipims_sync_mode() == ENABLE_OFF);

    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && hipims_sync_ready());
    assert((hipims_spi_last_status() & 0xE0) == 0x20);
    assert(spi_starts == 1);
    assert(hipims_sync_settings_ok());
}

/* Editing a valid delay while On must not stop the healthy session. */
static void delay_before_confirm_healthy(void)
{
    memset(flash, 0, sizeof flash);
    flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    flash[HIPIMS_REG_ANODE_DELAY] = 200;
    spi_reset();
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_sync_init();
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_ON && spi_starts == 1);

    enable_to_anode_delay();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == 200);
    hipims_menu_enter();
    hipims_menu_position(+1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == 250);

    unsigned changes = storage_changes;
    hipims_menu_back();
    assert(flash[HIPIMS_REG_ANODE_DELAY] == 250);
    assert(storage_changes == changes + 1);
    assert(hipims_sync_mode() == ENABLE_ON && hipims_sync_ready());
    assert((hipims_spi_last_status() & 0xE0) == 0xA0);
    assert(spi_starts == 1);
}

static int32_t raw_from_menu(uint8_t tag, int32_t value)
{
    return tag == HIPIMS_REG_PERIOD ? value - HIPIMS_PERIOD_OFFSET_CYCLES : value;
}

/* Every register-backed menu item (all 47 addresses, including CH7/CH8):
 * reconciliation from storage_get(), stale view-confirm not writing flash,
 * changed draft writing once, and old invalid Enable normalisation. */
static void field_sync_flow(void)
{
    memset(flash, 0, sizeof flash);
    spi_reset();
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_sync_init();
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);

    bool seen[HIPIMS_NUM_REGS] = { false };
    uint8_t count = hipims_menu_item_count();
    for (uint8_t item = 0; item < count; ++item)
    {
        hipims_menu_info_t info;
        if (!hipims_menu_item_info(item, &info)) continue;
        if (info.tag < HIPIMS_REG_PERIOD || info.tag >= HIPIMS_NUM_REGS) continue;
        assert(!seen[info.tag]);
        seen[info.tag] = true;

        int32_t d1, d2;
        if (info.kind == HIPIMS_MENU_CHOICE) { d1 = 0; d2 = 1; }
        else if (info.kind == HIPIMS_MENU_DEADTIME) { d1 = 10; d2 = 20; }
        else if (info.tag == HIPIMS_REG_PERIOD) { d1 = 50000; d2 = 50050; }
        else { d1 = info.min; d2 = info.min + 50; }

        flash[info.tag] = raw_from_menu(info.tag, d2);
        hipims_menu_glue_tick();
        assert(hipims_menu_get_value(item) == d2);

        flash[info.tag] = raw_from_menu(info.tag, d1);
        hipims_menu_glue_tick();
        assert(hipims_menu_get_value(item) == d1);

        /* An untouched draft follows storage instead of writing the old cache. */
        flash[info.tag] = raw_from_menu(info.tag, d2);
        hipims_menu_glue_tick();
        unsigned changes = storage_changes;
        hipims_menu_on_commit(item, d1, false);
        assert(flash[info.tag] == raw_from_menu(info.tag, d2));
        assert(hipims_menu_get_value(item) == d2);
        assert(storage_changes == changes);

        /* A changed draft is written exactly once. */
        hipims_menu_set_value(item, d1);
        hipims_menu_on_commit(item, d1, true);
        assert(flash[info.tag] == raw_from_menu(info.tag, d1));
        assert(storage_changes == changes + 1);
    }
    for (uint8_t addr = HIPIMS_REG_PERIOD; addr < HIPIMS_NUM_REGS; ++addr)
    {
        assert(seen[addr]);
    }
    assert(seen[HIPIMS_REG_CH_ENABLE(7)] && seen[HIPIMS_REG_CH_ENABLE(8)]);

    /* Old flash Enable values (not 0/1) display Off and normalise to 0 on
     * confirm without rotation; a later valid external change is preserved. */
    for (uint8_t item = 0; item < count; ++item)
    {
        hipims_menu_info_t info;
        if (!hipims_menu_item_info(item, &info)) continue;
        if (info.kind != HIPIMS_MENU_CHOICE) continue;
        if (info.tag < HIPIMS_REG_PERIOD || info.tag >= HIPIMS_NUM_REGS) continue;
        flash[info.tag] = 9;
        hipims_menu_glue_tick();
        assert(hipims_menu_get_value(item) == 0);
        unsigned changes = storage_changes;
        hipims_menu_on_commit(item, 0, false);
        assert(flash[info.tag] == 0);
        assert(storage_changes == changes + 1);

        flash[info.tag] = 1;
        hipims_menu_glue_tick();
        assert(hipims_menu_get_value(item) == 1);
        changes = storage_changes;
        hipims_menu_on_commit(item, 1, false);
        assert(flash[info.tag] == 1);
        assert(storage_changes == changes);
    }
}

/* Width/Period/CH8 LCD sync and draft policy through the real menu tree. */
static void field_draft_flow(void)
{
    memset(flash, 0, sizeof flash);
    flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    flash[HIPIMS_REG_LEGA_WIDTH] = 200;
    spi_reset();
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_sync_init();

    /* Enable -> Options -> Period -> Leg A -> Enable -> Width. */
    hipims_menu_position(+1);
    hipims_menu_enter();
    hipims_menu_position(+1);
    hipims_menu_enter();
    hipims_menu_position(+1);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_LEG_A_WIDTH);
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 200);
    assert(strncmp(lcd[1], "4.000us", 7) == 0);

    /* Untouched draft follows an external change and confirm writes nothing. */
    hipims_menu_enter();
    flash[HIPIMS_REG_LEGA_WIDTH] = 700;
    hipims_menu_glue_tick();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 700);
    assert(strncmp(lcd[1], "14.000us", 8) == 0);
    assert(!hipims_menu_edit_changed(HIPIMS_MENU_ITEM_LEG_A_WIDTH));
    unsigned changes = storage_changes;
    hipims_menu_back();
    assert(flash[HIPIMS_REG_LEGA_WIDTH] == 700);
    assert(storage_changes == changes);

    /* A changed draft is preserved across an external change and then wins. */
    hipims_menu_enter();
    hipims_menu_position(+1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 750);
    assert(hipims_menu_edit_changed(HIPIMS_MENU_ITEM_LEG_A_WIDTH));
    flash[HIPIMS_REG_LEGA_WIDTH] = 800;
    hipims_menu_glue_tick();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 750);
    assert(strncmp(lcd[1], "15.000us", 8) == 0);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_LEGA_WIDTH] == 750);
    assert(storage_changes == changes + 1);

    /* Cache corrupted right before entering edit: start from storage. */
    flash[HIPIMS_REG_LEGA_WIDTH] = 900;
    hipims_menu_enter();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 900);
    hipims_menu_back();
    changes = storage_changes;
    hipims_menu_enter();
    flash[HIPIMS_REG_LEGA_WIDTH] = 1000;
    hipims_menu_back();
    assert(flash[HIPIMS_REG_LEGA_WIDTH] == 1000);
    assert(storage_changes == changes);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 1000);

    /* Period: storage 450000 -> LCD 500000 raw cycles, offset once on commit. */
    memset(flash, 0, sizeof flash);
    flash[HIPIMS_REG_PERIOD] = 450000;
    spi_reset();
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_sync_init();
    hipims_menu_position(+1);
    hipims_menu_enter();
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_PERIOD);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_PERIOD) == 500000);
    redraw();
    assert(strncmp(lcd[1], "10000.000us", 11) == 0);
    flash[HIPIMS_REG_PERIOD] = 500000;
    hipims_menu_glue_tick();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_PERIOD) == 550000);
    assert(strncmp(lcd[1], "11000.000us", 11) == 0);
    changes = storage_changes;
    hipims_menu_enter();
    hipims_menu_back();
    assert(flash[HIPIMS_REG_PERIOD] == 500000);
    assert(storage_changes == changes);
    hipims_menu_enter();
    hipims_menu_position(+1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_PERIOD) == 550050);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_PERIOD] == 500050);
    assert(storage_changes == changes + 1);

    /* CH8 (extra register block) width sync on the real menu path. */
    memset(flash, 0, sizeof flash);
    flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    flash[HIPIMS_REG_CH_WIDTH(8)] = 300;
    spi_reset();
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_sync_init();
    hipims_menu_position(+1);
    hipims_menu_enter();
    hipims_menu_position(+11);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH8);
    hipims_menu_enter();
    hipims_menu_position(+2);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH8_WIDTH);
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH8_WIDTH) == 300);
    assert(strncmp(lcd[1], "6.000us", 7) == 0);
    flash[HIPIMS_REG_CH_WIDTH(8)] = 350;
    hipims_menu_glue_tick();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH8_WIDTH) == 350);
    assert(strncmp(lcd[1], "7.000us", 7) == 0);
    changes = storage_changes;
    hipims_menu_enter();
    hipims_menu_back();
    assert(flash[HIPIMS_REG_CH_WIDTH(8)] == 350);
    assert(storage_changes == changes);
}

int main(void)
{
    memset(flash, 0, sizeof flash);
    flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    flash[HIPIMS_REG_ANODE_DELAY] = 8380000;
    flash[HIPIMS_REG_CH_DELAY(0)] = 8413607;
    spi_reset();

    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_sync_init();
    redraw();
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);
    assert(hipims_sync_ready() && hipims_sync_mode() == ENABLE_OFF);
    assert(!hipims_sync_settings_ok() && spi_starts == 0);

    /* Errors shows D! while two stored delays are out of range. */
    hipims_menu_position(-1);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS);
    redraw();
    assert(strcmp(lcd[0], "Errors R0       ") == 0);
    assert(strcmp(lcd[1], "A:OK B:OK D!    ") == 0);

    /* Manual On through the menu is refused while the delays are bad. */
    hipims_menu_position(+1);
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);
    hipims_menu_enter();
    hipims_menu_position(+1);
    hipims_menu_back();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ENABLE) == ENABLE_OFF);
    assert(hipims_sync_mode() == ENABLE_OFF && spi_starts == 0);
    redraw();
    assert(strncmp(lcd[1], "Off", 3) == 0);

    /* Fix the anode delay in the menu: 8380000 clamps to 8363607 on +1. */
    hipims_menu_position(+1);       /* Options */
    hipims_menu_enter();            /* Period */
    hipims_menu_position(+15);      /* Leg A .. HP2 - Anode */
    hipims_menu_enter();            /* Enable */
    hipims_menu_position(+1);       /* Period */
    hipims_menu_position(+1);       /* Delay */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ANODE_DELAY);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == 8380000);
    hipims_menu_enter();
    hipims_menu_position(+1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ANODE_DELAY) == HIPIMS_TIME_DELAY_MAX);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_ANODE_DELAY] == HIPIMS_TIME_DELAY_MAX);
    assert(!hipims_sync_settings_ok());
    assert(hipims_sync_mode() == ENABLE_OFF && spi_starts == 0);

    /* D! stays while the second delay (CH0) is still bad; On still refused. */
    hipims_menu_back();             /* HP2 - Anode */
    hipims_menu_back();             /* Options */
    hipims_menu_position(+1);       /* Errors */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS);
    redraw();
    assert(strcmp(lcd[1], "A:OK B:OK D!    ") == 0);

    hipims_menu_position(+1);       /* Enable */
    hipims_menu_enter();
    hipims_menu_position(+1);
    hipims_menu_back();
    assert(hipims_sync_mode() == ENABLE_OFF && spi_starts == 0);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ENABLE) == ENABLE_OFF);

    /* Fix the last delay (CH0: 8413607 clamps to 8363607 on +1). */
    hipims_menu_position(+1);       /* Options */
    hipims_menu_enter();            /* Period */
    hipims_menu_position(+3);       /* Leg A, Leg B, Channel 0 */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH0);
    hipims_menu_enter();            /* Channel 0 Enable */
    hipims_menu_position(+1);       /* Delay */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH0_DELAY);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == 8413607);
    hipims_menu_enter();
    hipims_menu_position(+1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH0_DELAY) == HIPIMS_TIME_DELAY_MAX);
    hipims_menu_back();
    assert(flash[HIPIMS_REG_CH_DELAY(0)] == HIPIMS_TIME_DELAY_MAX);
    assert(hipims_sync_settings_ok());
    assert(hipims_sync_mode() == ENABLE_OFF && spi_starts == 0);

    /* Fixing the last delay clears D!; the state machine stays in Off. */
    hipims_menu_back();             /* Channel 0 */
    hipims_menu_back();             /* Options */
    hipims_menu_position(+1);       /* Errors */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS);
    redraw();
    assert(strcmp(lcd[0], "Errors R0       ") == 0);
    assert(strcmp(lcd[1], "A:OK B:OK       ") == 0);
    assert(hipims_sync_mode() == ENABLE_OFF && spi_starts == 0);

    /* A manual On now works. */
    hipims_menu_position(+1);       /* Enable */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);
    hipims_menu_enter();
    hipims_menu_position(+1);       /* On */
    hipims_menu_back();
    assert(hipims_sync_mode() == ENABLE_ON && spi_starts == 1);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ENABLE) == ENABLE_ON);
    hipims_menu_glue_tick();        /* main-loop tick sees displayed = On */
    redraw();
    assert(strncmp(lcd[1], "On", 2) == 0);

    /* Corrupt the cache after On and reset from Errors without a poll: the
     * reset stops to Off and must not send a second ENABLE=1 front. */
    flash[HIPIMS_REG_ANODE_DELAY] = 8380000;
    hipims_menu_position(-1);       /* Errors */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS);
    hipims_menu_enter();            /* edit */
    hipims_menu_enter();            /* action: reset fault */
    assert(hipims_sync_mode() == ENABLE_OFF && !hipims_sync_ready());
    assert(spi_starts == 1);        /* only the original start */
    assert(!hipims_sync_settings_ok());
    hipims_sync_poll();             /* re-configure Off with temporary 0 */
    assert(hipims_sync_mode() == ENABLE_OFF && hipims_sync_ready());
    assert(spi_starts == 1);
    assert(flash[HIPIMS_REG_ANODE_DELAY] == 8380000);
    hipims_menu_glue_tick();
    redraw();
    assert(strcmp(lcd[0], "Errors R0       ") == 0);
    assert(strcmp(lcd[1], "A:OK B:OK D!    ") == 0);

    /* Leaving the screen shows Off on Enable and still no new start. */
    hipims_menu_back();             /* leave edit, stay at Errors */
    hipims_menu_position(+1);       /* Enable */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_ENABLE);
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_ENABLE) == ENABLE_OFF);
    redraw();
    assert(strncmp(lcd[1], "Off", 3) == 0);
    assert(spi_starts == 1);

    cache_divergence_flow();

    /* Delayed confirmation after a corrupted stored delay: both orderings for
     * On and Test, plus a healthy delay edit that must not stop On. */
    delay_before_confirm_case(ENABLE_ON, true);
    delay_before_confirm_case(ENABLE_ON, false);
    delay_before_confirm_case(ENABLE_TEST, true);
    delay_before_confirm_case(ENABLE_TEST, false);
    delay_before_confirm_healthy();

    field_sync_flow();
    field_draft_flow();

    /* Previous 46-parameter SPI v3 FPGA raises CONFIG_VALID after register
     * 47 and ACKs register 48; it must be rejected before any ENABLE=1. */
    memset(flash, 0, sizeof flash);
    flash[HIPIMS_REG_PERIOD] =
        HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    spi_reset();
    spi_old46 = true;
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_sync_init();
    assert(!hipims_sync_ready() && spi_starts == 0);
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_OFF && !hipims_sync_ready());
    assert(spi_starts == 0);
    hipims_sync_poll();
    assert(!hipims_sync_ready() && spi_starts == 0);

    puts("PASS: menu + sync integration, D! appears/clears, manual restart, reset guard, cache reconcile, delay-before-confirm, all-fields sync");
    return 0;
}
