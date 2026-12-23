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
enable_mode_t hipims_sync_mode(void);
bool hipims_sync_ready(void);
uint32_t hipims_sync_losses(void);
uint32_t hipims_sync_reboots(void);

#endif
