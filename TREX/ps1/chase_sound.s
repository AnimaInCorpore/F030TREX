; -----------------------------------------------------------------------------
; What there is to hear in the chase (OPTIMIZATION.md 1.6): a record with every
; picture for sound.s.  tools/chase_model.py has the same as class Director.
;
; Levels are 1.25 dB apart, four to twice the distance.  The random numbers are
; its own, so the flight is the same with sound and without.
; -----------------------------------------------------------------------------
SOUND_NEAR	equ	44			; level 0: a ship at 20 m, a rock at 7,
SOUND_ROCK	equ	38			; a bolt at 3
SOUND_ZING	equ	33
SOUND_REACH	equ	3000			; cm to a rock's surface,
ZING_REACH	equ	1200			; to a bolt's way
SOUND_BIG	equ	2000			; radius
SOUND_GAP	equ	4			; steps from rock to rock
SOUND_HULL	equ	4			; levels a cockpit takes off the other's engines
DROID_NEAR	equ	4			; level of the X-wing
DROID_WAIT	equ	110			; steps between its droid's words
DROID_MORE	equ	160
PASS_LEAD	equ	SND_PASS_MS*256/5*LV_PACE/STEP_TIME	; steps till it is loudest
ROCK_LEAD	equ	SND_ROCK_MS*256/5*LV_PACE/STEP_TIME
	if	WIDE
SOUND_HIGH	equ	1			; the view has other scales than the
	else					; world: x half, y a half or quarter
SOUND_HIGH	equ	2
	endc
G_LASER		equ	0			; groups of sounds: sound_groups
G_XPASS		equ	1
G_TPASS		equ	2
G_DIVE		equ	3
G_BIG		equ	4
G_SMALL		equ	5
G_ZING		equ	6
G_DROID		equ	7
SOUND_GROUPS	equ	8
SOUND_NEAREST	equ	6000			; cm: rocks further off are skipped

ABS	macro
	tst.l	\1
	bpl.s	.abs\@
	neg.l	\1
.abs\@
	endm
EVENT	macro					; group; d1 = level, d2 = side
	moveq	#\1,d0
	moveq	#-1,d3
	bsr	sound_event
	endm

live_sound_start
	move.l	live_random,d0
	eori.l	#$5a5a5a5a,d0
	move.l	d0,sound_random
	move.l	live_now,d0
	move.l	d0,sound_was
	addi.l	#DROID_WAIT,d0
	move.l	d0,sound_droid_at
	moveq	#-1,d0
	move.l	d0,sound_began
	move.w	d0,sound_slot
	move.w	d0,sound_passed
	move.l	#-1000,sound_dive
	rts

; The record in a6 is that of live_now, and the matrices are
live_sound
	lea	L_SOUND(a6),a5
	move.w	live_slot,d0
	cmp.w	sound_slot,d0
	beq.s	.later				; made anew: what happened stays
	move.w	d0,sound_slot
	clr.w	SR_COUNT(a5)
	clr.w	SR_FRESH(a5)
.later	move.l	live_now,d0
	move.l	d0,d1
	sub.l	sound_was,d1
	move.l	d0,sound_was
	move.w	d1,sound_steps
	move.l	live_began,d0
	cmp.l	sound_began,d0
	sne	sound_fresh
	beq.s	.same_shot
	move.l	d0,sound_began
	st	SR_FRESH(a5)
.same_shot

	; The engines
	ifd	LV_WINDOWS
	move.l	live_shot,a0
	move.w	S_PILOT(a0),d7
	move.b	d7,SR_PILOT(a5)
	endc
	lea	live_matrices,a2
	lea	live_shown,a1
	lea	SR_ENGINES(a5),a3
	moveq	#2-1,d6
.ship	moveq	#SND_LEVELS,d1
	moveq	#2,d2
	tst.b	(a1)+
	beq.s	.unheard
	move.l	16(a2),d0
	move.l	32(a2),d1
	move.l	(a2),d2
	bsr	sound_far
	bsr	sound_side
	moveq	#SOUND_NEAR,d5
	move.l	d3,d1
	bsr	sound_level
	move.w	d1,d5				; a bit gentler with them
	lsr.w	#2,d5
	sub.w	d5,d1
	ifd	LV_WINDOWS
	tst.w	d7
	beq.s	.unheard
	addq.w	#SOUND_HULL,d1
	cmpi.w	#SND_LEVELS,d1
	bls.s	.unheard
	moveq	#SND_LEVELS,d1
.unheard
	move.w	d7,d0				; its own pilot: all around
	add.w	d6,d0
	cmpi.w	#2,d0				; 1 and 1, or 2 and 0
	bne.s	.not_inside
	moveq	#0,d1
	moveq	#2,d2
.not_inside
	else
.unheard
	endc
	move.w	d1,(a3)+
	move.w	d2,(a3)+
	lea	12*4(a2),a2
	dbra	d6,.ship

	; They tear past the camera that stands
	move.l	live_shot,a2
	tst.w	S_ANCHOR(a2)
	bpl.s	.passed
	tst.b	sound_fresh
	beq.s	.comes
	clr.w	sound_passed
.comes	moveq	#0,d6
	move.w	S_WAIT(a2),d6
	add.l	live_began,d6
	moveq	#PASS_LEAD,d0
	sub.l	d0,d6
	tst.b	sound_passed
	bne.s	.x_wing
	cmp.l	live_now,d6
	bgt.s	.x_wing
	st	sound_passed
	moveq	#G_XPASS,d0
	moveq	#0,d1
	moveq	#2,d2
	moveq	#0,d3
	bsr	sound_event
.x_wing	tst.b	sound_passed+1
	bne.s	.passed
	cmp.l	live_tail,d6
	bgt.s	.passed
	st	sound_passed+1
	moveq	#G_TPASS,d0
	moveq	#0,d1
	moveq	#2,d2
	moveq	#1,d3
	bsr	sound_event
.passed
	; The fighter's cannon, and its swing to a side
	tst.b	sound_fired
	beq.s	.no_shot
	sf	sound_fired
	movem.w	SR_ENGINES+4(a5),d1-d2
	EVENT	G_LASER
.no_shot
	move.l	live_rolls+8,d6
	cmp.l	sound_dive,d6
	beq.s	.no_dive
	move.l	live_tail,d0
	sub.l	d6,d0
	cmpi.l	#LV_ROLL,d0
	bhs.s	.no_dive
	move.l	d6,sound_dive
	movem.w	SR_ENGINES+4(a5),d1-d2
	EVENT	G_DIVE
.no_dive
	; A rock, ROCK_LEAD steps before it is nearest
	tst.b	sound_fresh
	bne	.no_rock
	move.l	live_now,d0
	cmp.l	sound_rock_at,d0
	blt	.no_rock
	move.l	live_shot,a2
	lea	S_FLOW(a2),a2
	movem.w	(a2),d0-d2			; in the world's scales
	add.w	d0,d0
	lsl.w	#SOUND_HIGH,d1
	movem.w	d0-d2,sound_flow
	muls.w	d0,d0
	muls.w	d1,d1
	muls.w	d2,d2
	add.l	d1,d0
	add.l	d2,d0				; squared
	beq	.no_rock
	move.l	d0,d1
	moveq	#ROCK_LEAD,d2
	muls.l	d2,d1
	move.l	d1,sound_lead
	move.w	sound_steps,d1
	ext.l	d1
	muls.l	d1,d0
	move.l	d0,sound_span
	lea	live_rocks,a4
	move.w	live_count,d7
	subq.w	#1,d7
.rock	tst.w	RK_LIFE(a4)
	beq	.next_rock
	tst.b	RK_SEEN(a4)
	beq	.next_rock
	movem.l	RK_C(a4),d0-d2
	add.l	d0,d0
	lsl.l	#SOUND_HIGH,d1
	move.l	#SOUND_NEAREST,d3
	move.l	#2*SOUND_NEAREST,d4
	move.l	d0,d5
	add.l	d3,d5
	cmp.l	d4,d5
	bhi	.next_rock
	move.l	d1,d5
	add.l	d3,d5
	cmp.l	d4,d5
	bhi	.next_rock
	add.l	d2,d3
	cmp.l	d4,d3
	bhi	.next_rock
	muls.w	sound_flow,d0
	muls.w	sound_flow+2,d1
	muls.w	sound_flow+4,d2
	add.l	d1,d0
	add.l	d2,d0
	add.l	sound_lead,d0
	cmp.l	sound_span,d0
	bhs	.next_rock
	movem.w	(a2),d3-d5			; there it will be then
	muls.w	#ROCK_LEAD,d3
	muls.w	#ROCK_LEAD,d4
	muls.w	#ROCK_LEAD,d5
	movem.l	RK_C(a4),d0-d2
	add.l	d3,d0
	add.l	d4,d1
	add.l	d5,d2
	bsr	sound_far
	bsr	sound_side
	move.l	d3,d1
	moveq	#0,d0
	move.w	RK_R(a4),d0
	sub.l	d0,d1
	cmpi.l	#SOUND_REACH,d1
	bge	.next_rock
	moveq	#SOUND_ROCK,d5
	bsr	sound_level
	move.l	live_now,d0
	addq.l	#SOUND_GAP,d0
	move.l	d0,sound_rock_at
	cmpi.w	#SOUND_BIG,RK_R(a4)
	bhs.s	.big
	EVENT	G_SMALL
	bra.s	.no_rock
.big	EVENT	G_BIG
	bra.s	.no_rock
.next_rock
	lea	RK_SIZE(a4),a4
	dbra	d7,.rock
.no_rock
	; Bolts that go by
	move.w	live_count,d0
	addq.w	#2,d0
	lea	(live_shown,d0.w),a1
	mulu.w	#12*4,d0
	lea	(live_matrices,d0.l),a2
	lea	live_bolts,a3
	lea	sound_ahead,a4
	moveq	#LV_BOLTS-1,d7
.bolt	tst.b	(a1)+
	beq.s	.none
	tst.b	sound_fresh
	bne.s	.none
	moveq	#1,d6
	move.l	(a2),d2
	bpl.s	.ahead
	moveq	#-1,d6
.ahead	move.b	(a4),d0
	add.b	d6,d0
	bne.s	.no_zing			; it was on the same side, or unknown
	cmpi.w	#3,B_AGE(a3)			; its own shot is loud enough
	blo.s	.no_zing
	move.l	16(a2),d0
	move.l	32(a2),d1
	moveq	#0,d2
	bsr	sound_far
	cmpi.l	#ZING_REACH,d3
	bge.s	.no_zing
	bsr	sound_side
	move.l	d3,d1
	moveq	#SOUND_ZING,d5
	bsr	sound_level
	move.l	a1,-(sp)
	EVENT	G_ZING
	move.l	(sp)+,a1
	bra.s	.no_zing
.none	moveq	#0,d6
.no_zing
	move.b	d6,(a4)+
	lea	B_SIZE(a3),a3
	lea	12*4(a2),a2
	dbra	d7,.bolt

	; The droid behind the pilot has its say
	cmpi.w	#DROID_NEAR,SR_ENGINES(a5)
	bhs.s	.quiet
	move.l	live_now,d0
	cmp.l	sound_droid_at,d0
	blt.s	.quiet
	move.l	live_shot,a2
	tst.w	S_ANCHOR(a2)
	bmi.s	.quiet
	move.w	#DROID_MORE,d0
	bsr.s	sound_rnd
	addi.l	#DROID_WAIT,d0
	add.l	live_now,d0
	move.l	d0,sound_droid_at
	moveq	#2,d1
	move.w	SR_ENGINES+2(a5),d2
	EVENT	G_DROID
.quiet	rts

sound_groups					; first of its sounds, their number
	dc.w	SND_LASER,SND_LASERS
	dc.w	SND_XPASS,SND_XPASSS
	dc.w	SND_TPASS,SND_TPASSS
	dc.w	SND_DIVE,SND_DIVES
	dc.w	SND_BIG,SND_BIGS
	dc.w	SND_SMALL,SND_SMALLS
	dc.w	SND_ZING,SND_ZINGS
	dc.w	SND_DROID,SND_DROIDS

sound_rnd				; d0 = 0..d0-1; uses d4
	move.l	sound_random,d4
	mulu.l	#1664525,d4
	add.l	#1013904223,d4
	move.l	d4,sound_random
	swap	d4
	mulu.w	d4,d0
	clr.w	d0
	swap	d0
	rts

; One of group d0 at level d1 and side d2, on voice d3 or any (-1); not the
; one that was last.  Uses d0/d4-d5/a0-a1
sound_event
	cmpi.w	#SND_LEVELS,d1
	bhs.s	.no
	cmpi.w	#SR_MOST,SR_COUNT(a5)
	bhs.s	.no
	lea	(sound_groups,pc,d0.w*4),a0
	lea	(sound_lasts,d0.w*2),a1
	move.w	2(a0),d5
	beq.s	.no
	moveq	#0,d0
	move.w	d5,d0
	subq.w	#1,d0
	beq.s	.only
	bsr.s	sound_rnd
	addq.w	#1,d0
	add.w	(a1),d0
	cmp.w	d5,d0
	blo.s	.only
	sub.w	d5,d0
.only	move.w	d0,(a1)
	add.w	(a0),d0
	move.w	SR_COUNT(a5),d4
	addq.w	#1,SR_COUNT(a5)
	lea	SR_EVENTS(a5,d4.w*8),a0
	movem.w	d0-d3,(a0)
.no	rts

; d3 = how far place d0, d1, d2 in the view is, roughly: half its largest and
; the sum of all; d4 = |x|.  Keeps d0; uses d1-d2/d5/a0
sound_far
	move.l	d0,d4
	ABS	d4
	add.l	d4,d4
	ABS	d1
	lsl.l	#SOUND_HIGH,d1
	ABS	d2
	move.l	d4,d3
	add.l	d1,d3
	add.l	d2,d3
	move.l	d4,d5
	cmp.l	d1,d5
	bge.s	.wide
	move.l	d1,d5
.wide	cmp.l	d2,d5
	bge.s	.deep
	move.l	d2,d5
.deep	add.l	d5,d3
	lsr.l	#1,d3
	rts

; d1 = level at distance d1 of what is as loud as it gets at d5.  Uses d0/d4-d5
sound_level
	moveq	#4,d0
	cmp.l	d0,d1
	bge.s	.far
	move.l	d0,d1
.far	bfffo	d1{0:32},d0
	moveq	#29,d4
	sub.l	d0,d4				; two bits behind the first one
	lsr.l	d4,d1
	andi.w	#3,d1
	addq.w	#2,d4
	add.w	d4,d4
	add.w	d4,d4
	add.w	d4,d1
	sub.w	d5,d1
	bpl.s	.not_nearer
	moveq	#0,d1
.not_nearer
	cmpi.w	#SND_LEVELS,d1
	ble.s	.heard
	moveq	#SND_LEVELS,d1
.heard	rts

; d2 = side, 0 left .. 4 right, of what is at x = d0, distance d3, d4 = |x|.
; Uses d4-d5
sound_side
	moveq	#2,d2
	move.l	d3,d5
	add.l	d3,d5
	add.l	d3,d5				; 3/8 and 3/4 of the distance
	lsl.l	#2,d4
	cmp.l	d5,d4
	blt.s	.nearly
	tst.l	d0
	bmi.s	.left
	moveq	#4,d2
	rts
.left	moveq	#0,d2
	rts
.nearly	add.l	d4,d4
	cmp.l	d5,d4
	blt.s	.middle
	moveq	#3,d2
	tst.l	d0
	bpl.s	.middle
	moveq	#1,d2
.middle	rts

	bss
	cnop	0,4
sound_random	ds.l	1
sound_was	ds.l	1			; step of the picture before
sound_began	ds.l	1			; its shot
sound_dive	ds.l	1			; the last swing
sound_rock_at	ds.l	1			; none before this step
sound_droid_at	ds.l	1
sound_lead	ds.l	1
sound_span	ds.l	1
sound_flow	ds.w	3
sound_steps	ds.w	1
sound_slot	ds.w	1
sound_passed	ds.b	2			; X-wing, fighter
sound_fresh	ds.b	1
sound_fired	ds.b	1			; the first of two bolts
sound_ahead	ds.b	(LV_BOLTS+3)/4*4	; where they were: 1 ahead, -1 behind
sound_lasts	ds.w	SOUND_GROUPS
	text
