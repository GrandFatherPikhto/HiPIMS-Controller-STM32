#include "hipims_fault.h"

#include "stm32f1xx_ll_bus.h"
#include "stm32f1xx_ll_gpio.h"
#include "stm32f1xx_ll_utils.h"

#include "hipims_spi.h"
#include "hipims_storage.h"

#define FPGA_IRQ_PORT GPIOB
#define FPGA_IRQ_PIN  LL_GPIO_PIN_0

#define FAULT_POLL_DIVIDER 20 /* only actually poll every 20th tick (~10ms cadence -> ~200ms) */

static bool s_fault_a = false;
static bool s_fault_b = false;
static uint16_t s_tick_count = 0;

void hipims_fault_init(void)
{
    LL_APB2_GRP1_EnableClock(LL_APB2_GRP1_PERIPH_GPIOB);
    /* PB0 is connected to the FPGA's IRQ output on v099. */
    LL_GPIO_SetPinMode(FPGA_IRQ_PORT, FPGA_IRQ_PIN, LL_GPIO_MODE_INPUT);
}

void hipims_fault_tick(void)
{
    s_tick_count++;
    if (s_tick_count < FAULT_POLL_DIVIDER)
    {
        return;
    }
    s_tick_count = 0;

    /* A valid frame to an unmapped address reads status without writing. */
    hipims_spi_write_reg(HIPIMS_REG_STATUS, 0);

    uint8_t status = hipims_spi_last_status();
    s_fault_a = (status & HIPIMS_STATUS_FAULT_A) != 0;
    s_fault_b = (status & HIPIMS_STATUS_FAULT_B) != 0;

}

bool hipims_fault_a(void) { return s_fault_a; }
bool hipims_fault_b(void) { return s_fault_b; }

bool hipims_fault_reset(void)
{
    bool ok1 = hipims_spi_write_reg(HIPIMS_REG_ENABLE, 0);
    LL_mDelay(1); /* hold at 0 so the FPGA sees a real edge, not a glitch */
    bool ok2 = hipims_spi_write_reg(HIPIMS_REG_ENABLE, 1);

    if (ok2)
    {
        storage_set(HIPIMS_REG_ENABLE, 1); /* keep the ENABLE menu item in sync with reality */
    }

    return ok1 && ok2;
}
