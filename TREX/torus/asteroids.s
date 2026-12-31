; -----------------------------------------------------------------------------
; Asteroid field: an X-wing among rocks, in shots with cameras that move and pan
;
; Counterpart of asteroids_dsp.asm; OPTIMIZATION.md section 3.23f has the results.  The
; textures lie in the DSP, 4 bits a texel, and come over the SSI and the sound DMA's record
; channel as offsets into draw_pairs and pairs of palette indices, as in torus.s.
;
; A page is PAGE x SKY_ROWS pixels and holds the whole painted sky.  The screen is a window
; of 256 x 240 on it, and the Videl shows any part of the page for nothing.  So the camera
; can pan without a pixel being copied, and as it never turns, the perspective is right.
;
; HIRES (make asteroids_hires, RGB and TV only): 640 x 240 on a sky of 1600 x 360, too much for
; three pages in 4 MB.  There a page has rows of 640 pixels, and a pixel of the sky lies at column
; + 640 * row of it whatever the window shows, so that a row that leaves on one side runs into the
; next on the other.  Only what a pan uncovers has to be copied, see restore_page.
;
; The 68030 has the film: camera, ship and window, and the rocks of each shot.  For each picture
; it sends the DSP the objects that are seen, farthest first, each with its matrix, light
; and place.  Every object is a ball for all this: balls that do not touch each other can
; be sorted by the length of the tangent to them, whatever their size.
;
; The DSP works one picture ahead.  Of its stream the bounds of each object stay in memory until
; the page is used again: that is what gets the sky back then.  So there are PAGES + 2 buffers.
;
; Keys: Space stops and starts the film, the right arrow goes to the next shot, Esc leaves.
;
; BENCH=n   n pictures FLY_STEP ticks apart, then TORUS.RES (see results)
; CHECK=k   save every k-th picture to SHOTnn.BIN
; -----------------------------------------------------------------------------
	include	"src/xbios.s"
	include	"torus_data.i"
	include	"torus_dsp.i"

	xref	ssi_dma_claim
	xref	ssi_dma_release

WINDOW_ROWS	equ	240			; WINDOW, PAGE, SKY, SKY_ROWS are in torus_data.i
LINE_BYTES	equ	PAGE*2
SKY_BYTES	equ	SKY*2
PAGES		equ	3
CODES		equ	PAGES+2
	if	HIRES
PAGE_BYTES	equ	LINE_BYTES*SKY_ROWS+SKY_BYTES-LINE_BYTES
CODE_BYTES	equ	80*1024			; seen: 67 KB
	else
PAGE_BYTES	equ	LINE_BYTES*SKY_ROWS
CODE_BYTES	equ	64*1024
	endc
FLUSH		equ	33			; as in asteroids_dsp.asm
OBJECT		equ	18			; longs the DSP gets for one
LISTED		equ	(MOST_OBJECTS+1)*4	; bytes of a page's list of bounds

; The film: a record every EVERY ticks
F_EYE		equ	0			; 3 longs, 1/65536 of a unit
F_SHIP		equ	12			; 3 longs
F_MATRIX	equ	24			; 9 words, 1 = 16384
F_WINDOW	equ	42			; 2 words, 1/16 of a pixel
F_BYTES		equ	46
; A shot
S_START		equ	0			; its first tick
S_FILM		equ	4			; first record, from data on
S_ROCKS		equ	8			; first rock, from data on
S_COUNT		equ	12
S_BYTES		equ	16
; A rock; the ship is made to look like one
R_PLACE		equ	0			; 3 longs
R_SIZE		equ	12			; 65536 * K_Z * radius / the mesh's radius
R_SQUARE	equ	16			; (256 * radius)^2
R_TURNS		equ	20			; matrix and light for each step of a turn, from data on
R_PHASE		equ	24			; 65536 a turn
R_RATE		equ	26			; a tick
R_PALETTE	equ	28
R_SHAPE		equ	30			; * 2048
R_BYTES		equ	32

HOST		equ	$ffffa202		; status; data long at HOST+2
HOST_DATA	equ	2
HZ200		equ	$4ba
BLANKS		equ	$466
KEY_ESC		equ	$01
KEY_SPACE	equ	$39
KEY_RIGHT	equ	$4d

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
	lea	code_memory+CODES*CODE_BYTES,a1
	bsr	ssi_dma_claim
	lea	text_dma,a0
	tst.l	d0
	bne	.unlock
	move.l	#page_memory+255,d0
	clr.b	d0
	move.l	d0,page_base
	bsr	fill_pages
	bsr	video_open
	bsr	keys_open
	movec	cacr,d0
	move.l	d0,old_cache
	ori.w	#$0900,d0			; enable and clear the data cache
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
	move.l	HZ200.w,d0
	move.l	d0,last_ticks
	move.l	d0,rate_ticks
	move.l	d0,start_ticks
	bsr	scene
	bsr	order
	bsr	scene
.picture
	SINCE	d7
	bsr	dsp_answer			; one is complete
	tst.l	d0
	bmi	.dead
	bsr	record_stop
	movec	cacr,d1				; invalidate after DMA, before take reads the trailer
	ori.w	#$0800,d1
	movec	d1,cacr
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
	bsr	draw_pairs
	move.l	(sp)+,d7
	move.l	(sp)+,a5
.skip	TICKS	code_ticks,d7
	bsr	scene				; for the one after it, while the DSP is busy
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
	move.l	draw_window,d0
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

; Each command starts with a byte offset from .even, then an unsigned pixel index from the row
; that the last .base gave, or what the handler wants.  D1 and D3 stay zero-extended.
NEXT_PAIR macro
	move.w	(a0)+,d0
	move.w	(a0)+,d1
	lea	(a2,d1.l*2),a6
	jmp	(a5,d0.w)
	endm
draw_pairs
	move.l	draw_code,a0
	addq.l	#2,a0
	move.l	draw_window,a2
	move.l	a2,a3
	lea	data+TD_PAL,a4
	lea	.even(pc),a5
	move.l	draw_list,d2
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
	lea	(a4,d1.l*8),a1
	NEXT_PAIR
	ds.b	PAIR_BASE-(*-.even)
	lea	(a3,d1.l*8),a2
	NEXT_PAIR
	ds.b	PAIR_ROWS-(*-.even)
	move.l	d2,a6				; the page keeps where an object's bounds are:
	move.w	(a0),d1				; A0 at how many, the first row before it
	move.l	a0,(a6)+
	move.l	a6,d2
	lea	2(a0,d1.l*4),a0
	NEXT_PAIR
	ds.b	PAIR_END-(*-.even)
	move.l	d2,a6
	clr.l	(a6)
	rts

; Have the DSP make the picture of the scene for the next page, into the next buffer.
order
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
	add.l	scene_offset,d0
	move.l	d0,order_window
	if	HIRES
	move.l	scene_at,order_at
	endc
	moveq	#0,d0
	move.w	order_half,d0
	addq.w	#1,d0
	cmpi.w	#CODES,d0
	blo.s	.half
	moveq	#0,d0
.half	move.w	d0,order_half
	mulu.l	#CODE_BYTES,d0
	add.l	#code_memory,d0
	move.l	d0,order_code
	move.l	d0,d1
	bsr	record_start
	moveq	#3,d0				; PICTURE
	bsr	dsp_send
	move.w	seen_count,d7
	moveq	#0,d0
	move.w	d7,d0
	bsr	dsp_send
	lea	seen+4,a1
	bra.s	.next
.object	move.l	(a1),a0
	addq.l	#8,a1
	moveq	#OBJECT-1,d2
.word	SENDABLE
	move.l	(a0)+,HOST_DATA(a5)
	dbra	d2,.word
.next	dbra	d7,.object
	rts

; What the DSP has sent becomes what is drawn.  d0 = units it has sent, up to and
; with the $4e75.  If one was lost, that is not where it has to be.  If the DSP's ring
; had run dry, it would have gone round once more, 2048 units: far more than the FLUSH
; nops (and one that the transmitter may still take before it is switched off).
take
	move.l	order_code,a0
	move.l	a0,draw_code
	move.l	order_base,draw_page
	move.l	order_window,draw_window
	if	HIRES
	move.l	order_at,draw_at
	endc
	move.w	order_page,draw_index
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
	sf	draw_bad
	rts
.bad	addq.l	#1,errors
	move.l	pictures,bad_picture
	move.l	d0,bad_units
	move.l	d1,bad_flush
	rts

; -----------------------------------------------------------------------------
; The film
; -----------------------------------------------------------------------------
; d0 = tick of the film
motion
	ifd	BENCH
	move.l	step,d0
	addq.l	#1,step
	mulu.l	#FLY_STEP,d0
	else
	move.l	HZ200.w,d0
	move.l	d0,d1
	sub.l	last_ticks,d0
	move.l	d1,last_ticks
	tst.b	stopped
	beq.s	.moves
	moveq	#0,d0
.moves	add.l	moved,d0
	tst.b	skip_shot
	beq.s	.stay
	sf	skip_shot
	divul.l	#FILM_TICKS,d1:d0
	lea	data+TD_SHOTS,a0
.later	lea	S_BYTES(a0),a0			; the last shot is followed by the end of the film
	cmp.l	(a0),d1
	bhs.s	.later
	move.l	(a0),d0
.stay	move.l	d0,moved
	endc
	divul.l	#FILM_TICKS,d1:d0
	move.l	d1,d0
	rts

; What the DSP will get for the next picture: SEEN has distance and address of the objects,
; farthest first.  tools/make_asteroid_demo.py scene() has the same arithmetic.
scene
	move.l	a5,-(sp)
	bsr	motion
	move.l	d0,d1
	lsr.l	#3,d1
	andi.w	#7,d1				; the engines' light
	move.w	d1,ship_rock+R_PALETTE
	lea	data+TD_SHOTS,a5
.shot	cmp.l	S_BYTES+S_START(a5),d0
	blo.s	.found
	lea	S_BYTES(a5),a5
	bra.s	.shot
.found	sub.l	S_START(a5),d0
	move.w	d0,shot_tick

	; Between two records of the film
	moveq	#3,d1
	and.w	d0,d1				; quarters of the way
	lsr.w	#2,d0
	mulu.w	#F_BYTES,d0
	lea	data,a0
	add.l	S_FILM(a5),a0
	add.l	d0,a0
	lea	F_BYTES(a0),a1
	lea	eye,a2
	moveq	#6-1,d7
.long	move.l	(a0)+,d2
	move.l	(a1)+,d3
	sub.l	d2,d3
	muls.l	d1,d3
	asr.l	#2,d3
	add.l	d2,d3
	move.l	d3,(a2)+
	dbra	d7,.long
	lea	ship_turn,a2
	moveq	#9-1,d7
.word	bsr	between
	move.w	d3,(a2)+
	dbra	d7,.word
	bsr	between				; the window
	asr.w	#4,d3
	andi.w	#$fffe,d3
	move.w	d3,d4
	bsr	between
	asr.w	#4,d3
	ext.l	d3
	ext.l	d4
	move.l	d3,d0
	mulu.w	#LINE_BYTES,d0
	add.l	d4,d0
	add.l	d4,d0
	move.l	d0,scene_offset
	if	HIRES
	move.w	d4,scene_at
	move.w	d3,scene_at+2
	endc
	move.l	#WINDOW/2+(SKY-WINDOW)/2,d0
	sub.l	d4,d0
	moveq	#9,d1
	lsl.l	d1,d0
	move.l	d0,middle_x			; * 512
	move.l	#WINDOW_ROWS/2+(SKY_ROWS-WINDOW_ROWS)/2,d0
	sub.l	d3,d0
	lsl.l	#8,d0
	move.l	d0,middle_y			; * 256

	; The light as the ship sees it
	lea	ship_turn,a0
	lea	ship_turn+18,a1
	moveq	#14,d2
	moveq	#3-1,d7
.light	move.w	(a0),d0
	muls.w	#LIGHT_X,d0
	move.w	6(a0),d1
	muls.w	#LIGHT_Y,d1
	add.l	d1,d0
	move.w	12(a0),d1
	muls.w	#LIGHT_Z,d1
	add.l	d1,d0
	asr.l	d2,d0
	cmpi.w	#16384,d0
	ble.s	.not_over
	move.w	#16384,d0
.not_over
	cmpi.w	#-16384,d0
	bge.s	.not_under
	move.w	#-16384,d0
.not_under
	move.w	d0,(a1)+
	addq.l	#2,a0
	dbra	d7,.light

	clr.w	seen_count
	move.l	#items,item
	lea	ship_rock,a3
	bsr	look
	lea	data,a3
	add.l	S_ROCKS(a5),a3
	move.w	S_COUNT(a5),d7
	bra.s	.next
.rock	move.w	d7,-(sp)
	bsr	look
	move.w	(sp)+,d7
	lea	R_BYTES(a3),a3
.next	dbra	d7,.rock
	move.l	(sp)+,a5
	rts
between					; two words of the film, at D1 quarters: D3
	move.w	(a0)+,d2
	ext.l	d2
	move.w	(a1)+,d3
	ext.l	d3
	sub.l	d2,d3
	muls.w	d1,d3				; the film's steps are less than 32768
	asr.l	#2,d3
	add.w	d2,d3
	rts

; Is a ball in the window, seen along one axis?  Off the middle of the view its outline is an
; ellipse: longer than the ball is wide, and with its middle farther out than the ball's.
; Tangent of its angle in a register, its middle on the page << a shift, pixels a unit at a
; distance of 1, pixels of the window.  D4 = its radius at a distance of 1, D5 = the square of
; that, 1 = 16384.  D6 = clip it.  Changes d0-d3.
SEEN	macro
	move.w	\1,d0
	bpl.s	.up\@
	neg.w	d0
.up\@	move.w	d0,d1
	mulu.w	d5,d1
	moveq	#13,d3
	lsr.l	d3,d1
	mulu.w	#\4,d1
	moveq	#14,d2
	lsr.l	d2,d1				; more
	lsr.w	#1,d0
	addi.w	#16384,d0
	mulu.w	d4,d0
	lsr.l	d2,d0
	move.l	d0,-(sp)
	mulu.w	d5,d0
	lsr.l	d3,d0
	add.l	(sp)+,d0
	mulu.w	#\4,d0
	lsr.l	d2,d0
	addq.l	#2,d0				; half
	add.l	d1,d0
	move.l	\2,d1
	moveq	#\3,d3
	asr.l	d3,d1
	move.l	d1,d2
	add.l	d0,d2
	bmi	.out				; wholly to the left of it or above
	sub.l	d0,d1
	bpl.s	.low\@
	st	d6
.low\@	cmpi.l	#\5,d1
	bge	.out
	cmpi.l	#\5,d2
	blt.s	.high\@
	st	d6
.high\@
	endm

; One object at A3.  If it is seen, it goes to SEEN.
look
	move.l	R_PLACE(a3),d0
	sub.l	eye,d0
	move.l	R_PLACE+4(a3),d1
	sub.l	eye+4,d1
	move.l	R_PLACE+8(a3),d2		; ahead of the camera
	sub.l	eye+8,d2
	move.l	R_SIZE(a3),d3
	move.l	d3,d4
	lsr.l	#1,d4
	cmp.l	d4,d2
	ble	.out
	move.l	d2,d4
	add.l	d4,d4				; to its sides at most two units a unit
	move.l	d0,d5
	bpl.s	.right
	neg.l	d5
.right	cmp.l	d4,d5
	bge	.out
	move.l	d1,d6
	bpl.s	.below
	neg.l	d6
.below	cmp.l	d4,d6
	bge	.out

	; Size on the page: 32768 is as near as a mesh may come
	moveq	#17,d7
	move.l	d3,d4
	lsr.l	d7,d4
	moveq	#15,d7
	lsl.l	d7,d3
	divu.l	d2,d4:d3
	cmpi.l	#32768,d3
	bhs	.out
	cmpi.w	#Q_LEAST,d3
	blo	.out
	move.l	d3,a2				; Q

	; Tangent to the ball: (d / 256)^2 - radius^2
	move.l	d0,a0				; signs
	move.l	d1,a1
	moveq	#0,d3
	asr.l	#8,d0
	muls.l	d0,d0
	add.l	d0,d3
	asr.l	#8,d1
	muls.l	d1,d1
	add.l	d1,d3
	move.l	d2,d0
	asr.l	#8,d0
	muls.l	d0,d0
	add.l	d0,d3
	sub.l	R_SQUARE(a3),d3
	move.l	d3,distance

	; Tangents of the angles, 1 = 16384
	moveq	#18,d3
	moveq	#14,d4
	move.l	d5,d0
	lsr.l	d3,d0
	lsl.l	d4,d5
	divu.l	d2,d0:d5
	move.l	d6,d0
	lsr.l	d3,d0
	lsl.l	d4,d6
	divu.l	d2,d0:d6
	move.l	a0,d0
	bpl.s	.x
	neg.l	d5
.x	move.l	a1,d0
	bpl.s	.y
	neg.l	d6
.y	move.l	d5,a0				; X, Y
	move.l	d6,a1
	moveq	#SHIFT_X,d3
	move.w	d5,d0
	muls.w	#SCALE_X,d0
	asr.l	d3,d0
	if	HIRES
	moveq	#11,d3
	endc
	add.l	middle_x,d0
	move.l	d0,place_x
	move.w	d6,d0
	muls.w	#SCALE_Y,d0
	asr.l	d3,d0
	add.l	middle_y,d0
	move.l	d0,place_y

	; Is it on the page, and wholly?
	move.w	a2,d4
	mulu.w	#5,d4
	lsr.l	#4,d4
	move.w	d4,d5
	mulu.w	d5,d5
	moveq	#14,d0
	lsr.l	d0,d5
	moveq	#0,d6
	move.w	a0,d7
	SEEN	d7,place_x,9,PIXELS_X,WINDOW
	move.w	a1,d7
	SEEN	d7,place_y,8,PIXELS_Y,WINDOW_ROWS

	; What the DSP gets.  A4 = matrix and light, D7 = Q, A6 = where to
	move.l	item,a6
	move.w	a2,d7
	cmpa.l	#ship_rock,a3
	bne.s	.rock
	lea	ship_turn,a4
	moveq	#0,d5				; its mesh is the first
	bra.s	.turned
.rock	move.w	shot_tick,d0
	muls.w	R_RATE(a3),d0
	add.w	R_PHASE(a3),d0
	lsr.w	#6,d0
	mulu.w	#24,d0
	lea	data,a4
	add.l	R_TURNS(a3),a4
	add.l	d0,a4
	moveq	#1*8,d5				; the nearer, the more faces
	cmpi.w	#LOD_1,d7
	bhs.s	.turned
	addq.w	#8,d5
	cmpi.w	#LOD_2,d7
	bhs.s	.turned
	addq.w	#8,d5
.turned	andi.w	#1,d6
	or.w	d5,d6				; mesh and clipping

	lea	12(a4),a2			; row z, and what of it goes to x and y
	moveq	#7,d3				; a quarter of x and half of y: they can be
	moveq	#8,d5				; longer than 1
	moveq	#3-1,d4
.depth	move.w	(a2)+,d0
	move.w	d0,d1
	muls.w	d7,d1
	asr.l	#6,d1
	move.l	d1,(a6)
	move.w	(a4),d1
	ext.l	d1
	lsl.l	d3,d1
	move.w	a0,d2
	muls.w	d0,d2
	asr.l	d3,d2
	sub.l	d2,d1
	move.l	d1,3*4(a6)
	move.w	6(a4),d1
	ext.l	d1
	lsl.l	d5,d1
	move.w	a1,d2
	muls.w	d0,d2
	asr.l	#6,d2
	sub.l	d2,d1
	move.l	d1,6*4(a6)
	addq.l	#2,a4
	addq.l	#4,a6
	dbra	d4,.depth
	lea	6*4(a6),a6
	moveq	#9,d5
	moveq	#3-1,d4
.light	move.w	(a2)+,d0
	ext.l	d0
	lsl.l	d5,d0
	cmpi.l	#$7fffff,d0
	ble.s	.fits
	move.l	#$7fffff,d0
.fits	move.l	d0,(a6)+
	dbra	d4,.light

	; Scales: K * Q / 32768
	andi.l	#$ffff,d7
	moveq	#15,d3
	moveq	#17,d4
	move.l	#K_X,d0
	mulu.l	d7,d1:d0
	lsr.l	d3,d0
	lsl.l	d4,d1
	or.l	d1,d0
	move.l	d0,(a6)+
	move.l	#K_Y,d0
	mulu.l	d7,d1:d0
	lsr.l	d3,d0
	lsl.l	d4,d1
	or.l	d1,d0
	move.l	d0,(a6)+
	move.l	place_x,d0
	addi.l	#255,d0				; for rounding at the middle of a pixel
	move.l	d0,(a6)+
	move.l	place_y,d0
	lsl.l	#4,d0
	move.l	d0,(a6)+
	moveq	#0,d0
	move.w	R_PALETTE(a3),d0
	moveq	#11,d1
	lsl.l	d1,d0
	move.l	d0,(a6)+
	moveq	#0,d0
	move.w	d6,d0
	or.w	R_SHAPE(a3),d0
	move.l	d0,(a6)+

	; Into the row, before what is nearer
	move.l	distance,d0
	move.l	item,d1
	move.l	a6,item
	move.w	seen_count,d2
	addq.w	#1,seen_count
	lea	seen,a0
	lea	(a0,d2.w*8),a0
	bra.s	.compare
.nearer	move.l	-4(a0),4(a0)
	move.l	-8(a0),(a0)
	subq.l	#8,a0
.compare
	subq.w	#1,d2
	bmi.s	.here
	cmp.l	-8(a0),d0
	bgt.s	.nearer
.here	move.l	d0,(a0)+
	move.l	d1,(a0)
.out	rts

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
; The sky again where the objects of the page's last picture were.  Their bounds are still in
; the DSP's stream, and WINDOWS knows which part of the page was shown.
	ifeq	HIRES
restore_page
	movem.l	d7/a5,-(sp)
	move.w	draw_index,d0
	mulu.w	#LISTED,d0
	lea	lists,a4
	add.l	d0,a4
	move.l	a4,draw_list			; draw_pairs makes a new one there
	move.w	draw_index,d0
	lea	windows,a0
	lea	(a0,d0.w*4),a0
	move.l	draw_page,a5
	move.l	#data+TD_BACK,d5
	sub.l	a5,d5				; from the page to the sky
	move.l	draw_window,d0
	sub.l	a5,d0
	add.l	(a0),a5
	move.l	d0,(a0)
	ifnd	BENCH
	lea	RATE_AT(a5),a2			; the number in the corner
	moveq	#7-1,d1
.number	lea	(a2,d5.l),a1
	moveq	#RATE_BYTES/4-1,d0
.pair	move.l	(a1)+,(a2)+
	dbra	d0,.pair
	lea	LINE_BYTES-RATE_BYTES(a2),a2
	dbra	d1,.number
	endc
.object	move.l	(a4)+,d0
	beq.s	.done
	move.l	d0,a3
	move.w	-2(a3),d0			; the first row
	move.w	(a3)+,d7
	mulu.w	#LINE_BYTES,d0
	lea	(a5,d0.l),a0
	bra.s	.next
.row	move.w	(a3)+,d0			; first and past byte
	move.w	(a3)+,d1
	andi.w	#$fffc,d0
	sub.w	d0,d1
	ble.s	.empty
	lea	(a0,d0.w),a2
	lea	(a2,d5.l),a1
	addq.w	#3,d1
	lsr.w	#2,d1
	move.w	d1,d2
	neg.w	d2
	andi.w	#7,d2
	subq.w	#1,d1
	lsr.w	#3,d1
	jmp	.copy(pc,d2.w*2)
.copy	rept	8
	move.l	(a1)+,(a2)+
	endr
	dbra	d1,.copy
.empty	lea	LINE_BYTES(a0),a0
.next	dbra	d7,.row
	bra.s	.object
.done	move.l	draw_list,a0
	clr.l	(a0)				; if this picture is not drawn
	movem.l	(sp)+,d7/a5
	rts

fill_pages				; the sky on all of them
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
	else
; First the sky where the old picture's objects were, in the old window; then what the new
; one shows and the old one did not: rows above or below, and columns beside the others.
restore_page
	movem.l	d7/a5,-(sp)
	move.w	draw_index,d0
	mulu.w	#LISTED,d0
	lea	lists,a4
	add.l	d0,a4
	move.l	a4,draw_list			; draw_pairs makes a new one there
	move.w	draw_index,d0
	lea	windows,a0
	lea	(a0,d0.w*4),a0
	move.w	(a0),d5				; the old window's column and row on the sky
	move.w	2(a0),d6
	move.l	draw_at,(a0)
	move.w	draw_at,d0
	sub.w	d5,d0
	bpl.s	.apart
	neg.w	d0
.apart	cmpi.w	#WINDOW,d0
	bhs	.uncover			; another part of the sky altogether

	move.w	d5,d0
	move.w	d6,d1
	bsr	sky_place
	move.l	a2,a5				; the old window on the page,
	move.l	a1,d4
	sub.l	a5,d4				; from there to the sky in its first row
	ifnd	BENCH
	lea	RATE_AT(a5),a2			; the number in the corner
	lea	4*SKY_BYTES+8(a1),a1
	moveq	#7-1,d1
.number	moveq	#RATE_BYTES/4-1,d0
.pair	move.l	(a1)+,(a2)+
	dbra	d0,.pair
	lea	SKY_BYTES-RATE_BYTES(a1),a1
	lea	LINE_BYTES-RATE_BYTES(a2),a2
	dbra	d1,.number
	endc
.object	move.l	(a4)+,d0
	beq.s	.uncover
	move.l	d0,a3
	move.w	-2(a3),d0			; the first row
	move.w	(a3)+,d7
	move.w	d0,d1
	mulu.w	#SKY_BYTES-LINE_BYTES,d1
	add.l	d4,d1
	move.l	d1,a6				; from the page to the sky in this row
	mulu.w	#LINE_BYTES,d0
	lea	(a5,d0.l),a0
	bra.s	.next
.row	move.w	(a3)+,d0			; first and past byte
	move.w	(a3)+,d1
	andi.w	#$fffc,d0
	sub.w	d0,d1
	ble.s	.empty
	lea	(a0,d0.w),a2
	lea	(a2,a6.l),a1
	addq.w	#3,d1
	lsr.w	#2,d1
	move.w	d1,d2
	neg.w	d2
	andi.w	#7,d2
	subq.w	#1,d1
	lsr.w	#3,d1
	jmp	.copy(pc,d2.w*2)
.copy	rept	8
	move.l	(a1)+,(a2)+
	endr
	dbra	d1,.copy
.empty	lea	LINE_BYTES(a0),a0
	lea	SKY_BYTES-LINE_BYTES(a6),a6
.next	dbra	d7,.row
	bra.s	.object

.uncover
	move.l	draw_list,a0
	clr.l	(a0)				; if this picture is not drawn
	move.w	draw_at+2,d1
	move.w	#WINDOW_ROWS,d7
	sub.w	d1,d6				; how far the old window was below the new one
	beq.s	.beside
	bpl.s	.above
	neg.w	d6
	sub.w	d6,d7				; rows that both show, from D1 on
	movem.w	d1/d5/d7,-(sp)
	add.w	d7,d1
	bra.s	.rows
.above	sub.w	d6,d7
	move.w	d1,d0
	add.w	d6,d0
	movem.w	d0/d5/d7,-(sp)
.rows	move.w	d6,d7
	move.w	draw_at,d0
	move.w	#WINDOW,d2
	bsr.s	sky_block
	movem.w	(sp)+,d1/d5/d7
.beside	move.w	draw_at,d0
	move.w	d5,d2
	sub.w	d0,d2				; how far it was to the right
	beq.s	.done
	bmi.s	.right
	cmpi.w	#WINDOW,d2
	bls.s	.columns
	move.w	#WINDOW,d2
	bra.s	.columns
.right	neg.w	d2
	cmpi.w	#WINDOW,d2
	bls.s	.some
	move.w	#WINDOW,d2
.some	addi.w	#WINDOW,d0
	sub.w	d2,d0
.columns
	bsr.s	sky_block
.done	movem.l	(sp)+,d7/a5
	rts

; D0, D1 = column and row of the sky: A1 = there, A2 = its place on the page.  Changes d0-d1.
sky_place
	ext.l	d0
	add.l	d0,d0
	move.l	d0,a1
	move.l	d0,a2
	move.w	d1,d0
	mulu.w	#SKY_BYTES,d0
	mulu.w	#LINE_BYTES,d1
	add.l	d0,a1
	add.l	d1,a2
	add.l	#data+TD_BACK,a1
	add.l	draw_page,a2
	rts

; From column D0 and row D1 of the sky on, D2 columns (an even number) and D7 rows, neither 0,
; to the page.
sky_block
	bsr.s	sky_place
	move.w	d2,d3
	add.w	d3,d3
	move.w	#SKY_BYTES,a3
	sub.w	d3,a3
	move.w	#LINE_BYTES,a4
	sub.w	d3,a4
	lsr.w	#1,d2				; longs
	move.w	d2,d3
	neg.w	d3
	andi.w	#7,d3
	subq.w	#1,d2
	lsr.w	#3,d2
	subq.w	#1,d7
.row	move.w	d2,d1
	jmp	.copy(pc,d3.w*2)
.copy	rept	8
	move.l	(a1)+,(a2)+
	endr
	dbra	d1,.copy
	add.l	a3,a1
	add.l	a4,a2
	dbra	d7,.row
	rts

fill_pages				; WINDOWS says that all show the sky's corner
	moveq	#PAGES-1,d0
.page	move.l	d0,-(sp)
	mulu.l	#PAGE_BYTES,d0
	add.l	page_base,d0
	move.l	d0,draw_page
	moveq	#0,d0
	moveq	#0,d1
	move.w	#WINDOW,d2
	move.w	#WINDOW_ROWS,d7
	bsr.s	sky_block
	move.l	(sp)+,d0
	dbra	d0,.page
	rts
	endc

	ifnd	BENCH
DIGIT	equ	12<<HIRES			; bytes across
RATE_AT	equ	4*LINE_BYTES+8			; in the window; 7 rows
RATE_BYTES equ	5*DIGIT+8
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
.old	if	HIRES
	move.w	draw_at,d0
	move.w	draw_at+2,d1
	bsr	sky_place
	lea	4*SKY_BYTES+8(a1),a3		; the sky there
	endc
	move.l	draw_window,a1
	lea	RATE_AT(a1),a1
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
	beq	.none
	addq.l	#8,a1
	if	HIRES
	addq.l	#8,a3
	endc
	divu.w	#10,d0
	swap	d0
.digit					; d0.w, a1 = where; keeps d0
	if	HIRES
	move.l	a3,a2
	lea	DIGIT(a3),a3
	else
	move.l	a1,a2
	sub.l	draw_page,a2
	add.l	#data+TD_BACK,a2
	endc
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
	lea	SKY_BYTES-DIGIT(a2),a2
	dbra	d1,.line
	lea	-7*LINE_BYTES+DIGIT(a1),a1
.none	rts
	endc

; -----------------------------------------------------------------------------
; Video: 256x240 true colour with wide pixels out of longer lines, HIRES 640x240, as in torus.s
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
	move.w	#WINDOW,$ffff8210.w		; words that are shown of a line,
	move.w	#PAGE-WINDOW,$ffff820e.w	; and between two of them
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
video_base				; d0 = address; the low byte goes last
	swap	d0
	move.b	d0,$ffff8201.w
	swap	d0
	move.w	d0,-(sp)
	move.b	(sp)+,$ffff8203.w
	move.b	d0,$ffff820d.w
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
	cmpi.b	#KEY_RIGHT,d0
	bne.s	.not_right
	st	skip_shot
.not_right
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
	if	HIRES
	move.l	draw_window,a1			; there is nothing else in its rows
	else
	move.l	draw_window,a2			; the window, without the rest of the page
	lea	shot,a1
	move.w	#WINDOW_ROWS-1,d1
.row	moveq	#WINDOW/2-1,d2
.pair	move.l	(a2)+,(a1)+
	dbra	d2,.pair
	lea	LINE_BYTES-WINDOW*2(a2),a2
	dbra	d1,.row
	lea	shot,a1
	endc
	move.l	#WINDOW*2*WINDOW_ROWS,d1
	bsr	write_file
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
	dc.l	2,$a0,MOST+1,data+TD_DISP
	dc.l	1,$800,2048,data+TD_INV
	dc.l	1,$1800,4*1536,data+TD_TEX
	dc.l	2,LOW_ROOM,LOW_WORDS,data+TD_LOW	; meshes
	dc.l	2,$c00,HIGH_WORDS,data+TD_HIGH
	dc.l	1,XFORMS,FORM_WORDS,data+TD_FORMS	; what the rocks are mixed from
	dc.l	0
eye		dc.l	0,0,0				; the scene, from the film
ship_rock	dc.l	0,0,0				; its place comes next there
		dc.l	SHIP_SIZE,SHIP_SQUARE,0
		dc.w	0,0,0,0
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
skip_shot	ds.b	1
leave		ds.b	1
dead		ds.b	1
draw_bad	ds.b	1
	even
page_base	ds.l	1
order_base	ds.l	1			; page, window and buffer the DSP works for
order_window	ds.l	1
order_code	ds.l	1
order_page	ds.w	1
order_half	ds.w	1
	if	HIRES
scene_at	ds.w	2			; column and row of the window on the sky
order_at	ds.w	2
draw_at		ds.w	2
	endc
draw_page	ds.l	1			; and the 68030
draw_window	ds.l	1
draw_code	ds.l	1
draw_list	ds.l	1
draw_index	ds.w	1
	even
flip_blank	ds.l	1
step		ds.l	1
moved		ds.l	1
last_ticks	ds.l	1
rate_ticks	ds.l	1
rate_pictures	ds.l	1
rate		ds.l	1
scene_offset	ds.l	1			; of the window, from the page on
middle_x	ds.l	1			; straight ahead on the window, * 512
middle_y	ds.l	1			; * 256
place_x		ds.l	1			; the same of an object
place_y		ds.l	1
distance	ds.l	1
item		ds.l	1
shot_tick	ds.w	1
ship_turn	ds.w	9+3			; matrix and light
seen_count	ds.w	1
seen		ds.l	2*MOST_OBJECTS		; distance, address of what the DSP gets
items		ds.l	OBJECT*MOST_OBJECTS
windows		ds.l	PAGES			; where the last window of each page is; HIRES as in DRAW_AT
lists		ds.b	LISTED*PAGES		; its objects' bounds, 0 ends
results						; as tools/make_asteroid_demo.py reads them
pictures	ds.l	1
all_ticks	ds.l	1
errors		ds.l	1
units		ds.l	1
back_ticks	ds.l	1
code_ticks	ds.l	1
wait_ticks	ds.l	1
bad_picture	ds.l	1
bad_units	ds.l	1
bad_flush	ds.l	1
results_end
start_ticks	ds.l	1
	ifd	CHECK
	ifeq	HIRES
shot		ds.b	WINDOW*2*WINDOW_ROWS
	endc
	endc
	cnop	0,4
code_memory	ds.b	CODES*CODE_BYTES
page_memory	ds.b	PAGES*PAGE_BYTES+256

	end
