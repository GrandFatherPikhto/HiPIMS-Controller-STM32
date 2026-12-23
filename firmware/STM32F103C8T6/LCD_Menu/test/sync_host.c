/* Host-only fault injection. Compile with src/hipims_sync.c and -Iinclude. */
#include <assert.h>
#include <stdio.h>
#include "hipims_spi.h"
#include "hipims_storage.h"
#include "hipims_sync.h"

static uint8_t state, status;
static bool fresh = true, offline, legacy, uploading;
static unsigned next_addr, starts, polls;
static int reject = -1;
static int32_t saved = 1;

int32_t storage_get(uint16_t addr) { return addr ? addr * 3 : saved; }
void storage_set(uint16_t addr, int32_t value) { assert(addr == 0); saved = value; }
uint8_t hipims_spi_last_status(void) { return status; }

static void reset_fpga(bool reboot)
{
    state = 0;
    fresh = reboot;
    uploading = false;
}

bool hipims_spi_write_reg(uint8_t addr, int32_t value)
{
    if (offline || addr == reject) return false;
    status = state | HIPIMS_STATUS_ACK;
    if (addr == HIPIMS_REG_BOOT_INFO)
        status = legacy ? 1 : (fresh ? HIPIMS_BOOT_FRESH : HIPIMS_BOOT_SEEN);
    else if (addr == HIPIMS_REG_BEGIN_CONFIG)
    {
        assert(value == HIPIMS_BEGIN_CONFIG_KEY);
        reset_fpga(false);
        uploading = true;
        next_addr = 2;
    }
    else if (addr == HIPIMS_REG_STATUS) ++polls;
    else if (addr == HIPIMS_REG_ENABLE)
    {
        if (value == 0) state &= 0x7F;
        else
        {
            assert(state & HIPIMS_STATUS_CONFIG_VALID);
            assert(value == ((state & HIPIMS_STATUS_TEST_ACTIVE) ? HIPIMS_TEST_COMMAND : 1));
            ++starts;
            state |= HIPIMS_STATUS_RUN_ACTIVE;
        }
    }
    else if (addr == HIPIMS_REG_TEST)
    {
        assert(state == HIPIMS_STATUS_CONFIG_VALID);
        if (value == HIPIMS_TEST_COMMAND) state |= HIPIMS_STATUS_TEST_ACTIVE;
    }
    else if (uploading)
    {
        assert(addr == next_addr && value == storage_get(addr));
        if (++next_addr == HIPIMS_NUM_REGS)
        {
            uploading = false;
            state = HIPIMS_STATUS_CONFIG_VALID;
        }
    }
    return true;
}

int main(void)
{
    hipims_sync_init();
    assert(saved == 0 && hipims_sync_ready() && starts == 0 && hipims_sync_reboots() == 0);
    reset_fpga(true);
    hipims_sync_poll();
    assert(hipims_sync_reboots() == 1 && starts == 0 && state == 0x20);
    hipims_sync_select(ENABLE_ON);
    assert(state == 0xA0 && starts == 1);
    for (int i = 0; i < 100; ++i) hipims_sync_poll();
    assert(starts == 1 && polls >= 100);
    reset_fpga(true);
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && starts == 1 && hipims_sync_reboots() == 2);
    hipims_sync_select(ENABLE_TEST);
    assert(state == 0xE0);
    reset_fpga(true);
    offline = true;
    hipims_sync_poll();
    hipims_sync_poll();
    assert(!hipims_sync_ready() && hipims_sync_mode() == ENABLE_TEST);
    offline = false;
    hipims_sync_poll();
    assert(state == 0xE0 && hipims_sync_reboots() == 3);
    reset_fpga(false); /* watchdog */
    hipims_sync_poll();
    assert(state == 0xE0 && hipims_sync_reboots() == 3);
    hipims_sync_select(ENABLE_ON);
    unsigned before = starts;
    reset_fpga(true);
    hipims_sync_reset_fault();
    hipims_sync_poll();
    assert(starts == before && hipims_sync_mode() == ENABLE_OFF);
    for (int i = 2; i < HIPIMS_NUM_REGS; ++i)
    {
        reject = i;
        hipims_sync_select(ENABLE_ON);
        assert(!hipims_sync_ready() && starts == before);
        reject = -1;
        hipims_sync_poll();
        assert(hipims_sync_ready() && state == 0x20);
    }
    hipims_sync_select(ENABLE_ON);
    before = starts;
    offline = true;
    hipims_sync_poll();
    assert(!hipims_sync_ready() && hipims_sync_mode() == ENABLE_OFF);
    offline = false;
    hipims_sync_poll();
    assert(state == 0x20 && starts == before);

    hipims_sync_select(ENABLE_TEST);
    before = starts;
    reset_fpga(true);
    reject = HIPIMS_REG_BEGIN_CONFIG;
    hipims_sync_poll();
    hipims_sync_poll();
    uint32_t observed = hipims_sync_reboots();
    assert(!hipims_sync_ready() && starts == before);
    reject = -1;
    hipims_sync_poll();
    assert(hipims_sync_reboots() == observed && state == 0xE0);
    offline = true;
    hipims_sync_select(ENABLE_OFF);
    offline = false;
    hipims_sync_poll();
    assert(state == 0x20 && hipims_sync_mode() == ENABLE_OFF);
    before = starts;
    legacy = true;
    hipims_sync_select(ENABLE_ON);
    assert(!hipims_sync_ready() && starts == before);
    puts("PASS: boot, Off/On/Test recovery, watchdog, stale fault reset, 46 failed writes, legacy FPGA");
}
