; -----------------------------------------------------------------------------
; The registers that programs use all the time, in as few words as possible, and memory where an instruction may meet
; either.  Included by port.s.
;
; Sony's library asks for the interrupts' flags and mask twenty-five times in each interrupt, its music driver then reads
; all voices' envelopes (seventy-five reads sixty times a second), and a program with a pad driver of its own has a talk
; of a hundred registers with the controller in each vertical blanking.  Everything else, and whatever has to catch up
; on something first, is left to runtime/hardware.c, which also explains the controller and its timer.
; -----------------------------------------------------------------------------
	xref	io_read,io_write,io_after,i_stat,i_mask,dma_done,missed,looked,spu_voices,counter
	xref	pad_due,pad_state,pad_byte,pad_control,pad_clock,pad_seen,pad_rate,pad_send,pad_command
	xdef	reg_look,reg_byte,reg_put4,reg_put2,reg_put1

; Goes to \1 if d-register \2 = physical address - $1f801c00 lies in the memory or the scratchpad, else to \3
WHERE	macro
	cmp.l	#-$801c00,\2
	blt.s	\1
	cmp.l	#-$1c00,\2
	blt	\3
	cmp.l	#-$1800,\2
	blt.s	\1
	bra	\3
	endm

; a0 = the address, d1 = 2 or 4 bytes: d0.  Changes a0/a1/d1
reg_look
	move.l	a0,d0
	and.l	#$1fffffff,d0
	sub.l	#$1f801040,d0
	cmp.l	#$100,d0
	bhs	reg_far
	tst.l	dma_done
	bne	reg_usual
	move.w	reg_near(pc,d0.l),d0
	jmp	reg_near(pc,d0.w)
reg_near
	dcb.w	2,reg_usual-reg_near		; $40: the byte
	dc.w	reg_pad-reg_near,reg_usual-reg_near
	dc.w	reg_usual-reg_near,reg_control-reg_near	; $48
	dcb.w	2+16,reg_usual-reg_near
	dc.w	reg_flags-reg_near,reg_usual-reg_near	; $70
	dc.w	reg_mask-reg_near,reg_usual-reg_near
	dcb.w	84,reg_usual-reg_near
	dc.w	reg_count-reg_near,reg_usual-reg_near	; $120
	dc.w	reg_mode-reg_near,reg_usual-reg_near
	dc.w	reg_target-reg_near,reg_usual-reg_near
	dcb.w	10,reg_usual-reg_near
reg_far	sub.l	#$1f801c00-$1f801040,d0
	cmp.l	#$180,d0
	bhs.s	reg_other
	subq.w	#2,d1
	bne.s	.four
	lea	spu_voices,a1
	move.w	(a1,d0.w),d1			; d1 is 0 above
	move.l	d1,d0
	rts
.four	addq.w	#2,d1
reg_usual
	move.l	d1,-(sp)
	move.l	a0,-(sp)
	jsr	io_read
	addq.l	#8,sp
	rts
reg_other
	WHERE	.memory,d0,reg_usual
.memory	subq.w	#2,d1
	beq.s	.two
	move.l	(a0),d0
	rts
.two	move.l	a0,d0
	bchg	#1,d0
	move.l	d0,a0
	moveq	#0,d0
	move.w	(a0),d0
	rts

reg_pad	tst.l	pad_due				; the answer comes when somebody has looked for it four times
	beq.s	.now
	addq.l	#1,pad_due
	cmp.l	#4,pad_due
	bhi	reg_usual
.now	move.l	pad_state,d0
	bra	reg_out
reg_flags
	tst.l	pad_due
	beq.s	.now
	addq.l	#1,pad_due
	cmp.l	#4,pad_due
	bhi	reg_usual
.now	move.l	i_stat,d0
reg_out	tst.l	missed				; a tick has found somebody in hardware.c
	bne.s	.late
	tst.l	in_interrupt
	bne.s	.done
	move.l	i_stat,d1
	and.l	i_mask,d1			; one that waits comes at once
	bne.s	.late
	move.l	#1,looked
.done	rts
.late	move.l	d0,-(sp)
	jsr	io_after
	move.l	(sp)+,d0
	rts
reg_control
	move.l	pad_control,d0
	bra	reg_out
reg_mask
	move.l	i_mask,d0
	bra	reg_out
reg_count
	move.l	pad_clock,d1			; it counts looks while a controller is selected
	beq.s	.time
	addq.l	#2,pad_seen
	move.l	pad_seen,d0
	lsl.l	d1,d0
	and.l	#$ffff,d0
	bra	reg_out
.time	moveq	#2,d1
	bra	reg_usual
reg_mode
	move.l	counter+24,d0
	and.l	#~$1800,counter+24
	bset	#10,d0
	bra	reg_out
reg_target
	move.l	counter+28,d0
	bra	reg_out

; a0 = the address: the byte in d0.  Changes a0/a1/d1
reg_byte
	move.l	a0,d0
	and.l	#$1fffffff,d0
	sub.l	#$1f801c00,d0
	WHERE	.memory,d0,.register
.memory	move.l	a0,d0
	eor.b	#3,d0
	move.l	d0,a0
	moveq	#0,d0
	move.b	(a0),d0
	rts
.usual	moveq	#1,d1
	bra	reg_usual
.register
	cmp.l	#$1f801040-$1f801c00,d0
	bne.s	.usual
	tst.l	dma_done
	bne.s	.usual
	moveq	#~2,d1				; the byte is taken, and acknowledged with that
	and.l	d1,pad_state
	move.l	pad_due,d1
	beq.s	.have
	cmp.l	#$100,d1
	bhs.s	.have
	clr.l	pad_due
	or.l	#$200,pad_state
	btst	#4,pad_control+2		; $1000
	beq.s	.have
	or.l	#$80,i_stat
.have	move.l	pad_byte,d0
	bra	reg_out

; a0 = the address, d0 = the value.  Change a0/a1/d0/d1
reg_put4
	move.l	a0,d1
	and.l	#$1fffffff,d1
	sub.l	#$1f801c00,d1
	WHERE	.memory,d1,.register
.memory	move.l	d0,(a0)
	rts
.register
	cmp.l	#$1f801070-$1f801c00,d1
	beq	reg_clear
	pea	4.w
	bra	put_usual
reg_put2
	move.l	a0,d1
	and.l	#$1fffffff,d1
	sub.l	#$1f801c00,d1
	WHERE	.memory,d1,.register
.memory	move.l	a0,d1
	bchg	#1,d1
	move.l	d1,a0
	move.w	d0,(a0)
	rts
.register
	cmp.l	#$1f801070-$1f801c00,d1
	beq	reg_clear
	tst.l	dma_done
	bne.s	.usual
	cmp.l	#$1f80104a-$1f801c00,d1
	beq.s	.control
	cmp.l	#$1f80104e-$1f801c00,d1
	bne.s	.usual
	move.l	d0,pad_rate
	rts
.control
	move.l	d0,-(sp)
	jsr	pad_command
	bra	put_done
.usual	pea	2.w
	bra	put_usual
reg_put1
	move.l	a0,d1
	and.l	#$1fffffff,d1
	sub.l	#$1f801c00,d1
	WHERE	.memory,d1,.register
.memory	move.l	a0,d1
	eor.b	#3,d1
	move.l	d1,a0
	move.b	d0,(a0)
	rts
.register
	tst.l	dma_done
	bne.s	.usual
	cmp.l	#$1f801040-$1f801c00,d1
	bne.s	.usual
	and.l	#$ff,d0
	move.l	d0,-(sp)
	jsr	pad_send
	bra.s	put_done
.usual	pea	1.w
put_usual
	move.l	d0,-(sp)
	move.l	a0,-(sp)
	jsr	io_write
	lea	12(sp),sp
	rts
put_done
	addq.l	#4,sp
	tst.l	missed
	bne.s	.late
	rts
.late	jmp	io_after
reg_clear					; the interrupts' flags
	tst.l	dma_done
	bne.s	.usual
	and.l	d0,i_stat
	tst.b	d0
	bmi.s	.done				; $80 stays
	cmp.l	#$100,pad_due			; a tick's answer that nobody has seen comes once more
	blo.s	.done
	move.l	#1,pad_due
.done	tst.l	missed
	bne.s	.late
	rts
.late	jmp	io_after
.usual	pea	4.w
	bra	put_usual
