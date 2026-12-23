#include <assert.h>
#include <stdio.h>
#include "hipims_menu_glue.h"
#include "hipims_spi.h"
#include "menu_config.h"
#include "menu_context.h"

static menu_node_config_t configs[MENU_ID_COUNT];
static menu_context_t ctx;
static int32_t shown, persisted;
static int writes, fail_at = -1;
static struct { uint8_t reg; int32_t val; } frames[64];

menu_context_t *menu_data_get_context(void) { return &ctx; }
int32_t menu_get_int32(menu_context_t *c, menu_id_t id) { return shown; }
void menu_set_int32(menu_context_t *c, menu_id_t id, int32_t value) { if (id == MENU_ID_ENABLE) shown = value; }
void storage_set(uint16_t addr, int32_t value) { if (addr == HIPIMS_REG_ENABLE) persisted = value; }
int32_t storage_get(uint16_t addr) { return addr == HIPIMS_REG_ENABLE ? persisted : 0; }
bool hipims_spi_write_reg(uint8_t addr, int32_t value)
{
    frames[writes].reg = addr;
    frames[writes].val = value;
    return writes++ != fail_at;
}
static void select_mode(int32_t value)
{
    writes = 0;
    shown = value;
    hipims_on_value_changed(&ctx, MENU_ID_ENABLE, MENU_EVENT_CHANGE_VALUE);
    assert(writes == 0);
    hipims_on_value_changed(&ctx, MENU_ID_ENABLE, MENU_EVENT_STOP_EDIT);
}
static void check_frame(int i, uint8_t addr, int32_t value)
{
    assert(frames[i].reg == addr && frames[i].val == value);
}

int main(void)
{
    ctx.configs = configs;
    hipims_menu_glue_load_from_storage();
    assert(shown == 0);
    select_mode(1);
    assert(writes == 3 && shown == 1 && persisted == 1);
    check_frame(0, HIPIMS_REG_ENABLE, 0);
    check_frame(1, HIPIMS_REG_TEST, 0);
    check_frame(2, HIPIMS_REG_ENABLE, 1);

    select_mode(2);
    assert(writes == 3 && shown == 2 && persisted == 0);
    check_frame(0, HIPIMS_REG_ENABLE, 0);
    check_frame(1, HIPIMS_REG_TEST, HIPIMS_TEST_COMMAND);
    check_frame(2, HIPIMS_REG_ENABLE, 1);
    writes = 0;
    hipims_menu_glue_resend_all();
    for (int i = 0; i < writes; ++i) assert(frames[i].reg >= HIPIMS_REG_PERIOD);

    select_mode(1);
    assert(writes == 3 && shown == 1 && persisted == 1);
    check_frame(0, HIPIMS_REG_ENABLE, 0);
    check_frame(1, HIPIMS_REG_TEST, 0);
    check_frame(2, HIPIMS_REG_ENABLE, 1);

    fail_at = 1;
    select_mode(2);
    assert(writes == 3 && shown == 0 && persisted == 0);
    check_frame(2, HIPIMS_REG_ENABLE, 0);

    fail_at = -1;
    select_mode(2);
    assert(shown == 2);
    hipims_menu_glue_load_from_storage();
    assert(shown == 0 && persisted == 0);
    puts("Enable mode transitions, failed ACK and reboot tested.");
}
void menu_update(void) {}
char *menu_title_buf(void) { return ""; }
char *menu_value_buf(void) { return ""; }
bool menu_ack_redraw(void) { return false; }
void menu_draw_pad_marker(menu_context_t *c) {}
bool hipims_fault_a(void) { return false; }
bool hipims_fault_b(void) { return false; }
bool hipims_fault_reset(void) { return false; }
void lcd1602_set_cursor(uint8_t col, uint8_t row) {}
void lcd1602_print(const char *str) {}
uint32_t hipims_spi_tx_failures(void) { return 0; }
void hipims_spi_clear_failures(void) {}
