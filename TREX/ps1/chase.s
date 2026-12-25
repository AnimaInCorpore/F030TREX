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
S_WAIT		equ	84			; steps till they come by if it stands
S_PLATE		equ	86			; the backdrop, offset in data
S_RUN		equ	90			; bit 0: for the runs between big rocks, 1..3:
						; where the ships part, by live_room
	ifd	LV_WINDOWS
S_PILOT		equ	92			; the camera is the X-wing's pilot: 1, the
						; TIE's: 2; else 0
S_WINDOW	equ	94			; what the DSP's mask begins with, in data
S_GLASS		equ	98			; a bit per pixel, 1 = window; 0: no cockpit
S_SIZE		equ	102
	else
S_SIZE		equ	92
	endc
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
RK_GROWS	equ	5			; and came from far away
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
T_R		equ	12			; 0: nothing
T_SET		equ	14			; the rock is there
T_SIZE		equ	16
	if	LV_WILD
OTHERS		equ	2*4*(LV_RING+LV_POINTS-1)	; from the X-wing's way to the fighter's
	endc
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
	ifd	SOUND
L_SOUND		equ	L_LEVEL+(TRIANGLES+3)/4*4
L_WINDOW	equ	L_SOUND+SR_SIZE
	else
L_WINDOW	equ	L_LEVEL+(TRIANGLES+3)/4*4
	endc
	ifd	LV_WINDOWS
L_BEHIND	equ	L_WINDOW+4		; a pilot's stars
L_SIZE		equ	L_BEHIND+4+LV_STARS_MOST*4
	else
L_SIZE		equ	L_WINDOW
	endc

	include	"live_macros.s"

; A step's weights: LV_POINTS (4 or 6) each for the place, the way and the bend
W_WAY		equ	LV_POINTS*2
W_BEND		equ	LV_POINTS*4
WEIGH	macro					; \3 = the weights at \1(a1) times the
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
	if	LV_POINTS=6
	move.w	\1+8(a1),d5
	muls.w	\2+16(a0),d5
	add.l	d5,\3
	move.w	\1+10(a1),d5
	muls.w	\2+20(a0),d5
	add.l	d5,\3
	endc
	Q14	\3
	ext.l	\3
	endm
	ifnd	LIVE_LATE			; for tests: 26885 (chase_hires: 20484) is
LIVE_LATE	equ	0			; just before the way in cm wraps, after 4.8 days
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
	if	LV_WILD
	move.l	#-1000,live_block_at
	move.w	#LV_SPLIT,live_rest
	endc
	moveq	#-1,d0
	move.l	d0,live_lit+(RECORDS-1)*4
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
	ifd	SOUND
	bsr	live_sound_start
	endc
	rts

	include	"live.s"
	ifd	SOUND
	include	"chase_sound.s"
	endc

	if	LV_WILD
; The ship of (a0) in live_rolls swings aside from step d1: way d2, but if that is
; known out of the bank it will be in, or it might turn over.  Uses d0-d7/a0-a3.
live_aside
	move.l	a0,-(sp)
	move.l	#-1000,(a0)
	move.l	d1,-(sp)
	bmi.s	.known
	move.l	a0,d7
	sub.l	#live_rolls,d7
	lsr.w	#3,d7
	move.l	d1,d0
	addi.l	#LV_ROLL/2,d0
	lea	live_body,a2
	bsr	live_ship
	moveq	#1,d2
	tst.w	12+2(a2)			; its left side is down?
	bmi.s	.known
	moveq	#-1,d2
.known	move.l	(sp)+,d1
	move.l	(sp)+,a0
	move.l	d1,(a0)
	move.w	d2,4(a0)
	rts
	endc

; ---- The way ------------------------------------------------------------------
; a0, a1 = control points and weights at step d0 and live_fine parts; a0 = a
; table of points
live_knots
	divul.l	#LV_KNOT,d1:d0
	mulu.w	#LV_FINE,d1
	add.w	live_fine,d1
	mulu.w	#LV_POINTS*6,d1
	lea	data+LV_SPLINE,a1
	add.l	d1,a1
	andi.w	#LV_RING-1,d0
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
	if	LV_WILD
	move.l	live_shot,a1
	cmpi.w	#WITH_TIE,S_ANCHOR(a1)
	bne.s	.softly
	lea	OTHERS(a0),a0
.softly
	endc
	bsr	live_place
	move.l	d0,d2
	move.l	d1,d3
	move.l	(sp)+,d0
	lea	live_way,a0
	if	LV_WILD
	move.l	live_shot,a1
	cmpi.w	#WITH_TIE,S_ANCHOR(a1)
	bne.s	.its_own
	lea	OTHERS(a0),a0
.its_own
	endc
	bsr	live_place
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
	moveq	#5,d0
	bsr	live_rnd
	add.w	live_figure,d0
	addq.w	#1,d0
	cmpi.w	#6,d0
	blo.s	.figure
	subq.w	#6,d0
.figure	move.w	d0,live_figure
	moveq	#3,d0
	bsr	live_rnd
	addq.w	#2,d0
	move.w	d0,live_figure_left
	moveq	#4,d0
	bsr	live_rnd
	move.w	d0,live_phase
	cmpi.w	#5,live_figure
	bne.s	.short
	moveq	#LV_RUN_MORE+1,d0
	bsr	live_rnd
	addq.w	#LV_RUN,d0
	add.w	d0,d0
	move.w	d0,live_figure_left
	move.w	#1024,d0
	bsr	live_rnd
	move.w	d0,live_toward
.short	moveq	#2,d0
	bsr	live_rnd
	add.w	d0,d0
	neg.w	d0
	addq.w	#1,d0
	move.w	d0,live_side
	if	LV_WILD
	tst.w	live_rest
	bgt.s	.same
	bsr	live_part
.same	subq.w	#1,live_rest
	else
.same
	endc
	subq.w	#1,live_figure_left
	neg.w	live_side
	move.w	live_figure,d0
	beq	.weave
	subq.w	#2,d0
	bmi	.dive
	beq	.both
	subq.w	#2,d0
	bmi	.corkscrew
	bne.s	.run
.breath	move.w	#700,d0
	bsr	live_around
	move.l	d0,d6
	move.w	#400,d0
	bsr	live_around
	bra	.point
.run
	if	LV_WILD
	subq.w	#1,d0
	bne	.parts
	endc
	btst	#0,live_figure_left+1		; hard from one side to another, two
	beq.s	.stays				; points each
	move.w	#150,d0
	bsr	live_around
	add.w	live_toward,d0
	addi.w	#512,d0
	andi.w	#1023,d0
	move.w	d0,live_toward
	move.w	#LV_SWERVE_MORE,d0
	bsr	live_rnd
	addi.w	#LV_SWERVE,d0
	move.w	live_toward,d1
	lea	(data+LV_SINE,d1.w*2),a0
	move.w	256*2(a0),d6
	muls.w	d0,d6
	muls.w	(a0),d0
	lsl.l	#2,d6
	swap	d6
	lsl.l	#2,d0
	swap	d0
	move.w	d0,d1
	add.w	d0,d0
	add.w	d1,d0
	asr.w	#2,d0
	movem.w	d0/d6,live_aim
.stays	movem.w	live_aim,d0/d6
	bra	.point
.weave	move.w	#1100,d0
	bsr	live_rnd
	add.w	#1700,d0
	muls.w	live_side,d0
	move.l	d0,d6
	move.w	#600,d0
	bsr	live_around
	bra	.point
.dive	move.w	#900,d0
	bsr	live_around
	move.l	d0,d6
	move.w	#700,d0
	bsr	live_rnd
	add.w	#1000,d0
	muls.w	live_side,d0
	bra	.point
.both	move.w	#1000,d0
	bsr	live_rnd
	add.w	#1400,d0
	muls.w	live_side,d0
	move.l	d0,d6
	move.w	#1500,d0
	bsr	live_around
	bra	.point
	if	LV_WILD
	; straight at a rock, round it on two sides, and on together
.parts	move.w	live_block+T_AT+2,d6
	move.w	live_block+T_AT+6,d0
	move.w	live_figure_left,d1
	cmpi.w	#6,d1
	bhs.s	.point
	cmpi.w	#2,d1
	blo	.breath
	bne.s	.round
	tst.w	live_room
	beq	.breath
.round	move.w	d6,d2
	add.w	live_away+4,d2
	swap	d2
	move.w	d0,d2
	add.w	live_away+6,d2
	move.l	d2,live_other_way
	st	live_apart
	add.w	live_away,d6
	add.w	live_away+2,d0
	bra.s	.point
	endc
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
	moveq	#LV_RING-1,d6
	and.w	d7,d6
	if	LV_WILD
	move.w	live_figure,d0
	subq.w	#4,d0
	bpl.s	.kind
	moveq	#0,d0
.kind	move.b	d0,(live_runs,d6.w)
	lea	live_way,a0
	bsr	.bends
	tst.b	live_apart			; the fighter's
	beq.s	.both_ways
	sf	live_apart
	move.l	live_other_way,d2
.both_ways
	lea	live_way+OTHERS,a0
	else
	cmpi.w	#5,live_figure
	seq	(live_runs,d6.w)
	lea	live_way,a0
	endc
	bsr	.bends
	; somebody swings to a side and back on the way there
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
	move.w	live_side,d2
	if	LV_WILD
	movem.l	d6-d7,-(sp)
	bsr	live_aside
	movem.l	(sp)+,d6-d7
	else
	move.l	d1,(a0)
	move.w	d2,4(a0)
	endc
.no_roll
	; what it would have met without the turn in the last interval that is known
	lsl.w	#4,d6
	lea	(live_traps,d6.w),a3
	clr.l	T_R(a3)				; T_SET too
	cmpi.l	#6,d7
	blt	.no_trap
	move.l	d7,d0
	subq.l	#LV_POINTS-1,d0
	muls.l	#LV_KNOT,d0
	addi.l	#LV_TRAP-LV_STRAIGHT,d0		; a multiple of LV_KNOT
	if	LV_WILD
	move.l	d0,d1				; not where the ships part
	addi.l	#LV_STRAIGHT+4*LV_KNOT,d1
	sub.l	live_block_at,d1
	cmpi.l	#8*LV_KNOT,d1
	bls	.no_trap
	endc
	move.l	d0,d6
	lea	live_way,a0
	bsr	live_knots
	WEIGH	W_WAY,0,d2
	muls.w	#LV_STRAIGHT,d2
	asr.l	#4,d2
	WEIGH	0,0,d0
	add.l	d0,d2
	WEIGH	W_WAY,2,d3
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
	bsr	live_place			; leaves the weights in a0/a1
	movem.l	d0-d1,live_bend
	sub.l	d2,d0
	sub.l	d3,d1
	movem.w	d0-d1,live_there
	muls.w	d0,d0
	muls.w	d1,d1
	add.l	d1,d0
	move.l	d0,d3
	bsr	live_root
	move.w	d7,d0
	subq.w	#LV_POINTS/2,d0
	andi.w	#LV_RING-1,d0
	if	LV_WILD
	cmpi.b	#1,(live_runs,d0.w)
	bne.s	.alone
	else
	tst.b	(live_runs,d0.w)
	beq.s	.alone
	endc
	cmpi.w	#64,d4
	bge.s	.skim
.alone	subi.l	#830,d4
	muls.w	#7,d4
	asr.l	#3,d4
	cmpi.l	#LV_TRAP_MOST,d4
	ble.s	.not_huge
	move.w	#LV_TRAP_MOST,d4
.not_huge
	cmpi.w	#260,d4
	ble.s	.no_trap
	move.w	d4,T_R(a3)
.no_trap
	rts
	; In a run it skims them: a big one outside of the bend, a smaller one inside
.skim	move.w	d4,-(sp)
	WEIGH	W_WAY,0,d2				; how it moves sideways in a step
	asr.l	#4,d2
	WEIGH	W_WAY,2,d3
	asr.l	#4,d3
	muls.w	d2,d2
	muls.w	d3,d3
	add.l	d2,d3
	addi.l	#LV_STEP*LV_STEP,d3
	bsr	live_root
	move.w	#LV_BIG_MORE,d0
	move.w	#LV_BIG,d2
	btst	#0,d7
	beq.s	.outside
	move.w	#LV_LESS_MORE,d0
	move.w	#LV_LESS,d2
.outside
	bsr	live_rnd
	add.w	d2,d0
	move.w	d0,T_R(a3)
	move.w	d0,d1
	lsr.w	#2,d1
	addi.w	#LV_NARROW_MORE,d1
	cmpi.w	#LV_NARROW,d1
	bhs.s	.wide
	move.w	#LV_NARROW,d1
.wide	add.w	d1,d0
	mulu.w	d4,d0
	divu.w	#LV_STEP,d0			; from the way to its middle
	btst	#0,d7				; live_there points from where it would
	bne.s	.inside				; have flown to the way
	neg.w	d0
.inside	move.w	(sp)+,d4
	move.w	live_there,d1
	muls.w	d0,d1
	divs.w	d4,d1
	ext.l	d1
	add.l	live_bend,d1
	muls.w	live_there+2,d0
	divs.w	d4,d0
	ext.l	d0
	add.l	live_bend+4,d0
	move.l	d1,T_AT(a3)
	move.l	d0,T_AT+4(a3)
	rts
; Point d2 as number d6 of the way a0, and in the one after it the point before
; with the bends cut.  Keeps d2/d6-d7.
.bends	bsr	.put
	move.w	d6,d0
	subq.w	#1,d0
	andi.w	#LV_RING-1,d0
	move.w	d6,d1
	subq.w	#2,d1
	andi.w	#LV_RING-1,d1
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
	movem.l	d2/d6,-(sp)
	move.w	d3,d2
	swap	d2
	move.w	d4,d2
	move.w	d0,d6
	lea	live_soft-live_way(a0),a0
	bsr.s	.put
	movem.l	(sp)+,d2/d6
	rts
.put	move.l	d2,(a0,d6.w*4)			; the first ones again at the end
	cmpi.w	#LV_POINTS-1,d6
	bhs.s	.once
	move.l	d2,LV_RING*4(a0,d6.w*4)
.once	rts

	if	LV_WILD
; The next points lead to a rock in the way, which the ships pass on different sides
live_part
	move.w	#6,live_figure
	move.w	#8,live_figure_left
	moveq	#LV_SPLIT_MORE,d0
	bsr	live_rnd
	addi.w	#8+LV_SPLIT,d0
	move.w	d0,live_rest
	moveq	#4,d0				; who will see it: 0 a camera that stands or
	bsr	live_rnd			; a pilot, 1 the one that goes with the
	subq.w	#1,d0				; fighter, 2 with the X-wing
	bpl.s	.sees
	moveq	#0,d0
.sees	move.w	d0,live_room
	move.w	#LV_SPLIT_R_MORE,d0
	move.w	#LV_SPLIT_R,d3
	move.l	#LV_KNOT*2,d4
	tst.w	live_room
	beq.s	.close
	move.w	#LV_SPLIT_R2M,d0
	move.w	#LV_SPLIT_R2,d3
	addq.l	#LV_TRAP,d4
.close	bsr	live_rnd
	add.w	d3,d0
	lea	live_block,a3
	move.w	d0,T_R(a3)
	; Halfway between the points in which they are apart, the third to the fifth or sixth
	move.l	live_last,d0
	muls.l	#LV_KNOT,d0
	add.l	d4,d0
	move.l	d0,live_block_at
	muls.l	#LV_STEP,d0
	move.l	d0,T_AT+8(a3)
	clr.w	T_SET(a3)
	moveq	#2,d0
	bsr	live_rnd
	moveq	#9,d1
	lsl.w	d1,d0
	move.w	d0,d6				; the X-wing's side
	lea	live_away,a2
	moveq	#2,d7				; whose camera needs room
.ship	move.w	T_R(a3),d3
	cmp.w	live_room,d7
	beq.s	.room
	mulu.w	#LV_SPLIT_NEAR,d3
	lsr.l	#4,d3
	addi.w	#LV_NEAR_BY,d3
	bra.s	.far
.room	mulu.w	#LV_SPLIT_FAR,d3
	lsr.l	#4,d3
	addi.w	#LV_FAR_BY,d3
.far	moveq	#40,d0
	bsr	live_around
	add.w	d6,d0
	andi.w	#1023,d0
	lea	(data+LV_SINE,d0.w*2),a0
	move.w	256*2(a0),d0
	muls.w	d3,d0
	Q14	d0
	move.w	d0,(a2)+
	muls.w	(a0),d3
	Q14	d3
	move.w	d3,(a2)+
	addi.w	#512,d6
	subq.w	#1,d7
	bne.s	.ship
	move.w	#400,d0
	bsr	live_around
	move.l	d0,T_AT(a3)
	move.w	#300,d0
	bsr	live_around
	move.l	d0,T_AT+4(a3)
	rts

; NZ if step d0 is just before the ships part, or as near to it as no cut comes in
; between; uses d1
live_parting
	move.l	live_block_at,d1
	sub.l	d0,d1
	ble.s	.no
	cmpi.l	#4*LV_KNOT+LV_TRAP,d1
	bgt.s	.no
	moveq	#1,d1
	rts
.no	moveq	#0,d1
	rts
	endc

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
	if	LV_WILD
	tst.w	d7
	beq.s	.its_way
	lea	OTHERS(a0),a0
.its_way
	endc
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
	WEIGH	W_BEND,0,d2
	WEIGH	W_BEND,2,d3
	movem.l	d2-d3,live_bend
	WEIGH	W_WAY,0,d0
	WEIGH	W_WAY,2,d1
	move.l	#16*LV_STEP,d2
	bsr	live_unit
	movem.w	d0-d2,12+12(a2)
	move.l	live_bend+4,d3			; it banks into its turns
	cmpi.l	#-573,d3
	bge.s	.not_down
	move.l	#-573,d3
.not_down
	addi.l	#LV_LIFT,d3
	tst.w	d7
	beq.s	.x_wing
	addi.l	#LV_LIFT_TIE-LV_LIFT,d3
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

	include	"live_seen.s"

; NZ if any of the ball at (a0) in the view with radius d0 is in the picture;
; live_ball: were it at distance d1, and d2 more around it.  Uses d0-d5/a1
live_visible
	move.l	8(a0),d1
	move.l	d1,d2
	add.l	d0,d2
	ble.s	live_unseen
	cmpi.l	#LV_FAR,d1
	bge.s	live_unseen
	ifd	LV_WINDOWS
	move.l	live_shot,a1
	tst.w	S_PILOT(a1)			; or could be, if he turns
	bne.s	live_may_be
	endc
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
live_may_be
	moveq	#1,d0
	rts
live_unseen
	moveq	#0,d0
	rts

; NZ if step d0 is in a run between big rocks; uses d1
live_run_at
	divul.l	#LV_KNOT,d1:d0
	addq.w	#LV_POINTS/2-1,d0
	andi.w	#LV_RING-1,d0
	tst.b	(live_runs,d0.w)
	rts

; NZ if the larger rocks, a4 is one, are needed for a run (the largest: or where
; the ships part); uses d0-d1
live_busy
	move.l	live_now,d0
	add.l	live_lead,d0
	bsr.s	live_run_at
	if	LV_WILD
	bsr.s	.needs
	bne.s	.yes
	move.w	live_last+2,d0
	andi.w	#LV_RING-1,d0
.needs	move.b	(live_runs,d0.w),d1
	beq.s	.yes
	tst.w	RK_KIND(a4)
	beq.s	.large
	subq.b	#2,d1				; 1 or 2
	rts
.large	tst.b	d1
	else
	bne.s	.yes
	move.w	live_last+2,d0
	andi.w	#LV_RING-1,d0
	tst.b	(live_runs,d0.w)
	endc
.yes	rts

; d0 = a kind of shot that is not d6, to begin at step d7: in a run one that is
; made for it, and where the ships part one for which they keep far enough away
; from the rock.  Uses d1-d3/a0
live_other
	ANOTHER	.new
.new	move.w	d0,d2
	move.l	d7,d0
	bsr	live_run_at
	if	LV_WILD
	move.b	(live_runs,d0.w),d1
	ext.w	d1
	move.w	d1,live_fit
	move.l	d7,d0
	bsr	live_parting
	beq.s	.fits
	move.w	live_room,d1
	moveq	#2,d0
	lsl.w	d1,d0
	move.w	d0,live_fit
.fits	moveq	#LV_SHOT_COUNT-1,d3
	tst.w	live_fit
	endc
	beq.s	.good
.test	cmp.w	d6,d2
	beq.s	.other
	move.w	d2,d0
	mulu.w	#S_SIZE,d0
	lea	data+LV_SHOTS,a0
	if	LV_WILD
	move.w	S_RUN(a0,d0.l),d0
	and.w	live_fit,d0
	else
	tst.w	S_RUN(a0,d0.l)
	endc
	bne.s	.good
.other	subq.w	#1,d2
	bpl.s	.next
	moveq	#LV_SHOT_COUNT-1,d2
.next
	if	LV_WILD
	dbra	d3,.test
	move.w	d6,d2				; there is no other
	else
	bra.s	.test
	endc
.good	move.w	d2,d0
	rts

; Another shot
live_cut
	move.w	live_kind,d6
	bmi.s	.first
	if	SPARES
	move.w	live_next,d0
	else
	move.l	live_now,d7
	bsr	live_other
	endc
	bra.s	.chosen
.first	move.w	#LV_SHOT_COUNT,d0
	bsr	live_rnd
.chosen	move.w	d0,live_kind
	mulu.w	#S_SIZE,d0
	lea	data+LV_SHOTS,a2
	add.l	d0,a2
	move.l	a2,live_shot
	ifd	LV_WINDOWS
	move.l	a2,live_sees
	endc
	move.w	S_LENGTH+2(a2),d0
	bsr	live_rnd
	add.w	S_LENGTH(a2),d0
	add.l	live_now,d0
	move.l	d0,live_cut_at
	move.l	live_now,d0
	bsr	live_run_at
	if	LV_WILD
	move.b	(live_runs,d0.w),d7
	else
	bne.s	.cut_set
	endc
	moveq	#2,d6				; a run begins with a cut
.knot	move.l	d6,d0
	muls.w	#LV_KNOT,d0
	add.l	live_now,d0
	bsr	live_run_at
	beq.s	.no_run
	if	LV_WILD
	cmp.b	(live_runs,d0.w),d7
	beq.s	.no_run
	endc
	move.l	live_now,d0
	divul.l	#LV_KNOT,d1:d0
	add.l	d6,d0
	mulu.l	#LV_KNOT,d0
	cmp.l	live_cut_at,d0
	bge.s	.cut_set
	move.l	d0,live_cut_at
	bra.s	.cut_set
.no_run	addq.w	#1,d6
	if	LV_WILD
	cmpi.w	#11,d6
	else
	cmpi.w	#9,d6
	endc
	bne.s	.knot
.cut_set
	if	LV_WILD
	move.l	live_now,d0
	bsr	live_parting
	sne	live_apart
	beq.s	.together
	moveq	#LV_KNOT,d0			; till they are together again
	bsr	live_rnd
	addi.l	#4*LV_KNOT+LV_TRAP,d0
	add.l	live_block_at,d0
	tst.w	S_ANCHOR(a2)
	bpl.s	.till
	moveq	#20,d1
	add.l	d1,d0
.till	move.l	d0,live_cut_at
.together
	endc
	if	SPARES				; drawn a cut early: its sky gets
	move.w	live_kind,d6			; painted meanwhile
	move.l	live_cut_at,d7
	bsr	live_other
	move.w	d0,live_next
	endc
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
	if	LV_WILD
	tst.b	live_apart
	beq.s	.waits
	move.l	live_block_at,d6
	moveq	#LV_SPLIT_SEES,d0
	add.l	d0,d6
.waits	move.l	d6,live_passes
	endc
	move.l	d6,d0
	lea	live_way,a0
	bsr	live_place
	add.l	live_offset,d0
	add.l	live_offset+4,d1
	muls.l	#LV_STEP,d6
	add.l	live_offset+8,d6
	movem.l	d0-d1/d6,live_stand
.moves	lea	live_traps+T_SET,a0		; all rocks are new
	moveq	#LV_RING-1,d0
.again	clr.w	(a0)
	lea	T_SIZE(a0),a0
	dbra	d0,.again
	; its set of meshes, and room for rocks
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
	move.l	#33000,d7
	divu.w	d1,d7
	andi.l	#$ffff,d7
	sub.l	live_now,d7
	add.l	live_seat,d7
	move.l	live_offset+8,d1
	divs.w	#LV_STEP,d1
	ext.l	d1
	add.l	d1,d7
.lead	move.l	d7,live_lead
	if	LV_WILD
	clr.w	live_block+T_SET
	tst.b	live_apart
	beq.s	.no_bar
	sf	live_apart
	bsr	live_bar
	move.l	live_lead,d7
.no_bar
	endc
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
	cmpi.w	#2,RK_KIND(a4)
	beq.s	.any
	bsr	live_busy
	bne.s	.filled
.any	movem.w	d6-d7,-(sp)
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
	sf	live_trap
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
	if	LV_WILD
	add.w	live_r,d0			; so far off is its surface
	endc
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

; Is live_at free for rock a4 with radius live_r, off the ships' way (as a
; live_trap is) and, unless live_anywhere, out of sight?  NZ if so, and it is there.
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
	lsr.l	#4,d7
	add.l	d6,d7
	addi.l	#200,d7				; nearer it would be cut open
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
	bra	.clear
.passes	move.l	d7,d0
	sub.l	live_c+8,d0
	lsl.l	#4,d0
	divs.w	d1,d0				; 16ths of a step until it is that near
	tst.w	d1
	bpl.s	.leaves
	tst.w	d0
	ble	.no
.leaves	tst.w	d0
	ble	.clear
	cmpi.w	#2560,d0
	bge	.clear
	move.w	d0,-(sp)			; the camera will have gone sideways too
	lsr.w	#4,d0
	andi.l	#$ffff,d0
	add.l	live_seat,d0
	move.l	live_last,d1
	subq.l	#LV_POINTS-1,d1
	muls.l	#LV_KNOT,d1
	cmp.l	d1,d0
	ble.s	.known
	move.l	d1,d0
.known	bsr	live_path
	move.l	d0,d3
	sub.l	live_here,d3
	move.l	d1,d4
	sub.l	live_here+4,d4
	move.w	(sp)+,d0
	lea	S_VIEW(a2),a0
	lea	live_there,a1
	lea	live_c,a3
	moveq	#2-1,d2
.sideways
	move.w	S_FLOW-S_VIEW(a0),d1
	addq.l	#2,a0
	muls.w	d0,d1
	asr.l	#4,d1
	add.l	(a3)+,d1
	move.l	d1,(a1)+
	dbra	d2,.sideways
	lea	S_VIEW(a2),a0
	lea	live_there,a1
	moveq	#2-1,d2
.turned	move.w	(a0),d1
	muls.w	d3,d1
	move.w	2(a0),d5
	muls.w	d4,d5
	add.l	d5,d1
	moveq	#14,d5
	asr.l	d5,d1
	sub.l	d1,(a1)+
	addq.l	#6,a0
	dbra	d2,.turned
	lea	live_there,a0
	move.l	d6,d0
	move.l	d7,d1
	move.l	#150,d2
	bsr	live_ball
	if	LV_WILD
	beq.s	.clear
	cmpi.b	#1,live_trap			; from the seats, that of the rock between
	bne	.no				; the ships is: they turn away from it
	ifd	LV_WINDOWS
	tst.w	S_PILOT(a2)
	beq	.no
	else
	bra	.no
	endc
	else
	bne	.no
	endc
.clear	tst.b	live_trap
	bne	.off_way
	move.l	live_now,d1			; when the ships are there
	muls.l	#LV_STEP,d1
	move.l	live_at+8,d0
	sub.l	d1,d0
	divs.w	#LV_STEP,d0
	ext.l	d0
	add.l	live_now,d0
	move.l	live_last,d2
	subq.l	#LV_POINTS-1,d2
	muls.l	#LV_KNOT,d2
	cmp.l	d2,d0
	bge	.no
	move.l	live_now,d2
	subi.l	#LV_PASSED,d2
	cmp.l	d2,d0
	ble.s	.off_way
	move.l	d6,d3
	lsr.l	#3,d3
	add.l	d6,d3
	addi.l	#800,d3
	lea	live_way,a0
	if	LV_WILD
	move.l	d0,d2				; both ways where they part, and that
	sub.l	live_block_at,d2		; is steep
	ABSL	d2
	cmpi.l	#5*LV_KNOT,d2
	bge.s	.one_way
	move.l	d6,d2
	lsr.l	#3,d2
	add.l	d2,d3
	addi.l	#600,d3
	move.l	d0,-(sp)
	lea	OTHERS(a0),a0
	bsr	.beside
	movem.l	(sp)+,d0			; keeps the flags
	blo	.no
	lea	live_way,a0
.one_way
	endc
	bsr	.beside
	blo	.no
.off_way
	if	LV_WILD
	tst.b	live_trap
	bne.s	.free
	moveq	#0,d4				; there will be the one between the ships
	move.w	live_block+T_R,d4
	add.l	d6,d4
	move.l	live_at,d0
	sub.l	live_block+T_AT,d0
	ABSL	d0
	cmp.l	d4,d0
	bge.s	.free
	move.l	live_at+4,d0
	sub.l	live_block+T_AT+4,d0
	ABSL	d0
	cmp.l	d4,d0
	bge.s	.free
	move.l	live_at+8,d0
	sub.l	live_block+T_AT+8,d0
	ABSL	d0
	cmp.l	d4,d0
	blt	.no
.free
	endc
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
	ifd	LV_WINDOWS
	move.l	live_shot,a1
	tst.w	S_PILOT(a1)
	beq.s	.its_view
	movem.w	(a0),d0-d6/a0-a1		; he turns: the world's
	movem.w	d0-d6/a0-a1,(a3)
	bra.s	.its_axes
.its_view
	endc
	bsr	live_turn
.its_axes
	move.l	a2,a0
	lea	RK_SUN(a4),a3
	bsr	live_sunlight
	moveq	#1,d0
	rts
.no	moveq	#0,d0
	rts
; LO if live_at is nearer than d3 to the way a0 at step d0; uses d0-d1/d5/a0-a1
.beside	bsr	live_place
	sub.l	live_at,d0
	ABSL	d0
	cmp.l	d3,d0
	bge.s	.is_off
	sub.l	live_at+4,d1
	ABSL	d1
	cmp.l	d3,d1
	bge.s	.is_off
	mulu.w	d0,d0
	mulu.w	d1,d1
	add.l	d1,d0
	move.w	d3,d1
	mulu.w	d1,d1
	cmp.l	d1,d0
	rts
.is_off	cmp.w	d0,d0				; HS
	rts

	if	LV_WILD
; Put the rock between the ships' ways in its place if there is room
live_bar
	move.l	a4,-(sp)
	lea	live_rocks,a4
	move.w	live_count,d3
	subq.w	#1,d3
.rock	tst.w	RK_LIFE(a4)
	bne.s	.next
	tst.w	RK_KIND(a4)
	beq.s	.free
.next	lea	RK_SIZE(a4),a4
	dbra	d3,.rock
	bra.s	.out
.free	lea	live_block,a0
	movem.l	T_AT(a0),d0-d2
	movem.l	d0-d2,live_at
	move.w	T_R(a0),live_r
	move.b	#1,live_trap
	bsr	live_settle
	move.w	d0,live_block+T_SET
.out	move.l	(sp)+,a4
	rts
	endc

; Put a rock where the X-wing would fly at step d0 without its next turn, or
; further out
live_spring
	subq.l	#LV_TRAP,d0
	divu.l	#LV_KNOT,d0
	move.l	d0,d1
	mulu.l	#LV_KNOT,d1
	addq.l	#LV_TRAP,d1			; when the X-wing will be there
	addq.l	#LV_POINTS-1,d0
	andi.w	#LV_RING-1,d0
	lsl.w	#4,d0
	lea	(live_traps,d0.w),a0
	tst.w	T_R(a0)
	beq	.none
	tst.w	T_SET(a0)
	bne	.none
	move.l	a0,live_trap_at
	move.l	d1,-(sp)
	lea	live_c,a3
	bsr	live_seen
	move.l	(sp)+,d1
	tst.l	d0
	beq	.none				; not yet
	move.l	d1,d0
	lea	live_way,a0
	bsr	live_place
	movem.l	d0-d1,live_skim
	st	live_trap
	move.w	#LV_TRIES-1,live_tries
	move.l	a4,-(sp)
.try	move.l	live_trap_at,a0
	move.w	T_R(a0),d2
	lea	live_rocks,a4
	move.w	live_count,d3
	subq.w	#1,d3
.rock	tst.w	RK_LIFE(a4)
	bne.s	.next
	move.w	RK_KIND(a4),d0
	subq.w	#1,d0
	beq.s	.free
	bpl.s	.next
	cmpi.w	#700,d2
	bgt.s	.free
.next	lea	RK_SIZE(a4),a4
	dbra	d3,.rock
	bra.s	.out
.free	move.w	d2,live_r
	movem.l	T_AT(a0),d0-d2
	movem.l	d0-d2,live_at
	bsr	live_settle
	move.l	live_trap_at,a0
	tst.l	d0
	bne.s	.there
	move.l	T_AT(a0),d0
	sub.l	live_skim,d0
	asr.l	#3,d0
	add.l	d0,T_AT(a0)
	move.l	T_AT+4(a0),d0
	sub.l	live_skim+4,d0
	asr.l	#3,d0
	add.l	d0,T_AT+4(a0)
	subq.w	#1,live_tries
	bpl.s	.try
	bra.s	.out
.there	move.w	#1,T_SET(a0)
.out	move.l	(sp)+,a4
.none	rts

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
	if	LV_WILD
	tst.b	RK_SHOWN(a4)
	bne.s	.known_one
	move.l	#LV_AFAR,d0			; does it come from far away?
	ifd	LV_WINDOWS
	move.l	live_shot,a0
	tst.w	S_PILOT(a0)
	beq.s	.no_seat
	subi.l	#LV_SKY,d0
.no_seat
	endc
	cmp.l	RK_C+8(a4),d0
	slt	RK_GROWS(a4)
.known_one
	endc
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
	bne	.done
	move.l	live_shot,a0
	tst.w	S_ANCHOR(a0)
	bmi.s	.done
	sf	live_anywhere
	move.l	live_now,d0
	add.l	live_lead,d0
	bsr	live_spring
	if	LV_WILD
	tst.w	live_block+T_SET
	bne.s	.no_bar
	move.l	live_block_at,d0
	sub.l	live_now,d0
	ble.s	.no_bar
	cmp.l	live_lead,d0
	bgt.s	.no_bar
	bsr	live_bar
.no_bar
	endc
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
	cmpi.w	#2,RK_KIND(a4)
	beq.s	.any
	bsr	live_busy
	bne.s	.has_one
.any	move.w	d7,-(sp)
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
.fire
	if	LV_WILD
	tst.b	live_second			; not if the rock is between them
	bne.s	.goes_off
	move.l	live_block_at,d0
	move.l	live_now,d1
	sub.l	d0,d1
	cmpi.l	#-2*LV_KNOT,d1
	ble.s	.goes_off
	sub.l	live_tail,d0
	cmpi.l	#-2*LV_KNOT,d0
	ble.s	.goes_off
	rts
.goes_off
	endc
	lea	live_body,a2
	bsr	live_fighter
	tst.b	live_second
	bne.s	.aimed
	ifd	SOUND
	st	sound_fired
	endc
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
	if	LV_WILD				; the X-wing swings out of their way, but not
	move.l	live_now,d1			; each time: somebody sits in there
	lea	live_rolls,a0
	move.l	(a0),d0
	addi.l	#LV_ROLL+3*LV_KNOT,d0
	cmp.l	live_now,d0
	bge.s	.swings
	moveq	#1,d2
	bsr	live_aside
	lea	live_body,a2			; the fighter again
	bsr	live_fighter
.swings
	endc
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
	include	"live_matrix.s"

live_picture
	movem.l	a4-a6,-(sp)
	move.w	live_slot,d0
	bsr	frame_record
	move.l	live_shot,a0
	move.l	S_PLATE(a0),F_BACKDROP(a6)
	ifd	LV_WINDOWS
	move.l	S_WINDOW(a0),L_WINDOW(a6)
	move.w	S_PILOT(a0),d7
	beq.s	.stands
	bsr	live_turned
	move.l	live_shot,a0
.stands
	endc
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
.ship
	ifd	LV_WINDOWS
	move.l	live_shot,a0
	move.w	S_PILOT(a0),d0
	subq.w	#1,d0
	cmp.w	d0,d7
	bne.s	.seen
	addq.l	#2,a4				; its cockpit is in the backdrop
	bra	.ship_lit
.seen
	endc
	move.l	live_now,d0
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
	ifd	LV_WINDOWS
	tst.w	C_CLUSTERS(a5,d7.w*2)
	bne.s	.has_light
	addq.l	#2,a4				; there is no such ship in this set
	bra	.ship_lit
.has_light
	endc
	; Light: one ship's per picture, the other's is the last picture's still,
	; but for a new shot's first one
	move.w	live_slot,d0
	subq.w	#1,d0
	andi.w	#RECORDS-1,d0
	move.l	(live_lit,d0.w*4),d1
	cmp.l	live_began,d1
	bne.s	.light
	move.w	d0,d1
	add.w	d7,d1
	btst	#0,d1
	beq.s	.light
	mulu.w	#L_SIZE,d0
	add.l	#live_records+L_LEVEL,d0
	move.l	d0,a1
	lea	L_LEVEL(a6),a0
	move.w	(a4)+,d1
	add.w	d1,a0
	add.w	d1,a1
	sub.w	(a4),d1				; the next object's first triangle
	not.w	d1
	lsr.w	#5,d1				; what is too much is written over
.lit	rept	8
	move.l	(a1)+,(a0)+
	endr
	dbra	d1,.lit
	bra.s	.ship_lit
.light	lea	live_body+12,a0			; light per group of like faces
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
.ship_lit
	addq.w	#1,d7
	cmpi.w	#2,d7
	bne	.ship
	move.w	live_slot,d0
	move.l	live_began,(live_lit,d0.w*4)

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
	ifd	LV_WINDOWS
	clr.l	F_BEHIND(a6)
	move.l	live_shot,a0
	tst.w	S_PILOT(a0)
	beq.s	.no_sky
	st	1(a1)				; planet, ring and moon: directions
	lea	live_view+12,a0
	bsr	.tilted
	lea	live_view,a0
	bsr	.tilted_x
	lea	live_view+6,a0
	bsr	.tilted
	bsr	live_stars
.no_sky
	endc
	bsr	live_dust
	ifd	SOUND
	bsr	live_sound
	endc
	ifd	LV_WINDOWS
	move.l	live_shot,live_sees
	endc
	movem.l	(sp)+,a4-a6
	rts
	ifd	LV_WINDOWS
; A row of the view (a0) for a mesh with 32768 for 1 around the camera
.tilted	clr.l	(a2)+
	bsr	.tilts
	bsr	.tilts
.tilts
	move.w	(a0)+,d0
	ext.l	d0
	add.l	d0,d0
	move.l	d0,(a2)+
	rts
.tilted_x	clr.l	(a2)+				; the third one first
	addq.l	#4,a0
	bsr	.tilts
	subq.l	#6,a0
	bsr	.tilts
	bra	.tilts
	endc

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
	ifd	LV_WINDOWS
; Is it there where a pilot looks now?  live_c, and d1 = how far in terms of the
; other shots: the sky is nearer.  EQ: no
.where	move.l	a1,-(sp)
	lea	RK_AT(a5),a0
	lea	live_c,a3
	bsr	live_seen
	beq.s	.not_there
	moveq	#0,d0
	move.w	RK_R(a5),d0
	lea	live_c,a0
	move.l	8(a0),d1
	move.l	d1,d2
	add.l	d0,d2
	ble.s	.behind
	cmpi.l	#LV_FAR-LV_SKY,d1
	bge.s	.behind
	moveq	#0,d2
	tst.l	d1
	bgt.s	.ahead
	moveq	#1,d1
.ahead	bsr	live_ball
	beq.s	.not_there
	move.l	live_c+8,d1
	addi.l	#LV_SKY,d1
	moveq	#1,d0
.not_there
	movem.l	(sp)+,a1			; keeps the flags
	rts
.behind	moveq	#0,d0
	bra.s	.not_there
	endc
.shown
	ifd	LV_WINDOWS
	move.l	live_shot,a0
	tst.w	S_PILOT(a0)
	beq.s	.is_there
	bsr.s	.where
	beq.s	.hidden
.is_there
	endc
	st	(a1)
	move.w	RK_FACTOR(a5),d7
	if	LV_WILD
	tst.b	RK_GROWS(a5)
	beq.s	.grown
	endc
	cmpi.l	#LV_GROWN,d1
	ble.s	.grown
	move.l	#LV_FAR,d0			; it grows out of the dark
	sub.l	d1,d0
	swap	d0
	clr.w	d0
	lsr.l	#2,d0
	divu.w	#LV_FAR-LV_GROWN,d0
	if	LV_WILD				; g * g * (3 - 2 * g): slowly at first
	move.w	d0,d2
	mulu.w	d2,d2
	Q14	d2
	move.w	#3*16384,d1
	sub.w	d0,d1
	sub.w	d0,d1
	move.w	d2,d0
	else					; g * (2 - g)
	move.w	#32768,d1
	sub.w	d0,d1
	endc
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
	ifd	LV_WINDOWS
	lea	RK_C(a5),a1
	lea	live_axes,a0
	move.l	live_shot,a3
	tst.w	S_PILOT(a3)
	beq.s	.in_view
	lea	live_body,a3			; these axes are the world's
	bsr	live_turn
	lea	live_body,a0
	lea	live_c,a1
.in_view
	move.l	8(a1),(a2)+
	TIMES	4
	TIMES	10
	TIMES	16
	move.l	(a1),(a2)+
	TIMES	12
	TIMES	0
	TIMES	6
	move.l	4(a1),(a2)+
	else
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
	endc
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
	ifd	LV_WINDOWS
; The pilot of ship d7 - 1 looks where it flies, and tilts with it: live_view,
; which live_sees points to until the picture is made.  Uses d0-d7/a0-a3
live_turned
	subq.w	#1,d7
	beq.s	.x_wing
	move.w	live_tail_fine,live_fine
.x_wing	move.l	live_seat,d0
	lea	live_body,a2
	bsr	live_ship
	clr.w	live_fine
	lea	live_body+12,a1
	lea	live_view,a2
	move.l	#live_view-S_VIEW,live_sees
	move.l	live_shot,a0
	move.w	S_WIDE(a0),d1
	bsr.s	.across				; right and down
	move.w	S_HIGH(a0),d1
	bsr.s	.across
	move.l	(a1)+,(a2)+
	move.w	(a1)+,(a2)+
	clr.l	(a2)+				; and so the dust comes
	move.w	#-LV_STEP,(a2)
	rts
.across	moveq	#3-1,d2
.part	move.w	(a1)+,d0
	muls.w	d1,d0
	Q14	d0
	neg.w	d0
	move.w	d0,(a2)+
	dbra	d2,.part
	rts

; The stars that a pilot sees now, in groups: those of one far from where he
; looks are passed over at once.  Uses d0-d7/a0-a5
live_stars
	move.l	live_shot,a5
	move.l	S_GLASS(a5),a4
	add.l	#data,a4
	move.l	a6,d0
	sub.l	#data,d0
	add.l	#L_BEHIND,d0
	move.l	d0,F_BEHIND(a6)
	lea	L_BEHIND+2(a6),a2
	lea	data+LV_STARS,a0
	lea	live_view,a3
	moveq	#LV_STAR_GROUPS-1,d7
.group	movem.w	(a0)+,d0-d2
	lea	12(a3),a1
	ROW	d3,d4
	Q14	d3
	move.w	(a0)+,d4
	move.w	(a0)+,d6			; so many - 1
	cmp.w	d4,d3
	blt	.far_off
.star	movem.w	(a0)+,d0-d2
	lea	12(a3),a1
	ROW	d3,d4
	Q14	d3
	cmpi.w	#8192,d3
	blt.s	.next
	lea	6(a3),a1
	ROW	d4,d5
	Q14	d4
	muls.w	#1000,d4
	move.w	d3,d5
	mulu.w	#HEIGHT/2,d5
	add.l	d5,d4
	bmi.s	.next
	divu.w	d3,d4				; its row
	cmpi.w	#HEIGHT,d4
	bhs.s	.next
	muls.w	(a3),d0
	muls.w	2(a3),d1
	add.l	d1,d0
	muls.w	4(a3),d2
	add.l	d2,d0
	Q14	d0
	muls.w	#LV_ACROSS,d0
	move.w	d3,d5
	mulu.w	#WIDTH/2,d5
	add.l	d5,d0
	bmi.s	.next
	divu.w	d3,d0				; and column
	cmpi.w	#WIDTH,d0
	bhs.s	.next
	moveq	#0,d5
	move.w	d4,d5
	mulu.w	#WIDTH,d5
	add.w	d0,d5
	bftst	(a4){d5:1}
	beq.s	.next				; behind the frame
	move.w	d5,(a2)+
	move.w	(a0),(a2)+
.next	addq.l	#2,a0
	dbra	d6,.star
	dbra	d7,.group
	bra.s	.count
.far_off
	lea	8(a0,d6.w*8),a0
	dbra	d7,.group
.count	lea	L_BEHIND+2(a6),a1
	move.l	a2,d0
	sub.l	a1,d0
	lsr.l	#2,d0
	move.w	d0,-(a1)
	rts
	endc

live_dust
	lea	L_FRONT+2(a6),a2
	lea	data+LV_MOTES_AT,a3
	ifd	LV_WINDOWS
	move.l	live_sees,a5
	else
	move.l	live_shot,a5
	endc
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
	ifd	LV_WINDOWS
	move.l	live_shot,a5
	move.l	S_GLASS(a5),d0			; not on the cockpit
	beq.s	.all_glass
	lea	data,a1
	add.l	d0,a1
	lea	L_FRONT+2(a6),a0
	move.l	a0,a3
	moveq	#0,d1
	bra.s	.look_next
.look	move.l	(a0)+,d0			; place, colour
	swap	d0
	move.w	d0,d1
	swap	d0
	bftst	(a1){d1:1}
	beq.s	.look_next
	move.l	d0,(a3)+
.look_next
	cmpa.l	a0,a2
	bne.s	.look
	move.l	a3,a2
.all_glass
	endc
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
live_lit	ds.l	RECORDS			; and of the ones the records are from
live_shot	ds.l	1			; it in LV_SHOTS
	ifd	LV_WINDOWS
live_sees	ds.l	1			; the same, or one with S_VIEW and S_FLOW of a
live_view	ds.w	9+3			; pilot, who turns: these
	endc
live_cast	ds.l	1			; its meshes in LV_CASTS
live_lag	ds.l	1			; the fighter is behind, parts: mean
live_gap	ds.l	1			; now
live_tail	ds.l	1			; so it is at this step
live_seat	ds.l	1			; and the camera at this one
live_lead	ds.l	1			; steps a trap is set ahead
live_fire_at	ds.l	1
	if	LV_WILD
live_block_at	ds.l	1			; when the ships pass the rock between them
live_passes	ds.l	1			; when the X-wing passes a camera that stands
live_block	ds.b	T_SIZE			; that rock, as a trap
live_other_way	ds.l	1			; the fighter's control point, if live_apart
live_away	ds.w	2*2			; the ships' ones, from the rock: x, y
live_room	ds.w	1			; whose camera has room between ship and rock
live_rest	ds.w	1			; control points till a rock is in the way again
live_fit	ds.w	1			; what S_RUN has to have
live_apart	ds.b	1
	even
	endc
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
live_skim	ds.l	2			; where the way passes a trap
live_trap_at	ds.l	1
live_aim	ds.w	2			; a run's side now: y, x
live_toward	ds.w	1			; its direction
live_tries	ds.w	1
live_runs	ds.b	LV_RING			; control points of a run
live_trap	ds.b	1			; it is one
	even
live_way	ds.l	LV_RING+LV_POINTS-1			; control points x.w, y.w
live_soft	ds.l	LV_RING+LV_POINTS-1
	if	LV_WILD
		ds.b	OTHERS			; and the fighter's two
	endc
live_traps	ds.b	LV_RING*T_SIZE
live_bolts	ds.b	LV_BOLTS*B_SIZE
live_rocks	ds.b	LV_ROCKS*RK_SIZE
	cnop	0,4
live_shown	ds.b	(OBJECTS+3)/4*4
live_matrices	ds.l	OBJECTS*12
live_records	ds.b	RECORDS*L_SIZE
	text
