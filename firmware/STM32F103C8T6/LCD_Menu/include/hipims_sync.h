#ifndef HIPIMS_SYNC_H
#define HIPIMS_SYNC_H

#include <stdbool.h>
#include <stdint.h>

typedef enum { ENABLE_OFF, ENABLE_ON, ENABLE_TEST } enable_mode_t;

void hipims_sync_init(void);
void hipims_sync_poll(void);
void hipims_sync_select(enable_mode_t requested);
void hipims_sync_update(uint8_t addr);
void hipims_sync_reset_fault(void);
/* Validate the currently stored delays and stop to Off if any is invalid,
 * WITHOUT reconfiguring or polling (so a pending Test is not restored). Call
 * before a delay draft overwrites its stored value, so a corrupted value still
 * stops an active On/Test instead of being masked by the operator's fix. */
void hipims_sync_precommit_check(void);
enable_mode_t hipims_sync_mode(void);
bool hipims_sync_ready(void);
/* True when every stored delay (Leg B, CH0..CH11, anode) fits the FPGA's
 * 23-bit absolute start time (HIPIMS_TIME_DELAY_MIN..HIPIMS_TIME_DELAY_MAX).
 * While false, On/Test are refused, a running On/Test is stopped to Off, an
 * invalid delay is uploaded as 0 (flash keeps the stored value) and the
 * Errors screen shows D!. Fixing a delay never starts anything by itself. */
bool hipims_sync_settings_ok(void);
uint32_t hipims_sync_losses(void);
uint32_t hipims_sync_reboots(void);

#endif
