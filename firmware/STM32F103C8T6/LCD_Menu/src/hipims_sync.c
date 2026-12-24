#include "hipims_sync.h"
#include "hipims_spi.h"
#include "hipims_storage.h"

#define STATE_BITS (HIPIMS_STATUS_CONFIG_VALID | HIPIMS_STATUS_TEST_ACTIVE | HIPIMS_STATUS_RUN_ACTIVE)

static enable_mode_t mode;
static bool ready;
static uint32_t losses, reboots;
static bool had_session, boot_seen;

/* All signed delay registers: Leg B, CH0..CH11 and the anode channel.
 * resolve_start_time() adds MARGIN_PRE_CYCLES (25 000) and keeps the low 23
 * bits, so a delay outside HIPIMS_TIME_DELAY_MIN..MAX wraps to another start
 * time. Old flash can still contain such values. */
static const uint8_t k_delay_regs[] = {
    HIPIMS_REG_LEGB_DELAY,
    HIPIMS_REG_CH_DELAY(0), HIPIMS_REG_CH_DELAY(1), HIPIMS_REG_CH_DELAY(2),
    HIPIMS_REG_CH_DELAY(3), HIPIMS_REG_CH_DELAY(4), HIPIMS_REG_CH_DELAY(5),
    HIPIMS_REG_CH_DELAY(6), HIPIMS_REG_CH_DELAY(7), HIPIMS_REG_CH_DELAY(8),
    HIPIMS_REG_CH_DELAY(9), HIPIMS_REG_CH_DELAY(10), HIPIMS_REG_CH_DELAY(11),
    HIPIMS_REG_ANODE_DELAY,
};

#define DELAY_REG_COUNT (unsigned)(sizeof k_delay_regs / sizeof k_delay_regs[0])

static bool settings_ok;

static bool is_delay_addr(uint8_t addr)
{
    for (unsigned i = 0; i < DELAY_REG_COUNT; ++i)
    {
        if (k_delay_regs[i] == addr) return true;
    }
    return false;
}

static bool delay_valid(int32_t value)
{
    return value >= HIPIMS_TIME_DELAY_MIN && value <= HIPIMS_TIME_DELAY_MAX;
}

static bool check_delays(void)
{
    settings_ok = true;
    for (unsigned i = 0; i < DELAY_REG_COUNT; ++i)
    {
        if (!delay_valid(storage_get(k_delay_regs[i])))
        {
            settings_ok = false;
            break;
        }
    }
    return settings_ok;
}

/* An unrepresentable delay is never uploaded to the FPGA: a temporary zero
 * is sent instead while flash keeps the stored value for the operator. */
static int32_t upload_value(uint8_t addr)
{
    int32_t value = storage_get(addr);
    if (is_delay_addr(addr) && !delay_valid(value)) return 0;
    return value;
}

/* Invalid settings must not keep a running (or pending) On/Test session:
 * stop the generator and go to Off. Fixing the value never restarts it. */
static void stop_invalid_settings(void)
{
    if (!settings_ok && mode != ENABLE_OFF)
    {
        /* Best effort; if the link is down the FPGA watchdog stops CTL and
         * the next configure(Off) writes ENABLE = 0. */
        (void)hipims_spi_write_reg(HIPIMS_REG_ENABLE, 0);
        ready = false;
        mode = ENABLE_OFF;
    }
}

static uint8_t expected(enable_mode_t target)
{
    return HIPIMS_STATUS_CONFIG_VALID |
           (target == ENABLE_TEST ? HIPIMS_STATUS_TEST_ACTIVE : 0) |
           (target != ENABLE_OFF ? HIPIMS_STATUS_RUN_ACTIVE : 0);
}

/* Status describes the state BEFORE the write. Always read back a
 * transition in a separate transaction. A CRC ACK alone is insufficient. */
static bool check_state(uint8_t state)
{
    return hipims_spi_write_reg(HIPIMS_REG_STATUS, 0) &&
           (hipims_spi_last_status() & STATE_BITS) == state;
}

static void lost(void)
{
    if (ready && losses != UINT32_MAX) ++losses;
    ready = false;
    if (mode != ENABLE_TEST) mode = ENABLE_OFF;
    /* Best effort only. Without SPI the hardware watchdog must stop CTL. */
    hipims_spi_write_reg(HIPIMS_REG_ENABLE, 0);
}

static bool configure(enable_mode_t target)
{
    if (!hipims_spi_write_reg(HIPIMS_REG_ENABLE, 0) ||
        !hipims_spi_write_reg(HIPIMS_REG_BOOT_INFO, 0)) return false;
    uint8_t boot = hipims_spi_last_status();
    if (boot != HIPIMS_BOOT_FRESH && boot != HIPIMS_BOOT_SEEN) return false;
    if (boot == HIPIMS_BOOT_FRESH && had_session && !boot_seen && reboots != UINT32_MAX)
        ++reboots;
    boot_seen = true;
    if (!hipims_spi_write_reg(HIPIMS_REG_BEGIN_CONFIG, HIPIMS_BEGIN_CONFIG_KEY) ||
        !check_state(0)) return false;
    boot_seen = false;
    had_session = true;

    for (uint8_t addr = HIPIMS_REG_PERIOD;
         addr < HIPIMS_REG_LEGA_ENABLE; ++addr)
    {
        if (!hipims_spi_write_reg(addr, upload_value(addr))) return false;
    }
    /* A current FPGA needs address 48 as the last parameter of the session:
     * CONFIG_VALID stays 0 after 2..47 and becomes 1 only after 48. The
     * previous SPI v3 FPGA (46 parameters) already raises CONFIG_VALID after
     * 2..47 and ignores 48 with an ACK. STATUS describes the state before the
     * STATUS write, so this explicit poll distinguishes the two revisions
     * without changing the wire protocol; an old FPGA is rejected before it
     * can ever accept an ENABLE=1. */
    if (!check_state(0)) return false;
    if (!hipims_spi_write_reg(HIPIMS_REG_LEGA_ENABLE,
                              upload_value(HIPIMS_REG_LEGA_ENABLE))) return false;
    if (!check_state(HIPIMS_STATUS_CONFIG_VALID)) return false;

    /* With an unrepresentable delay the session may stay in Off only: do
     * not set REG_TEST and never send the start command. */
    (void)check_delays();
    if (target != ENABLE_OFF && !settings_ok) return false;

    const bool test = target == ENABLE_TEST;
    if (!hipims_spi_write_reg(HIPIMS_REG_TEST, test ? HIPIMS_TEST_COMMAND : 0) ||
        !check_state(HIPIMS_STATUS_CONFIG_VALID |
                     (test ? HIPIMS_STATUS_TEST_ACTIVE : 0))) return false;

    if (target == ENABLE_OFF) return true;
    return hipims_spi_write_reg(HIPIMS_REG_ENABLE, test ? HIPIMS_TEST_COMMAND : 1) &&
           check_state(expected(target));
}

void hipims_sync_init(void)
{
    mode = ENABLE_OFF;
    ready = false;
    losses = reboots = 0;
    had_session = boot_seen = false;
    storage_set(HIPIMS_REG_ENABLE, 0); /* retire persisted On from v2 */
    (void)check_delays();
    ready = configure(ENABLE_OFF);
}

void hipims_sync_select(enable_mode_t requested)
{
    /* Refresh validity before the early exit: corrupted settings must stop
     * the active mode even when the same mode is selected again. */
    (void)check_delays();
    stop_invalid_settings();
    if (ready && requested == mode) return;
    /* An unsuccessful manual switch must cancel even a pending Test. */
    mode = ENABLE_OFF;
    if (requested != ENABLE_OFF && !settings_ok)
    {
        /* Refuse the start, keeping a healthy Off session so the operator
         * can fix the delay. Fixing it does not start anything by itself. */
        ready = configure(ENABLE_OFF);
        if (!ready) lost();
        return;
    }
    if (!configure(requested))
    {
        lost();
        return;
    }
    mode = requested;
    ready = true;
}

void hipims_sync_poll(void)
{
    (void)check_delays();
    stop_invalid_settings();
    if (ready)
    {
        if (check_state(expected(mode))) return;
        lost();
    }
    /* No automatic route to On, even after an intermittent NACK. */
    ready = configure(mode == ENABLE_TEST ? ENABLE_TEST : ENABLE_OFF);
    if (!ready) lost();
}

void hipims_sync_update(uint8_t addr)
{
    (void)check_delays();
    stop_invalid_settings();
    if (!ready || addr < HIPIMS_REG_PERIOD || addr >= HIPIMS_NUM_REGS) return;
    if (!hipims_spi_write_reg(addr, upload_value(addr)) ||
        (hipims_spi_last_status() & STATE_BITS) != expected(mode)) lost();
}

void hipims_sync_reset_fault(void)
{
    /* Never send a new ENABLE=1 front from a corrupted cache: re-check the
     * delays and stop to Off first (stop_invalid_settings writes ENABLE=0
     * and clears ready/mode, so the early return below applies). */
    (void)check_delays();
    stop_invalid_settings();
    if (!ready || mode != ENABLE_ON) return;
    /* A stale Errors screen must not acknowledge a lost session. */
    if (!check_state(expected(ENABLE_ON)) ||
        !hipims_spi_write_reg(HIPIMS_REG_ENABLE, 0) ||
        !check_state(expected(ENABLE_OFF)) ||
        !hipims_spi_write_reg(HIPIMS_REG_ENABLE, 1) ||
        !check_state(expected(ENABLE_ON))) lost();
}

void hipims_sync_precommit_check(void)
{
    (void)check_delays();
    stop_invalid_settings();
}

enable_mode_t hipims_sync_mode(void) { return mode; }
bool hipims_sync_ready(void) { return ready; }
bool hipims_sync_settings_ok(void) { return settings_ok; }
uint32_t hipims_sync_losses(void) { return losses; }
uint32_t hipims_sync_reboots(void) { return reboots; }
