; -----------------------------------------------------------------------------
; What the scenes that ps1_demo.s makes up as it goes have in common (chase.s,
; frost.s; OPTIMIZATION.md 1.6).  The steps, the records,
; the DSP's pictures, and arithmetic.  A scene has live_step and live_picture.
; -----------------------------------------------------------------------------
engine_step
	add.l	#STEP_TIME,due
	addq.l	#LV_PACE,live_wanted
	move.w	live_slot,step
	tst.b	keys+1				; Esc
	beq.s	.stay
	st	quit
.stay	rts

; a6 = record d0
frame_record
	mulu.w	#L_SIZE,d0
	lea	live_records,a6
	add.l	d0,a6
	rts

; Bring the model up to the picture that is due, and its record
live_current
	move.l	live_now,d0
	cmp.l	live_wanted,d0
	beq.s	.now
	bsr	live_step
	sf	live_ready
	bra.s	live_current
.now	tst.b	live_ready
	bne.s	.ready
	bsr	live_picture
	st	live_ready
.ready	rts

; The DSP has a picture to do: make the next one's record, which holds unless
; time runs away.  The rest of this program keeps a5.
live_ahead
	move.l	a5,-(sp)
	move.w	live_slot,d0
	addq.w	#1,d0
	andi.w	#RECORDS-1,d0
	move.w	d0,live_slot
	rept	LV_PACE
	bsr	live_step
	endr
	bsr	live_picture
	st	live_ready
	move.l	(sp)+,a5
	rts

; FRAME: per object the number of its vertices, its matrix, and those; or if
; it is out of sight the number with bit 23
send_frame
	move.l	a5,-(sp)
	bsr	live_current
	move.l	(sp)+,a5
	move.w	live_slot,d0
	bsr	frame_record
	if	SETS-1
	move.l	F_POSE(a6),d0
	cmp.l	dsp_set,d0
	beq.s	.has_it
	bsr	send_set
.has_it
	endc
	ifd	LV_WINDOWS
	move.l	L_WINDOW(a6),d0
	cmp.l	dsp_window,d0
	beq.s	.same_window
	bsr	send_window
.same_window
	endc
	moveq	#3,d0
	bsr	dsp_send
	move.l	F_POSE(a6),d0
	move.l	d0,d1
	mulu.l	#SET_REST,d1
	lea	data+PD_REST,a3
	add.l	d1,a3
	mulu.l	#OBJECTS*2,d0
	lea	data+PD_OBJECTS,a4
	add.l	d0,a4
	lea	live_matrices,a2
	lea	live_shown,a0
	moveq	#OBJECTS-1,d6
.object	moveq	#0,d7
	move.w	(a4)+,d7			; a multiple of 8
	tst.b	(a0)+
	bne.s	.shown
	lea	(a3,d7.l*8),a3
	lea	12*4(a2),a2
	ori.l	#$800000,d7
	SENDABLE
	move.l	d7,HOST_DATA(a5)
	dbra	d6,.object
	rts
.shown	SENDABLE
	move.l	d7,HOST_DATA(a5)
	moveq	#12-1,d1
.matrix	SENDABLE
	move.l	(a2)+,HOST_DATA(a5)
	dbra	d1,.matrix
	lsr.w	#3,d7
	subq.w	#1,d7
.pose	rept	8
	SENDABLE2
	move.l	(a3)+,HOST_DATA(a5)
	move.l	(a3)+,HOST_DATA(a5)
	endr
	dbra	d7,.pose
	dbra	d6,.object
	rts

	ifd	LV_WINDOWS
; Another shot, another cockpit, or none: d0 = what the DSP's mask begins with
send_window
	move.l	d0,dsp_window
	lea	data,a0
	add.l	d0,a0
	moveq	#2,d0				; LOADY
	bsr	dsp_send
	move.l	#DSP_WINDOW,d0
	bsr	dsp_send
	move.l	#HEIGHT*((WIDTH+23)/24),d0
	bsr	dsp_send
	move.w	#HEIGHT*((WIDTH+23)/24)-1,d1
.word	SENDABLE
	move.l	(a0)+,HOST_DATA(a5)
	dbra	d1,.word
	rts

	bss
dsp_window	ds.l	1			; which one it has
	text
	endc

; The end of a picture: where the DSP has drawn, for the page's next turn
read_cells
	move.w	built_step,d0
	bsr	frame_record
	lea	L_CELLS(a6),a0
	moveq	#CELL_ROWS-1,d1
.row	READABLE
	move.l	HOST_DATA(a5),d0		; 24 cells
	lsl.l	#8,d0
	if	WIDE
	READABLE
	move.l	HOST_DATA(a5),d2		; 24
	swap	d2
	move.b	d2,d0
	move.l	d0,(a0)+
	READABLE
	move.l	HOST_DATA(a5),d0		; 24
	ror.l	#8,d0
	move.w	d0,d2
	move.l	d2,(a0)+
	READABLE
	move.l	HOST_DATA(a5),d2		; 8 and one beyond the edge
	lsr.w	#1,d2
	swap	d0
	move.b	d2,d0
	swap	d0
	clr.w	d0
	else
	READABLE
	move.l	HOST_DATA(a5),d2		; 8 and one beyond the edge
	lsr.w	#1,d2
	move.b	d2,d0
	endc
	move.l	d0,(a0)+
	dbra	d1,.row
	rts

; ---- Arithmetic ---------------------------------------------------------------
live_around				; d0 = -d0..d0; uses d1-d2
	move.w	d0,d2
	add.w	d0,d0
	addq.w	#1,d0
	bsr.s	live_rnd
	ext.l	d2
	sub.l	d2,d0
	rts
live_rnd				; d0 = 0..d0-1; uses d1
	move.l	live_random,d1
	mulu.l	#1664525,d1
	add.l	#1013904223,d1
	move.l	d1,live_random
	swap	d1
	mulu.w	d1,d0
	clr.w	d0
	swap	d0
	rts

; d4 = root of d3 < 2^30; uses d5-d6
live_root
	moveq	#0,d4
	move.l	#1<<28,d5
.bit	move.l	d4,d6
	add.l	d5,d6
	lsr.l	#1,d4
	cmp.l	d6,d3
	blo.s	.no
	sub.l	d6,d3
	add.l	d5,d4
.no	lsr.l	#2,d5
	bne.s	.bit
	rts

; Give d0-d2 the length 1; uses d3-d6
live_unit
	move.l	d0,d3
	ABSL	d3
	move.l	d1,d4
	ABSL	d4
	cmp.l	d4,d3
	bhs.s	.x
	move.l	d4,d3
.x	move.l	d2,d4
	ABSL	d4
	cmp.l	d4,d3
	bhs.s	.y
	move.l	d4,d3
.y	tst.l	d3
	bne.s	.some
	moveq	#1,d3
.some	bfffo	d3{0:32},d4
	subi.w	#18,d4				; the largest one gets 14 bits
	bmi.s	.right
	lsl.l	d4,d0
	lsl.l	d4,d1
	lsl.l	d4,d2
	bra.s	.scaled
.right	neg.w	d4
	asr.l	d4,d0
	asr.l	d4,d1
	asr.l	d4,d2
.scaled	move.w	d0,d3
	muls.w	d3,d3
	move.w	d1,d4
	muls.w	d4,d4
	add.l	d4,d3
	move.w	d2,d4
	muls.w	d4,d4
	add.l	d4,d3
	bsr.s	live_root
	swap	d0
	clr.w	d0
	asr.l	#2,d0
	divs.w	d4,d0
	swap	d1
	clr.w	d1
	asr.l	#2,d1
	divs.w	d4,d1
	swap	d2
	clr.w	d2
	asr.l	#2,d2
	divs.w	d4,d2
	rts

; (a3)+ = (a0) x (a1), three words each; uses d0-d1
live_cross
	move.w	2(a0),d0
	muls.w	4(a1),d0
	move.w	4(a0),d1
	muls.w	2(a1),d1
	sub.l	d1,d0
	Q14	d0
	move.w	d0,(a3)+
	move.w	4(a0),d0
	muls.w	(a1),d0
	move.w	(a0),d1
	muls.w	4(a1),d1
	sub.l	d1,d0
	Q14	d0
	move.w	d0,(a3)+
	move.w	(a0),d0
	muls.w	2(a1),d0
	move.w	2(a0),d1
	muls.w	(a1),d1
	sub.l	d1,d0
	Q14	d0
	move.w	d0,(a3)+
	rts

; Three axes at (a0) seen in the view: (a3)+.  Uses d0-d4/d6/a1
live_turn
	ifd	LV_WINDOWS
	move.l	live_sees,a1
	else
	move.l	live_shot,a1
	endc
	lea	S_VIEW(a1),a1
	moveq	#3-1,d6
.axis	movem.w	(a0)+,d0-d2
	ROW	d3,d4
	Q14	d3
	move.w	d3,(a3)+
	ROW	d3,d4
	Q14	d3
	move.w	d3,(a3)+
	ROW	d3,d4
	Q14	d3
	move.w	d3,(a3)+
	lea	-18(a1),a1
	dbra	d6,.axis
	rts

; The sun in the axes at (a0): (a3)+.  Uses d0-d4/a1
live_sunlight
	move.l	a0,a1
	movem.w	data+LV_SUN,d0-d2
	ROW	d3,d4
	Q14	d3
	move.w	d3,(a3)+
	ROW	d3,d4
	Q14	d3
	move.w	d3,(a3)+
	ROW	d3,d4
	Q14	d3
	move.w	d3,(a3)+
	rts
