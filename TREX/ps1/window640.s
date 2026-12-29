; =============================================================================
; WINDOWED: the display shows only the part of the page that the model reaches
; (OPTIMIZATION.md, section 1.7).  For tests on a Falcon, not in the releases.
;
; All around the model is black, as the border is.  The Videl need not fetch
; that, and every word it does not fetch is bus time for the 68030.  So with the
; page's address the display window changes, in the vertical blank: VDB and VDE,
; HDB and HDE, the words shown of a line and the words skipped.  The sync and the
; blanking stay as they are.
;
; Here a column is one unit of HDB and HDE, a row two of VDB and VDE.  The window
; has to be as wide as what $ff8210 fetches.  HDB has to stay in the first half
; of the line and HDE in the second, and $ff820e has nine bits: the left edge is
; at most column 392, the right one at least 352, and so 136 columns the least.
;
; V: rows and columns (0), rows only (1), all as in the release (2).
; =============================================================================
	ifnd	WINDOW_MODE
WINDOW_MODE	equ	0			; at the start
	endc
WINDOW_MODES	equ	3
WINDOW_HDB	equ	$71			; of the whole page, as in video_open
WINDOW_HDE	equ	$122
WINDOW_VDB	equ	$4f
WINDOW_LEFT	equ	392
WINDOW_RIGHT	equ	352
WINDOW_COLUMNS	equ	136
WINDOW_ROWS	equ	8			; the least

; In ps1_dsp.asm: X:xbefore, the last three pictures, KEPT words each.  The last
; four of them are the outline of the picture's vertices: first and last column,
; first and last row, << 12.
DSP_KEPT	equ	BANDS+4
DSP_OUTLINE	equ	DSP_XUV+2*TRIANGLES+6+BANDS

; The DSP is through with a picture and waits for a command: get its outline.
window_read
	moveq	#6,d0				; READX
	bsr	dsp_send
	move.l	outline_at,d0
	bsr	dsp_send
	addi.l	#DSP_KEPT,d0
	cmpi.l	#DSP_OUTLINE+3*DSP_KEPT,d0
	blo.s	.next
	move.l	#DSP_OUTLINE,d0
.next	move.l	d0,outline_at
	moveq	#4,d0
	bsr	dsp_send
	lea	outline,a0
	moveq	#4-1,d1
.word	READABLE
	move.l	HOST_DATA(a5),(a0)+
	dbra	d1,.word
	rts

; Address and registers for the page just drawn; window_set puts them in force.
window
	movem.l	outline,d0-d3
	move.b	window_mode,d4
	beq.s	.follow
	moveq	#0,d0
	move.l	#(WIDTH-1)<<12,d1
	subq.b	#1,d4
	beq.s	.follow
	moveq	#0,d2
	move.l	#(HEIGHT-1)<<12,d3
.follow	moveq	#12,d4
	andi.l	#$ffffff,d0
	andi.l	#$ffffff,d1
	lsr.l	d4,d0
	lsr.l	d4,d1
	andi.w	#-8,d0
	addq.w	#8,d1
	andi.w	#-8,d1
	cmpi.w	#WINDOW_LEFT,d0
	bls.s	.left
	move.w	#WINDOW_LEFT,d0
.left	cmpi.w	#WINDOW_RIGHT,d1
	bhs.s	.right
	move.w	#WINDOW_RIGHT,d1
.right	cmpi.w	#WIDTH,d1
	bls.s	.inside
	move.w	#WIDTH,d1
.inside	move.w	d1,d5
	sub.w	#WINDOW_COLUMNS,d5
	cmp.w	d5,d0
	bls.s	.wide
	move.w	d5,d0
.wide
	andi.l	#$ffffff,d2
	andi.l	#$ffffff,d3
	lsr.l	d4,d2
	lsr.l	d4,d3
	addq.w	#1,d3
	cmpi.w	#HEIGHT,d3
	bls.s	.bottom
	move.w	#HEIGHT,d3
.bottom	move.w	d3,d5
	subq.w	#WINDOW_ROWS,d5
	bpl.s	.high
	moveq	#0,d5
	moveq	#WINDOW_ROWS,d3
.high	cmp.w	d5,d2
	bls.s	.top
	move.w	d5,d2
.top						; columns d0 to d1, rows d2 to d3
	move.l	d2,d4
	mulu.w	#LINE_BYTES,d4
	add.l	d0,d4
	add.l	d0,d4
	add.l	draw_base,d4
	move.l	d4,flip_base
	lea	flip_window,a0
	move.w	#WIDTH,d4
	add.w	d0,d4
	sub.w	d1,d4
	move.w	d4,(a0)+			; words to skip, words to show
	neg.w	d4
	add.w	#WIDTH,d4
	move.w	d4,(a0)+
	add.w	#WINDOW_HDB,d0
	move.w	d0,(a0)+
	sub.w	#WIDTH-WINDOW_HDE,d1
	move.w	d1,(a0)+
	add.w	d2,d2
	add.w	#WINDOW_VDB,d2
	move.w	d2,(a0)+
	add.w	d3,d3
	add.w	#WINDOW_VDB,d3
	move.w	d3,(a0)+
	rts

window_set					; uses d0, a0
	move.l	flip_base,d0
	bsr	video_base
	lea	flip_window,a0
	move.l	(a0)+,$ffff820e.w		; line offset, line width
	move.l	(a0)+,$ffff8288.w		; HDB, HDE
	move.l	(a0)+,$ffff82a8.w		; VDB, VDE
	rts

	data
outline_at	dc.l	DSP_OUTLINE
window_mode	dc.b	WINDOW_MODE
	even
	bss
outline		ds.l	4
flip_window	ds.l	3
	text
