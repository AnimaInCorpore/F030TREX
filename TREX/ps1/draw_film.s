; -----------------------------------------------------------------------------
; The spans of a film.  16-bit units, written by ps1_dsp.asm; a span or command
; begins with code<<8 | x, and code is the distance of its routine from .pixels
; in words:
;
;   (SHORT-n)*PIXEL | x  n = 1..SHORT pixels; a texel address V<<8 | U for each
;   C_STEPS | x          up to BLOCK pixels, U and V in steps: (SHORT-n) *
;                        STEP_BYTES, V in Q8.8, U's fraction << 8 | U
;   C_LONG | x           more: the same for those that do not fill a block, then
;                        the number of full blocks, V, U
;   C_STEP | u           the steps for these: whole texels of U; its fraction << 8
;                        (less 1 if V's step is negative), V's in Q8.8
;   C_ROW | r            place of the next span: (row * WIDTH + column) / 4
;   C_TRI | r            a triangle: number * 8, place
;   C_END | 0            the picture is complete
;   C_DARK | x           so many pixels, which become half as bright once everything
;                        is drawn (the race's shadows, ridge.s)
;   C_COPY | x           so many pixels, V in Q8.8, U: the texels as they are
;   C_PAIR | x           so many pixels, V, U as for C_LONG: two pixels for each step.
;   C_ODD | x            The same after a first single pixel, which is not counted
;   C_SPEC | x           so many pixels, V, U: they mix with what is behind them and
;                        wait until all else is drawn (LV_SHOW, show.s)
;   C_KIND | 0           comes before its triangle's first one: what to do then
;
; Spans count their x from the place, and the next one is a row further down.
; Triangles come front to back without the pixels that others hide, so their
; order does not matter here.
;
; a0 triangle table   a1 stream   a2 screen   a3 row   a4 colours, not if DIRECT
; a5 texture   a6 .pixels   d0.b code   d1.b x   d5 row length
; stepping: d0 = U's fraction:V, d1.b = U, d2 and d7.b their steps, d6 count
; D3.w is the texel address, then the colour in a pair. D4 holds the page
; base for Ridge, or a zero-extended palette index for indexed textures.
; Only .h_tri and .h_row look how far the DMA is.  At most (r + 1) * 11 spans, one
; a row, come before the next of them, and never more than STREAM_AHEAD bytes.
; -----------------------------------------------------------------------------
	if	DIRECT				; texels are screen words, lit already
PIXEL	equ	3				; words of code
SHORT	equ	8
STEP_BYTES equ	12
BLOCK	equ	10
TEXEL	macro
	move.w	(a5,d3.l*2),(a2)+
	endm
	else
PIXEL	equ	5
SHORT	equ	6
STEP_BYTES equ	16
BLOCK	equ	7
TEXEL	macro
	move.b	(a5,d3.l),d4
	move.w	(a4,d4.l*2),(a2)+
	endm
	endc
LOOP	equ	SHORT*PIXEL			; codes as in ps1_dsp.asm
	if	SMALL				; small triangles: their code is in
C_ROW	equ	LOOP+8				; the instruction cache with .pixels
C_STEP	equ	C_ROW+18
C_END	equ	C_STEP+9
C_TRI	equ	C_END+2
C_LONG	equ	C_TRI+32
C_STEPS	equ	C_LONG+7
	else
C_LONG	equ	LOOP+8
C_STEPS	equ	C_LONG+7
C_ROW	equ	C_STEPS+16+BLOCK*STEP_BYTES/2
C_STEP	equ	C_ROW+17
C_END	equ	C_STEP+9
C_TRI	equ	C_END+2
	endc
	if	SMALL				; the race's, see ridge_dsp.asm
C_DARK	equ	C_STEPS+26+BLOCK*STEP_BYTES/2
	else
C_DARK	equ	C_TRI+32
	endc
C_COPY	equ	C_DARK+10
C_PAIR	equ	C_COPY+2
	ifd	LV_SHOW
C_SPEC	equ	C_PAIR+2
C_KIND	equ	C_SPEC+2
C_ODD	equ	C_KIND+2
	else
C_ODD	equ	C_PAIR+2
	endc
STREAM_AHEAD equ (2*(HEIGHT*(SHORT+1)+16)+15)&$fff0	; a triangle over all rows
NEXT	macro					; read the code of the next span, go there
	move.w	(a1)+,d0
	move.b	d0,d1
	lea	(a3,d1.l*2),a2
	lsr.w	#8,d0
	jmp	(a6,d0.w*2)
	endm
CODE_AT	macro					; has to be 0 long: a code is its distance
	ifd	SHOW_CODES
	printt	"\2 - LOOP"
	printv	((\1-.pixels)/2)-LOOP
	mexit
	endc
	ds.b	(\1-.pixels)-2*(\2)
	ds.b	2*(\2)-(\1-.pixels)
	endm

PLACE_ROW	macro
	ifd	LV_RIDGE
	move.l	d4,a3
	else
	move.l	draw_base,a3
	endc
	lea	(a3,d3.l*8),a3
	endm

RUNS	macro					; what comes in steps
.h_long	move.w	(a1)+,d3
	move.w	(a1)+,d6
	move.l	(a1)+,d0
	move.b	d0,d1
	swap	d0
	jmp	(.steps,pc,d3.w)
.h_steps
	move.w	(a1)+,d6			; < 0: no more blocks
	move.l	(a1)+,d0
	move.b	d0,d1
	swap	d0
	jmp	(.steps,pc,d6.w)
.block	rept	BLOCK
	move.w	d0,d3
	move.b	d1,d3
	add.l	d2,d0
	addx.b	d7,d1
	TEXEL
	endr
.steps	equ	.block+(BLOCK-SHORT)*STEP_BYTES
	subq.w	#1,d6
	bpl.s	.block
	add.l	d5,a3
	NEXT
	endm

draw
	ifd	PS1_SERIAL			; experiment: the CPU's own time
	tst.b	prepared
	bne.s	.serial
	READABLE
.serial	STAMP	3
	ifd	PS1_STREAM			; and one picture's stream in a file
	bsr	dump_stream
	endc
	ifd	PS1_DSP				; or the DSP's own time: nothing is drawn
	rts
	endc
	endc
	move.l	a5,-(sp)
	movec	cacr,d0
	move.l	d0,old_cache
	bsr	cache_off
	if	SETS-1
	move.l	draw_table,a0
	else
	lea	triangle_table,a0
	endc
	move.l	draw_stream,a1
	addq.l	#2,a1				; padding unit
	lea	.pixels(pc),a6
	move.l	#LINE_BYTES,d5
	moveq	#0,d0
	moveq	#0,d1
	moveq	#0,d3
	ifd	LV_RIDGE
	move.l	draw_base,d4			; once for all row and triangle commands
	else
	moveq	#0,d4
	endc
	moveq	#0,d7
	ifd	DARKS
	lea	darks,a4
	endc
	ifd	LV_SHOW
	move.l	#mixed_heads,mixed_end
	endc
	clr.l	stream_safe			; nothing received yet
	move.b	prepared,d3
	or.b	bands_read,d3
	beq.s	.building
	move.l	#$7fffffff,stream_safe		; or all of it
.building
	moveq	#0,d3				; (D1 = 0: the first unit is there)
	bra	.h_row_wait

	cnop	0,256
.pixels	rept	SHORT
	move.w	(a1)+,d3
	TEXEL
	endr
	add.l	d5,a3
	NEXT

	if	SMALL==0
	RUNS
	endc
.h_row	move.w	(a1)+,d3
	PLACE_ROW
.h_row_wait
	cmpa.l	stream_safe,a1
	bhi	.refill
	NEXT

	ifd	LV_RIDGE
	ds.b	2*C_STEP-(*-.pixels)		; keep the DSP's jump distances
	endc
.h_step	move.b	d1,d7
	move.l	(a1)+,d2
	NEXT

.h_end	dc.w	$6000				; bra.w, whatever the optimizer thinks
	dc.w	.end-*

.h_tri	move.w	(a1)+,d3
	if	DIRECT
	ifd	LV_SHOW				; number * 2, and only addresses
	move.l	(a0,d3.l*2),a5
	else
	move.l	4(a0,d3.l),a5
	endc
	else
	movem.l	(a0,d3.l),a4/a5
	endc
	if	LEVELS				; its light in this picture
	move.l	draw_levels,a2
	lsr.w	#3,d3
	moveq	#0,d6
	move.b	(a2,d3.l),d6
	if	DIRECT				; another copy of all texels
	add.l	(light_way,d6.l*4),a5
	else
	lsl.l	#8,d6
	lea	(a4,d6.l*2),a4
	endc
	endc
	move.w	(a1)+,d3
	PLACE_ROW
	cmpa.l	stream_safe,a1
	bhi	.refill
	NEXT
	if	SMALL
	ds.b	2*C_LONG-(*-.pixels)		; LEVELS fills it
	RUNS
	endc
.refill	bsr	stream_limit
	NEXT
	ifd	DARKS
	ds.b	2*C_DARK-(*-.pixels)
.h_dark	move.l	a2,(a4)+
	move.w	(a1)+,(a4)+
	add.l	d5,a3
	NEXT
.h_copy	dc.w	$6000
	dc.w	.copy-*
.h_pair	dc.w	$6000
	dc.w	.pair-*
	ifd	LV_SHOW
.h_spec	dc.w	$6000
	dc.w	.spec-*
.h_kind	dc.w	$6000
	dc.w	.kind-*
	endc
.h_odd	move.w	(a1)+,d6
	move.l	(a1)+,d0
	move.b	d0,d1
	swap	d0
	move.w	d0,d3
	move.b	d1,d3
	add.l	d2,d0
	addx.b	d7,d1
	TEXEL
	bra.s	.pairs
.pair	move.w	(a1)+,d6
	move.l	(a1)+,d0
	move.b	d0,d1
	swap	d0
.pairs	moveq	#14,d3				; up to seven pairs, then eight at a time
	and.w	d6,d3
	eor.w	d3,d6
	eori.w	#14,d3
	jmp	(.eight+16,pc,d3.w*8)
.eight	rept	8
	move.w	d0,d3
	move.b	d1,d3
	add.l	d2,d0
	addx.b	d7,d1
	move.w	(a5,d3.l*2),d3
	move.w	d3,(a2)+
	move.w	d3,(a2)+
	endr
	subi.w	#16,d6
	bpl	.eight
	lsr.w	#1,d6
	bcc.s	.paired				; and one more pixel
	move.w	d0,d3
	move.b	d1,d3
	TEXEL
.paired	add.l	d5,a3
	NEXT

	ifd	LV_SHOW
.spec	ifd	PORT				; whatever comes: there is room for so many
	cmpa.l	#darks+DARKS*RUN_BYTES,a4
	bhs.s	.full
	endc
	move.l	a2,(a4)+
	move.w	(a1)+,(a4)+
	move.l	(a1)+,(a4)+
	add.l	d5,a3
	NEXT
	ifd	PORT
.full	addq.l	#6,a1
	add.l	d5,a3
	NEXT
	endc
.kind	move.l	mixed_end,a2
	ifd	PORT
	cmpa.l	#mixed_heads+HEADS*HEAD_BYTES,a2
	bhs.s	.kind_full
	endc
	move.l	a5,(a2)+
	move.l	d2,(a2)+
	move.w	d7,(a2)+
	move.w	(a1)+,(a2)+
	move.l	a4,(a2)+
	move.l	a2,mixed_end
	NEXT
	ifd	PORT
.kind_full
	addq.l	#2,a1
	NEXT
	endc
	endc

.copy	move.w	(a1)+,d6
	move.w	(a1)+,d3
	move.w	(a1)+,d0
	move.b	d0,d3
	move.l	a5,d0
	lea	(a5,d3.l*2),a5
	lsr.w	#1,d6
	bcc.s	.longs
	move.w	(a5)+,(a2)+
.longs	moveq	#31,d3
	and.w	d6,d3
	neg.w	d3
	lsr.w	#5,d6
	jmp	(.copied,pc,d3.w*2)
.many	rept	32
	move.l	(a5)+,(a2)+
	endr
.copied	dbra	d6,.many
	move.l	d0,a5
	add.l	d5,a3
	NEXT
	endc
.end	move.l	(sp)+,a5
	ifd	DARKS
	bsr	cache_on
	bra	darken
	else
	bra	cache_on
	endc

	CODE_AT	.h_long,C_LONG
	CODE_AT	.h_steps,C_STEPS
	CODE_AT	.h_row,C_ROW
	CODE_AT	.h_step,C_STEP
	CODE_AT	.h_end,C_END
	CODE_AT	.h_tri,C_TRI
	ifd	DARKS
	CODE_AT	.h_dark,C_DARK
	CODE_AT	.h_copy,C_COPY
	CODE_AT	.h_pair,C_PAIR
	CODE_AT	.h_odd,C_ODD
	ifd	LV_SHOW
	CODE_AT	.h_spec,C_SPEC
	CODE_AT	.h_kind,C_KIND
	endc
	endc


; Wait until the (D1.b + 1) * 11 spans from A1 on are in memory.  Sets stream_safe
; to where a triangle over all rows would be.
stream_limit
	movem.l	d0-d1,-(sp)
	moveq	#0,d0
	move.b	d1,d0
	addq.w	#1,d0
	mulu.w	#11*2*(SHORT+1),d0
	cmpi.l	#STREAM_AHEAD,d0
	bls.s	.need
	move.l	#STREAM_AHEAD,d0
.need	add.l	a1,d0				; the DMA has to be here
.look	btst	#0,HOST.w			; the DSP is through and has
	bne.s	.all				; flushed the DMA's buffer
	moveq	#0,d1				; high byte first: a carry between
	move.b	$ffff8909.w,d1			; the reads only ever gives less
	swap	d1
	move.b	$ffff890b.w,d1
	lsl.w	#8,d1
	move.b	$ffff890d.w,d1
	andi.w	#$fff0,d1
	cmp.l	d0,d1
	blo.s	.look
	sub.l	#STREAM_AHEAD,d1
	move.l	d1,stream_safe
	movem.l	(sp)+,d0-d1
	rts
.all	movem.l	d2-d7/a0-a6,-(sp)
	lea	HOST.w,a5
	STAMP	4
	bsr	cache_on
	bsr	picture_done
	bsr	cache_off
	move.l	#$7fffffff,stream_safe
	movem.l	(sp)+,d2-d7/a0-a6
	movem.l	(sp)+,d0-d1
	rts
