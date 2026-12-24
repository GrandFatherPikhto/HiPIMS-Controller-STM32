#ifndef HIPIMS_SPI_H
#define HIPIMS_SPI_H

#include <stdbool.h>
#include <stdint.h>

/* Register map v3 — spi_regs_pkg.vhd on the FPGA side. See
 * techdocs/notes/new_prompt.md and techdocs/notes/handoff.md. */
#define HIPIMS_REG_ENABLE      0
#define HIPIMS_REG_TEST        1
#define HIPIMS_TEST_COMMAND    0x54455354L
#define HIPIMS_REG_BOOT_INFO   0xFDu
#define HIPIMS_BOOT_FRESH      0xA5u
#define HIPIMS_BOOT_SEEN       0x5Bu
#define HIPIMS_REG_BEGIN_CONFIG 0xFEu
#define HIPIMS_BEGIN_CONFIG_KEY 0x43464731L
#define HIPIMS_REG_STATUS     0xFFu
#define HIPIMS_REG_PERIOD      2
#define HIPIMS_REG_LEGA_WIDTH  3
#define HIPIMS_REG_LEGB_ENABLE 4
#define HIPIMS_REG_LEGB_DELAY  5
#define HIPIMS_REG_LEGB_WIDTH  6
#define HIPIMS_REG_CH_BASE     7

#define HIPIMS_LEGACY_PROBE_CH 8
#define HIPIMS_NUM_PROBE_CH    12

/* Anode channel (SiC half-bridge with fault/reset handling), added 2026-08-18. */
#define HIPIMS_REG_ANODE_BASE     (HIPIMS_REG_CH_BASE + HIPIMS_LEGACY_PROBE_CH * 3) /* 31 */
#define HIPIMS_REG_ANODE_ENABLE   (HIPIMS_REG_ANODE_BASE + 0)
#define HIPIMS_REG_ANODE_PERIOD   (HIPIMS_REG_ANODE_BASE + 1)
#define HIPIMS_REG_ANODE_DELAY    (HIPIMS_REG_ANODE_BASE + 2)
#define HIPIMS_REG_ANODE_DURATION (HIPIMS_REG_ANODE_BASE + 3)
#define HIPIMS_REG_ANODE_DEADTIME (HIPIMS_REG_ANODE_BASE + 4) /* addition on top of the 300ns hardwired floor, raw cycles, unsigned */

#define HIPIMS_REG_EXTRA_CH_BASE (HIPIMS_REG_ANODE_DEADTIME + 1) /* 36 */
/* Leg A (cathode) master enable, appended after CH8..CH11 (2026-12-24) so
 * the existing addresses 2..47 keep their meaning. 0 = run without cathode. */
#define HIPIMS_REG_LEGA_ENABLE (HIPIMS_REG_EXTRA_CH_BASE + (HIPIMS_NUM_PROBE_CH - HIPIMS_LEGACY_PROBE_CH) * 3) /* 48 */
#define HIPIMS_NUM_REGS (HIPIMS_REG_LEGA_ENABLE + 1) /* 49 */

#define HIPIMS_REG_CH_ENABLE(ch) ((ch) < HIPIMS_LEGACY_PROBE_CH ? \
    HIPIMS_REG_CH_BASE + (ch) * 3 : HIPIMS_REG_EXTRA_CH_BASE + ((ch) - HIPIMS_LEGACY_PROBE_CH) * 3)
#define HIPIMS_REG_CH_DELAY(ch)  (HIPIMS_REG_CH_ENABLE(ch) + 1)
#define HIPIMS_REG_CH_WIDTH(ch)  (HIPIMS_REG_CH_ENABLE(ch) + 2)

/* pulse_gen_pkg.vhd limits — see techdocs/notes/handoff.md. */
#define HIPIMS_TIME_WIDTH_MAX    8388607 /* 2^23-1 raw cycles: period/width field width */
/* Anode deadtime is the addition on top of the hardwired floor, raw cycles
 * (1 LSB = 20 ns); menu and USART accept 0..100. */
#define HIPIMS_TIME_DEADTIME_MAX 100
/* Delays are signed cycles relative to the leg A start with no bias in the
 * register. pulse_gen_pkg.resolve_start_time() adds MARGIN_PRE_CYCLES
 * (25000) and keeps the low 23 bits of the sum, so a delay outside this
 * range wraps to another start time. Older flash may still hold such values;
 * the menu shows them and hipims_sync refuses to start with them. */
#define HIPIMS_TIME_DELAY_MIN    (-25000)
#define HIPIMS_TIME_DELAY_MAX    (HIPIMS_TIME_WIDTH_MAX - 25000) /* 8363607 */
/* The SPI register and flash log store the period without both 500us
 * margins. The LCD displays the full period. */
#define HIPIMS_PERIOD_OFFSET_CYCLES 50000
#define HIPIMS_DEFAULT_PERIOD_CYCLES 500000 /* 10000us total */

/* Shared range check for one writable register (addresses 2..48). Used by the
 * USART SET command before any storage/SPI side effect; the PC GUI and the
 * simulator mirror exactly these limits.
 *   HP0 Period raw: 0..8338607 (the LCD adds HIPIMS_PERIOD_OFFSET_CYCLES),
 *   widths / anode period / anode duration: 0..8388607,
 *   delays: -25000..8363607, binary enables: 0/1, anode deadtime: 0..100. */
static inline bool hipims_spi_value_valid(uint8_t addr, int32_t value)
{
    if (addr < HIPIMS_REG_PERIOD || addr >= HIPIMS_NUM_REGS) return false;
    if (addr == HIPIMS_REG_PERIOD)
        return value >= 0 && value <= HIPIMS_TIME_WIDTH_MAX - HIPIMS_PERIOD_OFFSET_CYCLES;
    if (addr == HIPIMS_REG_LEGA_WIDTH || addr == HIPIMS_REG_LEGB_WIDTH ||
        addr == HIPIMS_REG_ANODE_PERIOD || addr == HIPIMS_REG_ANODE_DURATION)
        return value >= 0 && value <= HIPIMS_TIME_WIDTH_MAX;
    if (addr == HIPIMS_REG_LEGA_ENABLE || addr == HIPIMS_REG_LEGB_ENABLE ||
        addr == HIPIMS_REG_ANODE_ENABLE)
        return value == 0 || value == 1;
    if (addr == HIPIMS_REG_ANODE_DEADTIME)
        return value >= 0 && value <= HIPIMS_TIME_DEADTIME_MAX;
    if (addr == HIPIMS_REG_LEGB_DELAY || addr == HIPIMS_REG_ANODE_DELAY)
        return value >= HIPIMS_TIME_DELAY_MIN && value <= HIPIMS_TIME_DELAY_MAX;
    for (uint8_t ch = 0; ch < HIPIMS_NUM_PROBE_CH; ++ch)
    {
        if (addr == HIPIMS_REG_CH_ENABLE(ch)) return value == 0 || value == 1;
        if (addr == HIPIMS_REG_CH_DELAY(ch))
            return value >= HIPIMS_TIME_DELAY_MIN && value <= HIPIMS_TIME_DELAY_MAX;
        if (addr == HIPIMS_REG_CH_WIDTH(ch))
            return value >= 0 && value <= HIPIMS_TIME_WIDTH_MAX;
    }
    return false;
}

/* Status byte read back over MISO on byte 6 of every frame. */
#define HIPIMS_STATUS_CONFIG_VALID (1u << 5)
#define HIPIMS_STATUS_TEST_ACTIVE  (1u << 6)
#define HIPIMS_STATUS_RUN_ACTIVE   (1u << 7)
#define HIPIMS_STATUS_ACK     (1u << 0)
#define HIPIMS_STATUS_FAULT_A (1u << 1) /* live, not tied to the triggering transaction */
#define HIPIMS_STATUS_FAULT_B (1u << 2)

void hipims_spi_init(void);

/* One CS_N low -> 7-byte frame (addr + 32-bit signed big-endian value +
 * CRC-8) -> dummy byte while reading the status byte back over MISO -> CS_N
 * high. Retries the whole frame up to HIPIMS_SPI_MAX_RETRIES times on NACK.
 * Returns false if the FPGA never ACKed — the resulting state is unknown.
 *
 * By default only NACKed attempts are logged to the debug UART (the happy
 * path, including the periodic status poll, stays silent so it cannot stall
 * the 10ms main loop). Define HIPIMS_DEBUG_SPI_FULL=1 to log every attempt. */
bool hipims_spi_write_reg(uint8_t reg_addr, int32_t value);

/* Status byte from the last completed transaction (ACK, fault and mode bits, or boot signature). */
uint8_t hipims_spi_last_status(void);

/* Diagnostics counters — NACKed individual attempts and whole writes that
 * never ACKed. Monotonic since boot (or since the last clear); surfaced to
 * the operator via the ERRORS menu item. */
uint32_t hipims_spi_nack_count(void);
uint32_t hipims_spi_tx_failures(void);
void hipims_spi_clear_failures(void);

#endif /* HIPIMS_SPI_H */
