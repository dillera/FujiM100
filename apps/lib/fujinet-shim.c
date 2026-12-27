/* fujinet-shim.c - the fujinet-lib calls FujiNet games use, over FNK.
 * Headers: apps/include/fujinet-{network,fuji}.h. Needs apps/lib/fnk.asm. */
#include <fnk.h>
#include <fujinet-network.h>
#include <fujinet-fuji.h>

#define ZERO_READS 200   /* Ok-but-empty reads tolerated before giving up */

uint8_t fn_network_error;

static FN_ERR result(uint8_t st)
{
    fn_network_error = st;
    return st ? FN_ERR_IO_ERROR : FN_ERR_OK;
}

FN_ERR network_init(void)
{
    return FNK_ABI >= 2 ? FN_ERR_OK : FN_ERR_NO_DEVICE;
}

FN_ERR network_open(const char *devicespec, uint8_t mode, uint8_t trans)
{
    uint8_t method;
    (void)trans;
    if (FNK_ABI < 2) return FN_ERR_NO_DEVICE;
    switch (mode) {
    case OPEN_MODE_HTTP_POST:     method = FNK_POST; break;
    case OPEN_MODE_HTTP_PUT:
    case OPEN_MODE_HTTP_PUT_H:    method = FNK_PUT; break;
    case OPEN_MODE_HTTP_DELETE:
    case OPEN_MODE_HTTP_DELETE_H: method = FNK_DELETE; break;
    default:                      method = FNK_GET; break;
    }
    return result(fnk_nopen(devicespec, method));
}

int16_t network_read(const char *devicespec, void *buf, uint16_t len)
{
    uint8_t *p = (uint8_t *)buf;
    uint16_t total = 0, n;
    uint8_t idle = 0;
    (void)devicespec;
    while (total < len) {
        n = fnk_nread(p + total, len - total);
        if (FNK_FERR) {
            fn_network_error = FNK_FERR;
            return total ? (int16_t)total : -FN_ERR_IO_ERROR;
        }
        total += n;
        if (FNK_FEOF) break;
        if (n == 0 && ++idle == ZERO_READS) break;
    }
    return (int16_t)total;
}

FN_ERR network_close(const char *devicespec)
{
    (void)devicespec;
    return result(fnk_nclose());
}

static fnk_key_t appkey;

void fuji_set_appkey_details(uint16_t creator_id, uint8_t app_id, enum AppKeySize keysize)
{
    (void)keysize;
    appkey.creator = creator_id;
    appkey.app = app_id;
}

bool fuji_read_appkey(uint8_t key_id, uint16_t *count, uint8_t *data)
{
    uint8_t n;
    appkey.key = key_id;
    n = fnk_kget(&appkey, data);
    if (n == FNK_KEY_NONE) {
        *count = 0;
        return false;
    }
    *count = n;
    return true;
}

bool fuji_write_appkey(uint8_t key_id, uint16_t count, uint8_t *data)
{
    if (count > FNK_KEY_MAX) return false;
    appkey.key = key_id;
    return fnk_kput(&appkey, data, (uint8_t)count) == 0;
}
