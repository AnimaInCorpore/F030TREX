; -----------------------------------------------------------------------------
; The Falcon under a translated game (docs/ps1port.md): start, take-over of the
; machine, interrupts, the picture's way through the DSP, and the way back to
; TOS for files.
;
; loader.s has put this program to IMAGE and calls it with TOS alive.  The game's
; memory is ST-RAM from $10000 to $200000, where TOS has its own things, so from
; .take_over on the machine is ours: low memory is swapped with a copy at the end
; of the big block, the vectors lie elsewhere, and the PMMU has a table of ours.
; tos_enter and tos_leave go back and forth for files.
;
; a5 is the game's stack pointer in all C (falcon.h), so what comes from here has
; to keep it, and an interrupt brings its own.
; -----------------------------------------------------------------------------
	include	"src/gemdos.s"
	include	"src/xbios.s"
	include	"dsp.i"
	include	"tables.i"
	xref	ssi_dma_claim,ssi_dma_release
	xref	port_main,interrupt_tick,hardware_tick,in_interrupt,texture_at
	xref	image_end,high_start,sound_wanted
	xdef	_start,page_memory,page_show,picture_draw,flip_waits
	xdef	tos_enter,tos_leave,gemdos_call,ticks,ticks_missed,scancodes,joystick
	xdef	high_end,game_exit,timer_value,crash_registers,crash_vector,drawn_at
	xdef	draw_words,crashed,machine_restart,thread_room,thread_switch
	xdef	mmu_table			; for the linker's check
	ifd	TEST
	xref	test_sample,test_end,test_count
	xdef	in_tick,in_nested,crash_frame
	endc

PORT		equ	1
SCENE		equ	1
LV_RIDGE	equ	1
LV_SHOW		equ	1
LIVE		equ	0
WIDE		equ	0
DIRECT		equ	1
SETS		equ	1
SMALL		equ	1
LEVELS		equ	0
DARKS		equ	65536
HEADS		equ	2800
WIDTH		equ	256
HEIGHT		equ	256
LINE_BYTES	equ	512
PAGE_BYTES	equ	LINE_BYTES*HEIGHT
PAGES		equ	4			; as in runtime/gpu.h
STREAM_BYTES	equ	512*1024
QUAD_WORDS	equ	14
DSP_COVER	equ	$0040
DSP_XGRAD	equ	$00ff
DSP_XINV	equ	$0500
TOS_LOADER	equ	$3ea9
TOS_LOADER_WORDS equ	$7f41-$7ea9
HOST		equ	$ffffa202
HOST_DATA	equ	2
MFP		equ	$fffffa00
HZ200		equ	$4ba
KEYBOARD	equ	$118			; its vector

SENDABLE macro					; room for one word
.s\@	btst	#1,(a5)
	beq.s	.s\@
	endm
SENDABLE2 macro					; room for two words
.s\@	btst	#2,(a5)
	beq.s	.s\@
	endm
READABLE macro
.s\@	btst	#0,(a5)
	beq.s	.s\@
	endm
STAMP	macro
	endm

; triangle_table is runtime/gpu.c's texture_at
triangle_table	equ	texture_at

	text
; What loader.s reads: how long the file and all that is not in it are, and where to begin
_start
	bra.w	begin
	dc.l	"PS1P"
	dc.l	image_end			; this must be ours
	dc.l	high_start+$400			; and at least this

; a0 = the big block, a1 = its end, in user mode.  d0 = 0 or a0 = message
begin
	move.l	a0,block_start
	move.l	a1,high_end
	move.l	sp,loader_stack
	lea	stack_top,sp
	; Dsp_ExecBoot from the supervisor may never come back on TOS 4.04
	; (F030Arcade PORTING.md), so boot the DSP in user mode.
	bsr	dsp_boot
	move.l	d0,d3
	clr.l	-(sp)
	move.w	#$20,-(sp)
	trap	#1
	addq.l	#6,sp
	move.l	d0,old_ssp
	bsr	check_machine
	tst.l	d0
	bne	refuse
	lea	text_locked,a0
	tst.l	d3
	bne	refuse
	bsr	make_buffers
	bsr	dsp_start
	tst.l	d0
	bne	refuse
	move.l	stream_base,a0
	move.l	a0,a1
	add.l	#STREAM_BYTES,a1
	bsr	ssi_dma_claim
	lea	text_dma,a0
	tst.l	d0
	bne	refuse_dsp
	Devconnect #0,#8,#0,#1,#1		; the DMA's playback to the DAC, at the link's 25.175 MHz / 512
	bsr	video_open
	bsr	take_over
	moveq	#$12,d0				; nobody wants the mouse
	bsr	keyboard_send
	jsr	port_main
game_exit
	move.w	#$2300,sr
	bsr	give_back
	lea	stack_top,sp
	bsr	dsp_stop
	bsr	video_close
	bsr	ssi_dma_release
	Dsp_Unlock
	ifd	TEST
	jsr	test_end
	clr.l	exit_text
	endc
	move.l	exit_text,a4
	bra.s	leave_game
refuse_dsp
	move.l	a0,-(sp)
	bsr	dsp_stop
	Dsp_Unlock
	move.l	(sp)+,a0
refuse	move.l	a0,a4
leave_game
	move.l	old_ssp,-(sp)
	move.w	#$20,-(sp)
	trap	#1
	addq.l	#6,sp
	move.l	a4,a0
	moveq	#0,d0
	move.l	a0,d1
	beq.s	.good
	moveq	#1,d0
.good	move.l	loader_stack,sp
	rts

; -----------------------------------------------------------------------------
; Start-up
; -----------------------------------------------------------------------------
; d0 = 0 on a Falcon with a colour monitor, else a0 = message
check_machine
	lea	text_machine,a0
	move.l	$5a0.w,d0
	beq.s	.bad
	move.l	d0,a1
.cookie	move.l	(a1)+,d0
	beq.s	.bad
	move.l	(a1)+,d1
	cmpi.l	#"_MCH",d0
	bne.s	.cookie
	swap	d1
	cmpi.w	#3,d1
	bne.s	.bad
	Montype
	move.w	d0,monitor
	lea	text_monitor,a0
	tst.w	d0				; 0 = ST monochrome
	beq.s	.bad
	moveq	#0,d0
	rts
.bad	moveq	#1,d0
	rts

make_buffers
	move.l	#page_area,d0
	lea	page_base,a0
	move.l	d0,a1
	moveq	#PAGES-1,d1
.page	move.l	d0,(a0)+
	add.l	#PAGE_BYTES,d0
	dbra	d1,.page
	move.l	#(PAGES*PAGE_BYTES)/16,d1
	moveq	#0,d0
.wipe	move.l	d0,(a1)+
	move.l	d0,(a1)+
	move.l	d0,(a1)+
	move.l	d0,(a1)+
	subq.l	#1,d1
	bne.s	.wipe
	move.l	#stream_memory,stream_base
	rts

dsp_boot
	Dsp_Lock
	tst.w	d0
	bne.s	.locked
	move.w	#1,-(sp)
	move.l	#512,-(sp)
	pea	dsp_image+DI_BOOT
	move.w	#110,-(sp)			; Dsp_ExecBoot
	trap	#14
	lea	12(sp),sp
	moveq	#0,d0
	rts
.locked	moveq	#1,d0
	rts

; Fill the DSP's tables.  d0 = 0, else a0 = message.
dsp_start
	lea	HOST.w,a5
	moveq	#0,d0				; PING
	bsr	dsp_send
	move.l	HZ200.w,d1
.wait	btst	#0,(a5)
	bne.s	.alive
	move.l	HZ200.w,d0
	sub.l	d1,d0
	cmpi.l	#200,d0
	blo.s	.wait
.dead	Dsp_Unlock
	lea	text_dsp,a0
	moveq	#1,d0
	rts
.alive	move.l	HOST_DATA(a5),d0
	andi.l	#$ffffff,d0
	cmpi.l	#$505331,d0
	bne.s	.dead
	; X memory up there is where TOS keeps its loader: keep it for the next program
	lea	dsp_loads,a4
	bsr.s	.load
	moveq	#6,d0				; READX
	bsr	dsp_send
	move.l	#TOS_LOADER,d0
	bsr	dsp_send
	move.l	#TOS_LOADER_WORDS,d0
	bsr	dsp_send
	lea	tos_loader,a0
	move.w	#TOS_LOADER_WORDS-1,d1
.keep	READABLE
	move.l	HOST_DATA(a5),(a0)+
	dbra	d1,.keep
	lea	dsp_loads_tables,a4
.load	move.l	(a4)+,d0			; command, 0 ends
	beq.s	.loaded
	bsr	dsp_send
	move.l	(a4)+,d0			; address
	bsr	dsp_send
	move.l	(a4)+,d2			; words
	move.l	d2,d0
	bsr	dsp_send
	move.l	(a4)+,a0
.word	SENDABLE
	move.l	(a0)+,HOST_DATA(a5)
	subq.l	#1,d2
	bne.s	.word
	bra.s	.load
.loaded	moveq	#0,d0
	rts

; Put TOS's loader back.  Without it the next program's Dsp_LoadProg or
; Dsp_ExecProg never returns.
dsp_stop
	lea	HOST.w,a5
	ifd	TEST				; a report is wanted even if it hangs
	move.l	#2000000,d0
.alive	btst	#1,(a5)
	bne.s	.speaks
	subq.l	#1,d0
	bne.s	.alive
	rts
.speaks
	endc
	moveq	#1,d0				; LOADX
	bsr	dsp_send
	move.l	#TOS_LOADER,d0
	bsr	dsp_send
	move.l	#TOS_LOADER_WORDS,d0
	bsr	dsp_send
	lea	tos_loader,a0
	move.w	#TOS_LOADER_WORDS-1,d1
.word	SENDABLE
	move.l	(a0)+,HOST_DATA(a5)
	dbra	d1,.word
	rts
dsp_send					; d0, a5 = HOST
	SENDABLE
	move.l	d0,HOST_DATA(a5)
	rts

; -----------------------------------------------------------------------------
; The machine: ours, and TOS's again
; -----------------------------------------------------------------------------
; Low memory has to be kept up to BLOCK_START.  At first ours is a copy of TOS's:
; stray writes of the game then find what they would on any machine.
take_over
	move.w	#$2700,sr
	move.l	KEYBOARD.w,tos_keyboard
	move.l	block_start,d0
	addi.l	#15,d0
	andi.w	#$fff0,d0
	move.l	d0,low_bytes
	move.l	high_end,a1
	sub.l	d0,a1
	move.l	a1,low_copy
	move.l	a1,high_end			; the rest is the game's
	move.l	#8,a0
	addq.l	#8,a1
	subq.l	#8,d0
	lsr.l	#2,d0
.keep	move.l	(a0)+,(a1)+
	subq.l	#1,d0
	bne.s	.keep
	; the table of vectors
	lea	vectors,a0
	move.w	#255,d0
.crash	move.l	#crash,(a0)+
	dbra	d0,.crash
	lea	vectors,a0
	move.l	#bus_error,2*4(a0)
	move.l	#ignore,24*4(a0)		; spurious
	move.l	#ignore,26*4(a0)
	move.l	#blank,28*4(a0)
	move.l	#ignore,30*4(a0)
	move.w	#15,d0
	lea	64*4(a0),a1
.mfp	move.l	#ignore,(a1)+
	dbra	d0,.mfp
	move.l	#timer,$45*4(a0)
	move.l	#keyboard,$46*4(a0)
	lea	MFP.w,a0
	lea	tos_mfp,a1
	move.b	$07(a0),(a1)+			; enabled, then masks
	move.b	$09(a0),(a1)+
	move.b	$13(a0),(a1)+
	move.b	$15(a0),(a1)+
	pmove	tc,tos_tc
	pmove	crp,tos_crp
	pmove	tt0,tos_tt0
	pmove	tt1,tos_tt1
	movec	cacr,d0
	move.l	d0,tos_cacr
	ifd	TEST_GUARD			; behind the program's 2 MB, where the original has them once more, is nothing
	move.l	#guard_table+15,d0
	andi.b	#$f0,d0
	move.l	d0,a0
	addq.b	#2,d0
	move.l	d0,mmu_table+8*4
	move.l	#$80000001,d0			; pages of 32 KB
	moveq	#63,d1
.guard	move.l	d0,(a0)+
	addi.l	#$8000,d0
	dbra	d1,.guard
	endc
ours						; interrupts off
	lea	vectors,a0
	movec	a0,vbr
	pmove	no_tc,tc
	pmove	our_crp,crp
	pmove	our_tt0,tt0
	pmove	our_tt1,tt1
	pmove	our_tc,tc
	lea	MFP.w,a0
	clr.b	$13(a0)
	clr.b	$15(a0)
	clr.b	$07(a0)
	move.b	#$60,$09(a0)			; timer C, keyboard
	clr.b	$0b(a0)
	clr.b	$0d(a0)
	clr.b	$0f(a0)
	clr.b	$11(a0)
	move.b	#$60,$15(a0)
	move.l	#$00003919,d0			; both caches, cleared, writes fill them
	movec	d0,cacr
	move.w	#$2300,sr
	rts
theirs						; interrupts off
	pmove	no_tc,tc
	pmove	tos_crp,crp
	pmove	tos_tt0,tt0
	pmove	tos_tt1,tt1
	pmove	tos_tc,tc
	suba.l	a0,a0
	movec	a0,vbr
	lea	MFP.w,a0
	lea	tos_mfp,a1
	clr.b	$13(a0)
	clr.b	$15(a0)
	clr.b	$0f(a0)
	clr.b	$11(a0)
	move.b	(a1)+,$07(a0)
	move.b	(a1)+,$09(a0)
	move.b	(a1)+,$13(a0)
	move.b	(a1)+,$15(a0)
	move.l	tos_cacr,d0
	ori.w	#$0808,d0
	movec	d0,cacr
	rts
; That takes a tenth of a second, a byte of the keyboard 1.3 ms
swap_with_keys					; interrupts off
	lea	vectors,a0
	movec	a0,vbr
	clr.b	(MFP+$13).w
	move.b	#$40,(MFP+$15).w
	move.w	#$2500,sr
	bsr	swap_low
	move.w	#$2700,sr
	rts
; Our low memory against theirs
swap_low
	movem.l	d2-d7/a2-a3,-(sp)
	lea	8,a0
	move.l	low_copy,a1
	addq.l	#8,a1
	move.l	low_bytes,d0
	subq.l	#8,d0
	lsr.l	#3,d0
	subq.l	#1,d0
.swap	move.l	(a0),d1
	move.l	4(a0),d2
	move.l	(a1),(a0)+
	move.l	4(a1),(a0)+
	move.l	d1,(a1)+
	move.l	d2,(a1)+
	subq.l	#1,d0
	bpl.s	.swap
	movem.l	(sp)+,d2-d7/a2-a3
	rts
; For files: void tos_enter(void), long gemdos_call(...), void tos_leave(void)
; The keyboard stays ours all the time: a key let go while TOS reads a file would be
; down for ever.
tos_enter
	bsr	sound_stop
	move.w	#$2700,sr
	bsr	swap_with_keys
	bsr	theirs
	move.l	#keyboard,KEYBOARD.w
	move.w	#$2300,sr
	rts
tos_leave
	move.w	#$2700,sr
	bsr	swap_with_keys
	bsr	ours
	tst.l	sound_wanted
	bne	sound_play
	rts
give_back
	tst.b	crashed
	bne.s	.now
.shown	tst.b	flip_waits
	bne.s	.shown
.now	bsr	tos_enter
	move.l	tos_keyboard,KEYBOARD.w
	moveq	#8,d0				; the mouse moves again
keyboard_send
	btst	#1,$fffffc00.w
	beq.s	keyboard_send
	move.b	d0,$fffffc02.w
	rts
; long gemdos_call(function, five longs).  Arguments that are words lie in the upper
; halves of theirs, so the caller builds the frame: void *words, long bytes
gemdos_call
	move.l	4(sp),a0			; the frame
	move.l	8(sp),d0			; its bytes
	movem.l	d2-d7/a2-a6,-(sp)
	move.l	sp,a6
	suba.l	d0,sp
	move.l	sp,a1
	lsr.l	#1,d0
	subq.l	#1,d0
.copy	move.w	(a0)+,(a1)+
	dbra	d0,.copy
	trap	#1
	move.l	a6,sp
	movem.l	(sp)+,d2-d7/a2-a6
	rts

; -----------------------------------------------------------------------------
; Interrupts
; -----------------------------------------------------------------------------
ignore	rte

; 200 Hz.  What a tick starts may take longer than the next one is away: meanwhile
; they are only counted, and interrupt_tick makes up for them.
timer	move.b	#$df,(MFP+$11).w
	addq.l	#1,ticks
	btst	#0,$fffffc00.w			; the MFP sees only the line's edge: one that was missed
	beq.s	.keys				; would be the keyboard's last
	bsr	keyboard_look
.keys
	ifd	TEST
	movem.l	d0-d1/a0-a1,-(sp)
	move.l	16+2(sp),-(sp)
	jsr	test_sample
	addq.l	#4,sp
	movem.l	(sp)+,d0-d1/a0-a1
	endc
	tst.b	in_sound			; a tick must not hold up the one that mixes
	bne	.count
	st	in_sound
	movem.l	d0-d1/a0-a1,-(sp)
	move.l	ticks,-(sp)
	move.w	#$2300,sr
	jsr	sound_tick
	addq.l	#4,sp
	move.w	#$2600,sr
	movem.l	(sp)+,d0-d1/a0-a1
	sf	in_sound
	tst.b	in_tick
	bne.s	.count
	st	in_tick
	movem.l	d0-d1/a0-a1/a5,-(sp)
	lea	game_stack_top,a5
	move.w	#$2300,sr
	jsr	interrupt_tick
	move.w	#$2600,sr
	movem.l	(sp)+,d0-d1/a0-a1/a5
	sf	in_tick
	rte
.count	addq.l	#1,ticks_missed
	tst.b	in_sound
	bne.s	.done
	tst.b	in_nested
	bne.s	.done
	tst.l	in_interrupt			; the program's own interrupt may wait for the drive
	beq.s	.done
	st	in_nested
	movem.l	d0-d1/a0-a1,-(sp)
	move.w	#$2300,sr
	move.l	ticks,-(sp)
	jsr	hardware_tick
	addq.l	#4,sp
	move.w	#$2600,sr
	movem.l	(sp)+,d0-d1/a0-a1
	sf	in_nested
.done	rte

; Its counter: 38400 Hz, from 192 to 1
timer_value
	moveq	#0,d0
	move.b	(MFP+$23).w,d0
	rts

; void machine_restart(void (*next)(void)): there with an empty stack
machine_restart
	move.l	4(sp),a0
	lea	stack_top,sp
	jsr	(a0)
	bra	game_exit
; The program's threads (kernel.c) have a stack each: thread_switch(where this one's is kept, that of the other)
thread_switch
	move.l	4(sp),a0
	move.l	8(sp),a1
	movem.l	d2-d7/a2-a6,-(sp)
	move.l	sp,(a0)
	move.l	a1,sp
	movem.l	(sp)+,d2-d7/a2-a6
	rts

blank	tst.b	flip_waits
	beq.s	.done
	move.l	d0,-(sp)
	move.l	flip_base,d0
	bsr	video_base
	sf	flip_waits
	move.l	(sp)+,d0
.done	rte

; Keys into scancodes, the joystick into its byte.  The keyboard sends the mouse's
; and other packets, too.
keyboard
	bsr.s	keyboard_look
	move.b	#$bf,(MFP+$11).w
	rte
keyboard_look
	movem.l	d0-d1/a0,-(sp)
.look	btst	#0,$fffffc04.w			; MIDI
	beq.s	.key
	tst.b	$fffffc06.w
.key	btst	#0,$fffffc00.w
	beq.s	.done
	moveq	#0,d0
	move.b	$fffffc02.w,d0
	move.b	packet_left,d1
	beq.s	.first
	subq.b	#1,d1
	move.b	d1,packet_left
	bne.s	.look
	tst.b	packet_kind
	beq.s	.look
	move.b	d0,joystick			; bits 0 to 3 up down left right, 7 fire
	bra.s	.look
.first	cmpi.b	#$f6,d0
	bhs.s	.packet
	lea	scancodes,a0
	bclr	#7,d0
	bne.s	.up
	st	(a0,d0.w)
	st	128(a0,d0.w)			; since the last look
	bra.s	.look
.up	sf	(a0,d0.w)
	bra.s	.look
.packet	sf	packet_kind
	cmpi.b	#$ff,d0
	bne.s	.other
	st	packet_kind
.other	move.b	(packet_lengths-$f6,pc,d0.w),packet_left
	bra.s	.look
.done	movem.l	(sp)+,d0-d1/a0
	rts
packet_lengths					; $f6 to $ff
	dc.b	7,5,2,2,2,2,6,2,1,1

; The original has memory everywhere below; here the first eight bytes are ROM, and
; there are holes.  What is written there is lost, what is read is anything.
bus_error
	ifd	TEST_GUARD
	cmpi.l	#$80200000,$10(sp)
	blo.s	.free
	cmpi.l	#$a0000000,$10(sp)
	blo.s	crash
.free
	endc
	bclr	#0,$0a(sp)			; the data cycle does not run again
	beq.s	crash				; but an instruction's
	rte

crash	move.w	#$2700,sr
	movem.l	d0-d7/a0-a7,crash_registers
	move.l	2(sp),crash_registers+16*4
	move.w	(sp),crash_registers+17*4
	move.w	6(sp),crash_vector
	ifd	TEST				; the frame's other words: status, stage C and B, address
	move.l	8(sp),crash_frame
	move.l	12(sp),crash_frame+4
	move.l	16(sp),crash_frame+8
	endc
	st	crashed
	move.l	#text_crash,exit_text
	bra	game_exit

; -----------------------------------------------------------------------------
; Pictures
; -----------------------------------------------------------------------------
; u16 *page_memory(u32 page)
page_memory
	move.l	4(sp),d0
	move.l	(page_base,d0.l*4),d0
	move.l	d0,a0
	rts
; void page_show(u32 page): from the next blank on
page_show
	move.l	4(sp),d0
	move.l	(page_base,d0.l*4),d0
	cmpi.w	#2,monitor
	bne.s	.all
	addi.l	#LINE_BYTES*8,d0		; VGA shows 240 rows
.all	sf	flip_waits
	move.l	d0,flip_base
	st	flip_waits
	rts

; void picture_draw(u16 *page, const struct Quad *q, u32 n): the last one is the nearest
picture_draw
	move.l	4(sp),a0
	move.l	8(sp),a1
	move.l	12(sp),d0
	movem.l	d2-d7/a2-a6,-(sp)
.shown	tst.b	flip_waits			; the page may still be on the screen
	bne.s	.shown
	move.l	a0,draw_base
	movem.l	d0/a1,-(sp)
	btst	#1,gte_stale			; the DSP needs that place
	beq.s	.moved
	bsr	gte_rest
.moved	moveq	#5,d0
	and.b	gte_stale,d0
	beq.s	.free
	bsr	gte_fog
.free	movem.l	(sp)+,d0/a1
		mulu.w	#QUAD_WORDS*2,d0
	lea	(a1,d0.l),a6			; behind the last one
	lea	HOST.w,a5
	move.l	ticks,drawn_at
	bsr	record_start
	moveq	#3,d0				; FRAME
	bsr	dsp_send
	move.l	4+11*4+8(sp),d7
	move.l	d7,d0
	bsr	dsp_send
	lea	HOST_DATA+2(a5),a1		; the lower 16 bits, which send a word
	lea	-QUAD_WORDS*2(a6),a6
	bra.s	.next
.quad	rept	QUAD_WORDS/2
	SENDABLE2
	move.w	(a6)+,(a1)
	move.w	(a6)+,(a1)
	endr
	lea	-QUAD_WORDS*2*2(a6),a6
.next	dbra	d7,.quad
	move.l	ticks,drawn_at+4
	moveq	#5,d0				; PICTURE
	bsr	dsp_send
	sf	bands_read
	bsr	draw
	bsr	read_bands
	move.l	ticks,drawn_at+8
	move.b	#3,gte_dirty
	move.b	#3,gte_unlit
	movem.l	(sp)+,d2-d7/a2-a6
	rts

picture_done
	bsr.s	read_bands
	st	bands_read
	rts
; Wait for the DSP, whose last words follow the last span.
read_bands
	tst.b	bands_read
	bne.s	.have
	READABLE
	move.l	HOST_DATA(a5),d0
	READABLE
	move.l	HOST_DATA(a5),d0
	bra.s	record_stop
.have	sf	bands_read
	rts

; Record DMA.  Only the record half of the sound registers is touched, so
; playback keeps running.
record_start
	move.l	stream_base,d1
	move.l	d1,draw_stream
	move.w	sr,-(sp)			; sound_tick starts and stops the playback
	move.w	#$2700,sr
	move.b	$ffff8901.w,d0
	andi.b	#$8f,d0
	ori.b	#$80,d0				; select the record registers
	move.b	d0,$ffff8901.w
	move.l	d1,d2
	add.l	#STREAM_BYTES,d2
	swap	d1
	move.b	d1,$ffff8903.w
	swap	d1
	move.w	d1,-(sp)
	move.b	(sp)+,$ffff8905.w
	move.b	d1,$ffff8907.w
	swap	d2
	move.b	d2,$ffff890f.w
	swap	d2
	move.w	d2,-(sp)
	move.b	(sp)+,$ffff8911.w
	move.b	d2,$ffff8913.w
	ori.b	#$10,d0
	move.b	d0,$ffff8901.w
	move.w	(sp)+,sr
	rts
record_stop
	andi.b	#$8f,$ffff8901.w
	bra	sound_look
cache_off
	movec	cacr,d0
	bclr	#8,d0
	movec	d0,cacr
	rts
cache_on
	move.l	old_cache,d0
	ori.w	#$0800,d0
	movec	d0,cacr
	rts

	include	"gte.s"
	include	"gte_short.s"
	include	"pixels.s"
	include	"lists.s"
	include	"regs.s"
	include	"mix.s"
	include	"TREX/ps1/draw_film.s"
	include	"TREX/ps1/show.s"

; -----------------------------------------------------------------------------
; Video: 256x256 with wide pixels on RGB and TV; a VGA monitor shows 240 of the rows
; -----------------------------------------------------------------------------
video_open
	Physbase
	move.l	d0,old_physbase
	move.b	$ffff8260.w,old_shift
	move.w	$ffff8266.w,old_spshift
	move.w	$ffff820a.w,old_sync
	move.l	$ffff820e.w,old_width
	move.l	$ffff8264.w,old_scroll
	movem.l	$ffff8282.w,d0-d3
	movem.l	d0-d3,old_htiming
	movem.l	$ffff82a2.w,d0-d3
	movem.l	d0-d3,old_vtiming
	move.l	$ffff82c0.w,old_control
	move.l	$ffff9800.w,old_border
	clr.l	$ffff9800.w			; black border
	move.l	page_base,d0
	bsr	video_base
	cmpi.w	#2,monitor
	beq.s	.vga
	; RGB/TV, 50 Hz, 25.175 MHz / 4 per pixel; lines $3f..$23f in halves
	move.l	#$00c70076,$ffff8282.w
	move.l	#$003f001e,$ffff8286.w
	move.l	#$007600ab,$ffff828a.w
	move.l	#$0271022f-(240-HEIGHT),$ffff82a2.w
	move.l	#$004f004f+(240-HEIGHT)*$10001,$ffff82a6.w
	move.l	#$022f026b-((240-HEIGHT)<<16),$ffff82aa.w
	move.w	#$200,$ffff820a.w
	move.w	#$185,$ffff82c0.w
	moveq	#0,d0
	bra.s	.common
.vga	; 60 Hz, 32 MHz / 2 per pixel, every line shown twice
	move.l	#$00fc00a9,$ffff8282.w
	move.l	#$002502f3,$ffff8286.w
	move.l	#$00a800c0,$ffff828a.w
	move.l	#$041903ff,$ffff82a2.w
	move.l	#$003f003f,$ffff82a6.w
	move.l	#$03ff0415,$ffff82aa.w
	move.w	#$200,$ffff820a.w
	move.w	#$182,$ffff82c0.w
	moveq	#5,d0
.common	clr.w	$ffff8266.w
	move.w	#$100,$ffff8266.w
	move.w	d0,$ffff82c2.w
	move.w	#WIDTH,$ffff8210.w
	clr.w	$ffff820e.w
	rts

video_close
	move.l	old_border,$ffff9800.w
	movem.l	old_htiming,d0-d3
	movem.l	d0-d3,$ffff8282.w
	movem.l	old_vtiming,d0-d3
	movem.l	d0-d3,$ffff82a2.w
	move.l	old_control,$ffff82c0.w
	move.l	old_scroll,$ffff8264.w
	move.l	old_width,$ffff820e.w
	clr.w	$ffff8266.w
	move.w	old_spshift,$ffff8266.w
	move.b	old_shift,$ffff8260.w
	move.w	old_sync,$ffff820a.w
	move.l	old_physbase,d0
video_base					; d0 = address; the low byte goes last
	swap	d0
	move.b	d0,$ffff8201.w
	swap	d0
	move.w	d0,-(sp)
	move.b	(sp)+,$ffff8203.w
	move.b	d0,$ffff820d.w
	rts

	data
	cnop	0,16
; Sixteen pages of 256 MB: only the last one, the hardware, is not for the caches
mmu_table
	dc.l	$00000001,$10000001,$20000001,$30000001,$40000001,$50000001,$60000001,$70000001
	dc.l	$80000001,$90000001,$a0000041,$b0000041,$c0000041,$d0000041,$e0000041,$f0000041
our_crp		dc.l	$80000002,mmu_table
our_tc		dc.l	$80f04d00		; pages of 32 KB, four and thirteen bits
no_tc		dc.l	0
	ifd	TEST_GUARD
our_tt0		dc.l	0
	else
our_tt0		dc.l	$801f8107		; $80000000 to $9fffffff and
	endc
our_tt1		dc.l	$001f8107		; $00000000 to $1fffffff without looking there
data		incbin	"tables.bin"
		even
dsp_image	incbin	"dsp.bin"
		even
dsp_loads
	dc.l	2,$200,DI_REST_COUNT,dsp_image+DI_REST
	dc.l	1,DI_HIGH_FIRST,DI_HIGH_COUNT,dsp_image+DI_HIGH
	dc.l	0
dsp_loads_tables
	dc.l	1,DI_X_FIRST,DI_X_COUNT,dsp_image+DI_X
	dc.l	1,DSP_XINV,256,data+PD_INV
	dc.l	1,DSP_XGRAD,1025,data+PD_GRAD
	dc.l	1,DSP_COVER,97,data+PD_COVERX
	dc.l	2,DSP_COVER,97,data+PD_COVERY
	dc.l	0
exit_text	dc.l	0
text_machine	dc.b	"This game needs an Atari Falcon030.",13,10,0
text_monitor	dc.b	"This game needs a colour monitor.",13,10,0
text_locked	dc.b	"The DSP is in use by another program.",13,10,0
text_dsp	dc.b	"The DSP did not start.",13,10,0
text_dma	dc.b	"The sound DMA is in use or has no route from the DSP.",13,10,0
text_crash	dc.b	"The game has crashed.",13,10,0
	even
gte_dirty	dc.b	3
gte_unlit	dc.b	3
	even

	bss
	cnop	0,4
loader_stack	ds.l	1
	ifd	TEST_GUARD
guard_table	ds.b	32768+16
	endc
old_ssp		ds.l	1
block_start	ds.l	1
high_end	ds.l	1
low_bytes	ds.l	1
low_copy	ds.l	1
tos_keyboard	ds.l	1
tos_tc		ds.l	1
tos_crp		ds.l	2
tos_tt0		ds.l	1
tos_tt1		ds.l	1
tos_cacr	ds.l	1
ticks		ds.l	1
ticks_missed	ds.l	1
drawn_at	ds.l	3
draw_words	ds.l	1
crash_registers	ds.l	18
crash_frame	ds.l	3
old_cache	ds.l	1
page_base	ds.l	PAGES
draw_base	ds.l	1
stream_base	ds.l	1
draw_stream	ds.l	1
stream_safe	ds.l	1
flip_base	ds.l	1
old_physbase	ds.l	1
old_width	ds.l	1
old_scroll	ds.l	1
old_htiming	ds.l	4
old_vtiming	ds.l	4
old_control	ds.l	1
old_border	ds.l	1
tos_loader	ds.l	TOS_LOADER_WORDS
vectors		ds.l	256
old_spshift	ds.w	1
old_sync	ds.w	1
monitor		ds.w	1
crash_vector	ds.w	1
tos_mfp		ds.b	4
old_shift	ds.b	1
flip_waits	ds.b	1
prepared	ds.b	1
bands_read	ds.b	1
in_tick		ds.b	1
in_nested	ds.b	1
in_sound	ds.b	1
crashed		ds.b	1
packet_left	ds.b	1
packet_kind	ds.b	1
joystick	ds.b	1
	even
gte_stale	ds.b	1			; both in one word
gte_crossed	ds.b	1
	cnop	0,4
scancodes	ds.b	256
	cnop	0,16
thread_room	ds.b	3*16384		; for the program's threads (kernel.c)
game_stack	ds.b	8192			; the game's own stack in interrupts
game_stack_top	ds.b	64
stack		ds.b	49152			; ours
stack_top	ds.l	4
	cnop	0,16
stream_memory	ds.b	STREAM_BYTES
page_area	ds.b	PAGES*PAGE_BYTES
