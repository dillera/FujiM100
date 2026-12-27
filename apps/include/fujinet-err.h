/* fujinet-lib compatibility for the Model 100: status codes. */
#ifndef FUJINET_ERR_H
#define FUJINET_ERR_H
#include <stdint.h>
enum {
  FN_ERR_OK        = 0x00,
  FN_ERR_IO_ERROR  = 0x01,
  FN_ERR_BAD_CMD   = 0x02,
  FN_ERR_OFFLINE   = 0x03,
  FN_ERR_WARNING   = 0x04,
  FN_ERR_NO_DEVICE = 0x05,
  FN_ERR_UNKNOWN   = 0xff
};
typedef uint8_t FN_ERR;
#endif
