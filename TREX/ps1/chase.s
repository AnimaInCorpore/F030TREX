; -----------------------------------------------------------------------------
; The endless chase, included by scene.s.  tools/chase_model.py is the same in
; Python, line by line and to the last bit; it has the explanations.
; (OPTIMIZATION.md 1.6)
;
; Lengths are centimetres, a step is STEP_TIME, directions have 14 bits behind
; the point.  Routines keep a4-a6 and otherwise what they say.
; -----------------------------------------------------------------------------

; Shots in LV_SHOTS
S_TURN		equ	0			; 9 words: right, down, ahead
S_VIEW		equ	18			; the same with the lens in it
S_FLOW		equ	36			; how the world passes in a step
S_WIDE		equ	42			; a ball's width and height in the view
S_HIGH		equ	44
S_ANCHOR	equ	46			; steps behind the X-wing, <0: it stands,
						; WITH_TIE: beside the fighter
S_OFFSET	equ	48
S_JITTER	equ	54
S_DRIFT		equ	60
S_GRIP		equ	66
S_LENGTH	equ	68
S_DEPTH		equ	72
S_SET		equ	76
S_LAG		equ	78			; of the fighter, in LV_FINE parts of a step
S_SWING		equ	82
S_WAIT		equ	84
S_PLATE		equ	86			; the backdrop, offset in data
S_SIZE		equ	90
WITH_TIE	equ	32767
; Sets of meshes in LV_CASTS
C_ROOMS		equ	0			; objects for the three kinds of rocks
C_CLUSTERS	equ	6			; per ship
C_NORMALS	equ	12			; long per ship, offset: x, y, z, faces
C_FIRST		equ	20			; word per object: its first triangle
C_SIZE		equ	C_FIRST+OBJECTS*2
; Kinds of rocks in LV_KINDS
K_LEAST		equ	0			; radius
K_MORE		equ	2
K_FACTOR	equ	4			; radius to matrix, 10 bits
K_FACES		equ	6
K_LEVELS	equ	8			; offset: a row of faces per direction
K_SIZE		equ	12
; A rock
RK_KIND		equ	0
RK_LIFE		equ	2			; steps it may wait unseen, 0 = none
RK_SHOWN	equ	4			; it has been in the picture
RK_SEEN		equ	6			; RK_C is valid
RK_R		equ	8			; radius
RK_FACTOR	equ	10
RK_ANGLE	equ	12
RK_RATE		equ	14
RK_FIRST	equ	16			; the axis it turns about
RK_SUN		equ	18
RK_AXES		equ	24			; its axes in the view, 3 x 3
RK_AT		equ	44
RK_C		equ	56			; place in the view
RK_SIZE		equ	68
; A bolt
B_AGE		equ	0			; <0: none
B_AXES		equ	2
B_AT		equ	20
B_WAY		equ	32
B_SIZE		equ	44
; Where the X-wing would have hit something
T_AT		equ	0
T_R		equ	12
T_SIZE		equ	16
; A picture's record: as in a film, and what it points to
RECORDS		equ	8			; five are in use at a time
L_CELLS		equ	F_SIZE
L_FRONT		equ	L_CELLS+CELL_BYTES
	if	WIDE
MOTE_DOTS	equ	16			; most per streak
MOTE_BYTES	equ	6
	else
MOTE_DOTS	equ	8
MOTE_BYTES	equ	4
	endc
L_LEVEL		equ	L_FRONT+4+LV_MOTES*MOTE_DOTS*MOTE_BYTES
L_SIZE		equ	L_LEVEL+(TRIANGLES+3)/4*4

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
WEIGH	macro					; \3 = four weights at \1(a1) times the
	move.w	\1(a1),\3			; control points' coordinate \2
	muls.w	\2(a0),\3
	move.w	\1+2(a1),d5
	muls.w	\2+4(a0),d5
	add.l	d5,\3
	move.w	\1+4(a1),d5
	muls.w	\2+8(a0),d5
	add.l	d5,\3
	move.w	\1+6(a1),d5
	muls.w	\2+12(a0),d5
	add.l	d5,\3
	Q14	\3
	ext.l	\3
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

	ifnd	LIVE_LATE			; for tests: 20484 is just before
LIVE_LATE	equ	0			; the way in cm wraps, after 4.8 days
	endc

engine_start
	clr.b	quit
	clr.w	step
	ifd	LIVE_SEED
	move.l	#LIVE_SEED,live_random
	else
	move.w	#44,-(sp)			; Tgettime
	trap	#1
	addq.l	#2,sp
	swap	d0
	add.l	HZ200.w,d0
	move.l	d0,live_random
	endc
	lea	live_records,a0
	moveq	#RECORDS-1,d7
.record	move.l	a0,d0
	sub.l	#data,d0
	add.l	#L_CELLS,d0
	move.l	d0,F_CELLS(a0)
	add.l	#L_FRONT-L_CELLS,d0
	move.l	d0,F_FRONT(a0)
	add.l	#L_LEVEL-L_FRONT,d0
	move.l	d0,F_LEVEL(a0)
	clr.l	F_BEHIND(a0)
	lea	L_SIZE(a0),a0
	dbra	d7,.record

	if	SPARES
	move.w	#1,spare_later			; nobody knows the next shot yet
	move.l	#spare_empty,d0
	sub.l	#data,d0
	move.l	d0,spare_record+F_CELLS
	add.l	#CELL_BYTES,d0
	move.l	d0,spare_record+F_FRONT
	endc

	move.l	#(16*LIVE_LATE+3)*LV_KNOT-1,d0
	move.l	d0,live_now
	move.l	d0,live_wanted
	move.l	#16*LIVE_LATE-1,live_last
	move.w	#-1,live_kind
	move.w	#1,live_side
	move.l	#(16*LIVE_LATE+5)*LV_KNOT,live_fire_at
	move.l	#-1000,live_rolls
	move.l	#-1000,live_rolls+8
	lea	live_bolts,a0
	moveq	#LV_BOLTS-1,d7
.bolt	move.w	#-1,B_AGE(a0)
	lea	B_SIZE(a0),a0
	dbra	d7,.bolt
	moveq	#LV_AHEAD+2,d7
.way	move.w	d7,-(sp)
	bsr	live_extend
	move.w	(sp)+,d7
	dbra	d7,.way
	rts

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
	move.l	F_POSE(a6),d0
	cmp.l	dsp_set,d0
	beq.s	.has_it
	bsr	send_set
.has_it	moveq	#3,d0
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
	move.l	live_shot,a1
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

; ---- The way ------------------------------------------------------------------
; a0, a1 = control points and weights at step d0 and live_fine parts; a0 = a
; table of points
live_knots
	divul.l	#LV_KNOT,d1:d0
	mulu.w	#LV_FINE,d1
	add.w	live_fine,d1
	mulu.w	#24,d1
	lea	data+LV_SPLINE,a1
	add.l	d1,a1
	andi.w	#15,d0
	lea	(a0,d0.w*4),a0
	rts

; d0, d1 = place at step d0 of the way a0; uses d5/a1
live_place
	bsr.s	live_knots
	WEIGH	0,0,d0
	WEIGH	0,2,d1
	rts

; d0, d1 = the camera's way at step d0; uses d2-d3/d5/a0-a1
live_path
	move.l	d0,-(sp)
	lea	live_soft,a0
	bsr.s	live_place
	move.l	d0,d2
	move.l	d1,d3
	move.l	(sp)+,d0
	lea	live_way,a0
	bsr.s	live_place
	move.l	live_shot,a0
	sub.l	d2,d0
	muls.w	S_GRIP(a0),d0
	asr.l	#2,d0
	add.l	d2,d0
	sub.l	d3,d1
	muls.w	S_GRIP(a0),d1
	asr.l	#2,d1
	add.l	d3,d1
	rts

; Another control point
live_extend
	tst.w	live_figure_left
	bne.s	.same
	moveq	#4,d0
	bsr	live_rnd
	add.w	live_figure,d0
	addq.w	#1,d0
	cmpi.w	#5,d0
	blo.s	.figure
	subq.w	#5,d0
.figure	move.w	d0,live_figure
	moveq	#3,d0
	bsr	live_rnd
	addq.w	#2,d0
	move.w	d0,live_figure_left
	moveq	#4,d0
	bsr	live_rnd
	move.w	d0,live_phase
	moveq	#2,d0
	bsr	live_rnd
	add.w	d0,d0
	neg.w	d0
	addq.w	#1,d0
	move.w	d0,live_side
.same	subq.w	#1,live_figure_left
	neg.w	live_side
	move.w	live_figure,d0
	beq.s	.weave
	subq.w	#2,d0
	bmi.s	.dive
	beq.s	.both
	subq.w	#1,d0
	beq	.corkscrew
	move.w	#700,d0				; a breath
	bsr	live_around
	move.l	d0,d6
	move.w	#400,d0
	bsr	live_around
	bra	.point
.weave	move.w	#1100,d0
	bsr	live_rnd
	add.w	#1700,d0
	muls.w	live_side,d0
	move.l	d0,d6
	move.w	#600,d0
	bsr	live_around
	bra.s	.point
.dive	move.w	#900,d0
	bsr	live_around
	move.l	d0,d6
	move.w	#700,d0
	bsr	live_rnd
	add.w	#1000,d0
	muls.w	live_side,d0
	bra.s	.point
.both	move.w	#1000,d0
	bsr	live_rnd
	add.w	#1400,d0
	muls.w	live_side,d0
	move.l	d0,d6
	move.w	#1500,d0
	bsr	live_around
	bra.s	.point
.circle	dc.w	1900,0,0,1350,-1900,0,0,-1350
.corkscrew
	move.w	live_phase,d1
	addq.w	#1,d1
	andi.w	#3,d1
	move.w	d1,live_phase
	movem.w	(.circle,pc,d1.w*4),d0/d6
	exg	d0,d6
.point	move.w	d6,d2				; x : y
	swap	d2
	move.w	d0,d2
	move.l	live_last,d7
	addq.l	#1,d7
	move.l	d7,live_last
	moveq	#15,d6
	and.w	d7,d6
	lea	live_way,a0
	bsr	.put
	; the same with the bends cut, a point earlier
	move.w	d6,d0
	subq.w	#1,d0
	andi.w	#15,d0
	move.w	d6,d1
	subq.w	#2,d1
	andi.w	#15,d1
	lea	(a0,d1.w*4),a1
	lea	(a0,d0.w*4),a2
	move.w	(a2),d3
	add.w	d3,d3
	add.w	(a1),d3
	add.w	(a0,d6.w*4),d3
	asr.w	#2,d3
	move.w	2(a2),d4
	add.w	d4,d4
	add.w	2(a1),d4
	add.w	2(a0,d6.w*4),d4
	asr.w	#2,d4
	move.w	d3,d2
	swap	d2
	move.w	d4,d2
	move.w	d6,-(sp)
	move.w	d0,d6
	lea	live_soft,a0
	bsr	.put
	move.w	(sp)+,d6
	; somebody rolls on the way there
	moveq	#5,d0
	bsr	live_rnd
	tst.w	d0
	bne.s	.no_roll
	moveq	#3,d0
	bsr	live_rnd
	lsr.w	#1,d0
	lea	(live_rolls,d0.w*8),a0
	move.l	(a0),d1
	addi.l	#LV_ROLL+3*LV_KNOT,d1
	cmp.l	live_now,d1
	bge.s	.no_roll
	move.l	d7,d1
	subq.l	#6,d1
	muls.l	#LV_KNOT,d1
	move.l	d1,(a0)
	move.w	live_side,4(a0)
.no_roll
	; what it would have met without the turn before interval n - 3
	lsl.w	#4,d6
	lea	(live_traps,d6.w),a3
	clr.w	T_R(a3)
	cmpi.l	#6,d7
	blt	.no_trap
	move.l	d7,d0
	subq.l	#3,d0
	muls.l	#LV_KNOT,d0
	addi.l	#LV_TRAP-LV_STRAIGHT,d0		; a multiple of LV_KNOT
	move.l	d0,d6
	lea	live_way,a0
	bsr	live_knots
	WEIGH	8,0,d2
	muls.w	#LV_STRAIGHT,d2
	asr.l	#4,d2
	WEIGH	0,0,d0
	add.l	d0,d2
	WEIGH	8,2,d3
	muls.w	#LV_STRAIGHT,d3
	asr.l	#4,d3
	WEIGH	0,2,d0
	add.l	d0,d3
	addi.l	#LV_STRAIGHT,d6
	movem.l	d2-d3,T_AT(a3)
	move.l	d6,d0
	muls.l	#LV_STEP,d0
	move.l	d0,T_AT+8(a3)
	move.l	d6,d0
	lea	live_way,a0
	bsr	live_place
	sub.l	d2,d0
	sub.l	d3,d1
	muls.w	d0,d0
	muls.w	d1,d1
	add.l	d1,d0
	move.l	d0,d3
	bsr	live_root
	subi.l	#830,d4
	muls.w	#7,d4
	asr.l	#3,d4
	cmpi.l	#1500,d4
	ble.s	.not_huge
	move.w	#1500,d4
.not_huge
	cmpi.w	#260,d4
	ble.s	.no_trap
	move.w	d4,T_R(a3)
.no_trap
	rts
.put	move.l	d2,(a0,d6.w*4)			; the first three again at the end
	cmpi.w	#3,d6
	bhs.s	.once
	move.l	d2,16*4(a0,d6.w*4)
.once	rts

; Where the fighter is on the way: it falls back and catches up in a slow wave
live_trail
	move.l	live_now,d0
	sub.l	live_began,d0
	mulu.w	live_rate,d0
	add.w	live_wave,d0
	andi.w	#1023,d0
	move.w	(data+LV_SINE,d0.w*2),d0
	muls.w	live_swing,d0
	moveq	#14,d1
	asr.l	d1,d0
	add.l	live_lag,d0
	move.l	d0,live_gap
	divu.w	#LV_FINE,d0
	move.l	d0,d1
	swap	d1
	andi.l	#$ffff,d0
	neg.l	d0
	add.l	live_now,d0
	tst.w	d1
	beq.s	.even
	subq.l	#1,d0
	neg.w	d1
	addi.w	#LV_FINE,d1
.even	move.l	d0,live_tail
	move.w	d1,live_tail_fine
	rts

; The fighter, now: as live_ship
live_fighter
	moveq	#1,d7
	move.l	live_tail,d0
	move.w	live_tail_fine,live_fine
	bsr.s	live_ship
	clr.w	live_fine
	rts

; Ship d7 (0 X-wing, 1 fighter) at step d0 and live_fine parts: (a2) gets its
; place, 3 longs, and axes, 9 words: left, up, nose.  Keeps d7/a2.
live_ship
	move.l	d0,live_t
	lea	live_way,a0
	bsr	live_knots
	WEIGH	0,0,d0
	move.l	d0,(a2)
	WEIGH	0,2,d0
	move.l	d0,4(a2)
	move.l	live_t,d0
	muls.l	#LV_STEP,d0
	move.w	live_fine,d1
	mulu.w	#LV_STEP/LV_FINE,d1
	add.l	d1,d0
	move.l	d0,8(a2)
	WEIGH	16,0,d2
	WEIGH	16,2,d3
	movem.l	d2-d3,live_bend
	WEIGH	8,0,d0
	WEIGH	8,2,d1
	move.l	#16*LV_STEP,d2
	bsr	live_unit
	movem.w	d0-d2,12+12(a2)
	move.l	live_bend+4,d3			; it banks into its turns
	cmpi.l	#-573,d3
	bge.s	.not_down
	move.l	#-573,d3
.not_down
	addi.l	#926,d3
	tst.w	d7
	beq.s	.x_wing
	addi.l	#1183-926,d3
.x_wing	move.l	live_bend,d4
	move.w	d3,d5
	muls.w	d0,d5				; b * nose.x
	move.w	d4,d6
	muls.w	d1,d6				; ax * nose.y
	sub.l	d5,d6
	move.w	d2,d0
	move.w	d2,d1
	muls.w	d3,d0
	muls.w	d4,d1
	neg.l	d1
	move.l	d6,d2
	bsr	live_unit
	movem.w	d0-d2,12(a2)
	lea	12+12(a2),a0
	lea	12(a2),a1
	lea	12+6(a2),a3
	bsr	live_cross
	move.l	live_t,d0
	sub.l	(live_rolls,d7.w*8),d0
	cmpi.l	#LV_ROLL,d0
	bhs.s	.level
	mulu.w	#LV_FINE,d0
	add.w	live_fine,d0
	move.w	(data+LV_ROLLS,d0.w*2),d0
	muls.w	(live_rolls+4,d7.w*8),d0
	andi.w	#1023,d0
	move.w	(data+LV_SINE,d0.w*2),d5
	move.w	(data+LV_SINE+512,d0.w*2),d6
	lea	12(a2),a0
	moveq	#3-1,d4
.roll	move.w	(a0),d0
	muls.w	d6,d0
	move.w	6(a0),d1
	muls.w	d5,d1
	add.l	d1,d0
	Q14	d0
	move.w	6(a0),d1
	muls.w	d6,d1
	move.w	(a0),d2
	muls.w	d5,d2
	sub.l	d2,d1
	Q14	d1
	move.w	d1,6(a0)
	move.w	d0,(a0)+
	dbra	d4,.roll
.level	rts

; ---- The camera ---------------------------------------------------------------
live_look
	bsr	live_trail
	move.l	live_shot,a2
	move.w	S_ANCHOR(a2),d0
	bmi	.stands
	cmpi.w	#WITH_TIE,d0
	beq.s	.beside
	ext.l	d0
	move.l	live_now,d6
	sub.l	d0,d6
	bra.s	.seated
.beside	move.l	live_tail,d6
	move.w	live_tail_fine,live_fine
.seated	move.l	d6,live_seat
	move.l	d6,d0
	bsr	live_path
	movem.l	d0-d1,live_here
	move.l	live_now,d4			; how long it lasts already
	sub.l	live_began,d4
	lea	live_offset,a0
	lea	live_drift,a1
	lea	live_eye,a3
	move.w	(a1)+,d2
	muls.w	d4,d2
	asr.l	#4,d2
	add.l	(a0)+,d2
	add.l	d0,d2
	move.l	d2,(a3)+
	move.w	(a1)+,d2
	muls.w	d4,d2
	asr.l	#4,d2
	add.l	(a0)+,d2
	add.l	d1,d2
	move.l	d2,(a3)+
	move.w	(a1)+,d2
	muls.w	d4,d2
	asr.l	#4,d2
	add.l	(a0)+,d2
	muls.l	#LV_STEP,d6
	add.l	d6,d2
	move.w	live_fine,d6
	mulu.w	#LV_STEP/LV_FINE,d6
	add.l	d6,d2
	move.l	d2,(a3)+
	clr.w	live_fine
	rts
.stands	movem.l	live_stand,d0-d2
	movem.l	d0-d2,live_eye
	rts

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
	move.l	live_shot,a1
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

; NZ if any of the ball at (a0) in the view with radius d0 is in the picture;
; live_ball: were it at distance d1, and d2 more around it.  Uses d0-d5/a1
live_visible
	move.l	8(a0),d1
	move.l	d1,d2
	add.l	d0,d2
	ble.s	live_unseen
	cmpi.l	#LV_FAR,d1
	bge.s	live_unseen
	moveq	#0,d2
	tst.l	d1
	bgt.s	live_ball
	moveq	#1,d1
live_ball
	move.l	live_shot,a1
	moveq	#14,d5
	move.l	(a0),d3
	ABSL	d3
	move.w	S_WIDE(a1),d4
	mulu.w	d0,d4
	lsr.l	d5,d4
	sub.l	d4,d3
	sub.l	d2,d3
	move.w	#LV_WIDE,d4
	mulu.w	d1,d4
	lsr.l	d5,d4
	cmp.l	d4,d3
	bge.s	live_unseen
	move.l	4(a0),d3
	ABSL	d3
	move.w	S_HIGH(a1),d4
	mulu.w	d0,d4
	lsr.l	d5,d4
	sub.l	d4,d3
	sub.l	d2,d3
	move.w	#LV_HIGH,d4
	mulu.w	d1,d4
	lsr.l	d5,d4
	cmp.l	d4,d3
	bge.s	live_unseen
	moveq	#1,d0
	rts
live_unseen
	moveq	#0,d0
	rts

; Another shot
live_cut
	move.w	live_kind,d6
	bmi.s	.first
	if	SPARES
	move.w	live_next,d0
	else
	ANOTHER	.chosen
	endc
	bra.s	.chosen
.first	move.w	#LV_SHOT_COUNT,d0
	bsr	live_rnd
.chosen	move.w	d0,live_kind
	if	SPARES				; drawn a cut early: its sky gets
	move.w	d0,d6				; painted meanwhile
	ANOTHER	.drawn
.drawn	move.w	d0,live_next
	move.w	live_kind,d0
	endc
	mulu.w	#S_SIZE,d0
	lea	data+LV_SHOTS,a2
	add.l	d0,a2
	move.l	a2,live_shot
	move.w	S_LENGTH+2(a2),d0
	bsr	live_rnd
	add.w	S_LENGTH(a2),d0
	add.l	live_now,d0
	move.l	d0,live_cut_at
	move.w	S_LAG+2(a2),d0
	bsr	live_rnd
	add.w	S_LAG(a2),d0
	move.l	d0,live_lag
	move.w	S_SWING(a2),live_swing
	move.w	#1024,d0
	bsr	live_rnd
	move.w	d0,live_wave
	moveq	#4,d0
	bsr	live_rnd
	addq.w	#6,d0
	move.w	d0,live_rate
	lea	live_offset,a3
	moveq	#3-1,d6
	lea	S_OFFSET(a2),a0
.offset	move.w	S_JITTER-S_OFFSET(a0),d0
	bsr	live_around
	move.w	(a0)+,d1
	ext.l	d1
	add.l	d1,d0
	move.l	d0,(a3)+
	dbra	d6,.offset
	lea	live_drift,a3
	moveq	#3-1,d6
	lea	S_DRIFT(a2),a0
.drift	move.w	(a0)+,d0
	bsr	live_around
	move.w	d0,(a3)+
	dbra	d6,.drift
	move.l	live_now,live_began
	tst.w	S_ANCHOR(a2)
	bpl.s	.moves
	moveq	#0,d6
	move.w	S_WAIT(a2),d6
	add.l	live_now,d6
	move.l	d6,d0
	lea	live_way,a0
	bsr	live_place
	add.l	live_offset,d0
	add.l	live_offset+4,d1
	muls.l	#LV_STEP,d6
	add.l	live_offset+8,d6
	movem.l	d0-d1/d6,live_stand
.moves	; its set of meshes, and room for rocks
	move.w	S_SET(a2),d0
	mulu.w	#C_SIZE,d0
	lea	data+LV_CASTS,a0
	add.l	d0,a0
	move.l	a0,live_cast
	lea	live_rocks,a1
	moveq	#0,d1				; kind
	moveq	#0,d2				; rocks
.kind	move.w	(a0)+,d3
	add.w	d3,d2
	bra.s	.rock_next
.rock	move.w	d1,RK_KIND(a1)
	clr.w	RK_LIFE(a1)
	lea	RK_SIZE(a1),a1
.rock_next
	dbra	d3,.rock
	addq.w	#1,d1
	cmpi.w	#3,d1
	bne.s	.kind
	move.w	d2,live_count
	bsr	live_look
	st	live_anywhere
	; the traps that are in sight already
	moveq	#LV_LEAD,d7
	move.l	live_shot,a2
	move.w	S_FLOW+4(a2),d1
	cmpi.w	#-LV_ASIDE,d1
	bgt.s	.lead
	neg.w	d1
	move.l	#31200,d7
	divu.w	d1,d7
	andi.l	#$ffff,d7
	sub.l	live_now,d7
	add.l	live_seat,d7
	move.l	live_offset+8,d1
	divs.w	#LV_STEP,d1
	ext.l	d1
	add.l	d1,d7
.lead	move.l	d7,live_lead
	divs.w	#LV_KNOT,d7
	moveq	#1,d6
.trap	cmp.w	d7,d6
	bge.s	.traps_done
	movem.w	d6-d7,-(sp)
	muls.w	#LV_KNOT,d6
	add.l	live_now,d6
	move.l	d6,d0
	bsr	live_spring
	movem.w	(sp)+,d6-d7
	addq.w	#1,d6
	bra.s	.trap
.traps_done
	move.l	a4,-(sp)
	lea	live_rocks,a4
	move.w	live_count,d7
	subq.w	#1,d7
.fill	moveq	#4-1,d6
.try	tst.w	RK_LIFE(a4)
	bne.s	.filled
	movem.w	d6-d7,-(sp)
	bsr	live_offer
	movem.w	(sp)+,d6-d7
	dbra	d6,.try
.filled	lea	RK_SIZE(a4),a4
	dbra	d7,.fill
	move.l	(sp)+,a4
	clr.w	live_turn_of
	rts

; ---- Rocks --------------------------------------------------------------------
; Try to give rock a4 a place where it will come into view
live_offer
	move.l	live_shot,a2
	move.w	RK_KIND(a4),d0
	mulu.w	#K_SIZE,d0
	lea	data+LV_KINDS,a3
	add.l	d0,a3
	move.w	K_MORE(a3),d0
	bsr	live_rnd
	add.w	K_LEAST(a3),d0
	move.w	d0,live_r
	move.w	S_DEPTH+2(a2),d0
	bsr	live_rnd
	add.w	S_DEPTH(a2),d0
	move.w	d0,d7				; distance
	move.w	S_FLOW+4(a2),d2
	cmpi.w	#LV_ASIDE,d2
	bge.s	.goes
	cmpi.w	#-LV_ASIDE,d2
	ble.s	.comes
	moveq	#LV_SPARE,d6
	bra.s	.steps
.comes	neg.w	d2
	move.l	#LV_FAR,d6
	sub.w	d7,d6				; both below 32768
	divu.w	d2,d6
	bra.s	.steps
.goes	moveq	#0,d6
	move.w	d7,d6
	add.w	live_r,d6
	divu.w	d2,d6
.steps	andi.l	#$ffff,d6
	tst.b	live_anywhere
	beq.s	.unseen
	move.w	d6,d0
	addq.w	#1,d0
	bsr	live_rnd
	move.l	d0,d6
	bra.s	.ahead
.unseen	moveq	#LV_SPARE_MORE,d0
	bsr	live_rnd
	add.l	d0,d6
	addq.l	#1,d6
.ahead	tst.w	S_ANCHOR(a2)
	bpl.s	.moving
	moveq	#0,d6
.moving	move.w	#26000,d0
	bsr	live_around
	muls.w	d7,d0
	add.l	d0,d0
	swap	d0
	move.w	d0,d3
	move.w	#12000,d0
	bsr	live_around
	muls.w	d7,d0
	add.l	d0,d0
	swap	d0
	move.w	d0,d4
	lea	S_TURN(a2),a0
	lea	live_eye,a1
	lea	live_at,a3
	moveq	#14,d5
	moveq	#3-1,d2
.axis	move.w	(a0),d0
	muls.w	d3,d0
	move.w	6(a0),d1
	muls.w	d4,d1
	add.l	d1,d0
	move.w	12(a0),d1
	muls.w	d7,d1
	add.l	d1,d0
	asr.l	d5,d0
	add.l	(a1)+,d0
	move.l	d0,(a3)+
	addq.l	#2,a0
	dbra	d2,.axis
	tst.l	d6
	beq.s	live_settle
	move.l	live_seat,d0			; the way of the camera till then
	add.l	d6,d0
	bsr	live_path
	sub.l	live_here,d0
	add.l	d0,live_at
	sub.l	live_here+4,d1
	add.l	d1,live_at+4
	muls.w	#LV_STEP,d6
	add.l	d6,live_at+8

; Is live_at free for rock a4 with radius live_r, off the ships' way and,
; unless live_anywhere, out of sight?  NZ if so, and it is there.
live_settle
	lea	live_at,a0
	lea	live_c,a3
	bsr	live_seen
	beq	.no
	moveq	#0,d6
	move.w	live_r,d6
	tst.b	live_anywhere
	bne.s	.may
	move.l	d6,d0
	lea	live_c,a0
	bsr	live_visible
	bne	.no
.may	move.l	d6,d7
	lsr.l	#2,d7
	add.l	d6,d7
	addi.l	#540,d7				; nearer it would be cut open
	move.l	live_shot,a2
	move.w	S_FLOW+4(a2),d1
	cmpi.w	#LV_ASIDE,d1
	bge.s	.passes
	cmpi.w	#-LV_ASIDE,d1
	ble.s	.passes
	move.l	live_c+8,d0			; it goes from side to side
	subi.l	#300,d0
	cmp.l	d7,d0
	blt	.no
	bra.s	.clear
.passes	move.l	d7,d0
	sub.l	live_c+8,d0
	lsl.l	#4,d0
	divs.w	d1,d0				; 16ths of a step until it is that near
	tst.w	d1
	bpl.s	.leaves
	tst.w	d0
	ble	.no
.leaves	tst.w	d0
	ble.s	.clear
	cmpi.w	#2560,d0
	bge.s	.clear
	move.w	S_FLOW(a2),d1
	muls.w	d0,d1
	asr.l	#4,d1
	add.l	live_c,d1
	move.w	S_FLOW+2(a2),d2
	muls.w	d0,d2
	asr.l	#4,d2
	add.l	live_c+4,d2
	lea	live_there,a0
	movem.l	d1-d2,(a0)
	move.l	d6,d0
	move.l	d7,d1
	move.l	#400,d2
	bsr	live_ball
	bne	.no
.clear	move.l	live_now,d1			; when the ships are there
	muls.l	#LV_STEP,d1
	move.l	live_at+8,d0
	sub.l	d1,d0
	divs.w	#LV_STEP,d0
	ext.l	d0
	add.l	live_now,d0
	move.l	live_last,d2
	subq.l	#3,d2
	muls.l	#LV_KNOT,d2
	cmp.l	d2,d0
	bge	.no
	move.l	live_now,d2
	subi.l	#LV_PASSED,d2
	cmp.l	d2,d0
	ble.s	.off_way
	lea	live_way,a0
	bsr	live_place
	move.l	d6,d3
	lsr.l	#3,d3
	add.l	d6,d3
	addi.l	#800,d3
	sub.l	live_at,d0
	ABSL	d0
	cmp.l	d3,d0
	bge.s	.off_way
	sub.l	live_at+4,d1
	ABSL	d1
	cmp.l	d3,d1
	bge.s	.off_way
	mulu.w	d0,d0
	mulu.w	d1,d1
	add.l	d1,d0
	mulu.w	d3,d3
	cmp.l	d3,d0
	blo	.no
.off_way
	lea	live_rocks,a0
	movem.l	live_at,d1-d3
	move.w	live_count,d5
	subq.w	#1,d5
.other	tst.w	RK_LIFE(a0)
	beq.s	.apart
	moveq	#0,d4
	move.w	RK_R(a0),d4
	add.l	d6,d4
	move.l	d1,d0
	sub.l	RK_AT(a0),d0
	ABSL	d0
	cmp.l	d4,d0
	bge.s	.apart
	move.l	d2,d0
	sub.l	RK_AT+4(a0),d0
	ABSL	d0
	cmp.l	d4,d0
	bge.s	.apart
	move.l	d3,d0
	sub.l	RK_AT+8(a0),d0
	ABSL	d0
	cmp.l	d4,d0
	blt	.no
.apart	lea	RK_SIZE(a0),a0
	dbra	d5,.other

	movem.l	d1-d3,RK_AT(a4)
	movem.l	live_c,d1-d3
	movem.l	d1-d3,RK_C(a4)
	st	RK_SEEN(a4)
	move.w	d6,RK_R(a4)
	move.w	#LV_PATIENCE,RK_LIFE(a4)
	clr.w	RK_SHOWN(a4)
	move.w	RK_KIND(a4),d0
	mulu.w	#K_SIZE,d0
	lea	data+LV_KINDS,a0
	move.w	K_FACTOR(a0,d0.l),d0
	mulu.w	d6,d0
	moveq	#10,d1
	lsr.l	d1,d0
	move.w	d0,RK_FACTOR(a4)
	bsr	live_rnd
	move.w	live_random,RK_ANGLE(a4)
	move.l	#LV_SPIN_RIM,d0
	divu.w	d6,d0
	cmpi.w	#LV_SPIN,d0
	bls.s	.slow
	move.w	#LV_SPIN,d0
.slow	bsr	live_around
	move.w	d0,RK_RATE(a4)
	moveq	#64,d0
	bsr	live_rnd
	mulu.w	#18,d0
	lea	data+LV_TURNS,a2
	add.l	d0,a2
	moveq	#3,d0
	bsr	live_rnd
	move.w	d0,RK_FIRST(a4)
	move.l	a2,a0
	lea	RK_AXES(a4),a3
	bsr	live_turn
	move.l	a2,a0
	lea	RK_SUN(a4),a3
	bsr	live_sunlight
	moveq	#1,d0
	rts
.no	moveq	#0,d0
	rts

; Put a rock where the X-wing would fly at step d0 without its next turn
live_spring
	subq.l	#LV_TRAP,d0
	divu.l	#LV_KNOT,d0
	addq.l	#3,d0
	andi.w	#15,d0
	lsl.w	#4,d0
	lea	(live_traps,d0.w),a0
	moveq	#0,d1				; kind
	move.w	T_R(a0),d2
	beq.s	.none
	cmpi.w	#700,d2
	bgt.s	.large
	moveq	#1,d1
.large	lea	live_rocks,a1
	move.w	live_count,d3
	subq.w	#1,d3
.rock	tst.w	RK_LIFE(a1)
	bne.s	.next
	cmp.w	RK_KIND(a1),d1
	beq.s	.free
.next	lea	RK_SIZE(a1),a1
	dbra	d3,.rock
.none	rts
.free	movem.l	a0/a4,-(sp)
	move.l	a1,a4
	move.w	d2,live_r
	movem.l	T_AT(a0),d0-d2
	movem.l	d0-d2,live_at
	bsr	live_settle
	movem.l	(sp)+,a0/a4
	tst.l	d0
	beq.s	.smaller
	clr.w	T_R(a0)
	rts
.smaller
	move.w	T_R(a0),d0
	lsr.w	#2,d0
	sub.w	d0,T_R(a0)
	rts

; ---- A step -------------------------------------------------------------------
live_step
	addq.l	#1,live_now
	move.l	live_now,d0
	divul.l	#LV_KNOT,d1:d0
	tst.l	d1
	bne.s	.known
	bsr	live_extend
.known	clr.b	live_fresh
	move.l	live_now,d0
	cmp.l	live_cut_at,d0
	blt.s	.goes_on
	bsr	live_cut
	st	live_fresh
	bra.s	.camera
.goes_on
	bsr	live_look
.camera	bsr	live_shoot
	move.l	a4,-(sp)
	lea	live_rocks,a4
	move.w	live_count,d7
	subq.w	#1,d7
.rock	tst.w	RK_LIFE(a4)
	beq.s	.next
	move.w	RK_RATE(a4),d0
	add.w	d0,RK_ANGLE(a4)
	lea	RK_AT(a4),a0
	lea	RK_C(a4),a3
	bsr	live_seen
	sne	RK_SEEN(a4)
	beq.s	.unseen
	moveq	#0,d0
	move.w	RK_R(a4),d0
	lea	RK_C(a4),a0
	bsr	live_visible
	beq.s	.unseen
	st	RK_SHOWN(a4)
	bra.s	.next
.unseen	tst.b	RK_SHOWN(a4)
	beq.s	.waits
	clr.w	RK_LIFE(a4)
	bra.s	.next
.waits	subq.w	#1,RK_LIFE(a4)
.next	lea	RK_SIZE(a4),a4
	dbra	d7,.rock
	tst.b	live_fresh
	bne.s	.done
	move.l	live_shot,a0
	tst.w	S_ANCHOR(a0)
	bmi.s	.done
	sf	live_anywhere
	move.l	live_now,d0
	add.l	live_lead,d0
	bsr	live_spring
	moveq	#2-1,d7
.offer	move.w	live_turn_of,d0
	move.w	d0,d1
	addq.w	#1,d1
	cmp.w	live_count,d1
	bne.s	.round
	moveq	#0,d1
.round	move.w	d1,live_turn_of
	mulu.w	#RK_SIZE,d0
	lea	live_rocks,a4
	add.l	d0,a4
	tst.w	RK_LIFE(a4)
	bne.s	.has_one
	move.w	d7,-(sp)
	bsr	live_offer
	move.w	(sp)+,d7
.has_one
	dbra	d7,.offer
.done	move.l	(sp)+,a4
	rts

; ---- The fighter's guns -------------------------------------------------------
live_shoot
	lea	live_bolts,a0
	moveq	#LV_BOLTS-1,d7
.bolt	move.w	B_AGE(a0),d0
	bmi.s	.next
	addq.w	#1,d0
	cmpi.w	#LV_BOLT_LIFE,d0
	blo.s	.flies
	moveq	#-1,d0
.flies	move.w	d0,B_AGE(a0)
	movem.l	B_WAY(a0),d0-d2
	add.l	d0,B_AT(a0)
	add.l	d1,B_AT+4(a0)
	add.l	d2,B_AT+8(a0)
.next	lea	B_SIZE(a0),a0
	dbra	d7,.bolt
	move.l	live_now,d0
	cmp.l	live_fire_at,d0
	bge.s	.fire
	rts
.fire	lea	live_body,a2
	bsr	live_fighter
	tst.b	live_second
	bne.s	.aimed
	move.w	#1024,d0
	bsr	live_rnd
	move.w	(data+LV_SINE+512,d0.w*2),d1
	muls.w	#270,d1
	Q14	d1
	move.w	d1,live_miss
	move.w	(data+LV_SINE,d0.w*2),d1
	muls.w	#270,d1
	Q14	d1
	move.w	d1,live_miss+2
.aimed	move.w	live_next_bolt,d0
	move.w	d0,d1
	addq.w	#1,d1
	andi.w	#LV_BOLTS-1,d1
	move.w	d1,live_next_bolt
	mulu.w	#B_SIZE,d0
	lea	live_bolts,a3
	add.l	d0,a3
	clr.w	B_AGE(a3)
	moveq	#35,d3				; two barrels, one after the other
	tst.b	live_second
	bne.s	.barrel
	neg.w	d3
.barrel	lea	12(a2),a0
	lea	(a2),a1
	moveq	#14,d5
	moveq	#3-1,d4
	lea	B_AT(a3),a3
.muzzle	move.w	(a0),d0
	muls.w	d3,d0
	move.w	6(a0),d1
	muls.w	#-90,d1
	add.l	d1,d0
	move.w	12(a0),d1
	muls.w	#280,d1
	add.l	d1,d0
	asr.l	d5,d0
	add.l	(a1)+,d0
	cmpi.w	#1,d4
	bne.s	.level
	addi.l	#40,d0
.level	move.l	d0,(a3)+
	addq.l	#2,a0
	dbra	d4,.muzzle
	lea	-B_AT-12(a3),a3
	move.l	a3,a2
	; They need 3/8 of the way between the ships; the X-wing has turned a
	; little by then.
	move.l	live_gap,d0
	mulu.w	#3,d0
	divu.w	#8*LV_FINE,d0
	andi.l	#$ffff,d0
	subq.l	#4,d0
	bpl.s	.leads
	moveq	#0,d0
.leads	add.l	live_now,d0
	move.l	d0,live_t
	lea	live_way,a0
	bsr	live_place
	move.w	live_miss,d2
	ext.l	d2
	add.l	d2,d0
	sub.l	B_AT(a2),d0
	move.w	live_miss+2,d2
	ext.l	d2
	add.l	d2,d1
	sub.l	B_AT+4(a2),d1
	move.l	live_t,d2
	muls.l	#LV_STEP,d2
	sub.l	B_AT+8(a2),d2
	bsr	live_unit
	movem.w	d0-d2,B_AXES+12(a2)
	moveq	#14,d5
	move.w	d0,d3
	muls.w	#LV_BOLT_STEP,d3
	asr.l	d5,d3
	move.l	d3,B_WAY(a2)
	move.w	d1,d3
	muls.w	#LV_BOLT_STEP,d3
	asr.l	d5,d3
	move.l	d3,B_WAY+4(a2)
	move.w	d2,d3
	muls.w	#LV_BOLT_STEP,d3
	asr.l	d5,d3
	move.l	d3,B_WAY+8(a2)
	ext.l	d0
	neg.l	d0
	ext.l	d2
	exg	d0,d2
	moveq	#0,d1
	bsr	live_unit
	movem.w	d0-d2,B_AXES(a2)
	lea	B_AXES+12(a2),a0
	lea	B_AXES(a2),a1
	lea	B_AXES+6(a2),a3
	bsr	live_cross
	moveq	#1,d0
	not.b	live_second
	bne.s	.when
	moveq	#LV_SALVO,d0
	tst.w	live_salvo
	beq.s	.pause
	subq.w	#1,live_salvo
	bra.s	.when
.pause	moveq	#4,d0
	bsr	live_rnd
	move.w	d0,live_salvo
	moveq	#LV_PAUSE_MORE,d0
	bsr	live_rnd
	addi.l	#LV_PAUSE,d0
.when	add.l	live_now,d0
	move.l	d0,live_fire_at
	rts

; ---- A picture ----------------------------------------------------------------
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

live_picture
	movem.l	a4-a6,-(sp)
	move.w	live_slot,d0
	bsr	frame_record
	move.l	live_shot,a0
	move.l	S_PLATE(a0),F_BACKDROP(a6)
	moveq	#0,d0
	move.w	S_SET(a0),d0
	move.l	d0,F_POSE(a6)
	move.l	live_cast,a5
	lea	C_FIRST(a5),a4			; triangles of the object at hand
	lea	live_shown,a0
	moveq	#0,d0
	moveq	#(OBJECTS+3)/4-1,d1
.none	move.l	d0,(a0)+
	dbra	d1,.none

	moveq	#0,d7
.ship	move.l	live_now,d0
	lea	live_body,a2
	tst.w	d7
	bne.s	.fighter
	bsr	live_ship
	bra.s	.leads
.fighter
	bsr	live_fighter
	moveq	#40,d0
	add.l	d0,live_body+4
.leads	lea	live_matrices,a2
	move.w	d7,d0
	mulu.w	#12*4,d0
	add.l	d0,a2
	lea	live_body,a0
	lea	12(a0),a1
	bsr	live_matrix
	sne	(live_shown,d7.w)
	lea	live_body+12,a0			; light per group of like faces
	lea	live_sun,a3
	bsr	live_sunlight
	movem.w	live_sun,d2-d4
	lea	L_LEVEL(a6),a0
	add.w	(a4)+,a0
	move.l	C_NORMALS(a5,d7.w*4),a1
	add.l	#data,a1
	lea	data+LV_LEVEL+128,a2
	move.w	C_CLUSTERS(a5,d7.w*2),d6
	subq.w	#1,d6
.group	move.w	(a1)+,d0
	muls.w	d2,d0
	move.w	(a1)+,d1
	muls.w	d3,d1
	add.l	d1,d0
	move.w	(a1)+,d1
	muls.w	d4,d1
	add.l	d1,d0
	swap	d0
	asr.w	#5,d0
	move.b	(a2,d0.w),d0
	move.w	(a1)+,d1			; faces - 1
.face	move.b	d0,(a0)+
	dbra	d1,.face
	dbra	d6,.group
	addq.w	#1,d7
	cmpi.w	#2,d7
	bne	.ship

	lea	live_matrices+2*12*4,a2
	lea	live_shown+2,a1
	lea	live_rocks,a5
	move.w	live_count,d7
	subq.w	#1,d7
.rock	move.w	d7,-(sp)
	move.l	a1,-(sp)
	bsr	.stone
	move.l	(sp)+,a1
	move.w	(sp)+,d7
	addq.l	#1,a1
	addq.l	#2,a4
	lea	RK_SIZE(a5),a5
	dbra	d7,.rock

	lea	live_bolts,a5
	moveq	#LV_BOLTS-1,d7
.bolt	tst.w	B_AGE(a5)
	bpl.s	.flies
	lea	12*4(a2),a2
	bra.s	.no_bolt
.flies	move.l	a1,-(sp)
	lea	B_AT(a5),a0
	lea	B_AXES(a5),a1
	bsr	live_matrix
	move.l	(sp)+,a1
	sne	(a1)
.no_bolt
	addq.l	#1,a1
	lea	B_SIZE(a5),a5
	dbra	d7,.bolt

	lea	live_matrices,a0		; the X-wing's flames
	moveq	#12-1,d0
.flame	move.l	(a0)+,(a2)+
	dbra	d0,.flame
	move.b	live_shown,(a1)
	bsr	live_dust
	movem.l	(sp)+,a4-a6
	rts

; Rock a5: its matrix at (a2), its triangles' levels, (a1) = it is shown
.stone	tst.w	RK_LIFE(a5)
	beq.s	.hidden
	tst.b	RK_SEEN(a5)
	beq.s	.hidden
	tst.b	RK_SHOWN(a5)
	beq.s	.hidden
	move.l	RK_C+8(a5),d1
	cmpi.l	#LV_FAR,d1
	blt.s	.shown
.hidden	lea	12*4(a2),a2
	rts
.shown	st	(a1)
	move.w	RK_FACTOR(a5),d7
	cmpi.l	#LV_GROWN,d1
	ble.s	.grown
	move.l	#LV_FAR,d0			; it grows out of the dark
	sub.l	d1,d0
	swap	d0
	clr.w	d0
	lsr.l	#2,d0
	divu.w	#LV_FAR-LV_GROWN,d0
	move.w	#32768,d1
	sub.w	d0,d1
	mulu.w	d1,d0
	Q14	d0
	mulu.w	d0,d7
	Q14	d7
.grown	move.w	RK_ANGLE(a5),d0
	lsr.w	#6,d0
	move.w	(data+LV_SINE,d0.w*2),d5
	move.w	(data+LV_SINE+512,d0.w*2),d6
	move.w	RK_FIRST(a5),d0			; the axes it stands on turn
	move.w	d0,d1
	mulu.w	#6,d1
	lea	RK_AXES(a5),a0
	lea	live_axes,a1
	move.l	(a0,d1.w),(a1,d1.w)
	move.w	4(a0,d1.w),4(a1,d1.w)
	lea	live_sun,a3
	move.w	RK_SUN(a5,d0.w*2),(a3,d0.w*2)
	movem.w	(.turning,pc,d0.w*4),d3-d4	; the two others, * 2
	move.w	RK_SUN(a5,d3.w),d1
	move.w	RK_SUN(a5,d4.w),d2
	lea	(a3,d3.w),a3
	bsr	.both
	move.w	d1,(a3)
	lea	live_sun,a3
	move.w	d2,(a3,d4.w)
	mulu.w	#3,d3
	mulu.w	#3,d4
	moveq	#3-1,d0
.part	move.w	(a0,d3.w),d1
	move.w	(a0,d4.w),d2
	bsr	.both
	move.w	d1,(a1,d3.w)
	move.w	d2,(a1,d4.w)
	addq.w	#2,d3
	addq.w	#2,d4
	dbra	d0,.part
	lea	live_axes,a0
	move.l	RK_C+8(a5),(a2)+
	TIMES	4
	TIMES	10
	TIMES	16
	move.l	RK_C(a5),(a2)+
	TIMES	12
	TIMES	0
	TIMES	6
	move.l	RK_C+4(a5),(a2)+
	TIMES	2
	TIMES	8
	TIMES	14
	; the row of levels for where the sun is
	movem.w	live_sun,d0-d2
	move.l	d0,d3
	ABSL	d3
	move.l	d1,d4
	ABSL	d4
	move.l	d3,d5
	add.l	d4,d5
	move.l	d2,d6
	ABSL	d6
	add.l	d6,d5				; the sum of all three
	tst.w	d2
	bpl.s	.front
	neg.l	d4
	add.l	d5,d4				; the far half is folded out
	neg.l	d3
	add.l	d5,d3
	exg	d3,d4				; d3 = sum - |y|, d4 = sum - |x|
	tst.w	d0
	bpl.s	.x
	neg.l	d3
.x	tst.w	d1
	bpl.s	.y
	neg.l	d4
.y	move.l	d3,d0
	move.l	d4,d1
.front	add.l	d5,d0
	lsl.l	#4,d0
	divu.w	d5,d0
	cmpi.w	#31,d0
	bls.s	.column
	moveq	#31,d0
.column	add.l	d5,d1
	lsl.l	#4,d1
	divu.w	d5,d1
	cmpi.w	#31,d1
	bls.s	.row
	moveq	#31,d1
.row	lsl.w	#5,d1
	add.w	d0,d1
	move.w	RK_KIND(a5),d0
	mulu.w	#K_SIZE,d0
	lea	data+LV_KINDS,a0
	add.l	d0,a0
	move.w	K_FACES(a0),d0
	mulu.w	d0,d1
	add.l	K_LEVELS(a0),d1
	lea	data,a0
	add.l	d1,a0
	lea	L_LEVEL(a6),a1
	add.w	(a4),a1
	lsr.w	#2,d0
	subq.w	#1,d0
.levels	move.l	(a0)+,(a1)+			; a multiple of 4: what is too much is
						; written over by the next rock, or a
						; bolt's, whose colours have no levels
	dbra	d0,.levels
	rts
.turning
	dc.w	2,4,4,0,0,2
.both						; d1, d2 turned by sine d5, cosine d6
	movem.l	d3-d4,-(sp)
	move.w	d1,d3
	muls.w	d6,d3
	move.w	d2,d4
	muls.w	d5,d4
	add.l	d4,d3
	Q14	d3
	muls.w	d6,d2
	muls.w	d5,d1
	sub.l	d1,d2
	Q14	d2
	move.w	d3,d1
	movem.l	(sp)+,d3-d4
	rts

; Streaks from where grains of dust were half a step ago
live_dust
	lea	L_FRONT+2(a6),a2
	lea	data+LV_MOTES_AT,a3
	move.l	live_shot,a5
	moveq	#LV_MOTES-1,d7
.mote	move.w	d7,-(sp)
	move.w	(a3)+,d0
	sub.w	live_eye+2,d0			; the box repeats: low words do
	andi.w	#LV_BOX_X-1,d0
	subi.w	#LV_BOX_X/2,d0
	move.w	(a3)+,d1
	sub.w	live_eye+6,d1
	andi.w	#LV_BOX_Y-1,d1
	subi.w	#LV_BOX_Y/2,d1
	move.w	(a3)+,d2
	sub.w	live_eye+10,d2
	andi.w	#LV_BOX_Z-1,d2
	subi.w	#LV_BOX_Z/2,d2
	lea	S_VIEW+12(a5),a1
	ROW	d3,d4
	Q14	d3				; distance
	cmpi.w	#200,d3
	blt	.next
	move.w	S_FLOW+4(a5),d6
	asr.w	#1,d6
	neg.w	d6
	add.w	d3,d6				; the same half a step ago
	cmpi.w	#200,d6
	blt	.next
	lea	S_VIEW(a5),a1
	ROW	d4,d5
	Q14	d4
	ROW	d5,d7
	Q14	d5
	move.w	d4,d0				; is it in the picture's cone?
	bsr	.inside
	bge	.next
	move.w	d5,d0
	bsr	.inside
	bge	.next
	move.w	S_FLOW(a5),d1
	asr.w	#1,d1
	neg.w	d1
	add.w	d4,d1
	move.w	S_FLOW+2(a5),d2
	asr.w	#1,d2
	neg.w	d2
	add.w	d5,d2
	exg	d3,d6
	move.w	d1,d0
	bsr	.inside
	bge	.out
	move.w	d2,d0
	bsr	.inside
	bge	.out
	muls.w	#LV_ACROSS,d1			; its end's place
	divs.w	d3,d1
	muls.w	#1000,d2
	divs.w	d3,d2
	exg	d3,d6
	muls.w	#LV_ACROSS,d4			; and its own
	divs.w	d3,d4
	muls.w	#1000,d5
	divs.w	d3,d5
	sub.w	d4,d1
	sub.w	d5,d2
	ext.l	d1
	ext.l	d2
	move.l	d1,d0
	ABSL	d0
	move.l	d2,d6
	ABSL	d6
	cmp.l	d6,d0
	bhs.s	.longer
	move.l	d6,d0
.longer	tst.w	d0
	bne.s	.moved
	moveq	#1,d0
.moved	lsl.l	#7,d1
	divs.w	d0,d1
	ext.l	d1
	lsl.l	#7,d2
	divs.w	d0,d2
	ext.l	d2
	cmpi.w	#MOTE_DOTS-1,d0
	bls.s	.short
	moveq	#MOTE_DOTS-1,d0
.short	lsr.w	#8,d3
	cmpi.w	#15,d3
	bls.s	.shade
	moveq	#15,d3
.shade	move.w	(data+LV_SHADES,d3.w*2),d3
	ext.l	d4
	addi.l	#WIDTH/2,d4
	lsl.l	#7,d4
	ext.l	d5
	addi.l	#HEIGHT/2,d5
	lsl.l	#7,d5
	moveq	#64,d6
	add.l	d6,d4
	add.l	d6,d5
.dot	cmpi.l	#WIDTH*128,d4
	bhs.s	.outside
	cmpi.l	#HEIGHT*128,d5
	bhs.s	.outside
	move.l	d5,d6
	if	WIDE
	lsr.l	#7,d6
	mulu.w	#LINE_BYTES,d6
	move.l	d4,d7
	lsr.l	#8,d7
	lsl.l	#2,d7
	add.l	d7,d6
	move.l	d6,(a2)+
	else
	add.l	d6,d6
	andi.w	#$ff00,d6
	move.l	d4,d7
	lsr.l	#7,d7
	add.w	d7,d6
	move.w	d6,(a2)+
	endc
	move.w	d3,(a2)+
.outside
	add.l	d1,d4
	add.l	d2,d5
	dbra	d0,.dot
.next	move.w	(sp)+,d7
	dbra	d7,.mote
	move.l	a2,d0
	lea	L_FRONT+2(a6),a2
	sub.l	a2,d0
	if	WIDE
	divu.w	#MOTE_BYTES,d0
	else
	lsr.l	#2,d0
	endc
	move.w	d0,-(a2)
	rts
.out	exg	d3,d6
	bra.s	.next
.inside	tst.w	d0				; |d0| - d3
	bpl.s	.positive
	neg.w	d0
.positive
	cmp.w	d3,d0
	rts

	bss
	cnop	0,4
live_random	ds.l	1
	if	SPARES
live_next	ds.l	1			; word: the next kind of shot
	endc
live_now	ds.l	1			; the model's step
live_wanted	ds.l	1			; the picture's
live_last	ds.l	1			; the last known control point
live_cut_at	ds.l	1
live_began	ds.l	1			; of the shot
live_shot	ds.l	1			; it in LV_SHOTS
live_cast	ds.l	1			; its meshes in LV_CASTS
live_lag	ds.l	1			; the fighter is behind, parts: mean
live_gap	ds.l	1			; now
live_tail	ds.l	1			; so it is at this step
live_seat	ds.l	1			; and the camera at this one
live_lead	ds.l	1			; steps a trap is set ahead
live_fire_at	ds.l	1
live_t		ds.l	1
live_fine	ds.w	1			; parts of a step for live_knots
live_tail_fine	ds.w	1
live_swing	ds.w	1
live_wave	ds.w	1
live_rate	ds.w	1
		ds.w	1
live_bend	ds.l	2
live_here	ds.l	2			; the camera's way now
live_eye	ds.l	3
live_stand	ds.l	3
live_offset	ds.l	3
live_at		ds.l	3
live_c		ds.l	3
live_there	ds.l	2
live_body	ds.l	3
		ds.w	9
live_axes	ds.w	9
live_drift	ds.w	3
live_sun	ds.w	3
live_miss	ds.w	2
live_kind	ds.w	1			; number of the shot
live_slot	ds.w	1			; record of the next picture
live_count	ds.w	1			; rocks
live_turn_of	ds.w	1
live_r		ds.w	1
live_figure	ds.w	1
live_figure_left	ds.w	1
live_phase	ds.w	1
live_side	ds.w	1
live_salvo	ds.w	1
live_next_bolt	ds.w	1
live_second	ds.b	1
live_anywhere	ds.b	1
live_fresh	ds.b	1
live_ready	ds.b	1			; the record is that of live_now
	cnop	0,4
live_rolls	ds.l	2*2			; step it starts, way.w
live_way	ds.l	16+3			; control points x.w, y.w
live_soft	ds.l	16+3
live_traps	ds.b	16*T_SIZE
live_bolts	ds.b	LV_BOLTS*B_SIZE
live_rocks	ds.b	LV_ROCKS*RK_SIZE
	cnop	0,4
live_shown	ds.b	(OBJECTS+3)/4*4
live_matrices	ds.l	OBJECTS*12
live_records	ds.b	RECORDS*L_SIZE
	text
