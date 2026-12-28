; -----------------------------------------------------------------------------
; The sound's inner loops and its DMA.  Included by port.s; runtime/sound.c explains it.
;
; A place in a sample is a long, the fraction above and whole ones below: add.l and addx.w count on in two words of code.
; -----------------------------------------------------------------------------
	xref	sound_tick,sound_is_at,sound_ring,sound_clear,sound_runs
	xdef	mix_add,mix_first,mix_two,mix_first_two,music_piece,sound_out,sound_play,sound_stop,sound_wake,sound_sleep

	ifnd	SOUND_FRAMES
SOUND_FRAMES	equ	6
	endc
SOUND_PIECE	equ	128
SOUND_RING	equ	4*SOUND_PIECE*SOUND_FRAMES*16

; void mix_add(s16 *to, u32 n, const struct Run *r), void mix_first(s16 *to, const struct Run *r): the latter a whole
; piece, and nothing is there yet
ONE	macro
	move.b	(a2,d3.w),d1
	add.l	d4,d3
	addx.w	d5,d3
	endm
mix_add
	move.l	4(sp),a0
	move.l	8(sp),d0
	move.l	12(sp),a1
	movem.l	d2-d5/a2,-(sp)
	move.l	(a1)+,a2			; bytes
	move.l	(a1)+,d3			; place
	move.l	(a1)+,d4			; step
	move.l	(a1),a1				; table
	moveq	#0,d1
	moveq	#0,d5
	lsr.w	#1,d0
	bcc.s	.even
	ONE
	move.w	(a1,d1.w*2),d2
	add.w	d2,(a0)+
.even	subq.w	#1,d0
	bmi.s	.done
.loop	rept	2
	ONE
	move.w	(a1,d1.w*2),d2
	add.w	d2,(a0)+
	endr
	dbra	d0,.loop
.done	movem.l	(sp)+,d2-d5/a2
	rts
mix_first
	move.l	4(sp),a0
	move.l	8(sp),a1
	movem.l	d2-d5/a2,-(sp)
	move.l	(a1)+,a2
	move.l	(a1)+,d3
	move.l	(a1)+,d4
	move.l	(a1),a1
	moveq	#0,d1
	moveq	#0,d5
	moveq	#SOUND_PIECE/4-1,d0
.loop	rept	4
	ONE
	move.w	(a1,d1.w*2),(a0)+
	endr
	dbra	d0,.loop
	movem.l	(sp)+,d2-d5/a2
	rts

; void mix_two(s16 *to, const struct Run *r), void mix_first_two(...): a piece of two of them
TWO	macro
	move.b	(a0,d3.w),d0
	move.b	(a1,d6.w),d1
	add.l	d4,d3
	addx.w	d5,d3
	add.l	d7,d6
	addx.w	d5,d6
	move.w	(a2,d0.w*2),d2
	add.w	(a3,d1.w*2),d2
	endm
RUNS	macro
	movem.l	d2-d7/a2-a4/a6,-(sp)
	movem.l	44(sp),a4/a6
	move.l	(a6)+,a0
	move.l	(a6)+,d3
	move.l	(a6)+,d4
	move.l	(a6)+,a2
	move.l	(a6)+,a1
	move.l	(a6)+,d6
	move.l	(a6)+,d7
	move.l	(a6),a3
	lea	SOUND_PIECE*2(a4),a6
	moveq	#0,d0
	moveq	#0,d1
	moveq	#0,d5
	endm
mix_two
	RUNS
.loop	rept	4
	TWO
	add.w	d2,(a4)+
	endr
	cmpa.l	a4,a6
	bhi.s	.loop
	movem.l	(sp)+,d2-d7/a2-a4/a6
	rts
mix_first_two
	RUNS
.loop	rept	4
	TWO
	move.w	d2,(a4)+
	endr
	cmpa.l	a4,a6
	bhi.s	.loop
	movem.l	(sp)+,d2-d7/a2-a4/a6
	rts

; s32 music_piece(s16 *to, const u8 *from, s32 x, const s32 *pairs): 32 bytes, two samples each
music_piece
	movem.l	4(sp),a0/a1
	move.l	12(sp),d0
	movem.l	d2-d5/a2,-(sp)
	move.l	20+16(sp),a2
	moveq	#31,d5
.loop	moveq	#0,d1
	move.b	(a1)+,d1
	move.l	(a2,d1.w*4),d1
	swap	d1
	rept	2
	move.w	d0,d2
	asr.w	#4,d2
	sub.w	d2,d0
	add.w	d1,d0
	move.w	d0,(a0)+
	swap	d1
	endr
	dbra	d5,.loop
	ext.l	d0
	movem.l	(sp)+,d2-d5/a2
	rts

; void sound_out(const s16 *from, u8 *to): a piece, twice as loud, each sample left and right into the first track of its
; frames, the first half of which gets the mean with the one before
sound_out
	movem.l	4(sp),a0/a1
	movem.l	d2-d5,-(sp)
	move.w	sound_before,d2
	moveq	#SOUND_FRAMES*16,d3
	moveq	#SOUND_PIECE-1,d4
.loop	move.w	(a0)+,d0
	move.w	d0,d1
	add.w	d1,d1
	bvs.s	.clip
.fits	add.w	d0,d2				; both are below half of all
	move.w	d2,d5
	swap	d5
	move.w	d2,d5
FRAME	set	0
	rept	SOUND_FRAMES/2
	move.l	d5,FRAME*16(a1)
FRAME	set	FRAME+1
	endr
	move.w	d0,d2
	move.w	d1,d0
	swap	d0
	move.w	d1,d0
	rept	SOUND_FRAMES-SOUND_FRAMES/2
	move.l	d0,FRAME*16(a1)
FRAME	set	FRAME+1
	endr
	adda.w	d3,a1
	dbra	d4,.loop
	move.w	d2,sound_before
	movem.l	(sp)+,d2-d5
	rts
.clip	bmi.s	.high				; it was positive
	move.w	#-$3fff,d0
	move.w	#-$7ffe,d1
	bra.s	.fits
.high	move.w	#$3fff,d0
	move.w	#$7ffe,d1
	bra.s	.fits

; Playback.  Only its half of the DMA's registers is touched, and $ffff8901 left as it was for the record channel, which
; may be half set up when an interrupt calls these.  Who changes $ffff8901 elsewhere must not be interrupted.
; void sound_play(void): ready for sound_tick, but asleep
sound_play
	jsr	sound_stop
	jsr	sound_clear
	move.l	#2,sound_runs
	rts
; void sound_wake(void): the ring over and over
sound_wake
	jsr	sound_ring			; d0
	move.w	sr,-(sp)
	move.w	#$2700,sr
	move.b	$ffff8901.w,d1
	andi.b	#$70,d1
	move.b	$ffff8901.w,-(sp)
	move.b	d1,$ffff8901.w
	move.l	d0,a0
	swap	d0
	move.b	d0,$ffff8903.w
	swap	d0
	move.w	d0,-(sp)
	move.b	(sp)+,$ffff8905.w
	move.b	d0,$ffff8907.w
	adda.l	#SOUND_RING,a0
	move.l	a0,d0
	swap	d0
	move.b	d0,$ffff890f.w
	swap	d0
	move.w	d0,-(sp)
	move.b	(sp)+,$ffff8911.w
	move.b	d0,$ffff8913.w
	ori.b	#3,d1
	move.b	d1,$ffff8901.w
	move.b	(sp)+,d1
	andi.b	#$80,d1
	or.b	d1,$ffff8901.w
	move.w	(sp)+,sr
	move.l	#1,sound_runs
	rts
; void sound_stop(void), void sound_sleep(void)
sound_stop
	clr.l	sound_runs
	bra.s	sound_halt
sound_sleep
	move.l	#2,sound_runs
sound_halt
	andi.b	#$fc,$ffff8901.w
	rts
; Behind a picture, with the record channel off: tell sound.c where the DMA is.  Changes d0/d1/a0/a1
sound_look
	cmpi.l	#1,sound_runs
	bne.s	.no
	jsr	sound_ring
	move.l	d0,a0
	move.w	sr,-(sp)
	move.w	#$2700,sr
	move.b	$ffff8901.w,d0
	bclr	#7,d0
	move.b	d0,$ffff8901.w
.again	move.b	$ffff890b.w,d1
	moveq	#0,d0
	move.b	$ffff8909.w,d0
	swap	d0
	move.b	$ffff890b.w,d0
	cmp.b	d0,d1
	bne.s	.again
	lsl.w	#8,d0
	sub.l	a0,d0
	move.l	d0,-(sp)
	jsr	sound_is_at
	addq.l	#4,sp
	move.w	(sp)+,sr
.no	rts

	bss
	cnop	0,4
sound_before	ds.w	1
	text
