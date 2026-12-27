/* HELLO.CO - smallest FNK app: proves CORUN streams an image to its top-aligned
 * load address, calls it, and gets control back when main() returns. */
#include <stdio.h>

static unsigned char bss_probe[64];   /* exercises bss placement below KBASE */

int main(void)
{
    unsigned char i, sum = 0;
    for (i = 0; i < sizeof(bss_probe); i++) sum += bss_probe[i];   /* crt zeroes bss */
    printf("\r\nHELLO from FNK at %04X, bss %s\r\n", (unsigned)main, sum ? "dirty" : "ok");
    printf("Press a key\r\n");   /* \n alone is a bare LF on the M100 LCD */
    fgetc_cons();
    return 0;
}
