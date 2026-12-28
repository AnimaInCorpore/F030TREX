; -----------------------------------------------------------------------------
; The Ridge Racer drive for ps1_demo.s (OPTIMIZATION.md section 1.5c): the player of
; tools/make_ridge_demo.py's pictures.  Each is a list of quads for the DSP,
; ridge_dsp.asm, which keeps those it has seen; PD_FRAME has per picture where its
; record lies:
;
;   long   a picture to show instead (offset in the data), 0 = none
;   long   n, then n new quads: word place, long offset in PD_POOL
;   long   n, then n matrices of 12 longs
;   long   n, then the n words of the list
; There is at least one of these: the DSP would take 0 for 65536.
; It plays the shows of tools/make_show_demo.py as well (LV_SHOW, section 1.5d).  These have
; no pictures to show instead: their first long is where the single pixels are, show.s.
; -----------------------------------------------------------------------------
	ifnd	FILM_FIRST
FILM_FIRST	equ	0			; tests may begin with a later picture
	endc
QUAD_WORDS	equ	17			; x y z of four corners, U << 8 | V of
						; each, texture

; Where each texture begins.  Texels are screen words, lit already.
make_triangle_table
	lea	data+PD_TABLE,a0
	lea	triangle_table,a1
	move.w	#TRIANGLES-1,d7
.next	ifnd	LV_SHOW				; here only the texels' addresses
	clr.l	(a1)+
	endc
	move.l	(a0)+,d0
	add.l	#data+PD_TEXELS,d0
	move.l	d0,(a1)+
	dbra	d7,.next
	rts

engine_start
	move.w	#(FILM_FIRST+SAMPLES-1)//SAMPLES,step
	move.w	#SAMPLES-1,sent
	clr.b	quit
	rts

engine_step
	move.w	step,d0
	addq.w	#1,d0
	cmpi.w	#SAMPLES,d0
	blo.s	.lap
	moveq	#0,d0
.lap	move.w	d0,step
	moveq	#0,d1				; each picture has its own time
	move.w	(data+PD_STEPS,d0.w*2),d1
	lsl.l	#STEP_SHIFT,d1
	add.l	d1,due
	tst.b	keys+1				; Esc
	beq.s	.stay
	st	quit
.stay	rts

; a6 = record of picture d0
frame_record
	move.l	(data+PD_FRAME,d0.w*4),a6
	add.l	#data,a6
	rts

; Lists build on what the pictures before brought, so when the player is late and leaves
; pictures out, the DSP gets their quads all the same, with a list of nothing.
send_frame
	move.w	sent,d0
	addq.w	#1,d0
	cmpi.w	#SAMPLES,d0
	blo.s	.lap
	moveq	#0,d0
.lap	move.w	d0,sent
	bsr	send_quads
	move.w	sent,d0
	cmp.w	step,d0
	beq	send_list			; this picture's
	lea	.nothing(pc),a6
	bsr	send_list
	bra.s	send_frame
.nothing
	dc.l	1,0,0,0,0,0,0,0,0,0,0,0,0,1
	dc.w	$c000

; The start of a FRAME: the new quads of picture d0
send_quads
	bsr	frame_record
	addq.l	#4,a6
	moveq	#3,d0				; FRAME
	bsr	dsp_send
	lea	HOST_DATA+2(a5),a1		; the lower 16 bits, which send a word
	move.l	(a6)+,d7
	move.l	d7,d0
	bsr	dsp_send
	bra.s	.new
.quad	SENDABLE2
	move.w	(a6)+,(a1)
	move.l	(a6)+,a0
	add.l	#data+PD_POOL,a0
	move.w	(a0)+,(a1)
	rept	QUAD_WORDS/2
	SENDABLE2
	move.w	(a0)+,(a1)
	move.w	(a0)+,(a1)
	endr
.new	dbra	d7,.quad
	rts

send_list
	move.l	(a6)+,d7
	move.l	d7,d0
	bsr	dsp_send
	bra.s	.matrices
.matrix	rept	6
	SENDABLE2
	move.l	(a6)+,HOST_DATA(a5)
	move.l	(a6)+,HOST_DATA(a5)
	endr
.matrices
	dbra	d7,.matrix

	move.l	(a6)+,d7
	move.l	d7,d0
	bsr	dsp_send
	lsr.w	#1,d7
	bcc.s	.list
	SENDABLE
	move.w	(a6)+,(a1)
	bra.s	.list
.two	SENDABLE2
	move.w	(a6)+,(a1)
	move.w	(a6)+,(a1)
.list	dbra	d7,.two
	rts

; Every picture is everywhere on the page; one that stands still gets copied.
clear_page
	ifnd	LV_SHOW
	move.w	drawn_step,d0
	bsr	frame_record
	move.l	(a6),d0
	beq.s	.drawn
	lea	data,a0
	add.l	d0,a0
	move.l	draw_base,a1
	move.w	#(LINE_BYTES*HEIGHT)/32-1,d0
.copy	rept	8
	move.l	(a0)+,(a1)+
	endr
	dbra	d0,.copy
.drawn
	endc
	rts

	ifd	LV_SHOW
	include	"show.s"
	else
; The shadows, once what lies behind them is drawn: DARKS has the address and the
; length of each run, A4 is behind the last one.  Half of each colour, rounded down.
darken
	lea	darks,a0
	move.l	#$7bef7bef,d2
	move.w	d2,d3
	bra.s	.next
.run	move.l	(a0)+,a2
	move.w	(a0)+,d1
	lsr.w	#1,d1
	bcc.s	.even
	move.w	(a2),d0
	lsr.w	#1,d0
	and.w	d3,d0
	move.w	d0,(a2)+
	bra.s	.even
.pair	move.l	(a2),d0
	lsr.l	#1,d0
	and.l	d2,d0
	move.l	d0,(a2)+
.even	dbra	d1,.pair
.next	cmpa.l	a4,a0
	blo.s	.run
	rts

	bss
	cnop	0,4
darks		ds.b	DARKS*6
sent		ds.w	1			; the DSP has the quads up to this picture's
	text
	endc
