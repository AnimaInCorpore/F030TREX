; -----------------------------------------------------------------------------
; What mixes with the things behind it, for the shows of tools/make_show_demo.py
; (OPTIMIZATION.md section 1.5d): included by ridge.s in place of its shadows.
;
; The DSP sends the runs of such surfaces as it comes to them, near ones first and
; without what others hide.  draw_film.s only notes them, .h_kind each triangle and
; .h_spec its runs.  Once all else is drawn they are drawn from the last triangle to
; the first, so that each finds what is behind it.
;
; HEAD_BYTES per triangle in mixed_heads: texture, U's step << 16 | V's, whole texels
; of U's, what to do, its first run.  RUN_BYTES per run in darks: address, pixels,
; V << 16 | U's fraction << 8 | U.
;
; Texels are screen words, 0 shows nothing.  What to do:
;   0  they cover what is behind, where they show
;   1  both by half: the texels are halved already
;   2  their light is added
;   3  their light is taken away
;   4  as 1, all of one colour, which may be 0
;
; Last of all come single pixels: what is left of triangles too small to be worth the
; DSP's time.  Each is a long, its place - 32768 << 16 | the screen word; the picture's
; record says where they are, first their number.
; -----------------------------------------------------------------------------
HEAD_BYTES equ	16
RUN_BYTES equ	10

RUN_START macro					; the next run, or the next triangle
	cmpa.l	a4,a3
	bhs	.head
	move.l	(a3)+,a2
	move.w	(a3)+,d6
	endm
TEXTURED macro					; X = an odd number, D6 = pairs
	move.l	(a3)+,d0
	move.b	d0,d1
	swap	d0
	lsr.w	#1,d6
	endm
TEXEL_D4 macro
	move.w	d0,d3
	move.b	d1,d3
	add.l	d2,d0
	addx.b	d7,d1
	move.w	(a5,d3.l*2),d4
	endm
; d5 = d5 + d4, each colour at most full.  Changes d3 and d4; all three clear above
; the word before.  The carries out of the colours are bits 16, 11 and 5.
SATURATE macro
	move.l	d4,d3
	eor.l	d5,d3
	add.l	d4,d5
	eor.l	d5,d3
	andi.l	#$10820,d3
	beq.s	.fits\@
	sub.l	d3,d5				; not into the next colour
	move.l	d3,d4
	lsr.l	#5,d4
	sub.l	d4,d3
	or.w	d3,d5
	moveq	#0,d3
	moveq	#0,d4
.fits\@
	endm

; A4 is behind the last run.  Keeps A5, as draw does
darken
	move.l	a5,-(sp)
	move.l	mixed_end,a0
	moveq	#0,d1
	moveq	#0,d3
	moveq	#0,d4
	move.l	a4,a1
.head	move.l	a1,a4				; its runs end where those of the last
	cmpa.l	#mixed_heads,a0			; one began
	bls	.dots
	moveq	#0,d4
	movem.l	-HEAD_BYTES(a0),d2-d3/d5/a3
	lea	-HEAD_BYTES(a0),a0
	; D2 = texture, D3 = steps, D5 = whole texels : what to do
	move.l	d2,a5
	move.l	d3,d2
	moveq	#0,d3
	move.l	a3,a1
	move.w	d5,d0
	swap	d5
	move.w	d5,d7
	moveq	#0,d5
	jmp	([.kinds,pc,d0.w*4])
	ifd	PORT				; games that run have none of these
.dots
	else
.dots	move.w	drawn_step,d0
	bsr	frame_record
	move.l	(a6),a0
	add.l	#data,a0
	move.l	draw_base,a1
	add.l	#65536,a1
	move.l	(a0)+,d2
	lsr.w	#1,d2
	bcc.s	.two
	move.l	(a0)+,d0
	move.w	d0,d1
	swap	d0
	move.w	d1,(a1,d0.w*2)
	bra.s	.two
.dot	move.l	(a0)+,d0
	move.w	d0,d1
	swap	d0
	move.w	d1,(a1,d0.w*2)
	move.l	(a0)+,d0
	move.w	d0,d1
	swap	d0
	move.w	d1,(a1,d0.w*2)
.two	dbra	d2,.dot
	endc
	move.l	(sp)+,a5
	rts
	cnop	0,4
.kinds	dc.l	.holes,.half,.add,.subtract,.flat

; Two pixels at a time; the loops do not fit twice into the instruction cache
.holes	RUN_START
	TEXTURED
	bcc.s	.next_hole
	bra.s	.odd_hole
.hole	TEXEL_D4
	beq.s	.through
	move.w	d4,(a2)
.through
	addq.l	#2,a2
.odd_hole
	TEXEL_D4
	beq.s	.through_2
	move.w	d4,(a2)
.through_2
	addq.l	#2,a2
.next_hole
	dbra	d6,.hole
	bra.s	.holes

HALVE	macro
	TEXEL_D4
	beq.s	.none\@
	move.w	(a2),d5
	lsr.w	#1,d5
	andi.w	#$7bef,d5
	add.w	d4,d5
	move.w	d5,(a2)
.none\@	addq.l	#2,a2
	endm
.half	RUN_START
	TEXTURED
	bcc.s	.next_half
	bra.s	.odd_half
.mix	HALVE
.odd_half
	HALVE
.next_half
	dbra	d6,.mix
	bra.s	.half

LIGHTER	macro					; A6 = white, which cannot get lighter
	TEXEL_D4
	beq.s	.none\@
	moveq	#0,d5
	move.w	(a2),d5
	cmp.w	a6,d5
	beq.s	.none\@
	SATURATE
	move.w	d5,(a2)
.none\@	addq.l	#2,a2
	endm
.add	move.w	#$ffff,a6
.add_run
	RUN_START
	TEXTURED
	bcc.s	.next_add
	bra.s	.odd_add
.light	LIGHTER
.odd_add
	LIGHTER
.next_add
	dbra	d6,.light
	bra	.add_run

DARKER	macro					; the complement of adding to the complement
	TEXEL_D4
	beq.s	.none\@
	moveq	#0,d5
	move.w	(a2),d5
	not.w	d5
	SATURATE
	not.w	d5
	move.w	d5,(a2)
.none\@	addq.l	#2,a2
	endm
.subtract
	RUN_START
	TEXTURED
	bcc.s	.next_subtract
	bra.s	.odd_subtract
.less	DARKER
.odd_subtract
	DARKER
.next_subtract
	dbra	d6,.less
	bra	.subtract

.flat	move.w	(a5),d4				; the colour, twice
	move.w	d4,d0
	swap	d4
	move.w	d0,d4
	move.l	#$7bef7bef,d2
.flat_run
	RUN_START
	addq.l	#4,a3
	lsr.w	#1,d6
	bcc.s	.pairs
	move.w	(a2),d0
	lsr.w	#1,d0
	and.w	d2,d0
	add.w	d4,d0
	move.w	d0,(a2)+
	bra.s	.pairs
.pair	move.l	(a2),d0
	lsr.l	#1,d0
	and.l	d2,d0
	add.l	d4,d0
	move.l	d0,(a2)+
.pairs	dbra	d6,.pair
	bra.s	.flat_run

	bss
	cnop	0,4
mixed_end	ds.l	1			; behind the last triangle's
mixed_heads	ds.b	HEADS*HEAD_BYTES
darks		ds.b	DARKS*RUN_BYTES
sent		ds.w	1			; the DSP has the quads up to this picture's
	text
