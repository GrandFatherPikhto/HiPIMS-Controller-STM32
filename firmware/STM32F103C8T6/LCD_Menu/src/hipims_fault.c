#include "hipims_fault.h"

#include "stm32f1xx_ll_bus.h"
#include "stm32f1xx_ll_gpio.h"
#include "stm32f1xx_ll_utils.h"

#include "hipims_spi.h"
#include "hipims_sync.h"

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

    hipims_sync_poll();
    if (!hipims_sync_ready()) return;

    uint8_t status = hipims_spi_last_status();
    s_fault_a = (status & HIPIMS_STATUS_FAULT_A) != 0;
    s_fault_b = (status & HIPIMS_STATUS_FAULT_B) != 0;

}

bool hipims_fault_a(void) { return s_fault_a; }
bool hipims_fault_b(void) { return s_fault_b; }
