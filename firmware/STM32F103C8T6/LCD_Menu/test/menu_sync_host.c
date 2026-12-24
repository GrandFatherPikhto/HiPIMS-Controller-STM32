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
    if (addr < HIPIMS_NUM_REGS) flash[addr] = value;
}

/* --- stubbed FPGA SPI state machine -------------------------------------- */
static uint8_t spi_state, spi_status;
static bool spi_fresh = true, spi_uploading;
static uint8_t spi_next;
static unsigned spi_starts;

static void spi_reset(void)
{
    spi_state = 0;
    spi_status = 0;
    spi_fresh = true;
    spi_uploading = false;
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
        if (++spi_next == HIPIMS_NUM_REGS)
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

    puts("PASS: menu + sync integration, D! appears/clears, manual restart, reset guard");
    return 0;
}
