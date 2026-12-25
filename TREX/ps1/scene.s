; -----------------------------------------------------------------------------
; Scenes of tools/make_scene_demo.py for ps1_demo.s (OPTIMIZATION.md 1.6)
;
; A film of SAMPLES pictures in a loop, STEP_TIME apart, or each as long as
; PD_STEPS says.  PD_FRAME has a record
; per picture: offsets in the scene's data, 0 = none.  If LIVE chase.s makes the
; records instead, one ahead of the picture that the DSP is at.
; -----------------------------------------------------------------------------
F_MATRIX	equ	0			; 12 longs per object
F_POSE		equ	4			; vertices of the object that changes shape,
						; or if SETS > 1 the number of the meshes
F_BACKDROP	equ	8			; a new one is a cut
F_SHADOW	equ	12
F_BEHIND	equ	16			; points behind and in front of the
F_FRONT		equ	20			; model: count, then per point its
F_LEVEL		equ	24			; distance in pixels and colour
F_CELLS		equ	28			; F_LEVEL: colour table per triangle
F_SIZE		equ	32			; F_CELLS: a bit per 8 x 4 pixels, first
						; where anything is on the backdrop, then
						; where the model hides all of it; if
						; FILLED only this, a picture is everywhere
CELL_BYTES	equ	CELL_ROWS*CELL_LONGS*4		; of either

; Colour table and texture page per triangle: offsets in the scene's data
make_triangle_table
	lea	data+PD_TABLE,a0
	lea	triangle_table,a1
	move.w	#TRIANGLES*SETS-1,d7
.next	move.l	(a0)+,d0
	add.l	#data+PD_CLUT,d0
	move.l	d0,(a1)+
	move.l	(a0)+,d0
	add.l	#data+PD_TEXELS,d0
	move.l	d0,(a1)+
	dbra	d7,.next
	rts

	if	LIVE
	ifd	LV_AROUND
	include	"frost.s"
	else
	include	"chase.s"
	endc
	else
engine_start
	ifnd	FILM_FIRST
FILM_FIRST	equ	0			; tests may begin with a later picture
	endc
	move.w	#(FILM_FIRST+SAMPLES-1)//SAMPLES,step
	clr.b	quit
	rts

engine_step
	ifnd	PD_STEPS
	add.l	#STEP_TIME,due
	endc
	move.w	step,d0
	addq.w	#1,d0
	cmpi.w	#SAMPLES,d0
	blo.s	.lap
	moveq	#0,d0
.lap	move.w	d0,step
	ifd	PD_STEPS			; each picture has its own time
	lea	data+PD_STEPS,a0
	moveq	#0,d1
	move.w	(a0,d0.w*2),d1
	add.l	d1,due
	endc
	tst.b	keys+1				; Esc
	beq.s	.stay
	st	quit
.stay	rts

; a6 = record of picture d0
frame_record
	ext.l	d0
	lsl.l	#5,d0
	lea	data+PD_FRAME,a6
	add.l	d0,a6
	rts

; FRAME: per object its matrix, the number of its vertices, and those
send_frame
	move.w	step,d0
	bsr	frame_record
	if	SETS-1
	move.l	F_POSE(a6),d0
	cmp.l	dsp_set,d0
	beq.s	.has_it
	bsr	send_set
.has_it
	endc
	moveq	#3,d0
	bsr	dsp_send
	lea	data,a2
	add.l	F_MATRIX(a6),a2
	lea	data+PD_REST,a3
	lea	data+PD_OBJECTS,a4
	if	SETS-1
	move.l	F_POSE(a6),d0
	move.l	d0,d1
	mulu.l	#SET_REST,d1
	add.l	d1,a3
	mulu.l	#OBJECTS*2,d0
	add.l	d0,a4
	endc
	moveq	#OBJECTS-1,d6
.object
	if	SHAPES
	tst.w	d6
	bne.s	.rigid
	lea	data,a3
	add.l	F_POSE(a6),a3
.rigid
	endc
	moveq	#12-1,d1
.matrix	SENDABLE
	move.l	(a2)+,HOST_DATA(a5)
	dbra	d1,.matrix
	moveq	#0,d7
	move.w	(a4)+,d7			; a multiple of 8
	SENDABLE
	move.l	d7,HOST_DATA(a5)
	lsr.w	#3,d7
	subq.w	#1,d7
.pose	rept	8
	SENDABLE2
	move.l	(a3)+,HOST_DATA(a5)
	move.l	(a3)+,HOST_DATA(a5)
	endr
	dbra	d7,.pose
	dbra	d6,.object
	rts
	endc

	if	SETS-1
; Set d0 of meshes for the DSP, which is idle: other triangles and texels.  The
; vertices come with every picture anyway.
send_set
	move.l	d0,dsp_set
	move.l	d0,d1
	mulu.l	#TRIANGLES*8,d0
	lea	data+PD_UV,a0
	add.l	d0,a0
	mulu.l	#TRIANGLES*12,d1
	lea	data+PD_TRI,a1
	add.l	d1,a1
	moveq	#1,d0				; LOADX
	bsr	dsp_send
	move.l	#DSP_XUV,d0
	bsr	dsp_send
	move.l	#TRIANGLES*2,d0
	bsr	dsp_send
	move.w	#TRIANGLES*2-1,d1
.uv	SENDABLE
	move.l	(a0)+,HOST_DATA(a5)
	dbra	d1,.uv
	moveq	#2,d0				; LOADY
	bsr	dsp_send
	move.l	#DSP_YTRI,d0
	bsr	dsp_send
	move.l	#TRIANGLES*3,d0
	bsr	dsp_send
	move.w	#TRIANGLES*3-1,d1
.tri	SENDABLE
	move.l	(a1)+,HOST_DATA(a5)
	dbra	d1,.tri
	rts
	endc

; Give a page its background back: where the last picture on it had something
; and the new one's model does not hide it, or all of it after a cut.  Then
; this picture's shadows and the points behind its model.
clear_page
	move.w	drawn_step,d0
	bsr	frame_record
	move.l	F_LEVEL(a6),d0
	add.l	#data,d0
	move.l	d0,draw_levels
	if	SETS-1
	move.l	F_POSE(a6),d0
	mulu.l	#TRIANGLES*8,d0
	add.l	#triangle_table,d0
	move.l	d0,draw_table
	endc
	if	SPARES
	bsr	spare_swap
	endc
	move.w	page,d0
	if	SPARES
	add.w	page_set,d0
	endc
	lea	(page_frame,d0.w*4),a4
	move.l	(a4),d0				; what is on the page
	move.l	a6,(a4)
	move.l	d0,a4
	move.l	draw_base,a0
	tst.l	d0
	beq	whole_page
	if	BLACK=0
	move.l	F_BACKDROP(a6),d1
	cmp.l	F_BACKDROP(a4),d1
	bne	whole_page
	add.l	#data,d1
	sub.l	a0,d1				; from a page to the backdrop
	move.l	d1,d2
	endc
	if	POINTS
	move.l	F_BEHIND(a4),d0
	bsr	points_off
	move.l	F_FRONT(a4),d0
	bsr	points_off
	endc

; a0 row of the page   a1 last picture's cells   a4 this one's   d2 way to the
; backdrop, or 0   d0 cells to restore, the next one on top   d1 its number
	movem.l	a5-a6,-(sp)
	if	BLACK
	moveq	#0,d2
	endc
	if	FILLED				; the last picture was everywhere
	lea	data,a4
	add.l	F_CELLS(a6),a4
	else
	lea	data,a1
	move.l	a1,a5
	add.l	F_CELLS(a4),a1
	add.l	F_CELLS(a6),a5
	if	LIVE=0
	lea	CELL_BYTES(a5),a4
	endc
	endc
	move.w	#CELL_ROWS-1,d7
.cells	move.l	a0,a6
	moveq	#CELL_LONGS-1,d6
.cell
	if	LIVE				; what will be hidden is not known yet
	move.l	(a1)+,d0
	else
	move.l	(a4)+,d0
	not.l	d0
	if	FILLED=0
	and.l	(a1)+,d0
	endc
	endc
	beq.s	.done
	move.l	a6,a2
.run	bfffo	d0{0:32},d1			; the next cells in a row
	lsl.l	d1,d0
	lsl.w	#4,d1
	adda.w	d1,a2
	not.l	d0
	bfffo	d0{0:32},d1			; so many
	not.l	d0
	lsl.l	d1,d0
	subq.w	#1,d1
	move.w	d1,d5
	moveq	#4-1,d4
	move.l	a2,d3
.row	move.l	d3,a2
	if	BLACK=0
	lea	(a2,d2.l),a5
	endc
.copy	rept	4
	if	BLACK
	move.l	d2,(a2)+
	else
	move.l	(a5)+,(a2)+
	endc
	endr
	dbra	d5,.copy
	add.l	#LINE_BYTES,d3
	move.w	d1,d5
	dbra	d4,.row
	lea	-LINE_BYTES*3(a2),a2
	tst.l	d0
	bne.s	.run
.done	lea	32*16(a6),a6
	dbra	d6,.cell
	lea	LINE_BYTES*4(a0),a0
	dbra	d7,.cells
	movem.l	(sp)+,a5-a6
background_done
	if	SHADOWS
	bsr	draw_shadows
	endc
	if	POINTS
	move.l	F_BEHIND(a6),d0
	bra	points_on
	else
	rts
	endc

whole_page
	move.w	#(LINE_BYTES*HEIGHT)/32-1,d0
	if	BLACK
	moveq	#0,d1
	else
	lea	data,a1
	add.l	F_BACKDROP(a6),a1
	endc
.copy	rept	8
	if	BLACK
	move.l	d1,(a0)+
	else
	move.l	(a1)+,(a0)+
	endc
	endr
	dbra	d0,.copy
	bra.s	background_done

	if	SPARES
SPARE_ROWS	equ	4			; at a time: 2 ms
; The next shot's sky gets painted on three pages nobody sees while the program
; has to wait anyway, so that its first pictures need no whole page.
; A cut: change to them, as far as they are ready.  a6 = record.
spare_swap
	move.l	F_BACKDROP(a6),d0
	cmp.l	page_sky,d0
	beq.s	.same
	move.l	d0,page_sky
	move.w	page_set,d0			; the old ones: no record holds long
	lea	(page_frame,d0.w*4),a0
	rept	PAGES
	clr.l	(a0)+
	endr
	eori.w	#PAGES,page_set			; 0 <-> PAGES
	clr.w	spare_page
	clr.l	spare_at
	clr.l	spare_sky
	move.w	#2,spare_later			; the old ones are still to be seen
	bra.s	.page
.same	tst.w	spare_later
	beq.s	.page
	subq.w	#1,spare_later
.page	move.w	page,d0
	add.w	page_set,d0
	move.l	(page_base,d0.w*4),draw_base
	rts

; Some rows more, if there is anything to do.  Keeps a5.
spare_paint
	tst.w	spare_later
	bne	.none
	move.w	spare_page,d1
	cmpi.w	#PAGES,d1
	beq	.none
	moveq	#PAGES,d0
	sub.w	page_set,d0
	add.w	d0,d1
	lea	(page_frame,d1.w*4),a2
	move.l	spare_sky,d0
	bne.s	.known				; the model is ahead: at the end of a
	move.w	live_next,d0			; shot it has the next but one here
	mulu.w	#S_SIZE,d0
	lea	data+LV_SHOTS+S_PLATE,a0
	move.l	(a0,d0.l),d0
	move.l	d0,spare_sky
	move.l	d0,spare_record+F_BACKDROP
.known	add.l	#data,d0
	move.l	d0,a0
	move.l	(page_base,d1.w*4),a1
	move.l	spare_at,d1
	add.l	d1,a0
	add.l	d1,a1
	moveq	#LINE_BYTES*SPARE_ROWS/32/4-1,d0
.copy	rept	4*8
	move.l	(a0)+,(a1)+
	endr
	dbra	d0,.copy
	add.l	#LINE_BYTES*SPARE_ROWS,d1
	cmpi.l	#LINE_BYTES*HEIGHT,d1
	bne.s	.more
	move.l	#spare_record,(a2)		; all of it: nothing but sky
	moveq	#0,d1
	addq.w	#1,spare_page
.more	move.l	d1,spare_at
.none	rts
	endc

	if	POINTS
; Sorted by address, so that a word is enough for the way to the next one; if
; LIVE it is the way from the page's start, and there is no order.  LIVE and WIDE
; it is a long of bytes, and a point is two pixels.
; The backdrop shows again at the points of list d0.  Keeps d2 and a0.
points_off
	beq.s	.none
	lea	data,a1
	add.l	d0,a1
	move.w	(a1)+,d7
	move.l	a0,a2
	if	BLACK=0
	lea	(a0,d2.l),a3
	endc
	moveq	#0,d0
	bra.s	.next
.point
	if	LIVE&WIDE
	move.l	(a1)+,d0
	addq.l	#2,a1
	move.l	(a3,d0.l),(a2,d0.l)
	else
	move.w	(a1)+,d0
	addq.l	#2,a1
	if	LIVE
	move.w	(a3,d0.l*2),(a2,d0.l*2)
	else
	lea	(a2,d0.l*2),a2
	if	BLACK
	clr.w	(a2)
	else
	lea	(a3,d0.l*2),a3
	move.w	(a3),(a2)
	endc
	endc
	endc
.next	dbra	d7,.point
.none	rts

points_on
	tst.l	d0
	beq.s	.none
	lea	data,a1
	add.l	d0,a1
	move.w	(a1)+,d7
	move.l	draw_base,a2
	moveq	#0,d0
	bra.s	.next
.point
	if	LIVE&WIDE
	move.l	(a1)+,d0
	move.w	(a1),(a2,d0.l)
	move.w	(a1)+,2(a2,d0.l)
	else
	move.w	(a1)+,d0
	if	LIVE
	move.w	(a1)+,(a2,d0.l*2)
	else
	lea	(a2,d0.l*2),a2
	move.w	(a1)+,(a2)
	endc
	endc
.next	dbra	d7,.point
.none	rts

; Points in front, when the model is on the page
front_points
	move.w	drawn_step,d0
	bsr	frame_record
	move.l	F_FRONT(a6),d0
	bra.s	points_on
	endc

	if	SHADOWS
; First row, number of runs, then runs of longs from left to right and top to
; bottom: the distance from the last one's start (at first from that row), its
; longs-1, and how dark: an entry of PD_MASKS, which takes two shares of 1/2^n
; from the colours, masked per channel.
draw_shadows
	move.l	F_SHADOW(a6),d1
	beq.s	.none
	lea	data,a0
	add.l	d1,a0
	move.w	(a0)+,d0
	mulu.w	#LINE_BYTES,d0
	move.l	draw_base,a1
	add.l	d0,a1
	move.w	(a0)+,d7
	subq.w	#1,d7
.run	moveq	#0,d0
	move.w	(a0)+,d0
	lea	(a1,d0.l*4),a1
	move.l	a1,a2
	move.w	(a0)+,d1
	move.w	(a0)+,d0
	movem.l	(data+PD_MASKS,d0.w),d3-d6
.pair	move.l	(a2),d0
	move.l	d0,d2
	lsr.l	d3,d2
	and.l	d4,d2
	sub.l	d2,d0
	move.l	d0,d2
	lsr.l	d5,d2
	and.l	d6,d2
	sub.l	d2,d0
	move.l	d0,(a2)+
	dbra	d1,.pair
	dbra	d7,.run
.none	rts
	endc

	ifd	SOUND
	include	"sound.s"
	else
; No music
music_open
music_close
music_switch
music_start
music_fill_from
	rts
music_where
	moveq	#-1,d0
	rts
	endc

	bss
	cnop	0,4
page_frame	ds.l	PAGES*(1+SPARES)	; record of the picture on it, or 0
	if	SPARES
page_sky	ds.l	1			; the backdrop on the pages in use
page_set	ds.w	1			; these are 0 on or PAGES on
spare_page	ds.w	1			; of the others, the one being painted;
spare_later	ds.w	1			; not before so many pictures
		ds.w	1
spare_at	ds.l	1			; how far
spare_sky	ds.l	1			; with this backdrop, 0: not chosen yet
spare_record	ds.b	F_SIZE			; of a picture without anything
spare_empty	ds.b	CELL_BYTES+4
	endc
draw_levels	ds.l	1			; of the one being drawn
	if	SETS-1
draw_table	ds.l	1			; triangle_table of its meshes
dsp_set		ds.l	1			; the DSP's meshes
	endc
	text
