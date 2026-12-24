; -----------------------------------------------------------------------------
; The spans of the 640-column picture.  16-bit units, written by ps1_dsp.asm; a
; span or command begins with code<<8 | x, and code is the distance of its
; routine from .pixels in words:
;
;   (SHORT-n)*5 | x      n = 1..SHORT pixels; a texel address V<<8 | U for each
;   C_PAIR-7p, C_ODD-6p  p = 1..4 pairs of pixels, C_ODD after a single one; a
;                        texel address for each pair
;   C_LONG | x           any number of pixels, U and V in steps: -2n, U's fraction
;                        << 8 | U, V in Q8.8
;   C_LONG2 | x          the same in pairs, an odd pixel at the end
;   C_STEP | u           the steps for these: whole texels of U; its fraction << 8
;                        (less 1 if V's step is negative), V's in Q8.8
;   C_BANK | b           CLUT bank of the spans from here on
;   C_ROW | 0            place of the next span: (row * 640 + column) / 4
;   C_TRI | b            a triangle: number * 8, place
;   C_HOLES | b          the same, may have see-through texels
;   C_FILL | x           black: place, pixels
;   C_END | 0            the picture is complete
;
; Spans count their x from the place, and the next one is a row further down.
; Triangles come front to back without the pixels that others hide.  Those with
; see-through texels are left for the end and drawn from back to front.
;
; a0 CLUTs of the page   a1 stream   a2 screen   a3 row   a4 CLUT bank
; a5 texture   a6 .pixels   d0.b code   d1.b x   d5 picture
; stepping: d0 = U's fraction:V, d1.b = U, d2 and d7.b their steps, d6 count
; d3 and d4 clear above the texel's address and the texel
; Only .h_tri, .h_row and .h_fill look how far the DMA is: what comes between two
; of them is shorter than STREAM_AHEAD.
; -----------------------------------------------------------------------------
SHORT	equ	6
LOOP	equ	SHORT*5				; in words, as in ps1_dsp.asm
C_BANK	equ	LOOP+9
C_LONG	equ	LOOP+20
C_TRI	equ	LOOP+74
C_ROW	equ	LOOP+85
C_STEP	equ	LOOP+109
C_ODD	equ	LOOP+136			; - 6 * pairs after the first pixel
C_PAIR	equ	LOOP+164			; - 7 * pairs
C_HOLES	equ	LOOP+173
C_END	equ	LOOP+175
C_FILL	equ	LOOP+177
C_LONG2	equ	LOOP+206
PAIRS	equ	4				; of the longest run sent pair by pair
STREAM_AHEAD	equ	2*2048			; bytes
PIXEL	macro
	move.w	(a1)+,d3
	move.b	(a5,d3.l),d4
	move.w	(a4,d4.l*2),(a2)+
	endm
PAIR	macro					; two pixels of one texel
	move.w	(a1)+,d3
	move.b	(a5,d3.l),d4
	move.w	(a4,d4.l*2),d0
	move.w	d0,(a2)+
	move.w	d0,(a2)+
	endm
STEP	macro
	move.w	d0,d3
	move.b	d1,d3
	add.l	d2,d0
	addx.b	d7,d1
	move.b	(a5,d3.l),d4
	endm
NEXT	macro					; read the code of the next span, go there
	move.w	(a1)+,d0
	move.b	d0,d1
	lea	(a3,d1.l*2),a2
	lsr.w	#8,d0
	jmp	(a6,d0.w*2)
	endm
CODE_AT	macro					; has to be 0 long: a code is its distance
	ds.b	(\1-.pixels)-2*(\2)
	ds.b	2*(\2)-(\1-.pixels)
	endm

draw
	ifd	PS1_SERIAL			; experiment: the CPU's own time
	tst.b	prepared
	bne.s	.serial
	READABLE
.serial	STAMP	3
	ifd	PS1_STREAM			; and one picture's stream in a file
	bsr	dump_stream
	endc
	endc
	move.l	a5,-(sp)
	movec	cacr,d0
	move.l	d0,old_cache
	bsr	cache_off
	move.l	draw_stream,a1
	addq.l	#2,a1				; padding unit
	lea	.pixels(pc),a6
	move.l	#hole_list,hole_end
	move.l	draw_base,d5
	moveq	#0,d0
	moveq	#0,d1
	moveq	#0,d3
	moveq	#0,d4
	clr.l	stream_safe			; nothing received yet
	move.b	prepared,d3
	or.b	bands_read,d3
	beq.s	.building
	move.l	#$7fffffff,stream_safe		; or all of it
.building
	moveq	#0,d3
	bra	.h_row_wait

	cnop	0,256
.pixels	rept	SHORT
	PIXEL
	endr
.span	lea	LINE_BYTES(a3),a3
.next	NEXT
.h_bank	lsl.l	#8,d1
	lea	(a0,d1.l*2),a4
	moveq	#0,d1
	NEXT

.h_long	move.w	(a1)+,d6			; -2n: whole blocks of four, and how
	move.w	(a1)+,d0			; many pixels of the first to skip
	move.b	d0,d1
	swap	d0
	move.w	(a1)+,d0
	moveq	#6,d3
	and.w	d6,d3
	asr.w	#3,d6
	jmp	(.steps,pc,d3.w*8)
.steps	rept	4
	STEP
	move.w	(a4,d4.l*2),(a2)+
	endr
	addq.w	#1,d6
	bne.s	.steps
	moveq	#0,d1
	lea	LINE_BYTES(a3),a3
	NEXT

.h_tri	move.w	(a1)+,d3
	lea	triangle_table,a5
	movem.l	(a5,d3.l),a0/a5
.at	lsl.l	#8,d1
	lea	(a0,d1.l*2),a4
	moveq	#0,d1
.h_row	move.w	(a1)+,d3
	move.l	d5,a3
	lea	(a3,d3.l*8),a3
.h_row_wait
	cmpa.l	stream_safe,a1
	bhi.s	.refill
	NEXT
.refill	bsr	stream_limit
	NEXT

.h_step	move.b	d1,d7
	move.l	(a1)+,d2
	NEXT

	; an odd pixel, then PAIRS-1..1 pairs
.odd
.k	set	1
	rept	PAIRS-1
	PIXEL
	bra.s	.pairs+.k*14
.k	set	.k+1
	endr
.pairs	rept	PAIRS
	PAIR
	endr
.pairs_end
	lea	LINE_BYTES(a3),a3
	NEXT
.h_holes
	dc.w	$6000				; bra.w, whatever the optimizer thinks
	dc.w	.holes-*
.h_end	dc.w	$6000
	dc.w	.end-*

; What the page's last picture left and this one does not cover becomes black.
.h_fill	move.w	(a1)+,d3
	move.l	d5,a2
	lea	(a2,d3.l*8),a2
	lea	(a2,d1.l*2),a2
	move.w	(a1)+,d6			; pixels
	moveq	#0,d1
	lsr.w	#1,d6
	bcc.s	.fill_even
	move.w	d1,(a2)+
.fill_even
	moveq	#7,d0
	and.w	d6,d0
	neg.w	d0
	lsr.w	#3,d6
	jmp	(.fill_end,pc,d0.w*2)
.fill_eight
	rept	8
	move.l	d1,(a2)+
	endr
.fill_end
	dbra	d6,.fill_eight
	bra	.h_row_wait			; there may be hundreds of them
.h_long2
	move.w	(a1)+,d6			; -2 * pairs, and 1 if a pixel comes first
	asr.w	#1,d6
	bcc.s	.long2_even
	PIXEL
.long2_even
	move.w	(a1)+,d0
	move.b	d0,d1
	swap	d0
	move.w	(a1)+,d0
	asr.w	#1,d6				; two pairs a time
	bcs.s	.two_half
.two	STEP
	move.w	(a4,d4.l*2),d3
	move.w	d3,(a2)+
	move.w	d3,(a2)+
.two_half
	STEP
	move.w	(a4,d4.l*2),d3
	move.w	d3,(a2)+
	move.w	d3,(a2)+
	addq.w	#1,d6
	bne.s	.two
	moveq	#0,d1
	bra	.span

; A triangle that may hold see-through texels: pass over it for now.
.holes	move.l	hole_end,a2
	move.l	a1,(a2)+
	move.l	a2,hole_end
	addq.l	#4,a1				; number, place
.pass	cmpa.l	stream_safe,a1
	bls.s	.pass_ready
	bsr	stream_limit
.pass_ready
	moveq	#0,d0
	move.w	(a1)+,d0
	lsr.w	#8,d0
	cmpi.w	#SHORT*5,d0
	bhs.s	.pass_code
	divu.w	#5,d0
	neg.w	d0
	lea	(SHORT*2,a1,d0.w*2),a1
	bra.s	.pass
.pass_code
	cmpi.w	#C_BANK,d0
	beq.s	.pass
	addq.l	#2,a1
	cmpi.w	#C_ROW,d0
	beq.s	.pass
	addq.l	#2,a1
	cmpi.w	#C_STEP,d0
	beq.s	.pass
	addq.l	#2,a1
	cmpi.w	#C_LONG,d0
	beq.s	.pass
	subq.l	#8,a1
	moveq	#0,d1
	bra	.next

; The picture is complete but for those triangles: the last one first, texel by
; texel.
.end	move.l	hole_end,a6
.hole_next
	cmpa.l	#hole_list,a6
	beq	.done
	move.l	-(a6),a1
	moveq	#0,d1
	move.b	-1(a1),d1			; its bank
	move.w	(a1)+,d3
	lea	triangle_table,a5
	movem.l	(a5,d3.l),a0/a5
	move.w	(a1)+,d3
	move.l	d5,a3
	lea	(a3,d3.l*8),a3
.hole_bank
	lsl.l	#8,d1
	lea	(a0,d1.l*2),a4
	moveq	#0,d1
.hole_span
	moveq	#0,d0
	move.b	(a1)+,d0
	move.b	(a1)+,d1
	lea	(a3,d1.l*2),a2
	cmpi.w	#SHORT*5,d0
	bhs.s	.hole_code
	divu.w	#5,d0
	moveq	#SHORT,d6
	sub.w	d0,d6
.hole	move.w	(a1)+,d3
	move.b	(a5,d3.l),d4
	beq.s	.hole_through
	move.w	(a4,d4.l*2),(a2)
.hole_through
	addq.l	#2,a2
	subq.w	#1,d6
	bne.s	.hole
.hole_row
	lea	LINE_BYTES(a3),a3
	bra.s	.hole_span
.hole_code
	cmpi.w	#C_BANK,d0
	beq.s	.hole_bank
	cmpi.w	#C_ROW,d0
	beq.s	.hole_place
	cmpi.w	#C_STEP,d0
	beq.s	.hole_steps
	cmpi.w	#C_LONG,d0
	bne.s	.hole_next
	move.w	(a1)+,d6
	asr.w	#1,d6
	move.w	(a1)+,d0
	move.b	d0,d1
	swap	d0
	move.w	(a1)+,d0
.hole_long
	STEP
	tst.b	d4
	beq.s	.hole_long_through
	move.w	(a4,d4.l*2),(a2)
.hole_long_through
	addq.l	#2,a2
	addq.w	#1,d6
	bne.s	.hole_long
	moveq	#0,d1
	bra.s	.hole_row
.hole_steps
	move.b	d1,d7
	move.l	(a1)+,d2
	bra.s	.hole_span
.hole_place
	move.w	(a1)+,d3
	move.l	d5,a3
	lea	(a3,d3.l*8),a3
	bra	.hole_span

.done	move.l	(sp)+,a5
	bra	cache_on

	CODE_AT	.h_bank,C_BANK
	CODE_AT	.h_long,C_LONG
	CODE_AT	.h_tri,C_TRI
	CODE_AT	.h_row,C_ROW
	CODE_AT	.h_step,C_STEP
	CODE_AT	.pairs,C_ODD
	CODE_AT	.pairs_end,C_PAIR
	CODE_AT	.h_long2,C_LONG2
	CODE_AT	.h_fill,C_FILL
	CODE_AT	.h_holes,C_HOLES
	CODE_AT	.h_end,C_END


; Wait until STREAM_AHEAD bytes from A1 on are in memory.
stream_limit
	movem.l	d0-d1,-(sp)
.look	btst	#0,HOST.w			; the DSP is through and has
	bne.s	.all				; flushed the DMA's buffer
	moveq	#0,d1				; high byte first: a carry between
	move.b	$ffff8909.w,d1			; the reads only ever gives less
	swap	d1
	move.b	$ffff890b.w,d1
	lsl.w	#8,d1
	move.b	$ffff890d.w,d1
	andi.w	#$fff0,d1
	sub.l	#STREAM_AHEAD,d1
	cmp.l	a1,d1
	blo.s	.look
	move.l	d1,stream_safe
	movem.l	(sp)+,d0-d1
	rts
.all	movem.l	d2-d7/a0-a6,-(sp)
	lea	HOST.w,a5
	STAMP	4
	bsr	cache_on
	bsr	picture_done
	bsr	cache_off
	move.l	#$7fffffff,stream_safe
	movem.l	(sp)+,d2-d7/a0-a6
	movem.l	(sp)+,d0-d1
	rts
