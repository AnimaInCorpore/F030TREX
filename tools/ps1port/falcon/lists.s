; -----------------------------------------------------------------------------
; A list's polygons as surfaces: gpu.c's list() and polygon() for what programs draw most.  Included by port.s.
;
; Code that is not in the cache costs as much as what it does, so this is short, and its two loops over the
; corners stay in the cache.  Whatever is rare goes to gpu.c.  a3 = the packet, a4 = front, a5 is the program's.
; -----------------------------------------------------------------------------
	xref	list_mend,list_walked,front,quad,across,hash,texture,polygon,polygon_plain,finish_textured,soft_textured,surface,aim
	xdef	list_walk,list_one,list_skip,list_pass,list_clear
F_MODE		equ	0			; struct Front; test.c compares these with the compiler's
F_X		equ	4
F_Y		equ	8
F_TARGET	equ	12
F_QUADS		equ	16
F_ROWS		equ	20
F_BEFORE	equ	24
F_UNFINISHED	equ	28
F_LOOSE		equ	32
F_PICTURE	equ	36
F_SERIAL	equ	40
F_SKEW		equ	44
F_WINDOWED	equ	48
P_X		equ	0			; struct Page
P_Y		equ	4
P_W		equ	8
P_H		equ	12
P_TOP		equ	16
P_STILL		equ	44
Q_CODE		equ	16			; struct Quad, 28 bytes
Q_TEXTURE	equ	18
Q_UV		equ	20
T_LOOK		equ	4			; struct Texture, 32 bytes
T_U0		equ	8
T_V0		equ	9
T_U1		equ	10
T_V1		equ	11
T_NEXT		equ	12
T_NUMBER	equ	14
T_HOLES		equ	16
T_WAITS		equ	18
T_CHECKED	equ	20
T_MADE		equ	22
MOST_QUADS	equ	1390			; gpu.h
MOST_ROWS	equ	40000			; gpu.c
SOFT_AREA	equ	600

; u32 list_skip(u32 at): the first packet that is not empty, or the last one
list_skip
	movem.l	d2-d3,-(sp)
	move.l	3*4(sp),a0
	move.l	#$800000,d2
.next	move.l	#$1ffffc,d1
	moveq	#-1,d3				; 524,288 empty ones: does it go round?
.empty
	rept	8
	move.l	(a0),d0
	cmp.l	d2,d0
	bhs.s	.found
	and.l	d1,d0
	move.l	d0,a0
	endr
	dbra	d3,.empty
	move.l	a0,-(sp)
	jsr	list_mend
	move.l	(sp)+,a0
	bra.s	.next
.found	move.l	a0,d0
	bset	#31,d0
	movem.l	(sp)+,d2-d3
	rts

; u32 list_pass(u32 at): the same, but goes past polygons and rectangles as well
list_pass
	movem.l	d2-d5/a2-a3,-(sp)
	move.l	4+6*4(sp),a3
	move.l	#$1ffffc,d1
	move.l	#$800000,d2
	lea	.length(pc),a2
	moveq	#-1,d4				; 65,536 of them, or
.next	moveq	#-1,d5				; 262,144 empty ones: does it go round?
.empty
	rept	4
	move.l	(a3),d0
	cmp.l	d2,d0
	bhs.s	.found
	and.l	d1,d0
	move.l	d0,a3
	endr
	dbra	d5,.empty
.round	jsr	list_mend
	move.l	#$1ffffc,d1
	moveq	#-1,d4
	bra.s	.next
.found	btst	#23,d0				; the last one is for the caller
	bne.s	.out
	moveq	#0,d3
	move.b	4(a3),d3
	subi.b	#$20,d3
	cmpi.b	#$60,d3
	bhs.s	.out				; none of $20 to $7f
	lsr.b	#2,d3
	move.b	(a2,d3.w),d3
	rol.l	#8,d0
	cmp.b	d3,d0
	bne.s	.out
	move.l	(a3),d0
	and.l	d1,d0
	move.l	d0,a3
	dbra	d4,.empty
	bra.s	.round
.out	move.l	a3,d0
	bset	#31,d0
	movem.l	(sp)+,d2-d5/a2-a3
	rts
; how long each four of the commands $20 to $7f are; lines, $40 to $5f, are for the caller
.length	dc.b	4,7,5,9,6,9,8,12,0,0,0,0,0,0,0,0
	dc.b	3,4,2,3,2,3,2,3
	cnop	0,4

; void list_clear(u32 at, u32 n): n empty packets from there downwards, each to the next one, and the last one ends
list_clear
	move.l	4(sp),a0
	move.l	a0,d1
	andi.l	#$1fffff,d1
	addq.l	#4,a0
	subq.l	#4,d1
	move.l	8(sp),d0
	subq.l	#1,d0
	move.l	d2,-(sp)
	move.l	d0,d2
	lsr.l	#3,d2
	beq.s	.few
.eight
	rept	8
	move.l	d1,-(a0)
	subq.l	#4,d1
	endr
	subq.l	#1,d2
	bne.s	.eight
.few	andi.w	#7,d0
	beq.s	.end
.one	move.l	d1,-(a0)
	subq.l	#4,d1
	subq.w	#1,d0
	bne.s	.one
.end	move.l	#$ffffff,-(a0)
	move.l	(sp)+,d2
	rts

; u32 list_walk(u32 at): to the first packet that is something else, or to the end, 0
list_walk
	movem.l	d2-d7/a2-a6,-(sp)
	lea	front,a4
	move.l	4+11*4(sp),a3
.next	move.l	#$1ffffc,d7
	move.l	#$800000,d6
	moveq	#-1,d5				; 262,144 empty ones: does it go round?
.empty
	rept	4				; most are empty
	move.l	(a3),d0
	cmp.l	d6,d0
	bhs.s	.other
	and.l	d7,d0
	move.l	d0,a3
	endr
	dbra	d5,.empty
.round	jsr	list_mend
	bra.s	.next
.other	rol.l	#8,d0
	tst.b	d0
	beq.s	.end				; empty, and the last one
	moveq	#0,d1
	move.b	4(a3),d1
	subi.b	#$20,d1
	cmpi.b	#$20,d1
	bhs.s	.not
	cmp.b	.length(pc,d1.w),d0
	bne.s	.not
	bsr.s	list_polygon
	move.l	(a3),d0
	btst	#23,d0
	bne.s	.end
	andi.l	#$1ffffc,d0
	move.l	d0,a3
	subq.w	#1,list_walked			; or 65,536 polygons that all lie outside
	bne.s	.next
	bra.s	.round
.not	move.l	a3,d0
	bra.s	.out
.end	moveq	#0,d0
.out	movem.l	(sp)+,d2-d7/a2-a6
	rts
.length	dc.b	4,4,4,4,7,7,7,7,5,5,5,5,9,9,9,9
	dc.b	6,6,6,6,9,9,9,9,8,8,8,8,12,12,12,12

; void list_one(u32 at): the polygon there
list_one
	movem.l	d2-d7/a2-a6,-(sp)
	lea	front,a4
	move.l	4+11*4(sp),a3
	bsr.s	list_polygon
	movem.l	(sp)+,d2-d7/a2-a6
	rts

; The byte at 4(a3): bit 0 texels as they are, 1 mixes, 2 texture, 3 four corners, 4 a colour per corner
list_polygon
	tst.l	F_LOOSE(a4)
	bne	.aim
.aimed	move.b	4(a3),d1
	btst	#2,d1
	beq.s	.mode
	moveq	#20,d0
	btst	#4,d1
	beq.s	.flat
	moveq	#24,d0
.flat	move.w	(a3,d0.w),d0			; its page
	andi.w	#$1ff,d0
	move.w	F_MODE+2(a4),d2
	andi.w	#$f600,d2
	or.w	d0,d2
	move.w	d2,F_MODE+2(a4)
.mode	move.l	F_QUADS(a4),d0
	beq	.surface
	cmpi.l	#MOST_QUADS,d0
	bhs	.surface
	cmpi.l	#MOST_ROWS,F_ROWS(a4)
	bhi	.surface
	addq.l	#1,F_QUADS(a4)
	moveq	#1,d2
	move.l	d2,F_UNFINISHED(a4)
	move.l	d0,d2
	lsl.l	#3,d0
	sub.l	d2,d0
	lea	quad,a1
	lea	(a1,d0.l*4),a1
.have	move.l	a1,-(sp)
	move.l	F_TARGET(a4),a2
	move.w	F_X+2(a4),d6
	sub.w	P_X+2(a2),d6
	move.w	F_Y+2(a4),d7
	sub.w	P_Y+2(a2),d7
	add.w	P_TOP+2(a2),d7
	moveq	#4,d0				; from one corner to the next
	and.w	d1,d0
	addq.w	#4,d0
	btst	#4,d1
	beq.s	.step
	addq.w	#4,d0
.step	move.w	d0,a6
	lea	12(a1),a4
	btst	#3,d1
	beq.s	.three
	addq.l	#4,a4
.three	lea	8(a3),a0
	move.w	#9999,d2			; left, right, top, bottom
	move.w	#-9999,d3
	move.w	d2,d4
	move.w	d3,d5
	btst	#1,P_STILL+3(a2)
	bne	.high
	lea	across,a2
.corner	move.l	(a0),d0
	adda.l	a6,a0
	bfexts	d0{5:11},d1
	bfexts	d0{21:11},d0
	add.w	d7,d1
	add.w	d6,d0
	cmp.w	d2,d0
	bge.s	.a
	move.w	d0,d2
.a	cmp.w	d3,d0
	ble.s	.b
	move.w	d0,d3
.b	cmp.w	d4,d1
	bge.s	.c
	move.w	d1,d4
.c	cmp.w	d5,d1
	ble.s	.d
	move.w	d1,d5
.d	andi.w	#2047,d0
	lsl.w	#4,d1
	move.w	(a2,d0.w*2),(a1)+
	move.w	d1,(a1)+
	cmpa.l	a4,a1
	bne.s	.corner
.placed	lea	front,a4
	move.l	F_TARGET(a4),a2
	cmpi.w	#1023,d3
	bgt	.far
	cmpi.w	#-1024,d2
	blt	.far
	cmp.w	P_W+2(a2),d2
	bge	.none
	tst.w	d3
	ble	.none
	sub.w	d2,d3				; how wide
	cmpi.w	#1023,d3
	bgt	.far
	move.w	P_TOP+2(a2),d0
	sub.w	d0,d4
	sub.w	d0,d5
	ble	.none
	move.w	P_H+2(a2),d0
	cmp.w	d0,d4
	bge	.none
	move.w	d5,d6
	sub.w	d4,d6				; how high
	cmpi.w	#511,d6
	bgt	.far
	cmp.w	d0,d5
	ble.s	.in
	move.w	d0,d5
.in	tst.w	d4
	bpl.s	.below
	moveq	#0,d4
.below	sub.w	d4,d5
	ext.l	d5
	move.l	F_ROWS(a4),d0
	move.l	d0,F_BEFORE(a4)
	add.l	d5,d0
	move.l	d0,F_ROWS(a4)
	move.l	(sp)+,a1
	move.b	4(a3),d2
	move.w	#$3000,d0
	btst	#3,d2
	bne.s	.four
	move.w	#$1000,d0
	move.l	8(a1),12(a1)
.four	or.w	F_SKEW+2(a4),d0
	move.w	d0,Q_CODE(a1)
	btst	#2,d2
	beq	.plain

	; light that changes across it, by two steps at least, where that is large enough to be seen
	moveq	#$13,d0
	and.b	d2,d0
	cmpi.b	#$10,d0
	bne.s	.one_light
	mulu.w	d6,d3
	cmpi.l	#SOFT_AREA,d3
	blo.s	.one_light
	move.l	4(a3),d1
	move.l	16(a3),d0
	eor.l	d1,d0
	move.l	28(a3),d3
	eor.l	d1,d3
	or.l	d3,d0
	btst	#3,d2
	beq.s	.differ
	move.l	40(a3),d3
	eor.l	d1,d3
	or.l	d3,d0
.differ	andi.l	#$e0e0e0,d0
	beq.s	.one_light
	pea	4(a3)
	move.l	a1,-(sp)
	jsr	soft_textured
	move.l	(sp)+,a1
	addq.l	#4,sp
	tst.l	d0
	bne	.over
	move.b	4(a3),d2
.one_light

	; its light: 1/8 per 16 of a colour, or of the mean of the corners'
	move.l	#(8<<10)+(8<<5)+8,d7
	btst	#0,d2
	bne	.lit
	move.l	4(a3),d0
	btst	#4,d2
	beq.s	.light
	btst	#3,d2
	beq.s	.mean3
	move.l	#$fcfcfc,d4
	and.l	d4,d0
	move.l	16(a3),d1
	and.l	d4,d1
	add.l	d1,d0
	move.l	28(a3),d1
	and.l	d4,d1
	add.l	d1,d0
	move.l	40(a3),d1
	and.l	d4,d1
	add.l	d1,d0
	lsr.l	#2,d0
	bra.s	.light
.mean3	move.l	#$ff00ff,d4
	move.l	d0,d1
	and.l	d4,d0				; two of three at once
	sub.l	d0,d1
	move.l	16(a3),d3
	move.l	d3,d5
	and.l	d4,d3
	sub.l	d3,d5
	add.l	d3,d0
	add.l	d5,d1
	move.l	28(a3),d3
	move.l	d3,d5
	and.l	d4,d3
	sub.l	d3,d5
	add.l	d3,d0
	add.l	d5,d1
	and.l	#$ffffff,d1			; without the first one's command
	move.l	d0,d3				; * 85 / 256
	lsl.l	#2,d3
	add.l	d3,d0
	move.l	d0,d3
	lsl.l	#4,d3
	add.l	d3,d0
	lsr.l	#8,d0
	and.l	d4,d0
	move.l	d1,d3
	lsl.l	#2,d3
	add.l	d3,d1
	move.l	d1,d3
	lsl.l	#4,d3
	add.l	d3,d1
	lsr.l	#8,d1
	move.w	d1,d3
	andi.w	#$ff00,d3
	or.w	d3,d0
.light	moveq	#31,d4
	move.l	d0,d7
	andi.l	#$ff00ff,d7
	addi.l	#$80008,d7
	lsr.l	#4,d7
	move.l	d7,d1
	swap	d1
	and.w	d4,d1				; blue
	and.l	d4,d7				; red
	lsr.w	#8,d0
	addq.w	#8,d0
	lsr.w	#4,d0
	lsl.w	#5,d1
	or.w	d0,d1
	lsl.w	#5,d1
	or.w	d1,d7

	; where its texels are
.lit	lea	12(a3),a0
	lea	Q_UV(a1),a2
	move.l	(a0),d6
	andi.l	#$7fff0000,d6			; its colours' place
	move.w	#2,d6
	btst	#3,d2
	beq.s	.texel3
	addq.w	#1,d6
.texel3	moveq	#-1,d1				; from U, V
	moveq	#0,d2				; to
	moveq	#-1,d4
	moveq	#0,d5
.texel	move.w	2(a0),d0
	adda.l	a6,a0
	cmp.b	d1,d0
	bhs.s	.e
	move.b	d0,d1
.e	cmp.b	d2,d0
	bls.s	.f
	move.b	d0,d2
.f	ror.w	#8,d0
	cmp.b	d4,d0
	bhs.s	.g
	move.b	d0,d4
.g	cmp.b	d5,d0
	bls.s	.h
	move.b	d0,d5
.h	move.w	d0,(a2)+
	dbra	d6,.texel
	move.b	4(a3),d3
	btst	#3,d3
	bne.s	.all
	move.w	d0,(a2)
.all	btst	#1,d3
	bne	.textured
	tst.l	F_WINDOWED(a4)
	bne	.textured
	moveq	#0,d0				; a large one may have to wait
	move.b	d5,d0
	sub.b	d4,d0
	moveq	#0,d3
	move.b	d2,d3
	sub.b	d1,d3
	mulu.w	d3,d0
	cmpi.l	#2000,d0
	bhs	.textured
	move.w	F_MODE+2(a4),d6
	andi.w	#$19f,d6
	btst	#8,d6				; no palette
	beq.s	.coloured
	andi.l	#$ffff,d6

	; do we have them?  gpu.c's chain() and textured()
.coloured
	move.w	d7,d0
	mulu.w	#37,d0
	move.l	d0,d3
	lsr.l	#8,d3
	lsr.l	#2,d3
	eor.w	d3,d0
	eor.w	d6,d0
	move.l	d6,d3
	lsr.l	#8,d3
	lsr.l	#5,d3
	eor.w	d3,d0
	move.w	d4,d3
	andi.w	#$e0,d3
	lsl.w	#2,d3
	eor.w	d3,d0
	move.w	d1,d3
	andi.w	#$e0,d3
	lsr.w	#1,d3
	eor.w	d3,d0
	andi.w	#1023,d0
	lea	hash,a0
	lea	texture,a2
	moveq	#0,d3
	move.w	(a0,d0.w*2),d3
	beq.s	.absent
.chain	lsl.l	#5,d3
	lea	(a2,d3.l),a0
	cmp.l	(a0),d6
	bne.s	.no
	cmp.l	T_LOOK(a0),d7
	bne.s	.no
	cmp.b	T_U0(a0),d1
	blo.s	.no
	cmp.b	T_V0(a0),d4
	blo.s	.no
	cmp.b	T_U1(a0),d2
	bhi.s	.no
	cmp.b	T_V1(a0),d5
	bls.s	.found
.no	moveq	#0,d3
	move.w	T_NEXT(a0),d3
	bne.s	.chain
.absent	move.l	#$103,d0			; gpu.c need not look for it again
	bra.s	.make
.found	tst.b	T_WAITS(a0)
	bne.s	.textured
	move.l	F_SERIAL(a4),d3			; nothing has been loaded since?
	cmp.l	T_MADE(a0),d3
	bne.s	.textured
	move.w	F_PICTURE+2(a4),T_CHECKED(a0)	; this picture needs it
	move.w	T_NUMBER(a0),Q_TEXTURE(a1)
	tst.b	T_HOLES(a0)
	beq.s	.over
	ori.w	#$800,Q_CODE(a1)
.over	clr.l	F_UNFINISHED(a4)
	rts

.textured
	moveq	#3,d0
.make	moveq	#0,d1
	move.b	4(a3),d2
	btst	#3,d2
	beq.s	.n
	addq.l	#1,d0
.n	btst	#1,d2
	beq.s	.mixes
	moveq	#1,d1
.mixes	move.l	d0,-(sp)
	move.l	d1,-(sp)
	move.l	d7,-(sp)
	move.l	12(a3),d0
	andi.l	#$7fff0000,d0
	move.w	F_MODE+2(a4),d0
	andi.w	#$1ff,d0
	move.l	d0,-(sp)
	move.l	a1,-(sp)
	jsr	finish_textured
	lea	20(sp),sp
	clr.l	F_UNFINISHED(a4)
	rts
.plain	mulu.w	d6,d3
	move.l	d3,-(sp)
	pea	4(a3)
	move.l	a1,-(sp)
	jsr	polygon_plain
	lea	12(sp),sp
	clr.l	F_UNFINISHED(a4)
	rts
.high	move.l	a3,-(sp)			; a page of 480 lines has every second one: gpu.c's row()
	move.w	P_TOP+2(a2),a3
	addq.w	#1,a3
	lea	across,a2
.half	move.l	(a0),d0
	adda.l	a6,a0
	bfexts	d0{5:11},d1
	bfexts	d0{21:11},d0
	add.w	d7,d1
	add.w	d6,d0
	cmp.w	d2,d0
	bge.s	.he
	move.w	d0,d2
.he	cmp.w	d3,d0
	ble.s	.hf
	move.w	d0,d3
.hf	cmp.w	d4,d1
	bge.s	.hg
	move.w	d1,d4
.hg	cmp.w	d5,d1
	ble.s	.hh
	move.w	d1,d5
.hh	andi.w	#2047,d0
	add.w	a3,d1
	andi.w	#-2,d1
	lsl.w	#3,d1
	move.w	(a2,d0.w*2),(a1)+
	move.w	d1,(a1)+
	cmpa.l	a4,a1
	bne.s	.half
	move.l	(sp)+,a3
	bra	.placed
.far	addq.l	#4,sp
	subq.l	#1,F_QUADS(a4)
	clr.l	F_UNFINISHED(a4)
	pea	4(a3)
	jsr	polygon
	addq.l	#4,sp
	clr.l	F_UNFINISHED(a4)
	rts
.none	addq.l	#4,sp
	subq.l	#1,F_QUADS(a4)
	clr.l	F_UNFINISHED(a4)
	rts
.aim	jsr	aim
	bra	.aimed
.surface
	jsr	surface
	move.l	d0,a1
	move.b	4(a3),d1
	bra	.have
