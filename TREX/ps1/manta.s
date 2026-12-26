; -----------------------------------------------------------------------------
; The PlayStation manta demo for ps1_demo.s (OPTIMIZATION.md section 1.5b): the
; manta's motion, its two palettes and the water.  The fish are the DSP's,
; manta_dsp.asm; it gets some fifty words a picture.
; -----------------------------------------------------------------------------
P_START		equ	11			; a pad bit the T-Rex does not use
CHANNELS	equ	10
TAPS_LONG	equ	64			; channels 0, 1, 2 and 7
TAPS_SHORT	equ	16
FRIGHT		equ	45000			; so fast a rise scares the fish
STEPS_MOST	equ	12			; of a picture, as prepare has it

; A picture's record: what its palettes need
	rsreset
M_DEPTH		rs.l	1			; of the manta's centre
M_ROW		rs.l	1			; its row, from the picture's middle
M_SIZE		rs.b	0
RECORDS		equ	2

; Palettes for the three fish near by and the 200 others, and the manta's
make_triangle_table
	lea	data+PD_KIND,a0
	lea	triangle_table,a1
	move.w	#TRIANGLES-1,d7
.next	moveq	#0,d0
	move.b	(a0)+,d0
	move.l	(.palettes,pc,d0.w*4),(a1)+
	move.l	(.textures,pc,d0.w*4),(a1)+
	dbra	d7,.next
	move.l	#school_cluts,d0
	lea	.poses(pc),a2
	moveq	#3-1,d7
.pose	move.l	(a2)+,d1
	move.w	#SCHOOL_LEVELS*SCHOOL_BANDS-1,d6
.shade	move.l	d0,(a1)+
	move.l	d1,(a1)+
	add.l	#512,d0
	dbra	d6,.shade
	dbra	d7,.pose

	; The school's palettes: what is half see-through gets mixed with the water
	; behind it, whose colour depends on the row
	lea	data+PD_SHADES,a3
	lea	school_cluts,a1
	lea	data+PD_MIXED,a4
	moveq	#3-1,d7
.clut_pose
	moveq	#SCHOOL_LEVELS-1,d6
.clut_level
	lea	data+PD_BANDS,a2
	moveq	#SCHOOL_BANDS-1,d5
.clut_band
	move.l	a3,a0
	moveq	#512/16-1,d0
.copy	rept	4
	move.l	(a0)+,(a1)+
	endr
	dbra	d0,.copy
	lea	-512(a1),a5
	move.w	(a2)+,d3
	move.l	a4,a0
	moveq	#0,d4
	move.b	(a0)+,d4
	moveq	#0,d0
.mixed	move.b	(a0)+,d0
	move.w	(a5,d0.w*2),d1
	move.w	d1,d2
	eor.w	d3,d1
	and.w	d3,d2
	andi.w	#$f7de,d1
	lsr.w	#1,d1
	add.w	d2,d1
	move.w	d1,(a5,d0.w*2)
	dbra	d4,.mixed
	dbra	d5,.clut_band
	lea	512(a3),a3
	dbra	d6,.clut_level
	lea	256(a4),a4
	dbra	d7,.clut_pose
	rts
.palettes
	dc.l	manta_cluts,manta_cluts+512,data+PD_NEAR
.textures
	dc.l	data+PD_TEXELS+TEXTURE0,data+PD_TEXELS+TEXTURE1,data+PD_TEXELS+TEXTURE2
.poses	dc.l	data+PD_TEXELS+TEXTURE3,data+PD_TEXELS+TEXTURE4,data+PD_TEXELS+TEXTURE5

; -----------------------------------------------------------------------------
; Motion: ten channels through FIR filters
; -----------------------------------------------------------------------------
engine_start
	clr.b	quit
	clr.w	step
	clr.w	steps_new
	move.l	#manta_records,built_record
	lea	manta_history,a0
	move.w	#CHANNELS*TAPS_LONG*2-1,d0
.wipe	clr.w	(a0)+
	dbra	d0,.wipe
	move.l	#$0c00,manta_x			; angles about x and y
	move.l	#3000,manta_px
	clr.l	manta_py
	clr.l	manta_pz
	move.l	#-30000,manta_camera
	st	manta_intro
	; it has been swimming for 32 steps
	moveq	#0,d7
.warm	lea	manta_input,a0
	moveq	#CHANNELS-1,d0
.still	clr.w	(a0)+
	dbra	d0,.still
	move.w	#$1000/$800,manta_input+1*2
	bsr	manta_filter
	addq.w	#1,d7
	cmpi.w	#32,d7
	bne.s	.warm

	moveq	#PAGES-1,d7			; water everywhere
	lea	page_base,a3
.page	move.l	(a3)+,a0
	lea	data+PD_WATER,a1
	move.w	#HEIGHT-1,d6
.row	move.l	(a1)+,d0
	move.l	(a1)+,d1
	moveq	#WIDTH/16-1,d5
.pixels	rept	4
	move.l	d0,(a0)+
	move.l	d1,(a0)+
	endr
	dbra	d5,.pixels
	dbra	d6,.row
	dbra	d7,.page
	rts

engine_step
	add.l	#STEP_TIME,due
	bsr	read_pad
	btst	#P_SELECT,d0
	beq.s	.stay
	st	quit
.stay	tst.w	d0
	beq.s	.no_input
	clr.l	idle
.no_input
	addq.l	#2,idle				; blanks
	ifnd	STAY				; the original leaves by itself, too
	cmpi.l	#5001,idle
	blo.s	.not_idle
	st	quit
.not_idle
	endc

	; What the pad and the script ask for.  Channels 0 to 2 count 0x800, 3 and 7
	; 0x1000 of the original's units, so that all of them fit a word.
	lea	manta_input,a1
	moveq	#0,d6				; fright
	btst	#P_START,d0
	beq.s	.calm
	moveq	#1,d6
.calm	moveq	#8,d1				; turn
	btst	#P_SQUARE,d0
	bne.s	.turn
	neg.w	d1
	btst	#P_CIRCLE,d0
	bne.s	.turn
	moveq	#0,d1
.turn	move.w	d1,4*2(a1)
	moveq	#8,d1				; tilt
	btst	#P_CROSS,d0
	bne.s	.tilt
	neg.w	d1
	btst	#P_TRIANGLE,d0
	bne.s	.tilt
	moveq	#0,d1
.tilt	move.w	d1,5*2(a1)
	moveq	#-30,d1				; near and far
	btst	#P_R1,d0
	bne.s	.depth
	neg.w	d1
	btst	#P_L1,d0
	bne.s	.depth
	moveq	#0,d1
.depth	move.w	d1,8*2(a1)
	moveq	#-15,d1				; aside
	btst	#P_LEFT,d0
	bne.s	.side
	neg.w	d1
	btst	#P_RIGHT,d0
	bne.s	.side
	moveq	#0,d1
.side	move.w	d1,6*2(a1)
	moveq	#-15,d1				; up and down
	btst	#P_UP,d0
	bne.s	.lift
	neg.w	d1
	btst	#P_DOWN,d0
	bne.s	.lift
	moveq	#0,d1
.lift	clr.w	9*2(a1)
	move.w	step,d7
	move.w	d7,d2				; places in the swimming's tables
	mulu.w	#50,d2
	lsr.l	#7,d2
	andi.w	#31,d2
	move.w	d7,d3
	mulu.w	#5,d3
	lsr.l	#3,d3
	andi.w	#31,d3
	move.w	(data+PD_SWIM0,d2.w*2),0*2(a1)
	move.w	(data+PD_SWIM1,d2.w*2),1*2(a1)
	move.w	(data+PD_SWIM2,d2.w*2),2*2(a1)
	move.w	(data+PD_SWIM3,d3.w*2),3*2(a1)
	add.w	(data+PD_SWIM7,d2.w*2),d1
	move.w	d1,7*2(a1)
	tst.b	manta_intro			; the camera follows until it is near
	beq.s	.steered
	subi.w	#10,6*2(a1)
	move.w	#$50,9*2(a1)
	move.l	manta_pz,d1
	sub.l	manta_camera,d1
	cmpi.l	#13000,d1
	bge.s	.steered
	sf	manta_intro
.steered
	move.w	d6,-(sp)
	bsr	manta_filter
	move.w	(sp)+,d6

	lea	manta_output,a1
	move.l	5*4(a1),d0
	add.w	d0,manta_x
	move.l	4*4(a1),d0
	add.w	d0,manta_y
	move.l	6*4(a1),d0
	add.l	d0,manta_px
	move.l	7*4(a1),d0			; is a rise, in 1/4096
	move.l	d0,d1
	bpl.s	.down
	add.l	#4095,d1
.down	moveq	#12,d2
	asr.l	d2,d1
	add.l	d1,manta_py
	add.l	#FRIGHT,d0
	cmpi.l	#2*FRIGHT,d0
	bls.s	.slow
	addq.w	#1,d6
.slow	move.l	9*4(a1),d0
	add.l	d0,manta_camera
	move.l	8*4(a1),d0
	add.l	d0,manta_pz
	tst.l	d0
	bpl.s	.placed
	move.l	manta_pz,d1			; no nearer than that
	sub.l	manta_camera,d1
	cmpi.l	#3000,d1
	bge.s	.placed
	sub.l	d0,manta_pz
.placed
	; This step for the fish
	move.w	steps_new,d0
	cmpi.w	#STEPS_MOST,d0
	bhs.s	.full
	move.w	d0,d1
	lsl.w	#4,d1
	lea	(manta_steps,d1.w),a0
	moveq	#0,d1
	move.w	d6,d1
	move.l	d1,(a0)+
	move.l	manta_px,(a0)+
	move.l	manta_py,(a0)+
	move.l	manta_pz,(a0)+
	addq.w	#1,d0
	move.w	d0,steps_new
.full	addq.w	#1,step
	rts

; manta_input at step d7 through all filters: manta_output
manta_filter
	moveq	#0,d6
	lea	manta_history,a1
.channel
	lea	data+PD_KERNEL16,a0
	moveq	#TAPS_SHORT,d5
	move.w	#%0010000111,d0
	btst	d6,d0
	beq.s	.short
	lea	data+PD_KERNEL64,a0
	moveq	#TAPS_LONG,d5
.short	; The ring twice, so that the taps lie in a row
	move.w	d5,d0
	subq.w	#1,d0
	and.w	d7,d0
	lea	(a1,d0.w*2),a2
	move.w	(manta_input,d6.w*2),d1
	move.w	d1,(a2)
	lea	(a2,d5.w*2),a2
	move.w	d1,(a2)+
	moveq	#0,d2
	tst.w	d1
	beq.s	.quiet
	move.w	d5,(manta_active,d6.w*2)
.quiet	tst.w	(manta_active,d6.w*2)
	beq.s	.filtered
	subq.w	#1,(manta_active,d6.w*2)
	lsr.w	#2,d5
	subq.w	#1,d5
.tap	rept	4
	move.w	(a0)+,d1
	muls.w	-(a2),d1
	add.l	d1,d2
	endr
	dbra	d5,.tap
.filtered
	; back to the original's units, >> 12
	cmpi.w	#3,d6
	beq.s	.whole
	blo.s	.half
	cmpi.w	#7,d6
	beq.s	.whole
	moveq	#12,d1
	asr.l	d1,d2
	bra.s	.whole
.half	asr.l	#1,d2
.whole	move.l	d2,(manta_output,d6.w*4)
	lea	TAPS_LONG*2*2(a1),a1
	addq.w	#1,d6
	cmpi.w	#CHANNELS,d6
	bne	.channel
	rts

; d0 = pad word
read_pad
	moveq	#0,d0
	ifd	MANTA_KEYS			; tests: the pad's word from a step on
	lea	manta_keys,a0
.look	move.w	(a0)+,d1
	bmi.s	.found
	cmp.w	step,d1
	bhi.s	.found
	move.w	(a0)+,d0
	bra.s	.look
.found	rts
manta_keys
	include	"keys.i"
	dc.w	-1
	else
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
	endc

; -----------------------------------------------------------------------------
; FRAME
; -----------------------------------------------------------------------------
MUL12	macro					; \2 = \1 * \2 >> 12, a word
	muls.w	\1,\2
	lsl.l	#4,\2
	swap	\2
	endm
SEND8	macro					; \1 * 8
	ext.l	\1
	lsl.l	#3,\1
	SENDABLE
	move.l	\1,HOST_DATA(a5)
	endm

send_frame
	moveq	#3,d0
	bsr	dsp_send
	moveq	#0,d0
	move.w	steps_new,d0
	clr.w	steps_new
	move.w	d0,d2
	bsr	dsp_send
	lea	manta_steps,a0
	lsl.w	#2,d2
	subq.w	#1,d2
.step	SENDABLE
	move.l	(a0)+,HOST_DATA(a5)
	dbra	d2,.step

	; Rotation about y, then x, as the original's RotMatrix with z = 0
	lea	data+PD_SINCOS,a0
	move.w	manta_x,d0
	bsr	.sincos				; d0 = sx, d1 = cx
	move.w	d0,d2
	move.w	d1,d3
	move.w	manta_y,d0
	bsr	.sincos				; d0 = sy, d1 = cy
	lea	manta_matrix,a1
	move.w	d0,2*2(a1)			; m2 = sy
	move.w	d1,d4
	muls.w	d2,d4
	neg.l	d4
	lsl.l	#4,d4
	swap	d4
	move.w	d4,5*2(a1)			; m5 = -(cy * sx)
	move.w	d1,d4
	MUL12	d3,d4
	move.w	d4,8*2(a1)			; m8 = cy * cx
	move.w	d1,0*2(a1)			; m0 = cy
	clr.w	1*2(a1)				; m1 = -(0 * cy)
	neg.w	d0				; t = -sy
	move.w	d0,d4
	MUL12	d2,d4
	neg.w	d4
	move.w	d4,3*2(a1)			; m3 = -(t * sx)
	move.w	d0,d4
	MUL12	d3,d4
	move.w	d4,6*2(a1)			; m6 = t * cx
	move.w	d3,4*2(a1)			; m4 = cx
	move.w	d2,7*2(a1)			; m7 = sx
	move.l	a1,a0				; the manta is shown at a quarter of its size
	moveq	#9-1,d4
.quarter
	move.w	(a0),d0
	asr.w	#2,d0
	move.w	d0,(a0)+
	dbra	d4,.quarter

	; Seen by the camera: rows 1 and 3 * 4097, row 2 * 2048, and its place
	move.l	manta_camera,d0
	neg.l	d0
	muls.l	#4097,d0
	moveq	#12,d1
	asr.l	d1,d0
	move.l	d0,d7				; T
	move.l	manta_pz,d2
	muls.l	#4097,d2
	asr.l	d1,d2
	add.l	d7,d2
	move.l	d2,d3
	bsr	.view_offset
	move.l	d3,M_DEPTH(a2)
	lea	6*2(a1),a0
	move.w	#4097,d4
	bsr	.send_row
	move.l	manta_px,d2
	muls.l	#4097,d2
	moveq	#12,d1
	asr.l	d1,d2
	SENDABLE
	move.l	d2,HOST_DATA(a5)
	move.w	2*2(a1),d2
	MUL12	d4,d2
	SEND8	d2
	move.w	0*2(a1),d2
	MUL12	d4,d2
	SEND8	d2
	move.w	1*2(a1),d2
	MUL12	d4,d2
	SEND8	d2
	move.l	manta_py,d2
	asr.l	#1,d2
	move.l	d2,M_ROW(a2)			; the projection follows
	SENDABLE
	move.l	d2,HOST_DATA(a5)
	lea	3*2(a1),a0
	move.w	#2048,d4
	bsr	.send_row

	move.l	d7,d0				; the camera, and the viewer
	bsr	dsp_send
	move.l	d7,d0
	muls.l	#-4097,d0
	moveq	#12,d1
	asr.l	d1,d0
	bsr	dsp_send
	lea	manta_output,a0			; weights: three for the manta, two
	moveq	#4-1,d2				; for the fish
	moveq	#9,d3
.weight	move.l	(a0)+,d0
	move.l	d0,d4
	lsl.l	d3,d0
	bsr	dsp_send
	dbra	d2,.weight
	asr.l	#1,d4
	lsl.l	d3,d4
	move.l	d4,d0
	bra	dsp_send

.view_offset				; the next record: a2
	move.l	built_record,a2
	lea	M_SIZE(a2),a2
	cmpa.l	#manta_records+RECORDS*M_SIZE,a2
	bne.s	.same
	lea	manta_records,a2
.same	move.l	a2,built_record
	SENDABLE
	move.l	d2,HOST_DATA(a5)
	rts
.send_row				; three words from a0, * d4 >> 12
	moveq	#3-1,d1
.word	move.w	(a0)+,d2
	MUL12	d4,d2
	SEND8	d2
	dbra	d1,.word
	rts
.sincos					; d0 = angle; the sine of a negative one
	tst.w	d0				; is minus that of the positive one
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

; -----------------------------------------------------------------------------
; The picture to draw next: its palettes, and water where the page's last one had
; anything
; -----------------------------------------------------------------------------
clear_page
	bsr	manta_colours
	move.l	draw_base,a0
	move.l	draw_bands,a1			; a bit per 8 x 4 pixels
	lea	data+PD_WATER,a3
	movem.l	a5-a6,-(sp)
	move.w	#CELL_ROWS-1,d7
.cells	move.l	(a1)+,d6
	beq.s	.done
	move.l	a0,a2
.run	bfffo	d6{0:32},d1			; the next cells in a row
	lsl.l	d1,d6
	lsl.w	#4,d1
	adda.w	d1,a2
	not.l	d6
	bfffo	d6{0:32},d5			; so many
	not.l	d6
	lsl.l	d5,d6
	subq.w	#1,d5
	move.l	a3,a4
	move.l	a2,a5
	moveq	#4-1,d4
.row	move.l	(a4)+,d0			; four pixels, over and over
	move.l	(a4)+,d1
	move.l	a5,a6
	move.w	d5,d3
.cell	move.l	d0,(a6)+
	move.l	d1,(a6)+
	move.l	d0,(a6)+
	move.l	d1,(a6)+
	dbra	d3,.cell
	lea	LINE_BYTES(a5),a5
	dbra	d4,.row
	addq.w	#1,d5
	lsl.w	#4,d5
	adda.w	d5,a2
	tst.l	d6
	bne.s	.run
.done	lea	LINE_BYTES*4(a0),a0
	lea	4*8(a3),a3
	dbra	d7,.cells
	movem.l	(sp)+,a5-a6
	rts

; The end of a picture: where the DSP has drawn, for the page's next turn
read_cells
	move.l	bands_of+PAGES*4,a0
	moveq	#CELL_ROWS-1,d1
.row	READABLE
	move.l	HOST_DATA(a5),d0		; 24 cells
	lsl.l	#8,d0
	READABLE
	move.l	HOST_DATA(a5),d2		; 8 and one beyond the edge
	lsr.w	#1,d2
	move.b	d2,d0
	move.l	d0,(a0)+
	dbra	d1,.row
	ifd	MANTA_DUMP			; tests: what the DSP has made of this step
	movem.l	d2-d3/a2,-(sp)
	lea	.parts(pc),a2
	moveq	#2-1,d3
.part	moveq	#6,d0				; READX
	bsr	dsp_send
	move.l	(a2)+,d0
	bsr	dsp_send
	move.l	(a2),d0
	bsr	dsp_send
	move.l	(a2),d1
	lea	dump_words,a0
.word	READABLE
	move.l	HOST_DATA(a5),(a0)+
	subq.l	#1,d1
	bne.s	.word
	tst.w	dump_file
	bne.s	.open
	clr.w	-(sp)
	pea	name_words
	move.w	#60,-(sp)
	trap	#1
	addq.l	#8,sp
	move.w	d0,dump_file
.open	move.l	(a2)+,d0
	pea	dump_words
	lsl.l	#2,d0
	move.l	d0,-(sp)
	move.w	dump_file,-(sp)
	move.w	#64,-(sp)
	trap	#1
	lea	12(sp),sp
	dbra	d3,.part
	movem.l	(sp)+,d2-d3/a2
	rts
.parts	dc.l	DSP_XRECORD,8*200,DSP_XPROJ,4*VERTICES
name_words	dc.b	"WORDS.BIN",0
	even
	bss
	cnop	0,4
dump_words	ds.l	4*VERTICES
dump_file	ds.w	1
	text
	endc
	rts

; The manta fades into the water with its depth: half of what the fish do, and the
; water's colour is that at its centre.  Three tables of 32, one per channel.
manta_colours
	movem.l	d2-d7/a2-a4,-(sp)
	move.l	drawn_record,a2
	move.l	M_DEPTH(a2),d0
	move.l	#1000<<16,d1			; H / z, rounded
	move.l	d0,d2
	lsr.l	#1,d2
	add.l	d2,d1
	divu.l	d0,d1
	move.l	d1,d2
	mulu.l	#2880,d2
	move.l	#$1400000,d3
	sub.l	d2,d3
	bpl.s	.near_not
	moveq	#0,d3
.near_not
	moveq	#12,d4
	lsr.l	d4,d3
	cmpi.l	#4096,d3
	bls.s	.far_not
	move.l	#4096,d3
.far_not
	neg.l	d3
	add.l	#4096,d3
	lsr.l	#1,d3				; d3 = how much is its own
	lsr.l	#2,d0
	subi.l	#600,d0				; (the program's own oddity)
	cmpi.l	#4,d0
	bhs.s	.usual
	move.l	#4096,d3
.usual	move.l	M_ROW(a2),d2
	muls.l	d1,d2
	swap	d2				; its row
	ext.l	d2
	lsl.l	#7,d2
	divs.w	#15,d2
	ext.l	d2
	add.l	#$800,d2
	bpl.s	.below
	moveq	#0,d2
.below	cmpi.l	#$1000,d2
	bls.s	.above
	move.l	#$1000,d2
.above	; Green and blue of the water there; it has no red
	move.l	#$1000,d1
	sub.l	d2,d1
	move.w	d1,d5
	mulu.w	#$50,d5
	lsr.l	d4,d5
	move.w	d2,d0
	mulu.w	#$14,d0
	lsr.l	d4,d0
	add.l	d0,d5				; green
	move.w	d1,d6
	mulu.w	#$f0,d6
	lsr.l	d4,d6
	mulu.w	#$64,d2
	lsr.l	d4,d2
	add.l	d2,d6				; blue
	move.l	#$1000,d0
	sub.l	d3,d0
	mulu.w	d0,d5
	lsr.l	d4,d5
	mulu.w	d0,d6
	lsr.l	d4,d6
	; The same as last time?
	move.w	d3,d0
	swap	d0
	move.b	d5,d0
	lsl.w	#8,d0
	move.b	d6,d0
	cmp.l	colours_last,d0
	beq	.same
	move.l	d0,colours_last
	lea	manta_ramps,a0
	lsl.l	#3,d3				; one of 32 levels more
	moveq	#0,d0
	moveq	#32-1,d7
.level	move.l	d0,d1
	lsr.l	d4,d1				; 0..255
	move.w	d1,d2
	lsr.w	#3,d2
	ror.w	#5,d2				; red: << 11
	move.w	d2,(a0)+
	move.w	d1,d2
	add.w	d5,d2
	lsr.w	#3,d2				; green is half a level less on average,
	add.w	d2,d2				; the GPU's dithering
	beq.s	.no_green
	subq.w	#1,d2
.no_green
	lsl.w	#5,d2
	move.w	d2,(a0)+
	add.w	d6,d1
	lsr.w	#3,d1
	move.w	d1,(a0)+
	add.l	d3,d0
	dbra	d7,.level
	lea	data+PD_COLOURS,a0
	lea	manta_ramps,a1
	lea	manta_cluts,a2
	move.w	#512-1,d7
	moveq	#0,d0
.entry	move.b	(a0)+,d0
	move.w	(a1,d0.w),d1
	move.b	(a0)+,d0
	or.w	(a1,d0.w),d1
	move.b	(a0)+,d0
	or.w	(a1,d0.w),d1
	move.w	d1,(a2)+
	dbra	d7,.entry
.same	movem.l	(sp)+,d2-d7/a2-a4
	rts

live_ahead
	rts

; Scan code, pad bit: as the T-Rex's, and Start
key_map		dc.b	$48,P_UP,$50,P_DOWN,$4b,P_LEFT,$4d,P_RIGHT
		dc.b	$11,P_TRIANGLE,$1f,P_CROSS,$1e,P_SQUARE,$20,P_CIRCLE
		dc.b	$10,P_L1,$12,P_R1,$1c,P_START,$01,P_SELECT,-1
	even

	bss
	cnop	0,4
built_record	ds.l	1			; the picture the DSP has got
drawn_record	ds.l	1			; the one that is being drawn
manta_records	ds.b	RECORDS*M_SIZE
manta_steps	ds.l	STEPS_MOST*4
manta_output	ds.l	CHANNELS
manta_px	ds.l	1
manta_py	ds.l	1
manta_pz	ds.l	1
manta_camera	ds.l	1
colours_last	ds.l	1
manta_x		ds.w	1			; and
manta_y		ds.w	1
steps_new	ds.w	1
manta_input	ds.w	CHANNELS
manta_active	ds.w	CHANNELS		; steps until a ring is all zero
manta_matrix	ds.w	9
manta_ramps	ds.w	32*3
manta_history	ds.w	CHANNELS*TAPS_LONG*2
manta_intro	ds.b	1
	cnop	0,4
manta_cluts	ds.w	2*256
school_cluts	ds.w	SPRITES*256
	text
