/* fnk.h - C interface to the FujiNet kernel (FNK) on the Model 100 / 102.
 *
 * The kernel sits at DF00H-F5EFH (scratch page DF00, code and jump table
 * at E000H) and is called through its fixed jump table
 * (m100/FNK.ASM, docs/co-apps.md). Link apps/lib/fnk.asm for the stubs.
 * Every call leaves its status in FNK_FERR: 0 ok, 1-8 driver status,
 * 80H+n device status n, 20H-2AH kernel errors (see FNK.ASM).
 */
#ifndef FNK_H
#define FNK_H

#include <stdint.h>

#define FNK_ABI_ADDR  0xE02F      /* 'F','K',ABI at E02D */
#define FNK_ABI_VER   3           /* KBASE DF00, 7 app-key slots */
#define FNK_FEOF_ADDR 0xE911
#define FNK_FERR_ADDR 0xE912

#define FNK_ABI  (*(volatile uint8_t *)FNK_ABI_ADDR)
#define FNK_FEOF (*(volatile uint8_t *)FNK_FEOF_ADDR)
#define FNK_FERR (*(volatile uint8_t *)FNK_FERR_ADDR)

/* NOPEN methods */
#define FNK_GET    1
#define FNK_POST   2
#define FNK_PUT    3
#define FNK_DELETE 4
#define FNK_HEAD   5

/* App key id, laid out as the kernel's key store expects it */
typedef struct {
    uint16_t creator;
    uint8_t  app;
    uint8_t  key;
} fnk_key_t;

#define FNK_KEY_MAX 64            /* longest value */
#define FNK_KEY_NONE 0xFF         /* fnk_kget: no such key */

/* Open a session for url ("N:" or "Nn:" prefix allowed). Returns status. */
extern uint8_t fnk_nopen(const char *url, uint8_t method) __smallc;
/* One read of at most max (<= 1024) bytes; FNK_FEOF set at the end. */
extern uint16_t fnk_nread(void *buf, uint16_t max) __smallc;
extern uint8_t fnk_nclose(void) __smallc;
/* Value into buf (64 bytes); returns its length, or FNK_KEY_NONE. */
extern uint8_t fnk_kget(const fnk_key_t *id, void *buf) __smallc;
/* len 0 deletes the key. Returns status. */
extern uint8_t fnk_kput(const fnk_key_t *id, const void *val, uint8_t len) __smallc;
/* Raw FujiBus exchange through the driver: TXBUF (F000H) holds dev, cmd,
 * 3 bytes the driver fills, descr, then nparams bytes; the reply lands in
 * RXBUF (F100H), device status at RXBUF+6, payload from RXBUF+7. */
#define FNK_TXBUF ((uint8_t *)0xF000)
#define FNK_RXBUF ((uint8_t *)0xF100)
#define FNK_DSTAT (*(volatile uint8_t *)0xEC12)   /* driver status, 0 = ok */
/* Device status of the last reply. Use this, not FNK_RXBUF[6]: sccz80 folds a
 * constant index into a constant cast pointer wrongly (reads address 0). */
#define FNK_RSTAT (*(volatile uint8_t *)0xF106)
#define FNK_NHND  (*(volatile uint16_t *)0xE905)  /* open session's handle */
#define FNK_NOPN  (*(volatile uint8_t *)0xE91C)   /* 1 while a session is open */
#define FNK_FOFF  (*(volatile uint32_t *)0xE907)  /* session read offset */
extern void fnk_xfer(uint16_t nparams) __smallc;
/* Close the port and go to the ROM MENU. */
extern void fnk_exit(void) __smallc;

#endif
