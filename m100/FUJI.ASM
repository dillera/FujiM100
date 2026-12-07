; FUJI.ASM - FujiNet-NIO RS-232 driver for the Tandy Model 100 / 102
;
; A polled SLIP + FujiBus transport that bypasses the ROM's 64-byte RS-232
; ring buffer. Assemble with tools/asm85.py; load from BASIC with
;
;     CLEAR 256,60416
;     LOADM "FUJI"
;     CALL 60416                  ' INIT  - open RS-232 at 19200 8N1
;
; Entry points (CALL addr, A, HL):
;   60416  INIT          open the port (19200 8N1, DTR/RTS asserted), mask the
;                        ROM's RS-232 interrupt so it cannot steal our bytes
;   60419  XFER  HL=N    send TXBUF as a FujiBus frame with N parameter bytes
;                        after the 6-byte header, then receive the reply into
;                        RXBUF. The driver fills in length and checksum.
;   60422  SEND  HL=N    send only
;   60425  RECV          receive one frame only
;   60428  CLOSE         drop DTR/RTS and restore the ROM interrupt mask
;   60431  SETCLK        ask FujiNet for the local time and set the M100 clock
;
; Memory map:
;   EC00-EFFF  this code                     (CLEAR 256,60416)
;   F000-F0FF  TXBUF  request: dev,cmd,lenL,lenH,cksum,descr,params...  (61440)
;   F100-F5EF  RXBUF  decoded reply frame, up to 1264 bytes             (61696)
;
; Result variables (PEEK):
;   60434  STAT   0 ok, 1 rx timeout, 2 bad checksum, 3 rx overflow,
;                 4 too many params (>250), 5 device status not 0 (SETCLK),
;                 6 tx timeout, 7 reply shorter than 7 bytes, 8 length field mismatch
;   60435  RXLEN  (2 bytes) decoded reply length
;   60437  TMO    receive timeout in tenths of a second (default 30)
;   60438  VERS   driver version
;
; The reply in RXBUF is the bare FujiBus packet: dev, cmd, len(2), cksum,
; descr, status, payload... so the device status byte is PEEK(61696+6).

        ORG  0EC00H

TXBUF   EQU  0F000H
RXBUF   EQU  0F100H
RXTOP   EQU  0F5F0H           ; first byte past RXBUF (ROM work area starts here)

CLKIMG  EQU  0F923H           ; ROM clock image: sec1,sec10,min1,min10,hr1,hr10,
                              ;   day1,day10,weekday,month,yr1,yr10
CLKWR   EQU  732AH            ; ROM: write the clock chip from the image at HL
DTFLAG  EQU  0F655H           ; ROM's DATE$ statement clears this after a set

SLPEND  EQU  0C0H             ; SLIP END
SLPESC  EQU  0DBH             ; SLIP ESC
SLPEE   EQU  0DCH             ; ESC END
SLPES   EQU  0DDH             ; ESC ESC

PIOCMD  EQU  0B8H             ; 8155 command register
PIOB    EQU  0BAH             ; 8155 port B: bit3 modem/RS232, bit6 ~DTR, bit7 ~RTS
TIMLO   EQU  0BCH             ; 8155 timer (UART clock = 153600 / count)
TIMHI   EQU  0BDH
UDATA   EQU  0C8H             ; IM6402 data
UCTRL   EQU  0D8H             ; write: mode  read: bit4 TBRE, bits1-3 errors

CLKDEV  EQU  45H              ; FujiBus clock device
CLKFMT  EQU  03H              ;   GET_TIME_FORMAT
FMTSMP  EQU  00H              ;   simple binary: cc yy mm dd hh mm ss (local time)

; ---------------------------------------------------------------- vectors
BASE:   JMP  INIT             ; 60416
        JMP  XFER             ; 60419
        JMP  SEND             ; 60422
        JMP  RECV             ; 60425
        JMP  CLOSE            ; 60428
        JMP  SETCLK           ; 60431
STAT:   DB   0                ; 60434
RXLEN:  DW   0                ; 60435
TMO:    DB   30               ; 60437  tenths of a second
VERS:   DB   2                ; 60438
XFLAG:  DB   0                ; 60439  1 while RECV runs on behalf of XFER

; ---------------------------------------------------------------- INIT
INIT:   DI
        MVI  A,08H            ; timer count 0x4008 -> 153600/8 = 19200 baud
        OUT  TIMLO
        MVI  A,40H            ;   (square wave mode, same as the ROM table)
        OUT  TIMHI
        MVI  A,0C3H           ; A,B output, C input, start timer (ROM value)
        OUT  PIOCMD
        IN   PIOB
        ANI  37H              ; bit3=0 RS-232 not modem, bit6/7=0 DTR/RTS on
        OUT  PIOB
        IN   UCTRL            ; the ROM reads status before setting the mode
        MVI  A,1CH            ; 8 data, no parity, 1 stop
        OUT  UCTRL
        IN   UDATA            ; flush the receiver
        RIM
        ANI  07H
        ORI  0AH              ; MSE | mask RST 6.5 (ROM RS-232 ISR off)
        SIM
        XRA  A
        STA  STAT
        LXI  H,0
        SHLD RXLEN
        EI
        RET

; ---------------------------------------------------------------- CLOSE
CLOSE:  IN   PIOB
        ORI  0C0H             ; drop DTR and RTS (what the ROM's close does)
        OUT  PIOB
        RIM
        ANI  05H
        ORI  08H              ; MSE, RST 6.5 unmasked again
        SIM
        RET

; ---------------------------------------------------------------- SEND / XFER
SEND:   CALL PREP
        RNZ
        JMP  TXFRM

; XFER runs the whole exchange with interrupts off: the ROM's RST 7.5 handler
; re-enables RST 6.5 (SIM 09H) whenever it runs, so a reply byte landing in the
; gap between the last request byte and RECV's DI would be eaten by the ROM's
; own RS-232 handler.
XFER:   CALL PREP
        RNZ
        DI
        MVI  A,1              ; only accept the reply to this request
        STA  XFLAG
        CALL TXFRM
        JNC  RECV2
        EI                    ; TX timeout: STAT already set by TXB
        RET

; ---------------------------------------------------------------- RECV
; Receive one SLIP frame into RXBUF, un-escape, validate length + checksum.
RECV:   DI                    ; the UART holds one byte; nothing may delay us
        XRA  A
        STA  XFLAG
RECV2:  LXI  H,RXBUF
        LXI  B,0              ; BC = byte count
RXSYNC: CALL RXB              ; skip anything before the opening END
        JC   RXTMO
        CPI  SLPEND
        JNZ  RXSYNC
RXLOOP: CALL RXB
        JC   RXTMO
        CPI  SLPEND
        JZ   RXEND
        CPI  SLPESC
        JNZ  RXSTO
        CALL RXB              ; escaped byte follows
        JC   RXTMO
        CPI  SLPEE
        JZ   RXUE
        CPI  SLPES
        JZ   RXUS
        JMP  RXSTO            ; malformed escape: keep the byte as-is
RXUE:   MVI  A,SLPEND
        JMP  RXSTO
RXUS:   MVI  A,SLPESC
RXSTO:  MOV  D,A
        MOV  A,H              ; bounds: HL must stay below RXTOP
        CPI  HIGH(RXTOP)
        JNZ  RXST2
        MOV  A,L
        CPI  LOW(RXTOP)
        JNC  RXOVF
RXST2:  MOV  M,D
        INX  H
        INX  B
        JMP  RXLOOP

RXEND:  MOV  A,B
        ORA  C
        JZ   RXLOOP           ; empty frame (END END): ignore
        MOV  H,B
        MOV  L,C
        SHLD RXLEN
        MOV  A,B
        ORA  A
        JNZ  RXLEN2
        MOV  A,C
        CPI  7                ; header + status byte minimum
        JC   RXSHRT
RXLEN2: LDA  RXBUF+2          ; length field must equal what we decoded
        CMP  C
        JNZ  RXBADL
        LDA  RXBUF+3
        CMP  B
        JNZ  RXBADL
        LDA  RXBUF+4          ; checksum: computed with the field zeroed
        PUSH PSW
        XRA  A
        STA  RXBUF+4
        LXI  H,RXBUF
        CALL CKSUM            ; A = computed over BC bytes
        POP  B                ; B = received checksum (was A), C = junk flags
        MOV  C,A
        MOV  A,B
        STA  RXBUF+4          ; put the wire value back
        CMP  C
        JNZ  RXBADC
        ; For XFER, a valid frame for some other device/command is a late
        ; reply to an earlier request that timed out: drop it and keep
        ; listening (each wait is still bounded by TMO).
        LDA  XFLAG
        ORA  A
        JZ   RXOK
        LXI  H,TXBUF
        LDA  RXBUF
        CMP  M
        JNZ  RECV2
        INX  H
        LDA  RXBUF+1
        CMP  M
        JNZ  RECV2
RXOK:   XRA  A
        STA  STAT
        EI
        RET

RXBADC: MVI  A,2
        JMP  RXERR
RXSHRT: MVI  A,7
        JMP  RXERR
RXBADL: MVI  A,8
        JMP  RXERR
RXTMO:  MVI  A,1
        JMP  RXERR2
RXOVF:  MVI  A,3
RXERR2: MOV  H,B              ; record the partial count
        MOV  L,C
        SHLD RXLEN
RXERR:  STA  STAT
        EI
        RET

; ---------------------------------------------------------------- PREP
; HL = parameter byte count. Fills length and checksum in TXBUF.
; Returns Z on success, NZ (STAT=4) if too long.
PREP:   MOV  A,H
        ORA  A
        JNZ  PERR
        MOV  A,L
        CPI  251
        JNC  PERR
        ADI  6                ; total frame length
        STA  TXBUF+2
        MOV  C,A
        XRA  A
        STA  TXBUF+3
        STA  TXBUF+4          ; checksum field is zero while summing
        STA  STAT
        MVI  B,0
        LXI  H,TXBUF
        CALL CKSUM
        STA  TXBUF+4
        XRA  A
        RET
PERR:   MVI  A,4
        STA  STAT
        ORA  A                ; NZ
        RET

; ---------------------------------------------------------------- TXFRM
; Send TXBUF (length at TXBUF+2) as a SLIP frame. CY set on TX timeout.
TXFRM:  MVI  A,SLPEND
        CALL TXB
        RC
        LDA  TXBUF+2
        MOV  C,A
        LXI  H,TXBUF
TX1:    MOV  A,M
        CPI  SLPEND
        JZ   TXE0
        CPI  SLPESC
        JZ   TXE1
        CALL TXB
        RC
TX2:    INX  H
        DCR  C
        JNZ  TX1
        MVI  A,SLPEND
        JMP  TXB              ; final END; TXB's carry is our result

TXE0:   MVI  A,SLPESC
        CALL TXB
        RC
        MVI  A,SLPEE
        CALL TXB
        RC
        JMP  TX2
TXE1:   MVI  A,SLPESC
        CALL TXB
        RC
        MVI  A,SLPES
        CALL TXB
        RC
        JMP  TX2

; ---------------------------------------------------------------- TXB
; Transmit A. Waits for TBRE with a bounded spin. CY set on timeout (STAT=6).
TXB:    PUSH B
        PUSH D
        MOV  B,A
        LXI  D,0
TXW:    IN   UCTRL
        ANI  10H              ; TBRE
        JNZ  TXGO
        DCX  D
        MOV  A,D
        ORA  E
        JNZ  TXW
        MVI  A,6
        STA  STAT
        POP  D
        POP  B
        STC
        RET
TXGO:   MOV  A,B
        OUT  UDATA
        POP  D
        POP  B
        ORA  A                ; CY = 0
        RET

; ---------------------------------------------------------------- RXB
; Receive one byte into A by polling the RST 6.5 pending bit (UART data
; ready). Preserves BC, DE, HL. CY set after TMO tenths of a second.
RXB:    PUSH B
        PUSH D
        LDA  TMO
        MOV  B,A
RXB1:   LXI  D,1770H          ; 6000 x ~42 cycles = 0.1 s at 2.4576 MHz
RXB2:   RIM
        ANI  20H              ; I6.5 pending
        JNZ  RXGOT
        DCX  D
        MOV  A,D
        ORA  E
        JNZ  RXB2
        DCR  B
        JNZ  RXB1
        POP  D
        POP  B
        STC
        RET
RXGOT:  IN   UDATA
        POP  D
        POP  B
        ORA  A                ; CY = 0, A unchanged
        RET

; ---------------------------------------------------------------- CKSUM
; FujiBus checksum over BC bytes at HL: sum += b; sum = (sum>>8)+(sum&0xFF).
; Returns the low byte in A. Clobbers BC, DE, HL.
CKSUM:  LXI  D,0              ; D:E = running sum (D is only ever 0 or 1)
CK1:    MOV  A,M
        ADD  E
        MOV  E,A
        MVI  A,0
        ADC  D                ; A = high byte incl. carry
        ADD  E                ; fold high into low
        MOV  E,A
        MVI  A,0
        ADC  A                ; carry of the fold becomes the new high byte
        MOV  D,A
        INX  H
        DCX  B
        MOV  A,B
        ORA  C
        JNZ  CK1
        MOV  A,E
        RET

; ---------------------------------------------------------------- SETCLK
; CLOCK GET_TIME_FORMAT(simple) -> F923H image -> clock chip.
; Reply payload after the status byte: version, format, cc, yy, mm, dd, hh, mi, ss
SETCLK: MVI  A,CLKDEV
        STA  TXBUF
        MVI  A,CLKFMT
        STA  TXBUF+1
        XRA  A
        STA  TXBUF+5          ; descr
        STA  TXBUF+7          ; format = simple binary (device local time)
        MVI  A,1
        STA  TXBUF+6          ; clock protocol version
        ; No tz_len byte: fujinet-nio only falls back to its configured
        ; timezone when the field is absent; an explicit tz_len of 0 makes
        ; it format in UTC (clock_device.cpp GetTimeFormat).
        LXI  H,2
        CALL XFER
        LDA  STAT
        ORA  A
        RNZ
        LDA  RXBUF+6          ; device status
        ORA  A
        JNZ  SCDEV
        LXI  D,CLKIMG
        LXI  H,RXBUF+15       ; seconds   -> F923/F924
        CALL SPLIT
        LXI  H,RXBUF+14       ; minutes   -> F925/F926
        CALL SPLIT
        LXI  H,RXBUF+13       ; hours     -> F927/F928
        CALL SPLIT
        LXI  H,RXBUF+12       ; day       -> F929/F92A
        CALL SPLIT
        CALL DOW
        STA  CLKIMG+8         ; F92B weekday, 0 = Sunday
        LDA  RXBUF+11
        STA  CLKIMG+9         ; F92C month 1-12 (binary, as the ROM keeps it)
        LXI  D,CLKIMG+10
        LXI  H,RXBUF+10       ; yy        -> F92D/F92E
        CALL SPLIT
        XRA  A
        STA  DTFLAG
        LXI  H,CLKIMG
        DI
        CALL CLKWR            ; ROM writes all ten chip registers
        EI
        XRA  A
        STA  STAT
        RET
SCDEV:  MVI  A,5
        STA  STAT
        RET

; SPLIT: binary value at (HL) 0..99 -> ones digit at (DE), tens at (DE+1). DE += 2.
SPLIT:  MOV  A,M
        MVI  B,0
SP1:    CPI  10
        JC   SP2
        SUI  10
        INR  B
        JMP  SP1
SP2:    STAX D
        INX  D
        MOV  A,B
        STAX D
        INX  D
        RET

; DOW: weekday for 20yy-mm-dd (Sakamoto), A = 0 Sunday .. 6 Saturday.
;   y = yy - (mm < 3);  dow = (y + y/4 + T[mm-1] + dd) mod 7
;   (2000 + y + 500 + y/4 - 20 + 5 is a multiple of 7 plus y + y/4)
DOW:    LDA  RXBUF+10         ; yy
        MOV  B,A
        LDA  RXBUF+11         ; month
        CPI  3
        JNC  DOW1
        DCR  B                ; Jan/Feb belong to the previous year
DOW1:   MOV  C,A
        MOV  A,B
        RRC
        RRC
        ANI  3FH              ; y / 4
        ADD  B
        MOV  B,A
        LXI  H,DOWTAB-1
        MVI  D,0
        MOV  E,C
        DAD  D
        MOV  A,M
        ADD  B
        MOV  B,A
        LDA  RXBUF+12         ; day
        ADD  B                ; worst case 99+24+6+31 = 160, no overflow
DOW2:   CPI  7
        JC   DOW3
        SUI  7
        JMP  DOW2
DOW3:   RET
DOWTAB: DB   0,3,2,5,0,3,5,1,4,6,2,4

CODEND  EQU  $
        END  BASE
