; -----------------------------------------------------------------------------
; Geometry commands that the 68030 does itself, as short as the instruction cache likes them.  Included by port.s behind gte.s.
; What does not fit 32 bits goes to gte.c's version (the names with _c), which begins anew: nothing it reads has changed by then.
; They are C functions: d0, d1, a0, a1 are free.
; -----------------------------------------------------------------------------
	xref	gte_nclip_c,gte_mvmva_c,gte_avsz3_c,gte_avsz4_c,gte_gpf_c
	xdef	gte_nclip,gte_mvmva,gte_avsz3,gte_avsz4,gte_gpf
	ifd	TEST
	xref	test_count
	endc
G_FLAG	equ	31*4

	cnop	0,16
; MAC0 = (x1 - x0) (y2 - y0) - (x2 - x0) (y1 - y0)
gte_nclip
	tst.b	gte_crossed			; the DSP has done it with the corners
	bne.s	.has
	movem.l	d2-d5,-(sp)
	movem.w	gte_data+12*4,d0-d5		; y0 x0 y1 x1 y2 x2
	sub.w	d1,d3
	bvs.s	.wide
	sub.w	d1,d5
	bvs.s	.wide
	sub.w	d0,d2
	bvs.s	.wide
	sub.w	d0,d4
	bvs.s	.wide
	muls.w	d3,d4
	muls.w	d5,d2
	sub.l	d2,d4
	bvs.s	.wide
	move.l	d4,gte_data+24*4
	movem.l	(sp)+,d2-d5
.has	and.b	#$fe,gte_stale
	clr.l	gte_control+G_FLAG
	ifd	TEST
	addq.l	#1,test_count+2*4
	endc
	rts
.wide	movem.l	(sp)+,d2-d5
	jmp	gte_nclip_c

	cnop	0,16
; MAC0 = ZSF3 (SZ1 + SZ2 + SZ3), OTZ = MAC0 / 4096
gte_avsz3
	move.l	gte_data+17*4,d0
	move.w	gte_control+29*4+2,d1
	lea	gte_avsz3_c,a1
	bra.s	gte_average
gte_avsz4
	movem.l	gte_data+16*4,d0-d1
	add.l	d1,d0
	move.w	gte_control+30*4+2,d1
	lea	gte_avsz4_c,a1
gte_average
	add.l	gte_data+18*4,d0
	add.l	gte_data+19*4,d0
	ext.l	d1
	muls.l	d1,d0
	bvs.s	.wide
	move.l	d0,gte_data+24*4
	bmi.s	.wide
	moveq	#12,d1
	lsr.l	d1,d0
	cmp.l	#$ffff,d0
	bhi.s	.wide
	move.l	d0,gte_data+7*4
	and.b	#$fe,gte_stale
	sf	gte_crossed
	clr.l	gte_control+G_FLAG
	rts
.wide	jmp	(a1)

	cnop	0,16
; MAC1 to 3 = IR0 IR1 to 3 (/ 4096), IR1 to 3 from these, and a colour of a sixteenth of them
gte_gpf
	moveq	#6,d0
	and.b	gte_stale,d0
	bne	.other				; the DSP has some of them
	move.l	4(sp),d0
	movem.l	d2-d7/a2,-(sp)
	moveq	#0,d3
	btst	#19,d0
	beq.s	.whole
	moveq	#12,d3
.whole	moveq	#0,d4
	btst	#10,d0
	bne.s	.low
	move.w	#$8000,d4			; or nothing below 0
	ext.l	d4
.low	move.w	gte_data+8*4+2,d7
	lea	gte_data+9*4,a0
	lea	gte_data+25*4,a1
	moveq	#0,d1
	move.l	#1<<24,d5
	moveq	#2,d2
.next	move.w	2(a0),d0
	muls.w	d7,d0
	asr.l	d3,d0
	move.l	d0,(a1)+
	move.l	d0,a2
	asr.l	#4,d0
	cmp.l	#255,d0
	bhi.s	.clip
.tint	move.b	d0,d6
	ror.l	#8,d6
	move.l	a2,d0
	cmp.l	d4,d0
	blt.s	.under
	cmp.l	#$7fff,d0
	bgt.s	.high
.put	move.l	d0,(a0)+
	lsr.l	#1,d5
	dbra	d2,.next
	move.b	gte_data+6*4,d6
	ror.l	#8,d6
	lea	gte_data+20*4,a0
	move.l	4(a0),(a0)+
	move.l	4(a0),(a0)+
	move.l	d6,(a0)
	move.l	d1,d0
	and.l	#$1800000,d0
	beq.s	.fine
	bset	#31,d1
.fine	move.l	d1,gte_control+G_FLAG
	movem.l	(sp)+,d2-d7/a2
	rts
.clip	tst.l	d0
	spl	d0
	move.l	d5,-(sp)
	lsr.l	#3,d5
	or.l	d5,d1
	move.l	(sp)+,d5
	bra.s	.tint
.under	move.l	d4,d0
	or.l	d5,d1
	bra.s	.put
.high	move.l	#$7fff,d0
	or.l	d5,d1
	bra.s	.put
.other	jmp	gte_gpf_c

; One row: MAC = T + (a x + b y + c z >> 12).  A0 = the matrix, A1 = T, A2 = where MAC1 to 3 go
ROW	macro
	move.w	d5,d0
	muls.w	\1(a0),d0
	move.w	d6,d1
	muls.w	\2(a0),d1
	add.l	d1,d0
	bvs	.wide
	move.w	d7,d1
	muls.w	\3(a0),d1
	add.l	d1,d0
	bvs	.wide
	asr.l	d2,d0
	add.l	(a1)+,d0
	bvs	.wide
	move.l	d0,(a2)+
	endm

	cnop	0,16
; MVMVA with any of the three matrices, vectors and translations, the products divided by 4096
gte_mvmva
	move.l	4(sp),d0
	movem.l	d2-d7/a2,-(sp)
	move.l	d0,d2
	btst	#19,d0
	beq	.other
	swap	d0				; bits 17 and 18: the matrix
	moveq	#6,d1
	and.w	d1,d0
	cmp.w	d1,d0
	beq	.other
	lsl.w	#4,d0
	lea	gte_control,a0
	add.w	d0,a0
	move.l	d2,d1				; bits 15 and 16: the vector, 3 = IR1 to 3
	add.l	d1,d1
	swap	d1
	and.w	#3,d1
	cmp.w	#3,d1
	beq.s	.ir
	and.b	#$fd,gte_stale
	lea	gte_data,a2
	movem.w	(a2,d1.w*8),d3-d6		; y x - z
	move.w	d6,d7
	move.w	d4,d5
	move.w	d3,d6
	bra.s	.has
.ir	btst	#1,gte_stale
	beq.s	.old
	movem.l	d2/a0-a1,-(sp)
	jsr	gte_rest
	movem.l	(sp)+,d2/a0-a1
.old	move.w	gte_data+9*4+2,d5
	move.w	gte_data+10*4+2,d6
	move.w	gte_data+11*4+2,d7
.has	move.w	d2,d0				; bits 13 and 14: the translation, 3 = none
	lsr.w	#8,d0
	and.w	#$60,d0
	lea	gte_none(pc),a1
	cmp.w	#$60,d0
	beq.s	.none
	lea	gte_control+5*4,a1
	add.w	d0,a1
.none	move.w	d2,d4				; bit 10: nothing below 0
	lea	gte_data+25*4,a2
	moveq	#12,d2
	ROW	2,0,6
	ROW	4,10,8
	ROW	14,12,18
	lea	gte_data+25*4,a0		; and IR1 to 3
	lea	gte_data+9*4,a1
	move.l	#$7fff,d3
	moveq	#0,d6
	btst	#10,d4
	bne.s	.low
	move.w	#$8000,d6
	ext.l	d6
.low	moveq	#0,d1
	move.l	#1<<24,d5
	moveq	#2,d7
.limit	move.l	(a0)+,d0
	cmp.l	d3,d0
	bgt.s	.high
	cmp.l	d6,d0
	blt.s	.under
.put	move.l	d0,(a1)+
	lsr.l	#1,d5
	dbra	d7,.limit
	move.l	d1,d0
	and.l	#$1800000,d0
	beq.s	.fine
	bset	#31,d1
.fine	move.l	d1,gte_control+G_FLAG
	ifd	TEST
	addq.l	#1,test_count+3*4
	endc
	movem.l	(sp)+,d2-d7/a2
	rts
.high	move.l	d3,d0
	or.l	d5,d1
	bra.s	.put
.under	move.l	d6,d0
	or.l	d5,d1
	bra.s	.put
.wide
.other	movem.l	(sp)+,d2-d7/a2
	jmp	gte_mvmva_c
gte_none
	dc.l	0,0,0
