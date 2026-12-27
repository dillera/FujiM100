; fnk.asm - z88dk stubs for the FNK jump table (apps/include/fnk.h).
; sccz80 smallc convention: arguments pushed left to right, the caller pops
; them; result in HL. BC is saved around each kernel call.

    SECTION code_user
    PUBLIC  _fnk_nopen, _fnk_nread, _fnk_nclose, _fnk_kget, _fnk_kput, _fnk_exit, _fnk_xfer

defc NOPEN  = 0xE009
defc NREAD  = 0xE00C
defc NCLOSE = 0xE00F
defc KGET   = 0xE018
defc KPUT   = 0xE01B
defc EXIT   = 0xE01E
defc XFER   = 0xE015

; uint8_t fnk_nopen(const char *url, uint8_t method)
_fnk_nopen:
    ld      hl,2
    add     hl,sp
    ld      a,(hl)          ; method
    inc     hl
    inc     hl
    ld      e,(hl)
    inc     hl
    ld      d,(hl)
    ex      de,hl           ; HL = url
    push    bc
    call    NOPEN
    jp      ret_a

; uint16_t fnk_nread(void *buf, uint16_t max)       HL = buf, DE = max
_fnk_nread:
    call    two_args
    push    bc
    call    NREAD
    pop     bc
    ret

; uint8_t fnk_kget(const fnk_key_t *id, void *buf)  HL = id, DE = buf
_fnk_kget:
    call    two_args
    push    bc
    call    KGET
    jp      ret_a

; uint8_t fnk_kput(const fnk_key_t *id, const void *val, uint8_t len)
_fnk_kput:
    ld      hl,2
    add     hl,sp
    ld      a,(hl)          ; len
    inc     hl
    inc     hl
    ld      e,(hl)          ; value
    inc     hl
    ld      d,(hl)
    inc     hl
    push    af
    ld      a,(hl)          ; id
    inc     hl
    ld      h,(hl)
    ld      l,a
    pop     af
    push    bc
    call    KPUT
    jp      ret_a

; uint8_t fnk_nclose(void)
_fnk_nclose:
    push    bc
    call    NCLOSE
ret_a:
    pop     bc
    ld      l,a
    ld      h,0
    ret

_fnk_exit:
    jp      EXIT

; void fnk_xfer(uint16_t nparams): send TXBUF (header + nparams), reply in RXBUF
_fnk_xfer:
    ld      hl,2
    add     hl,sp
    ld      a,(hl)
    inc     hl
    ld      h,(hl)
    ld      l,a
    push    bc
    call    XFER
    pop     bc
    ret

; f(p, q): DE = q (last pushed, at SP+4 here), HL = p
two_args:
    ld      hl,4
    add     hl,sp
    ld      e,(hl)
    inc     hl
    ld      d,(hl)
    inc     hl
    ld      a,(hl)
    inc     hl
    ld      h,(hl)
    ld      l,a
    ret
