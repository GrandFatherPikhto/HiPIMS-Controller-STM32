#ifndef HIPIMS_UART_H
#define HIPIMS_UART_H

#include <stdint.h>

/* Binary host link over USART1 (the same pins as the debug console). Frames:
 *
 *   [0xAA sync][type][payload length][payload ...][CRC16 lo][CRC16 hi]
 *
 * CRC16-CCITT (poly 0x1021, init 0xFFFF) over type, length and payload.
 *
 * Host -> device types:
 *   PING 0x01   no payload            -> OK
 *   GET  0x02   no payload            -> DATA (status + registers 2..47)
 *   SET  0x03   addr u8, value s32 LE -> OK / ERR
 *   MODE 0x04   mode u8 (0/1/2)       -> STATE
 *   RESET 0x05  no payload            -> STATE
 *   STATUS 0x06 no payload            -> STATE
 *
 * Device -> host types:
 *   OK    0x80   payload: echoed type
 *   ERR   0x81   payload: echoed type, error code (1 format, 2 range, 3 unknown)
 *   DATA  0x82   payload: status header (13 bytes) + registers 2..47 (s32 LE)
 *   STATE 0x83   payload: status header (13 bytes)
 *
 * Status header: mode u8, ready u8, settings_ok u8, fault_a u8, fault_b u8,
 * tx_failures u16 LE, nack_count u16 LE, reboots u16 LE, losses u16 LE.
 */

#define HIPIMS_UART_MAX_PAYLOAD 200

void hipims_uart_init(void);

/* Bounded main-loop service: on the target this reads pending USART RX bytes,
 * parses at most a few frames and drains part of the TX queue, so the encoder
 * and FPGA polling keep their priority. */
void hipims_uart_tick(void);

/* Host-only helpers (built with -DHIPIMS_UART_HOST): inject received bytes and
 * take the queued reply bytes. */
void hipims_uart_feed(const uint8_t *data, unsigned n);
unsigned hipims_uart_take(uint8_t *out, unsigned cap);

#endif /* HIPIMS_UART_H */
