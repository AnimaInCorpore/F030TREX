; -----------------------------------------------------------------------------
; What the scenes that ps1_demo.s makes up as it goes have in common (chase.s,
; frost.s; OPTIMIZATION.md 1.6).  A place in the view.
; -----------------------------------------------------------------------------
; (a3) = the place (a0) in the view, 3 longs; Z if it is too far for that.
; Uses d0-d5/a0-a1
live_seen
	move.l	(a0)+,d0
	sub.l	live_eye,d0
	move.l	d0,d3
	addi.l	#32000,d3
	cmpi.l	#64000,d3
	bhi	.far
	move.l	(a0)+,d1
	sub.l	live_eye+4,d1
	move.l	d1,d3
	addi.l	#32000,d3
	cmpi.l	#64000,d3
	bhi	.far
	move.l	(a0),d2
	sub.l	live_eye+8,d2
	move.l	d2,d3
	addi.l	#32000,d3
	cmpi.l	#64000,d3
	bhi	.far
	ifd	LV_WINDOWS
	move.l	live_sees,a1
	else
	move.l	live_shot,a1
	endc
	lea	S_VIEW(a1),a1
	moveq	#14,d5
	ROW	d3,d4
	asr.l	d5,d3
	move.l	d3,(a3)
	ROW	d3,d4
	asr.l	d5,d3
	move.l	d3,4(a3)
	ROW	d3,d4
	asr.l	d5,d3
	move.l	d3,8(a3)
	moveq	#1,d0
	rts
.far	moveq	#0,d0
	rts
