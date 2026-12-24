#include "hipims_menu_glue.h"

#include <string.h>

#include "hipims_menu.h"

#include "hipims_fault.h"
#include "hipims_lcd1602.h"
#include "hipims_spi.h"
#include "hipims_storage.h"
#include "hipims_sync.h"

/* ---------------------------------------------------------------------------
 * Menu hooks (declared in hipims_menu.h)
 * ------------------------------------------------------------------------- */

/* The 14 signed delay registers checked by hipims_sync.c (Leg B, CH0..CH11,
 * anode). The menu keeps a RAM copy of the stored values; every register-backed
 * leaf is aligned with storage_get() so a corrupted cache or an external USART
 * write cannot show or commit a stale value. */
static bool is_delay_tag(uint8_t tag)
{
    if (tag == HIPIMS_REG_LEGB_DELAY || tag == HIPIMS_REG_ANODE_DELAY)
    {
        return true;
    }
    for (uint8_t ch = 0; ch < HIPIMS_NUM_PROBE_CH; ++ch)
    {
        if (tag == (uint8_t)HIPIMS_REG_CH_DELAY(ch)) { return true; }
    }
    return false;
}

/* Items whose value is not a plain storage register: branches/actions and the
 * live mode registers owned by hipims_sync.c. */
static bool menu_tag_skip(uint8_t tag)
{
    return tag == HIPIMS_MENU_NO_TAG || tag == HIPIMS_REG_ENABLE ||
           tag == HIPIMS_REG_TEST || tag >= HIPIMS_NUM_REGS;
}

/* The FPGA register/flash store the period without the two 500 us margins;
 * the menu displays the full period. */
static int32_t menu_display_value(uint8_t tag, int32_t stored)
{
    if (tag == HIPIMS_REG_PERIOD)
    {
        return stored + HIPIMS_PERIOD_OFFSET_CYCLES;
    }
    return stored;
}

/* Out-of-range data (old/corrupt flash) must never promote an Enable choice
 * to an active one: anything except exactly 0/1 reads as Off. */
static int32_t menu_choice_normalize(int32_t stored)
{
    return (stored == 0 || stored == 1) ? stored : 0;
}

static bool menu_item_is_choice(uint8_t item)
{
    hipims_menu_info_t info;
    return hipims_menu_item_info(item, &info) && info.kind == HIPIMS_MENU_CHOICE;
}

static int32_t menu_item_stored_display(uint8_t item, uint8_t tag, int32_t *raw_out)
{
    int32_t raw = storage_get(tag);
    if (raw_out != NULL) { *raw_out = raw; }
    int32_t display = menu_display_value(tag, raw);
    if (menu_item_is_choice(item))
    {
        display = menu_choice_normalize(display);
    }
    return display;
}

/* An edit starts from the stored value even if the RAM copy became stale
 * right before the first rotation and no draw/tick refreshed it yet. */
int32_t hipims_menu_on_read_value(uint8_t item, int32_t value)
{
    uint8_t tag = hipims_menu_tag(item);
    if (menu_tag_skip(tag))
    {
        return value;
    }
    return menu_item_stored_display(item, tag, NULL);
}

/* Each register-backed leaf commits only when the operator exits edit mode.
 * Policy when storage changed behind the open editor: an untouched draft
 * (changed == false) follows storage_get(), a draft changed by the operator
 * stays and is written on confirm. Old flash with an invalid Enable (not 0/1)
 * still displays Off and is normalised to 0 on confirm. */
void hipims_menu_on_commit(uint8_t item, int32_t value, bool changed)
{
    uint8_t reg_addr = hipims_menu_tag(item);
    if (reg_addr == HIPIMS_MENU_NO_TAG || reg_addr >= HIPIMS_NUM_REGS) { return; }

    if (item == HIPIMS_MENU_ITEM_ENABLE)
    {
        /* Enable is not a plain register: the sync layer owns the live mode
         * and may refuse a request (link not ready, write NACK). Show what
         * the FPGA actually ended up in rather than the request. */
        if (value >= ENABLE_OFF && value <= ENABLE_TEST)
        {
            hipims_sync_select((enable_mode_t)value);
        }
        hipims_menu_set_value(HIPIMS_MENU_ITEM_ENABLE, (int32_t)hipims_sync_mode());
        return;
    }
    if (reg_addr == HIPIMS_REG_ENABLE || reg_addr == HIPIMS_REG_TEST) { return; }

    const bool choice = menu_item_is_choice(item);
    int32_t stored_raw = storage_get(reg_addr);

    if (!changed)
    {
        /* View and confirm without rotation must not write the stale menu
         * cache over a value that changed in storage behind it. */
        if (choice && stored_raw != 0 && stored_raw != 1)
        {
            storage_set(reg_addr, 0);
            hipims_menu_set_value(item, 0);
            hipims_menu_set_dirty();
        }
        else
        {
            int32_t expected = menu_display_value(reg_addr, stored_raw);
            if (choice) { expected = menu_choice_normalize(expected); }
            if (value != expected)
            {
                hipims_menu_set_value(item, expected);
                hipims_menu_set_dirty();
            }
        }
        hipims_sync_update(reg_addr);
        return;
    }

    /* The operator changed the draft: commit exactly once. */
    if (reg_addr == HIPIMS_REG_PERIOD)
    {
        value -= HIPIMS_PERIOD_OFFSET_CYCLES;
    }

    /* Before replacing a delay register, validate the OLD stored settings: a
     * corrupted delay must still stop an active On/Test (and cancel a pending
     * Test) even though the operator's confirmed draft would overwrite it. */
    if (is_delay_tag(reg_addr))
    {
        hipims_sync_precommit_check();
    }

    storage_set(reg_addr, value);
    hipims_sync_update(reg_addr);
}

#define HIPIMS_LCD_ROW_LEN 16

static void append_uint32(char *buf, size_t *pos, uint32_t value, uint8_t min_digits)
{
    char tmp[12];
    uint8_t n = 0;
    do
    {
        tmp[n++] = (char)('0' + (value % 10));
        value /= 10;
    } while (value != 0 || n < min_digits);

    while (n > 0) { buf[(*pos)++] = tmp[--n]; }
}

static void append_str(char *buf, size_t *pos, const char *s)
{
    while (*s) { buf[(*pos)++] = *s++; }
}

/* Errors screen: "A:OK/FLT B:OK/FLT" (+ " S!" while the link is down or a
 * write failed) and the title "Errors R<reboots>[+][!]". */
void hipims_menu_on_action_text(char *title, char *value)
{
    size_t pos = 0;

    append_str(value, &pos, "A:");
    append_str(value, &pos, hipims_fault_a() ? "FLT" : "OK");
    append_str(value, &pos, " B:");
    append_str(value, &pos, hipims_fault_b() ? "FLT" : "OK");

    /* Keep both fault indicators, S! and the delay-settings flag D! on the
     * 16-character value line; S!D! is written without a separator so
     * A:FLT B:FLT S!D! fits exactly. */
    const bool spi_flag = (hipims_spi_tx_failures() != 0 || !hipims_sync_ready());
    if (spi_flag) append_str(value, &pos, " S!");
    if (!hipims_sync_settings_ok())
        append_str(value, &pos, spi_flag ? "D!" : " D!");

    size_t t = 0;
    append_str(title, &t, "Errors R");
    uint32_t count = hipims_sync_reboots();
    append_uint32(title, &t, count > 999999 ? 999999 : count, 1);
    if (count > 999999) title[t++] = '+';
    if (!hipims_sync_ready()) title[t++] = '!';
    title[t] = '\0';

    while (pos < HIPIMS_LCD_ROW_LEN) { value[pos++] = ' '; }
    value[HIPIMS_LCD_ROW_LEN] = '\0';
}

/* Manual reset from the Errors screen: needs two presses (enter to edit,
 * click to fire) so it cannot be triggered by accidentally landing on the
 * screen. The SPI failure counters are cleared only if the link is ready. */
void hipims_menu_on_action(uint8_t item)
{
    (void)item;
    hipims_sync_reset_fault();
    if (!hipims_sync_ready()) { return; }
    hipims_spi_clear_failures();
}

/* ---------------------------------------------------------------------------
 * Application glue
 * ------------------------------------------------------------------------- */

/* Every register-backed item carries its register / flash address as a tag;
 * branches and the Errors screen have HIPIMS_MENU_NO_TAG. Sweep by tag so
 * the loop does not need to enumerate the menu items. */
void hipims_menu_glue_load_from_storage(void)
{
    uint8_t count = hipims_menu_item_count();

    hipims_menu_set_value(HIPIMS_MENU_ITEM_ENABLE, ENABLE_OFF);
    for (uint8_t item = 0; item < count; item++)
    {
        uint8_t tag = hipims_menu_tag(item);
        if (tag == HIPIMS_MENU_NO_TAG || tag == HIPIMS_REG_ENABLE || tag == HIPIMS_REG_TEST || tag >= HIPIMS_NUM_REGS)
        {
            continue;
        }

        int32_t value = storage_get(tag);
        if (tag == HIPIMS_REG_PERIOD)
        {
            value += HIPIMS_PERIOD_OFFSET_CYCLES;
        }
        hipims_menu_set_value(item, value);
    }
}

/* Align every register-backed item with storage_get() whenever the menu RAM
 * copy is stale (corrupted cache, USART write, LCD/menu interaction). Navigation
 * and an already-open screen refresh immediately; an operator-modified draft is
 * never overwritten, while an untouched draft follows storage_get(). */
static void reconcile_menu_values(void)
{
    uint8_t count = hipims_menu_item_count();
    for (uint8_t item = 0; item < count; item++)
    {
        uint8_t tag = hipims_menu_tag(item);
        if (menu_tag_skip(tag)) { continue; }
        if (hipims_menu_edit_changed(item)) { continue; }

        int32_t expected = menu_item_stored_display(item, tag, NULL);
        if (hipims_menu_get_value(item) == expected) { continue; }

        hipims_menu_set_value(item, expected);
        hipims_menu_set_dirty();
    }
}

void hipims_menu_glue_tick(void)
{
    static enable_mode_t displayed;
    static uint32_t losses, reboots;
    static uint8_t errors;

    reconcile_menu_values();

    if (displayed != hipims_sync_mode() || losses != hipims_sync_losses())
    {
        displayed = hipims_sync_mode();
        losses = hipims_sync_losses();
        hipims_menu_set_value(HIPIMS_MENU_ITEM_ENABLE, (int32_t)displayed);
        hipims_menu_set_dirty();
    }
    if (reboots != hipims_sync_reboots())
    {
        reboots = hipims_sync_reboots();
        if (hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS) hipims_menu_set_dirty();
    }
    uint8_t flags = hipims_fault_a() | (hipims_fault_b() << 1) |
                    (hipims_sync_ready() << 2) | ((hipims_spi_tx_failures() != 0) << 3) |
                    ((!hipims_sync_settings_ok()) << 4);
    if (flags != errors && hipims_menu_current() == HIPIMS_MENU_ITEM_ERRORS) hipims_menu_set_dirty();
    errors = flags;
}

/* Copies up to 16 visible chars from `in` into `out`, space-padded to
 * exactly 16 + '\0' — the menu buffers are zero-filled past their real
 * content, not space-padded, so printing them as-is would leave stale
 * characters from a longer previous line. */
static void pad_to_lcd_row(const char *in, char out[HIPIMS_LCD_ROW_LEN + 1])
{
    size_t len = strlen(in);
    if (len > HIPIMS_LCD_ROW_LEN) { len = HIPIMS_LCD_ROW_LEN; }
    memcpy(out, in, len);
    for (size_t i = len; i < HIPIMS_LCD_ROW_LEN; i++) { out[i] = ' '; }
    out[HIPIMS_LCD_ROW_LEN] = '\0';
}

void hipims_menu_glue_draw(void)
{
    reconcile_menu_values();

    if (!lcd1602_frame_ok())
    {
        if (!lcd1602_recover()) return;
        hipims_menu_set_dirty();
    }
    hipims_menu_update();
    if (!hipims_menu_ack_redraw()) { return; }

    char row[HIPIMS_LCD_ROW_LEN + 1];

    pad_to_lcd_row(hipims_menu_title(), row);
    lcd1602_set_cursor(0, 0);
    lcd1602_print(row);

    pad_to_lcd_row(hipims_menu_value(), row);
    lcd1602_set_cursor(0, 1);
    lcd1602_print(row);
}
