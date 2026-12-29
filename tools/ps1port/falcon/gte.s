; -----------------------------------------------------------------------------
; The original's perspective transforms, on the DSP (gte_dsp.asm).  Included by port.s.
;
; gte_dirty: bit 0, the matrix or the translation, bit 1, the screen's numbers are not the DSP's
; gte_stale: what the DSP still has: bit 0, MAC0; bit 1, MAC1 to 3 and IR1 to 3; bit 2, IR0 (gte.h asks for them)
; and with bit 3 its MAC1 to 3 are those of a colour, whose IR1 to 3 are not below 0
; gte_unlit: bit 0, the light matrix, bit 1, the colours are not the DSP's
; gte_crossed, behind it: gte_data's MAC0 is that of an NCLIP of the three corners in the registers
; No interrupt comes in between: it might draw.
; -----------------------------------------------------------------------------
	xref	gte_data,gte_control
	xdef	gte_rtps,gte_rtpt,gte_rest,gte_fog,gte_dirty,gte_stale,gte_crossed
	xdef	sound_block
	xdef	gte_ncs,gte_nct,gte_nccs,gte_ncct,gte_ncds,gte_ncdt,gte_unlit
G_MATRIX	equ	7
G_SCREEN	equ	9
G_RTPT		equ	11
G_RTPS		equ	13
G_REST		equ	15
G_FOG		equ	17
G_LIGHTS	equ	19
G_COLOURS	equ	21
G_NCS		equ	23
G_NCT		equ	25
G_NCCS		equ	27
G_NCCT		equ	29
G_NCDS		equ	31
G_NCDS0		equ	33
G_SOUND		equ	35
HOST_LOW	equ	HOST_DATA+2		; a word there sends 16 bits

; a0 = HOST, d1 = 1: the bit that says there is room for a word.  Uses d0, a1
gte_params
	bclr	#0,gte_dirty
	beq.s	.screen
	moveq	#G_MATRIX,d0
	lea	gte_control,a1
	bsr.s	.send
	tst.b	gte_dirty
	beq.s	.done
.screen	moveq	#G_SCREEN,d0
	lea	gte_control+24*4,a1
	sf	gte_dirty
.send	btst	d1,(a0)
	beq.s	.send
	move.l	d0,HOST_DATA(a0)
	mulu.w	#3,d0
	neg.w	d0
	add.w	#36,d0				; 16 words after a 7, 10 after a 9
.word	btst	d1,(a0)
	beq.s	.word
	move.w	(a1)+,HOST_LOW(a0)
	dbra	d0,.word
.done	rts

; The host port holds two words on each side, and looking whether there is room or a word takes as long as
; a word.  The DSP (16 million instructions a second) waits in its main loop when a command comes and takes the
; first vertex as fast as the 68030 can send it, the first two words of the second while it finds SZ and the other
; four before SY.  So only the last of them has to look for room, and only SZ, SY and the flags have to be waited for.
PLACE	macro
.y\@	btst	d1,(a0)
	beq.s	.y\@
	move.w	HOST_LOW(a0),(a1)+
	move.w	HOST_LOW(a0),(a1)+
	endm
RESULTS	macro					; SY and SX to (a1)+, SZ five registers behind
.z\@	btst	d1,(a0)
	beq.s	.z\@
	move.w	HOST_LOW(a0),5*4+2(a1)
	PLACE
	endm
GO	macro					; command, the first word's register
	lea	HOST.w,a0
	moveq	#\1,d0
	tst.b	gte_dirty
	bne	.numbers
	move.l	d0,HOST_DATA(a0)
.gone
	endm
NUMBERS	macro					; and the way round when the DSP needs its numbers first
.numbers
	move.l	d0,-(sp)
	moveq	#1,d1
	bsr	gte_params
	move.l	(sp)+,d0
.room	btst	d1,(a0)
	beq.s	.room
	move.l	d0,HOST_DATA(a0)
	lea	gte_data,a1
.taken	btst	#2,(a0)
	beq.s	.taken
	bra	.gone
	endm
gte_rtpt
	ifd	TEST
	addq.l	#1,test_count+4
	endc
	move.w	sr,-(sp)
	move.w	#$2700,sr
	move.l	a2,-(sp)
	lea	gte_data,a2
	GO	G_RTPT
	lea	12*4(a2),a1
	move.w	(a2)+,HOST_LOW(a0)		; Y X and Z of the first
	move.w	(a2)+,HOST_LOW(a0)
	addq.l	#2,a2
	move.w	(a2)+,HOST_LOW(a0)
	move.l	19*4-12*4(a1),16*4-12*4(a1)	; SZ3 to SZ0
	moveq	#0,d1				; the bit that says that there is a word
	move.w	(a2)+,HOST_LOW(a0)
	move.w	(a2)+,HOST_LOW(a0)
	addq.l	#2,a2
	moveq	#1,d0
.first	btst	d1,(a0)
	beq.s	.first
	move.w	HOST_LOW(a0),5*4+2(a1)
	move.w	(a2)+,HOST_LOW(a0)
	move.w	(a2)+,HOST_LOW(a0)
	move.w	(a2)+,HOST_LOW(a0)
	addq.l	#2,a2
.room9	btst	d0,(a0)
	beq.s	.room9
	move.w	(a2),HOST_LOW(a0)
	PLACE
	RESULTS
	RESULTS
	lea	24*4-15*4(a1),a1
.g	btst	d1,(a0)
	beq.s	.g
	move.l	HOST_DATA(a0),d0
	lsl.l	#8,d0
	move.l	d0,gte_control+31*4
	move.w	#$f7ff,gte_stale		; and gte_crossed: MAC0 has NCLIP's result already
	move.l	HOST_DATA(a0),d0
	lsl.l	#8,d0
	asr.l	#8,d0
	move.l	d0,(a1)
	move.l	(sp)+,a2
	move.w	(sp)+,sr
	rts
	NUMBERS

gte_rtps
	ifd	TEST
	addq.l	#1,test_count
	endc
	move.w	sr,-(sp)
	move.w	#$2700,sr
	lea	gte_data,a1
	GO	G_RTPS
	move.w	(a1)+,HOST_LOW(a0)
	move.w	(a1)+,HOST_LOW(a0)
	addq.l	#2,a1
	move.w	(a1),HOST_LOW(a0)
	moveq	#0,d1
	lea	12*4-6(a1),a1
	move.l	4(a1),(a1)+			; the older ones move up while it works
	move.l	4(a1),(a1)+
	move.l	12(a1),8(a1)
	move.l	16(a1),12(a1)
	move.l	20(a1),16(a1)
	RESULTS
.h	btst	d1,(a0)
	beq.s	.h
	move.l	HOST_DATA(a0),d0
	lsl.l	#8,d0
	move.l	d0,gte_control+31*4
	move.w	#$f700,gte_stale		; and not gte_crossed
	move.w	(sp)+,sr
	rts
	NUMBERS

; What else is known of the last vertex, if gte_stale says so: gte_rest, MAC1 to 3 and IR1 to 3; gte_fog, IR0 and MAC0
ASK	macro					; which command
	move.w	sr,-(sp)
	move.w	#$2700,sr
	lea	HOST.w,a0
.ask\@	btst	#1,(a0)
	beq.s	.ask\@
	moveq	#\1,d0
	move.l	d0,HOST_DATA(a0)
	endm
gte_rest
	ASK	G_REST
	lea	gte_data+25*4,a1
	move.l	d2,-(sp)
	moveq	#2,d2
.mac	btst	#0,(a0)
	beq.s	.mac
	move.b	HOST_DATA+3(a0),d1
	ror.l	#8,d1				; bits 24 to 31
.low	btst	#0,(a0)
	beq.s	.low
	move.l	HOST_DATA(a0),d0
	andi.l	#$ffffff,d0
	andi.l	#$ff000000,d1
	or.l	d1,d0
	move.l	d0,(a1)
	move.w	d0,d1
	ext.l	d1
	cmp.l	d0,d1
	beq.s	.fits
	add.l	d0,d0				; to 32767 or -32768
	subx.l	d1,d1
	eori.l	#$7fff,d1
.fits	btst	#3,gte_stale
	beq.s	.signed
	tst.l	d1
	bpl.s	.signed
	moveq	#0,d1
.signed	move.l	d1,(9-25)*4(a1)
	addq.l	#4,a1
	dbra	d2,.mac
	move.l	(sp)+,d2
	bclr	#1,gte_stale
	move.w	(sp)+,sr
	rts
gte_fog
	ASK	G_FOG
	lea	gte_data+24*4,a1
.ir0	btst	#0,(a0)
	beq.s	.ir0
	moveq	#0,d0
	move.w	HOST_LOW(a0),d0
	btst	#2,gte_stale
	beq.s	.has
	move.l	d0,(8-24)*4(a1)
.has	btst	#0,(a0)
	beq.s	.has
	move.l	HOST_DATA(a0),d0
	moveq	#12,d1
	lsl.l	d1,d0
.rest	btst	#0,(a0)
	beq.s	.rest
	move.l	HOST_DATA(a0),d1
	lsl.l	#8,d1
	swap	d1
	lsr.w	#4,d1
	or.w	d1,d0
	btst	#0,gte_stale
	beq.s	.other
	move.l	d0,(a1)
	sf	gte_crossed
.other	andi.b	#$0a,gte_stale
	move.w	(sp)+,sr
	rts

; Vertices in the light: their colours and, on demand, MAC1 to 3 and IR1 to 3.  The original's flags are lost,
; no program looks at them here.  The DSP works for about ten microseconds at one vertex: meanwhile it gets two
; words of the next one, which is what the host port holds
; d1 = 1, a0 = HOST; words from a1, d0 = how many less one.  Uses d0, a1
WORDS	macro
.w\@	btst	d1,(a0)
	beq.s	.w\@
	move.w	(a1)+,HOST_LOW(a0)
	dbra	d0,.w\@
	endm
gte_dim						; what it does not have yet
	bclr	#0,gte_unlit
	beq.s	.colours
	moveq	#G_LIGHTS,d0
	bsr.s	.say
	lea	gte_control+8*4,a1
	moveq	#9,d0
	WORDS
.colours	bclr	#1,gte_unlit
	beq.s	.done
	moveq	#G_COLOURS,d0
	bsr.s	.say
	lea	gte_control+13*4,a1
	moveq	#21,d0
	WORDS
.done	rts
.say	btst	d1,(a0)
	beq.s	.say
	move.l	d0,HOST_DATA(a0)
	rts
LIT	macro					; command, 1 = with RGB
	move.w	sr,-(sp)
	move.w	#$2700,sr
	lea	HOST.w,a0
	moveq	#1,d1
	tst.b	gte_unlit
	beq.s	.has\@
	bsr	gte_dim
.has\@
.r\@	btst	#2,(a0)				; it holds nothing: there is room for two
	beq.s	.r\@
	moveq	#\1,d0
	move.l	d0,HOST_DATA(a0)
	ifne	\2
	move.l	gte_data+6*4,HOST_DATA(a0)
	endc
	lea	gte_data,a1
	endm
VERTEX	macro					; y x z from (a1)+
.v\@	btst	#2,(a0)
	beq.s	.v\@
	move.w	(a1)+,HOST_LOW(a0)
	move.w	(a1)+,HOST_LOW(a0)
	endm
DEPTH	macro
	addq.l	#2,a1
.t\@	btst	d1,(a0)
	beq.s	.t\@
	move.w	(a1)+,HOST_LOW(a0)
	endm
COLOUR	macro					; to where
.c\@	btst	#0,(a0)
	beq.s	.c\@
	move.l	HOST_DATA(a0),\1
	move.b	gte_data+6*4,\1
	endm
gte_ncs	LIT	G_NCS,0
	bra	gte_one
gte_nccs
	LIT	G_NCCS,1
	bra	gte_one
gte_ncds
	btst	#2,gte_stale			; IR0 is there
	beq	.with
	LIT	G_NCDS,1
	bra	gte_one
.with	LIT	G_NCDS0,1
.t	btst	d1,(a0)
	beq.s	.t
	move.w	gte_data+8*4+2,HOST_LOW(a0)
gte_one
	VERTEX
	DEPTH
	lea	gte_data+20*4,a1
	move.l	4(a1),(a1)+
	move.l	4(a1),(a1)+
	COLOUR	(a1)
	bra	gte_lit
gte_ncdt					; three times that; IR0 stays where it is
	move.l	gte_data,-(sp)
	move.l	gte_data+4,-(sp)
	bsr	gte_ncds
	move.l	gte_data+2*4,gte_data
	move.l	gte_data+3*4,gte_data+4
	bsr	gte_ncds
	move.l	gte_data+4*4,gte_data
	move.l	gte_data+5*4,gte_data+4
	bsr	gte_ncds
	move.l	(sp)+,gte_data+4
	move.l	(sp)+,gte_data
	rts
gte_nct	LIT	G_NCT,0
	bra	gte_three
gte_ncct
	LIT	G_NCCT,1
gte_three
	VERTEX
	DEPTH
	VERTEX
	COLOUR	gte_data+20*4
	DEPTH
	VERTEX
	COLOUR	gte_data+21*4
	DEPTH
	COLOUR	gte_data+22*4
gte_lit	clr.l	gte_control+31*4
	ori.b	#$0a,gte_stale
	move.w	(sp)+,sr
	rts

; void sound_block(const u32 *from, u8 *full, u8 *half, s32 *state, u32 scale, u32 g, u32 f): 16 bytes of a sound's
; samples into codes, 28 at the full rate and 14 at half of it.  STATE: the last sample and the one before, << 8.
; The DSP works on the samples while they come and on the codes while they go
sound_block
	movem.l	d2-d3/a2-a3,-(sp)
	movem.l	16+4(sp),d0/a1-a3		; from, full, half, state
	movem.l	16+20(sp),d1-d3			; scale, g, f
	move.w	sr,-(sp)
	move.w	#$2700,sr
	lea	HOST.w,a0
ROOM	macro
.r\@	btst	#1,(a0)
	beq.s	.r\@
	endm
	ROOM
	move.l	#G_SOUND,HOST_DATA(a0)
	ROOM
	move.l	d1,HOST_DATA(a0)
	ROOM
	move.l	d2,HOST_DATA(a0)
	ROOM
	move.l	d3,HOST_DATA(a0)
	ROOM
	move.l	4(a3),HOST_DATA(a0)
	ROOM
	move.l	(a3),HOST_DATA(a0)
	move.l	d0,a0
	movem.l	(a0),d0-d3
	lea	HOST.w,a0
	swap	d0
	ROOM
	move.w	d0,HOST_LOW(a0)
	ROOM
	move.w	d1,HOST_LOW(a0)
	swap	d1
	ROOM
	move.w	d1,HOST_LOW(a0)
	ROOM
	move.w	d2,HOST_LOW(a0)
	swap	d2
	ROOM
	move.w	d2,HOST_LOW(a0)
	ROOM
	move.w	d3,HOST_LOW(a0)
	swap	d3
	ROOM
	move.w	d3,HOST_LOW(a0)
	moveq	#13,d1
.two	btst	#0,(a0)
	beq.s	.two
	move.l	HOST_DATA(a0),d0
	move.b	d0,(a2)+
	lsr.l	#8,d0
	move.w	d0,(a1)+
	dbra	d1,.two
	moveq	#1,d1
.state	btst	#0,(a0)
	beq.s	.state
	move.l	HOST_DATA(a0),(a3)+
	dbra	d1,.state
	move.w	(sp)+,sr
	movem.l	(sp)+,d2-d3/a2-a3
	rts
