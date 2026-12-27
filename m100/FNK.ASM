; FNK.ASM - FujiNet kernel for the Tandy Model 100 / 102
;
; Sits below the FUJI driver (EC00H) and uses it only through its fixed
; vectors. Together they are the resident kernel, E000H-F5EFH. Apps (.CO
; files on a TNFS/host filesystem) are streamed by CORUN straight to their
; load address in the app window below E000H and are never stored as RAM
; files. See docs/co-apps.md.
;
; Jump table (CALL addr,A,HL from BASIC; CALL from asm/C):
;   E000 57344 LAUNCH   launcher UI. Returns with FORG = ORG of the chosen app,
;                       0 = quit
;   E003 57347 CORUN    stream the selected .CO into place, CALL its entry,
;                       close the port and return when the app returns
;   E006 57350 COSEL    HL -> NUL-terminated URI: read + check the .CO header,
;                       FORG = load address. A / FERR = status
;   E009 57353 NOPEN    (not yet)
;   E00C 57356 NREAD    (not yet)
;   E00F 57359 NCLOSE   (not yet)
;   E012 57362 FREAD    HL -> URI, DE -> buffer, BC = max (<= 1024), offset in
;                       FOFF -> HL = bytes read, FEOF, FOFF advanced. A / FERR
;   E015 57365 XFER     the driver's XFER (EC03H)
;   E018 57368 KGET     (not yet)
;   E01B 57371 KPUT     (not yet)
;   E01E 57374 EXIT     close the port, go to the ROM MENU
;
; Status codes (A and FERR): 0 ok, 1-8 driver STAT, 80H+n device status n,
;   20H short .CO header, 21H .CO does not fit below the kernel,
;   22H HIMEM above the app's start (CLEAR first), 23H file ended early,
;   24H nothing selected, 25H URI too long, 0FFH not implemented.

        ORG  0E000H

KBASE   EQU  0E000H
ABIVER  EQU  1

; ---- FUJI driver ABI v2 (m100/FUJI.ASM)
DINIT   EQU  0EC00H
DXFER   EQU  0EC03H
DCLOSE  EQU  0EC0CH
DSETCLK EQU  0EC0FH
DSTAT   EQU  0EC12H
TXBUF   EQU  0F000H
RXBUF   EQU  0F100H

; ---- ROM (US Model 100 / 102)
HIMEM   EQU  0F5F4H           ; BASIC's HIMEM (CLEAR n,HIMEM writes it)
CHROUT  EQU  4B44H            ; print A on the LCD
CLSR    EQU  4231H            ; clear the screen
CURPOS  EQU  427CH            ; cursor to H = column 1-40, L = row 1-8
CURON   EQU  4249H
CUROFF  EQU  424EH
KYREAD  EQU  12CBH            ; wait for a key -> A
MENU    EQU  5797H            ; ROM main menu

FILEDEV EQU  0FEH             ; FujiBus FILE device
FREADC  EQU  03H              ;   READ
FLISTC  EQU  07H              ;   LIST_PAGES
CHUNK   EQU  1024             ; FILE READ size; reply fits RXBUF (1264)
PGSIZE  EQU  6                ; launcher entries per screen
NAMMAX  EQU  24               ; longest name the launcher keeps
SLOT    EQU  28               ; FTAB slot: flags, size16, name[25]

; ---------------------------------------------------------------- vectors
        JMP  LAUNCH           ; E000
        JMP  CORUN            ; E003
        JMP  COSEL            ; E006
        JMP  NOTIMP           ; E009 NOPEN
        JMP  NOTIMP           ; E00C NREAD
        JMP  NOTIMP           ; E00F NCLOSE
        JMP  FREAD            ; E012
        JMP  DXFER            ; E015
        JMP  NOTIMP           ; E018 KGET
        JMP  NOTIMP           ; E01B KPUT
        JMP  EXIT             ; E01E
        JMP  NOTIMP           ; E021 reserved
        JMP  NOTIMP           ; E024
        JMP  NOTIMP           ; E027
        JMP  NOTIMP           ; E02A
KSIG:   DB   'F','K',ABIVER   ; E02D 57389: FN.BA checks this to see whether the
                              ; kernel is present and current (reinstalls if not)

NOTIMP: MVI  A,0FFH
        JMP  SETERR

; ---------------------------------------------------------------- EXIT
EXIT:   CALL DCLOSE
        JMP  MENU

; ================================================================ LAUNCH
; The FujiNet app launcher. Lists *.CO (and directories) under the base URI
; in FHOST, 6 per screen. A digit runs an app or opens a directory.
LAUNCH: CALL DINIT
        CALL DATINI
        LXI  H,0
        SHLD FORG
        LDA  FHOST
        ORA  A
        CZ   ASKHST
        LDA  FHOST
        ORA  A
        JZ   LQUIT
LHOME:  LXI  H,FHOST
        LXI  D,FCWD
        CALL STRCPY
LTOP:   XRA  A
        STA  FPAGE
LLIST:  CALL CLS
        LXI  H,MLIST
        CALL PUTS
        CALL LISTPG
        JZ   LDRAW
        CALL SHOWER           ; listing failed: empty screen, H/Q still work
        XRA  A
        STA  FCNT
        STA  FMORE
LDRAW:  CALL DRAW
LKEY:   CALL GETK
        CALL UPPER
        CPI  'Q'
        JZ   LQUIT
        CPI  1BH              ; ESC
        JZ   LQUIT
        CPI  'N'
        JNZ  LK1
        LDA  FMORE
        ORA  A
        JZ   LKEY
        LXI  H,FPAGE
        INR  M
        JMP  LLIST
LK1:    CPI  'P'
        JNZ  LK2
        LXI  H,FPAGE
        MOV  A,M
        ORA  A
        JZ   LKEY
        DCR  M
        JMP  LLIST
LK2:    CPI  'U'
        JNZ  LK3
        CALL UPDIR
        JMP  LTOP
LK3:    CPI  'H'
        JNZ  LK4
        CALL ASKHST
        JMP  LHOME
LK4:    CPI  'C'
        JNZ  LK5
        CALL STLINE
        LXI  H,MCLK
        CALL PUTS
        CALL DSETCLK
        LDA  DSTAT
        ORA  A
        CNZ  SHOWER
        JMP  LDRAW
LK5:    SUI  '1'              ; digit 1..FCNT
        JC   LKEY
        MOV  B,A
        LDA  FCNT
        CMP  B
        JZ   LKEY
        JC   LKEY
        MOV  A,B              ; HL = FTAB + B * SLOT
        LXI  H,FTAB
        LXI  D,SLOT
LK6:    ORA  A
        JZ   LK7
        DAD  D
        DCR  A
        JMP  LK6
LK7:    MOV  A,M              ; flags: bit0 = directory
        INX  H
        INX  H
        INX  H                ; HL -> name
        ANI  1
        JZ   LRUN
        ; directory: FCWD += name + "/"
        PUSH H
        CALL STRLEN           ; A = name length
        MOV  B,A
        LXI  H,FCWD
        CALL STRLEN
        ADD  B
        CPI  100              ; keeps FCWD + name inside FURI
        POP  H
        JNC  LKEY             ; path would not fit: ignore
        PUSH H
        LXI  H,FCWD
        CALL STREND           ; DE -> NUL of FCWD
        POP  H
        CALL STRCPY
        MVI  A,'/'
        STAX D
        INX  D
        XRA  A
        STAX D
        JMP  LTOP
LRUN:   PUSH H                ; FURI = FCWD + name
        LXI  H,FCWD
        LXI  D,FURI
        CALL STRCPY
        POP  H
        PUSH H
        CALL STRCPY
        CALL STLINE
        LXI  H,MLOAD
        CALL PUTS
        POP  H
        CALL PUTS
        LXI  H,FURI
        CALL COSEL
        JZ   LDONE
        CALL SHOWER
        JMP  LDRAW
LDONE:  XRA  A                ; FORG holds the app's start; BASIC CLEARs and CORUNs
        JMP  SETERR
LQUIT:  LXI  H,0
        SHLD FORG
        CALL DCLOSE
        CALL CLS
        XRA  A
        JMP  SETERR

; ---------------------------------------------------------------- DATINI
; Initialise the data area once (no 'FN' signature yet).
DATINI: LDA  FSIG
        CPI  'F'
        JNZ  DI1
        LDA  FSIG+1
        CPI  'N'
        RZ
DI1:    LXI  H,FSIG
        LXI  B,DATEND-FSIG
DI2:    MVI  M,0
        INX  H
        DCX  B
        MOV  A,B
        ORA  C
        JNZ  DI2
        MVI  A,'F'
        STA  FSIG
        MVI  A,'N'
        STA  FSIG+1
        MVI  A,ABIVER
        STA  FABI
        RET

; ---------------------------------------------------------------- ASKHST
; Ask for the TNFS host. "host" -> tnfs://host/m100/ ; anything with a ':'
; is taken as the full base URI (e.g. host:/m100/). ESC/empty keeps the old.
ASKHST: CALL CLS
        LXI  H,MHOST
        CALL PUTS
        LDA  FHOST
        ORA  A
        JZ   AH1
        LXI  H,MNOW
        CALL PUTS
        LXI  H,FHOST
        CALL PUTS
AH1:    LXI  H,0103H
        CALL GOTO
        MVI  A,'>'
        CALL PUTC
        MVI  A,' '
        CALL PUTC
        LXI  H,FURI           ; scratch
        MVI  B,40
        CALL INPUT
        LDA  FURI
        ORA  A
        RZ
        LXI  H,FURI           ; any ':' ?
AH2:    MOV  A,M
        ORA  A
        JZ   AH4
        CPI  ':'
        JZ   AH3
        INX  H
        JMP  AH2
AH3:    LXI  H,FURI           ; full URI
        LXI  D,FHOST
        CALL STRCPY
        DCX  D
        LDAX D
        INX  D
        CPI  '/'
        RZ
        MVI  A,'/'
        STAX D
        INX  D
        XRA  A
        STAX D
        RET
AH4:    LXI  H,MTNFS          ; tnfs:// + host + /m100/
        LXI  D,FHOST
        CALL STRCPY
        LXI  H,FURI
        CALL STRCPY
        LXI  H,MM100
        JMP  STRCPY

; ---------------------------------------------------------------- UPDIR
; Drop the last path component of FCWD, never above the base in FHOST.
UPDIR:  LXI  H,FHOST
        CALL STRLEN
        MOV  B,A
        LXI  H,FCWD
        CALL STRLEN
        CMP  B
        RZ
        RC
        MOV  E,A              ; HL -> last char (the trailing '/')
        MVI  D,0
        DAD  D
        DCX  H
UD1:    DCX  H
        MOV  A,M
        CPI  '/'
        JNZ  UD1
        INX  H
        MVI  M,0
        RET

; ---------------------------------------------------------------- LISTPG
; FILE LIST_PAGES of FCWD, page FPAGE, filter *.CO -> FTAB/FCNT/FMORE.
; Z on success.
LISTPG: XRA  A
        STA  FCNT
        STA  FMORE
        LXI  H,FCWD
        CALL URIHDR
        RNZ
        LDA  FPAGE            ; u16 page
        STAX D
        INX  D
        XRA  A
        STAX D
        INX  D
        LXI  H,LSTPAR         ; pagesize, budget, flags, maxname, filter
        MVI  B,LSTEND-LSTPAR
LP0:    MOV  A,M
        STAX D
        INX  H
        INX  D
        DCR  B
        JNZ  LP0
        MVI  B,FLISTC
        CALL FXFER
        RNZ
        LDA  RXBUF+8          ; flags: bit0 = more pages
        ANI  1
        STA  FMORE
        LDA  RXBUF+18         ; page count
        ORA  A
        RZ
        LDA  RXBUF+19         ; entries on this page
        CPI  PGSIZE+1
        JC   LP1
        MVI  A,PGSIZE
LP1:    STA  FCNT
        ORA  A
        RZ
        MOV  B,A
        LXI  H,RXBUF+22
        LXI  D,FTAB
LP2:    MOV  A,M              ; entry flags
        STAX D
        INX  H
        INX  D
        MOV  C,M              ; name length
        INX  H
        PUSH D                ; slot+1
        INX  D
        INX  D                ; slot+3 = name
        MOV  A,C
        CPI  NAMMAX+1
        JC   LP3
        MVI  C,NAMMAX         ; device already cuts to NAMMAX; belt and braces
LP3:    MOV  A,C
        ORA  A
        JZ   LP5
LP4:    MOV  A,M
        STAX D
        INX  H
        INX  D
        DCR  C
        JNZ  LP4
LP5:    XRA  A
        STAX D
        POP  D                ; slot+1: size, low 16 bits
        MOV  A,M
        STAX D
        INX  H
        INX  D
        MOV  A,M
        STAX D
        INX  H
        INX  H                ; skip size high word and mtime
        INX  H
        INX  H
        INX  H
        INX  H
        INX  H
        PUSH B
        XCHG
        LXI  B,SLOT-2
        DAD  B
        XCHG
        POP  B
        DCR  B
        JNZ  LP2
        XRA  A
        RET

LSTPAR: DB   PGSIZE
        DW   1000             ; reply budget after the header
        DB   3                ; sort by name, directories first
        DB   NAMMAX
        DB   4,"*.CO"
LSTEND  EQU  $

; ---------------------------------------------------------------- DRAW
DRAW:   CALL CLS
        LXI  H,MTITLE
        CALL PUTS
        LXI  H,FCWD           ; path: the last 24 characters
        CALL STRLEN
        SUI  24
        JC   DR1
        MOV  E,A
        MVI  D,0
        DAD  D
DR1:    CALL PUTS
        LXI  H,2401H          ; page number, top right
        CALL GOTO
        MVI  A,'p'
        CALL PUTC
        LDA  FPAGE
        INR  A
        MOV  L,A
        MVI  H,0
        CALL PUTDEC
        LDA  FMORE
        ORA  A
        MVI  A,'+'
        CNZ  PUTC
        LDA  FCNT
        ORA  A
        JNZ  DR2
        LXI  H,0103H
        CALL GOTO
        LXI  H,MNONE
        CALL PUTS
        JMP  DR5
DR2:    MOV  B,A
        MVI  C,1              ; row counter / entry number
        LXI  H,FTAB
DR3:    PUSH H
        PUSH B
        MOV  A,C
        INR  A
        MOV  L,A
        MVI  H,1
        CALL GOTO
        POP  B
        MOV  A,C
        ADI  '0'
        CALL PUTC
        MVI  A,' '
        CALL PUTC
        POP  H
        PUSH H
        PUSH B
        MOV  A,M              ; flags
        INX  H
        MOV  E,M
        INX  H
        MOV  D,M
        INX  H
        PUSH PSW
        PUSH D
        CALL PUTS             ; name
        POP  D
        POP  PSW
        ANI  1
        JZ   DR4
        MVI  A,'/'
        CALL PUTC
        JMP  DR4B
DR4:    POP  B                ; file: size at column 32
        PUSH B
        PUSH D
        MOV  A,C
        INR  A
        MOV  L,A
        MVI  H,32
        CALL GOTO
        POP  H
        CALL PUTDEC
DR4B:   POP  B
        POP  H
        LXI  D,SLOT
        DAD  D
        INR  C
        DCR  B
        JNZ  DR3
DR5:    CALL STLINE
        LXI  H,MKEYS
        JMP  PUTS

; ---------------------------------------------------------------- SHOWER
; Show "Error XX" on the status line and wait for a key. A = code.
SHOWER: PUSH PSW
        CALL STLINE
        LXI  H,MERR
        CALL PUTS
        POP  PSW
        CALL PUTHEX
        LXI  H,MANY
        CALL PUTS
        JMP  GETK

; STLINE: cursor to row 8, blank it, cursor back to column 1.
STLINE: LXI  H,0108H
        CALL GOTO
        MVI  B,39
SL1:    MVI  A,' '
        CALL PUTC
        DCR  B
        JNZ  SL1
        LXI  H,0108H
        JMP  GOTO

; ---------------------------------------------------------------- INPUT
; Line input into HL, at most B characters, NUL-terminated. ESC -> empty.
INPUT:  CALL CURON
        MVI  C,0
IN1:    CALL GETK
        CPI  0DH
        JZ   IN9
        CPI  1BH
        JZ   IN8
        CPI  08H
        JZ   IN2
        CPI  7FH
        JZ   IN2
        CPI  20H
        JC   IN1
        MOV  D,A
        MOV  A,C
        CMP  B
        JNC  IN1
        MOV  M,D
        INX  H
        INR  C
        MOV  A,D
        CALL PUTC
        JMP  IN1
IN2:    MOV  A,C
        ORA  A
        JZ   IN1
        DCX  H
        DCR  C
        MVI  A,08H
        CALL PUTC
        MVI  A,' '
        CALL PUTC
        MVI  A,08H
        CALL PUTC
        JMP  IN1
IN8:    MOV  A,C              ; ESC: back to the start of the buffer
        CMA
        INR  A
        JZ   IN9
        MOV  E,A
        MVI  D,0FFH
        DAD  D
IN9:    MVI  M,0
        JMP  CUROFF

; ================================================================ COSEL
; HL -> URI. Copies it to FURI, reads the 6-byte .CO header (start, length,
; entry) and checks that the image fits between 8000H and KBASE with its
; entry inside. On success FORG = start.
COSEL:  PUSH H
        LXI  H,0
        SHLD FORG
        POP  H
        LXI  D,FURI           ; copy the URI (HL may already be FURI)
        MVI  B,127
CS1:    MOV  A,M
        STAX D
        ORA  A
        JZ   CS2
        INX  H
        INX  D
        DCR  B
        JNZ  CS1
        MVI  A,25H
        JMP  SETERR
CS2:    CALL DINIT
        CALL ZOFF
        LXI  H,FURI
        LXI  D,FHDR
        LXI  B,6
        CALL FREAD
        RNZ
        MOV  A,L              ; must have all 6 bytes
        CPI  6
        JNZ  CSSHRT
        MOV  A,H
        ORA  A
        JNZ  CSSHRT
        ; end = start + len: no carry, <= KBASE, len > 0
        LHLD FLEN
        MOV  A,H
        ORA  L
        JZ   CSFIT
        XCHG                  ; DE = len
        LHLD FSTART
        MOV  A,H
        CPI  80H              ; start >= 8000H (RAM)
        JC   CSFIT
        DAD  D                ; HL = end
        JC   CSFIT
        XCHG                  ; DE = end
        LXI  H,KBASE
        CALL CMPHD            ; KBASE - end: CY if end > KBASE
        JC   CSFIT
        ; start <= entry < end
        LHLD FENTRY
        CALL CMPHD            ; entry - end: must borrow (entry < end)
        JNC  CSFIT
        XCHG                  ; DE = entry
        LHLD FSTART
        XCHG                  ; HL = entry, DE = start
        CALL CMPHD            ; entry - start: no borrow
        JC   CSFIT
        LHLD FSTART
        SHLD FORG
        XRA  A
        JMP  SETERR
CSSHRT: MVI  A,20H
        JMP  SETERR
CSFIT:  MVI  A,21H
        JMP  SETERR

; ================================================================ CORUN
; Stream the image selected by COSEL to its load address, CALL its entry,
; then close the port and return (to BASIC) when the app returns.
CORUN:  LHLD FORG
        MOV  A,H
        ORA  L
        MVI  A,24H
        JZ   SETERR
        XCHG                  ; DE = start
        LHLD HIMEM            ; start must be >= HIMEM (BASIC owns below)
        XCHG                  ; HL = start, DE = HIMEM
        CALL CMPHD
        MVI  A,22H
        JC   SETERR
        CALL ZOFF
        MVI  A,6              ; image follows the header
        STA  FOFF
        LHLD FSTART
        SHLD FDST
        LHLD FLEN
        SHLD FLEFT
        CALL DINIT
CR1:    LHLD FLEFT
        MOV  A,H
        ORA  L
        JZ   CRGO
        LXI  D,CHUNK          ; BC = min(left, CHUNK)
        CALL CMPHD            ; left - CHUNK
        MOV  B,H
        MOV  C,L
        JC   CR2
        LXI  B,CHUNK
CR2:    LHLD FDST
        XCHG
        LXI  H,FURI
        CALL FREAD
        RNZ
        MOV  A,H
        ORA  L
        MVI  A,23H
        JZ   SETERR
        XCHG                  ; DE = count
        LHLD FDST
        DAD  D
        SHLD FDST
        LHLD FLEFT
        MOV  A,L
        SUB  E
        MOV  L,A
        MOV  A,H
        SBB  D
        MOV  H,A
        SHLD FLEFT
        MVI  A,'.'
        CALL PUTC
        JMP  CR1
CRGO:   CALL CLS
        LXI  H,0              ; remember SP: an app that returns with SP
        DAD  SP               ; moved still gets back to BASIC intact
        SHLD FSP
        LHLD FENTRY
        CALL CALLHL           ; run the app; z88dk's crt returns here
        LHLD FSP
        SPHL
        CALL DCLOSE
        XRA  A
        JMP  SETERR
CALLHL: PCHL

; ================================================================ FREAD
; HL -> NUL-terminated URI, DE -> destination, BC = max bytes.
; FILE READ at FOFF. Copies the data to DE, advances FOFF, sets FEOF.
; Returns HL = byte count, A = status (Z on success).
FREAD:  PUSH D                ; destination
        PUSH B                ; max
        CALL URIHDR
        JNZ  FRE2
        LXI  H,FOFF           ; u32 offset
        MVI  C,4
FR3:    MOV  A,M
        STAX D
        INX  H
        INX  D
        DCR  C
        JNZ  FR3
        POP  B                ; u16 max
        MOV  A,C
        STAX D
        INX  D
        MOV  A,B
        STAX D
        INX  D
        MVI  B,FREADC
        CALL FXFER
        POP  D                ; destination
        RNZ
        LDA  RXBUF+8          ; flags: bit 0 = EOF
        ANI  1
        STA  FEOF
        LHLD RXBUF+15         ; data length
        PUSH H
        MOV  B,H
        MOV  C,L
        LXI  H,RXBUF+17
        CALL MOVE             ; BC bytes HL -> DE
        POP  B                ; count
        LHLD FOFF             ; FOFF += count (32-bit)
        DAD  B
        SHLD FOFF
        JNC  FR5
        LHLD FOFF+2
        INX  H
        SHLD FOFF+2
FR5:    MOV  H,B
        MOV  L,C
        XRA  A
        JMP  SETERR
FRE2:   POP  B
        POP  D
        RET

; ---------------------------------------------------------------- URIHDR
; Common FILE request prefix at TXBUF+6: version 1, u16 length, URI bytes.
; HL -> NUL-terminated URI. Returns DE -> next parameter byte, Z on success
; (A = 25H, NZ if the URI is longer than 240 bytes).
URIHDR: LXI  D,TXBUF+9
        MVI  C,0
UH1:    MOV  A,M
        ORA  A
        JZ   UH2
        STAX D
        INX  H
        INX  D
        INR  C
        MOV  A,C
        CPI  241
        JC   UH1
        MVI  A,25H
        JMP  SETERR
UH2:    MVI  A,1
        STA  TXBUF+6
        MOV  A,C
        STA  TXBUF+7
        XRA  A
        STA  TXBUF+8
        RET

; ---------------------------------------------------------------- FXFER
; Send a FILE request: B = command, DE = end of the parameters.
; Z on success; else A = status (driver 1-8 or 80H + device status), FERR set.
FXFER:  MOV  A,E
        SUI  LOW(TXBUF+6)
        MOV  L,A
        MOV  A,D
        SBI  HIGH(TXBUF+6)
        MOV  H,A
        MVI  A,FILEDEV
        STA  TXBUF
        MOV  A,B
        STA  TXBUF+1
        XRA  A
        STA  TXBUF+5          ; descr
        CALL DXFER
        LDA  DSTAT
        ORA  A
        JNZ  SETERR
        LDA  RXBUF+6          ; device status
        ORA  A
        RZ
        ORI  80H
        JMP  SETERR

; ================================================================ helpers
; SETERR: FERR = A, return with flags of A (Z only if A = 0).
SETERR: STA  FERR
        ORA  A
        RET

; CMPHD: HL - DE, flags only (CY = HL < DE, Z only meaningful for the low
; byte). Preserves HL, DE.
CMPHD:  MOV  A,L
        SUB  E
        MOV  A,H
        SBB  D
        RET

; MOVE: copy BC bytes from HL to DE (ascending). Clobbers A, BC, DE, HL.
MOVE:   MOV  A,B
        ORA  C
        RZ
        MOV  A,M
        STAX D
        INX  H
        INX  D
        DCX  B
        JMP  MOVE

; ZOFF: FOFF = 0
ZOFF:   LXI  H,0
        SHLD FOFF
        SHLD FOFF+2
        RET

; STRCPY: HL -> src, DE -> dst. Copies through the NUL; returns DE -> the
; NUL in dst (ready to append), HL past the src NUL.
STRCPY: MOV  A,M
        STAX D
        ORA  A
        INX  H
        RZ
        INX  D
        JMP  STRCPY
; STREND: DE -> the NUL of the string at HL.
STREND: MOV  D,H
        MOV  E,L
SE1:    LDAX D
        ORA  A
        RZ
        INX  D
        JMP  SE1
; STRLEN: A = length of the string at HL (max 255). Preserves BC, HL.
STRLEN: PUSH H
        PUSH B
        MVI  B,0
SN1:    MOV  A,M
        ORA  A
        JZ   SN2
        INX  H
        INR  B
        JMP  SN1
SN2:    MOV  A,B
        POP  B
        POP  H
        RET

UPPER:  CPI  'a'
        RC
        CPI  'z'+1
        RNC
        SUI  20H
        RET

; ---- screen and keyboard (all preserve BC, DE, HL)
PUTC:   PUSH PSW
        PUSH B
        PUSH D
        PUSH H
        CALL CHROUT
        JMP  POPALL
CLS:    PUSH PSW
        PUSH B
        PUSH D
        PUSH H
        CALL CLSR
        JMP  POPALL
GOTO:   PUSH PSW              ; H = column, L = row
        PUSH B
        PUSH D
        PUSH H
        CALL CURPOS
        JMP  POPALL
GETK:   PUSH B
        PUSH D
        PUSH H
        CALL KYREAD
        POP  H
        POP  D
        POP  B
        RET
POPALL: POP  H
        POP  D
        POP  B
        POP  PSW
        RET

; PUTS: print the NUL-terminated string at HL. HL ends past the NUL.
PUTS:   MOV  A,M
        INX  H
        ORA  A
        RZ
        CALL PUTC
        JMP  PUTS

; PUTHEX: A as two hex digits.
PUTHEX: PUSH PSW
        RRC
        RRC
        RRC
        RRC
        CALL PH1
        POP  PSW
PH1:    ANI  0FH
        ADI  '0'
        CPI  '9'+1
        JC   PUTC
        ADI  7
        JMP  PUTC

; PUTDEC: HL as unsigned decimal.
PUTDEC: MVI  B,0              ; digit count
PD1:    CALL DIV10            ; HL = HL / 10, A = remainder
        PUSH PSW
        INR  B
        MOV  A,H
        ORA  L
        JNZ  PD1
PD2:    POP  PSW
        ADI  '0'
        CALL PUTC
        DCR  B
        JNZ  PD2
        RET
; DIV10: HL = HL / 10, A = HL mod 10. Preserves B.
DIV10:  PUSH B
        MVI  B,16
        XRA  A
DV1:    DAD  H
        RAL
        CPI  10
        JC   DV2
        SUI  10
        INX  H
DV2:    DCR  B
        JNZ  DV1
        POP  B
        RET

; ---- strings
MTITLE: DB   "FujiNet ",0
MLOAD:  DB   "Loading ",0
MLIST:  DB   "Reading directory...",0
MHOST:  DB   "FujiNet apps: TNFS host (or URI)",0
MNOW:   DB   13,10,"Enter = ",0
MTNFS:  DB   "tnfs://",0
MM100:  DB   "/m100/",0
MNONE:  DB   "(no apps here)",0
MKEYS:  DB   "N)ext P)rev U)p H)ost C)lock Q)uit",0
MCLK:   DB   "Setting clock...",0
MERR:   DB   "Error ",0
MANY:   DB   " - any key",0

CODEND  EQU  $

; ================================================================ data
; E900-EBFF. Not part of the code image: LAUNCH initialises it only when the
; 'FN' signature is missing, so kernel updates keep the host and app keys.
        ORG  0E900H
FSIG:   DS   2                ; E900 'F','N'
FABI:   DS   1                ; E902 ABI version
FORG:   DS   2                ; E903 selected app's load address, 0 = none
FNHND:  DS   2                ; E905 network handle
FOFF:   DS   4                ; E907 file/network offset
FHDR:                         ; E90B .CO header of the selected app
FSTART: DS   2
FLEN:   DS   2
FENTRY: DS   2
FEOF:   DS   1                ; E911
FERR:   DS   1                ; E912 last status
FDST:   DS   2                ; E913 CORUN destination
FLEFT:  DS   2                ; E915 CORUN bytes left
FPAGE:  DS   1                ; E917 launcher page
FCNT:   DS   1                ; E918 entries on screen
FMORE:  DS   1                ; E919 more pages after this one
FSP:    DS   2                ; E91A SP saved by CORUN while the app runs
        ORG  0E920H
FURI:   DS   128              ; E920 selected .CO URI (also input scratch)
FCWD:   DS   128              ; E9A0 launcher's current directory URI
FHOST:  DS   64               ; EA20 launcher base URI (tnfs://host/m100/)
FTAB:   DS   6*SLOT           ; EA60 launcher entries
        ORG  0EB10H
FKEYS:  DS   240              ; EB10 app keys: 3 x (creator2 app1 key1 len1 value64)
DATEND  EQU  $                ; EC00

        END
