#ifndef HIPIMS_MENU_H
#define HIPIMS_MENU_H

#include <stdbool.h>
#include <stdint.h>

/* Native table-driven menu for the 16x2 LCD1602 + rotary encoder.
 *
 * Replaces the MenuCraft-generated layer (src/menu/) that used to live in
 * this project. The behaviour (screens, editing, formatting, markers,
 * storage/sync commit rules) is pinned by test/menu_host.golden and
 * test/menu_host.fields, which were captured from the generated menu before
 * it was removed. */

/* Width of one LCD row. Titles and values are drawn into 32-byte buffers
 * (two rows) like the generated code did; the glue pads to 16 columns. */
#define HIPIMS_MENU_LINE_LEN 16

/* Sentinel for "no such item" in the parent/child/prev/next links. */
#define HIPIMS_MENU_NO_ITEM 0xFFu
/* Sentinel for an item that is not backed by a register / flash slot. */
#define HIPIMS_MENU_NO_TAG 0xFFu

typedef enum {
    HIPIMS_MENU_BRANCH = 0,
    HIPIMS_MENU_CHOICE,
    HIPIMS_MENU_TIME,
    HIPIMS_MENU_DEADTIME,
    HIPIMS_MENU_ACTION
} hipims_menu_kind_t;

/* Item ids, in the same order the generated menu used (0..64). The ids are
 * part of the visible ordering and of the menu_host.fields baseline, so
 * insert new items only at the end or regenerate the baseline on purpose.
 * 65 is the Leg A Enable appended 2026-12-24 under the existing Leg A branch. */
typedef enum {
    HIPIMS_MENU_ITEM_ROOT = 0,
    HIPIMS_MENU_ITEM_ENABLE = 1,
    HIPIMS_MENU_ITEM_OPTIONS = 2,
    HIPIMS_MENU_ITEM_PERIOD = 3,
    HIPIMS_MENU_ITEM_LEG_A = 4,
    HIPIMS_MENU_ITEM_LEG_A_WIDTH = 5,
    HIPIMS_MENU_ITEM_LEG_B = 6,
    HIPIMS_MENU_ITEM_LEG_B_ENABLE = 7,
    HIPIMS_MENU_ITEM_LEG_B_DELAY = 8,
    HIPIMS_MENU_ITEM_LEG_B_WIDTH = 9,
    HIPIMS_MENU_ITEM_CH0 = 10,
    HIPIMS_MENU_ITEM_CH0_ENABLE = 11,
    HIPIMS_MENU_ITEM_CH0_DELAY = 12,
    HIPIMS_MENU_ITEM_CH0_WIDTH = 13,
    HIPIMS_MENU_ITEM_CH1 = 14,
    HIPIMS_MENU_ITEM_CH1_ENABLE = 15,
    HIPIMS_MENU_ITEM_CH1_DELAY = 16,
    HIPIMS_MENU_ITEM_CH1_WIDTH = 17,
    HIPIMS_MENU_ITEM_CH2 = 18,
    HIPIMS_MENU_ITEM_CH2_ENABLE = 19,
    HIPIMS_MENU_ITEM_CH2_DELAY = 20,
    HIPIMS_MENU_ITEM_CH2_WIDTH = 21,
    HIPIMS_MENU_ITEM_CH3 = 22,
    HIPIMS_MENU_ITEM_CH3_ENABLE = 23,
    HIPIMS_MENU_ITEM_CH3_DELAY = 24,
    HIPIMS_MENU_ITEM_CH3_WIDTH = 25,
    HIPIMS_MENU_ITEM_CH4 = 26,
    HIPIMS_MENU_ITEM_CH4_ENABLE = 27,
    HIPIMS_MENU_ITEM_CH4_DELAY = 28,
    HIPIMS_MENU_ITEM_CH4_WIDTH = 29,
    HIPIMS_MENU_ITEM_CH5 = 30,
    HIPIMS_MENU_ITEM_CH5_ENABLE = 31,
    HIPIMS_MENU_ITEM_CH5_DELAY = 32,
    HIPIMS_MENU_ITEM_CH5_WIDTH = 33,
    HIPIMS_MENU_ITEM_CH6 = 34,
    HIPIMS_MENU_ITEM_CH6_ENABLE = 35,
    HIPIMS_MENU_ITEM_CH6_DELAY = 36,
    HIPIMS_MENU_ITEM_CH6_WIDTH = 37,
    HIPIMS_MENU_ITEM_CH7 = 38,
    HIPIMS_MENU_ITEM_CH7_ENABLE = 39,
    HIPIMS_MENU_ITEM_CH7_DELAY = 40,
    HIPIMS_MENU_ITEM_CH7_WIDTH = 41,
    HIPIMS_MENU_ITEM_CH8 = 42,
    HIPIMS_MENU_ITEM_CH8_ENABLE = 43,
    HIPIMS_MENU_ITEM_CH8_DELAY = 44,
    HIPIMS_MENU_ITEM_CH8_WIDTH = 45,
    HIPIMS_MENU_ITEM_CH9 = 46,
    HIPIMS_MENU_ITEM_CH9_ENABLE = 47,
    HIPIMS_MENU_ITEM_CH9_DELAY = 48,
    HIPIMS_MENU_ITEM_CH9_WIDTH = 49,
    HIPIMS_MENU_ITEM_CH10 = 50,
    HIPIMS_MENU_ITEM_CH10_ENABLE = 51,
    HIPIMS_MENU_ITEM_CH10_DELAY = 52,
    HIPIMS_MENU_ITEM_CH10_WIDTH = 53,
    HIPIMS_MENU_ITEM_CH11 = 54,
    HIPIMS_MENU_ITEM_CH11_ENABLE = 55,
    HIPIMS_MENU_ITEM_CH11_DELAY = 56,
    HIPIMS_MENU_ITEM_CH11_WIDTH = 57,
    HIPIMS_MENU_ITEM_ANODE = 58,
    HIPIMS_MENU_ITEM_ANODE_ENABLE = 59,
    HIPIMS_MENU_ITEM_ANODE_PERIOD = 60,
    HIPIMS_MENU_ITEM_ANODE_DELAY = 61,
    HIPIMS_MENU_ITEM_ANODE_DURATION = 62,
    HIPIMS_MENU_ITEM_ANODE_DEADTIME = 63,
    HIPIMS_MENU_ITEM_ERRORS = 64,
    HIPIMS_MENU_ITEM_LEG_A_ENABLE = 65,
    HIPIMS_MENU_ITEM_COUNT = 66
} hipims_menu_item_t;

/* Read-only view of one menu entry (used by host tests and tooling). */
typedef struct {
    const char *title;
    hipims_menu_kind_t kind;
    uint8_t tag;               /* register / flash slot, or HIPIMS_MENU_NO_TAG */
    int32_t min;
    int32_t max;
    int32_t step;
    const int32_t *factors;
    uint8_t factor_count;
    const char *const *choices;
    uint8_t choice_count;
} hipims_menu_info_t;

/* --- menu engine ---------------------------------------------------------- */

void hipims_menu_init(void);

/* Encoder rotation: navigation moves between siblings, edit changes the
 * value of the current item. */
void hipims_menu_position(int8_t delta);

/* Short press: enter a branch / start editing a leaf, or while editing run
 * the item's click action (cycle choices or step factor, reset faults). */
void hipims_menu_enter(void);

/* Long press: leave editing (commits the register-backed value) or go to
 * the parent screen. */
void hipims_menu_back(void);

void hipims_menu_set_dirty(void);

/* Redraw the title/value buffers if they are dirty. Returns true when a
 * redraw happened. */
bool hipims_menu_update(void);

/* Consume the "LCD needs a refresh" flag set by hipims_menu_update(). */
bool hipims_menu_ack_redraw(void);

const char *hipims_menu_title(void);
const char *hipims_menu_value(void);

uint8_t hipims_menu_current(void);
uint8_t hipims_menu_item_count(void);
bool hipims_menu_item_info(uint8_t item, hipims_menu_info_t *info);
uint8_t hipims_menu_tag(uint8_t item);
int32_t hipims_menu_get_value(uint8_t item);
void hipims_menu_set_value(uint8_t item, int32_t value);

/* True while editing this item and the operator has already changed its
 * value in the current edit session (rotation or choice click). The flag
 * stays set until editing ends, even if the operator rotates back to the
 * starting value; switching the TIME step factor does not set it. */
bool hipims_menu_edit_changed(uint8_t item);

/* --- hooks implemented by the application glue (hipims_menu_glue.c) ------- */

/* Called when editing starts and before the first value-changing rotation of
 * an edit session. Returns the value the draft should start from: the glue
 * returns the normalised storage_get() value for every register-backed item
 * (period offset applied once, invalid Enable choices shown as Off) and
 * passes value through unchanged for branches, actions and the live Enable
 * mode item. */
int32_t hipims_menu_on_read_value(uint8_t item, int32_t value);

/* Called once when an edit is finished (long press) for every register-backed
 * leaf. The value is the item's raw value: register cycles for time fields,
 * choice index for enables, deadtime cycles (1 LSB = 20 ns) for Deadtime.
 * changed is true when the operator changed the value during this edit
 * session; it is false for view-and-confirm without rotation. */
void hipims_menu_on_commit(uint8_t item, int32_t value, bool changed);

/* Called when the action leaf (Errors) builds its two display rows. */
void hipims_menu_on_action_text(char *title, char *value);

/* Called when the action leaf is activated by a click while editing. */
void hipims_menu_on_action(uint8_t item);

#endif /* HIPIMS_MENU_H */
