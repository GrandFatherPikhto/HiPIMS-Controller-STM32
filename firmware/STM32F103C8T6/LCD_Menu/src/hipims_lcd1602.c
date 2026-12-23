#include <stddef.h>
#include "hipims_lcd1602.h"
#include "hipims_debug.h"

#include "stm32f1xx_ll_bus.h"
#include "stm32f1xx_ll_gpio.h"
#include "stm32f1xx_ll_i2c.h"
#include "stm32f1xx_ll_utils.h"

/* Common PCF8574 "IIC/I2C 1602" backpack: address 0x27 (PCF8574T, all address
 * pins pulled up), bit map RS=P0 RW=P1 EN=P2 BL=P3 D4..D7=P4..P7. Read the
 * HD44780 address counter at startup to verify the LCD behind the expander. */
#define LCD_I2C_ADDR   0x27
#define LCD_BIT_RS     (1U << 0)
#define LCD_BIT_RW     (1U << 1)
#define LCD_BIT_EN     (1U << 2)
#define LCD_BIT_BL     (1U << 3)

static bool failed;

/* SysTick runs at 1 ms before the LCD starts. No interrupt is required. */
static bool wait_flag(volatile uint32_t *reg, uint32_t mask, uint32_t expected)
{
    unsigned ticks = 5;
    (void)SysTick->CTRL;
    while ((*reg & mask) != expected)
    {
        if (I2C1->SR1 & (I2C_SR1_AF | I2C_SR1_BERR | I2C_SR1_ARLO | I2C_SR1_OVR))
            return false;
        if ((SysTick->CTRL & SysTick_CTRL_COUNTFLAG_Msk) && --ticks == 0)
            return false;
    }
    return true;
}

static void i2c1_byte(uint8_t data, uint8_t *rx)
{
    uint32_t status;
    if (failed) return;
    if (!wait_flag(&I2C1->SR2, I2C_SR2_BUSY, 0)) goto error;

    LL_I2C_GenerateStartCondition(I2C1);
    if (!wait_flag(&I2C1->SR1, I2C_SR1_SB, I2C_SR1_SB)) goto error;

    LL_I2C_TransmitData8(I2C1, (uint8_t)(LCD_I2C_ADDR << 1) | (rx != NULL));
    if (!wait_flag(&I2C1->SR1, I2C_SR1_ADDR, I2C_SR1_ADDR)) goto error;
    if (rx)
    {
        /* STM32F1 master, single-byte receive: NACK before clearing ADDR. */
        LL_I2C_AcknowledgeNextData(I2C1, LL_I2C_NACK);
        LL_I2C_ClearFlag_ADDR(I2C1);
        LL_I2C_GenerateStopCondition(I2C1);
        if (!wait_flag(&I2C1->SR1, I2C_SR1_RXNE, I2C_SR1_RXNE)) goto error;
        *rx = LL_I2C_ReceiveData8(I2C1);
        if (!wait_flag(&I2C1->SR2, I2C_SR2_BUSY, 0)) goto error;
        LL_I2C_AcknowledgeNextData(I2C1, LL_I2C_ACK);
        return;
    }
    LL_I2C_ClearFlag_ADDR(I2C1);

    if (!wait_flag(&I2C1->SR1, I2C_SR1_TXE, I2C_SR1_TXE)) goto error;
    LL_I2C_TransmitData8(I2C1, data);

    if (!wait_flag(&I2C1->SR1, I2C_SR1_BTF, I2C_SR1_BTF)) goto error;
    LL_I2C_GenerateStopCondition(I2C1);
    if (wait_flag(&I2C1->SR2, I2C_SR2_BUSY, 0)) return;

error:
    status = I2C1->SR1;
    failed = true;
    if (I2C1->SR2 & I2C_SR2_MSL) LL_I2C_GenerateStopCondition(I2C1);
    debug_str("LCD I2C SR1 low byte: ");
    debug_hex8((uint8_t)status);
    debug_str(" high: ");
    debug_hex8((uint8_t)(status >> 8));
    debug_newline();
}

static void i2c1_init(void)
{
    LL_APB2_GRP1_EnableClock(LL_APB2_GRP1_PERIPH_GPIOB);
    LL_APB1_GRP1_EnableClock(LL_APB1_GRP1_PERIPH_I2C1);

    LL_I2C_Disable(I2C1);
    const uint32_t scl = LL_GPIO_PIN_6, sda = LL_GPIO_PIN_7;
    LL_GPIO_SetOutputPin(GPIOB, scl | sda);
    LL_GPIO_InitTypeDef pins = {
        .Pin = scl | sda, .Mode = LL_GPIO_MODE_OUTPUT,
        .Speed = LL_GPIO_SPEED_FREQ_HIGH, .OutputType = LL_GPIO_OUTPUT_OPENDRAIN,
        .Pull = LL_GPIO_PULL_UP
    };
    LL_GPIO_Init(GPIOB, &pins);
    LL_mDelay(1);
    /* Release a slave interrupted mid-byte, then exercise both lines
     * in the order specified by STM32F103 erratum ES096 (stuck BUSY). */
    for (unsigned i = 0; i < 9 && !LL_GPIO_IsInputPinSet(GPIOB, sda); ++i)
    {
        LL_GPIO_ResetOutputPin(GPIOB, scl);
        LL_mDelay(1);
        LL_GPIO_SetOutputPin(GPIOB, scl);
        LL_mDelay(1);
    }
    LL_GPIO_ResetOutputPin(GPIOB, sda);
    LL_mDelay(1);
    LL_GPIO_ResetOutputPin(GPIOB, scl);
    LL_mDelay(1);
    LL_GPIO_SetOutputPin(GPIOB, scl);
    LL_mDelay(1);
    LL_GPIO_SetOutputPin(GPIOB, sda);
    LL_mDelay(1);
    pins.Mode = LL_GPIO_MODE_ALTERNATE;
    LL_GPIO_Init(GPIOB, &pins);
    LL_I2C_EnableReset(I2C1);
    LL_I2C_DisableReset(I2C1);

    LL_I2C_InitTypeDef init;
    LL_I2C_StructInit(&init);
    init.PeripheralMode  = LL_I2C_MODE_I2C;
    init.ClockSpeed      = 100000;
    init.DutyCycle       = LL_I2C_DUTYCYCLE_2;
    init.OwnAddress1     = 0;
    init.TypeAcknowledge = LL_I2C_ACK;
    init.OwnAddrSize     = LL_I2C_OWNADDRESS1_7BIT;
    LL_I2C_Init(I2C1, &init);

    LL_I2C_Enable(I2C1);
}

/* nibble must already be positioned in bits 4..7. */
static void lcd_write4(uint8_t nibble, uint8_t rs)
{
    uint8_t data = (nibble & 0xF0) | LCD_BIT_BL | (rs ? LCD_BIT_RS : 0);
    /* Establish RS, RW and data before the rising edge of EN. */
    i2c1_byte(data, NULL);
    i2c1_byte(data | LCD_BIT_EN, NULL);
    i2c1_byte(data, NULL);
}

static void lcd_send(uint8_t value, uint8_t rs)
{
    lcd_write4(value & 0xF0, rs);
    lcd_write4((uint8_t)(value << 4), rs);
    LL_mDelay(1);
}

#define lcd_command(cmd) lcd_send((cmd), 0)
#define lcd_data(d)      lcd_send((d), 1)

static uint8_t lcd_read_status(void)
{
    /* Release D4..D7 on the quasi-bidirectional PCF8574 before asserting RW. */
    const uint8_t pins = 0xF0 | LCD_BIT_BL | LCD_BIT_RW;
    uint8_t hi = 0, lo = 0;
    i2c1_byte(pins, NULL);
    i2c1_byte(pins | LCD_BIT_EN, NULL);
    i2c1_byte(0, &hi);
    i2c1_byte(pins, NULL);
    i2c1_byte(pins | LCD_BIT_EN, NULL);
    i2c1_byte(0, &lo);
    i2c1_byte(pins, NULL);
    i2c1_byte(LCD_BIT_BL, NULL);
    return (hi & 0xF0) | (lo >> 4);
}

static void lcd_start(void)
{
    failed = false;
    i2c1_init();

    /* PCF8574 powers up with EN and RW high. Establish idle first. */
    i2c1_byte(LCD_BIT_BL, NULL);
    if (failed) return;
    LL_mDelay(5);

    /* Classic 4-bit init sequence (HD44780 datasheet, "Initializing by
     * instruction"): three raw 0x3 nibbles, then switch to 4-bit mode. */
    lcd_write4(0x30, 0);
    LL_mDelay(5);
    lcd_write4(0x30, 0);
    LL_mDelay(1);
    lcd_write4(0x30, 0);
    LL_mDelay(1);
    lcd_write4(0x20, 0);
    LL_mDelay(1);

    lcd_command(0x28); /* function set: 4-bit, 2 lines, 5x8 font */
    lcd_command(0x08); /* display off */
    lcd1602_clear();
    lcd_command(0x06); /* entry mode: increment, no shift */
    lcd_command(0xC5);
    uint8_t row2 = lcd_read_status();
    lcd_command(0x8A);
    uint8_t row1 = lcd_read_status();
    debug_str("LCD AC ");
    debug_hex8(row2);
    debug_str(" ");
    debug_hex8(row1);
    if (failed || row2 != 0x45 || row1 != 0x0A)
    {
        failed = true;
        debug_str(" retry\r\n");
        return;
    }
    debug_str(" OK\r\n");
    lcd_command(0x80);
    lcd_command(0x0C); /* display on, cursor off, blink off */
}

/* Called once per menu tick before drawing. The previous full frame ends
 * after 16 characters at DDRAM 0x40, even if the LCD has not changed. */
bool lcd1602_frame_ok(void)
{
    static unsigned ticks;
    if (failed) return false;
    if (++ticks >= 100)
    {
        ticks = 0;
        uint8_t address = lcd_read_status();
        if (failed || address != 0x50)
        {
            debug_str("LCD frame AC ");
            debug_hex8(address);
            debug_str(" expected 50, reinit\r\n");
            failed = true;
        }
    }
    return !failed;
}

bool lcd1602_recover(void)
{
    /* One attempt per ~0.5 s at the nominal 10 ms menu tick. */
    static unsigned cooldown;
    if (cooldown) {
        --cooldown;
        return false;
    }
    lcd_start();
    if (failed) cooldown = 50;
    return !failed;
}

void lcd1602_init(void)
{
    /* Keep startup gated on a working panel, as before. Retry the whole
     * handshake since a failed write may leave a half-transferred byte. */
    do {
        LL_mDelay(250);
        lcd_start();
    } while (failed);
}

void lcd1602_clear(void)
{
    lcd_command(0x01);
    LL_mDelay(2);
}

void lcd1602_set_cursor(uint8_t col, uint8_t row)
{
    static const uint8_t row_offset[2] = { 0x00, 0x40 };
    lcd_command((uint8_t)(0x80 | (row_offset[row & 1u] + col)));
}

void lcd1602_print(const char *str)
{
    while (*str)
    {
        lcd_data((uint8_t)*str++);
    }
}
