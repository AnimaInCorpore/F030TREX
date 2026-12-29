; -----------------------------------------------------------------------------
; What gpu.c does to pixels in great numbers, included by port.s.  runtime/pixels.c
; says the same in C and compares both (-DTEST_PIXELS).  Every loop fits into the
; instruction cache.  Called from C: D0, D1, A0 and A1 are free.
; -----------------------------------------------------------------------------
	xref	light_red,light_green,light_blue,screen_of
	xdef	swap_row,light_row,same_row,screen_row,make_pairs,unpack_4,unpack_4_few,unpack_8

; void swap_row(void *to, const void *from, u32 longs): two pixels, the first of which
; is the lower half in the program's memory and the upper one in the video memory
swap_row
	move.l	4(sp),a1
	move.l	8(sp),a0
	move.l	12(sp),d1
	lsr.l	#1,d1
	bcc.s	.two
	move.l	(a0)+,d0
	swap	d0
	move.l	d0,(a1)+
.two	lsr.l	#1,d1
	bcc.s	.next
	rept	2
	move.l	(a0)+,d0
	swap	d0
	move.l	d0,(a1)+
	endr
	bra.s	.next
.four	rept	4
	move.l	(a0)+,d0
	swap	d0
	move.l	d0,(a1)+
	endr
.next	dbra	d1,.four
	rts

; u32 light_row(u16 *to, const u16 *from, u32 n, u32 look): colours of the original
; to screen words in that light (gpu.c, screen_word).  Bit 0 of what comes back: one
; of them shows nothing; bit 1: one of them mixes
light_row
	movem.l	d2-d6/a2-a4,-(sp)
	move.l	36+8(sp),d6
	move.l	36+12(sp),d0
	moveq	#31,d3
	moveq	#0,d1
	move.b	d0,d1
	and.b	d3,d1
	lsl.w	#6,d1
	lea	light_red,a2
	adda.l	d1,a2
	lsr.l	#5,d0
	move.b	d0,d1
	and.w	d3,d1
	lsl.w	#6,d1
	lea	light_green,a3
	adda.l	d1,a3
	lsr.l	#5,d0
	move.b	d0,d1
	and.w	d3,d1
	lsl.w	#6,d1
	lea	light_blue,a4
	adda.l	d1,a4
	lsr.l	#5,d0
	andi.w	#3,d0
	move.w	d0,-(sp)			; mixes: a second pass
	move.l	38+0(sp),a1
	move.l	38+4(sp),a0
	moveq	#0,d4				; all of them
	moveq	#0,d5
	bra.s	.colour
.none	moveq	#1,d5
	move.w	d0,(a1)+
	subq.l	#1,d6
	beq.s	.done
.colour	move.w	(a0)+,d0
	beq.s	.none
	or.w	d0,d4
	move.w	d0,d1
	and.w	d3,d1
	move.w	(a2,d1.w*2),d2
	lsr.w	#5,d0
	move.w	d0,d1
	and.w	d3,d1
	or.w	(a3,d1.w*2),d2
	lsr.w	#5,d0
	and.w	d3,d0
	or.w	(a4,d0.w*2),d2
	beq.s	.black
.put	move.w	d2,(a1)+
	subq.l	#1,d6
	bne.s	.colour
.done	tst.w	d4
	bpl.s	.solid
	addq.l	#2,d5
.solid	move.w	(sp)+,d3
	beq.s	.over
	move.w	#$7bef,d2
	subq.w	#1,d3
	beq.s	.shift
	move.w	#$39e7,d2
.shift	addq.w	#1,d3				; by one or two bits
	move.l	36(sp),a1
	move.l	36+8(sp),d6
	bra.s	.next_less
.less	move.w	(a1),d0
	beq.s	.nothing
	lsr.w	d3,d0
	and.w	d2,d0
	bne.s	.nothing
	moveq	#$20,d0
.nothing
	move.w	d0,(a1)+
	subq.l	#1,d6
.next_less
	bne.s	.less
.over	move.l	d5,d0
	movem.l	(sp)+,d2-d6/a2-a4
	rts
.black	moveq	#$20,d2
	bra.s	.put

; u32 same_row(u16 *to, const u16 *from, u32 n): as light_row, in plain light
same_row
	movem.l	d2-d4/a2,-(sp)
	move.l	20(sp),a1
	move.l	24(sp),a0
	move.l	28(sp),d3
	lea	screen_of,a2
	moveq	#0,d0
	moveq	#0,d1
	moveq	#0,d4
.colour	move.w	(a0)+,d0
	beq.s	.none
	or.w	d0,d1
	move.w	(a2,d0.l*2),(a1)+
	subq.l	#1,d3
	bne.s	.colour
	bra.s	.done
.none	moveq	#1,d4
	move.w	d0,(a1)+
	subq.l	#1,d3
	bne.s	.colour
.done	tst.w	d1
	bpl.s	.solid
	addq.l	#2,d4
.solid	move.l	d4,d0
	movem.l	(sp)+,d2-d4/a2
	rts

; void screen_row(u16 *to, const u16 *from, const u16 *offsets): a row of a page out of
; the video memory, WIDTH pixels at these offsets in bytes
screen_row
	movem.l	d2-d3/a2-a3,-(sp)
	move.l	20(sp),a1
	move.l	24(sp),a0
	move.l	28(sp),a2
	lea	screen_of,a3
	moveq	#0,d0
	moveq	#WIDTH/4-1,d3
.four	rept	2
	move.w	(a2)+,d1
	move.w	(a0,d1.w),d0
	move.w	(a3,d0.l*2),d2
	swap	d2
	move.w	(a2)+,d1
	move.w	(a0,d1.w),d0
	move.w	(a3,d0.l*2),d2
	move.l	d2,(a1)+
	endr
	dbra	d3,.four
	movem.l	(sp)+,d2-d3/a2-a3
	rts

; void make_pairs(u32 *pair, const u16 *palette): for each byte of a texture with 16
; colours its two texels, the lower half's first
make_pairs
	movem.l	d2-d7/a2-a4,-(sp)
	move.l	40(sp),a1
	move.l	44(sp),a0
	move.l	a0,a2				; the first texels, 0 to 7
	bsr.s	.half
	lea	-1024+32(a1),a1
	bsr.s	.half				; and 8 to 15
	movem.l	(sp)+,d2-d7/a2-a4
	rts
.half	movem.w	(a2)+,d0-d7
	swap	d0
	swap	d1
	swap	d2
	swap	d3
	swap	d4
	swap	d5
	swap	d6
	swap	d7
	move.l	a0,a3				; the second one
	lea	1024(a1),a4
.row	move.w	(a3)+,d0
	move.w	d0,d1
	move.w	d0,d2
	move.w	d0,d3
	move.w	d0,d4
	move.w	d0,d5
	move.w	d0,d6
	move.w	d0,d7
	movem.l	d0-d7,(a1)
	lea	64(a1),a1
	cmpa.l	a4,a1
	blo.s	.row
	rts

; void unpack_4(u16 *to, const u16 *from, const u32 *pair, u32 n, u32 rows): N words of
; four texels in each row
unpack_4
	movem.l	d2-d6/a2,-(sp)
	movem.l	28(sp),a0-a2
	exg	a0,a1				; A0 = from, A1 = to
	movem.l	28+12(sp),d3-d4
	moveq	#0,d0
	moveq	#0,d1
	move.l	#512,d5
	move.l	d3,d2
	lsl.l	#3,d2
	sub.l	d2,d5
	move.l	#2048,d6
	sub.l	d3,d6
	sub.l	d3,d6
	subq.w	#1,d3
	bra.s	.next
.row	move.w	d3,d2
.word	move.w	(a0)+,d0
	move.b	d0,d1
	lsr.w	#8,d0
	move.l	(a2,d1.w*4),(a1)+
	move.l	(a2,d0.w*4),(a1)+
	dbra	d2,.word
	adda.l	d5,a1
	adda.l	d6,a0
.next	dbra	d4,.row
	movem.l	(sp)+,d2-d6/a2
	rts
; The same without pairs: ..., const u16 *palette, ...
unpack_4_few
	movem.l	d2-d7/a2,-(sp)
	movem.l	32(sp),a0-a2
	exg	a0,a1
	movem.l	32+12(sp),d3-d4
	move.l	#512,d5
	move.l	d3,d2
	lsl.l	#3,d2
	sub.l	d2,d5
	move.l	#2048,d6
	sub.l	d3,d6
	sub.l	d3,d6
	subq.w	#1,d3
	moveq	#15,d7
	bra.s	.next
.row	move.w	d3,d2
.word	move.w	(a0)+,d0
	rept	3
	move.w	d0,d1
	and.w	d7,d1
	move.w	(a2,d1.w*2),(a1)+
	lsr.w	#4,d0
	endr
	move.w	(a2,d0.w*2),(a1)+
	dbra	d2,.word
	adda.l	d5,a1
	adda.l	d6,a0
.next	dbra	d4,.row
	movem.l	(sp)+,d2-d7/a2
	rts

; void unpack_8(u16 *to, const u16 *from, const u16 *palette, u32 n, u32 rows): N words
; of two texels in each row
unpack_8
	movem.l	d2-d7/a2,-(sp)
	movem.l	32(sp),a0-a2
	exg	a0,a1
	movem.l	32+12(sp),d3-d4
	moveq	#0,d0
	moveq	#0,d1
	move.l	#512,d5
	move.l	d3,d2
	lsl.l	#2,d2
	sub.l	d2,d5
	move.l	#2048,d6
	sub.l	d3,d6
	sub.l	d3,d6
	subq.w	#1,d3
	bra.s	.next
.row	move.w	d3,d2
.word	move.w	(a0)+,d0
	move.b	d0,d1
	lsr.w	#8,d0
	move.w	(a2,d1.w*2),d7
	swap	d7
	move.w	(a2,d0.w*2),d7
	move.l	d7,(a1)+
	dbra	d2,.word
	adda.l	d5,a1
	adda.l	d6,a0
.next	dbra	d4,.row
	movem.l	(sp)+,d2-d7/a2
	rts
