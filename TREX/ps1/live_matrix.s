; -----------------------------------------------------------------------------
; What the scenes that ps1_demo.s makes up as it goes have in common (chase.s,
; frost.s; OPTIMIZATION.md 1.6).  Matrices for the DSP.
; -----------------------------------------------------------------------------
; One of the DSP's words from an axis at (a0): half of it, or times d7 >> 14
HALF	macro
	move.w	\1(a0),d0
	asr.w	#1,d0
	ext.l	d0
	move.l	d0,(a2)+
	endm
TIMES	macro
	move.w	\1(a0),d0
	muls.w	d7,d0
	Q14	d0
	ext.l	d0
	move.l	d0,(a2)+
	endm

; Matrix (a2)+ of an object at (a0), 3 longs, with axes (a1), 3 x 3 words.
; NZ if it is in reach.  Uses d0-d6/a0-a1/a3
live_matrix
	move.l	a1,-(sp)
	lea	live_c,a3
	bsr	live_seen
	move.l	(sp)+,a0
	beq.s	.far
	lea	live_axes,a3
	bsr	live_turn
	lea	live_axes,a0
	move.l	live_c+8,(a2)+
	HALF	4
	HALF	10
	HALF	16
	move.l	live_c,(a2)+
	HALF	12
	HALF	0
	HALF	6
	move.l	live_c+4,(a2)+
	HALF	2
	HALF	8
	HALF	14
	moveq	#1,d0
	rts
.far	lea	12*4(a2),a2
	moveq	#0,d0
	rts
