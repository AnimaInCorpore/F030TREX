; -----------------------------------------------------------------------------
; What the scenes that ps1_demo.s makes up as it goes have in common (chase.s,
; frost.s; OPTIMIZATION.md 1.6).  Macros.
; -----------------------------------------------------------------------------
Q14	macro					; >> 14; the result is a word
	lsl.l	#2,\1
	swap	\1
	endm
ABSL	macro
	tst.l	\1
	bpl.s	.p\@
	neg.l	\1
.p\@
	endm
ANOTHER	macro					; d0 = a kind of shot that is not d6
	move.w	#LV_SHOT_COUNT-1,d0
	bsr	live_rnd
	add.w	d6,d0
	addq.w	#1,d0
	cmpi.w	#LV_SHOT_COUNT,d0
	blo.s	\1
	subi.w	#LV_SHOT_COUNT,d0
	endm
ROW	macro					; \1 = d0-d2 times three words at (a1)+
	move.w	(a1)+,\1
	muls.w	d0,\1
	move.w	(a1)+,\2
	muls.w	d1,\2
	add.l	\2,\1
	move.w	(a1)+,\2
	muls.w	d2,\2
	add.l	\2,\1
	endm
