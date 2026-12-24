/* Host check of the binary USART link (src/hipims_uart.c) with stubbed
 * storage, synchronisation, fault and SPI counters. Built with
 * -DHIPIMS_UART_HOST so no STM32 LL headers are pulled in. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "hipims_fault.h"
#include "hipims_spi.h"
#include "hipims_storage.h"
#include "hipims_sync.h"
#include "hipims_uart.h"

/* --- stubs ---------------------------------------------------------------- */
static int32_t g_flash[HIPIMS_NUM_REGS];
static unsigned g_storage_changes;

int32_t storage_get(uint16_t addr)
{
    return addr < HIPIMS_NUM_REGS ? g_flash[addr] : 0;
}

void storage_set(uint16_t addr, int32_t value)
{
    if (addr < HIPIMS_NUM_REGS && g_flash[addr] != value)
    {
        g_flash[addr] = value;
        ++g_storage_changes;
    }
}

static enable_mode_t g_mode = ENABLE_OFF;
static bool g_ready = true;
static bool g_settings_ok = true;
static bool g_fault_a, g_fault_b;
static unsigned g_resets, g_precommits, g_updates, g_selects;
static uint32_t g_tx_failures, g_nack, g_losses, g_reboots;

enable_mode_t hipims_sync_mode(void) { return g_mode; }
bool hipims_sync_ready(void) { return g_ready; }
bool hipims_sync_settings_ok(void) { return g_settings_ok; }
uint32_t hipims_sync_losses(void) { return g_losses; }
uint32_t hipims_sync_reboots(void) { return g_reboots; }
void hipims_sync_select(enable_mode_t requested)
{
    ++g_selects;
    g_mode = requested;
}
void hipims_sync_update(uint8_t addr) { (void)addr; ++g_updates; }
void hipims_sync_reset_fault(void) { ++g_resets; }
void hipims_sync_precommit_check(void) { ++g_precommits; }
bool hipims_fault_a(void) { return g_fault_a; }
bool hipims_fault_b(void) { return g_fault_b; }
uint32_t hipims_spi_tx_failures(void) { return g_tx_failures; }
uint32_t hipims_spi_nack_count(void) { return g_nack; }

/* --- frame helpers (must match src/hipims_uart.c) -------------------------- */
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

static void send(const uint8_t *frame, unsigned n)
{
    hipims_uart_feed(frame, n);
    /* The real device consumes a frame incrementally across several 10 ms
     * ticks (8 parser bytes each); model that with a bounded number of ticks. */
    for (int i = 0; i < 64; ++i) hipims_uart_tick();
}

static unsigned drain(uint8_t *out, unsigned cap)
{
    return hipims_uart_take(out, cap);
}

/* Parse the first CRC-valid frame from a raw reply byte stream. */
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

/* Run one command, return the first valid reply. */
static bool roundtrip(const uint8_t *frame, unsigned n, uint8_t *type,
                      uint8_t *payload, unsigned *plen)
{
    uint8_t buf[512];
    send(frame, n);
    unsigned got = drain(buf, sizeof buf);
    return parse_reply(buf, got, type, payload, plen);
}

int main(void)
{
    uint8_t frame[256];
    uint8_t reply[256];
    unsigned plen;
    uint8_t type;

    hipims_uart_init();

    /* PING -> OK with echoed type. */
    {
        unsigned n = make_frame(0x01, NULL, 0, frame);
        assert(roundtrip(frame, n, &type, reply, &plen));
        assert(type == 0x80 && plen == 1 && reply[0] == 0x01);
    }

    /* STATUS -> STATE status header (13 bytes). */
    g_mode = ENABLE_ON;
    g_ready = true;
    g_settings_ok = false;
    g_fault_a = true;
    g_tx_failures = 7;
    g_nack = 3;
    g_reboots = 2;
    g_losses = 1;
    {
        unsigned n = make_frame(0x06, NULL, 0, frame);
        assert(roundtrip(frame, n, &type, reply, &plen));
        assert(type == 0x83 && plen == 13);
        assert(reply[0] == 1 && reply[1] == 1 && reply[2] == 0);
        assert(reply[3] == 1 && reply[4] == 0);
        assert(reply[5] == 7 && reply[6] == 0);       /* tx_failures u16 LE */
        assert(reply[7] == 3 && reply[8] == 0);       /* nack u16 LE */
        assert(reply[9] == 2 && reply[10] == 0);      /* reboots */
        assert(reply[11] == 1 && reply[12] == 0);     /* losses */
    }

    /* GET -> DATA: 13-byte header + registers 2..47 (46 x s32 LE). */
    memset(g_flash, 0, sizeof g_flash);
    g_flash[2] = 450000;
    g_flash[33] = 250;
    g_settings_ok = true;
    g_mode = ENABLE_OFF;
    {
        unsigned n = make_frame(0x02, NULL, 0, frame);
        assert(roundtrip(frame, n, &type, reply, &plen));
        assert(type == 0x82 && plen == 13 + 46 * 4);
        assert(reply[0] == 0);                    /* mode */
        int32_t period, anode_delay;
        memcpy(&period, &reply[13 + 0 * 4], 4);
        memcpy(&anode_delay, &reply[13 + 31 * 4], 4);
        assert(period == 450000);
        assert(anode_delay == 250);
    }

    /* SET a valid delay -> OK and storage updated, precommit + update run. */
    {
        g_flash[33] = 200;
        unsigned before_changes = g_storage_changes;
        unsigned before_pre = g_precommits;
        unsigned before_up = g_updates;
        uint8_t payload[5];
        payload[0] = 33;
        payload[1] = 250 & 0xFF; payload[2] = 0; payload[3] = 0; payload[4] = 0;
        unsigned n = make_frame(0x03, payload, 5, frame);
        assert(roundtrip(frame, n, &type, reply, &plen));
        assert(type == 0x80 && plen == 1 && reply[0] == 0x03);
        assert(g_flash[33] == 250);
        assert(g_storage_changes == before_changes + 1);
        assert(g_precommits == before_pre + 1);
        assert(g_updates == before_up + 1);
    }

    /* SET an out-of-range delay -> ERR RANGE, storage untouched. */
    {
        unsigned before_changes = g_storage_changes;
        uint8_t payload[5];
        payload[0] = 33;
        uint32_t v = 8380000u;
        payload[1] = (uint8_t)(v & 0xFF);
        payload[2] = (uint8_t)((v >> 8) & 0xFF);
        payload[3] = (uint8_t)((v >> 16) & 0xFF);
        payload[4] = (uint8_t)((v >> 24) & 0xFF);
        unsigned n = make_frame(0x03, payload, 5, frame);
        assert(roundtrip(frame, n, &type, reply, &plen));
        assert(type == 0x81 && plen == 2 && reply[0] == 0x03 && reply[1] == 2);
        assert(g_flash[33] == 250);
        assert(g_storage_changes == before_changes);
    }

    /* SET a reserved address (0/1 are mode-only) -> ERR RANGE. */
    {
        uint8_t payload[5] = { 1, 0, 0, 0, 0 };
        unsigned n = make_frame(0x03, payload, 5, frame);
        assert(roundtrip(frame, n, &type, reply, &plen));
        assert(type == 0x81 && plen == 2 && reply[1] == 2);
    }

    /* SET with a wrong payload length -> ERR FORMAT. */
    {
        uint8_t payload[3] = { 33, 0, 0 };
        unsigned n = make_frame(0x03, payload, 3, frame);
        assert(roundtrip(frame, n, &type, reply, &plen));
        assert(type == 0x81 && plen == 2 && reply[1] == 1);
    }

    /* MODE -> select + STATE. */
    {
        unsigned before = g_selects;
        uint8_t payload[1] = { 1 };
        unsigned n = make_frame(0x04, payload, 1, frame);
        assert(roundtrip(frame, n, &type, reply, &plen));
        assert(type == 0x83 && plen == 13 && reply[0] == 1);
        assert(g_selects == before + 1);
    }

    /* RESET -> reset fault + STATE. */
    {
        unsigned before = g_resets;
        unsigned n = make_frame(0x05, NULL, 0, frame);
        assert(roundtrip(frame, n, &type, reply, &plen));
        assert(type == 0x83 && plen == 13);
        assert(g_resets == before + 1);
    }

    /* CRC corruption -> no reply. */
    {
        unsigned n = make_frame(0x01, NULL, 0, frame);
        frame[n - 1] ^= 0xFF; /* corrupt CRC */
        uint8_t buf[512];
        send(frame, n);
        assert(drain(buf, sizeof buf) == 0);
    }

    puts("PASS: uart binary link, PING/GET/SET/MODE/RESET/STATUS, CRC, range checks");
    return 0;
}
