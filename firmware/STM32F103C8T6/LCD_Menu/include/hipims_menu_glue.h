#ifndef HIPIMS_MENU_GLUE_H
#define HIPIMS_MENU_GLUE_H

/* ============================================================================
 * Application side of the native menu (src/hipims_menu.c).
 *
 * The menu engine knows nothing about flash, SPI or the synchronisation
 * layer: it owns the screen tree, the edit state and the formatting, and
 * calls back into the hooks declared in hipims_menu.h.
 *
 *   hipims_menu_on_read_value   - fresh normalised stored value when editing
 *                                 starts or before the first rotation
 *   hipims_menu_on_commit       - register-backed leaf finished editing
 *   hipims_menu_on_action_text  - Errors screen title/value rows
 *   hipims_menu_on_action       - Errors click: manual fault reset
 * ========================================================================== */

/* Seed every register-backed item from flash (hipims_storage.c). Call once at
 * boot, after storage_init() and hipims_menu_init(), before the first draw. */
void hipims_menu_glue_load_from_storage(void);

/* Refresh the displayed Enable mode and the Errors screen after a status
 * poll: mirrors hipims_sync_mode() even while the operator is editing, so a
 * link change never leaves a hidden "On" in the editor. Also realigns every
 * stale register-backed item with storage_get() unless the operator changed
 * the draft (Period offset applied once, invalid Enable shown as Off). */
void hipims_menu_glue_tick(void);

/* Recover the LCD if it lost sync, run the menu update and, when the screen
 * changed, push both 16-column rows to the display. */
void hipims_menu_glue_draw(void);

#endif /* HIPIMS_MENU_GLUE_H */
