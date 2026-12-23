/* Host-side check of hipims_menu_glue.c against the current SPI v3 glue.
 *
 * Enable no longer emits REG_ENABLE/REG_TEST frames from the glue: the glue
 * delegates the mode switch to hipims_sync_select() and mirrors the resulting
 * mode back into the menu. Ordinary leaves are stored and forwarded with the
 * period offset applied, and load_from_storage() adds the same offset back
 * while always starting in Off.
 *
 * Build with check.cmd (compiles this file together with
 * firmware/STM32F103C8T6/LCD_Menu/src/hipims_menu_glue.c). */
#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "hipims_menu_glue.h"
#include "hipims_spi.h"
#include "hipims_sync.h"
#include "menu.h"
#include "menu_config.h"
#include "menu_context.h"
#include "menu_value_access.h"

static menu_node_config_t configs[MENU_ID_COUNT];
static menu_context_t ctx;
static int32_t menu_values[MENU_ID_COUNT];
static int32_t stored[HIPIMS_NUM_REGS];

static uint8_t sync_update_addr;
static int sync_updates;
static int sync_selects;
static enable_mode_t sync_mode = ENABLE_OFF;
static enable_mode_t sync_selected = ENABLE_OFF;
static bool sync_accept = true;

static int storage_writes;
static uint16_t storage_addr;
static int32_t storage_value;

menu_context_t *menu_data_get_context(void) { return &ctx; }

int32_t menu_get_int32(menu_context_t *c, menu_id_t id)
{
    (void)c;
    return menu_values[id];
}

void menu_set_int32(menu_context_t *c, menu_id_t id, int32_t value)
{
    (void)c;
    menu_values[id] = value;
}

void menu_set_dirty(void) {}
void menu_update(void) {}
char *menu_title_buf(void) { return ""; }
char *menu_value_buf(void) { return ""; }
bool menu_ack_redraw(void) { return false; }
void menu_draw_pad_marker(menu_context_t *c) { (void)c; }

void storage_set(uint16_t addr, int32_t value)
{
    if (addr < HIPIMS_NUM_REGS) { stored[addr] = value; }
    storage_addr = addr;
    storage_value = value;
    storage_writes++;
}

int32_t storage_get(uint16_t addr)
{
    return addr < HIPIMS_NUM_REGS ? stored[addr] : 0;
}

void hipims_sync_select(enable_mode_t requested)
{
    sync_selects++;
    sync_selected = requested;
    if (sync_accept) { sync_mode = requested; }
}

void hipims_sync_update(uint8_t addr)
{
    sync_update_addr = addr;
    sync_updates++;
}

enable_mode_t hipims_sync_mode(void) { return sync_mode; }
bool hipims_sync_ready(void) { return true; }
uint32_t hipims_sync_losses(void) { return 0; }
uint32_t hipims_sync_reboots(void) { return 0; }
void hipims_sync_reset_fault(void) {}

bool hipims_fault_a(void) { return false; }
bool hipims_fault_b(void) { return false; }
uint32_t hipims_spi_tx_failures(void) { return 0; }
void hipims_spi_clear_failures(void) {}

bool lcd1602_frame_ok(void) { return true; }
bool lcd1602_recover(void) { return true; }
void lcd1602_set_cursor(uint8_t col, uint8_t row) { (void)col; (void)row; }
void lcd1602_print(const char *str) { (void)str; }

static void reset_counters(void)
{
    sync_updates = 0;
    sync_selects = 0;
    storage_writes = 0;
    sync_mode = ENABLE_OFF;
    sync_selected = ENABLE_OFF;
    sync_accept = true;
}

int main(void)
{
    ctx.configs = configs;
    configs[MENU_ID_ENABLE].tag = HIPIMS_REG_ENABLE;
    configs[MENU_ID_PERIOD].tag = HIPIMS_REG_PERIOD;
    configs[MENU_ID_LEG_A_WIDTH].tag = HIPIMS_REG_LEGA_WIDTH;

    /* Enable: only a finished edit reaches hipims_sync; the shown value is
     * whatever mode the sync layer reports back. */
    reset_counters();
    menu_values[MENU_ID_ENABLE] = ENABLE_TEST;
    hipims_on_value_changed(&ctx, MENU_ID_ENABLE, MENU_EVENT_CHANGE_VALUE);
    assert(sync_selects == 0);
    hipims_on_value_changed(&ctx, MENU_ID_ENABLE, MENU_EVENT_STOP_EDIT);
    assert(sync_selects == 1 && sync_selected == ENABLE_TEST);
    assert(menu_values[MENU_ID_ENABLE] == ENABLE_TEST);

    /* A refused switch (failed SPI session) must fall back to Off on screen. */
    reset_counters();
    sync_accept = false;
    menu_values[MENU_ID_ENABLE] = ENABLE_ON;
    hipims_on_value_changed(&ctx, MENU_ID_ENABLE, MENU_EVENT_STOP_EDIT);
    assert(sync_selects == 1 && sync_selected == ENABLE_ON);
    assert(menu_values[MENU_ID_ENABLE] == ENABLE_OFF);

    /* Period: shown as the full period, stored/forwarded without the margins. */
    reset_counters();
    menu_values[MENU_ID_PERIOD] = 500000;
    hipims_on_value_changed(&ctx, MENU_ID_PERIOD, MENU_EVENT_STOP_EDIT);
    assert(storage_writes == 1 && storage_addr == HIPIMS_REG_PERIOD);
    assert(storage_value == 500000 - HIPIMS_PERIOD_OFFSET_CYCLES);
    assert(sync_updates == 1 && sync_update_addr == HIPIMS_REG_PERIOD);

    /* Ordinary leaf: raw cycles go to the register address from the tag. */
    reset_counters();
    menu_values[MENU_ID_LEG_A_WIDTH] = 5000;
    hipims_on_value_changed(&ctx, MENU_ID_LEG_A_WIDTH, MENU_EVENT_STOP_EDIT);
    assert(storage_writes == 1 && storage_addr == HIPIMS_REG_LEGA_WIDTH);
    assert(storage_value == 5000);
    assert(sync_updates == 1 && sync_update_addr == HIPIMS_REG_LEGA_WIDTH);

    /* Out-of-range tag is ignored instead of hitting a wrong register. */
    configs[MENU_ID_ERRORS].tag = HIPIMS_NUM_REGS;
    reset_counters();
    hipims_on_value_changed(&ctx, MENU_ID_ERRORS, MENU_EVENT_STOP_EDIT);
    assert(storage_writes == 0 && sync_updates == 0);

    /* Load from flash: period gets the offset back; a stale stored Enable
     * (v2 era) is ignored and the menu starts in Off. */
    memset(menu_values, 0, sizeof(menu_values));
    memset(stored, 0, sizeof(stored));
    stored[HIPIMS_REG_PERIOD] = 450000;
    stored[HIPIMS_REG_LEGA_WIDTH] = 5000;
    stored[HIPIMS_REG_ENABLE] = 1;
    sync_mode = ENABLE_OFF;
    hipims_menu_glue_load_from_storage();
    assert(menu_values[MENU_ID_ENABLE] == ENABLE_OFF);
    assert(menu_values[MENU_ID_PERIOD] == 500000);
    assert(menu_values[MENU_ID_LEG_A_WIDTH] == 5000);

    puts("SPI v3 glue: Enable delegation, period offset and storage load passed.");
    return 0;
}
