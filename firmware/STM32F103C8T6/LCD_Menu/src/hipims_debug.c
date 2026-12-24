#include "hipims_debug.h"

#include <string.h>

#include "hipims_uart.h"
#include "stm32f1xx_ll_bus.h"
#include "stm32f1xx_ll_gpio.h"
#include "stm32f1xx_ll_usart.h"

/* USART1 default pins, no AFIO remap. The same port carries the binary host
 * protocol (RX in hipims_uart.c); debug text is queued into the protocol TX
 * ring instead of writing DR directly, so it is non-blocking and cannot split
 * a protocol frame. */
#define DEBUG_USART   USART1
#define DEBUG_PORT    GPIOA
#define DEBUG_TX_PIN  LL_GPIO_PIN_9
#define DEBUG_RX_PIN  LL_GPIO_PIN_10

void debug_init(void)
{
    LL_APB2_GRP1_EnableClock(LL_APB2_GRP1_PERIPH_GPIOA | LL_APB2_GRP1_PERIPH_AFIO | LL_APB2_GRP1_PERIPH_USART1);

    LL_GPIO_SetPinMode(DEBUG_PORT, DEBUG_TX_PIN, LL_GPIO_MODE_ALTERNATE);
    LL_GPIO_SetPinSpeed(DEBUG_PORT, DEBUG_TX_PIN, LL_GPIO_SPEED_FREQ_HIGH);
    LL_GPIO_SetPinOutputType(DEBUG_PORT, DEBUG_TX_PIN, LL_GPIO_OUTPUT_PUSHPULL);

    LL_GPIO_SetPinMode(DEBUG_PORT, DEBUG_RX_PIN, LL_GPIO_MODE_FLOATING);

    LL_USART_InitTypeDef init;
    LL_USART_StructInit(&init);
    init.BaudRate           = 115200;
    init.DataWidth          = LL_USART_DATAWIDTH_8B;
    init.StopBits           = LL_USART_STOPBITS_1;
    init.Parity             = LL_USART_PARITY_NONE;
    init.TransferDirection  = LL_USART_DIRECTION_TX_RX;
    init.HardwareFlowControl = LL_USART_HWCONTROL_NONE;
    init.OverSampling       = LL_USART_OVERSAMPLING_16;
    LL_USART_Init(DEBUG_USART, &init);

    LL_USART_ConfigAsyncMode(DEBUG_USART);
    LL_USART_Enable(DEBUG_USART);
}

static void debug_putc(char c)
{
    uint8_t b = (uint8_t)c;
    hipims_uart_write_raw(&b, 1);
}

void debug_str(const char *s)
{
    hipims_uart_write_raw((const uint8_t *)s, (unsigned)strlen(s));
}

void debug_hex8(uint8_t v)
{
    static const char hex[] = "0123456789ABCDEF";
    debug_putc(hex[v >> 4]);
    debug_putc(hex[v & 0x0F]);
}

void debug_newline(void)
{
    debug_str("\r\n");
}
