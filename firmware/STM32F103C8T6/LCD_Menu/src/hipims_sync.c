#include "hipims_sync.h"
#include "hipims_spi.h"
#include "hipims_storage.h"

#define STATE_BITS (HIPIMS_STATUS_CONFIG_VALID | HIPIMS_STATUS_TEST_ACTIVE | HIPIMS_STATUS_RUN_ACTIVE)

static enable_mode_t mode;
static bool ready;
static uint32_t losses, reboots;
static bool had_session, boot_seen;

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

    for (uint8_t addr = HIPIMS_REG_PERIOD; addr < HIPIMS_NUM_REGS; ++addr)
    {
        if (!hipims_spi_write_reg(addr, storage_get(addr))) return false;
    }
    if (!check_state(HIPIMS_STATUS_CONFIG_VALID)) return false;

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
    ready = configure(ENABLE_OFF);
}

void hipims_sync_select(enable_mode_t requested)
{
    if (ready && requested == mode) return;
    /* An unsuccessful manual switch must cancel even a pending Test. */
    mode = ENABLE_OFF;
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
    if (!ready || addr < HIPIMS_REG_PERIOD || addr >= HIPIMS_NUM_REGS) return;
    if (!hipims_spi_write_reg(addr, storage_get(addr)) ||
        (hipims_spi_last_status() & STATE_BITS) != expected(mode)) lost();
}

void hipims_sync_reset_fault(void)
{
    if (!ready || mode != ENABLE_ON) return;
    /* A stale Errors screen must not acknowledge a lost session. */
    if (!check_state(expected(ENABLE_ON)) ||
        !hipims_spi_write_reg(HIPIMS_REG_ENABLE, 0) ||
        !check_state(expected(ENABLE_OFF)) ||
        !hipims_spi_write_reg(HIPIMS_REG_ENABLE, 1) ||
        !check_state(expected(ENABLE_ON))) lost();
}

enable_mode_t hipims_sync_mode(void) { return mode; }
bool hipims_sync_ready(void) { return ready; }
uint32_t hipims_sync_losses(void) { return losses; }
uint32_t hipims_sync_reboots(void) { return reboots; }
