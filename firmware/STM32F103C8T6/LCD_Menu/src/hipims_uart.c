#include "hipims_uart.h"

#include <stdbool.h>
#include <string.h>

#include "hipims_fault.h"
#include "hipims_spi.h"
#include "hipims_storage.h"
#include "hipims_sync.h"

#ifndef HIPIMS_UART_HOST
#include "stm32f1xx_ll_usart.h"
#endif

/* ---------------------------------------------------------------------------
 * Frame layer (binary, CRC16-CCITT)
 * ------------------------------------------------------------------------- */
#define HP_SYNC 0xAAu

enum { HP_PING = 0x01, HP_GET = 0x02, HP_SET = 0x03, HP_MODE = 0x04,
       HP_RESET = 0x05, HP_STATUS = 0x06 };
enum { HP_OK = 0x80, HP_ERR = 0x81, HP_DATA = 0x82, HP_STATE = 0x83 };
enum { HP_ERR_FORMAT = 1, HP_ERR_RANGE = 2, HP_ERR_UNKNOWN = 3 };

/* RX/TX ring buffers. Power-of-two sizes, masked indices. */
#define HP_RX_SIZE 256
#define HP_TX_SIZE 256
#define HP_MASK_RX (HP_RX_SIZE - 1)
#define HP_MASK_TX (HP_TX_SIZE - 1)

static uint8_t s_rx[HP_RX_SIZE];
static uint8_t s_tx[HP_TX_SIZE];
static unsigned s_rx_head, s_rx_tail;
static unsigned s_tx_head, s_tx_tail;

/* Per-tick work budget: keep the main loop responsive. */
#define HP_RX_BUDGET 32
#define HP_PARSE_BUDGET 8
#define HP_TX_BUDGET 32

static unsigned rx_count(void) { return (s_rx_head - s_rx_tail) & HP_MASK_RX; }
static unsigned tx_count(void) { return (s_tx_head - s_tx_tail) & HP_MASK_TX; }
static unsigned tx_free(void)  { return HP_TX_SIZE - 1 - tx_count(); }

static void rx_push(uint8_t b)
{
    if (rx_count() >= HP_RX_SIZE - 1) { return; } /* drop on overflow */
    s_rx[s_rx_head] = b;
    s_rx_head = (s_rx_head + 1) & HP_MASK_RX;
}

static uint8_t rx_pop(void)
{
    uint8_t b = s_rx[s_rx_tail];
    s_rx_tail = (s_rx_tail + 1) & HP_MASK_RX;
    return b;
}

static void tx_push(uint8_t b)
{
    if (tx_free() == 0) { return; } /* drop on overflow */
    s_tx[s_tx_head] = b;
    s_tx_head = (s_tx_head + 1) & HP_MASK_TX;
}

static uint16_t crc16_update(uint16_t crc, uint8_t b)
{
    crc ^= (uint16_t)b;
    for (unsigned i = 0; i < 8; ++i)
    {
        crc = (crc & 1u) ? (uint16_t)((crc >> 1) ^ 0x8408u) : (uint16_t)(crc >> 1);
    }
    return crc;
}

/* CRC16-CCITT reflected (poly 0x1021, init 0xFFFF), matches the PC side. */
static uint16_t crc16_bytes(const uint8_t *data, unsigned len)
{
    uint16_t crc = 0xFFFFu;
    for (unsigned i = 0; i < len; ++i) crc = crc16_update(crc, data[i]);
    return crc;
}

/* ---------------------------------------------------------------------------
 * Payload builders
 * ------------------------------------------------------------------------- */
static void put_u8(uint8_t *buf, unsigned *p, uint8_t v)  { buf[(*p)++] = v; }
static void put_u16(uint8_t *buf, unsigned *p, uint16_t v)
{
    buf[(*p)++] = (uint8_t)(v & 0xFF);
    buf[(*p)++] = (uint8_t)((v >> 8) & 0xFF);
}
static void put_s32(uint8_t *buf, unsigned *p, int32_t v)
{
    uint32_t u = (uint32_t)v;
    buf[(*p)++] = (uint8_t)(u & 0xFF);
    buf[(*p)++] = (uint8_t)((u >> 8) & 0xFF);
    buf[(*p)++] = (uint8_t)((u >> 16) & 0xFF);
    buf[(*p)++] = (uint8_t)((u >> 24) & 0xFF);
}

static void tx_frame(uint8_t type, const uint8_t *payload, unsigned len)
{
    uint16_t crc = 0xFFFFu;
    tx_push(HP_SYNC);
    tx_push(type);
    tx_push((uint8_t)len);
    crc = crc16_update(crc, type);
    crc = crc16_update(crc, (uint8_t)len);
    for (unsigned i = 0; i < len; ++i)
    {
        tx_push(payload[i]);
        crc = crc16_update(crc, payload[i]);
    }
    tx_push((uint8_t)(crc & 0xFF));
    tx_push((uint8_t)((crc >> 8) & 0xFF));
}

static void tx_ok(uint8_t type)
{
    uint8_t payload = type;
    tx_frame(HP_OK, &payload, 1);
}

static void tx_err(uint8_t type, uint8_t code)
{
    uint8_t payload[2];
    payload[0] = type;
    payload[1] = code;
    tx_frame(HP_ERR, payload, 2);
}

/* Status header shared by STATE and DATA replies. */
static unsigned build_status(uint8_t *buf)
{
    unsigned p = 0;
    put_u8(buf, &p, (uint8_t)hipims_sync_mode());
    put_u8(buf, &p, hipims_sync_ready() ? 1u : 0u);
    put_u8(buf, &p, hipims_sync_settings_ok() ? 1u : 0u);
    put_u8(buf, &p, hipims_fault_a() ? 1u : 0u);
    put_u8(buf, &p, hipims_fault_b() ? 1u : 0u);
    put_u16(buf, &p, (uint16_t)hipims_spi_tx_failures());
    put_u16(buf, &p, (uint16_t)hipims_spi_nack_count());
    put_u16(buf, &p, (uint16_t)hipims_sync_reboots());
    put_u16(buf, &p, (uint16_t)hipims_sync_losses());
    return p;
}

/* ---------------------------------------------------------------------------
 * Command dispatch
 * ------------------------------------------------------------------------- */
static bool is_delay_reg(uint8_t addr)
{
    if (addr == HIPIMS_REG_LEGB_DELAY || addr == HIPIMS_REG_ANODE_DELAY) return true;
    for (uint8_t ch = 0; ch < HIPIMS_NUM_PROBE_CH; ++ch)
        if (addr == (uint8_t)HIPIMS_REG_CH_DELAY(ch)) return true;
    return false;
}

static void handle_set(const uint8_t *payload, unsigned len)
{
    if (len != 5) { tx_err(HP_SET, HP_ERR_FORMAT); return; }
    uint8_t addr = payload[0];
    if (addr < HIPIMS_REG_PERIOD || addr >= HIPIMS_NUM_REGS)
    {
        tx_err(HP_SET, HP_ERR_RANGE);
        return;
    }
    uint32_t u = (uint32_t)payload[1] | ((uint32_t)payload[2] << 8) |
                 ((uint32_t)payload[3] << 16) | ((uint32_t)payload[4] << 24);
    int32_t value = (int32_t)u;

    if (is_delay_reg(addr) &&
        (value < HIPIMS_TIME_DELAY_MIN || value > HIPIMS_TIME_DELAY_MAX))
    {
        tx_err(HP_SET, HP_ERR_RANGE);
        return;
    }

    /* Never auto-start: a delay write validates/stops the OLD settings first,
     * then stores the new value and uploads it. */
    if (is_delay_reg(addr)) hipims_sync_precommit_check();
    storage_set(addr, value);
    hipims_sync_update(addr);
    tx_ok(HP_SET);
}

static void handle_get(void)
{
    uint8_t payload[HIPIMS_UART_MAX_PAYLOAD];
    unsigned p = build_status(payload);
    for (uint8_t addr = HIPIMS_REG_PERIOD; addr < HIPIMS_NUM_REGS; ++addr)
        put_s32(payload, &p, storage_get(addr));
    tx_frame(HP_DATA, payload, p);
}

static void handle_status(void)
{
    uint8_t payload[HIPIMS_UART_MAX_PAYLOAD];
    unsigned p = build_status(payload);
    tx_frame(HP_STATE, payload, p);
}

static void handle_mode(const uint8_t *payload, unsigned len)
{
    if (len != 1 || payload[0] > 2)
    {
        tx_err(HP_MODE, HP_ERR_FORMAT);
        return;
    }
    hipims_sync_select((enable_mode_t)payload[0]);
    handle_status();
}

static void handle_reset(void)
{
    hipims_sync_reset_fault();
    handle_status();
}

static void dispatch(uint8_t type, const uint8_t *payload, unsigned len)
{
    switch (type)
    {
    case HP_PING:   tx_ok(HP_PING); break;
    case HP_GET:    handle_get(); break;
    case HP_SET:    handle_set(payload, len); break;
    case HP_MODE:   handle_mode(payload, len); break;
    case HP_RESET:  handle_reset(); break;
    case HP_STATUS: handle_status(); break;
    default:        tx_err(type, HP_ERR_UNKNOWN); break;
    }
}

/* ---------------------------------------------------------------------------
 * Streaming parser
 * ------------------------------------------------------------------------- */
enum { PS_SYNC, PS_TYPE, PS_LEN, PS_PAYLOAD, PS_CRC };

static uint8_t s_state = PS_SYNC;
static uint8_t s_frame[HIPIMS_UART_MAX_PAYLOAD + 3]; /* type, len, payload */
static unsigned s_got;

static void parser_reset(void) { s_state = PS_SYNC; }

static void parser_byte(uint8_t b)
{
    switch (s_state)
    {
    case PS_SYNC:
        if (b == HP_SYNC) { s_state = PS_TYPE; }
        break;
    case PS_TYPE:
        s_frame[0] = b;
        s_state = PS_LEN;
        break;
    case PS_LEN:
        s_frame[1] = b;
        if (b > HIPIMS_UART_MAX_PAYLOAD)
        {
            parser_reset(); /* corrupt length: resync on the next 0xAA */
            break;
        }
        s_got = 0;
        s_state = (b == 0) ? PS_CRC : PS_PAYLOAD;
        break;
    case PS_PAYLOAD:
        s_frame[2 + s_got] = b;
        if (++s_got >= (unsigned)s_frame[1])
        {
            s_got = 0;
            s_state = PS_CRC;
        }
        break;
    case PS_CRC:
    {
        uint8_t crc[2];
        crc[s_got++] = b;
        if (s_got >= 2)
        {
            uint8_t type = s_frame[0];
            unsigned plen = s_frame[1];
            uint16_t expected = (uint16_t)(crc[0] | ((uint16_t)crc[1] << 8));
            uint8_t head[2] = { type, (uint8_t)plen };
            uint16_t actual = crc16_bytes(head, 2);
            for (unsigned i = 0; i < plen; ++i)
                actual = crc16_update(actual, s_frame[2 + i]);
            if (actual == expected)
            {
                dispatch(type, &s_frame[2], plen);
            }
            /* CRC mismatch is discarded; the parser resynchronises naturally. */
            parser_reset();
        }
        break;
    }
    default:
        parser_reset();
        break;
    }
}

static void uart_parse(void)
{
    unsigned budget = HP_PARSE_BUDGET;
    while (budget-- && rx_count() > 0)
    {
        parser_byte(rx_pop());
    }
}

/* ---------------------------------------------------------------------------
 * Hardware plumbing (target build only)
 * ------------------------------------------------------------------------- */
#ifndef HIPIMS_UART_HOST
static void uart_poll_rx(void)
{
    unsigned budget = HP_RX_BUDGET;
    while (budget-- && LL_USART_IsActiveFlag_RXNE(USART1))
    {
        rx_push((uint8_t)LL_USART_ReceiveData8(USART1));
    }
}

static void uart_poll_tx(void)
{
    unsigned budget = HP_TX_BUDGET;
    while (budget-- && tx_count() > 0 && LL_USART_IsActiveFlag_TXE(USART1))
    {
        LL_USART_TransmitData8(USART1, s_tx[s_tx_tail]);
        s_tx_tail = (s_tx_tail + 1) & HP_MASK_TX;
    }
}
#endif

/* ---------------------------------------------------------------------------
 * Public API
 * ------------------------------------------------------------------------- */
void hipims_uart_init(void)
{
    s_rx_head = s_rx_tail = 0;
    s_tx_head = s_tx_tail = 0;
    parser_reset();
}

void hipims_uart_tick(void)
{
#ifndef HIPIMS_UART_HOST
    uart_poll_rx();
#endif
    uart_parse();
#ifndef HIPIMS_UART_HOST
    uart_poll_tx();
#endif
}

void hipims_uart_feed(const uint8_t *data, unsigned n)
{
    for (unsigned i = 0; i < n; ++i) rx_push(data[i]);
}

unsigned hipims_uart_take(uint8_t *out, unsigned cap)
{
    unsigned n = 0;
    while (n < cap && tx_count() > 0)
    {
        out[n++] = s_tx[s_tx_tail];
        s_tx_tail = (s_tx_tail + 1) & HP_MASK_TX;
    }
    return n;
}
