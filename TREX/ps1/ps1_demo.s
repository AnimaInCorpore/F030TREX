; =============================================================================
; The PlayStation T-Rex demo on the Falcon030, 256x240 true colour.
;
; Everything that decides what is on screen follows the original executable:
; motion filters, camera, morph targets, projection, culling, depth sort,
; lights, fog and textures (OPTIMIZATION.md, section 1.5).  The 68030 runs the
; motion and copies textured spans; the DSP56001 morphs, transforms, culls,
; sorts, finds what is visible, lights it and builds the spans (ps1_dsp.asm).
; Both work at the same time, the DSP one picture ahead.
;
; Build switches:  HIRES         the original's 640x240 instead (RGB or TV only)
;                  WINDOWED      with HIRES: show only what the model reaches, for
;                                tests (window640.s); WINDOW_MODE=n at the start
;                  PS1_BENCH=n   show every step, stop after n, write a report
;                  PS1_DUMP      with PS1_BENCH: also write every picture
;                  PS1_SERIAL, PS1_STREAM=n, PS1_DSP (with PS1_SERIAL)  see draw
;                  STAY          do not leave after 100 s without input
;                  SHOW          go on after the original's show with a camera
;                                tour, tour.s, 120 s in all; then leave
;                  PS1_TRACE     without PS1_BENCH: log step, time, camera and
;                                pad of every picture, written at the end
;                  SCENE         a scene of tools/make_scene_demo.py instead of the
;                                T-Rex: ready poses in a loop, a fixed camera, a
;                                backdrop with shadows, no music (section 1.6)
;                  SILENT        a scene with sounds, sound.bin, without them
;                  SOUND_TRACE   they are logged: SOUND.RES at the end (sound.s)
;                  LIVE_SEED=n   a live scene's first random number, for tests;
;                  LIVE_LATE=n   and a start n x 336 steps later (frost.s: 192)
; =============================================================================

	include	"src/gemdos.s"
	include	"src/xbios.s"
	ifd	SCENE
	include	"scene.i"			; sizes, too
	ifd	SOUNDS
	ifnd	SILENT
SOUND		equ	1
	endc
	endc
	include	"scene_dsp.i"
	else
	include	"ps1_data.i"
	ifd	HIRES
	include	"ps1_dsp640.i"
	else
	include	"ps1_dsp.i"
	endc
	endc

	ifnd	SCENE
MUSIC		equ	1
	endc
	ifd	LV_MANTA			; the other demo of the disc, manta.s: it goes
MUSIC		equ	1			; by the pad and the clock as the T-Rex does
	else
SPRITES		equ	0
	ifd	SCENE
	ifd	LV_RIDGE			; the race's drive, ridge.s: a film with music
MUSIC		equ	1
	ifnd	PS1_BENCH
	ifnd	LV_SHOW			; costs the shows pictures (1.5d)
RIDGE_PACED	equ	1
	endc
	endc
	else
MUSIC		equ	0
	endc
	endc
	endc

	xref	ssi_dma_claim
	xref	ssi_dma_release

	ifnd	SCENE
	ifd	HIRES
WIDTH		equ	640
	else
WIDTH		equ	256
	endc
HEIGHT		equ	240
	endc
WIDE		equ	WIDTH/512		; 1: columns do not fit a byte
LINE_BYTES	equ	WIDTH*2
PAGE_BYTES	equ	LINE_BYTES*(HEIGHT+16)	; 16 spare rows: a damaged stream
						; cannot write past them
PAGES		equ	3
SPARES		equ	LIVE&WIDE		; as many again: the next shot's (14 MB)
	ifd	SCENE
	ifd	LV_MANTA
BANDS		equ	HEIGHT/8		; each two longs, for eight rows of cells
	else
BANDS		equ	1			; not used: F_CELLS says what is covered
	endc
STREAM_BYTES	equ	STREAM_KB*1024*(1+WIDE*(1+LIVE*4)) ; LIVE: whatever comes
	else
BANDS		equ	HEIGHT/8
	ifd	HIRES
STREAM_BYTES	equ	192*1024		; seen in 540 random views: 83 KB
	else
STREAM_BYTES	equ	256*1024		; two of them
	endc
	endc
	ifnd	SCENE
SHADES		equ	44			; light levels of a tint, as in ps1_dsp.asm
BANKS		equ	4*SHADES
CLUT_BYTES	equ	BANKS*512
VERTICES	equ	1376
TRIANGLES	equ	2724
DIRECT		equ	0
SETS		equ	1
LIVE		equ	0
	endc
	ifd	HIRES
HOLES		equ	3*64			; 53, each once a slice of the picture
	else
HOLES		equ	64			; see-through triangles; there are 53
	endc
DSP_COVER	equ	$0040			; table addresses in ps1_dsp.asm
DSP_XGRAD	equ	$00ff
DSP_XINV	equ	$0500
	ifnd	SCENE
DSP_YTRI	equ	$11fa
DSP_XUV		equ	$12e0
DSP_YNORM	equ	DSP_YTRI+3*TRIANGLES
DSP_XPROJ	equ	$2a7c
	endc
TOS_LOADER	equ	$3ea9			; X address of TOS's DSP loader
TOS_LOADER_WORDS equ	$7f41-$7ea9

HOST		equ	$ffffa202		; status; data long at HOST+2
HOST_DATA	equ	2
HZ200		equ	$4ba
	if	LIVE&(1-MUSIC)
DELAY_MAX	equ	5*STEP_TIME/2		; the pages hold three steps at most: with
						; more every third picture waits so long
						; that the next step is late, and stays so
	else
DELAY_MAX	equ	60*256			; 300 ms, in 1/256 ticks as due
	endc
DELAY_SPARE	equ	2*256			; time to spare that is kept
DELAY_PICTURES	equ	16			; looked at before the delay shrinks

	ifd	SCENE
KEEP_STEPS	set	1			; each picture's step number
	endc
	ifd	PS1_TRACE
KEEP_STEPS	set	1
	endc
	ifd	SHOW
STAY		set	1
	endc
	ifd	PS1_BENCH
STAY		set	1
	endc

	ifnd	PS1_BENCH		; a start page, but not where a program is
	ifnd	PS1_TRACE		; measured
INFO_PAGE	equ	1
INFO_TICKS	equ	20*200			; then it starts without a key
	endc
	endc

; Pad bits of the original's input word
P_L2		equ	0
P_R2		equ	1
P_L1		equ	2
P_R1		equ	3
P_TRIANGLE	equ	4
P_CIRCLE	equ	5
P_CROSS		equ	6
P_SQUARE	equ	7
P_SELECT	equ	8
P_NEAR		equ	9			; not the original's: the port's own
P_FAR		equ	10			; zoom keys, in bits it leaves free
P_UP		equ	12
P_RIGHT		equ	13
P_DOWN		equ	14
P_LEFT		equ	15

SENDABLE macro				; room for one word
.s\@	btst	#1,(a5)
	beq.s	.s\@
	endm
SENDABLE2 macro				; room for two words
.s\@	btst	#2,(a5)
	beq.s	.s\@
	endm
READABLE macro
.s\@	btst	#0,(a5)
	beq.s	.s\@
	endm
STAMP	macro				; PS1_BENCH: time since the last one
	ifd	PS1_BENCH
	moveq	#\1*4,d0
	bsr	bench_stamp
	endc
	endm

; The sound DMA's playback, for the music and the scenes' sound.  Only its half
; of the registers is touched, and it only while the record channel is not
; looked at.
PLAY	macro				; \2 bytes at \1, over and over; uses d0-d1
	move.b	$ffff8901.w,d0
	andi.b	#$70,d0				; the playback registers, stopped
	move.b	d0,$ffff8901.w
	move.l	#\1,d1
	swap	d1
	move.b	d1,$ffff8903.w
	swap	d1
	move.w	d1,-(sp)
	move.b	(sp)+,$ffff8905.w
	move.b	d1,$ffff8907.w
	add.l	#\2,d1
	swap	d1
	move.b	d1,$ffff890f.w
	swap	d1
	move.w	d1,-(sp)
	move.b	(sp)+,$ffff8911.w
	move.b	d1,$ffff8913.w
	ori.b	#3,d0				; play, repeat
	move.b	d0,$ffff8901.w
	endm
PLAYED	macro				; d0 = address it is at; uses d1
	move.b	$ffff8901.w,d0
	bclr	#7,d0				; look at the playback address
	move.b	d0,$ffff8901.w
.again\@	move.b	$ffff890b.w,d1
	moveq	#0,d0
	move.b	$ffff8909.w,d0
	swap	d0
	move.b	$ffff890b.w,d0
	cmp.b	d0,d1
	bne.s	.again\@
	lsl.w	#8,d0
	endm

	text
start
	clr.l	-(sp)
	move.w	#$20,-(sp)
	trap	#1
	addq.l	#6,sp
	move.l	d0,old_ssp

	bsr	check_machine
	tst.l	d0
	bne	.refuse
	ifd	INFO_PAGE
	bsr	info_show			; read while the tables are built
	endc
	bsr	make_buffers
	ifnd	SCENE
	bsr	make_cluts
	bsr	make_poses
	endc
	bsr	make_triangle_table
	; Dsp_ExecBoot from the supervisor may never come back on TOS 4.04
	; (F030Arcade PORTING.md), so boot the DSP in user mode.
	move.l	old_ssp,-(sp)
	move.w	#$20,-(sp)
	trap	#1
	addq.l	#6,sp
	bsr	dsp_boot
	move.l	d0,d3
	clr.l	-(sp)
	move.w	#$20,-(sp)
	trap	#1
	addq.l	#6,sp
	move.l	d0,old_ssp
	lea	text_locked,a0
	tst.l	d3
	bne	.refuse
	bsr	dsp_start
	tst.l	d0
	bne	.refuse
	move.l	stream_base,a0
	move.l	a0,a1
	add.l	#2*STREAM_BYTES,a1
	bsr	ssi_dma_claim
	lea	text_dma,a0
	tst.l	d0
	bne	.refuse_dsp
	bsr	music_open
	ifd	INFO_PAGE
	bsr	info_wait
	tst.l	d0
	bne	.left
	endc
	bsr	video_open
	bsr	flip_open
	bsr	keys_open
	bsr	engine_start
	bsr	run
	bsr	dsp_stop
	bsr	keys_close
	bsr	music_close
	bsr	flip_close
	bsr	video_close
	bsr	ssi_dma_release
	ifd	PS1_TRACE
	bsr	trace_write
	endc
	Dsp_Unlock
	moveq	#0,d3
	bra.s	.leave

	ifd	INFO_PAGE
.left						; Esc on the start page: give back
	bsr	dsp_stop			; what is taken so far
	bsr	music_close
	bsr	ssi_dma_release
	Dsp_Unlock
	moveq	#0,d3
	bra.s	.leave
	endc

.refuse_dsp
	move.l	a0,-(sp)
	bsr	dsp_stop
	Dsp_Unlock
	move.l	(sp)+,a0
.refuse					; a0 = message
	pea	(a0)
	move.w	#9,-(sp)
	trap	#1
	addq.l	#6,sp
	move.w	#7,-(sp)
	trap	#1
	addq.l	#2,sp
	moveq	#1,d3
.leave
	move.l	old_ssp,-(sp)
	move.w	#$20,-(sp)
	trap	#1
	addq.l	#6,sp
	move.w	d3,-(sp)
	move.w	#76,-(sp)
	trap	#1

; -----------------------------------------------------------------------------
; Start-up
; -----------------------------------------------------------------------------

	ifd	INFO_PAGE
; The start page, on TOS's text screen.  Keys pressed before it do not count;
; keys pressed while the demo gets ready do.
info_show
	ifd	SCENE			; what it is (film_info.s), then what
	Cconws	text_about		; scene.i knows of it
	if	VERTICES
	Cconws	text_model
	move.w	#VERTICES,d0
	bsr	info_number
	Cconws	text_vertices
	move.w	#TRIANGLES,d0
	bsr	info_number
	Cconws	text_triangles
	endc
	Cconws	text_picture
	move.w	#WIDTH,d0
	bsr	info_number
	Cconws	text_by
	move.w	#HEIGHT,d0
	bsr	info_number
	Cconws	text_colour
	Cconws	text_keys
	else
	Cconws	text_info
	endc
.old	Cconis
	tst.w	d0
	beq.s	.none
	Cnecin
	bra.s	.old
.none	rts

	ifd	SCENE
info_number				; d0.w = a number to print
	lea	info_digits_end,a0
	clr.b	-(a0)
.digit	andi.l	#$ffff,d0
	divu.w	#10,d0
	swap	d0
	addi.b	#"0",d0
	move.b	d0,-(a0)
	swap	d0
	tst.w	d0
	bne.s	.digit
	Cconws	(a0)
	rts
	endc

; d0 = 0: start (a key, or INFO_TICKS without one), 1: Esc
info_wait
	move.l	HZ200.w,d3			; TOS keeps d3 over its traps
	add.l	#INFO_TICKS,d3
.poll	Cconis
	tst.w	d0
	bne.s	.key
	cmp.l	HZ200.w,d3
	bhi.s	.poll
.go	moveq	#0,d0
	rts
.key	Cnecin
	cmpi.b	#27,d0
	bne.s	.go
	moveq	#1,d0
	rts
	endc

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
	if	WIDE
	cmpi.w	#2,d0				; VGA cannot fetch 640 of these
	beq.s	.bad
	endc
	moveq	#0,d0
	rts
.bad	moveq	#1,d0
	rts

make_buffers
	move.l	#page_memory+255,d0
	clr.b	d0
	lea	page_base,a0
	move.l	d0,a1
	moveq	#PAGES*(1+SPARES)-1,d1
.page	move.l	d0,(a0)+
	add.l	#PAGE_BYTES,d0
	dbra	d1,.page
	move.l	#(PAGES*(1+SPARES)*PAGE_BYTES)/16,d1
	moveq	#0,d0
.wipe	move.l	d0,(a1)+
	move.l	d0,(a1)+
	move.l	d0,(a1)+
	move.l	d0,(a1)+
	subq.l	#1,d1
	bne.s	.wipe
	move.l	#stream_memory+15,d0
	andi.w	#$fff0,d0
	move.l	d0,stream_base
	add.l	#STREAM_BYTES,d0
	move.l	d0,build_stream			; the first picture goes to the other
	lea	page_bands,a0
	lea	bands_of,a1
	moveq	#PAGES,d1
.bands	move.l	a0,(a1)+			; a table per page and a spare one
	lea	BANDS*8(a0),a0
	dbra	d1,.bands
	rts

	ifnd	SCENE
; A bank of 256 screen words per tint and light level for each texture page
make_cluts
	lea	clut_memory,a3
	lea	tims,a4
	moveq	#6-1,d7
.page	move.l	(a4)+,a5
	lea	20(a5),a5			; the TIM's 256 colours, little endian
	lea	data+PD_RAMPS,a0		; red ramps
	moveq	#4-1,d6
.tint	lea	data+PD_RAMPS+BANKS*64,a1	; green ramps, the blue ones follow
	moveq	#SHADES-1,d4
.bank	lea	SHADES*64(a1),a2
	move.l	a5,a6
	move.w	#256-1,d5
.entry	move.w	(a6)+,d0
	ror.w	#8,d0
	move.w	d0,d1
	andi.w	#31,d1
	move.w	(a0,d1.w*2),d2
	lsr.w	#5,d0
	move.w	d0,d1
	andi.w	#31,d1
	or.w	(a1,d1.w*2),d2
	lsr.w	#5,d0
	andi.w	#31,d0
	or.w	(a2,d0.w*2),d2
	move.w	d2,(a3)+
	dbra	d5,.entry
	lea	64(a0),a0
	lea	64(a1),a1
	dbra	d4,.bank
	dbra	d6,.tint
	dbra	d7,.page
	; Page 10's colour 0 is its transparent one and 255 is unused: they hold
	; the two untextured colours (the eyes).
	lea	clut_memory,a3
	lea	data+PD_FLAT,a0
	lea	BANKS*2(a0),a1
	move.w	#BANKS-1,d7
.flat	move.w	(a0)+,(a3)
	move.w	(a1)+,510(a3)
	lea	512(a3),a3
	dbra	d7,.flat
	rts

; Rest pose plus the four gait targets for every step of the gait, packed for
; the DSP (two words per vertex).
make_poses
	lea	pose_memory,a6
	lea	data+PD_WEIGHTS,a5
	move.w	#PD_POSES-1,d7
.pose	lea	pose_work,a1
	lea	data+PD_BASE,a0
	move.w	#(VERTICES*3)/2-1,d0
.base	move.l	(a0)+,(a1)+
	dbra	d0,.base
	lea	data+PD_GAIT0,a0
	moveq	#4-1,d6
.target	move.w	(a5)+,d5
	beq.s	.skip
	lea	pose_work,a1
	move.l	a0,a2
	move.w	#VERTICES*3-1,d4
.delta	move.w	(a2)+,d0
	muls.w	d5,d0
	lsl.l	#4,d0
	swap	d0
	add.w	d0,(a1)+
	dbra	d4,.delta
.skip	lea	VERTICES*6(a0),a0
	dbra	d6,.target
	lea	pose_work,a1
	move.w	#VERTICES-1,d4
.pack	moveq	#0,d0
	moveq	#0,d2
	move.w	(a1)+,d0
	move.w	(a1)+,d1
	move.w	(a1)+,d2
	lsl.l	#8,d0
	lsl.l	#8,d2
	move.b	d1,d2
	lsr.w	#8,d1
	move.b	d1,d0
	move.l	d0,(a6)+
	move.l	d2,(a6)+
	dbra	d4,.pack
	dbra	d7,.pose
	rts

; Texture page and CLUT base per triangle; the CLUT pointer is odd for the
; triangles that may hold transparent texels.
make_triangle_table
	lea	data+PD_KIND,a0
	lea	triangle_table,a1
	move.w	#TRIANGLES-1,d7
.next	move.b	(a0)+,d0
	moveq	#7,d1
	and.w	d0,d1
	move.l	(tims,d1.w*4),d2
	add.l	#544,d2
	mulu.w	#CLUT_BYTES/2,d1
	add.l	d1,d1
	add.l	#clut_memory,d1
	ifnd	HIRES				; there the stream says so
	btst	#3,d0
	beq.s	.solid
	addq.l	#1,d1
.solid
	endc
	btst	#4,d0
	beq.s	.no_yellow
	move.l	#zero_texel,d2
.no_yellow
	btst	#5,d0
	beq.s	.no_dark
	move.l	#full_texel,d2
.no_dark
	move.l	d1,(a1)+
	move.l	d2,(a1)+
	dbra	d7,.next
	rts
	endc

; Claim and boot the DSP, in user mode.  d0 = 0, else another program has it.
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
	bne	.dead
	; The program upload reaches Y memory only, the poses will cover TOS's
	; loader: keep it for the next program.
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

dsp_send				; d0, a5 = HOST
	SENDABLE
	move.l	d0,HOST_DATA(a5)
	rts

; -----------------------------------------------------------------------------
; Main loop.  The DSP works one picture ahead: draw reads its spans from one
; stream buffer while it fills the other.  It gets the next picture as soon as
; it is through with one and the other buffer has been drawn.
; -----------------------------------------------------------------------------
run
	lea	HOST.w,a5
	clr.l	idle
	move.l	HZ200.w,d0
	lsl.l	#8,d0
	move.l	d0,due
	ifd	PS1_BENCH
	bsr	bench_start
	endc
	bsr	prepare_now

frame	bsr	next_page
	move.l	build_stream,draw_stream
	move.l	built_time,drawn_time
	ifd	KEEP_STEPS
	move.w	built_step,drawn_step
	endc
	ifd	LV_MANTA
	move.l	built_record,drawn_record
	endc
	sf	prepared
	btst	#0,(a5)
	beq.s	.building
	bsr	picture_done
.building
	ifnd	HIRES				; the DSP says what to clear
	bsr	clear_page
	endc
	STAMP	2
	bsr	draw
	ifd	SCENE
	if	POINTS
	bsr	front_points
	endc
	endc
	STAMP	4
	tst.b	prepared
	bne.s	.next_ready
	bsr	read_bands
	ifnd	RIDGE_PACED
	bsr	prepare_now
	endc
.next_ready
	move.w	page,d0				; the page keeps the new bands, its
	lea	(bands_of,d0.w*4),a0		; old ones are spare
	move.l	(a0),d1
	move.l	bands_of+PAGES*4,(a0)
	move.l	d1,bands_of+PAGES*4
	bsr	show_page
	bsr	music_switch
	bsr	music_start
	ifd	RIDGE_PACED			; queue the standings before waiting 7.5 s
	tst.b	prepared			; for the second drive, with record stopped
	bne.s	.queued
	bsr	prepare_now
.queued
	endc
	STAMP	5
	ifd	PS1_BENCH
	bsr	bench_frame
	tst.l	d0
	bne.s	.stop
	endc
	ifd	PS1_TRACE
	bsr	trace_frame
	endc
	tst.b	quit
	beq	frame
.stop	bra	read_bands			; of a picture nobody will see

; The DSP is through with the picture that is being drawn.
picture_done
	bsr	read_bands
	ifnd	PS1_BENCH
	tst.b	every_step
	bne.s	prepare
	bsr	step_is_due			; not early: that would hold up the
	bpl.s	prepare				; picture being drawn
	st	bands_read
	rts
	endc

; Bring the motion up to now and hand the picture to the DSP.  The original
; steps once per picture and its pictures took one or two vertical blanks;
; here as many steps pass as that takes, whatever this machine manages to draw.
	ifnd	PS1_BENCH
prepare_now				; waits for the next step's time
	tst.b	every_step
	bne.s	prepare
.wait
	if	SPARES
	bsr	spare_paint
	endc
	ifd	SOUND
	bsr	sound_idle
	endc
	ifd	LV_RIDGE			; one of its pictures stands for 7.5 s,
	bsr	music_where			; the ring lasts for 0.67 s
	tst.l	d0
	bmi.s	.quiet
	bsr	music_fill_from
.quiet
	endc
	bsr	step_is_due
	bmi.s	.wait
	else
prepare_now
	endc
prepare
	st	prepared
	bsr	music_where			; while the record channel is off
	move.l	d0,music_place
	ifd	PS1_BENCH
	bsr	engine_step
	else
	moveq	#12-1,d5			; a long stall is not caught up with
.catch	move.w	d5,-(sp)
	move.l	due,built_time
	bsr	engine_step
	move.w	(sp)+,d5
	tst.b	every_step
	bne.s	.no_debt
	bsr	step_is_due
	bmi.s	.stepped
	dbra	d5,.catch
.no_debt
	move.l	HZ200.w,d0
	lsl.l	#8,d0
	move.l	d0,due
	move.l	d0,built_time
.stepped
	endc
	ifd	KEEP_STEPS
	move.w	step,built_step
	endc
	STAMP	0
	bsr	record_start
	bsr	send_frame
	moveq	#5,d0				; PICTURE
	bsr	dsp_send
	STAMP	1
	move.l	music_place,d0			; the DSP is busy now
	bmi.s	.silent
	bsr	music_fill_from
.silent
	if	LIVE
	bsr	live_ahead			; the next one's model, meanwhile
	endc
	STAMP	3
	rts

step_is_due				; N = not yet
	move.l	HZ200.w,d0
	lsl.l	#8,d0
	sub.l	due,d0
	rts

	ifd	SCENE
	ifd	LV_MANTA
	include	"manta.s"
	else
	ifd	LV_RIDGE
	include	"ridge.s"
	else
	include	"scene.s"
	endc
	endc
	else
; -----------------------------------------------------------------------------
; Motion: thirteen control channels through FIR filters, as sub_80127368.
; Channels 0..3 (the gait) come from the pose table.
; -----------------------------------------------------------------------------
engine_start
	clr.w	step
	clr.l	angle_x				; and angle_y
	clr.l	pos_x
	clr.l	pos_y
	move.l	#-60000,pos_z
	st	auto_play
	clr.b	quit
	move.l	#data+PD_SCRIPT,script
	clr.w	jaw_index
	lea	controls,a0
	moveq	#13-1,d0
.ctl	clr.w	(a0)+
	dbra	d0,.ctl
	lea	history,a0
	move.w	#9*24-1,d0
.hist	clr.w	(a0)+
	dbra	d0,.hist
	lea	active,a0
	moveq	#9-1,d0
.act	clr.w	(a0)+
	dbra	d0,.act
	rts

engine_step
	; how long this step stays on screen
	moveq	#0,d0
	move.w	step,d0
	cmpi.w	#PD_PACES,d0
	blo.s	.known
	sub.w	#PD_PACES-17,d0
	divu.w	#17,d0
	swap	d0
	add.w	#PD_PACES-17,d0
.known	moveq	#0,d1
	move.b	(data+PD_PACE,d0.w),d1
	add.l	d1,idle
	mulu.w	#1029,d1			; 4.0196 ticks of 5 ms per blank
	add.l	d1,due

	tst.b	auto_play
	beq.s	.pad
	move.l	script,a0
	lea	controls,a1
	move.w	step,d1
.event	cmp.w	(a0),d1
	bne.s	.event_done
	movem.w	2(a0),d2-d3
	move.w	d3,(a1,d2.w*2)
	addq.l	#6,a0
	bra.s	.event
.event_done
	move.l	a0,script
	ifd	SHOW
	cmpi.w	#$111,d1
	blo.s	.quit_only
	bne.s	.on_tour
	move.l	#tour,script
	bra.s	.quit_only
.on_tour
	tst.w	(a0)
	bpl.s	.quit_only
	st	quit				; -1: its end
	else
	cmpi.w	#$111,d1
	bne.s	.quit_only
	sf	auto_play
	endc
.quit_only
	bsr	read_pad
	bra.s	.controls_done
.pad	bsr	read_pad
	bsr	pad_controls
.controls_done
	btst	#P_SELECT,d0
	beq.s	.stay
	st	quit
.stay	tst.w	d0
	beq.s	.no_input
	clr.l	idle
.no_input
	ifnd	STAY				; PS1_BENCH, and recordings
	cmpi.l	#5001,idle			; the original leaves by itself, too
	blo.s	.not_idle
	st	quit
.not_idle
	endc

	; Channels 4..12.  Channel 9 has the 12-tap filter, the others 24 taps.
	; A step before 0 indexes the ring by its unsigned number, as there:
	; -1 is entry 15 of 24 and 3 of 12.
	moveq	#0,d7
.channel
	moveq	#24,d6
	moveq	#15,d4
	lea	data+PD_KERNEL24,a0
	cmpi.w	#5,d7
	bne.s	.long
	moveq	#12,d6
	moveq	#3,d4
	lea	data+PD_KERNEL12,a0
.long	moveq	#0,d0
	move.w	step,d0
	divu.w	d6,d0
	tst.w	d0
	beq.s	.first_lap
	move.w	d6,d4
	subq.w	#1,d4
.first_lap
	swap	d0				; ring index of this step
	move.w	d7,d1
	mulu.w	#48,d1
	lea	(history,d1.l),a1
	move.w	(controls+8,d7.w*2),d1
	move.w	d1,(a1,d0.w*2)
	beq.s	.quiet
	move.w	d6,(active,d7.w*2)
.quiet	moveq	#0,d2
	tst.w	(active,d7.w*2)
	beq.s	.filtered			; nothing but zeros in the ring
	subq.w	#1,(active,d7.w*2)
	subq.w	#1,d6
	move.w	d6,d3
.tap	move.w	(a1,d0.w*2),d1
	muls.w	(a0)+,d1
	add.l	d1,d2
	subq.w	#1,d0
	bpl.s	.same_lap
	move.w	d4,d0
	move.w	d6,d4
.same_lap
	dbra	d3,.tap
	moveq	#12,d0
	asr.l	d0,d2
.filtered
	move.l	d2,(filtered,d7.w*4)
	addq.w	#1,d7
	cmpi.w	#9,d7
	bne	.channel

	; The matrix uses the angles before, the camera the place after the move.
	move.l	angle_x,matrix_angle
	move.w	filtered+0*4+2,d0
	add.w	d0,angle_y
	move.w	filtered+1*4+2,d0
	add.w	d0,angle_x
	movem.l	filtered+2*4,d0-d2
	add.l	d0,pos_x
	add.l	d1,pos_y
	add.l	d2,pos_z

	; Pose and target weights of this step.
	moveq	#0,d0
	move.w	step,d0
	cmpi.w	#PD_POSES,d0
	blo.s	.pose
	subi.w	#PD_POSE_FIRST,d0
	andi.w	#PD_POSE_LOOP-1,d0
	addi.w	#PD_POSE_FIRST,d0
.pose	mulu.w	#VERTICES*8,d0
	add.l	#pose_memory,d0
	move.l	d0,pose
	lea	weights,a0
	move.l	filtered+5*4,(a0)+
	move.l	filtered+6*4,(a0)+
	move.l	filtered+7*4,(a0)+
	move.w	jaw_index,d0
	move.w	(data+PD_JAW,d0.w*2),d1
	ext.l	d1
	move.l	d1,(a0)+
	move.l	filtered+8*4,(a0)+
	addq.w	#1,d0
	cmpi.w	#120,d0
	bne.s	.jaw
	moveq	#0,d0
.jaw	move.w	d0,jaw_index
	addq.w	#1,step
	bcc.s	.counted
	move.w	#65536-1632,step		; a multiple of 17, 24 and 32 back
.counted
	rts

; d0 = pad word
read_pad
	moveq	#0,d0
	ifnd	PS1_BENCH
	lea	keys,a0
	lea	key_map,a1
.key	move.b	(a1)+,d1
	bmi.s	.done
	move.b	(a1)+,d2
	ext.w	d1
	tst.b	(a0,d1.w)
	beq.s	.key
	bset	d2,d0
	bra.s	.key
.done
	endc
	rts

; The interactive part: every control follows the pad.  d0 = pad word, kept.
pad_controls
	lea	controls,a0
	moveq	#$20,d1
	btst	#P_SQUARE,d0
	bne.s	.turn
	neg.w	d1
	btst	#P_CIRCLE,d0
	bne.s	.turn
	moveq	#0,d1
.turn	move.w	d1,4*2(a0)
	moveq	#$20,d1
	btst	#P_TRIANGLE,d0
	bne.s	.tilt
	neg.w	d1
	btst	#P_CROSS,d0
	bne.s	.tilt
	moveq	#0,d1
.tilt	move.w	d1,5*2(a0)
	moveq	#100,d1
	btst	#P_LEFT,d0
	bne.s	.side
	neg.w	d1
	btst	#P_RIGHT,d0
	bne.s	.side
	moveq	#0,d1
.side	move.w	d1,6*2(a0)
	moveq	#-100,d1
	btst	#P_UP,d0
	bne.s	.lift
	neg.w	d1
	btst	#P_DOWN,d0
	bne.s	.lift
	moveq	#0,d1
.lift	move.w	d1,7*2(a0)
	move.w	#-200,d1			; distance: its own keys, not the
	btst	#P_FAR,d0			; original's L1+cross and R1+triangle
	bne.s	.depth
	neg.w	d1
	btst	#P_NEAR,d0
	bne.s	.depth
	moveq	#0,d1
.depth	move.w	d1,8*2(a0)
	moveq	#0,d1
	btst	#P_L2,d0
	beq.s	.no_l2
	move.w	#$1770,d1
.no_l2	move.w	d1,9*2(a0)
	moveq	#0,d1
	btst	#P_R2,d0
	beq.s	.no_r2
	move.w	#$1000,d1
.no_r2	move.w	d1,10*2(a0)
	moveq	#0,d1
	btst	#P_R1,d0
	beq.s	.no_r1
	move.w	#$1770,d1
.no_r1	move.w	d1,11*2(a0)
	moveq	#0,d1
	btst	#P_L1,d0
	beq.s	.no_l1
	move.w	#$1770,d1
.no_l1	move.w	d1,12*2(a0)
	rts

; -----------------------------------------------------------------------------
; FRAME: matrices, pose and morph targets to the DSP
; -----------------------------------------------------------------------------

; \1*\2 >> 12, the low word of \2 on return
MUL12	macro
	muls.w	\1,\2
	lsl.l	#4,\2
	swap	\2
	endm

; d0.w = angle -> d0.w = sine, d1.w = cosine
sincos
	lea	data+PD_SINCOS,a0
	tst.w	d0
	bmi.s	.negative
	andi.w	#$fff,d0
	movem.w	(a0,d0.w*4),d0-d1
	rts
.negative
	neg.w	d0
	andi.w	#$fff,d0
	movem.w	(a0,d0.w*4),d0-d1
	neg.w	d0
	rts

send_frame
	; Morph targets with a weight: 4 roar, 5 and 6 the head, 7 jaw, 8.  They
	; go first, as the DSP transforms the pose while it comes in.
	lea	targets,a4
	lea	weights,a3
	moveq	#5-1,d7
.target	move.l	(a3)+,d1
	beq.s	.no_target
	moveq	#4,d0				; TARGET
	bsr	dsp_send
	move.l	d1,d0
	lsl.l	#3,d0
	bsr	dsp_send
	move.l	(a4),d0				; first vertex
	bsr	dsp_send
	move.l	4(a4),d2			; vertices
	move.l	d2,d0
	bsr	dsp_send
	move.l	8(a4),a0
.vertex	SENDABLE2
	move.l	(a0)+,HOST_DATA(a5)
	move.l	(a0)+,HOST_DATA(a5)
	subq.l	#1,d2
	bne.s	.vertex
.no_target
	lea	12(a4),a4
	dbra	d7,.target

	; Rotation about X, then Y (the third angle is always 0).
	lea	rotation,a1
	move.w	matrix_angle+2,d0
	bsr	sincos
	move.w	d0,d2				; sy
	move.w	d1,d3				; cy
	move.w	matrix_angle,d0
	bsr	sincos				; sx, cx
	move.w	d3,(a1)				; cy 0 sy
	clr.w	2(a1)
	move.w	d2,4(a1)
	neg.w	d2				; -sy
	move.w	d2,d4
	MUL12	d0,d4
	neg.w	d4
	move.w	d4,6(a1)			; -(-sy*sx)
	move.w	d1,8(a1)			; cx
	move.w	d3,d4
	muls.w	d0,d4
	neg.l	d4
	lsl.l	#4,d4
	swap	d4
	move.w	d4,10(a1)			; -(cy*sx)
	MUL12	d1,d2
	move.w	d2,12(a1)			; -sy*cx
	move.w	d0,14(a1)			; sx
	MUL12	d1,d3
	move.w	d3,16(a1)			; cy*cx

	; Camera = viewing scale * world, floored to 1/4096 like the original's
	; GTE registers.
	lea	rotation,a1
	lea	camera,a2
	move.w	#-4098,d2
	bsr	.view_row
	move.w	#2048,d2
	bsr	.view_row
	move.w	#-4098,d2
	bsr	.view_row
	moveq	#12,d3
	movem.l	pos_x,d0-d2
	muls.l	#-4098,d0
	asr.l	d3,d0
	muls.l	#2048,d1
	asr.l	d3,d1
	muls.l	#-4098,d2
	asr.l	d3,d2
	add.l	#2000,d2

	SENDABLE
	move.l	#3,HOST_DATA(a5)		; FRAME
	lea	camera,a2
	move.l	d2,d3
	lea	12(a2),a1
	bsr	.send_row_z
	move.l	d0,d3
	lea	(a2),a1
	bsr	.send_row_x
	move.l	d1,d3
	lea	6(a2),a1
	bsr	.send_row_z

	; The lights stand still in the world: turn them into the model.
	lea	data+PD_LIGHTS,a1
	lea	data+PD_LFACTOR,a2
	moveq	#3-1,d7
.light	lea	rotation,a3
	moveq	#3-1,d6
.axis	move.w	(a1),d0
	muls.w	(a3),d0
	move.w	2(a1),d1
	muls.w	6(a3),d1
	add.l	d1,d0
	move.w	4(a1),d1
	muls.w	12(a3),d1
	add.l	d1,d0
	lsl.l	#4,d0
	swap	d0
	ext.l	d0
	muls.l	(a2),d0
	add.l	#128,d0
	asr.l	#8,d0
	bsr	dsp_send
	addq.l	#2,a3
	dbra	d6,.axis
	addq.l	#6,a1
	addq.l	#4,a2
	dbra	d7,.light

	move.l	pose,a0
	move.w	#VERTICES/8-1,d7
.pose	rept	8
	SENDABLE2
	move.l	(a0)+,HOST_DATA(a5)
	move.l	(a0)+,HOST_DATA(a5)
	endr
	dbra	d7,.pose

	rts

.view_row				; one row of the rotation times d2
	moveq	#3-1,d1
.view	move.w	(a1)+,d0
	MUL12	d2,d0
	move.w	d0,(a2)+
	dbra	d1,.view
	rts
.send_row_z				; offset d3, then m0 m1 m2, each <<3
	SENDABLE
	move.l	d3,HOST_DATA(a5)
	movem.w	(a1),d3-d5
	bra.s	.send_three
.send_row_x				; offset d3, then m2 m0 m1
	SENDABLE
	move.l	d3,HOST_DATA(a5)
	movem.w	(a1),d3-d5
	exg	d3,d5
	exg	d4,d5
.send_three
	lsl.l	#3,d3
	lsl.l	#3,d4
	lsl.l	#3,d5
	SENDABLE
	move.l	d3,HOST_DATA(a5)
	SENDABLE
	move.l	d4,HOST_DATA(a5)
	SENDABLE
	move.l	d5,HOST_DATA(a5)
	rts
	endc

; -----------------------------------------------------------------------------
; Pages.  Three of them, so that drawing never waits for the display.
; -----------------------------------------------------------------------------
next_page
	move.w	page,d0
	addq.w	#1,d0
	cmpi.w	#PAGES,d0
	bne.s	.ok
	moveq	#0,d0
.ok	move.w	d0,page
	move.l	(page_base,d0.w*4),draw_base
	move.l	(bands_of,d0.w*4),draw_bands
	rts

; Black out what the page's last picture covered: 8-row bands, each with the
; first and last pixel (<<12) its triangles reached.
	ifnd	SCENE				; which has backdrops: scene.s
	ifnd	HIRES
clear_page
	move.l	draw_base,a0
	move.l	draw_bands,a1
	moveq	#0,d2
	moveq	#BANDS-1,d7
.band	move.l	(a1)+,d0
	move.l	(a1)+,d1
	lsl.l	#8,d0
	lsl.l	#8,d1
	moveq	#20,d3
	asr.l	d3,d0
	asr.l	d3,d1
	tst.w	d0
	bpl.s	.left_ok
	moveq	#0,d0
.left_ok
	cmpi.w	#WIDTH-1,d1
	ble.s	.right_ok
	move.w	#WIDTH-1,d1
.right_ok
	lsr.w	#1,d0				; in longs
	asr.w	#1,d1
	sub.w	d0,d1				; longs-1
	bmi.s	.empty
	lea	(a0,d0.w*4),a2
	move.w	d1,d6
	lsr.w	#3,d6				; groups of eight
	not.w	d1
	andi.w	#7,d1
	moveq	#8-1,d5
.row	move.l	a2,a3
	move.w	d6,d4
	jmp	(.eight,pc,d1.w*2)
.eight	rept	8
	move.l	d2,(a3)+
	endr
	dbra	d4,.eight
	lea	LINE_BYTES(a2),a2
	dbra	d5,.row
.empty	lea	LINE_BYTES*8(a0),a0
	dbra	d7,.band
	rts
	endc
	endc

; Wait for the DSP, whose last word follows the last span.
read_bands
	tst.b	bands_read
	bne.s	.have
	if	LIVE
	bsr	read_cells
	else
	ifd	HIRES
	READABLE				; one word: the picture is complete
	tst.l	HOST_DATA(a5)
	ifd	WINDOWED
	bsr	window_read
	endc
	else
	move.l	bands_of+PAGES*4,a0
	moveq	#BANDS*2-1,d1
.band	READABLE
	move.l	HOST_DATA(a5),(a0)+
	dbra	d1,.band
	endc
	endc
	bra	record_stop
.have	sf	bands_read
	rts

; A picture shows one step of the motion, so it belongs on the screen at that
; step's time plus a delay that is the same for all pictures: then things move
; as evenly as the display's blanks allow, however long each picture took.  The
; vertical blank changes the page; meanwhile the third page is being drawn.
show_page
	ifd	PS1_BENCH			; measured without waiting
	if	SPARES
	ifd	LIVE_PAINT			; for tests: as if there were time
	moveq	#LIVE_PAINT-1,d7
.paint	bsr	spare_paint
	dbra	d7,.paint
	endc
	endc
	ifd	WINDOWED
	bsr	window
	bsr	window_set
	else
	move.l	draw_base,d0
	bsr	video_base
	endc
	move.l	$466.w,last_blank
	rts
	else
	if	SPARES
	bra.s	.look
.time	bsr	spare_paint
	ifd	SOUND
	bsr	sound_idle
	endc
.look	tst.b	flip_waits			; the picture before is still waiting
	bne.s	.time
	else
	ifd	SOUND
	bra.s	.look
.time	bsr	sound_idle
.look
	endc
	tst.b	flip_waits			; the picture before is still waiting
	ifd	SOUND
	bne.s	.time
	else
	bne.s	show_page
	endc
	endc
.blank	move.l	$466.w,d1			; and the page drawn next must be off
	cmp.l	last_blank,d1			; the screen: one blank after that
	beq.s	.blank

	move.l	HZ200.w,d1
	lsl.l	#8,d1
	moveq	#0,d0
	tst.b	every_step
	bne.s	.now
	move.l	drawn_time,d0
	add.l	delay,d0
	sub.l	d1,d0				; time left
	bpl.s	.early
	move.l	delay,d2			; late: so all others wait longer
	sub.l	d0,d2
	cmpi.l	#DELAY_MAX,d2
	ble.s	.longer
	move.l	#DELAY_MAX,d2
.longer	move.l	d2,delay
	moveq	#0,d0
.early	cmp.l	least_left,d0
	bge.s	.not_least
	move.l	d0,least_left
.not_least
	subq.w	#1,delay_count
	bpl.s	.now
	move.l	least_left,d2			; all of them had time to spare
	subi.l	#DELAY_SPARE,d2
	ble.s	.needed
	sub.l	d2,delay
.needed	move.l	#$7fffffff,least_left
	move.w	#DELAY_PICTURES-1,delay_count
.now	add.l	d1,d0
	move.l	d0,flip_time
	ifd	WINDOWED
	bsr	window
	else
	move.l	draw_base,flip_base
	endc
	ifd	PS1_TRACE
	move.l	trace_ptr,trace_flip
	endc
	st	flip_waits
	tst.l	flip_slot
	beq	flip_now
	rts
	endc

	ifd	WINDOWED
	include	"window640.s"
	endc

; Called by TOS in every vertical blank
flip
	tst.b	flip_waits
	beq.s	flip_not
	move.l	HZ200.w,d0
	lsl.l	#8,d0
	cmp.l	flip_time,d0
	bmi.s	flip_not
flip_now
	ifd	WINDOWED
	bsr	window_set
	else
	move.l	flip_base,d0
	bsr	video_base
	endc
	move.l	$466.w,last_blank
	ifd	PS1_TRACE
	move.l	trace_flip,a0
	move.l	last_blank,4(a0)		; visible from the next one on
	endc
	sf	flip_waits
flip_not
	rts

flip_open
	move.l	#$7fffffff,least_left
	move.w	#DELAY_PICTURES-1,delay_count
	move.l	$456.w,a0			; TOS's list of routines
	move.w	$454.w,d0
	bra.s	.next
.slot	tst.l	(a0)+
	bne.s	.next
	subq.l	#4,a0
	move.l	#flip,(a0)
	move.l	a0,flip_slot
	rts
.next	dbra	d0,.slot
	rts					; full: pages change at once

flip_close
	move.l	flip_slot,d0
	beq.s	.none
	move.l	d0,a0
	clr.l	(a0)
.none	rts

; -----------------------------------------------------------------------------
; Record DMA.  Only the record half of the sound registers is touched, so
; playback keeps running.
; -----------------------------------------------------------------------------
record_start					; into the other buffer
	move.l	stream_base,d1
	cmp.l	build_stream,d1
	bne.s	.first
	add.l	#STREAM_BYTES,d1
.first	move.l	d1,build_stream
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
	rts

record_stop
	move.b	$ffff8901.w,d0
	andi.b	#$8f,d0
	move.b	d0,$ffff8901.w
	rts

	ifd	SCENE
	include	"draw_film.s"
	else
	ifd	HIRES
	include	"draw640.s"
	else
; -----------------------------------------------------------------------------
; Spans.  The unit format is in ps1_dsp.asm: a code byte that is a jump
; distance from .pixels, and the span's first column.  Rows follow each other,
; the CLUT bank stays until it changes.  The stream may be read while the DMA
; writes it.  Triangles come front to back without the pixels that others
; hide, so their order does not matter -- but for those with see-through
; texels, which are left for the end and drawn from back to front.
;
; a0 triangle table   a1 stream   a2 screen   a3 row   a4 CLUT bank
; a5 texture   a6 .pixels   d2 row length   d5 CLUTs of the page
; d7 last safe start of a span
; -----------------------------------------------------------------------------
PIXEL	macro
	move.w	(a1)+,d3
	move.b	(a5,d3.l),d4
	move.w	(a4,d4.l*2),(a2)+
	endm
PIXEL_BYTES	equ	10
SHORT	equ	12
LOOP	equ	SHORT*PIXEL_BYTES		; as in ps1_dsp.asm
CODE_PIXEL equ	PIXEL_BYTES
C_BANK	equ	LOOP+18
C_ROW	equ	LOOP+32
C_TRI	equ	LOOP+48
C_LONG	equ	LOOP+52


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
	lea	triangle_table,a0
	move.l	draw_stream,a1
	addq.l	#2,a1				; padding unit
	lea	.pixels(pc),a6
	move.l	#hole_list,hole_end
	moveq	#0,d0
	moveq	#0,d1
	move.l	#LINE_BYTES,d2
	moveq	#0,d3
	moveq	#0,d4
	moveq	#0,d6
	moveq	#0,d7				; nothing received yet
	move.b	prepared,d3
	or.b	bands_read,d3
	beq	.span
	move.l	#$7fffffff,d7			; or all of it
	moveq	#0,d3
	bra	.span

	cnop	0,16
.pixels	rept	SHORT
	PIXEL
	endr
.span	cmp.l	a1,d7
	blo.s	.refill
.ready	move.b	(a1)+,d0
	move.b	(a1)+,d1
	lea	(a3,d1.l*2),a2
	add.l	d2,a3
	jmp	(a6,d0.w)
.h_bank	sub.l	d2,a3
	lsl.l	#8,d1
	add.l	d1,d1
	add.l	d5,d1
	move.l	d1,a4
	moveq	#0,d1
	bra.s	.ready
.h_row	lsl.l	#8,d1
	move.l	draw_base,a3
	lea	(a3,d1.l*2),a3
	moveq	#0,d1
	bra.s	.ready
.h_tri	dc.w	$6000			; bra.w, whatever the optimizer thinks
	dc.w	.triangle-*
.h_long	move.w	(a1)+,d6
.four	PIXEL
	PIXEL
	PIXEL
	PIXEL
	subq.w	#4,d6
	cmpi.w	#SHORT,d6
	bhi.s	.four
	move.w	(.entry,pc,d6.w*2),d0
	jmp	(a6,d0.w)
.refill	bsr	stream_limit
	bra.s	.ready
.entry	dc.w	0				; 9..12 pixels are left
.k	set	1
	rept	SHORT
	dc.w	(SHORT-.k)*PIXEL_BYTES
.k	set	.k+1
	endr
	; "stream codes do not fit the loop" if one of these is not 0 long
	ds.b	(.h_bank-.pixels)-C_BANK
	ds.b	C_BANK-(.h_bank-.pixels)
	ds.b	(.h_row-.pixels)-C_ROW
	ds.b	C_ROW-(.h_row-.pixels)
	ds.b	(.h_tri-.pixels)-C_TRI
	ds.b	C_TRI-(.h_tri-.pixels)
	ds.b	(.h_long-.pixels)-C_LONG
	ds.b	C_LONG-(.h_long-.pixels)

.triangle
	move.w	(a1)+,d6			; number * 8
	bmi.s	.done
	move.w	(a1)+,d1			; Y<<8 | bank
	movem.l	(a0,d6.w),d5/a5
	btst	#0,d5
	bne.s	.later
	move.w	d1,d3
	clr.b	d3
	move.l	draw_base,a3
	lea	(a3,d3.l*2),a3
	lsl.w	#8,d1
	add.l	d1,d1
	add.l	d5,d1
	move.l	d1,a4
	moveq	#0,d1
	bra	.span

; Triangles that may hold transparent texels: pass over them, then draw the
; last one first, texel by texel.
.later	move.l	hole_end,a2
	move.l	a1,(a2)+
	move.l	a2,hole_end
	moveq	#0,d1
.pass	cmp.l	a1,d7
	bhs.s	.pass_ready
	bsr	stream_limit
.pass_ready
	move.w	(a1)+,d0
	lsr.w	#8,d0
	cmpi.w	#C_BANK,d0
	bhs.s	.pass_code
	divu.w	#CODE_PIXEL,d0
	neg.w	d0
	lea	(SHORT*2,a1,d0.w*2),a1
	moveq	#0,d0
	bra.s	.pass
.pass_code
	cmpi.w	#C_TRI,d0
	beq	.triangle
	blo.s	.pass
	move.w	(a1)+,d6			; C_LONG
	lea	(a1,d6.w*2),a1
	bra.s	.pass

.done	move.l	hole_end,a0
.holes	cmpa.l	#hole_list,a0
	beq	.end
	move.l	-(a0),a1
	movem.w	-4(a1),d6/a3			; number * 8, Y<<8 | bank
	movem.l	(triangle_table,d6.w),d5/a5
	bclr	#0,d5
	move.w	a3,d1
	move.w	d1,d3
	clr.b	d3
	move.l	draw_base,a3
	lea	(a3,d3.l*2),a3
	lsl.w	#8,d1
	add.l	d1,d1
.hole_bank
	add.l	d5,d1
	move.l	d1,a4
	moveq	#0,d1
.hole_span
	move.b	(a1)+,d0
	move.b	(a1)+,d1
	lea	(a3,d1.l*2),a2
	cmpi.b	#C_BANK,d0
	bhs.s	.hole_code
	move.w	d0,d6
	divu.w	#CODE_PIXEL,d6
	neg.w	d6
	add.w	#SHORT,d6
.hole_row
	add.l	d2,a3
.hole	move.w	(a1)+,d3
	move.b	(a5,d3.l),d4
	beq.s	.see_through
	move.w	(a4,d4.l*2),(a2)
.see_through
	addq.l	#2,a2
	subq.w	#1,d6
	bne.s	.hole
	bra.s	.hole_span
.hole_code
	bne.s	.hole_other
	lsl.w	#8,d1				; C_BANK
	add.l	d1,d1
	bra.s	.hole_bank
.hole_other
	cmpi.b	#C_TRI,d0
	beq	.holes
	bhi.s	.hole_long
	lsl.l	#8,d1				; C_ROW
	move.l	draw_base,a3
	lea	(a3,d1.l*2),a3
	moveq	#0,d1
	bra	.hole_span
.hole_long
	move.w	(a1)+,d6
	bra.s	.hole_row
.end	move.l	(sp)+,a5
	bra	cache_on

; Wait until the largest possible span at A1 is in memory; D7 = last safe
; start of a span.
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
	sub.l	#2*(WIDTH+8),d1
	move.l	d1,d7
	cmp.l	a1,d7
	blo.s	.look
	movem.l	(sp)+,d0-d1
	rts
.all	movem.l	d2-d6/a0-a6,-(sp)
	lea	HOST.w,a5
	STAMP	4
	bsr	cache_on
	bsr	picture_done
	bsr	cache_off
	move.l	#$7fffffff,d7
	movem.l	(sp)+,d2-d6/a0-a6
	movem.l	(sp)+,d0-d1
	rts
	endc
	endc

; Every data cache miss fills a longword over the 16-bit bus: twice the bus
; time for a texel or CLUT word that is rarely used again.  So draw runs with
; the data cache off.  Writes go past it then: it comes back empty.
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

; -----------------------------------------------------------------------------
; Video: 256x240 with wide pixels, all of the original's 240 lines; HIRES has
; its 640 columns, too
; Horizontal timing: Screenspain's 256x224 sets (see trex_m68030.s).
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
	if	WIDE
	; RGB/TV, 50 Hz interlaced, 32 MHz / 2 per pixel (TOS's own values)
	move.l	#$01fe0199,$ffff8282.w
	move.l	#$00500071,$ffff8286.w
	move.l	#$012201b2,$ffff828a.w
	ifd	HIRES				; not interlaced: lines $4f..$22f
	move.l	#$0271022f,$ffff82a2.w
	move.l	#$004f004f,$ffff82a6.w
	move.l	#$022f026b,$ffff82aa.w
	else
	move.l	#$0270020e-(400-HEIGHT)/2,$ffff82a2.w
	move.l	#$007e007e+(400-HEIGHT)/2*$10001,$ffff82a6.w
	move.l	#$020e026b-(((400-HEIGHT)/2)<<16),$ffff82aa.w
	endc
	move.w	#$200,$ffff820a.w
	move.w	#$181,$ffff82c0.w
	ifd	HIRES
	moveq	#4,d0
	else
	moveq	#6,d0
	endc
	bra.s	.common
	else
	; RGB/TV, 50 Hz, 25.175 MHz / 4 per pixel; lines $4f..$22f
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
	endc
.vga	; 60 Hz, 32 MHz / 2 per pixel, every line shown twice
	move.l	#$00fc00a9,$ffff8282.w
	move.l	#$002502f3,$ffff8286.w
	move.l	#$00a800c0,$ffff828a.w
	move.l	#$041903ff-(240-HEIGHT)*2,$ffff82a2.w
	move.l	#$003f003f+(240-HEIGHT)*$20002,$ffff82a6.w
	move.l	#$03ff0415-(((240-HEIGHT)*2)<<16),$ffff82aa.w
	move.w	#$200,$ffff820a.w
	move.w	#$182,$ffff82c0.w
	moveq	#5,d0
.common	clr.w	$ffff8266.w
	move.w	#$100,$ffff8266.w
	move.w	d0,$ffff82c2.w
	move.w	#WIDTH,$ffff8210.w
	clr.w	$ffff820e.w
	lea	page_bands,a0
	move.w	#(PAGES+1)*BANDS-1,d0
.band	move.l	#$7fffff,(a0)+
	move.l	#$800000,(a0)+
	dbra	d0,.band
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

	if	MUSIC
; -----------------------------------------------------------------------------
; Music: the original's sequence, rendered by tools/ps1ref (the manta's is a track
; of the disc), from a file beside the program.  Without the file the demo is silent.
;
; Playback shares the DMA's 16-bit stereo mode and 49.17 kHz with the DSP's
; record route: every 12.3 kHz sample makes four frames, two of them
; interpolated.  Keep several tracks, as the crossbar clocks the
; DSP's transmitter by their number: the music is in the first one, the only
; one the DAC gets, and the others stay silent.  The player is topped up
; once per picture, while the record channel is idle: both share the address
; registers at $FF8903..$FF8913.
; -----------------------------------------------------------------------------
	ifd	LV_RIDGE			; how many is measured: fewer save bus
MUSIC_TRACKS	equ	3			; time but slow the DSP's link (1.5c, 1.7)
	else
	ifd	HIRES
MUSIC_TRACKS	equ	2
	else
MUSIC_TRACKS	equ	4			; ssi_dma_claim's
	endc
	endc
MUSIC_FRAME	equ	4*MUSIC_TRACKS
MUSIC_RING	equ	8192*4*MUSIC_FRAME	; 0.67 s
MUSIC_BLOCK	equ	16*1024			; 0.67 s of the file
MUSIC_CHUNK	equ	32*4*MUSIC_FRAME	; 32 samples

music_open
	clr.b	music_on
	clr.b	music_running
	clr.w	-(sp)
	pea	name_music
	move.w	#61,-(sp)			; Fopen
	trap	#1
	addq.l	#8,sp
	tst.l	d0
	bmi	.none
	move.w	d0,music_handle
	moveq	#16,d0
	bsr	music_read
	cmpi.l	#16,d0
	bne.s	.no_music
	cmpi.l	#"PS1M",music_file
	bne.s	.no_music
	move.l	music_file+4,music_loop
	if	MUSIC_TRACKS<4
	Settracks #MUSIC_TRACKS-1,#MUSIC_TRACKS-1 ; playback and record still stopped
	tst.l	d0
	bmi.s	.no_music			; cannot play these frames at another stride
	endc
	Devconnect #0,#8,#0,#1,#1		; DMA playback to the DAC, 25.175 MHz / 512
	clr.l	music_write
	clr.l	music_left
	clr.l	music_last
	st	music_on
	moveq	#0,d0
	bra	music_fill_from
.no_music
	move.w	music_handle,-(sp)
	move.w	#62,-(sp)
	trap	#1
	addq.l	#4,sp
.none	rts

music_read				; d0 = bytes; out: d0 = bytes read
	pea	music_file
	move.l	d0,-(sp)
	move.w	music_handle,-(sp)
	move.w	#63,-(sp)			; Fread
	trap	#1
	lea	12(sp),sp
	rts

music_switch				; M stops the music or takes it up again
	tst.b	music_key
	beq.s	.no
	sf	music_key
	tst.b	music_on
	beq.s	.no
	not.b	music_off
	bne	music_stop
	move.b	$ffff8901.w,d0
	andi.b	#$70,d0
	move.b	d0,$ffff8901.w
	clr.l	music_write
	moveq	#0,d0
	bra	music_fill_from
.no	rts
music_stop
	sf	music_running
	move.b	$ffff8901.w,d0
	andi.b	#$fc,d0
	move.b	d0,$ffff8901.w
	rts

music_start				; with the first picture
	tst.b	music_off
	bne.s	.no
	tst.b	music_on
	beq.s	.no
	tst.b	music_running
	bne.s	.no
	st	music_running
	PLAY	music_ring,MUSIC_RING
.no	rts

music_close
	tst.b	music_on
	beq.s	.no
	sf	music_on
	bsr	music_stop
	move.w	music_handle,-(sp)
	move.w	#62,-(sp)
	trap	#1
	addq.l	#4,sp
.no	rts

; Playback's place in the ring, or -1
music_where
	tst.b	music_running
	beq.s	.off
	PLAYED
	sub.l	#music_ring,d0
	rts
.off	moveq	#-1,d0
	rts

music_fill_from				; d0 = playback's place in the ring
	movem.l	d2-d7/a2-a3,-(sp)
	move.l	d0,d7
	sub.l	music_write,d7
	sub.l	#MUSIC_CHUNK,d7
	if	MUSIC_TRACKS=3			; the ring is not a power of two
	bpl.s	.room				; at worst -MUSIC_RING
	add.l	#MUSIC_RING,d7
.room
	else
	andi.l	#MUSIC_RING-1,d7
	endc
	divu.w	#MUSIC_CHUNK,d7			; whole chunks of room
.next	subq.w	#1,d7
	bmi	.full
	tst.l	music_left
	bne.s	.have
	bsr	.load
	beq	.silence
.have	subq.l	#1,music_left
	move.l	music_next,a0
	move.l	music_write,d1
	lea	music_ring,a2
	add.l	d1,a2
	add.l	#MUSIC_CHUNK,d1
	if	MUSIC_TRACKS=3
	cmpi.l	#MUSIC_RING,d1
	blo.s	.inside
	moveq	#0,d1
.inside
	else
	andi.l	#MUSIC_RING-1,d1
	endc
	move.l	d1,music_write
	move.l	music_last,d0			; both sides in one register: a carry
	moveq	#32/2-1,d3			; between them is one step of 65536
.sample
MUSIC_AT	set	0
	rept	2
	move.w	(a0),d1				; half scale
	swap	d1
	move.w	(a0)+,d1
	add.l	d1,d0				; between the last one and this
	move.l	d0,MUSIC_AT(a2)
	move.l	d0,MUSIC_AT+MUSIC_FRAME(a2)
	move.l	d1,d0
	add.l	d1,d1
	move.l	d1,MUSIC_AT+2*MUSIC_FRAME(a2)
	move.l	d1,MUSIC_AT+3*MUSIC_FRAME(a2)
MUSIC_AT	set	MUSIC_AT+4*MUSIC_FRAME
	endr
	lea	2*4*MUSIC_FRAME(a2),a2
	dbra	d3,.sample
	move.l	d0,music_last
	move.l	a0,music_next
	bra	.next
.full	movem.l	(sp)+,d2-d7/a2-a3
	rts
.silence				; the file has gone: stop playing
	bsr	music_close
	bra.s	.full

.load	move.l	#MUSIC_BLOCK,d0			; Z = nothing to be had
	bsr	music_read
	tst.l	d0
	bmi.s	.gone
	lsr.l	#6,d0
	bne.s	.loaded
	move.w	#0,-(sp)			; end of the piece: from the loop
	move.w	music_handle,-(sp)		; point on
	move.l	music_loop,-(sp)
	move.w	#66,-(sp)			; Fseek
	trap	#1
	lea	10(sp),sp
	move.l	#MUSIC_BLOCK,d0
	bsr	music_read
	tst.l	d0
	bmi.s	.gone
	lsr.l	#6,d0
.loaded	move.l	#music_file,music_next
	move.l	d0,music_left
	rts
.gone	moveq	#0,d0
	rts

	endc
; -----------------------------------------------------------------------------
; Keyboard: TOS hands every raw scan code to the vector below KBDVECS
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
	cmpi.b	#$32,d0				; M: music
	bne.s	.not_m
	st	music_key
.not_m
	ifd	WINDOWED
	cmpi.b	#$2f,d0				; V: what the display shows
	bne.s	.not_v
	addq.b	#1,window_mode
	cmpi.b	#WINDOW_MODES,window_mode
	blo.s	.not_v
	sf	window_mode
.not_v
	endc
	cmpi.b	#$39,d0				; space: every step or real time
	bne.s	.held
	not.b	every_step
.held	movem.l	(sp)+,d0/a0
	rts
.up	sf	(a0,d0.w)
	movem.l	(sp)+,d0/a0
	rts

	ifd	PS1_BENCH
; -----------------------------------------------------------------------------
; Measuring: 26 us steps from the 200 Hz timer's down counter
; -----------------------------------------------------------------------------
bench_time				; d0 = time in 1/38400 s
	movem.l	d1-d2,-(sp)
.again	move.l	HZ200.w,d1
	moveq	#0,d2
	move.b	$fffffa23.w,d2
	cmp.l	HZ200.w,d1
	bne.s	.again
	move.l	d1,d0
	mulu.l	#192,d0
	add.l	#192,d0
	sub.l	d2,d0
	movem.l	(sp)+,d1-d2
	rts
bench_stamp				; d0 = phase * 4
	movem.l	d1/a0,-(sp)
	move.l	d0,d1
	bsr	bench_time
	move.l	bench_ptr,a0
	move.l	d0,-(sp)
	sub.l	bench_last,d0
	add.l	d0,(a0,d1.w)
	move.l	(sp)+,bench_last
	movem.l	(sp)+,d1/a0
	rts
bench_start
	move.l	#bench_table,bench_ptr
	clr.l	bench_count
	ifd	PS1_DUMP
	clr.w	-(sp)
	pea	name_dump
	move.w	#60,-(sp)
	trap	#1
	addq.l	#8,sp
	move.w	d0,dump_handle
	endc
	bsr	bench_time
	move.l	d0,bench_last
	rts
bench_frame				; d0 <> 0 = finished
	add.l	#24,bench_ptr
	addq.l	#1,bench_count
	ifd	PS1_DUMP
	move.l	draw_base,-(sp)
	move.l	#LINE_BYTES*HEIGHT,-(sp)
	move.w	dump_handle,-(sp)
	move.w	#64,-(sp)
	trap	#1
	lea	12(sp),sp
	endc
	cmpi.l	#PS1_BENCH,bench_count
	bhs.s	.finish
	bsr	bench_time
	move.l	d0,bench_last
	moveq	#0,d0
	rts
.finish
	ifd	PS1_DUMP
	move.w	dump_handle,-(sp)
	move.w	#62,-(sp)
	trap	#1
	addq.l	#4,sp
	endc
	clr.w	-(sp)
	pea	name_stats
	move.w	#60,-(sp)
	trap	#1
	addq.l	#8,sp
	move.w	d0,d3
	pea	bench_table
	move.l	#PS1_BENCH*24,-(sp)
	move.w	d3,-(sp)
	move.w	#64,-(sp)
	trap	#1
	lea	12(sp),sp
	move.w	d3,-(sp)
	move.w	#62,-(sp)
	trap	#1
	addq.l	#4,sp
	moveq	#1,d0
	rts
	ifd	PS1_STREAM
dump_stream
	cmpi.l	#PS1_STREAM,bench_count
	bne.s	.no
	clr.w	-(sp)
	pea	name_stream
	move.w	#60,-(sp)
	trap	#1
	addq.l	#8,sp
	move.w	d0,d3
	move.l	draw_stream,-(sp)
	move.l	#STREAM_BYTES,-(sp)
	move.w	d3,-(sp)
	move.w	#64,-(sp)
	trap	#1
	lea	12(sp),sp
	move.w	d3,-(sp)
	move.w	#62,-(sp)
	trap	#1
	addq.l	#4,sp
.no	rts
name_stream	dc.b	"STREAM.BIN",0
	even
	endc
name_stats	dc.b	"PS1STAT.RES",0
name_dump	dc.b	"FRAMES.BIN",0
	even
	endc

	ifd	PS1_TRACE
trace_frame
	move.l	trace_ptr,a0
	cmpa.l	#trace_table+TRACES*24,a0
	bhs.s	.full
	move.l	HZ200.w,(a0)+
	addq.l	#4,a0				; flip fills in the blank
	move.w	drawn_step,(a0)+
	ifd	SCENE
	lea	14(a0),a0
	else
	move.l	angle_x,(a0)+
	move.w	pos_x+2,(a0)+
	move.w	pos_y+2,(a0)+
	move.l	pos_z,(a0)+
	bsr	read_pad_again
	move.w	d0,(a0)+
	endc
	move.l	a0,trace_ptr
	rts
.full	st	quit
	rts
	ifnd	SCENE
read_pad_again
	move.l	a0,-(sp)
	bsr	read_pad
	move.l	(sp)+,a0
	rts
	endc
trace_write
	clr.w	-(sp)
	pea	name_trace
	move.w	#60,-(sp)
	trap	#1
	addq.l	#8,sp
	move.w	d0,d3
	pea	trace_table
	move.l	trace_ptr,d0
	sub.l	#trace_table,d0
	move.l	d0,-(sp)
	move.w	d3,-(sp)
	move.w	#64,-(sp)
	trap	#1
	lea	12(sp),sp
	move.w	d3,-(sp)
	move.w	#62,-(sp)
	trap	#1
	addq.l	#4,sp
	rts
	ifnd	TRACES
TRACES		equ	4000
	endc
trace_ptr	dc.l	trace_table
name_trace	dc.b	"TRACE.BIN",0
	even
	bss
trace_table	ds.b	TRACES*24
trace_flip	ds.l	1
	text
	endc
	ifd	KEEP_STEPS
	bss
built_step	ds.w	1
drawn_step	ds.w	1
	text
	endc

; -----------------------------------------------------------------------------
	data
	cnop	0,4
	ifd	SCENE
data		incbin	"scene.bin"
	else
data		incbin	"ps1_data.bin"
	ifd	SHOW
tour		include	"tour.s"
	endc
	endc
	cnop	0,4
	ifd	SCENE
dsp_image	incbin	"scene_dsp.bin"
	else
	ifd	HIRES
dsp_image	incbin	"ps1_dsp640.bin"
	else
dsp_image	incbin	"ps1_dsp.bin"
	endc
	endc
	cnop	0,4

; The program's upper part first: its address is the same RAM in Y memory.
dsp_loads
	dc.l	2,$200,DI_REST_COUNT,dsp_image+DI_REST
	ifd	DI_HIGH				; and what lies in X memory
	dc.l	1,DI_HIGH_FIRST,DI_HIGH_COUNT,dsp_image+DI_HIGH
	endc
	dc.l	0
dsp_loads_tables
	dc.l	1,DI_X_FIRST,DI_X_COUNT,dsp_image+DI_X
	dc.l	1,DSP_XINV,256,data+PD_INV
	dc.l	1,DSP_XGRAD,1025,data+PD_GRAD
	ifnd	LV_RIDGE			; its quads come with the pictures
	dc.l	1,DSP_XUV,TRIANGLES*2,data+PD_UV
	dc.l	2,DSP_YTRI,TRIANGLES*3,data+PD_TRI
	endc
	ifnd	SCENE
	dc.l	2,DSP_YNORM,3610,data+PD_NORMAL
	endc
	ifd	LV_MANTA
	dc.l	1,DSP_XTABLES,DSP_XTABLES_N,data+PD_DSPX
	dc.l	2,DSP_YTABLES,DSP_YTABLES_N,data+PD_DSPY
	endc
	dc.l	1,DSP_COVER,97,data+PD_COVERX
	dc.l	2,DSP_COVER,97,data+PD_COVERY
	ifnd	SCENE
	dc.l	1,DSP_XPROJ,VERTICES*4,stream_memory	; all 0 so far
	endc
	dc.l	0

	ifd	SCENE
last_blank	dc.l	-1
	else
targets
	dc.l	PD_T4_FIRST,PD_T4_COUNT,data+PD_TARGET4
	dc.l	PD_T5_FIRST,PD_T5_COUNT,data+PD_TARGET5
	dc.l	PD_T6_FIRST,PD_T6_COUNT,data+PD_TARGET6
	dc.l	PD_T7_FIRST,PD_T7_COUNT,data+PD_TARGET7
	dc.l	PD_T8_FIRST,PD_T8_COUNT,data+PD_TARGET8

tims		dc.l	tim10,tim12,tim14,tim26,tim28,tim30
last_blank	dc.l	-1
tim10		incbin	"trex_texture_page_10.tim"
tim12		incbin	"trex_texture_page_12.tim"
tim14		incbin	"trex_texture_page_14.tim"
tim26		incbin	"trex_texture_page_26.tim"
tim28		incbin	"trex_texture_page_28.tim"
tim30		incbin	"trex_texture_page_30.tim"

; scan code, pad bit
key_map		dc.b	$48,P_UP,$50,P_DOWN,$4b,P_LEFT,$4d,P_RIGHT
		dc.b	$11,P_TRIANGLE,$1f,P_CROSS,$1e,P_SQUARE,$20,P_CIRCLE
		dc.b	$10,P_L1,$12,P_R1,$02,P_L2,$04,P_R2,$01,P_SELECT
		dc.b	$13,P_NEAR,$21,P_FAR,-1	; R, F
zero_texel	dc.b	0
full_texel	dc.b	-1
	endc
	ifd	LV_MANTA
name_music	dc.b	"MANTA.SND",0
	else
	ifd	LV_RIDGE
name_music
	ifd	LV_SHOW
	include	"show.i"
	else
	dc.b	"RIDGE.SND",0
	endc
	else
	if	MUSIC
name_music	dc.b	"TREX.SND",0
	endc
	endc
	endc
	ifd	LIGHTS				; from the first level's texels to each
	cnop	0,4
light_way
.k	set	0
	rept	LIGHTS
	dc.l	.k*LIGHT_BYTES
.k	set	.k+1
	endr
	endc
text_machine	dc.b	"This demo needs an Atari Falcon030.",13,10,0
	if	WIDE
text_monitor	dc.b	"This demo needs an RGB or TV monitor.",13,10,0
	else
text_monitor	dc.b	"This demo needs a colour monitor.",13,10,0
	endc
text_locked	dc.b	"The DSP is in use by another program.",13,10,0
text_dsp	dc.b	"The DSP did not start.",13,10,0
text_dma	dc.b	"The sound DMA is in use or has no route from the DSP.",13,10,0
	ifd	INFO_PAGE			; 40 columns at most, as ST low has
	ifd	SCENE
	include	"film_info.s"
	else
text_info	dc.b	27,"E",27,"f"		; clear, no cursor
	dc.b	"T-REX - PlayStation Demo One, 1995",13,10
	dc.b	"on the Atari Falcon030",13,10,13,10
	dc.b	"Model     1376 vertices, 3610 normals",13,10
	dc.b	"          2724 triangles",13,10
	ifd	HIRES
	dc.b	"Picture   640 x 240, true colour",13,10
	else
	dc.b	"Picture   256 x 240, true colour",13,10
	endc
	dc.b	"DSP56001  geometry, light, spans",13,10
	dc.b	"68030     motion, music, drawing",13,10,13,10
	ifd	SHOW				; TREXTOUR: the keys do not steer
	dc.b	"The show, then a camera tour.",13,10,13,10
	dc.b	"KEYS",13,10
	dc.b	" Space   every step / keep time",13,10
	dc.b	" M       music off, on",13,10
	dc.b	" Esc     quit",13,10
	else
	dc.b	"KEYS  (after the 10 second opening)",13,10
	dc.b	" Arrows  move        A, D  turn",13,10
	dc.b	" W, S    tilt        R, F  zoom in, out",13,10
	dc.b	" Q, E    head to you, away",13,10
	dc.b	" 1       open mouth  3     bare teeth",13,10
	dc.b	" Space   every step / keep time",13,10
	dc.b	" M       music off, on",13,10
	ifd	WINDOWED
	dc.b	" V       display TEST: rows + columns,",13,10
	dc.b	"         rows only, all",13,10
	endc
	dc.b	" Esc     quit",13,10,13,10
	dc.b	"Without a key it ends after 100 s.",13,10
	endc
	dc.b	13,10
	dc.b	"Press a key to start, Esc to leave.",13,10
	dc.b	"It starts by itself in 20 seconds.",0
	endc
	endc
	even

	bss
	ifd	INFO_PAGE
	ifd	SCENE
info_digits	ds.b	8			; of info_number
info_digits_end
	endc
	endc
	cnop	0,4
old_ssp		ds.l	1
old_cache	ds.l	1
page_base	ds.l	PAGES*(1+SPARES)
draw_base	ds.l	1
draw_bands	ds.l	1
stream_base	ds.l	1
build_stream	ds.l	1			; the DSP's
draw_stream	ds.l	1
	ifd	SCENE
stream_safe	ds.l	1			; stream up to here is in memory
	else
	ifd	HIRES
stream_safe	ds.l	1
	endc
hole_end	ds.l	1
hole_list	ds.l	HOLES
	endc
bands_of	ds.l	PAGES+1
due		ds.l	1			; next step's time, 1/256 ticks
built_time	ds.l	1			; of the step the DSP is building
drawn_time	ds.l	1			; of the one being drawn
delay		ds.l	1			; from a step's time to its picture
least_left	ds.l	1			; least time to spare lately
flip_slot	ds.l	1			; our place in TOS's list, or 0
flip_time	ds.l	1			; not before
flip_base	ds.l	1
idle		ds.l	1			; blanks without input
script		ds.l	1
angle_x		ds.w	1
angle_y		ds.w	1
matrix_angle	ds.l	1
pos_x		ds.l	1
pos_y		ds.l	1
pos_z		ds.l	1
filtered	ds.l	9			; channels 4..12
weights		ds.l	5			; targets 4..8
pose		ds.l	1
old_physbase	ds.l	1
old_width	ds.l	1
old_scroll	ds.l	1
old_htiming	ds.l	4
old_vtiming	ds.l	4
old_control	ds.l	1
old_border	ds.l	1
old_keys	ds.l	1
key_vector	ds.l	1
tos_loader	ds.l	TOS_LOADER_WORDS
music_place	ds.l	1			; playback's place in the ring
music_write	ds.l	1			; next chunk's
music_left	ds.l	1			; chunks left in music_file
music_next	ds.l	1
music_loop	ds.l	1			; in the file
music_handle	ds.w	1
music_last	ds.l	1
	ifd	PS1_BENCH
bench_ptr	ds.l	1
bench_last	ds.l	1
bench_count	ds.l	1
bench_table	ds.l	(PS1_BENCH+1)*6
dump_handle	ds.w	1
	endc
delay_count	ds.w	1
old_spshift	ds.w	1
old_sync	ds.w	1
monitor		ds.w	1
page		ds.w	1
step		ds.w	1
	ifnd	SCENE
jaw_index	ds.w	1
controls	ds.w	13
active		ds.w	9			; steps until a ring is all zero
history		ds.w	9*24
	ifd	HIRES
	endc
rotation	ds.w	9
camera		ds.w	9
	endc
old_shift	ds.b	1
auto_play	ds.b	1
quit		ds.b	1
every_step	ds.b	1
flip_waits	ds.b	1
prepared	ds.b	1
bands_read	ds.b	1
music_on	ds.b	1
music_running	ds.b	1
music_off	ds.b	1
music_key	ds.b	1
keys		ds.b	128
	cnop	0,4
page_bands	ds.l	(PAGES+1)*BANDS*2
triangle_table	ds.l	(TRIANGLES*SETS+SPRITES)*2
	ifnd	SCENE
pose_work	ds.w	VERTICES*3
	cnop	0,4
clut_memory	ds.b	6*CLUT_BYTES
pose_memory	ds.l	PD_POSES*VERTICES*2
	endc
	if	MUSIC
music_ring	ds.b	MUSIC_RING
music_file	ds.b	MUSIC_BLOCK
	endc
stream_memory	ds.b	2*STREAM_BYTES+16
page_memory	ds.b	PAGES*(1+SPARES)*PAGE_BYTES+256
