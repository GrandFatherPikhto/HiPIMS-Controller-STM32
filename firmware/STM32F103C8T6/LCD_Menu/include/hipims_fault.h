#ifndef HIPIMS_FAULT_H
#define HIPIMS_FAULT_H

#include <stdbool.h>

void hipims_fault_init(void);

/* Call at a steady rate (e.g. every 10ms) from the main loop — polls the
 * status byte over SPI and drives the fault LED. */
void hipims_fault_tick(void);

bool hipims_fault_a(void);
bool hipims_fault_b(void);

#endif /* HIPIMS_FAULT_H */
