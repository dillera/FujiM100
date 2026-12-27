/* fujinet-lib compatibility for the Model 100 (app keys only).
 *
 * App keys live in the kernel's key store in RAM (7 keys of up to 64
 * bytes, docs/co-apps.md), not on the FujiNet device.
 */
#ifndef FUJINET_FUJI_H
#define FUJINET_FUJI_H

#include <stdint.h>
#include <stdbool.h>
#include <fujinet-platform.h>
#include <fujinet-err.h>

#define MAX_APPKEY_LEN 64

enum AppKeySize
{
    DEFAULT /* 64 bytes */
};

void fuji_set_appkey_details(uint16_t creator_id, uint8_t app_id, enum AppKeySize keysize);
bool fuji_read_appkey(uint8_t key_id, uint16_t *count, uint8_t *data);
bool fuji_write_appkey(uint8_t key_id, uint16_t count, uint8_t *data);

#endif
