/* Integration host test: real USART parser (hipims_uart.c), real native menu
 * (hipims_menu.c), its glue (hipims_menu_glue.c) and the real synchronisation
 * state machine (hipims_sync.c) with stubbed flash, SPI, LCD and fault inputs.
 *
 * Built with -DHIPIMS_UART_HOST. Covers the handoff cases that need the whole
 * stack: malformed RESET must not restart an active On, and a USART SET of a
 * width must reach the LCD and survive view-and-confirm without rotation.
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
#include "hipims_uart.h"

#define LEN 16

static int32_t flash[HIPIMS_NUM_REGS];
static unsigned storage_changes;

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
uint32_t hipims_spi_nack_count(void) { return 0; }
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

static void enable_to_leg_a_width(void)
{
    hipims_menu_position(+1);   /* Options */
    hipims_menu_enter();        /* Period */
    hipims_menu_position(+1);   /* Leg A */
    hipims_menu_enter();        /* Enable */
    hipims_menu_position(+1);   /* Width */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_LEG_A_WIDTH);
}

static void enable_to_ch8_width(void)
{
    hipims_menu_position(+1);   /* Options */
    hipims_menu_enter();        /* Period */
    hipims_menu_position(+11);  /* Channel 8 */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH8);
    hipims_menu_enter();        /* Enable */
    hipims_menu_position(+2);   /* Width */
    assert(hipims_menu_current() == HIPIMS_MENU_ITEM_CH8_WIDTH);
}

/* --- UART helpers (match src/hipims_uart.c) ------------------------------- */
static uint16_t crc16_update(uint16_t crc, uint8_t b)
{
    crc ^= (uint16_t)b;
    for (unsigned i = 0; i < 8; ++i)
        crc = (crc & 1u) ? (uint16_t)((crc >> 1) ^ 0x8408u) : (uint16_t)(crc >> 1);
    return crc;
}

static unsigned make_frame(uint8_t type, const uint8_t *payload, unsigned len, uint8_t *out)
{
    out[0] = 0xAA;
    out[1] = type;
    out[2] = (uint8_t)len;
    uint16_t crc = 0xFFFF;
    crc = crc16_update(crc, type);
    crc = crc16_update(crc, (uint8_t)len);
    for (unsigned i = 0; i < len; ++i)
    {
        out[3 + i] = payload[i];
        crc = crc16_update(crc, payload[i]);
    }
    out[3 + len] = (uint8_t)(crc & 0xFF);
    out[4 + len] = (uint8_t)((crc >> 8) & 0xFF);
    return 5 + len;
}

static bool parse_reply(const uint8_t *buf, unsigned n, uint8_t *type,
                        uint8_t *payload, unsigned *plen)
{
    unsigned i = 0;
    while (i < n)
    {
        if (buf[i] != 0xAA) { ++i; continue; }
        if (i + 3 > n) { break; }
        uint8_t t = buf[i + 1];
        uint8_t len = buf[i + 2];
        if (i + 3u + len + 2u > n) { break; }
        uint8_t head[2] = { t, len };
        uint16_t actual = 0xFFFF;
        for (unsigned k = 0; k < 2; ++k) actual = crc16_update(actual, head[k]);
        for (unsigned k = 0; k < len; ++k) actual = crc16_update(actual, buf[i + 3 + k]);
        uint16_t expected = (uint16_t)(buf[i + 3 + len] | ((uint16_t)buf[i + 4 + len] << 8));
        if (actual == expected)
        {
            *type = t;
            *plen = len;
            if (payload && len) memcpy(payload, &buf[i + 3], len);
            return true;
        }
        i += 5u + len;
    }
    return false;
}

static bool send_cmd(uint8_t cmd, const uint8_t *payload, unsigned len,
                     uint8_t *type, uint8_t *reply, unsigned *plen)
{
    uint8_t frame[256], buf[512];
    unsigned n = make_frame(cmd, payload, len, frame);
    hipims_uart_feed(frame, n);
    for (int i = 0; i < 64; ++i) hipims_uart_tick();
    unsigned got = hipims_uart_take(buf, sizeof buf);
    return parse_reply(buf, got, type, reply, plen);
}

static void put_value(uint8_t *payload, uint8_t addr, int32_t value)
{
    uint32_t u = (uint32_t)value;
    payload[0] = addr;
    payload[1] = (uint8_t)(u & 0xFF);
    payload[2] = (uint8_t)((u >> 8) & 0xFF);
    payload[3] = (uint8_t)((u >> 16) & 0xFF);
    payload[4] = (uint8_t)((u >> 24) & 0xFF);
}

static void set_value(uint8_t addr, int32_t value)
{
    uint8_t payload[5], reply[256], type;
    unsigned plen;
    put_value(payload, addr, value);
    assert(send_cmd(0x03, payload, 5, &type, reply, &plen));
    assert(type == 0x80 && plen == 1 && reply[0] == 0x03);
}

static void boot_clean(void)
{
    memset(flash, 0, sizeof flash);
    flash[HIPIMS_REG_PERIOD] = HIPIMS_DEFAULT_PERIOD_CYCLES - HIPIMS_PERIOD_OFFSET_CYCLES;
    spi_reset();
    hipims_menu_init();
    hipims_menu_glue_load_from_storage();
    hipims_sync_init();
    hipims_uart_init();
    for (int i = 0; i < 4; ++i) hipims_uart_tick();
    assert(hipims_sync_ready() && hipims_sync_mode() == ENABLE_OFF);
}

int main(void)
{
    uint8_t reply[256], type;
    unsigned plen;

    /* Malformed RESET (extra payload byte, valid CRC) must be rejected before
     * any side effect: an active On is not restarted. */
    boot_clean();
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_ON && spi_starts == 1);
    {
        uint8_t extra[1] = { 'x' };
        unsigned changes = storage_changes;
        assert(send_cmd(0x05, extra, 1, &type, reply, &plen));
        assert(type == 0x81 && plen == 2);
        assert(reply[0] == 0x05 && reply[1] == 1);
        assert(hipims_sync_mode() == ENABLE_ON && spi_starts == 1);
        assert(storage_changes == changes);
    }
    /* A valid RESET remains the existing manual restart path in On. */
    {
        assert(send_cmd(0x05, NULL, 0, &type, reply, &plen));
        assert(type == 0x83 && plen == 13);
        assert(hipims_sync_mode() == ENABLE_ON && spi_starts == 2);
    }

    /* USART SET width 4 us -> 14 us: LCD and menu cache follow; view and
     * confirm without rotation must not write the old cached width back. */
    boot_clean();
    flash[HIPIMS_REG_LEGA_WIDTH] = 200;
    hipims_menu_glue_load_from_storage();
    enable_to_leg_a_width();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 200);
    assert(strncmp(lcd[1], "4.000us", 7) == 0);

    set_value(HIPIMS_REG_LEGA_WIDTH, 700);
    assert(flash[HIPIMS_REG_LEGA_WIDTH] == 700);
    hipims_menu_glue_tick();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 700);
    assert(strncmp(lcd[1], "14.000us", 8) == 0);

    {
        unsigned changes = storage_changes;
        hipims_menu_enter();
        hipims_menu_position(0);
        hipims_menu_back();
        assert(flash[HIPIMS_REG_LEGA_WIDTH] == 700);
        assert(storage_changes == changes);
        assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 700);
    }

    /* A draft changed by the operator survives an external USART SET and wins
     * on confirm. */
    {
        hipims_menu_enter();
        hipims_menu_position(+1);
        assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 750);
        assert(hipims_menu_edit_changed(HIPIMS_MENU_ITEM_LEG_A_WIDTH));
        set_value(HIPIMS_REG_LEGA_WIDTH, 800);
        hipims_menu_glue_tick();
        redraw();
        assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_LEG_A_WIDTH) == 750);
        unsigned changes = storage_changes;
        hipims_menu_back();
        assert(flash[HIPIMS_REG_LEGA_WIDTH] == 750);
        assert(storage_changes == changes + 1);
    }

    /* CH8 lives in the extra register block; USART SET updates its LCD item. */
    boot_clean();
    flash[HIPIMS_REG_CH_WIDTH(8)] = 300;
    hipims_menu_glue_load_from_storage();
    enable_to_ch8_width();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH8_WIDTH) == 300);
    assert(strncmp(lcd[1], "6.000us", 7) == 0);
    set_value((uint8_t)HIPIMS_REG_CH_WIDTH(8), 350);
    assert(flash[HIPIMS_REG_CH_WIDTH(8)] == 350);
    hipims_menu_glue_tick();
    redraw();
    assert(hipims_menu_get_value(HIPIMS_MENU_ITEM_CH8_WIDTH) == 350);
    assert(strncmp(lcd[1], "7.000us", 7) == 0);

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
    hipims_uart_init();
    assert(!hipims_sync_ready() && spi_starts == 0);
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_OFF && !hipims_sync_ready());
    assert(spi_starts == 0);
    hipims_sync_poll();
    assert(!hipims_sync_ready() && spi_starts == 0);

    puts("PASS: uart + menu + glue + sync: malformed RESET, width LCD sync, CH8");
    return 0;
}
