; -----------------------------------------------------------------------------
; Frostline, the endless battle on the ice, included by scene.s.
; tools/frost_model.py is the same in Python, line by line and to the last bit; it
; has the explanations.  (OPTIMIZATION.md 1.6)
;
; Lengths are centimetres from the first rig's place, which walks; a step is
; STEP_TIME, directions have 14 bits behind the point.  Routines keep a4-a6 and
; otherwise what they say.
; -----------------------------------------------------------------------------

; Shots in LV_SHOTS
S_VIEW		equ	0			; 9 words: right, down, ahead with the lens
S_HALF		equ	18			; how flakes pass in half a step
S_EYE		equ	24
S_JITTER	equ	30
S_LENGTH	equ	36
S_FINER		equ	40			; the rig that has the finer meshes
S_PLATE		equ	42			; the backdrop, offset in data
S_SIZE		equ	46
; A glider
G_ARC		equ	0			; control points left on its way around
G_STAGE		equ	2			; or the next one of its run, 0-6
G_AZIMUTH	equ	4
G_SIDE		equ	6
G_KIND		equ	8
G_OFFSET	equ	10
G_CROSS		equ	12			; control point above its target
G_BAND		equ	16			; heights far out and on the way in
G_NEAR		equ	18
G_TARGET	equ	20			; the rig it is after
G_WAY		equ	22			; control points x, y, z, the first three
G_SIZE		equ	G_WAY+19*6		; again at the end
; A bolt
B_LEFT		equ	0			; steps, 0: none
B_HITS		equ	2
B_AXES		equ	4
B_WAY		equ	22
B_AT		equ	28
B_SIZE		equ	40
; A spark
P_AGE		equ	0			; <0: none
P_KIND		equ	2			; 0 fire, 1 snow
P_WAY		equ	4
P_AT		equ	10
P_SIZE		equ	22
PART_SIZE	equ	24			; of a rig: place, axes
; A picture's record: as in a film, and what it points to
RECORDS		equ	8			; five are in use at a time
MOTE_DOTS	equ	6			; most per streak
L_CELLS		equ	F_SIZE
L_FRONT		equ	L_CELLS+CELL_BYTES
L_LEVEL		equ	L_FRONT+4+(LV_MOTES*MOTE_DOTS+LV_SPARKS*2)*4
L_SIZE		equ	L_LEVEL+(TRIANGLES+7)/4*4

	ifnd	LIVE_LATE			; for tests: 4095 is just before the
LIVE_LATE	equ	0			; control points' low word wraps, 17.5 hours
	endc

	include	"live_macros.s"

WEIGHT	macro					; \2 = the four weights (a1) times the
	move.w	(a1),\2				; control points' coordinate \1
	muls.w	\1(a0),\2
	move.w	2(a1),d5
	muls.w	\1+6(a0),d5
	add.l	d5,\2
	move.w	4(a1),d5
	muls.w	\1+12(a0),d5
	add.l	d5,\2
	move.w	6(a1),d5
	muls.w	\1+18(a0),d5
	add.l	d5,\2
	Q14	\2
	ext.l	\2
	endm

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
	clr.l	F_POSE(a0)
	lea	L_SIZE(a0),a0
	dbra	d7,.record

	move.l	#(16*LIVE_LATE+3)*LV_KNOT-1,d0
	move.l	d0,live_now
	move.l	d0,live_wanted
	move.l	#16*LIVE_LATE-1,live_last
	move.w	#-1,live_kind
	move.l	#20<<16|31,live_reload
	lea	data+LV_GLIDER,a1
	lea	live_gliders,a0
	moveq	#LV_GLIDERS-1,d7
.glider	move.w	(a1)+,G_AZIMUTH(a0)
	move.w	(a1)+,G_STAGE(a0)
	move.w	(a1)+,G_BAND(a0)
	move.w	(a1)+,G_NEAR(a0)
	move.w	(a1)+,G_TARGET(a0)
	move.w	#1,G_SIDE(a0)
	move.w	#LV_OVER,G_KIND(a0)
	move.l	#16*LIVE_LATE-100,G_CROSS(a0)
	lea	G_SIZE(a0),a0
	dbra	d7,.glider
	lea	live_sparks,a0
	moveq	#LV_SPARKS-1,d7
.spark	move.w	#-1,P_AGE(a0)
	lea	P_SIZE(a0),a0
	dbra	d7,.spark
	move.l	a4,-(sp)
	moveq	#LV_AHEAD+2,d6
.way	move.w	d6,-(sp)
	bsr	live_extend
	move.w	(sp)+,d6
	dbra	d6,.way
	move.l	(sp)+,a4
	rts

	include	"live.s"
	include	"live_seen.s"
	include	"live_matrix.s"

; ---- The ways -----------------------------------------------------------------
; Another control point for every glider.  Uses a4
live_extend
	addq.l	#1,live_last
	lea	live_gliders,a4
	moveq	#LV_GLIDERS-1,d7
.next	bsr.s	live_point
	lea	G_SIZE(a4),a4
	dbra	d7,.next
	rts

live_turn_on					; to the next direction around
	move.w	G_AZIMUTH(a4),d0
	add.w	G_SIDE(a4),d0
	bpl.s	.low
	addi.w	#LV_AROUND,d0
.low	cmpi.w	#LV_AROUND,d0
	blo.s	.high
	subi.w	#LV_AROUND,d0
.high	move.w	d0,G_AZIMUTH(a4)
	rts

; Glider a4's: d3 = x, d6 = y, d4 = z.  Keeps d7
live_point
	tst.w	G_ARC(a4)
	beq.s	.run
	subq.w	#1,G_ARC(a4)			; on its way around
	bsr.s	live_turn_on
	lea	data+LV_COMPASS,a0
	movem.w	(a0,d0.w*4),d3-d4		; sine, cosine
	muls.w	#3*LV_LEG,d3
	muls.w	#3*LV_LEG,d4
	moveq	#14,d5
	asr.l	d5,d3
	asr.l	d5,d4
	move.w	#150,d0
	bsr	live_around
	move.w	d0,d6
	add.w	G_BAND(a4),d6
	tst.w	G_ARC(a4)
	bne	.put
	bsr.s	live_turn_on			; and there it turns in
	bra	.put
.run	lea	data+LV_COMPASS,a0
	move.w	G_AZIMUTH(a4),d0
	movem.w	(a0,d0.w*4),d1-d2
	move.w	G_STAGE(a4),d5
	moveq	#3,d0
	sub.w	d5,d0
	muls.w	#LV_LEG,d0
	moveq	#14,d6
	move.w	d1,d3				; x = s * r + c * offset
	muls.w	d0,d3
	asr.l	d6,d3
	move.w	d2,d4				; z = c * r - s * offset
	muls.w	d0,d4
	asr.l	d6,d4
	muls.w	G_OFFSET(a4),d2
	asr.l	d6,d2
	add.l	d2,d3
	muls.w	G_OFFSET(a4),d1
	asr.l	d6,d1
	sub.l	d1,d4
	move.w	G_BAND(a4),d6
	tst.w	d5
	beq.s	.high
	cmpi.w	#6,d5
	beq.s	.high
	move.w	G_NEAR(a4),d6
	cmpi.w	#1,d5
	beq.s	.high
	cmpi.w	#5,d5
	beq.s	.high
	move.w	G_KIND(a4),d0
	mulu.w	#3,d0
	add.w	d5,d0
	move.w	(data+LV_HEIGHTS-2*2,d0.w*2),d6
.high	addq.w	#1,d5
	move.w	d5,G_STAGE(a4)
	cmpi.w	#7,d5
	bne.s	.put
	movem.l	d3-d4/d6,-(sp)
	bsr.s	live_plan
	movem.l	(sp)+,d3-d4/d6
.put	tst.w	G_TARGET(a4)
	beq.s	.first
	addi.w	#LV_OTHER_X,d3
	addi.w	#LV_OTHER_Z,d4
.first	move.l	live_last,d0
	andi.w	#15,d0
	move.w	d0,d1
	mulu.w	#6,d0
	lea	G_WAY(a4,d0.w),a0
	movem.w	d3/d6,(a0)
	move.w	d4,4(a0)
	cmpi.w	#3,d1
	bhs.s	.once
	movem.w	d3/d6,16*6(a0)
	move.w	d4,16*6+4(a0)
.once	rts

; Out on the far side: where from and how will glider a4 attack next?  Keeps d7
live_plan
	clr.w	G_STAGE(a4)
	move.w	G_AZIMUTH(a4),d0
	addi.w	#LV_AROUND/2,d0
	cmpi.w	#LV_AROUND,d0
	blo.s	.far
	subi.w	#LV_AROUND,d0
.far	move.w	d0,G_AZIMUTH(a4)
	moveq	#2,d0
	bsr	live_rnd
	add.w	d0,d0
	neg.w	d0
	addq.w	#1,d0
	move.w	d0,G_SIDE(a4)
	moveq	#4,d0
	bsr	live_rnd
	move.w	d0,d3
	addq.w	#2,d3				; so many directions on
	moveq	#0,d4				; to where the way below is free
	move.w	G_AZIMUTH(a4),d4
	divu.w	#LV_AROUND/2,d4
	swap	d4
	tst.w	G_SIDE(a4)
	bmi.s	.axis
	neg.w	d4
	beq.s	.axis
	addi.w	#LV_AROUND/2,d4
.axis	cmpi.w	#2,d4
	blo.s	.apart
	cmpi.w	#5,d4
	bhi.s	.apart
	moveq	#4,d0
	bsr	live_rnd
	tst.w	d0
	beq.s	.apart
	move.w	d4,d3
.apart	move.l	live_last,d5			; nobody else may be there then
	addq.l	#3,d5
	add.w	d3,d5				; low words do for a difference
	lea	live_gliders,a0
	moveq	#LV_GLIDERS-1,d6
.other	cmp.l	a0,a4
	beq.s	.fine
	move.w	G_TARGET(a0),d0
	cmp.w	G_TARGET(a4),d0
	bne.s	.fine
	move.w	d5,d0
	sub.w	G_CROSS+2(a0),d0
	bpl.s	.later
	neg.w	d0
.later	cmpi.w	#LV_APART,d0
	bhs.s	.fine
	addq.w	#1,d3
	bra.s	.apart
.fine	lea	G_SIZE(a0),a0
	dbra	d6,.other
	moveq	#3,d0
	add.w	d3,d0
	add.l	live_last,d0
	move.l	d0,G_CROSS(a4)
	move.w	d3,d0
	subq.w	#1,d0
	move.w	d0,G_ARC(a4)
	muls.w	G_SIDE(a4),d3			; where it turns in
	add.w	G_AZIMUTH(a4),d3
	addi.w	#LV_AROUND,d3
	ext.l	d3
	divu.w	#LV_AROUND/2,d3
	swap	d3
	tst.w	d3
	bne.s	.no_axis
	moveq	#4,d0
	bsr	live_rnd
	tst.w	d0
	beq.s	.no_axis
	move.w	#LV_UNDER,G_KIND(a4)
	move.w	#150,d0
	bra.s	.offset
.no_axis
	tst.w	G_TARGET(a4)
	bne.s	.beside
	moveq	#3,d0
	bsr	live_rnd
	tst.w	d0
	bne.s	.beside
	move.w	#LV_OVER,G_KIND(a4)
	move.w	#600,d0
.offset	bsr	live_around
	move.w	d0,G_OFFSET(a4)
	rts
.beside	move.w	#LV_SIDE,G_KIND(a4)
	move.w	#500,d0
	bsr	live_rnd
	move.w	d0,d3
	addi.w	#2200,d3
	moveq	#2,d0
	bsr	live_rnd
	tst.w	d0
	beq.s	.left
	neg.w	d3
.left	move.w	d3,G_OFFSET(a4)
	rts

; d0-d2 = weights at byte d1 of a row (0 place, 8 way, 16 bend) at step d0 for
; glider a4; uses d5/a0-a1
live_weigh
	move.w	d1,-(sp)
	divul.l	#LV_KNOT,d1:d0
	mulu.w	#24,d1
	add.w	(sp)+,d1
	lea	data+LV_SPLINE,a1
	add.w	d1,a1
	andi.w	#15,d0
	mulu.w	#6,d0
	lea	G_WAY(a4,d0.w),a0
	WEIGHT	0,d0
	WEIGHT	2,d1
	WEIGHT	4,d2
	rts

; Glider a4 now: (a2) gets its place, 3 longs, and axes, 9 words: left, up, nose.
; Keeps d7/a2
live_ship
	move.l	live_now,d0
	moveq	#0,d1
	bsr	live_weigh
	movem.l	d0-d2,(a2)
	move.l	live_now,d0
	moveq	#8,d1
	bsr	live_weigh
	bsr	live_unit
	movem.w	d0-d2,12+12(a2)
	move.l	live_now,d0
	moveq	#16,d1
	bsr	live_weigh
	addi.l	#LV_LIFT,d1
	moveq	#120,d3
	cmp.l	d3,d1
	bge.s	.leans
	move.l	d3,d1
.leans	bsr	live_unit
	movem.w	d0-d2,12+6(a2)
	lea	12+6(a2),a0
	lea	12+12(a2),a1
	lea	12(a2),a3
	bsr	live_cross
	movem.w	12(a2),d0-d2
	bsr	live_unit
	movem.w	d0-d2,12(a2)
	lea	12+12(a2),a0
	lea	12(a2),a1
	lea	12+6(a2),a3
	bra	live_cross

; ---- A step -------------------------------------------------------------------
live_cut
	move.w	live_kind,d6
	bmi.s	.first
	ANOTHER	.chosen
	bra.s	.chosen
.first	move.w	#LV_SHOT_COUNT,d0
	bsr	live_rnd
.chosen	move.w	d0,live_kind
	mulu.w	#S_SIZE,d0
	lea	data+LV_SHOTS,a2
	add.l	d0,a2
	move.l	a2,live_shot
	move.w	S_LENGTH+2(a2),d0
	bsr	live_rnd
	add.w	S_LENGTH(a2),d0
	add.l	live_now,d0
	move.l	d0,live_cut_at
	lea	S_EYE(a2),a0
	lea	live_eye,a3
	moveq	#3-1,d6
.eye	move.w	S_JITTER-S_EYE(a0),d0
	bsr	live_around
	move.w	(a0)+,d1
	ext.l	d1
	add.l	d1,d0
	move.l	d0,(a3)+
	dbra	d6,.eye
	rts

live_step
	move.l	a4,-(sp)
	addq.l	#1,live_now
	move.l	live_now,d0
	divul.l	#LV_KNOT,d1:d0
	tst.l	d1
	bne.s	.known
	bsr	live_extend
.known	move.l	live_now,d0
	cmp.l	live_cut_at,d0
	blt.s	.stands
	bsr	live_cut
	bra.s	.camera
.stands	subi.l	#LV_WALK,live_eye+8
.camera	subi.w	#LV_WIND_X,live_wind
	subi.w	#LV_WIND_Y,live_wind+2
	subi.w	#LV_WIND_Z-LV_WALK,live_wind+4

	lea	live_sparks,a0
	moveq	#LV_SPARKS-1,d7
.spark	move.w	P_AGE(a0),d0
	bmi.s	.no_spark
	addq.w	#1,d0
	move.w	d0,P_AGE(a0)
	cmpi.w	#LV_SPARK_LIFE,d0
	bne.s	.glows
	move.w	#-1,P_AGE(a0)
	bra.s	.no_spark
.glows	movem.w	P_WAY(a0),d0-d2
	add.l	d0,P_AT(a0)
	add.l	d1,P_AT+4(a0)
	add.l	d2,P_AT+8(a0)
	subq.w	#LV_FALL,P_WAY+2(a0)
.no_spark
	lea	P_SIZE(a0),a0
	dbra	d7,.spark

	lea	live_bolts,a4
	moveq	#LV_BOLTS-1,d7
.bolt	tst.w	B_LEFT(a4)
	beq.s	.no_bolt
	movem.w	B_WAY(a4),d0-d2
	add.l	d0,B_AT(a4)
	add.l	d1,B_AT+4(a4)
	add.l	d2,B_AT+8(a4)
	subq.w	#1,B_LEFT(a4)
	bne.s	.no_bolt
	tst.w	B_HITS(a4)
	beq.s	.no_bolt
	lea	B_AT(a4),a2
	moveq	#6-1,d6
	moveq	#0,d5
	bsr	live_burst
.no_bolt
	lea	B_SIZE(a4),a4
	dbra	d7,.bolt

	lea	live_gliders,a4
	moveq	#LV_GLIDERS-1,d7
.glider	move.w	d7,-(sp)
	bsr	live_attack
	move.w	(sp)+,d7
	lea	G_SIZE(a4),a4
	dbra	d7,.glider
	moveq	#0,d7
	bsr	live_defend
	moveq	#1,d7
	bsr	live_defend

	move.l	live_now,d0			; snow flies up where a foot comes down
	andi.w	#LV_PHASES-1,d0
	beq.s	.stamps
	cmpi.w	#LV_PHASES/2,d0
	bne.s	.done
.stamps	move.w	d0,d6				; 0 or 16
	moveq	#3,d0
	bsr	live_rnd
	mulu.w	#6,d0
	tst.w	d6
	beq.s	.tripod
	addi.w	#18,d0
.tripod	lea	(data+LV_FEET,d0.w),a0
	movem.w	(a0),d0-d2
	lea	live_at,a2
	movem.l	d0-d2,(a2)
	moveq	#4-1,d6
	moveq	#1,d5
	bsr.s	live_burst
.done	move.l	(sp)+,a4
	rts

; d6+1 sparks of kind d5 at (a2).  Uses d0-d4/a0
live_burst
	move.w	live_next_spark,d0
	move.w	d0,d1
	addq.w	#1,d1
	cmpi.w	#LV_SPARKS,d1
	blo.s	.round
	moveq	#0,d1
.round	move.w	d1,live_next_spark
	mulu.w	#P_SIZE,d0
	lea	live_sparks,a0
	add.l	d0,a0
	clr.w	P_AGE(a0)
	move.w	d5,P_KIND(a0)
	move.l	(a2),P_AT(a0)
	move.l	4(a2),P_AT+4(a0)
	move.l	8(a2),P_AT+8(a0)
	moveq	#60,d3
	moveq	#70,d4
	tst.w	d5
	beq.s	.fire
	moveq	#45,d3
	moveq	#35,d4
.fire	move.w	d3,d0
	bsr	live_around
	move.w	d0,P_WAY(a0)
	move.w	d4,d0
	bsr	live_rnd
	addi.w	#15,d0
	tst.w	d5
	beq.s	.up
	subq.w	#5,d0
.up	move.w	d0,P_WAY+2(a0)
	move.w	d3,d0
	bsr	live_around
	move.w	d0,P_WAY+4(a0)
	dbra	d6,live_burst
	rts

; A bolt from live_from to live_goal, d7 beside it at most: d6 = 0 it goes on for
; 12 steps, else it ends LV_REACH before the goal
live_fire
	move.w	live_next_bolt,d0
	move.w	d0,d1
	addq.w	#1,d1
	andi.w	#LV_BOLTS-1,d1
	move.w	d1,live_next_bolt
	mulu.w	#B_SIZE,d0
	lea	live_bolts,a3
	add.l	d0,a3
	move.w	d6,B_HITS(a3)
	lea	live_from,a0
	lea	live_goal,a1
	lea	live_at,a2
	moveq	#3-1,d6
.way	move.w	d7,d0
	bsr	live_around
	add.l	(a1)+,d0
	sub.l	(a0)+,d0
	move.l	d0,(a2)+
	dbra	d6,.way
	movem.l	live_from,d0-d2
	movem.l	d0-d2,B_AT(a3)
	movem.l	live_at,d0-d2
	bsr	.largest
	move.l	d3,d7
	bsr	live_unit
	movem.w	d0-d2,B_AXES+12(a3)
	movem.w	B_AXES+12(a3),d0-d2
	bsr	.largest
	moveq	#14,d5
	lsl.l	d5,d7
	divu.w	d3,d7				; its length
	andi.l	#$ffff,d7
	moveq	#12,d3
	tst.w	B_HITS(a3)
	beq.s	.life
	subi.l	#LV_REACH,d7
	divs.w	#LV_BOLT_STEP,d7
	moveq	#1,d3
	cmp.w	d3,d7
	ble.s	.life
	move.w	d7,d3
.life	move.w	d3,B_LEFT(a3)
	move.w	d0,d3
	muls.w	#LV_BOLT_STEP,d3
	asr.l	d5,d3
	move.w	d3,B_WAY(a3)
	move.w	d1,d3
	muls.w	#LV_BOLT_STEP,d3
	asr.l	d5,d3
	move.w	d3,B_WAY+2(a3)
	move.w	d2,d3
	muls.w	#LV_BOLT_STEP,d3
	asr.l	d5,d3
	move.w	d3,B_WAY+4(a3)
	neg.l	d0
	exg	d0,d2
	moveq	#0,d1
	bsr	live_unit
	movem.w	d0-d2,B_AXES(a3)
	lea	B_AXES+12(a3),a0
	lea	B_AXES(a3),a1
	lea	B_AXES+6(a3),a3
	bra	live_cross
.largest					; d3 = largest of |d0|-|d2|; uses d4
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
.y	rts

; Glider a4 fires on its way in
live_attack
	move.l	G_CROSS(a4),d1
	subq.l	#4,d1
	muls.l	#LV_KNOT,d1
	move.l	live_now,d0
	sub.l	d1,d0
	cmpi.l	#32,d0
	bhs.s	.no
	move.l	#LV_FIRES,d1
	btst	d0,d1
	beq.s	.no
	lea	live_body,a2
	bsr	live_ship
	lea	live_from,a3
	lea	12+12(a2),a0
	moveq	#14,d1
	moveq	#3-1,d2
.muzzle	move.w	(a0)+,d0
	muls.w	#350,d0
	asr.l	d1,d0
	add.l	(a2)+,d0
	move.l	d0,(a3)+
	dbra	d2,.muzzle
	moveq	#0,d0
	move.l	#1350,d1
	moveq	#0,d2
	tst.w	G_TARGET(a4)
	beq.s	.first
	move.l	#LV_OTHER_X,d0
	move.l	#LV_OTHER_Z,d2
.first	movem.l	d0-d2,live_goal
	move.w	#220,d7
	moveq	#1,d6
	bra	live_fire
.no	rts

; Rig d7 fires at the nearest glider before it.  Uses a4
live_defend
	subq.w	#1,(live_reload,d7.w*2)
	bne	.no
	moveq	#14,d0
	bsr	live_rnd
	addi.w	#9,d0
	move.w	d0,(live_reload,d7.w*2)
	moveq	#0,d3
	moveq	#0,d4
	tst.w	d7
	beq.s	.home
	move.l	#LV_OTHER_X,d3
	move.l	#LV_OTHER_Z,d4
.home	movem.l	d3-d4,live_home
	lea	live_gliders,a4
	sub.l	a3,a3				; the best one
	moveq	#0,d7				; and how far ahead
	moveq	#LV_GLIDERS-1,d6
.glider	move.l	live_now,d0
	moveq	#0,d1
	bsr	live_weigh
	sub.l	live_home,d0
	ABSL	d0
	sub.l	live_home+4,d2
	cmpi.l	#2200,d2
	ble.s	.next
	add.l	d2,d2
	cmp.l	d2,d0
	bge.s	.next
	asr.l	#1,d2
	cmpa.w	#0,a3
	beq.s	.best
	cmp.l	d7,d2
	bge.s	.next
.best	move.l	d2,d7
	move.l	a4,a3
.next	lea	G_SIZE(a4),a4
	dbra	d6,.glider
	cmpa.w	#0,a3
	beq.s	.no
	move.l	a3,a4
	moveq	#2,d0
	bsr	live_rnd
	mulu.w	#6,d0
	lea	(data+LV_GUNS,d0.w),a0
	movem.w	(a0),d0-d2
	add.l	live_home,d0
	add.l	live_home+4,d2
	movem.l	d0-d2,live_from
	move.l	d7,d0
	divu.w	#LV_BOLT_STEP,d0
	andi.l	#$ffff,d0
	add.l	live_now,d0
	moveq	#0,d1
	bsr	live_weigh
	movem.l	d0-d2,live_goal
	move.w	#420,d7
	moveq	#0,d6
	bra	live_fire
.no	rts

; ---- A picture ----------------------------------------------------------------
; One of the DSP's words of a shadow: a sixteenth farther away and larger
FLAT	macro
	move.w	\1(a0),d0
	asr.w	#1,d0
	move.w	d0,d1
	asr.w	#4,d1
	add.w	d1,d0
	ext.l	d0
	move.l	d0,(a2)+
	endm
AWAY	macro
	move.l	\1,d0
	move.l	d0,d1
	asr.l	#4,d1
	add.l	d1,d0
	move.l	d0,(a2)+
	endm

; live_matrix for a shadow
live_flat
	move.l	a1,-(sp)
	lea	live_c,a3
	bsr	live_seen
	move.l	(sp)+,a0
	beq	.far
	lea	live_axes,a3
	bsr	live_turn
	lea	live_axes,a0
	AWAY	live_c+8
	FLAT	4
	FLAT	10
	FLAT	16
	AWAY	live_c
	FLAT	12
	FLAT	0
	FLAT	6
	AWAY	live_c+4
	FLAT	2
	FLAT	8
	FLAT	14
	move.l	live_c+8,d0
	move.l	d0,d1
	asr.l	#4,d1
	add.l	d1,d0
	bra.s	live_in_depth
.far	lea	12*4(a2),a2
	moveq	#0,d0
	rts

; live_matrix, but Z also for what is too far for the DSP's depth buckets
live_solid
	bsr	live_matrix
	beq.s	live_too_far
	move.l	live_c+8,d0
live_in_depth
	cmpi.l	#LV_FAR,d0
	bge.s	live_too_far
	moveq	#1,d0
	rts
live_too_far
	moveq	#0,d0
	rts

live_picture
	movem.l	a4-a6,-(sp)
	move.w	live_slot,d0
	bsr	frame_record
	move.l	live_shot,a0
	move.l	S_PLATE(a0),F_BACKDROP(a6)
	lea	live_matrices,a2
	lea	live_shown,a5
	lea	L_LEVEL(a6),a0
	move.l	a0,live_levels

	moveq	#0,d7				; the finer rig, the coarser one
.rig	move.l	live_shot,a0
	move.w	S_FINER(a0),d6
	eor.w	d7,d6
	moveq	#0,d3
	moveq	#0,d4
	move.l	live_now,d5
	tst.w	d6
	beq.s	.home
	move.l	#LV_OTHER_X,d3
	move.l	#LV_OTHER_Z,d4
	addi.l	#LV_OTHER_PHASE,d5
.home	movem.l	d3-d4,live_home
	andi.l	#LV_PHASES-1,d5
	move.w	d7,d0
	mulu.w	#R_SIZE,d0
	lea	data+LV_RIGS,a3
	add.l	d0,a3
	; the light on its faces: a row per phase, longs; what is too much is
	; written over by what follows
	move.l	d5,d0
	mulu.w	R_ROW(a3),d0
	add.l	R_LEVELS(a3),d0
	lea	data,a0
	add.l	d0,a0
	move.l	live_levels,a1
	moveq	#0,d1
	move.w	R_FACES(a3),d1
	add.l	d1,live_levels
	move.w	R_ROW(a3),d0
	lsr.w	#2,d0
	subq.w	#1,d0
.light	move.l	(a0)+,(a1)+
	dbra	d0,.light
	mulu.w	R_POSE(a3),d5
	add.l	R_POSES(a3),d5
	lea	data,a4
	add.l	d5,a4
	movem.w	R_PARTS(a3),d5-d6		; solid ones and shadows
	subq.w	#1,d5
	subq.w	#1,d6
	movem.w	d6-d7,-(sp)
.part	bsr.s	.place
	bsr	live_solid
	sne	(a5)+
	movem.w	(sp)+,d5
	dbra	d5,.part
	movem.w	(sp)+,d6-d7
	move.w	d6,d5
	move.w	d7,-(sp)
.dark	bsr.s	.place
	bsr	live_flat
	sne	(a5)+
	movem.w	(sp)+,d5
	dbra	d5,.dark
	move.w	(sp)+,d7
	addq.w	#1,d7
	cmpi.w	#2,d7
	bne	.rig
	bra.s	.gliders
.place	move.l	(sp)+,a3			; a0, a1 = place and axes of part a4,
	move.w	d5,-(sp)			; the counter goes on the stack
	movem.w	(a4),d0-d2
	add.l	live_home,d0
	add.l	live_home+4,d2
	lea	live_at,a0
	movem.l	d0-d2,(a0)
	lea	6(a4),a1
	lea	PART_SIZE(a4),a4
	jmp	(a3)

.gliders
	lea	live_gliders,a4
	moveq	#LV_GLIDERS-1,d7
.glider	move.w	d7,-(sp)
	move.l	a2,-(sp)
	lea	live_body,a2
	bsr	live_ship
	move.l	(sp)+,a2
	lea	live_body,a0
	lea	12(a0),a1
	bsr	live_solid
	sne	(a5)+
	move.l	a2,-(sp)
	lea	live_body+12,a0			; light per group of like faces
	lea	live_sun,a3
	bsr	live_sunlight
	movem.w	live_sun,d2-d4
	move.l	live_levels,a0
	lea	data+LV_NORMALS,a1
	lea	data+LV_LEVEL+128,a2
	moveq	#LV_GROUPS-1,d6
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
	moveq	#LV_SPOT_FACES-1,d1		; its shadow has no levels
.spot	clr.b	(a0)+
	dbra	d1,.spot
	move.l	a0,live_levels
	move.l	(sp)+,a2
	; along the sun's rays to the ice
	movem.l	live_body,d0-d2
	moveq	#14,d5
	move.w	d1,d3
	muls.w	data+LV_SLANT,d3
	asr.l	d5,d3
	sub.l	d3,d0
	muls.w	data+LV_SLANT+2,d1
	asr.l	d5,d1
	sub.l	d1,d2
	moveq	#0,d1
	lea	live_at,a0
	movem.l	d0-d2,(a0)
	lea	data+LV_FLAT_AXES,a1
	bsr	live_flat
	sne	(a5)+
	move.w	(sp)+,d7
	lea	G_SIZE(a4),a4
	dbra	d7,.glider

	lea	live_bolts,a4
	moveq	#LV_BOLTS-1,d7
.bolt	move.l	live_levels,a0
	moveq	#0,d0				; the gliders' are orange
	tst.w	B_HITS(a4)
	bne.s	.orange
	move.l	#$01010101,d0
.orange	move.l	d0,(a0)+
	move.l	d0,(a0)+
	move.l	a0,live_levels
	tst.w	B_LEFT(a4)
	bne.s	.flies
	lea	12*4(a2),a2
	clr.b	(a5)+
	bra.s	.no_bolt
.flies	lea	B_AT(a4),a0
	lea	B_AXES(a4),a1
	bsr	live_solid
	sne	(a5)+
.no_bolt
	lea	B_SIZE(a4),a4
	dbra	d7,.bolt

	lea	L_FRONT+2(a6),a2
	bsr.s	live_snow
	bsr	live_glints
	move.l	a2,d0
	lea	L_FRONT+2(a6),a2
	sub.l	a2,d0
	lsr.l	#2,d0
	move.w	d0,-(a2)
	movem.l	(sp)+,a4-a6
	rts

; Flakes in the wind: streaks from where they were half a step ago, points (a2)+
live_snow
	lea	data+LV_MOTES_AT,a3
	move.l	live_shot,a5
	moveq	#LV_MOTES-1,d7
.mote	move.w	d7,-(sp)
	move.w	(a3)+,d0
	sub.w	live_wind,d0
	sub.w	live_eye+2,d0			; the box repeats: low words do
	andi.w	#LV_BOX_X-1,d0
	subi.w	#LV_BOX_X/2,d0
	move.w	(a3)+,d1
	sub.w	live_wind+2,d1
	sub.w	live_eye+6,d1
	andi.w	#LV_BOX_Y-1,d1
	subi.w	#LV_BOX_Y/2,d1
	move.w	(a3)+,d2
	sub.w	live_wind+4,d2
	sub.w	live_eye+10,d2
	andi.w	#LV_BOX_Z-1,d2
	subi.w	#LV_BOX_Z/2,d2
	lea	S_VIEW+12(a5),a1
	ROW	d3,d4
	Q14	d3				; distance
	cmpi.w	#200,d3
	blt	.next
	move.w	d3,d6
	sub.w	S_HALF+4(a5),d6			; the same half a step ago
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
	move.w	d4,d1
	sub.w	S_HALF(a5),d1
	move.w	d5,d2
	sub.w	S_HALF+2(a5),d2
	exg	d3,d6
	move.w	d1,d0
	bsr	.inside
	bge	.next
	move.w	d2,d0
	bsr	.inside
	bge	.next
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
	cmpi.w	#7,d3
	bls.s	.shade
	moveq	#7,d3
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
	add.l	d6,d6
	andi.w	#$ff00,d6
	move.l	d4,d7
	lsr.l	#7,d7
	add.w	d7,d6
	move.w	d6,(a2)+
	move.w	d3,(a2)+
.outside
	add.l	d1,d4
	add.l	d2,d5
	dbra	d0,.dot
.next	move.w	(sp)+,d7
	dbra	d7,.mote
	rts
.inside	tst.w	d0				; |d0| - d3
	bpl.s	.positive
	neg.w	d0
.positive
	cmp.w	d3,d0
	rts

; Sparks, two pixels wide while they are near: points (a2)+
live_glints
	lea	live_sparks,a4
	moveq	#LV_SPARKS-1,d7
.spark	tst.w	P_AGE(a4)
	bmi	.next
	lea	P_AT(a4),a0
	lea	live_c,a3
	bsr	live_seen
	beq	.next
	movem.l	live_c,d0-d2
	cmpi.l	#300,d2
	blt.s	.next
	move.l	d0,d3
	ABSL	d3
	cmp.l	d2,d3
	bge.s	.next
	move.l	d1,d3
	ABSL	d3
	cmp.l	d2,d3
	bge.s	.next
	muls.w	#LV_ACROSS,d0
	divs.w	d2,d0
	addi.w	#WIDTH/2,d0
	muls.w	#1000,d1
	divs.w	d2,d1
	addi.w	#HEIGHT/2,d1
	cmpi.w	#HEIGHT,d1
	bhs.s	.next
	lsl.w	#8,d1
	move.w	P_AGE(a4),d3			; it cools down
	mulu.w	#7,d3
	lsr.w	#4,d3
	move.w	P_KIND(a4),d4
	lsl.w	#2,d4
	add.w	d4,d3
	move.w	(data+LV_SHADES+8*2,d3.w*2),d3
	cmpi.w	#WIDTH,d0
	bhs.s	.second
	move.w	d1,d4
	add.w	d0,d4
	move.w	d4,(a2)+
	move.w	d3,(a2)+
.second	cmpi.w	#9000,d2
	bge.s	.next
	addq.w	#1,d0
	cmpi.w	#WIDTH,d0
	bhs.s	.next
	add.w	d0,d1
	move.w	d1,(a2)+
	move.w	d3,(a2)+
.next	lea	P_SIZE(a4),a4
	dbra	d7,.spark
	rts

; A rig in LV_RIGS
R_PARTS		equ	0			; solid ones, shadows
R_FACES		equ	4
R_ROW		equ	6			; bytes of levels per phase
R_POSE		equ	8			; and of places and axes
R_POSES		equ	10			; offsets
R_LEVELS	equ	14
R_SIZE		equ	18

	bss
	cnop	0,4
live_random	ds.l	1
live_now	ds.l	1			; the model's step
live_wanted	ds.l	1			; the picture's
live_last	ds.l	1			; the last known control point
live_cut_at	ds.l	1
live_shot	ds.l	1			; it in LV_SHOTS
live_levels	ds.l	1			; where the next faces' go
live_eye	ds.l	3
live_at		ds.l	3
live_c		ds.l	3
live_from	ds.l	3
live_goal	ds.l	3
live_home	ds.l	2			; x and z of the rig at hand
live_body	ds.l	3
		ds.w	9
live_axes	ds.w	9
live_sun	ds.w	3
live_wind	ds.w	3
live_reload	ds.w	2
live_kind	ds.w	1			; number of the shot
live_slot	ds.w	1			; record of the next picture
live_next_bolt	ds.w	1
live_next_spark	ds.w	1
live_ready	ds.b	1			; the record is that of live_now
	cnop	0,4
live_gliders	ds.b	LV_GLIDERS*G_SIZE
live_bolts	ds.b	LV_BOLTS*B_SIZE
live_sparks	ds.b	LV_SPARKS*P_SIZE
	cnop	0,4
live_shown	ds.b	(OBJECTS+3)/4*4
live_matrices	ds.l	OBJECTS*12
live_records	ds.b	RECORDS*L_SIZE
	text
