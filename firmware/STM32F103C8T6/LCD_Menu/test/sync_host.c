/* Host-only fault injection. Compile with src/hipims_sync.c and -Iinclude. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "hipims_spi.h"
#include "hipims_storage.h"
#include "hipims_sync.h"

static uint8_t state, status;
static bool fresh = true, offline, legacy, uploading, old_spi46, wrote_48;
static unsigned next_addr, starts, polls;
static int pre48_valid = -1, post48_valid = -1;
static int reject = -1;
static int32_t saved = 1;
static int32_t flash[HIPIMS_NUM_REGS];
static int32_t last_value[HIPIMS_NUM_REGS];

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

/* Same substitution as the firmware: an unrepresentable delay is uploaded
 * as a temporary zero (flash keeps the stored value). */
static int32_t uploaded_value(uint8_t addr)
{
    int32_t value = flash[addr];
    if (is_delay_addr(addr) &&
        (value < HIPIMS_TIME_DELAY_MIN || value > HIPIMS_TIME_DELAY_MAX)) return 0;
    return value;
}

int32_t storage_get(uint16_t addr)
{
    if (addr == 0) return saved;
    return addr < HIPIMS_NUM_REGS ? flash[addr] : 0;
}
void storage_set(uint16_t addr, int32_t value)
{
    assert(addr == HIPIMS_REG_ENABLE);
    saved = value;
}
uint8_t hipims_spi_last_status(void) { return status; }

static void reset_fpga(bool reboot)
{
    state = 0;
    fresh = reboot;
    uploading = false;
    wrote_48 = false;
    pre48_valid = post48_valid = -1;
}

bool hipims_spi_write_reg(uint8_t addr, int32_t value)
{
    if (offline || addr == reject) return false;
    if (addr < HIPIMS_NUM_REGS) last_value[addr] = value;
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
    else if (addr == HIPIMS_REG_STATUS)
    {
        ++polls;
        if (next_addr == HIPIMS_REG_LEGA_ENABLE && !wrote_48)
            pre48_valid = (status & HIPIMS_STATUS_CONFIG_VALID) != 0;
        if (wrote_48)
            post48_valid = (status & HIPIMS_STATUS_CONFIG_VALID) != 0;
    }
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
    else if (addr == HIPIMS_REG_LEGA_ENABLE)
    {
        wrote_48 = true;
        if (uploading && next_addr == HIPIMS_REG_LEGA_ENABLE)
        {
            assert(value == uploaded_value(addr));
            next_addr = HIPIMS_NUM_REGS;
            uploading = false;
            state = HIPIMS_STATUS_CONFIG_VALID;
        }
        /* Previous 46-parameter SPI v3 FPGA ignores 48 with an ACK. */
    }
    else if (uploading)
    {
        assert(addr == next_addr && value == uploaded_value(addr));
        ++next_addr;
        if (old_spi46 && next_addr == HIPIMS_REG_LEGA_ENABLE)
        {
            uploading = false;
            state = HIPIMS_STATUS_CONFIG_VALID;
        }
    }
    return true;
}

/* Restore the stub flash and link state to the defaults used by the tests. */
static void host_reset(void)
{
    for (unsigned a = 1; a < HIPIMS_NUM_REGS; ++a) flash[a] = (int32_t)a * 3;
    fresh = true;
    offline = false;
    legacy = false;
    uploading = false;
    old_spi46 = false;
    wrote_48 = false;
    pre48_valid = post48_valid = -1;
    reject = -1;
    state = 0;
    memset(last_value, 0, sizeof last_value);
}

int main(void)
{
    for (unsigned a = 1; a < HIPIMS_NUM_REGS; ++a) flash[a] = (int32_t)a * 3;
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

    /* --- SPI v3 image compatibility around register 48 --- */
    /* Current FPGA: CONFIG_VALID stays 0 after 2..47 and rises after 48. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000;
    hipims_sync_init();
    assert(hipims_sync_ready() && hipims_sync_mode() == ENABLE_OFF);
    assert(pre48_valid == 0 && post48_valid == 1 && wrote_48);

    /* Previous SPI v3 FPGA (46 parameters): it raises CONFIG_VALID after
     * 2..47 and ignores 48 with an ACK. Reject it before writing 48; ready
     * stays 0, no ENABLE=1 is ever sent and a reconfiguration repeats this. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000;
    old_spi46 = true;
    before = starts;
    hipims_sync_init();
    assert(!hipims_sync_ready() && starts == before && !wrote_48);
    assert(pre48_valid == 1);
    hipims_sync_select(ENABLE_ON);
    assert(!hipims_sync_ready() && hipims_sync_mode() == ENABLE_OFF);
    assert(starts == before && !wrote_48);
    unsigned compatible_polls = polls;
    hipims_sync_poll();
    assert(!hipims_sync_ready() && starts == before && polls > compatible_polls);
    assert(last_value[HIPIMS_REG_ENABLE] == 0);

    /* Old STM32 behavior: after 2..47 the current FPGA is still not
     * configured, so its CONFIG_VALID check fails and it cannot start. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000;
    assert(hipims_spi_write_reg(HIPIMS_REG_ENABLE, 0));
    assert(hipims_spi_write_reg(HIPIMS_REG_BOOT_INFO, 0));
    assert(hipims_spi_write_reg(HIPIMS_REG_BEGIN_CONFIG, HIPIMS_BEGIN_CONFIG_KEY));
    for (uint8_t a = HIPIMS_REG_PERIOD; a < HIPIMS_REG_LEGA_ENABLE; ++a)
        assert(hipims_spi_write_reg(a, uploaded_value(a)));
    assert(hipims_spi_write_reg(HIPIMS_REG_STATUS, 0));
    assert((hipims_spi_last_status() & HIPIMS_STATUS_CONFIG_VALID) == 0);
    assert(!wrote_48);

    /* --- delay range: the absolute start time must stay representable --- */
    static const int32_t good_delays[] = { -25000, 0, 8363607 };
    static const int32_t bad_delays[] = { -25001, 8363608, 8380000, 8413607,
                                          INT32_MIN, INT32_MAX };
    const unsigned delay_count = (unsigned)(sizeof k_delay_addrs / sizeof k_delay_addrs[0]);

    for (unsigned d = 0; d < delay_count; ++d)
    {
        for (unsigned v = 0; v < sizeof good_delays / sizeof good_delays[0]; ++v)
        {
            host_reset();
            flash[HIPIMS_REG_PERIOD] = 450000;
            flash[k_delay_addrs[d]] = good_delays[v];
            hipims_sync_init();
            assert(hipims_sync_ready() && hipims_sync_settings_ok());
            before = starts;
            hipims_sync_select(ENABLE_ON);
            assert(hipims_sync_mode() == ENABLE_ON && starts == before + 1);
            hipims_sync_select(ENABLE_OFF);
            assert(hipims_sync_mode() == ENABLE_OFF && hipims_sync_ready());
        }

        for (unsigned v = 0; v < sizeof bad_delays / sizeof bad_delays[0]; ++v)
        {
            host_reset();
            flash[HIPIMS_REG_PERIOD] = 450000;
            flash[k_delay_addrs[d]] = bad_delays[v];
            before = starts;
            hipims_sync_init();
            assert(hipims_sync_ready() && !hipims_sync_settings_ok());
            /* Off configures; the invalid delay goes out as a temporary 0
             * and flash keeps the stored value. */
            assert(last_value[k_delay_addrs[d]] == 0);
            assert(flash[k_delay_addrs[d]] == bad_delays[v]);
            assert(starts == before);
            hipims_sync_select(ENABLE_ON);
            assert(hipims_sync_mode() == ENABLE_OFF && starts == before);
            assert(hipims_sync_ready() && !hipims_sync_settings_ok());
            hipims_sync_select(ENABLE_TEST);
            assert(hipims_sync_mode() == ENABLE_OFF && starts == before);
            assert(hipims_sync_ready() && !hipims_sync_settings_ok());
        }
    }

    /* A running On is stopped and dropped to Off when a delay becomes
     * invalid; fixing it never starts again by itself. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000;
    hipims_sync_init();
    before = starts;
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_ON && starts == before + 1);
    flash[HIPIMS_REG_ANODE_DELAY] = 8380000;
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && !hipims_sync_settings_ok());
    assert(starts == before + 1 && last_value[HIPIMS_REG_ENABLE] == 0);
    assert(hipims_sync_ready() && state == HIPIMS_STATUS_CONFIG_VALID);
    flash[HIPIMS_REG_ANODE_DELAY] = 100;
    hipims_sync_update(HIPIMS_REG_ANODE_DELAY);
    assert(hipims_sync_settings_ok() && last_value[HIPIMS_REG_ANODE_DELAY] == 100);
    assert(hipims_sync_mode() == ENABLE_OFF && starts == before + 1);
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && starts == before + 1);
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_ON && starts == before + 2);
    hipims_sync_select(ENABLE_OFF);

    /* A running or pending Test is cancelled as well. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000;
    hipims_sync_init();
    hipims_sync_select(ENABLE_TEST);
    assert(hipims_sync_mode() == ENABLE_TEST && state == 0xE0);
    before = starts;
    flash[HIPIMS_REG_CH_DELAY(5)] = 8380000;
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && hipims_sync_ready());
    assert(!hipims_sync_settings_ok() && starts == before && state == 0x20);
    flash[HIPIMS_REG_CH_DELAY(5)] = 0;
    hipims_sync_update(HIPIMS_REG_CH_DELAY(5));
    assert(hipims_sync_settings_ok());
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && starts == before);
    hipims_sync_select(ENABLE_TEST);
    assert(hipims_sync_mode() == ENABLE_TEST && state == 0xE0);
    /* Offline: an invalid delay cancels the pending Test; restoring the
     * link reconfigures Off only. */
    before = starts;
    reset_fpga(true);
    offline = true;
    flash[HIPIMS_REG_ANODE_DELAY] = 8380000;
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && !hipims_sync_ready());
    assert(!hipims_sync_settings_ok() && starts == before);
    offline = false;
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && hipims_sync_ready());
    assert(starts == before);

    /* Period changes and reconfiguration with the maximum valid delay. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000; /* full period 500000 cycles */
    flash[HIPIMS_REG_ANODE_DELAY] = 475000; /* start == end of this window */
    hipims_sync_init();
    assert(hipims_sync_settings_ok());
    before = starts;
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_ON && starts == before + 1);
    hipims_sync_select(ENABLE_OFF);
    flash[HIPIMS_REG_PERIOD] = HIPIMS_TIME_WIDTH_MAX - HIPIMS_PERIOD_OFFSET_CYCLES;
    flash[HIPIMS_REG_ANODE_DELAY] = HIPIMS_TIME_DELAY_MAX;
    hipims_sync_update(HIPIMS_REG_PERIOD);
    assert(last_value[HIPIMS_REG_PERIOD] == flash[HIPIMS_REG_PERIOD]);
    hipims_sync_update(HIPIMS_REG_ANODE_DELAY);
    assert(last_value[HIPIMS_REG_ANODE_DELAY] == HIPIMS_TIME_DELAY_MAX);
    reset_fpga(true);
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && hipims_sync_ready());
    assert(last_value[HIPIMS_REG_ANODE_DELAY] == HIPIMS_TIME_DELAY_MAX);
    before = starts;
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_ON && starts == before + 1);

    /* Binary enables: raw flash values are uploaded unchanged; the RTL only
     * enables at exactly 1, and an Off session never starts. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000;
    flash[HIPIMS_REG_LEGB_ENABLE] = 2;
    flash[HIPIMS_REG_CH_ENABLE(3)] = -1;
    flash[HIPIMS_REG_ANODE_ENABLE] = INT32_MAX;
    before = starts;
    hipims_sync_init();
    assert(hipims_sync_ready() && hipims_sync_mode() == ENABLE_OFF);
    assert(hipims_sync_settings_ok() && starts == before);
    assert(last_value[HIPIMS_REG_LEGB_ENABLE] == 2);
    assert(last_value[HIPIMS_REG_CH_ENABLE(3)] == -1);
    assert(last_value[HIPIMS_REG_ANODE_ENABLE] == INT32_MAX);

    /* Corrupted cache between On and reset_fault (no poll, no update): the
     * reset must stop to Off and must not send a new ENABLE=1 front. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000;
    hipims_sync_init();
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_ON && state == 0xA0);
    before = starts;
    flash[HIPIMS_REG_ANODE_DELAY] = 8380000;
    hipims_sync_reset_fault();
    assert(hipims_sync_mode() == ENABLE_OFF && !hipims_sync_ready());
    assert(starts == before && last_value[HIPIMS_REG_ENABLE] == 0);
    assert(!hipims_sync_settings_ok());
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && hipims_sync_ready());
    assert(starts == before && state == HIPIMS_STATUS_CONFIG_VALID);

    /* Re-selecting the current mode is not an early exit around the check. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000;
    hipims_sync_init();
    hipims_sync_select(ENABLE_ON);
    before = starts;
    flash[HIPIMS_REG_CH_DELAY(4)] = 8380000;
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_OFF && hipims_sync_ready());
    assert(starts == before && last_value[HIPIMS_REG_ENABLE] == 0);
    assert(!hipims_sync_settings_ok());

    /* A healthy manual reset still restarts On. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000;
    hipims_sync_init();
    hipims_sync_select(ENABLE_ON);
    before = starts;
    hipims_sync_reset_fault();
    assert(hipims_sync_mode() == ENABLE_ON && hipims_sync_ready());
    assert(starts == before + 1 && state == 0xA0);

    /* Two bad delays: start stays forbidden until the last one is fixed;
     * fixing never starts automatically and the mode stays Off. */
    host_reset();
    flash[HIPIMS_REG_PERIOD] = 450000;
    flash[HIPIMS_REG_ANODE_DELAY] = 8380000;
    flash[HIPIMS_REG_CH_DELAY(0)] = 8413607;
    before = starts;
    hipims_sync_init();
    assert(hipims_sync_ready() && !hipims_sync_settings_ok());
    assert(starts == before);
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_OFF && starts == before);
    flash[HIPIMS_REG_ANODE_DELAY] = 100;
    hipims_sync_update(HIPIMS_REG_ANODE_DELAY);
    assert(!hipims_sync_settings_ok());
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_OFF && starts == before);
    flash[HIPIMS_REG_CH_DELAY(0)] = 0;
    hipims_sync_update(HIPIMS_REG_CH_DELAY(0));
    assert(hipims_sync_settings_ok() && last_value[HIPIMS_REG_CH_DELAY(0)] == 0);
    assert(hipims_sync_mode() == ENABLE_OFF && starts == before);
    hipims_sync_poll();
    assert(hipims_sync_mode() == ENABLE_OFF && starts == before);
    hipims_sync_select(ENABLE_ON);
    assert(hipims_sync_mode() == ENABLE_ON && starts == before + 1);

    puts("PASS: boot, Off/On/Test recovery, watchdog, stale fault reset, 47 failed writes, "
         "legacy FPGA, delay range, invalid settings stop, reset fault guard");
}
