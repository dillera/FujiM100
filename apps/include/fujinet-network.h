/* fujinet-lib compatibility for the Model 100 (network subset).
 *
 * Same names and meanings as fujinet-lib's fujinet-network.h, implemented
 * over the FNK kernel by apps/lib/fujinet-shim.c. One session at a time:
 * the devicespec of read/close is ignored. Link apps/lib/fujinet-shim.c and
 * apps/lib/fnk.asm. Not yet: write, status, POST/PUT bodies.
 */
#ifndef FUJINET_NETWORK_H
#define FUJINET_NETWORK_H

#include <stdint.h>
#include <fujinet-platform.h>
#include <fujinet-err.h>

#define OPEN_MODE_READ          (0x04)
#define OPEN_MODE_WRITE         (0x08)
#define OPEN_MODE_RW            (0x0C)
#define OPEN_MODE_HTTP_GET      (0x04)
#define OPEN_MODE_HTTP_PUT      (0x08)
#define OPEN_MODE_HTTP_GET_H    (0x0C)
#define OPEN_MODE_HTTP_POST     (0x0D)
#define OPEN_MODE_HTTP_PUT_H    (0x0E)
#define OPEN_MODE_HTTP_DELETE   (0x05)
#define OPEN_MODE_HTTP_DELETE_H (0x09)

#define OPEN_TRANS_NONE         (0x00)
#define OPEN_TRANS_CR           (0x01)
#define OPEN_TRANS_LF           (0x02)
#define OPEN_TRANS_CRLF         (0x03)

/* Device-specific status of the last failed call (the kernel's FERR). */
extern uint8_t fn_network_error;

FN_ERR network_init(void);
FN_ERR network_open(const char *devicespec, uint8_t mode, uint8_t trans);
/* Blocks until len bytes or end of data; returns the count, or a negative
 * FN_ERR when nothing was read. */
int16_t network_read(const char *devicespec, void *buf, uint16_t len);
FN_ERR network_close(const char *devicespec);

/* JSON, parsed on the device (NetworkDevice TranslateConfigure, JSON Pointer
 * queries such as "/current/temperature_2m") on the open session. */
FN_ERR network_json_parse(const char *devicespec);
/* The value at query into s (NUL-terminated, at most 255 bytes); returns its
 * length, or a negative FN_ERR. */
int16_t network_json_query(const char *devicespec, const char *query, char *s);

#endif
