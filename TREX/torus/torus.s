; -----------------------------------------------------------------------------
; Torus demo: the DSP turns textures of 16 colours into 68030 code
;
; The DSP has the torus and its textures, 4 bits a texel.  For each picture the
; 68030 sends it a matrix; the instructions that draw the picture come back over
; the SSI and the sound DMA's record channel (torus_dsp.asm has the format).  The
; colours are in d0-d7/a0-a5, so a pixel is one move.w Rn,(a6)+ and two equal
; ones are one move.l.  OPTIMIZATION.md section 3.23 has the results.
;
; With TORUS_STREAM=pairs the DSP sends offsets into draw_pairs and two
; palette indices per word. Only resident instructions run in this mode.
; make spaceship also sends the interval to restore per row after the return.
; make spaceship_hires is the same with 640 columns, for RGB and TV only.
; make xwing and xwing_hires show another ship with the same programs.
;
; The DSP works one picture ahead: its code goes to one buffer while the 68030
; runs the code in the other.  Code only runs when it is complete, when no unit
; was lost on the way, and after the instruction cache was emptied: the DMA
; writes past it.
;
; The colours are tables in the 68030's memory, one per light level.  The lava has
; PHASES sets of them: what glows ignores the light, and the waves in it move
; although the DSP's texture never changes.
;
; Keys: R and F zoom in and out, Space stops and starts motion, Esc leaves.
;
; BENCH=n   n steps of a fixed motion, then TORUS.RES (see results)
; CHECK=k   save every k-th picture to SHOTnn.BIN and ship bounds to ROWSnn.BIN
; -----------------------------------------------------------------------------
	include	"src/xbios.s"
	include	"torus_data.i"
	include	"torus_dsp.i"

	xref	ssi_dma_claim
	xref	ssi_dma_release

HEIGHT		equ	240			; WIDTH is in torus_data.i
LINE_BYTES	equ	WIDTH*2
PAGE_BYTES	equ	LINE_BYTES*HEIGHT
PAGES		equ	3
CODE_BYTES	equ	192*1024		; two of them; seen: 60 KB
ZOOM_MIN	equ	64
ZOOM_MAX	equ	256
SHIP_MIN	equ	64			; of 1024: the flight's scale times the zoom
FLUSH		equ	33			; as in torus_dsp.asm

HOST		equ	$ffffa202		; status; data long at HOST+2
HOST_DATA	equ	2
HZ200		equ	$4ba
BLANKS		equ	$466
KEY_ESC		equ	$01
KEY_R		equ	$13
KEY_F		equ	$21
KEY_SPACE	equ	$39

SENDABLE macro				; room for one word
.s\@	btst	#1,(a5)
	beq.s	.s\@
	endm
TICKS	macro				; add the time since \2 to \1
	ifd	BENCH
	move.l	HZ200.w,d0
	sub.l	\2,d0
	add.l	d0,\1
	endc
	endm
SINCE	macro
	ifd	BENCH
	move.l	HZ200.w,\1
	endc
	endm

	text
start
	bsr	supervisor
	bsr	check_machine
	tst.l	d0
	bne	.refuse
	; Dsp_ExecBoot from the supervisor may never come back on TOS 4.04
	; (F030Arcade PORTING.md), so boot the DSP in user mode.
	bsr	user
	bsr	dsp_boot
	move.l	d0,d3
	bsr	supervisor
	lea	text_locked,a0
	tst.l	d3
	bne	.refuse
	bsr	dsp_start
	lea	text_dsp,a0
	tst.l	d0
	bne	.unlock
	lea	code_memory,a0
	lea	code_memory+2*CODE_BYTES,a1
	bsr	ssi_dma_claim
	lea	text_dma,a0
	tst.l	d0
	bne	.unlock
	move.l	#page_memory+255,d0
	clr.b	d0
	move.l	d0,page_base
	bsr	fill_pages
	bsr	empty_records
	bsr	video_open
	bsr	keys_open
	movec	cacr,d0
	move.l	d0,old_cache
	if	PAIR_STREAM
	ori.w	#$0900,d0			; enable and clear the data cache
	else
	bclr	#8,d0				; the DMA writes past the data cache
	endc
	movec	d0,cacr
	bsr	run
	move.l	old_cache,d0
	ori.w	#$0808,d0
	movec	d0,cacr
	bsr	keys_close
	bsr	video_close
	bsr	ssi_dma_release
	ifd	BENCH
	bsr	write_results
	endc
	Dsp_Unlock
	moveq	#0,d3
	lea	text_stopped,a0
	tst.b	dead
	bne.s	.refuse
	bra.s	.leave
.unlock	move.l	a0,-(sp)
	Dsp_Unlock
	move.l	(sp)+,a0
.refuse	pea	(a0)				; a0 = message
	move.w	#9,-(sp)
	trap	#1
	addq.l	#6,sp
	ifnd	BENCH
	move.w	#7,-(sp)
	trap	#1
	addq.l	#2,sp
	endc
	moveq	#1,d3
.leave	bsr	user
	move.w	d3,-(sp)
	move.w	#76,-(sp)
	trap	#1

supervisor
	move.l	(sp)+,a3
	clr.l	-(sp)
	move.w	#$20,-(sp)
	trap	#1
	addq.l	#6,sp
	move.l	d0,old_ssp
	jmp	(a3)
user
	move.l	(sp)+,a3
	move.l	old_ssp,-(sp)
	move.w	#$20,-(sp)
	trap	#1
	addq.l	#6,sp
	jmp	(a3)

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
	if	HIRES
	cmpi.w	#2,d0				; VGA cannot fetch 640 of these
	beq.s	.bad
	endc
	moveq	#0,d0
	rts
.bad	moveq	#1,d0
	rts

; -----------------------------------------------------------------------------
; DSP
; -----------------------------------------------------------------------------
dsp_boot				; d0 = 0, else another program has it
	Dsp_Lock
	tst.w	d0
	bne.s	.locked
	move.w	#1,-(sp)
	move.l	#512,-(sp)
	pea	dsp_image
	move.w	#110,-(sp)			; Dsp_ExecBoot
	trap	#14
	lea	12(sp),sp
	moveq	#0,d0
	rts
.locked	moveq	#1,d0
	rts

dsp_start				; fill its memory; d0 = 0 if it answers
	lea	HOST.w,a5
	moveq	#0,d0				; PING
	bsr	dsp_send
	bsr	dsp_answer
	cmpi.l	#$505331,d0
	bne.s	.dead
	lea	dsp_loads,a4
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
.dead	moveq	#1,d0
	rts

dsp_send				; d0, a5 = HOST
	SENDABLE
	move.l	d0,HOST_DATA(a5)
	rts
dsp_answer				; d0, or -1 after two seconds
	move.l	HZ200.w,d1
.wait	btst	#0,(a5)
	bne.s	.there
	move.l	HZ200.w,d0
	sub.l	d1,d0
	cmpi.l	#400,d0
	blo.s	.wait
	moveq	#-1,d0
	rts
.there	move.l	HOST_DATA(a5),d0
	andi.l	#$ffffff,d0
	rts

; -----------------------------------------------------------------------------
; Main loop
; -----------------------------------------------------------------------------
run
	lea	HOST.w,a5
	move.w	#ZOOM_MAX,zoom
	move.l	HZ200.w,d0
	move.l	d0,last_ticks
	move.l	d0,rate_ticks
	move.l	d0,start_ticks
	bsr	order
.picture
	SINCE	d7
	bsr	dsp_answer			; one is complete
	tst.l	d0
	bmi	.dead
	bsr	record_stop
	if	PAIR_STREAM
	movec	cacr,d1				; invalidate after DMA, before take reads the trailer
	ori.w	#$0800,d1
	movec	d1,cacr
	endc
	bsr	take
	TICKS	wait_ticks,d7
	ifd	BENCH
	cmpi.l	#BENCH,pictures
	beq	.done
	endc
	bsr	order				; the DSP makes the next one

	SINCE	d7
	bsr	restore_page
	TICKS	back_ticks,d7
	SINCE	d7
	tst.b	draw_bad
	bne.s	.skip
	move.l	a5,-(sp)
	move.l	d7,-(sp)
	if	PAIR_STREAM
	bsr	draw_pairs
	else
	move.l	draw_code,a0
	movec	cacr,d0
	ori.w	#$0008,d0			; empty the instruction cache
	movec	d0,cacr
	jsr	2(a0)				; the first unit is padding
	endc
	move.l	(sp)+,d7
	move.l	(sp)+,a5
.skip	TICKS	code_ticks,d7
	ifd	BENCH
	ifd	CHECK
	bsr	keep_page
	endc
	else
	bsr	show_rate
	endc
.blank	move.l	BLANKS.w,d0			; the page before the last one has
	cmp.l	flip_blank,d0			; to be off the screen
	beq.s	.blank
	move.l	d0,flip_blank
	move.l	draw_page,d0
	bsr	video_base
	addq.l	#1,pictures
	tst.b	leave
	beq	.picture
	bsr	dsp_answer
	bsr	record_stop
.done	move.l	HZ200.w,d0
	sub.l	start_ticks,d0
	move.l	d0,all_ticks
	rts
.dead	st	dead
	bra	record_stop

	if	PAIR_STREAM
; Each command starts with a byte offset from .even, then an unsigned
; page pixel index, palette offset in units of 8 bytes, or trailer.
; HIRES counts the index from the row that the last .base command gave.
; D1 and D3 stay zero-extended. A2, A4 refer to this completed picture.
NEXT_PAIR macro
	move.w	(a0)+,d0
	move.w	(a0)+,d1
	lea	(a2,d1.l*2),a6
	jmp	(a5,d0.w)
	endm
draw_pairs
	move.l	draw_code,a0
	addq.l	#2,a0
	move.l	draw_page,a2
	if	HIRES
	move.l	a2,a3
	endc
	move.l	draw_palette,a4
	lea	.even(pc),a5
	moveq	#0,d1
	moveq	#0,d3
	NEXT_PAIR
	cnop	0,4
.even	rept	MOST/2
	move.w	(a0)+,d3
	move.l	(a1,d3.l*4),(a6)+
	endr
	NEXT_PAIR
	; Do not close this gap. It keeps both short tails resident.
	ds.b	PAIR_ODD-(*-.even)
.odd	rept	MOST/2
	move.w	(a0)+,d3
	move.l	(a1,d3.l*4),(a6)+
	endr
	move.w	(a0)+,d3
	move.w	(a1,d3.l*4),(a6)+
	NEXT_PAIR
	ds.b	PAIR_PAL-(*-.even)
	bra.s	.pal
	rts					; PAIR_PAL+2, terminal command
	if	HIRES
	lea	(a3,d1.l*8),a2			; PAIR_BASE
	NEXT_PAIR
	endc
.pal	lea	(a4,d1.l*8),a1
	NEXT_PAIR
	endc

; Have the DSP make a picture for the next page, into the other buffer.
order
	bsr	motion
	bsr	matrix_words
	moveq	#0,d0
	move.w	order_page,d0
	addq.w	#1,d0
	cmpi.w	#PAGES,d0
	blo.s	.page
	moveq	#0,d0
.page	move.w	d0,order_page
	mulu.l	#PAGE_BYTES,d0
	add.l	page_base,d0
	move.l	d0,order_base
	move.l	#code_memory,d1
	not.b	order_half
	beq.s	.first
	add.l	#CODE_BYTES,d1
.first	move.l	d1,order_code
	bsr	record_start
	moveq	#3,d0				; PICTURE
	bsr	dsp_send
	lea	dsp_matrix,a0
	moveq	#12-1,d2
.word	move.l	(a0)+,d0
	bsr	dsp_send
	dbra	d2,.word
	moveq	#0,d1
	move.w	zoom,d1
	if	SHIP
	mulu.w	flight_scale,d1			; 1024 = full, finer than the zoom
	lsr.l	#8,d1
	cmpi.w	#SHIP_MIN,d1
	bhs.s	.scale_ok
	moveq	#SHIP_MIN,d1
.scale_ok
	moveq	#10,d2
	else
	move.w	d1,order_zoom
	move.l	matrix,order_ring		; two of a row's three
	move.l	matrix+6,order_ring+4
	move.l	matrix+12,order_ring+8
	endc
	move.l	#K_X,d0
	mulu.l	d1,d0
	if	SHIP
	lsr.l	d2,d0
	else
	lsr.l	#8,d0
	endc
	bsr	dsp_send
	move.l	#K_Y,d0
	if	SHIP
	mulu.l	d1,d3:d0			; more than 32 bits
	lsr.l	d2,d0
	swap	d3				; << 32-10
	lsl.l	#6,d3
	or.l	d3,d0
	else
	mulu.l	d1,d0
	lsr.l	#8,d0
	endc
	bsr	dsp_send
	if	SHIP				; pair addresses stay on the host
	moveq	#0,d0
	move.w	flight_x,d0			; 1/256 of a pixel, HIRES 1/64
	lsl.l	#X_SHIFT,d0
	addi.l	#255,d0				; x * 512 + rounding bias
	bsr	dsp_send
	moveq	#0,d0
	move.w	flight_y,d0
	lsl.l	#4,d0				; y * 4096
	bsr	dsp_send
	else
	move.l	order_base,d0
	bsr	dsp_send
	endc
	ifeq	PHASES-1		; blocks has a single 128 KiB pair palette
	move.l	#data+TD_PAL,d0
	else
	move.w	phase,d0			; lava or engine lights
	mulu.w	#PHASE_BYTES,d0
	add.l	#data+TD_PAL,d0
	endc
	if	PAIR_STREAM
	move.l	d0,order_palette
	endc
	if	SHIP
	rts
	else
	bra	dsp_send
	endc

; What the DSP has sent becomes what is drawn.  d0 = units it has sent, up to and
; with the rts.  If one was lost, the rts is not where it has to be, and the code
; would do anything but draw.  If the DSP's ring had run dry, it would have gone
; round once more, 2048 units: far more than the FLUSH nops (and one that the
; transmitter may still take before it is switched off).
take
	move.l	order_code,a0
	move.l	a0,draw_code
	move.l	order_base,draw_page
	if	PAIR_STREAM
	move.l	order_palette,draw_palette
	endc
	move.w	order_page,draw_index
	ifeq	SHIP
	move.w	order_zoom,draw_zoom
	move.l	order_ring,draw_ring
	move.l	order_ring+4,draw_ring+4
	move.l	order_ring+8,draw_ring+8
	endc
	moveq	#0,d1
	move.b	$ffff8909.w,d1
	swap	d1
	move.b	$ffff890b.w,d1
	lsl.w	#8,d1
	move.b	$ffff890d.w,d1
	sub.l	a0,d1
	lsr.l	#1,d1				; units in memory
	sub.l	d0,d1
	add.l	d0,units
	st	draw_bad
	cmpi.l	#2*FLUSH,d1
	bhi.s	.bad
	cmpi.w	#$4e75,-2(a0,d0.l*2)
	bne.s	.bad
	cmpi.l	#$4e714e71,(a0,d0.l*2)
	bne.s	.bad
	if	SHIP
	lea	-2-HEIGHT*4(a0,d0.l*2),a1
	move.l	a1,draw_bounds
	endc
	sf	draw_bad
	rts
.bad	addq.l	#1,errors
	move.l	pictures,bad_picture
	move.l	d0,bad_units
	move.l	d1,bad_flush
	rts

; -----------------------------------------------------------------------------
; Motion
; -----------------------------------------------------------------------------
motion
	ifd	BENCH
	move.l	step,d0
	addq.l	#1,step
	ifd	FLY_STEP			; deterministic samples of the flight
	mulu.l	#FLY_STEP,d0
	move.l	d0,d1
	lsr.l	#3,d1
	andi.w	#PHASES-1,d1
	move.w	d1,phase
	bra	.course
	else
	if	SHIP				; the timed spin is as far away as the torus
	move.w	#SPIN_SCALE,flight_scale
	move.w	#(WIDTH*256)>>X_SHIFT,flight_x
	move.w	#HEIGHT/2*256,flight_y
	endc
	move.w	d0,d1
	andi.w	#PHASES-1,d1
	move.w	d1,phase
	move.l	d0,d1
	move.l	d0,d2
	mulu.l	#STEP_0,d0
	mulu.l	#STEP_1,d1
	mulu.l	#STEP_2,d2
	endc
	else
	move.l	HZ200.w,d3
	move.l	d3,d4
	sub.l	last_ticks,d3
	move.l	d4,last_ticks
	lsr.l	#3,d4				; 32 of them in 1.3 seconds
	andi.w	#PHASES-1,d4
	move.w	d4,phase
	move.w	zoom,d0
	tst.b	keys+KEY_R
	beq.s	.not_r
	add.w	d3,d0
.not_r	tst.b	keys+KEY_F
	beq.s	.not_f
	sub.w	d3,d0
.not_f	cmpi.w	#ZOOM_MIN,d0
	bge.s	.not_low
	moveq	#ZOOM_MIN,d0
.not_low
	cmpi.w	#ZOOM_MAX,d0
	ble.s	.not_high
	move.w	#ZOOM_MAX,d0
.not_high
	move.w	d0,zoom
	tst.b	stopped
	bne.s	.stopped
	add.l	d3,moved
.stopped
	move.l	moved,d0
	if	SHIP
	bra.s	.course
	else
	move.l	d0,d1
	move.l	d0,d2
	mulu.l	#STEP_0*16,d0
	mulu.l	#STEP_1*16,d1
	mulu.l	#STEP_2*16,d2
	lsr.l	#8,d0
	lsr.l	#8,d1
	lsr.l	#8,d2
	endc
	endc
	lea	angles,a0
	move.w	d0,(a0)+
	move.w	d1,(a0)+
	move.w	d2,(a0)
	bra.s	make_matrix

	if	SHIP
.course	divul.l	#FLIGHT_TICKS,d1:d0		; 200 Hz, d1 = tick of the loop
	mulu.w	#24,d1				; the matrix, scale, x and y
	lea	data+TD_FLIGHT,a0
	adda.l	d1,a0
	lea	matrix,a1
	rept	4
	move.l	(a0)+,(a1)+
	endr
	move.w	(a0)+,(a1)
	move.w	(a0)+,flight_scale
	move.l	(a0)+,flight_x
	rts
	endc

; d0 = angle -> d0 = sine, d1 = cosine, 1 = 16384
sine
	andi.w	#1023,d0
	lea	data+TD_SIN,a0
	move.w	512(a0,d0.w*2),d1
	move.w	(a0,d0.w*2),d0
	rts

; Turned about z, then x, then z again.
make_matrix
	movem.l	a5,-(sp)
	lea	mat_a,a1
	move.w	angles,d0
	bsr	turn_z
	lea	mat_b,a1
	move.w	angles+2,d0
	bsr	sine
	move.l	#16384<<16,(a1)+		; 1 0
	clr.l	(a1)+				; 0 0
	move.w	d1,(a1)+			; cos
	neg.w	d0
	move.w	d0,(a1)+			; -sin
	clr.w	(a1)+
	neg.w	d0
	move.w	d0,(a1)+
	move.w	d1,(a1)+
	lea	mat_b,a0
	lea	mat_a,a1
	lea	mat_c,a2
	bsr	multiply
	lea	mat_a,a1
	move.w	angles+4,d0
	bsr	turn_z
	lea	mat_a,a0
	lea	mat_c,a1
	lea	matrix,a2
	bsr	multiply
	movem.l	(sp)+,a5
	rts

; The DSP gets the matrix's rows as fractions, z first, and the light as the model
; sees it.  A distant ship has less depth, too, or it would only look zoomed out.
matrix_words
	lea	dsp_matrix,a1
	lea	matrix+12,a0
	if	SHIP
	moveq	#3-1,d7
.deep	move.w	(a0)+,d0
	muls.w	flight_scale,d0
	asr.l	#1,d0
	bsr.s	.clip
	dbra	d7,.deep
	else
	bsr.s	.row
	endc
	lea	matrix,a0
	bsr.s	.row
	bsr.s	.row
	lea	matrix,a0
	moveq	#3-1,d7
.light	move.w	(a0),d0
	muls.w	#LIGHT_X,d0
	move.w	6(a0),d1
	muls.w	#LIGHT_Y,d1
	add.l	d1,d0
	move.w	12(a0),d1
	muls.w	#LIGHT_Z,d1
	add.l	d1,d0
	moveq	#14,d1
	asr.l	d1,d0
	addq.l	#2,a0
	bsr.s	.fraction
	dbra	d7,.light
	rts
.row	moveq	#3-1,d7
.next	move.w	(a0)+,d0
	ext.l	d0
	bsr.s	.fraction
	dbra	d7,.next
	rts
.fraction
	moveq	#9,d1
	lsl.l	d1,d0
.clip	cmpi.l	#$7fffff,d0
	ble.s	.fits
	move.l	#$7fffff,d0
.fits	move.l	d0,(a1)+
	rts

turn_z					; a1 = matrix, d0 = angle
	bsr	sine
	move.w	d1,(a1)+
	neg.w	d0
	move.w	d0,(a1)+
	clr.w	(a1)+
	neg.w	d0
	move.w	d0,(a1)+
	move.w	d1,(a1)+
	clr.l	(a1)+
	clr.w	(a1)+
	move.w	#16384,(a1)+
	rts

multiply				; (a2) = (a0) * (a1)
	moveq	#3-1,d6
	moveq	#14,d5
.row	moveq	#3-1,d7
.column	move.w	(a0),d0
	muls.w	(a1),d0
	move.w	2(a0),d1
	muls.w	6(a1),d1
	add.l	d1,d0
	move.w	4(a0),d1
	muls.w	12(a1),d1
	add.l	d1,d0
	asr.l	d5,d0
	move.w	d0,(a2)+
	addq.l	#2,a1
	dbra	d7,.column
	subq.l	#6,a1
	addq.l	#6,a0
	dbra	d6,.row
	rts

; -----------------------------------------------------------------------------
; Record DMA.  Only the record half of the sound registers is touched.
; -----------------------------------------------------------------------------
record_start				; d1 = buffer
	move.b	$ffff8901.w,d0
	andi.b	#$8f,d0
	ori.b	#$80,d0				; select the record registers
	move.b	d0,$ffff8901.w
	move.l	d1,d2
	add.l	#CODE_BYTES,d2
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
	rts

record_stop				; keeps d0
	andi.b	#$8f,$ffff8901.w
	rts

; -----------------------------------------------------------------------------
; Pages
; -----------------------------------------------------------------------------
	if	SHIP
; Each page owns a copy of the previous picture's byte interval per row.
; Replace it while erasing. A rejected picture leaves all intervals empty.
empty_records
	lea	records,a0
	move.w	#HEIGHT*PAGES-1,d0
.clear	clr.l	(a0)+
	dbra	d0,.clear
	rts

restore_page
	move.l	draw_page,a0
	lea	data+TD_BACK,a1
	move.w	draw_index,d0
	mulu.w	#HEIGHT*4,d0
	lea	records,a2
	adda.l	d0,a2
	move.l	draw_bounds,a3
	tst.b	draw_bad
	beq.s	.good
	lea	empty_bounds,a3
.good	move.w	#HEIGHT-1,d6
.row	move.w	(a2),d0
	move.w	2(a2),d1
	move.l	(a3)+,(a2)+
	andi.w	#$fffc,d0
	sub.w	d0,d1
	ble.s	.next
	lea	(a0,d0.w),a4
	lea	(a1,d0.w),a6
	addq.w	#3,d1
	lsr.w	#2,d1
	move.w	d1,d2
	neg.w	d2
	andi.w	#7,d2
	subq.w	#1,d1
	lsr.w	#3,d1
	jmp	.copy(pc,d2.w*2)
.copy	rept	8
	move.l	(a6)+,(a4)+
	endr
	dbra	d1,.copy
.next	lea	LINE_BYTES(a0),a0
	lea	LINE_BYTES(a1),a1
	dbra	d6,.row
	rts
	else
; The background again where the page's last torus was and the next one will not be;
; what the next one covers it draws over anyway.
;
; A torus is all balls whose centres lie on the ring.  From its top to its bottom the
; ring has two sides, and in each row the balls of one side cover one piece without a
; gap: two pieces a row, and what lies between them is the hole.  The balls are SHRINK
; smaller than the torus, so all they cover will be drawn; what was drawn before lies at
; most GROW pixels beyond them.  make_torus_demo.py has the numbers and checks them.
;
; bands: a row's left and right end on one side of the ring and on the other, in 1/16
; of a pixel.  A record of a page: left end, hole from, hole to, right end in pixels.
NOWHERE	equ	30000
OLD	macro					; field, register, branch if it is better: the
	move.w	\1(a2),\2			; best of the rows GROW above and below, and
	cmp.w	2*GROW*8+\1(a2),\2		; of the row itself if a small torus of few
	\3.s	.one\@				; faces may lie between those two
	move.w	2*GROW*8+\1(a2),\2
.one\@
	ifgt	GROW-5
	cmp.w	GROW*8+\1(a2),\2
	\3.s	.two\@
	move.w	GROW*8+\1(a2),\2
.two\@
	endc
	endm
RECORD_ROWS	equ	HEIGHT+2*GROW
restore_page
	movem.l	d7/a5,-(sp)
	lea	bands,a0
	move.l	#NOWHERE<<16+(-NOWHERE&$ffff),d0
	move.w	#HEIGHT/4-1,d1
.empty	rept	8
	move.l	d0,(a0)+
	endr
	dbra	d1,.empty
	tst.b	draw_bad			; then nothing will be drawn
	bne	.rows

	; The balls: x in 1/16 of a pixel, y and radius in half rows
	lea	data+TD_SIN,a0
	lea	draw_ring,a1
	lea	data+TD_BALL,a2
	lea	balls,a3
	moveq	#14,d7
	move.w	#NOWHERE,top_y
	move.w	#-NOWHERE,bottom_y
.ball	move.w	512(a0),d5			; cos
	move.w	(a0),d6				; sin
	lea	2*1024/BALLS(a0),a0
	move.w	8(a1),d0			; depth
	muls.w	d5,d0
	move.w	10(a1),d1
	muls.w	d6,d1
	add.l	d1,d0
	asr.l	d7,d0
	addi.l	#16384,d0
	bpl.s	.not_under
	moveq	#0,d0
.not_under
	lsr.l	#7,d0
	cmpi.w	#256,d0
	ble.s	.not_over
	move.w	#256,d0
.not_over
	move.w	(a2,d0.w*4),d3			; what the ring's radius is there, in rows
	mulu.w	draw_zoom,d3
	lsr.l	#8,d3
	move.w	2(a2,d0.w*4),d4			; and the ball's
	mulu.w	draw_zoom,d4
	lsr.l	#8,d4
	subi.w	#SHRINK,d4
	asr.w	#7,d4
	move.w	(a1),d0
	muls.w	d5,d0
	move.w	2(a1),d1
	muls.w	d6,d1
	add.l	d1,d0
	asr.l	d7,d0
	muls.w	d3,d0
	asr.l	d7,d0
	muls.w	#13107,d0			; 0.8, a pixel is wider than high
	asr.l	d7,d0
	asr.l	#4,d0
	addi.w	#WIDTH/2*16,d0
	move.w	d0,(a3)+
	move.w	4(a1),d0
	muls.w	d5,d0
	move.w	6(a1),d1
	muls.w	d6,d1
	add.l	d1,d0
	asr.l	d7,d0
	muls.w	d3,d0
	asr.l	d7,d0
	subi.l	#64,d0
	asr.l	#7,d0
	move.w	d0,(a3)+
	move.w	d4,(a3)+
	addq.l	#2,a3
	cmp.w	top_y,d0
	bge.s	.not_top
	move.w	d0,top_y
	lea	-8(a3),a4
.not_top
	cmp.w	bottom_y,d0
	ble.s	.not_bottom
	move.w	d0,bottom_y
	lea	-8(a3),a5
.not_bottom
	cmpa.l	#balls+8*BALLS,a3
	blo	.ball

	; One side from the top to the bottom, the other one back to the top
	move.l	a4,d6
	move.l	a5,d7
	move.l	a4,a3
	lea	bands+HEIGHT/2*8,a4
	bsr	.side
	move.l	d7,a3
	move.l	d6,d7
	lea	bands+HEIGHT/2*8+4,a4
	bsr	.side

	; Row by row: what the torus covers, and what remains of the last one
.rows	move.w	draw_index,d0
	lea	page_record,a0
	lea	(a0,d0.w*4),a0
	move.l	(a0),a2				; the page's record becomes the spare one
	move.l	spare_record,a1
	move.l	a1,(a0)
	move.l	a2,spare_record
	lea	GROW*8(a1),a1
	lea	bands,a0
	move.l	draw_page,a6
	move.l	#data+TD_BACK,d0
	sub.l	a6,d0
	move.l	d0,to_back
.row	movem.w	(a0)+,d0-d3
	cmp.w	d2,d0
	ble.s	.left
	exg	d0,d2
.left	cmp.w	d3,d1
	ble.s	.right
	exg	d1,d3
.right	cmpi.w	#NOWHERE,d2			; one side has nothing here
	beq.s	.closed
	cmp.w	d2,d1
	bge.s	.closed
	addq.w	#8,d1
	asr.w	#4,d1
	addq.w	#7,d2
	asr.w	#4,d2
	bra.s	.ends
.closed	move.w	#NOWHERE/16,d1
	move.w	#-NOWHERE/16,d2
.ends	addq.w	#7,d0
	asr.w	#4,d0
	addq.w	#8,d3
	asr.w	#4,d3
	move.w	d0,(a1)+
	move.w	d1,(a1)+
	move.w	d2,(a1)+
	move.w	d3,(a1)+

	OLD	0,d4,ble			; the last one, GROW larger
	subi.w	#GROW,d4
	OLD	6,d5,bge
	addi.w	#GROW,d5
	cmp.w	d5,d4
	bge	.next
	cmp.w	d3,d0
	bge	.all				; the next one is not in this row

	cmp.w	d0,d4				; left of it
	bge	.no_left
	move.w	d4,d6
	move.w	d0,d7
	cmp.w	d5,d7
	ble.s	.left_end
	move.w	d5,d7
.left_end
	bsr	.copy
.no_left
	cmp.w	d3,d5				; right of it
	ble	.no_right
	move.w	d3,d6
	cmp.w	d4,d6
	bge.s	.right_start
	move.w	d4,d6
.right_start
	move.w	d5,d7
	bsr	.copy
.no_right
	cmp.w	d2,d1				; and in its hole
	bge	.next
	OLD	2,d4,bge
	addi.w	#GROW,d4
	OLD	4,d5,ble
	subi.w	#GROW,d5
	cmp.w	d5,d4
	bge	.hole				; the last one had none here
	cmp.w	d4,d1
	bge	.no_from
	move.w	d1,d6
	move.w	d4,d7
	cmp.w	d2,d7
	ble.s	.from_end
	move.w	d2,d7
.from_end
	bsr	.copy
.no_from
	cmp.w	d2,d5
	bge	.next
	move.w	d5,d6
	cmp.w	d1,d6
	bge.s	.to_start
	move.w	d1,d6
.to_start
	move.w	d2,d7
	bsr	.copy
	bra	.next
.hole	move.w	d1,d6
	move.w	d2,d7
	bsr	.copy
	bra	.next
.all	move.w	d4,d6
	move.w	d5,d7
	bsr	.copy
.next	addq.l	#8,a2
	lea	LINE_BYTES(a6),a6
	cmpa.l	#bands+HEIGHT*8,a0
	blo	.row
	movem.l	(sp)+,d7/a5
	rts

.copy					; pixels D6 to D7 - 1 of the row at A6
	andi.w	#$fffe,d6
	sub.w	d6,d7
	subq.w	#1,d7
	lsr.w	#1,d7				; pairs - 1
	lea	(a6,d6.w*2),a5
	move.l	a5,a3
	adda.l	to_back,a3
.pair	move.l	(a3)+,(a5)+
	dbra	d7,.pair
	rts

.side					; balls from A3 to D7, A4 = middle row
	move.w	4(a3),d3			; radius
	move.w	2(a3),d1
	move.w	d1,d2
	andi.w	#1,d2				; the centre is between two rows
	move.w	d3,d4
	sub.w	d2,d4
	addq.w	#1,d4
	asr.w	#1,d4				; rows on each side of it
	subq.w	#1,d4
	bmi.s	.nothing
	lea	data+TD_WIDTH_AT,a0
	add.w	d3,d3
	add.w	d2,d3
	move.w	(a0,d3.w*2),d3
	lea	data+TD_WIDTH,a0
	adda.w	d3,a0
	sub.w	d2,d1
	ext.l	d1
	lsl.l	#2,d1
	lea	(a4,d1.l),a2			; the row above the centre or in it
	lsl.w	#3,d2
	lea	(a2,d2.w),a1			; and the one below
	move.w	(a3),d0
.line	move.w	(a0)+,d1
	move.w	d0,d2
	sub.w	d1,d2				; left end
	add.w	d0,d1				; right end
	cmp.w	(a1),d2
	bge.s	.a
	move.w	d2,(a1)
.a	cmp.w	2(a1),d1
	ble.s	.b
	move.w	d1,2(a1)
.b	cmp.w	(a2),d2
	bge.s	.c
	move.w	d2,(a2)
.c	cmp.w	2(a2),d1
	ble.s	.d
	move.w	d1,2(a2)
.d	addq.l	#8,a1
	subq.l	#8,a2
	dbra	d4,.line
.nothing
	cmp.l	a3,d7
	beq.s	.around
	addq.l	#8,a3
	cmpa.l	#balls+8*BALLS,a3
	blo	.side
	lea	balls,a3
	bra	.side
.around	rts

empty_records				; the pages have no torus yet
	lea	records,a0
	lea	page_record,a1			; spare_record is the last one
	moveq	#PAGES+1-1,d1
.record	move.l	a0,(a1)+
	move.w	#RECORD_ROWS-1,d0
.row	move.l	#(NOWHERE/16)<<16+NOWHERE/16,(a0)+
	move.l	#(-NOWHERE/16&$ffff)<<16+(-NOWHERE/16&$ffff),(a0)+
	dbra	d0,.row
	dbra	d1,.record
	rts
	endc

fill_pages				; the background on all of them
	move.l	page_base,a1
	moveq	#PAGES-1,d1
.page	lea	data+TD_BACK,a0
	move.w	#PAGE_BYTES/16-1,d0
.copy	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	move.l	(a0)+,(a1)+
	dbra	d0,.copy
	dbra	d1,.page
	rts

	ifnd	BENCH
DIGIT	equ	12<<HIRES			; bytes across
; Pictures a second over the last second, in the corner; behind it the pictures
; that were not drawn because a unit was lost, if there are any.
show_rate
	addq.l	#1,rate_pictures
	move.l	HZ200.w,d0
	move.l	d0,d1
	sub.l	rate_ticks,d0
	cmpi.l	#200,d0
	blo.s	.old
	move.l	d1,rate_ticks
	move.l	rate_pictures,d1
	clr.l	rate_pictures
	mulu.l	#2000,d1			; tenths
	divu.l	d0,d1
	move.l	d1,rate
.old	move.l	draw_page,a1
	lea	4*LINE_BYTES+8(a1),a1
	move.l	rate,d0
	divu.w	#100,d0
	bsr.s	.digit
	swap	d0
	ext.l	d0
	divu.w	#10,d0
	bsr.s	.digit
	move.l	d0,-(sp)
	moveq	#10,d0				; the point
	bsr.s	.digit
	move.l	(sp)+,d0
	swap	d0
	bsr.s	.digit
	move.l	errors,d0
	beq.s	.none
	addq.l	#8,a1
	divu.w	#10,d0
	swap	d0
.digit					; d0.w, a1 = where; keeps d0
	move.l	a1,a2
	sub.l	draw_page,a2
	add.l	#data+TD_BACK,a2
	move.w	d0,d1
	mulu.w	#7,d1
	lea	data+TD_FONT,a0
	add.l	d1,a0
	moveq	#7-1,d1
.line	move.b	(a0)+,d2
	moveq	#6-1,d3
	if	HIRES				; two pixels a dot
.dot	move.l	(a2)+,d4
	add.b	d2,d2
	bcc.s	.around
	moveq	#-1,d4
.around	move.l	d4,(a1)+
	else
.dot	move.w	(a2)+,d4
	add.b	d2,d2
	bcc.s	.around
	moveq	#-1,d4
.around	move.w	d4,(a1)+
	endc
	dbra	d3,.dot
	lea	LINE_BYTES-DIGIT(a1),a1
	lea	LINE_BYTES-DIGIT(a2),a2
	dbra	d1,.line
	lea	-7*LINE_BYTES+DIGIT(a1),a1
.none	rts
	endc

; -----------------------------------------------------------------------------
; Video: 256x240 true colour with wide pixels, HIRES 640x240, as in ps1_demo.s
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
	if	HIRES
	; RGB/TV, 50 Hz, 32 MHz / 2 per pixel; lines $4f..$22f
	move.l	#$01fe0199,$ffff8282.w
	move.l	#$00500071,$ffff8286.w
	move.l	#$012201b2,$ffff828a.w
	move.l	#$0271022f,$ffff82a2.w
	move.l	#$004f004f,$ffff82a6.w
	move.l	#$022f026b,$ffff82aa.w
	move.w	#$200,$ffff820a.w
	move.w	#$181,$ffff82c0.w
	moveq	#4,d0
	else
	cmpi.w	#2,monitor
	beq.s	.vga
	; RGB/TV, 50 Hz, 25.175 MHz / 4 per pixel; lines $4f..$22f
	move.l	#$00c70076,$ffff8282.w
	move.l	#$003f001e,$ffff8286.w
	move.l	#$007600ab,$ffff828a.w
	move.l	#$0271022f,$ffff82a2.w
	move.l	#$004f004f,$ffff82a6.w
	move.l	#$022f026b,$ffff82aa.w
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
	endc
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
	bra.s	video_base

; The Videl takes the address when it fetches the first line.  If that comes between two of the
; three bytes, a whole frame shows the wrong place.  So no interrupt may part them, and they wait
; while the beam is near that line: from 4 half lines before VDB to 3 after it.  Changes d0, d1.
video_base				; d0 = address; the low byte goes last
	move.w	sr,-(sp)
.near	move.w	(sp),sr				; interrupts may come in here
	ori.w	#$700,sr
	move.w	$ffff82a0.w,d1			; VFC, the half line the beam is in
	sub.w	$ffff82a8.w,d1			; VDB
	addq.w	#4,d1
	cmpi.w	#8,d1
	blo.s	.near
	swap	d0
	move.b	d0,$ffff8201.w
	swap	d0
	move.w	d0,-(sp)
	move.b	(sp)+,$ffff8203.w
	move.b	d0,$ffff820d.w
	move.w	(sp)+,sr
	rts

; -----------------------------------------------------------------------------
; Keyboard: TOS's scan code vector lies before the table Kbdvbase returns
; -----------------------------------------------------------------------------
keys_open
	move.w	#34,-(sp)			; Kbdvbase
	trap	#14
	addq.l	#2,sp
	move.l	d0,a0
	move.l	-(a0),old_keys
	move.l	a0,key_vector
	move.l	#key_event,(a0)
	rts
keys_close
	move.l	key_vector,a0
	move.l	old_keys,(a0)
	rts
key_event				; d0.b = scan code, bit 7 = released
	movem.l	d0/a0,-(sp)
	lea	keys,a0
	andi.w	#$ff,d0
	bclr	#7,d0
	bne.s	.up
	tst.b	(a0,d0.w)
	bne.s	.held
	st	(a0,d0.w)
	cmpi.b	#KEY_ESC,d0			; kept: a short press fits between two looks
	bne.s	.not_esc
	st	leave
.not_esc
	cmpi.b	#KEY_SPACE,d0
	bne.s	.held
	not.b	stopped
.held	movem.l	(sp)+,d0/a0
	rts
.up	sf	(a0,d0.w)
	movem.l	(sp)+,d0/a0
	rts

	ifd	BENCH
; -----------------------------------------------------------------------------
; Files of the benchmark
; -----------------------------------------------------------------------------
write_results
	lea	text_results,a0
	lea	results,a1
	moveq	#results_end-results,d1
write_file				; a0 = name, a1 = data, d1 = bytes
	movem.l	d1/a1,-(sp)
	clr.w	-(sp)
	pea	(a0)
	move.w	#60,-(sp)			; Fcreate
	trap	#1
	addq.l	#8,sp
	movem.l	(sp)+,d1/a1
	move.w	d0,d3
	bmi.s	.none
	pea	(a1)
	move.l	d1,-(sp)
	move.w	d3,-(sp)
	move.w	#64,-(sp)			; Fwrite
	trap	#1
	lea	12(sp),sp
	move.w	d3,-(sp)
	move.w	#62,-(sp)			; Fclose
	trap	#1
	addq.l	#4,sp
.none	rts

	ifd	CHECK
SHOTS	equ	(BENCH+CHECK-1)/CHECK
keep_page				; write it into a file of its own
	move.l	pictures,d0
	divu.w	#CHECK,d0
	swap	d0
	tst.w	d0
	bne.s	.no
	swap	d0
	lea	text_shot,a0
	ext.l	d0
	divu.w	#10,d0
	addi.b	#"0",d0
	move.b	d0,4(a0)
	swap	d0
	addi.b	#"0",d0
	move.b	d0,5(a0)
	move.l	draw_page,a1
	move.l	#PAGE_BYTES,d1
	bsr	write_file
	if	SHIP
	lea	text_rows,a0
	move.w	text_shot+4,4(a0)
	move.w	draw_index,d0			; what this page actually retained
	mulu.w	#HEIGHT*4,d0
	lea	records,a1
	adda.l	d0,a1
	move.l	#HEIGHT*4,d1
	bsr	write_file
	endc
	lea	HOST.w,a5
.no	rts
	endc
	endc

; -----------------------------------------------------------------------------
	data
	even
; command, address, words, from
dsp_loads
	dc.l	2,$200,DSP_REST,dsp_image+3*512	; the rest of the program
	dc.l	1,$40,96,data+TD_COLX			; at once columns 64 to 159
	dc.l	2,$40,96,data+TD_COLY
	dc.l	1,0,16,data+TD_OPX
	dc.l	2,0,16,data+TD_OPY
	if	PAIR_STREAM
	dc.l	2,$a0,MOST+1,data+TD_DISP
	endc
	dc.l	1,$800,2048,data+TD_INV
	dc.l	1,$1800,4*1536,data+TD_TEX
	dc.l	2,$c00,NVERT*3,data+TD_BASE
	dc.l	2,$c00+NVERT*3,NFACE*RECORD,data+TD_FACES
	dc.l	0
dsp_image	incbin	"torus_dsp.bin"
	even
	cnop	0,4
data		incbin	"torus_data.bin"
	even
text_machine	dc.b	"This demo needs an Atari Falcon030.",13,10,0
	if	HIRES
text_monitor	dc.b	"640 columns need an RGB monitor or a TV.",13,10,0
	else
text_monitor	dc.b	"This demo needs a colour monitor.",13,10,0
	endc
text_locked	dc.b	"The DSP is in use by another program.",13,10,0
text_dsp	dc.b	"The DSP did not start.",13,10,0
text_dma	dc.b	"The sound DMA is in use or has no route from the DSP.",13,10,0
text_stopped	dc.b	"The DSP has stopped sending.",13,10,0
	ifd	BENCH
text_results	dc.b	"TORUS.RES",0
	ifd	CHECK
text_shot	dc.b	"SHOT00.BIN",0
	if	SHIP
text_rows	dc.b	"ROWS00.BIN",0
	endc
	endc
	endc
	even

	bss
	even
old_ssp		ds.l	1
old_cache	ds.l	1
old_physbase	ds.l	1
old_width	ds.l	1
old_scroll	ds.l	1
old_control	ds.l	1
old_border	ds.l	1
old_htiming	ds.l	4
old_vtiming	ds.l	4
old_spshift	ds.w	1
old_sync	ds.w	1
old_shift	ds.w	1
monitor		ds.w	1
old_keys	ds.l	1
key_vector	ds.l	1
keys		ds.b	128
stopped		ds.b	1
leave		ds.b	1
dead		ds.b	1
draw_bad	ds.b	1
order_half	ds.b	1
	even
page_base	ds.l	1
order_base	ds.l	1			; page and buffer the DSP works for
order_code	ds.l	1
order_page	ds.w	1
draw_page	ds.l	1			; and the 68030
draw_code	ds.l	1
draw_index	ds.w	1
	if	PAIR_STREAM
order_palette	ds.l	1
draw_palette	ds.l	1
	endc
	ifeq	SHIP
order_zoom	ds.w	1
order_ring	ds.w	6			; the ring's plane in x, y, z of the camera
draw_zoom	ds.w	1
draw_ring	ds.w	6
top_y		ds.w	1
bottom_y	ds.w	1
	even
to_back		ds.l	1			; from a page to the background
page_record	ds.l	PAGES			; what is on them
spare_record	ds.l	1
	endc
flip_blank	ds.l	1
zoom		ds.w	1
angles		ds.w	3
	if	SHIP
flight_scale	ds.w	1
flight_x	ds.w	1
flight_y	ds.w	1
	endc
phase		ds.w	1
step		ds.l	1
moved		ds.l	1
last_ticks	ds.l	1
rate_ticks	ds.l	1
rate_pictures	ds.l	1
rate		ds.l	1
start_ticks	ds.l	1
mat_a		ds.w	9
mat_b		ds.w	9
mat_c		ds.w	9
matrix		ds.w	9
dsp_matrix	ds.l	12
results						; TORUS.RES: longs, times in 1/200 s
pictures	ds.l	1
all_ticks	ds.l	1
errors		ds.l	1
units		ds.l	1
back_ticks	ds.l	1
code_ticks	ds.l	1
wait_ticks	ds.l	1
bad_picture	ds.l	1			; the last one that was not drawn,
bad_units	ds.l	1			; what the DSP says it has sent, and
bad_flush	ds.l	1			; what the DMA has got beyond it
results_end
	cnop	0,4
	if	SHIP
draw_bounds	ds.l	1
empty_bounds	ds.l	HEIGHT			; zeroed BSS for a rejected frame
records		ds.l	HEIGHT*PAGES
	else
balls		ds.w	4*BALLS
bands		ds.w	4*HEIGHT
records		ds.w	4*RECORD_ROWS*(PAGES+1)
	endc
code_memory	ds.b	2*CODE_BYTES
page_memory	ds.b	PAGES*PAGE_BYTES+256
