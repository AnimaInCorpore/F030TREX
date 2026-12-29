; -----------------------------------------------------------------------------
; T-Rex PS1-faithful demo: DSP56001 geometry, depth sort, hidden surfaces,
; lighting and span generator
;
; Counterpart of ps1_demo.s.  It reproduces the arithmetic of the original
; TREX.EXE (Demo One, 1995): GTE transform and projection, NCLIP, three-light
; corner lighting, fog to black, AVSZ3 depth buckets.  The picture is 256x240
; instead of 640x240; rows are the original's, X keeps 12 fractional bits.
; With a model.inc of 640 columns (HIRES) it is the original's 640x240.
; OPTIMIZATION.md section 1.5 has the rules, the memory map and the results.
;
; The original paints from back to front and covers half of what it draws
; again.  This program goes through the same list from front to back and keeps
; one bit per pixel that is still free, so only what stays visible is lit,
; textured and sent.  The picture is the same, pixel for pixel.
;
; HIRES: a mask for all of 640 x 240 does not fit.  So it only covers the columns
; that the model can reach, this picture's or the last one's on the same page,
; and as many rows of them as there is room for.  If that is not all, the list
; is gone through again with a fresh mask; what does not reach below a slice
; leaves the list there.  Where a texel is at least two pixels wide, a large
; triangle's pixels go out in pairs.  Of a long run only the start and the steps
; go out.  And the DSP says what has to become black: the free pixels of a slice
; where the page's last picture may have drawn.
;
; The program owns the whole DSP: Dsp_ExecBoot loads P:$0-$1FF, everything
; else arrives through commands 1 and 2 (P:$200 up is the same RAM as Y).
;
; Films with cockpits (WINDOW): the host puts a picture's worth of the mask at
; Y:window, 1 = to be seen through the window, whenever another window is due.
; Every picture begins with that mask, so nothing of what the cockpit hides is
; ever drawn or sent.
;
; X:$3EA9-$3F40 is also P:$7EA9-$7F40, where TOS keeps the loader it needs for
; the next DSP program.  ps1_demo.s reads it out before the first pose and puts
; it back at the end.
;
; Commands (first host word), all words 24 bits wide:
;   0 PING                                   -> $505331
;   1 LOADX addr,count,words    2 LOADY addr,count,words
;   3 FRAME  12 matrix words, 9 light words, N_VERT*2 packed pose words
;   4 TARGET weight*8, first vertex, count, count*2 packed delta words
;   5 PICTURE      the span stream over SSI, then
;                                -> 60 words, first and last pixel << 12 that
;                                   was drawn in each band of eight rows
;                                   (HIRES: one word, the picture is complete)
;                                   (LIVE: per four rows a word for each 192
;                                   columns and one for the rest, a bit per eight
;                                   pixels if any of the 8 x 4 was drawn)
;                (the manta and the race have a FRAME of their own: manta_dsp.asm,
;                 ridge_dsp.asm)
;   6 READX addr,count           -> count words
;
; A packed XYZ triple is two words: x<<8 | y>>8 & $ff, z<<8 | y & $ff.
;
; Span stream, 16-bit units over SSI; the first one of a frame is padding.
; HIRES and films (SCENE) have their own, described in draw640.s and draw_film.s.
;   code | x      a span of the next row; code = (SHORT-n)*PIXEL for n =
;                 1..SHORT pixels, or C_LONG with n in a unit of its own; then one
;                 V<<8 | U per pixel
;   C_BANK | b    tint * SHADES + level of the spans from here on
;   C_ROW | y     the next span's row, where rows were skipped or a row has
;                 another span
;   C_TRI | 0     a new triangle: its number * 8, then y<<8 | b; or $FFFF for
;                 the number: end of the frame
; The codes are jump distances in ps1_demo.s's drawing loop.  Triangles come
; front to back and no pixel twice, but for those with see-through texels:
; they are clipped by what is in front of them, hide nothing, and have to be
; drawn after everything else, in reverse order.  FLUSH more units end a
; frame, so that the last real one has left the DMA FIFO.
; -----------------------------------------------------------------------------
	include	'ioequ.inc'
	include	'model.inc'		; SCENE, N_VERT, N_TRI, SCREEN_H, CENTRE_Y,
					; SCREEN_W; N_OBJ if it is a scene

WIDE		equ	SCREEN_W/512		; 1: columns do not fit a byte
BIG		equ	WIDE*SCENE		; 1: nor do rows, and there are no banks
HIRES		equ	WIDE-BIG		; 1: the T-Rex with 640 columns
STEPS		equ	HIRES+SCENE		; 1: long runs go out as start and steps
WINDOW		equ	@DEF(WINDOWS)		; 1: a film with cockpits, whose host says which
						; pixels are free at the start of a picture
SCHOOL		equ	@DEF(N_FISH)		; 1: the manta and its fish, manta_dsp.asm
	IF	SCHOOL
PICTURES	equ	N_FISH			; what the depth sort knows besides triangles
	ELSE
PICTURES	equ	0
	ENDIF
LIST		equ	@DEF(N_SLOT)		; 1: pictures are lists of quads, ridge_dsp.asm
MIX		equ	@DEF(SHOW)		; 1: some of which mix with what is behind them
PORT		equ	@DEF(PLACED)		; 1: and whose corners are places on the screen
MASKW		equ	$11f9-$800		; words of its mask, and one behind it
HIGH		equ	$4000			; X memory as program memory
	IF	SCENE
BANDS		equ	1			; the host knows what is covered
	ELSE
BANDS		equ	SCREEN_H/8
	ENDIF
	IF	SCENE				; the drawing loop: words of code per pixel,
PIXEL		equ	5-2*DIRECT		; and pixels in it
SHORT		equ	6+2*DIRECT
BLOCK		equ	7+3*DIRECT		; pixels at a time in steps, and the bytes
STEP_BYTES	equ	16-4*DIRECT		; of code for one
	ELSE
PIXEL		equ	10/(1+HIRES)		; bytes; HIRES: words
SHORT		equ	12-6*HIRES
	ENDIF
SHADES		equ	44			; light levels of a tint: 24.4 leave a texel as
						; it is, no view needs more than 41.01
LOOP		equ	SHORT*PIXEL
	IF	BIG
SCREEN_H0	equ	SCREEN_H		; rows the mask has room for
	ELSE
SCREEN_H0	equ	240
	ENDIF
FLUSH		equ	32
OVER		equ	18
	IF	SCENE==0
RING		equ	512		; transmit ring, and what stays in it
	ENDIF				; (a film's is in its model.inc)
MARGIN		equ	64+64*SCENE	; until the next look at it
HEADS		equ	2048		; depth buckets, more than the model is deep
COLS		equ	(SCREEN_W+23)/24	; words of 24 pixels in a row
PIECE		equ	28		; rows the quick way does at a time
ROOM		equ	PIECE*(SHORT+4)+8	; STEPS: most units of these
SOME		equ	11		; rows booked at a time if BOOK is not enough
BOOK		equ	356		; and most units it books at a time
	IF	HIRES
C_BANK		equ	LOOP+9
C_LONG		equ	LOOP+20
C_TRI		equ	LOOP+74
C_ROW		equ	LOOP+85
C_STEP		equ	LOOP+109
C_ODD		equ	LOOP+136		; less 6 for each pair after the first pixel
C_PAIR		equ	LOOP+164		; less 7 for each pair
C_HOLES		equ	LOOP+173
C_END		equ	LOOP+175
C_FILL		equ	LOOP+177
C_LONG2		equ	LOOP+206
PAIRS		equ	8			; pixels of the longest run sent pair by pair
	ELSE
	IF	SCENE
	IF	SMALL			; as draw_film.s is laid out
C_ROW		equ	LOOP+8
C_STEP		equ	C_ROW+18
C_END		equ	C_STEP+9
C_TRI		equ	C_END+2
C_LONG		equ	C_TRI+32
C_STEPS		equ	C_LONG+7
	ELSE
C_LONG		equ	LOOP+8
C_STEPS		equ	C_LONG+7
C_ROW		equ	C_STEPS+16+BLOCK*STEP_BYTES/2
C_STEP		equ	C_ROW+17
C_END		equ	C_STEP+9
C_TRI		equ	C_END+2
	ENDIF
	ELSE
C_BANK		equ	LOOP+18
C_ROW		equ	LOOP+32
C_TRI		equ	LOOP+48
C_LONG		equ	LOOP+52
	ENDIF
	ENDIF

	IF	HIRES				; words of the mask in a row
	DEFINE	NCOLS	'x:<kcols'
	DEFINE	LCOLS	'x:<kcols'
	ELSE
	DEFINE	NCOLS	'#COLS'
	DEFINE	LCOLS	'#>COLS'
	ENDIF

; ---- X memory ($0-$FF is on chip) -------------------------------------------
tabs		equ	$0040		; 48 masks: pixels from a column on; X for
					; the first word of a row, Y for the second
tabe		equ	$0070		; 49 masks: pixels before a column; Y for
					; the first word, X for the second
lse		equ	$00a2		; L, 2*PIECE: first column : fraction, then
					; the column after the last : -
lv		equ	$00da		; L, PIECE+1: columns : those still free
tv		equ	$00f8		; the vertex being transformed
xgrad		equ	$00ff		; 2^22/d - 1, d = 0..1024, d = 8*cross
xinv		equ	$0500		; 2^23/n, n = 0..255
	IF	SCENE
	IF	RING>512
xring		equ	$0800		; transmit ring, modulo: a boundary of its size
	ELSE
xring		equ	$0600
	ENDIF
	ELSE
xring		equ	$0600
	ENDIF
xnode		equ	xring+RING	; per triangle that is a survivor: address of
					; the next one's
xbands		equ	xnode+N_TRI+PICTURES	; BANDS * (xmin,xmax), pixels<<12
xuv		equ	xbands+2*BANDS	; U0<<16|U1<<8|U2, V0<<16|V1<<8|V2
	IF	SCENE
xproj		equ	xuv+2*N_TRI	; x<<12, y<<12, H/(2z), z; bit 23 = reject
	ELSE
xproj		equ	$2a7c		; the same
xfirst		equ	xuv+2*N_TRI	; HIRES: the next slice's first survivor
xpage		equ	xfirst+1	; this page's last picture, in xbefore
xrows		equ	xfirst+2	; rows the mask has room for
xend		equ	xfirst+3	; the row after the last slice
xword		equ	xfirst+4	; the mask's first word in the screen's rows
xspare		equ	xfirst+5	; pixels of its last word that are off screen
xbefore		equ	xfirst+6	; the last three pictures: their xbands, first
					; word << 12 | the one after the last, and
KEPT		equ	BANDS+4		; columns and rows of the model's outline
	ENDIF
					; -- between pictures: the morph's offsets
; ---- Y memory ($0-$FF is on chip) -------------------------------------------
	IF	HIRES
mask		equ	$800			; MASKW-1 words and one behind them
	ELSE
mask		equ	$07aa+LIST*$80		; COLS words per row, bit 23 = left pixel,
	ENDIF				; 1 = still free
heads		equ	$0800		; last survivor per bucket, before mask is
					; needed; modulo: a 2048-word boundary
	IF	HIRES
ytri		equ	$11fa
	ELSE
ytri		equ	mask+SCREEN_H0*COLS	; 3 words per triangle, see make_ps1_demo.py
	ENDIF
ynorm		equ	ytri+N_TRI*3	; 3 signed bytes in one word
window		equ	ynorm		; WINDOW: what the mask begins with (scenes
					; have no normals)

WAITTX	macro
	jclr	#m_tde,x:<<m_sr,*
	endm
GETW	macro	dst
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,dst
	endm

	org	x:$0
; L variables, X and Y halves under one name
xl		equ	0		; left edge, column : fraction
xr		equ	1		; right edge
start		equ	0		; quick: where the lower short edge starts
stl		equ	2		; steps per row: the long edge
str		equ	3		; the upper short one
slo		equ	4		; and the lower one
savx		equ	5
hdrc		equ	6		; 0 : code of 12 pixels, and column 0
	org	x:hdrc
		dc	0
; Constants
k12		dc	$000800
k16		dc	$000080
k8		dc	$008000
	IF	LIST
entry		dc	0		; the quad at hand, less what is done
matp		dc	0		; its matrix
uvp		dc	0		; its corners' U and V
kofx		dc	160
kq32		dc	32
kqmask		dc	$ffffc0
kbyt		dc	$ffff00
kfx		dc	1638-819*MIX	; .8 * 4096 / 2; MIX: X in 640ths of the picture
kfb		dc	3813		; first column with its middle at or right of an edge
kcy		dc	CENTRE_Y
	ELSE
kytri		dc	ytri
kxuv		dc	xuv
knormk		dc	@cvi(0.65*8388608.0)	; normals per vertex, / 4
knorm		dc	ynorm-7070		; - int(0.65*xproj)
kamb		dc	@cvi(0.0996094*8388608.0)	; .5 * 816/4096
kfogk		dc	@cvi(0.0581728*8388608.0)	; f*12493 = q*.0581728 - 3123
kfogc		dc	3123
kfogmax		dc	12493
ktintk		dc	@cvi(0.9635*8388608.0)
ktinta		dc	@cvi(0.498047*8388608.0)	; 1.25 * 3 * 544/4096
	ENDIF
kff00		dc	$00ff00
kbias		dc	$000080
	IF	SCENE
kotz		dc	341*512*DEPTH	; a film's own buckets, tools/make_scene_demo.py
	ELSE
kotz		dc	341*512
	ENDIF
	IF	LIST
k1k		dc	1024
	ELSE
kbank		dc	$00ff00-$8000*SCENE
	ENDIF
khdrn		dc	-PIXEL*32768
kv		dc	$ff0000
k24th		dc	349526		; 2^23/24, rounded up
kdiff		dc	tabe-tabs
	IF	SCENE
kloop		dc	LOOP*65536
ktabe24		dc	tabe+24
	ENDIF
; Constants of one command only, from the lists at P:over_frame and
; P:over_picture
over		ds	OVER
k500		equ	over
kround		equ	over+1
kmask		equ	over+2
k320		equ	over+3
k819		equ	over+4
kxbias		equ	over+5
k120		equ	over+6
k1024		equ	over+7
kqmin		equ	over+8
kbytes		equ	over+9
kqueue		equ	over
kring		equ	over+1
kroom		equ	over+2
kmargin		equ	over+3
knode		equ	over+4
kright		equ	over+5
kcolumn		equ	over+6
kn12		equ	over+7
kn24		equ	over+8
ktabs		equ	over+9
ktabe		equ	over+10
kcols		equ	over+11
kmap		equ	over+12
kxinv		equ	over+13
k240		equ	over+14
kthird		equ	over+15
kwide		equ	over+16		; widest quick triangle
kpiece		equ	over+17
yend		ds	1		; row after the last of the current loop
lastbank	ds	1
node		ds	1		; next survivor
tri		ds	1
ptri		ds	1
pt		ds	1		; the triangle's corners from top to bottom:
pm		ds	1		; their levels
pb		ds	1
mptr		ds	1		; mask word of the first or the next row
flags		ds	1		; F_... below
booked		ds	1		; ring units booked for the rows to come
	IF	STEPS
cx		equ	booked		; a run's first column
	ENDIF
xoff		ds	1		; screen column of table entry 0
cn		ds	1
sx		ds	1
runk		ds	1
runn		ds	1
	IF	HIRES
ktop		ds	1		; first row of the slice; k240: the one after it
prev		ds	1		; last triangle kept for the next slice
	ENDIF
xtop		equ	*

F_TWO		equ	0		; the triangle touches two words of a row
F_LIT		equ	1		; tall: shade has been here
F_LOWER		equ	2		; tall: in the lower half
F_LEFT		equ	3		; the middle corner is on the left
F_ODD		equ	4		; no upper half, or tall
F_TALL		equ	5		; more than PIECE rows
F_PAIR		equ	6		; HIRES: two pixels to a unit
F_STEP		equ	7		; STEPS: the steps of its long spans are out
F_HOLE		equ	20		; may hold see-through texels

	org	y:$7
rowy		ds	1
rows		ds	1
dudx		ds	1		; Q8.8 per pixel
dvdx		ds	1
dvdx8		ds	1		; the same << 8
savr5		ds	1
savr6		ds	1
suml		ds	1
sumg		ds	1
	org	y:$10
matrix		ds	12		; modulo 12: a 16-word boundary
	org	y:$10			; not needed any more once the spans start
inv1		ds	1		; 2^23/rows: upper, lower, long edge
inv2		ds	1
invt		ds	1
h1		ds	1		; rows of the halves
h2		ds	1
us		ds	1		; U and V of a row's first pixel
vs		ds	1
pnew		ds	1
pk		ds	1
chr1		ds	1		; tall: level, U and V of the next row
chr5		ds	1
chr6		ds	1
kr		ds	1		; TARGET weight
lights		ds	9		; light 1, light 2, light 0
efx		ds	1		; edge: X and level of its first corner,
efl		ds	1
etl		ds	1		; level of its second
rdiv		ds	1
fog		ds	1
ltb		ds	1
tint		ds	1
dy01		ds	1
dy02		ds	1
bmin		ds	1
bmax		ds	1
; Corner records: y, x<<12, level<<8, U<<8, V<<8
c0		ds	5
c1		ds	5
c2		ds	5
	org	y:$f7			; tall triangles
g1		ds	1		; rows left of the halves
g2		ds	1
passed		ds	1		; rows of this half without a visible pixel
	org	l:$fb
lta		ds	1		; the edges: long, short
ltb2		ds	1

	IF	LIST
	include	'ridge.asm'
	ENDIF

	org	p:$0
	jmp	<main
	org	p:$10			; SSI transmitter empty
	movep	x:(r7)+,x:<<m_tx
	nop
	movep	x:(r7)+,x:<<m_tx	; the same after an underrun
	nop

	org	p:$40
; =============================================================================
; Commands.  This part has to sit below P:$200, the reach of Dsp_ExecBoot;
; the loops that count sit there too, because it is on chip.
; =============================================================================
main
	movep	#0,x:<<m_bcr		; Falcon's DSP RAM needs no wait states
	movep	#1,x:<<m_pbc		; host interface
	movep	#0,x:<<m_crb
	movep	#$4000,x:<<m_cra	; 16-bit words
	movep	#$0140,x:<<m_pcc	; PC6/SCK and PC8/STD to the SSI
	movep	#$0020,x:<<m_pcddr	; PC5 is the frame line, driven by hand
	movep	#$1a00,x:<<m_crb	; transmit, network mode, synchronous
	movep	#$0020,x:<<m_pcd	; raise the frame line
	movep	#$3000,x:<<m_ipr	; its interrupt at level 2
	andi	#$fc,mr
main_loop
	GETW	n0
	move	#>commands,r0
	nop
	jmp	(r0+n0)
commands
	jmp	<cmd_ping
	jmp	<cmd_loadx
	jmp	<cmd_loady
	jmp	<cmd_frame
	jmp	<cmd_target
	jmp	<cmd_picture
	jmp	<cmd_readx
	IF	PORT
	jmp	>gte_matrix		; 7, two words each
	jmp	>gte_screen
	jmp	>gte_rtpt
	jmp	>gte_rtps
	jmp	>gte_rest
	jmp	>gte_fog
	jmp	>gte_lights		; 19
	jmp	>gte_colours
	jmp	>gte_ncs
	jmp	>gte_nct
	jmp	>gte_nccs
	jmp	>gte_ncct
	jmp	>gte_ncds
	jmp	>gte_ncds0
	jmp	>gte_sound		; 35
	ENDIF

cmd_ping
	jclr	#m_htde,x:<<m_hsr,*
	movep	#$505331,x:<<m_htx
	jmp	<main_loop

range					; address and count from the host
	GETW	r0
	GETW	x0
	rts

cmd_loady
	jsr	<range
	do	x0,main_loop_y
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,y:(r0)+
main_loop_y
	jmp	<main_loop

; =============================================================================
; FRAME: matrix, light vectors, and the gait pose, transformed as it comes in
; =============================================================================
; Each vertex gets the offset that TARGET has left in its record.
; The GTE's arithmetic: MAC >> 12 floored, H/z rounded to 1/65536, floored
; again to whole rows.  Rejected as there: z <= H/2 or > 65535, screen
; coordinates outside +-1024.
cmd_frame
	IF	LIST
	RIDGE_FRAME
	ELSE
	move	#>over_frame,r0
	IF	SCHOOL
	jmp	>school_frame
	; X0 vertices from X:(R0) on, all << 8, by Y:matrix to X:(R1) - 3 on
vertices
	move	#matrix,r4
	move	#11,m4
	move	#1,n0
	move	#7,n1
	do	x0,vertex_end
	ELSE
	jsr	<overlay
	move	#matrix,r4
	IF	SCENE			; per object: matrix, vertices, poses
	move	#>xproj+3,r1
	move	#>tv,r0
	move	#11,m4
	move	#>-2,n0
	move	#7,n1
	do	#N_OBJ,object_end
	IF	LIVE			; first its vertices; bit 23: it is out of
	GETW	x0			; sight, nothing else follows
	jset	#23,x0,object_hidden
	ENDIF
	do	#12,frame_matrix
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,y:(r4)+
frame_matrix
	IF	LIVE==0
	GETW	x0
	ENDIF
	do	x0,vertex_end
	ELSE
	do	#12,frame_matrix
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,y:(r4)+
frame_matrix
	move	#lights,r4
	do	#9,frame_lights
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,y:(r4)+
frame_lights
	move	#>xproj,r1
	move	#>tv,r0
	move	#matrix,r4
	move	#11,m4
	move	#>-2,n0
	ENDIF
	IF	SCENE
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x0		; x<<8 | y>>8 & $ff
	tfr	x0,a	x:<kbytes,y0
	and	y0,a	x:<k8,y1
	mpy	x0,y1,b	x:<k16,y1	; B0 = high byte of y, << 16
	move	a1,x:(r0)+
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x0		; z<<8 | y & $ff
	tfr	x0,a
	and	y0,a
	mac	x0,y1,b	a1,x0
	mac	-x0,y1,b
	move	b0,x:(r0)+		; y<<8
	ELSE
	move	#4,n1
	do	#N_VERT,vertex_end
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x0		; x<<8 | y>>8 & $ff
	tfr	x0,a	x:<kbytes,y0
	and	y0,a	x:<k8,y1
	mpy	x0,y1,b	x:(r1)+,x1	; B0 = high byte of y, << 16
	add	x1,a	x:<k16,y1
	move	a1,x:(r0)+
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x0		; z<<8 | y & $ff
	tfr	x0,a	x:(r1)+,x1
	and	y0,a
	mac	x0,y1,b	a1,x0
	mac	-x0,y1,b
	move	b0,b			; y<<8
	add	x1,b	x:(r1)+,x1
	add	x1,a	b1,x:(r0)+
	ENDIF
	move	a1,x:(r0)+n0
	ENDIF
	move	x:(r0)+,x0	y:(r4)+,a
	move			y:(r4)+,y0
	mac	x0,y0,a	x:(r0)+,x1	y:(r4)+,y0
	mac	x1,y0,a	x:(r0)-,x1	y:(r4)+,y0
	mac	x1,y0,a			y:(r4)+,b
	move				y:(r4)+,y0
	mac	x1,y0,b	x:(r0)+,x1	y:(r4)+,y0
	mac	x0,y0,b	a,x:(r1)	y:(r4)+,y0
	mac	x1,y0,b			y:(r4)+,a
	move				y:(r4)+,y0
	mac	x0,y0,a	x:(r1)-,x0	y:(r4)+,y0
	mac	x1,y0,a	x:(r0)+n0,x1	y:(r4)+,y0
	mac	x1,y0,a	b,x1
	; A1 = y, X1 = x, X0 = z.  Screen X is formed on the original's 640
	; grid and then scaled by 1638/4096: every cross product keeps its sign.
	move	a1,y1
	move	x:<k500,a
	cmp	x0,a	x:<kround,y0
	jge	<vertex_reject
	andi	#$fe,ccr
	rep	#24
	div	x0,a
	move	a0,a
	add	y0,a	x:<kmask,x0
	and	x0,a	x:<kqmin,x0
	cmp	x0,a	a1,x0
	jlt	<vertex_reject
	mpy	x0,y1,a	x:<k320,y1
	mpy	x0,x1,b	x:<k1024,y0
	asl	b
	IF	SCHOOL			; its limits count from the picture's middle
	cmpm	y0,b
	jge	<vertex_reject
	add	y1,b	x:<k120,y1
	asl	a	b1,x1
	cmpm	y0,a	x:<k819,y0
	jge	<vertex_reject
	add	y1,a	x:<k12,y1
	ELSE
	add	y1,b	x:<k120,y1
	cmpm	y0,b
	jge	<vertex_reject
	asl	a	b1,x1
	IF	SCENE
	rnd	a			; to the nearest row, not down
	ENDIF
	add	y1,a	x:<k12,y1
	cmpm	y0,a	x:<k819,y0
	jge	<vertex_reject
	ENDIF
	mpy	x1,y0,b	a1,x1
	mpy	x1,y1,a	x:<kxbias,y0
	move	b0,b
	add	y0,b	x0,x:(r1)-
	move	a0,x:(r1)-
vertex_last
	move	b1,x:(r1)+n1
vertex_end
	IF	SCENE-SCHOOL
	IF	LIVE
	jmp	<object_next
object_hidden				; reject all its vertices
	move	#$80,x1
	move	(r1)-
	move	#4,n1
	rep	x0			; its lower 16 bits
	move	x1,x:(r1)+n1
	move	#7,n1
	move	(r1)+
object_next
	ENDIF
	nop
object_end
	ENDIF
	move	#-1,m4
	IF	SCHOOL
	rts
	ELSE
	jmp	<main_loop
	ENDIF
vertex_reject
	move	#$80,x0
	move	x0,x:(r1)-
	IF	HIRES			; it must not count for the outline
	move	#$07,x0			; row 112
	move	x0,x:(r1)-
	move	#$14,b			; column 320
	ELSE
	move	(r1)-
	ENDIF
	jmp	<vertex_last
	ENDIF				; LIST

; =============================================================================
; PICTURE
; =============================================================================
cmd_picture
	move	#>over_picture,r0
	jsr	<overlay
	IF	LIST
	RIDGE_PICTURE
	ELSE

	; The nearest vertex bounds the buckets: a front face is no nearer, and
	; the model is less than HEADS buckets deep.
	IF	SCHOOL
	jsr	>school_near
	ELSE
	move	#>xproj+3,r0
	move	#4,n0
	move	#>$7fffff,a
	move	x:(r0)+n0,x0
	do	#N_VERT/2,near_end
	cmp	x0,a	x:(r0)+n0,x1
	tgt	x0,a
	cmp	x1,a	x:(r0)+n0,x0
	tgt	x1,a
near_end
	move	#>500,x0
	cmp	x0,a	x:<kotz,y0
	tlt	x0,a
	tfr	a,b
	asl	a
	add	b,a
	move	a1,x0
	mpy	x0,y0,a	#>HEADS-1,x0
	and	x0,a	#>heads,x0
	or	x0,a
	move	a1,y:<pk		; where the buckets begin
	ENDIF

	; ---- Front faces in TMD order, each behind the others of its bucket.
	; heads has a bucket's last one, whose link leads to its first.  The
	; original draws the farthest bucket first and within a bucket the
	; triangle added last, so nearest and first added is in front.
	move	#>heads,r4
	move	#>HEADS-1,m4
	clr	a
	rep	#HEADS
	move	a,y:(r4)+
	IF	SCHOOL
	jsr	>school_link
	ENDIF
	move	#>ytri,r6
	move	#>xnode-1,r5
	move	y:(r6)+,r0
	do	#N_TRI,cull_end
	move	y:(r6)+,r1
	move	y:(r6)+,r2
	move	x:(r0)+,x0
	move	x:(r1)+,a
	sub	x0,a	x:(r2)+,b
	sub	x0,b	x:(r0)+,x1	a,y0
	move		x:(r1)+,a	b,y1
	sub	x1,a	x:(r2)+,b
	sub	x1,b	a,x0
	move	b,x1
	mpy	x1,y0,a	(r5)+
	mac	-x0,y1,a
	jle	<cull_next
	move	x:(r0)+,a
	move	x:(r1)+,x0
	or	x0,a	x:(r2)+,x1
	or	x1,a	x:(r0),b
	jmi	<cull_next
	move	x:(r1),x0
	add	x0,b	x:(r2),x1
	add	x1,b	x:<kotz,y0
	move	b1,x0
	mpy	x0,y0,a	#>HEADS-1,x0
	and	x0,a	#>heads,x0
	or	x0,a
	move	a1,r4
	nop
	move	y:(r4),a
	tst	a	a1,r0
	jeq	<cull_first
	move	x:(r0),x0
	move	r5,x:(r0)
	move	x0,x:(r5)
cull_link
	move	r5,y:(r4)
cull_next
	move	y:(r6)+,r0
cull_end
	jmp	<cull_done
cull_first
	move	r5,x:(r5)
	jmp	<cull_link
cull_done
	; One chain out of all: node -> nearest first ... -> 0
	move	#node,r0
	move	y:<pk,r4
	do	#HEADS,link_end
	move	y:(r4)+,a
	tst	a	a1,r5
	jeq	<link_next
	move	x:(r5),x0
	move	x0,x:(r0)
	move	r5,r0
link_next
	nop
link_end
	clr	a
	move	a,x:(r0)
	move	#-1,m4
	jmp	<build
	ENDIF				; LIST

; -----------------------------------------------------------------------------
; Transmit ring.  The SSI interrupt sends one unit whenever the transmitter is
; free, so the wire runs while triangles are being set up.  A fast interrupt
; cannot test for the end: the sender is switched off whenever fewer than
; MARGIN units are left, more than any stretch without output can use up.
; R3 writes, R7 reads (both modulo RING); nothing else touches R7.
; -----------------------------------------------------------------------------

; Wait until X1 units are free (up to RING-24-MARGIN).  Changes a, x0.
ring_wait
	move	r3,a
	move	r7,x0
	sub	x0,a	x:<kring,x0
	IF	SCENE
	and	x0,a	#>MARGIN,x0
	ELSE
	and	x0,a	x:<kmargin,x0
	ENDIF
	move	a1,a
	cmp	x0,a
	jlt	<ring_low
	bset	#14,x:<<m_crb
ring_free
	add	x1,a	x:<kroom,x0
	cmp	x0,a
	jgt	<ring_wait
	rts
ring_low
	bclr	#14,x:<<m_crb
	jmp	<ring_free

; ---- The picture's triangles, nearest first ---------------------------------
; The quick way is for triangles up to 24 pixels wide that lie inside the
; picture.  It leaves as soon as it is clear that nothing is to be seen: first
; if no pixel of the triangle's extent is free, then, with all edges known, if
; none of its own is.  Only then come lighting and spans.
; -----------------------------------------------------------------------------
tri_low
	bclr	#14,x:<<m_crb
	jmp	<tri_go
nothing
	jset	#F_TALL,x:<flags,tall_more
tri_next
	IF	LIST
	jsset	#F_SAVED,x:<flags,ridge_restore
	ENDIF
	move	r3,a			; the sender: on while MARGIN units or
	move	r7,x0			; more are in the ring
	sub	x0,a	x:<kqueue,x0
	and	x0,a	x:<node,b
	jeq	<tri_low
	bset	#14,x:<<m_crb
tri_go
	IF	LIST
	RIDGE_NEXT
	ELSE
	tst	b	b1,r1
	jeq	<build_done
	IF	SCHOOL
	move	#>xnode+N_TRI,x0
	cmp	x0,b	x:(r1),x0
	jge	>picture
	ENDIF
	tfr	b,a	x:(r1),x0
	asl	a	x0,x:<node
	add	b,a	x:<knode,x0
	add	x0,a
	move	a1,r6
	clr	a	a1,x:<ptri
	move	a,x:<flags
	move	y:(r6)+,r0
	move	y:(r6)+,r2
	move	y:(r6),b
	tst	b	b1,r4
	jmi	<tri_hole
	ENDIF				; LIST

	; X of the corners with its extent; leave what covers no column.
tri_extent
	move	x:(r0)+,a
	move	x:(r2)+,y0
	tfr	a,b	a1,y:<c0+1
	cmp	y0,a	y0,y:<c1+1
	tgt	y0,a
	cmp	y0,b	x:(r4)+,x1
	tlt	y0,b
	cmp	x1,a	x1,y:<c2+1
	tgt	x1,a
	cmp	x1,b	x:<kright,y1
	tlt	x1,b
	tst	b	a1,y0
	jmi	<tri_next		; left of the picture
	cmp	y1,a	a1,y:<bmin
	jge	<tri_next		; right of it
	move	b1,y:<bmax
	eor	y0,b	x:<kcolumn,y0
	and	y0,b	x:<k12,y1
	jeq	<tri_next		; between two pixel columns

	; Rows, and the corners in their order.  A front face has a positive
	; cross product, so the parity of the order says on which side the
	; middle corner lies.
	move	x:(r0),x0
	mpy	x0,y1,a	x:(r2),x0
	mpy	x0,y1,b	x:(r4),x0
	move	a1,y:<c0
	move	b1,x1
	mpy	x0,y1,b	a1,a
	move	x1,y:<c1
	move	b1,x0
	move	b1,y:<c2
	cmp	x1,a	#c0,r4
	move	#c1,r5
	move	#c2,r6
	jgt	<sort_10
	tfr	x1,b
	cmp	x0,b
	jle	<sorted			; 0 1 2
	cmp	x0,a	#c1,r6
	jgt	<sort_201
	move	#c2,r5			; 0 2 1
	jmp	<sorted_left
sort_201
	move	#c2,r4			; 2 0 1
	move	#c0,r5
	jmp	<sorted
sort_10
	cmp	x0,a	#c1,r4
	jgt	<sort_x0
	move	#c0,r5			; 1 0 2
	jmp	<sorted_left
sort_x0
	tfr	x1,b	#c0,r6
	cmp	x0,b	#c2,r5
	jle	<sorted			; 1 2 0
	move	#c2,r4			; 2 1 0
	move	#c1,r5
sorted_left
	bset	#F_LEFT,x:<flags
sorted
	move	y:(r6)+,b		; row after the last
	move	y:(r4)+,a		; first row
	cmp	b,a	x:<k240,x1
	jge	<tri_next
	IF	HIRES
	cmp	x1,b	a1,y:<rowy
	jgt	<tri_below
	move	x:<ktop,x0
	cmp	x0,a	a1,x0
	jlt	<tri_above
	ELSE
	tst	a	a1,y:<rowy
	jmi	<tri_above
	cmp	x1,b	a1,x0
	jgt	<tri_below
	ENDIF
	sub	x0,b	y:<bmin,x1
	move	b1,y:<rows
	IF	BIG+PORT
	move	#>255,x0		; as many as xinv knows
	cmp	x0,b
	jgt	<large
	ENDIF
	move	y:<bmax,a
	sub	x1,a	x:<flags,y0
	or	y0,a	x:<kwide,y0	; F_HOLE makes any triangle too wide
	cmp	y0,a	x:<kmargin,y0
	jgt	<large

	; Its place: the word of 24 columns it begins in, and whether it goes
	; on in the next.  1/64 of a pixel covers the edges' rounding.
	tfr	x1,a
	sub	y0,a
	jmi	<large
	move	a1,y0
	mpy	y0,y1,a	x:<k24th,y0
	move	a1,x1			; X1 = first column
	mpy	x1,y0,a	x:<kn12,y0
	move	a1,x0			; X0 = the word it is in
	mpy	x0,y0,b	x:<kmargin,y0
	move	y:<bmax,a
	add	y0,a	b0,b		; B = that word's first column
	move	a1,y0
	mpy	y0,y1,a	x:<kn24,y0
	sub	b,a	x:<ktabs,y1
	cmp	y0,a
	jge	<tri_two

	; Is any pixel of its extent free?
	sub	y1,b	x:<ktabe,y0
	add	y0,a	b1,x:<xoff
	move	a1,r1			; mask entry after the last column
	tfr	x1,a	y:<rowy,x1
	sub	b,a	x:<kcols,y0
	move	a1,r0			; mask entry of the first
	mpy	x1,y0,a	x:<kmap,y1
	asr	a
	move	a0,a
	add	x0,a	NCOLS,n2
	add	y1,a	y:(r1),y0
	move	a1,r2
	move	a1,x:<mptr
	clr	a	y:(r2)+n2,x0
	do	y:<rows,tri_box
	or	x0,a	y:(r2)+n2,x0
tri_box
	move	x:(r0),x1
	and	x1,a
	and	y0,a
	jeq	<tri_next

	; Rows of the halves and their inverses
edges
	move	y:(r5)+,a
	move	y:<rowy,x0
	sub	x0,a	x:<kxinv,r0
	move	y:<rows,b
	jeq	<edges_flat
edges_rows
	move	x:<kpiece,y1
	cmp	y1,b	a1,n0
	jgt	<edges_tall
edges_halves
	sub	a,b	a1,y:<h1	; upper half
	move	b1,y:<h2		; lower half
	move	x:(r0+n0),y0
	move	b1,n0
	move	y0,y:<inv1
	move	x:(r0+n0),x1
	move	y:<rows,n0
	move	x1,y:<inv2
	move	x:(r0+n0),x1
	move	x1,y:<invt
	; X steps per row, each truncated to 12 bits of fraction
	move	y:(r4),x1
	move	y:(r5),a
	sub	x1,a	y:(r6),b
	sub	x1,b	a1,x0		; X0 = middle - top
	move	b1,x1			; X1 = bottom - top
	sub	a,b
	move	b1,y1			; Y1 = bottom - middle
	mpy	x0,y0,a	x:<k12,x0
	move	a1,y0
	mpy	y0,x0,a	y:<invt,y0
	move	a10,l:<str
	mpy	x1,y0,a
	move	a1,y0
	mpy	y0,x0,a	y:<inv2,y0
	move	a10,l:<stl
	mpy	y1,y0,a
	move	a1,y0
	mpy	y0,x0,a	y:(r5)+,y0
	move	a10,l:<slo
	mpy	y0,x0,b	x:<xoff,x1	; B = where the lower short edge starts
	sub	x1,b	y:(r4)+,y0
	mpy	y0,x0,a	(r6)+		; A = where the other two do
	sub	x1,a	r4,x:<pt
	move	r5,x:<pm
	move	r6,x:<pb
	move	x:<kdiff,x0		; right edges use the other masks
	move	#2,n0
	jclr	#F_LEFT,x:<flags,edges_right
	move	b10,l:<start
	tfr	a,b	#lse+1,r0	; the long edge is the right one
	add	x0,a	#lse,r2
	jmp	<edges_go
edges_right
	add	x0,b	#lse,r0
	move	b10,l:<start
	tfr	a,b	#lse+1,r2
	add	x0,b
edges_go
	move	n0,n2
	move	l:<stl,x
	move	l:<str,y
	jset	#F_ODD,x:<flags,edges_odd
	do	y:<h1,edges_lower
	add	x,a	a10,l:(r0)+n0
	add	y,b	b10,l:(r2)+n2
edges_lower
	move	y:<h2,b
	tst	b	l:<slo,y
	jeq	<cover
	move	l:<start,b
	do	y:<h2,cover
	add	x,a	a10,l:(r0)+n0
	add	y,b	b10,l:(r2)+n2

	; S = columns of the row, F = columns still free; keep S and S&F and
	; take them from the free ones.
cover
	move	x:<mptr,r2
	move	#lse,r0
	move	#lv,r6
	move	NCOLS,n2
	move	x:(r0)+,r1
	move	x:(r0)+,r5
	do	y:<rows,cover_end
	move	x:(r1),a	y:(r5),y0
	and	y0,a	y:(r2),x1
	and	x1,a	a1,x:(r6)
	tfr	x1,b	a1,y:(r6)+
	sub	a,b	x:(r0)+,r1
	move	x:(r0)+,r5
	move	b1,y:(r2)+n2
cover_end
	jset	#F_TWO,x:<flags,cover_two
	; Is there anything to see?
cover_look
	move	#lv,r4
	move	r6,y:(r6)		; stops the search
	move	r6,x0
look
	move	y:(r4)+,a
	tst	a
	jeq	<look
	move	r4,b
	cmp	x0,b
	jgt	<nothing
	jset	#F_TALL,x:<flags,tall_visible

	; Light and texture, then room for its rows: their pixels and at most
	; four units more in each
	jsr	<shade
	jsr	<chain_upper
	IF	SCENE
	move	y:<rows,x0
	move	#>SHORT/2+2,y0
	mpy	x0,y0,a	#>8,x0
	move	a0,a
	add	x0,a
	move	a1,x1
	ELSE
	IF	HIRES
	move	#>ROOM,x1
	ELSE
	move	y:<bmax,a
	move	y:<bmin,x1
	sub	x1,a	#>6*4096,x1
	add	x1,a	y:<rows,y0
	move	a1,x0
	mpy	x0,y0,a	#>1024,y0
	move	a0,x0
	mpy	x0,y0,a	#>8,x0
	add	x0,a	#>BOOK,x0
	cmp	x0,a	a1,x1
	jgt	<rows_many
	ENDIF
	ENDIF
	jsr	<ring_wait
	move	#lv,r0
	move	#lse,r2
	move	#2,n2
	move	y:<h1,b
	tst	b	y:<rowy,a
	jeq	<rows_lower
	add	b,a
	move	a1,x:<yend
	jsr	<rows_out
rows_lower
	move	y:<h2,b
	tst	b
	jeq	<tri_next
	jsr	<chain_lower
	move	y:<rowy,a
	move	y:<rows,x0
	add	x0,a	y:<h2,b
	move	a1,x:<yend
	jsr	<rows_out
	jmp	<tri_next

; Where a run X:runk pixels after the edge starts in the texture, X1 = the edge's
; fraction / 2: R4 = U, B1 = X0 = V
PARTUV	macro
	move	r5,a
	move	y:<dudx,y0
	mac	-x1,y0,a	x:<runk,x0
	mpy	x0,y0,b
	asr	b	y:<dvdx,y0
	move	b0,b
	add	b,a
	move	r6,b
	mac	-x1,y0,b	a1,r4
	mpy	x0,y0,a
	asr	a	x:<k16,y0
	move	a0,a
	add	a,b
	move	b1,x0
	endm

; Start of a run of Y1 pixels in steps: A0 = its header if it were a short one.
; Changes a, b, x0, y0; keeps x1.
LONGHEAD	macro
	IF	SCENE
	jsr	<long_head
	ELSE
	move	x:<khdrn,x0
	mac	-x0,y1,a	#>(C_LONG-LOOP)<<16,x0
	move	a0,a
	add	x0,a	#>$100,x0
	mpy	-x0,y1,b	a1,x:(r3)+
	move	b0,x:(r3)+		; -2 * pixels
	ENDIF
	endm

; The spans of B1 rows up to row X:yend; R0 and R2 at their columns and edges,
; R1, R5 and R6 one step behind with level, U and V.
rows_out
	do	b1,rows_end
	move	l:(r0)+,x		; X1 = columns, X0 = those to be seen
	tfr	x0,a	(r5)+n5
	tst	a	(r6)+n6
	jeq	<row_skip
	IF	SCENE
	cmp	x1,a
	jne	<row_part
	move	l:(r2)+,x		; X1 = first column, X0 = fraction
	jsset	#23,x:<lastbank,newrow
	ELSE
	cmp	x1,a	x:<kbank,y1
	jne	<row_part
	move	r1,a
	and	y1,a	x:<lastbank,y1
	cmp	y1,a	l:(r2)+,x	; X1 = first column, X0 = fraction
	jsne	<newbank
	ENDIF
	tfr	x0,b	x:(r2)+,a
	sub	x1,a	x:<kdiff,y0
	sub	y0,a	x:<k16,y0
	lsr	b	a1,y1		; Y1 = pixels
	move	l:<hdrc,a
	mac	x1,y0,a	x:<khdrn,x0
	mac	x0,y1,a	b1,x1		; X1 = fraction / 2
	jmi	<row_long
	move	a0,x:(r3)+
row_uv
	move	r5,a
	move	y:<dudx,y0
	mac	-x1,y0,a	y:<dvdx,y0
	move	r6,b
	mac	-x1,y0,b	a1,r4
	move	x:<k16,y0
	move	b1,x0
	mpy	x0,y0,b	x:<kv,y0
	move	b0,b			; V<<16
	move	y:<dvdx8,x0
	do	y1,row_next
	tfr	b,a	r4,x1
	and	y0,a	(r4)+n4
	or	x1,a
	add	x0,b	a1,x:(r3)+
row_next
	move	(r1)+n1
rows_end
	rts
row_skip
	bset	#23,x:<lastbank		; the next span needs its row
	move	(r2)+n2
	jmp	<row_next
	IF	STEPS
row_long				; in steps
	jsclr	#F_STEP,x:<flags,steps_out
	LONGHEAD
	move	r5,a
	move	y:<dudx,y0
	mac	-x1,y0,a	y:<dvdx,y0
	move	r6,b
	mac	-x1,y0,b	a1,r4
	jsr	<long_uv
	jmp	<row_next
	ELSE
row_long				; 13 to 24 pixels
	mac	-x0,y1,a	#>(C_LONG-LOOP)<<16,x0
	move	a0,a
	add	x0,a	x:<k16,x0
	mpy	x0,y1,b	a1,x:(r3)+
	move	b0,x:(r3)+
	jmp	<row_uv
	ENDIF

; A row that is partly covered: A1 = the columns to be seen.  They are turned
; until bit 23 is the row's first one; a row in two words goes on at the left.
row_part
	move	a1,a0
	move	l:(r2)+,x		; X1 = first column, X0 = fraction
	move	(r2)+
	tfr	x1,b	#>tabs+23,y0
	sub	y0,b	x:<kn24,y1
	jgt	<part_turn
	add	y1,b
part_turn
	asr	a	#0,r4
	rep	b1
	asl	a
	move	a1,a
	tst	a
	jmi	<part_first
part_skip
	lsl	a	(r4)+		; hidden pixels
	jpl	<part_skip
part_first
	move	r4,x:<runk
part_length
	lsl	a	(r4)+		; visible ones
	jmi	<part_length
	move	x,l:<xr
	move	a1,y:<pnew		; and what follows them
	move	r4,y:<pk
	IF	SCENE
	jsset	#23,x:<lastbank,newrow
	ELSE
	move	r1,a
	move	x:<kbank,y1
	and	y1,a	x:<lastbank,y1
	cmp	y1,a
	jsne	<newbank
	ENDIF
	tfr	x0,b	x:<runk,y0
	lsr	b	x1,a
	add	y0,a	b1,x:<sx
	move	a1,x1			; first column of the run
	move	r4,b
	sub	y0,b	x:<k16,y0
	move	l:<hdrc,a
	mac	x1,y0,a	b1,y1		; Y1 = its pixels
	move	x:<khdrn,x0
	mac	x0,y1,a	x:<sx,x1	; X1 = fraction / 2
	jmi	<part_long
	move	a0,x:(r3)+
	IF	STEPS
	jsr	<part_uv
	ELSE
part_uv
	PARTUV
	ENDIF
	mpy	x0,y0,b	x:<kv,y0
	move	b0,b
	move	y:<dvdx8,x0
	do	y1,part_end
	tfr	b,a	r4,x1
	and	y0,a	(r4)+n4
	or	x1,a
	add	x0,b	a1,x:(r3)+
part_end
	move	y:<pnew,a
	tst	a
	jeq	<row_next
	bset	#23,x:<lastbank		; the same row once more
	IF	SCENE
	move	y:<rows,x0		; and the rows to come
	move	#>SHORT/2+2,y0
	mpy	x0,y0,a	#>20,x0
	move	a0,a
	add	x0,a
	move	a1,x1
	ELSE
	move	#>BOOK+32,x1
	ENDIF
	jsr	<ring_wait
	move	l:<xr,x
	move	y:<pnew,a
	move	y:<pk,r4
	jmp	<part_skip
	IF	STEPS
part_long
	jsclr	#F_STEP,x:<flags,steps_out
	LONGHEAD
	jsr	<part_uv
	jsr	<long_uv
	jmp	<part_end
part_uv
	PARTUV
	rts
	ELSE
part_long
	mac	-x0,y1,a	#>(C_LONG-LOOP)<<16,x0
	move	a0,a
	add	x0,a	x:<k16,x0
	mpy	x0,y1,b	a1,x:(r3)+
	move	b0,x:(r3)+
	jmp	<part_uv
	ENDIF

; The level has changed, or rows were skipped, or this is the triangle's first
; span.  A1 = tint and level << 8, Y1 = the last one: negative after skipped
; rows, -1 at the start.  Keeps x, y0, r0; call it from the row loop itself.
	IF	SCENE
; Rows were skipped, or this is the triangle's first span (X:lastbank -1).  Keeps
; x, y0, r0; call it from the row loop itself.  The first unit's low byte is the
; most rows until the next such unit, * 24 / 256.
newrow
	move	x,l:<savx
	move	x:<yend,a
	move	lc,x0
	move	y:<h2,b
	add	x0,b	x:<kn12,y1
	sub	x0,a	b1,x1
	mpy	x1,y1,b	#>SCREEN_W*32,y1
	move	a1,x0
	IF	WIDE
	mpy	x0,y1,a	x:<xoff,x0
	move	#>32,y1
	mac	x0,y1,a	#>4096,x0	; (640 * row + X:xoff + 64) / 4, << 8
	move	a0,a
	add	x0,a	b0,x1
	ELSE
	mpy	x0,y1,a	b0,x1		; 256 * row / 4, << 8
	move	a0,a
	ENDIF
	bclr	#0,x:<lastbank		; C = the first span
	move	#0,x0
	move	x0,x:<lastbank
	jcs	<newtri
	move	#>C_ROW<<16,b
	add	x1,b
	move	b1,x:(r3)+
	move	a1,x:(r3)+
	move	l:<savx,x
	rts
newtri
	move	#>C_TRI<<16,b
	add	x1,b	x:<tri,x0
	move	#>1024-768*MIX,y1
	mpy	x0,y1,b	b1,x:(r3)+
	move	b0,x:(r3)+		; number * 8 (MIX: * 2)
	move	a1,x:(r3)+
	move	l:<savx,x
	rts
	ELSE
newbank
	tfr	y1,b	a1,x:<lastbank
	tst	b	#>C_BANK<<16,y1
	jmi	<newrow
	or	y1,a
	move	a1,x:(r3)+
	rts
	IF	HIRES
newrow
	move	x,l:<savx
	move	x:<yend,a
	move	lc,x0
	sub	x0,a	#>20480,y1
	move	a1,x0
	mpy	x0,y1,a	x:<xoff,x0
	move	#>32,y1
	mac	x0,y1,a	#>4096,x0	; (640 * row + X:xoff + 64) / 4, << 8
	move	a0,a
	add	x0,a	#>-1,x1
	cmp	x1,b	#>C_ROW<<16,x0
	jeq	<newtri
	move	x0,x:(r3)+
	move	a1,x:(r3)+
	move	#>$7fff00,x0
	and	x0,b	x:<lastbank,a
	move	b1,x0
	cmp	x0,a	#>C_BANK<<16,y1
	jeq	<newrow_done
	or	y1,a
	move	a1,x:(r3)+
newrow_done
	move	l:<savx,x
	rts
newtri
	move	#>C_TRI<<16,x0
	jclr	#F_HOLE,x:<flags,newtri_solid
	move	#>C_HOLES<<16,x0
newtri_solid
	move	x:<lastbank,b
	or	x0,b	x:<tri,x0
	move	#>1024,y1
	mpy	x0,y1,b	b1,x:(r3)+
	move	b0,x:(r3)+		; number * 8
	move	a1,x:(r3)+
	move	l:<savx,x
	rts
	ENDIF
	ENDIF
	IF	STEPS

; The triangle's first span in steps: say how long they are.  Changes b, x0, y0.
steps_out
	bset	#F_STEP,x:<flags
	move	y:<dudx,b
	IF	HIRES+LIST
	jclr	#F_PAIR,x:<flags,steps_single
	asl	b
steps_single
	ENDIF
	move	b1,x0
	move	x:<k16,y0
	mpy	x0,y0,b	y:<dvdx8,x0
	move	b0,b			; U's in Q8.8, << 8; the host adds V's
	jclr	#23,x0,steps_down	; below it, and that carries if negative
	move	#>1,x0
	sub	x0,b
steps_down
	move	b1,x0
	mpy	x0,y0,b			; B1 = whole texels, B0 = what is below
	move	b1,x0
	move	b0,y:<rdiv
	mpy	x0,y0,b	#>$00ff00,x0
	move	b0,b
	and	x0,b	#>C_STEP<<16,x0
	or	x0,b	y:<rdiv,x0
	move	b1,x:(r3)+
	move	x0,x:(r3)+
	move	y:<dvdx8,b
	IF	HIRES+LIST
	jclr	#F_PAIR,x:<flags,steps_v
	asl	b
steps_v
	ENDIF
	move	b1,x:(r3)+
	rts

; U = R4 and V = B1 where the steps start: U's fraction << 8 | U, V in Q8.8;
; a film has V first
long_uv
	IF	LIST
	RIDGE_START
	ENDIF
	move	r4,x0
	move	x:<k8,y0
	mpy	x0,y0,a	b1,x1
	move	a0,a
	or	x0,a	x:<k16,y0
	IF	HIRES
	mpy	x1,y0,b	a1,x:(r3)+
	move	b0,x:(r3)+
	ELSE
	mpy	x1,y0,b
	move	b0,x:(r3)+
	move	a1,x:(r3)+
	ENDIF
	rts
	IF	SCENE

; LONGHEAD of a film: up to BLOCK pixels are a jump into the block's code, more
; are that for what is over and then the number of full blocks.
long_head
	move	x:<khdrn,x0
	mac	-x0,y1,a	#>(C_STEPS-LOOP)<<16,x0
	move	a0,a
	IF	LIST
	RIDGE_LONG
	ENDIF
	add	x0,a	#>BLOCK,b
	cmp	y1,b	#>STEP_BYTES*128,x0
	jlt	<long_blocks
	clr	b	a1,x:(r3)+
	move	#>STEP_BYTES*SHORT*256,b0
	mac	-x0,y1,b
	move	b0,x:(r3)+		; (SHORT - pixels) * STEP_BYTES
	rts
long_blocks
	move	#>(C_LONG-C_STEPS)<<16,x0
	add	x0,a	#>1,x0
	tfr	y1,b	a1,x:(r3)+
	sub	x0,b	#>(8388607+BLOCK)/BLOCK,x0
	move	b1,y0
	mpy	x0,y0,b	#>STEP_BYTES*128*BLOCK,x0
	move	b1,y0			; Y0 = full blocks
	clr	b
	move	#>STEP_BYTES*SHORT*256,b0
	mac	x0,y0,b	#>STEP_BYTES*128,x0
	mac	-x0,y1,b	x:<k16,x0
	mpy	x0,y0,a	b0,x:(r3)+
	move	a0,x:(r3)+
	rts
	ENDIF
	ELSE
newrow
	move	x,l:<savx
	move	x:<yend,a
	move	lc,x0
	sub	x0,a	#>-1,x1		; Y
	cmp	x1,b	a1,x0
	jeq	<newtri
	move	x:<k16,x1
	mpy	x1,x0,a	#>C_ROW<<16,x0
	move	a0,a
	or	x0,a	#>$7fff00,x0
	and	x0,b	a1,x:(r3)+
	move	x:<lastbank,a
	move	b1,x0
	cmp	x0,a
	jeq	<newrow_done
	or	y1,a
	move	a1,x:(r3)+
newrow_done
	move	l:<savx,x
	rts
newtri
	move	#>C_TRI<<16,x1
	move	x1,x:(r3)+
	move	x:<tri,x1
	move	#>1024,y1
	mpy	x1,y1,a	x:<k8,x1
	move	a0,x:(r3)+		; number * 8
	mpy	x1,x0,b	x:<lastbank,x0
	move	b0,a
	or	x0,a	l:<savx,x
	move	a1,x:(r3)+		; Y<<16 | bank<<8
	rts
	ENDIF


; =============================================================================
; From here on code runs from external memory.
; =============================================================================
; ---- Start of the spans: everything is free ---------------------------------
build
	IF	SCENE
	clr	a			; the host knows each triangle's colours
	move	a,y:<c0+2
	move	a,y:<c1+2
	move	a,y:<c2+2
	move	a,y:<tint
	ENDIF
	IF	HIRES
	jsr	>outline
	jsr	<slice_open
	ELSE
	IF	WINDOW			; but for the cockpit
	move	#>window,r0
	move	#>mask,r2
	do	#SCREEN_H*COLS,build_window
	move	y:(r0)+,x0
	move	x0,y:(r2)+
build_window
	ELSE
	move	#>mask,r2
	move	#>$ffffff,x0
	IF	WIDE
	move	#>SCREEN_H*COLS,x1	; too many for an immediate count
	rep	x1
	ELSE
	rep	#SCREEN_H*COLS
	ENDIF
	move	x0,y:(r2)+
	move	#>mask+COLS-1,r2	; the last word has 16 pixels
	move	#COLS,n2
	move	#>$ffff00,x0
	rep	#SCREEN_H
	move	x0,y:(r2)+n2
	ENDIF
	ENDIF
	move	#>xbands,r0
	move	#>$7fffff,x0
	move	#>$800000,x1
	IF	HIRES
	move	#>0,x1
	ENDIF
	do	#BANDS,build_bands
	move	x0,x:(r0)+
	move	x1,x:(r0)+
build_bands
	move	#>xring,r3
	move	#>xring,r7
	move	#>RING-1,m3
	move	#>RING-1,m7
	WAITTX
	movep	#0,x:<<m_tx		; the padding unit
	jmp	<tri_next

	IF	HIRES
; All pixels of a slice are free, and nothing is kept for the next one.  The
; sender is off: it takes longer than MARGIN units.
slice_open
	bclr	#14,x:<<m_crb
	move	#>xfirst,x0
	move	x0,x:<prev
	move	x:<ktop,x1
	move	x:>xrows,a
	add	x1,a	x:>xend,x0
	cmp	x0,a	x:<kcols,y0
	tgt	x0,a
	move	a1,x:<k240
	sub	x1,a	#>mask,r2
	move	a1,x0
	mpy	x0,y0,a	a1,y1		; Y1 = its rows
	asr	a	#>$ffffff,x0
	move	a0,a
	rep	a1
	move	x0,y:(r2)+
	tfr	x0,b	x:>xspare,x0
	sub	x0,b	#>mask-1,r2	; the screen's last word has 16 pixels
	move	y0,n2
	move	b1,x0
	move	(r2)+n2
	rep	y1
	move	x0,y:(r2)+n2
	mpy	x1,y0,b	x:>xword,x0
	asr	b	#>mask,a
	move	b0,b
	sub	b,a
	sub	x0,a
	move	a1,x:<kmap
	rts
	ENDIF

	IF	LIST
	quad_code
	ENDIF

tri_hole
	bset	#F_HOLE,x:<flags
	jmp	<tri_extent
tri_above				; first row above the picture
	IF	HIRES			; or slice
	move	x:<ktop,x0
	cmp	x0,b
	ELSE
	tst	b
	ENDIF
	jle	<tri_next
	jmp	<large
tri_below				; last row below it
	IF	HIRES
	move	x:<prev,r0		; the next slice wants it, too
	move	r1,x:<prev
	move	r1,x:(r0)
	ENDIF
	cmp	x1,a
	jge	<tri_next
	jmp	<large

; It goes on in a second word.
tri_two
	tfr	x0,a	#>COLS-1,y0
	cmp	y0,a	x:<kcols,y0
	jge	<large
	sub	y1,b	y:<rowy,x1
	move	b1,x:<xoff
	mpy	x1,y0,a	x:<kmap,y1
	asr	a
	bset	#F_TWO,x:<flags
	move	a0,a
	add	x0,a
	add	y1,a
	move	a1,x:<mptr
	jmp	<edges

edges_flat				; no upper half
	bset	#F_ODD,x:<flags
	jmp	<edges_rows
edges_tall
	bset	#F_ODD,x:<flags
	bset	#F_TALL,x:<flags
	jmp	<edges_halves

; The second word.  No row is wider than a word, so both words' columns go into
; one: they cannot meet.
cover_two
	move	x:<mptr,r2
	move	#lse,r0
	move	#lv,r6
	move	(r2)+
	move	x:(r0)+,r1
	move	x:(r0)+,r5
	nop
	do	y:<rows,cover2_end
	move	x:(r5),a	y:(r1),y0
	and	y0,a	y:(r2),y1
	and	y1,a	a1,x1
	move	x:(r6),b
	or	x1,b	a1,x0
	move	b1,x:(r6)
	move	y:(r6),b
	or	x0,b	x:(r0)+,r1
	tfr	y1,b	b1,y:(r6)+
	sub	a,b	x:(r0)+,r5
	move	b1,y:(r2)+n2
cover2_end
	jmp	<cover_look


; One run of the current row: X:runk pixels after the first one, X:runn long.
	IF	SCENE
; A1 = column - X:xoff - 64 does not fit a byte: count from here on.
	IF	WIDE
run_base
	move	x:<xoff,x0
	add	x0,a	#>3,x0
	tfr	a,b
	and	x0,a
	move	a1,x0
	sub	x0,b
	move	b1,x:<xoff
	bset	#23,x:<lastbank		; the next span says where it is
	move	x0,a
	move	#>255,x0
	rts
	ENDIF
; Every fourth run: room for so many.  One takes 20 units at most.
run_room
	move	#0,r1
	move	#>4*20,x1
	jmp	<ring_wait
run_out
	move	(r1)+
	jsset	#2,r1,run_room
	move	x:<runk,x0
	move	x:<sx,a
	IF	WIDE
	add	x0,a	x:<xoff,x1
	sub	x1,a	#>64,x1
	sub	x1,a	#>255,x0
	jsmi	<run_base
	cmp	x0,a
	jsgt	<run_base
	ELSE
	add	x0,a
	ENDIF
	move	a1,x:<cx
	jsset	#23,x:<lastbank,newrow
	move	x:<runk,x0
	move	y:<dudx,y1
	mpy	x0,y1,a	y:<us,x1
	asr	a	y:<dvdx,y1
	move	a0,a
	add	x1,a
	mpy	x0,y1,b	a1,r4
	asr	b	y:<vs,x1
	move	b0,b
	add	x1,b	x:<cx,x1
	move	x:<runn,y1
	; Y1 pixels from column X1 on, U = R4 and V = B1
run_go
	clr	a	x:<k16,y0
	IF	LIST
	jset	#F_HOLE,x:<flags,ridge_dark
	ENDIF
	move	x:<kloop,a0
	mac	x1,y0,a	x:<khdrn,x0
	mac	x0,y1,a	b1,x1		; X1 = V
	jmi	<run_long
	move	a0,x:(r3)+
	mpy	x1,y0,b	x:<kv,y0
	move	b0,b
	move	y:<dvdx8,x0
	do	y1,run_pixels
	tfr	b,a	r4,x1
	and	y0,a	(r4)+n4
	or	x1,a
	add	x0,b	a1,x:(r3)+
run_pixels
	rts
run_long
	jsclr	#F_STEP,x:<flags,steps_out
	LONGHEAD
	tfr	x1,b
	jmp	<long_uv
	ELSE
run_out
	IF	HIRES
	move	#>20,x1			; most units
	jsr	<ring_wait
	move	x:<runk,x0		; its first column, from X:xoff + 64
	move	x:<sx,a
	add	x0,a	x:<xoff,x1
	sub	x1,a	#>64,x1
	sub	x1,a	#>255,x0
	jmi	<run_base
	cmp	x0,a
	jgt	<run_base
run_based
	move	a1,x:<cx
	move	r1,a
	move	x:<kbank,y1
	and	y1,a	x:<lastbank,y1
	cmp	y1,a
	jsne	<newbank
	move	x:<runk,x0
	move	y:<dudx,y1
	mpy	x0,y1,a	y:<us,x1
	asr	a	y:<dvdx,y1
	move	a0,a
	add	x1,a
	mpy	x0,y1,b	a1,r4
	asr	b	y:<vs,x1
	move	b0,b
	add	x1,b	x:<cx,x1
	move	x:<runn,y1
	jset	#F_PAIR,x:<flags,run_pairs
	clr	a	x:<k16,y0
	move	#>LOOP*65536,a0
	mac	x1,y0,a	x:<khdrn,x0
	mac	x0,y1,a	b1,x1		; X1 = V
	jmi	<run_long
	move	a0,x:(r3)+
	mpy	x1,y0,b	x:<kv,y0
	move	b0,b
	move	y:<dvdx8,x0
	do	y1,run_pixels
	tfr	b,a	r4,x1
	and	y0,a	(r4)+n4
	or	x1,a
	add	x0,b	a1,x:(r3)+
run_pixels
	rts
run_base				; out of reach: count from here on
	move	x:<runk,x0
	move	x:<sx,b
	add	x0,b	#>3,x0
	tfr	b,a
	and	x0,a
	move	a1,x0
	sub	x0,b	#>64,x1
	sub	x1,b
	move	b1,x:<xoff
	bset	#23,x:<lastbank		; the next span says where it is
	jmp	<run_based
run_long
	jsclr	#F_STEP,x:<flags,steps_out
	LONGHEAD
	tfr	x1,b
	jmp	<long_uv
	ELSE
	move	x:<runn,a
	move	x:<booked,x0
	add	x0,a	#>8,x0
	add	x0,a
	move	a1,x1
	jsr	<ring_wait
	move	r1,a
	move	x:<kbank,y1
	and	y1,a	x:<lastbank,y1
	cmp	y1,a
	jsne	<newbank
	move	x:<runk,x0
	move	y:<dudx,y1
	mpy	x0,y1,a	y:<us,x1
	asr	a	y:<dvdx,y1
	move	a0,a
	add	x1,a
	mpy	x0,y1,b	a1,r4
	asr	b	y:<vs,x1
	move	b0,b
	add	x1,b	x:<sx,a
	add	x0,a	x:<k16,y0
	move	a1,x1			; first pixel
	clr	a	x:<runn,y1
	move	#>LOOP*65536,a0
	mac	x1,y0,a	x:<khdrn,x0
	mac	x0,y1,a	b1,x1		; X1 = V
	jmi	<run_long
	move	a0,x:(r3)+
run_uv
	mpy	x1,y0,b	x:<kv,y0
	move	b0,b
	move	y:<dvdx8,x0
	do	y1,run_pixels
	tfr	b,a	r4,x1
	and	y0,a	(r4)+n4
	or	x1,a
	add	x0,b	a1,x:(r3)+
run_pixels
	rts
run_long
	mac	-x0,y1,a	#>(C_LONG-LOOP)<<16,x0
	move	a0,a
	add	x0,a	x:<k16,x0
	mpy	x0,y1,b	a1,x:(r3)+
	move	b0,x:(r3)+
	jmp	<run_uv
	ENDIF

	ENDIF

	IF	STEPS==0
; ---- More units than can be booked at once: some rows at a time --------------
rows_many
	move	#lv,r0
	move	#lse,r2
	move	#2,n2
	move	y:<h1,b
	tst	b	y:<rowy,a
	jeq	<many_lower
	add	b,a
	jsr	<rows_some
many_lower
	move	y:<h2,b
	tst	b
	jeq	<tri_next
	jsr	<chain_lower
	move	y:<rowy,a
	move	y:<rows,x0
	add	x0,a	y:<h2,b
	jsr	<rows_some
	jmp	<tri_next

; B1 rows up to row A1, SOME at a time
rows_some
	move	a1,y:<us
	move	b1,y:<vs
some_next
	move	#>SOME*30,x1		; 24 pixels, two for the header, row, bank
	jsr	<ring_wait
	move	y:<vs,a
	move	#>SOME,b
	cmp	b,a
	tlt	a,b
	sub	b,a	y:<us,x0
	move	a1,y:<vs		; rows left
	neg	a
	add	x0,a
	move	a1,x:<yend
	jsr	<rows_out
	move	y:<vs,a
	tst	a
	jgt	<some_next
	rts
	ENDIF

; ---- Tall triangles: PIECE rows of one half at a time ------------------------
edges_odd
	jclr	#F_TALL,x:<flags,edges_lower
	move	a10,l:>lta
	move	b10,l:>ltb2
	move	y:<h1,x0
	move	x0,y:>g1
	move	y:<h2,x0
	move	x0,y:>g2
	clr	a
	move	a,y:>passed
tall_piece
	move	#>0,x1
	jsr	<ring_wait		; the ring must not run dry
	move	y:>g1,a
	tst	a
	jgt	<tall_rows
	jset	#F_LOWER,x:<flags,tall_lower
	bset	#F_LOWER,x:<flags
	move	l:<start,x		; the short edge starts again
	move	x,l:>ltb2
	move	l:<slo,x
	move	x,l:<str
	clr	a
	move	a,y:>passed
	jclr	#F_LIT,x:<flags,tall_lower
	move	y:<chr5,r5
	move	y:<chr6,r6
	jsr	<chain_lower
	move	r5,y:<chr5
	move	r6,y:<chr6
tall_lower
	move	y:>g2,a
	tst	a
	jle	<tri_next
tall_rows
	move	#>PIECE,x0
	cmp	x0,a	#2,n0
	tgt	x0,a
	move	a1,y:<rows
	move	#lse,r0
	move	#lse+1,r2
	jclr	#F_LEFT,x:<flags,tall_edges
	move	#lse+1,r0
	move	#lse,r2
tall_edges
	move	#2,n2
	move	l:>lta,a
	move	l:>ltb2,b
	move	l:<stl,x
	move	l:<str,y
	do	y:<rows,tall_edges_end
	add	x,a	a10,l:(r0)+n0
	add	y,b	b10,l:(r2)+n2
tall_edges_end
	move	a10,l:>lta
	move	b10,l:>ltb2
	jmp	<cover

; Nothing to be seen in this piece
tall_more
	jset	#F_LIT,x:<flags,tall_lit
	move	y:>passed,a
	move	y:<rows,x0
	add	x0,a
	move	a1,y:>passed
tall_next
	move	y:<rowy,a
	move	y:<rows,x0
	add	x0,a	LCOLS,y0
	move	a1,y:<rowy
	mpy	x0,y0,a	x:<mptr,x1
	asr	a
	move	a0,a
	add	x1,a
	move	a1,x:<mptr
	move	#g1,r4
	jclr	#F_LOWER,x:<flags,tall_left
	move	#g2,r4
tall_left
	nop
	move	y:(r4),a
	sub	x0,a
	move	a1,y:(r4)
	jmp	<tall_piece

tall_visible
	jset	#F_LIT,x:<flags,tall_lit
	bset	#F_LIT,x:<flags
	jsr	<shade
	jsr	<chain_upper
	jclr	#F_LOWER,x:<flags,tall_skip
	move	y:<h1,x0
	jsr	<chain_skip
	jsr	<chain_lower
tall_skip
	move	y:>passed,x0
	jsr	<chain_skip
	jmp	<tall_out
tall_lit
	move	y:<chr1,r1
	move	y:<chr5,r5
	move	y:<chr6,r6
tall_out
	IF	STEPS
	move	#>ROOM,x1
	jsr	<ring_wait
	ENDIF
	IF	SCENE
	move	#g1,r0
	move	#2,n2
	move	y:(r0)+,a		; all rows from this piece on
	move	y:(r0),x0
	add	x0,a	#lse,r2
	move	#lv,r0
	move	a1,y:<h2
	ELSE
	move	#lv,r0
	move	#lse,r2
	move	#2,n2
	ENDIF
	move	y:<rowy,a
	move	y:<rows,b
	add	b,a
	IF	STEPS
	move	a1,x:<yend
	jsr	<rows_out
	ELSE
	jsr	<rows_some
	ENDIF
	move	r1,y:<chr1
	move	r5,y:<chr5
	move	r6,y:<chr6
	jmp	<tall_next

; Level, U and V go X0 rows on.
chain_skip
	move	n1,y1
	mpy	x0,y1,a	r1,x1
	asr	a	n5,y1
	move	a0,a
	add	x1,a
	mpy	x0,y1,b	a1,r1
	asr	b	r5,x1
	move	b0,b
	add	x1,b	n6,y1
	mpy	x0,y1,a	b1,r5
	asr	a	r6,x1
	move	a0,a
	add	x1,a
	move	a1,r6
	rts

; The level is taken at the middle of a span, which is itself a straight line
; per half.  It starts at the top corner -- or, with a level top edge, at that
; edge's middle.
	IF	SCENE
chain_upper
	move	x:<pt,r4
	move	x:<pb,r6
	move	y:<invt,y0
	move	(r4)+
	jclr	#F_LEFT,x:<flags,chain_whole
	move	x:<pm,r6
	move	y:<inv1,y0
chain_whole
	move	#0,r1
	move	#0,n1
	move	(r6)+
	ELSE
chain_upper
	move	x:<pt,r4
	move	x:<pb,r6
	move	x:<pm,r5
	move	y:(r4)+,x0		; levels: top
	move	y:(r6)+,a		; bottom
	sub	x0,a	y:<invt,y0
	move	a,x1
	mpyr	x1,y0,a	y:(r5)+,b	; middle
	asr	a	b,x1
	sub	x0,b	y:<inv1,y0
	move	a1,y:<ltb
	move	b,y1
	mpyr	y1,y0,b	y:<ltb,y1
	asr	b	y:<h1,a
	add	y1,b
	tst	a	b1,n1
	tfr	x0,b
	jne	<chain_top
	add	x1,b
	asr	b
chain_top
	move	y:<tint,x0
	add	x0,b	y:<invt,y0
	move	b1,r1
	jclr	#F_LEFT,x:<flags,chain_edge
	move	r5,r6
	move	y:<inv1,y0
	ENDIF

; U and V along the left edge from corner R4 to corner R6, Y0 = 2^23/rows.
; They start one pixel to the right and one row early: the span subtracts the
; edge's fraction, and the row loop steps before it uses them.
chain_edge
	move	y:(r6)+,b
	move	y:(r4)+,x0
	sub	x0,b	x0,a
	move	b,x1
	mpyr	x1,y0,b	y:<dudx,x0
	add	x0,a	b1,x1
	sub	x1,a	b1,n5
	move	a1,r5
	move	y:(r6),b
	move	y:(r4),x0
	sub	x0,b	x0,a
	move	b,x1
	mpyr	x1,y0,b	y:<dvdx,x0
	add	x0,a	b1,x1
	sub	x1,a	b1,n6
	move	a1,r6
	rts

; The lower half: the level's step changes, and U and V turn with the edge if
; the middle corner is on the left.  Keeps R0, R1 and R2.
chain_lower
	IF	SCENE
	jclr	#F_LEFT,x:<flags,chain_kept
	move	x:<pm,r4
	move	x:<pb,r6
	move	y:<inv2,y0
	move	(r4)+
	move	(r6)+
	jmp	<chain_edge
	ELSE
	move	x:<pb,r4
	move	x:<pm,n0
	move	y:(r4)+,b
	move	r4,x1
	move	n0,r4
	nop
	move	y:(r4)+,x0
	sub	x0,b	y:<inv2,y0
	move	b,y1
	mpyr	y1,y0,b	y:<ltb,x0
	asr	b
	add	x0,b
	move	b1,n1
	jclr	#F_LEFT,x:<flags,chain_kept
	move	x1,r6
	jmp	<chain_edge
	ENDIF
chain_kept
	rts

; ---- Light, colours and gradients -------------------------------------------
; Everything that is the same for the whole triangle, from the corners' X and
; X:ptri.  Leaves level, U and V in the corner records, and N4 = dudx.
shade
	move	#>-1,x0
	move	x0,x:<lastbank
	clr	a	x:<xoff,y0	; code of 12 pixels, and column 0
	move	#>LOOP*65536-WIDE*64*256,a0	; (WIDE: 64 is column 0)
	IF	WIDE			; columns count from X:xoff
	move	x:<kytri,x0
	ELSE
	move	x:<k16,y1
	IF	LIST
	mac	y0,y1,a
	ELSE
	mac	y0,y1,a	x:<kytri,x0
	ENDIF
	ENDIF
	move	a0,y:<hdrc
	IF	LIST
	move	x:<ptri,r6
	ELSE
	move	x:<ptri,a
	sub	x0,a	x:<kthird,y0
	move	a1,x1
	mpy	x1,y0,a	x:<kxuv,x0
	move	a1,x:<tri
	asl	a	x:<ptri,r6
	add	x0,a
	move	a1,r1
	jclr	#F_HOLE,x:<flags,shade_words
	move	#lv,r4			; without the see-through bit
	move	y:(r6)+,x0
	move	x0,y:(r4)+
	move	y:(r6)+,x0
	move	x0,y:(r4)+
	move	y:(r6),a
	move	#>$7fffff,x0
	and	x0,a	#lv,r6
	move	a1,y:(r4)
	ENDIF
shade_words
	move	r6,x:<runk
	move	y:(r6)+,r0
	move	y:(r6)+,r2
	IF	LIST
	move	y:(r6)+,r4
	ELSE
	move	y:(r6),r4
	ENDIF
	move	(r0)+
	move	(r2)+
	move	(r4)+
	; Y differences, rows<<12
	move	x:(r0),x0
	move	x:(r2),b
	sub	x0,b	x:(r4)+,a
	sub	x0,a	b,y:<dy01
	move	a,y:<dy02

	IF	SCENE==0
	; Fog from the last corner: colour factor 0..12493.
	move	x:(r4),x0
	move	x:<kfogk,y0
	mpy	x0,y0,a	x:<kfogc,x0
	sub	x0,a	x:<kfogmax,x0
	cmp	x0,a
	tgt	x0,a
	tst	a
	jpl	<fog_ok
	clr	a
fog_ok
	move	a1,y:<fog
	ENDIF

	; U and V per corner, half a texel added.
	move	x:<kff00,y0
	move	x:<kbias,y1
	IF	LIST
	RIDGE_UV
	ELSE
	move	x:(r1)+,x0
	move	#c0+3,r0
	jsr	<unpack
	move	x:(r1),x0
	move	#c0+4,r0
	jsr	<unpack
	ENDIF

	IF	SCENE==0
	; Three lights per corner: G/2 into the level, G/4 and the key light's
	; share summed for the tint.  A corner word holds the distance of its
	; normal from 0.65 * the corner's address.
	move	x:<runk,r6
	move	#c0+2,r0
	clr	a	#5,n0
	move	a,y:<suml
	move	a,y:<sumg
	do	#3,light_end
	move	y:(r6)+,x0
	move	x0,r5
	move	x:<knormk,y0
	move	r5,x1
	mpy	x1,y0,a	x:<k16,y0
	mac	x0,y0,a	x:<knorm,x1
	add	x1,a	#lights,r4
	move	a1,r5
	nop
	move	y:(r5),x0
	mpy	x0,y0,a	x:<kamb,b
	move	a0,x1
	mpy	x1,y0,a	y:(r4)+,y0
	move	a0,y1
	mpy	x0,y0,a	y:(r4)+,y0
	mac	x1,y0,a	y:(r4)+,y0
	mac	y1,y0,a	y:(r4)+,y0
	jmi	<light_2
	add	a,b
light_2
	mpy	x0,y0,a	y:(r4)+,y0
	mac	x1,y0,a	y:(r4)+,y0
	mac	y1,y0,a	y:(r4)+,y0
	jmi	<light_0
	add	a,b
light_0
	mpy	x0,y0,a	y:(r4)+,y0
	mac	x1,y0,a	y:(r4)+,y0
	mac	y1,y0,a	y:<suml,x1
	jmi	<light_sum
	add	a,b
	add	x1,a
	move	a,y:<suml
light_sum
	move	b,x0
	move	y:<fog,y0
	mpy	x0,y0,a	y:<sumg,x1
	asr	b	a1,y:(r0)+n0
	add	x1,b
	move	b,y:<sumg
light_end

	; Tint 0..3: red over green, before the fog.
	move	y:<suml,x0
	move	x:<ktintk,y0
	mpy	x0,y0,a	y:<sumg,x0
	asl	a	x:<ktinta,x1
	add	x1,a	x:<kbias,b
	sub	x0,a	#>SHADES*256,x1
	jmi	<tint_done
	add	x1,b
	sub	x0,a
	jmi	<tint_done
	add	x1,b
	sub	x0,a
	jmi	<tint_done
	add	x1,b
tint_done
	move	b1,y:<tint
	ENDIF

	; The cross product, 8 per pixel*row, and from it dy/cross * 2^20.
	move	y:<c0+1,y0
	move	y:<c1+1,a
	sub	y0,a	y:<c2+1,b
	sub	y0,b	a,y0		; dx01
	move	b,y1			; dx02
	move	y:<dy02,x0
	move	y:<dy01,x1
	mpy	x0,y0,a	#>1024,y0
	mac	-x1,y1,a	x:<k12,y1
	asl	a	#xgrad,r0
	asl	a
	rnd	a
	cmp	y0,a
	jgt	<grad_large
	mpy	x1,y1,b			; rows
	abs	b	b1,x1
	cmp	b,a
	tlt	b,a
	mpy	x0,y1,b
	abs	b	b1,x0
	cmp	b,a
	tlt	b,a			; at most 8 per pixel
	move	a1,n0
	nop
	move	x:(r0+n0),y0
	mpy	x0,y0,a
	mpy	x1,y0,b	a0,y0
	move	b0,y1
	jmp	<grad_uv
grad_large
	move	a1,y1
	tfr	y0,a
	andi	#$fe,ccr
	rep	#24
	div	y1,a
	move	a0,y0
	mpy	x0,y0,a
	asl	a
	mpy	x1,y0,b	a,y0
	asl	b
	move	b,y1
grad_uv
	move	y:<c0+3,x0
	move	y:<c1+3,a
	jsr	<grad_u
	move	a1,y:<dudx
	move	a1,n4
	move	y:<c0+4,x0
	move	y:<c1+4,a
	jsr	<grad_v
	move	a1,y:<dvdx
	move	a1,x0
	move	x:<k16,y0
	mpy	x0,y0,b
	move	b0,y:<dvdx8
	IF	PORT
	RIDGE_SKEW
	ENDIF
	IF	LIST
	RIDGE_KIND
	ENDIF

	rts

; From corner R0 to corner R2.  Out: A1 = X step per row, B1 = level step,
; Y1 = rows (0: steps 0), Y0 = 2^23/rows, efx/efl/etl, R0 and R2 at U.
edge
	move	y:(r2)+,a
	move	y:(r0)+,x0
	sub	x0,a	#>255,x0
	cmp	x0,a	a1,y1
	jgt	<edge_tall
	move	#>xinv,x0
	add	x0,a
	move	a1,r4
	nop
	move	x:(r4),y0
edge_go
	move	y:(r2)+,a
	move	y:(r0)+,x0
	sub	x0,a	x0,y:<efx
	move	a,x1
	mpy	x1,y0,a	y:(r2)+,b
	move	b,y:<etl
	move	y:(r0)+,x0
	sub	x0,b	x0,y:<efl
	move	b,x1
	mpyr	x1,y0,b
	rts
edge_tall
	move	#>1,a
	andi	#$fe,ccr
	rep	#24
	div	y1,a
	move	a0,y0
	jmp	<edge_go

; U and V along the left edge just set up by edge.  They start one pixel to
; the right and one row early: the span subtracts the edge's fraction, and the
; row loop steps before it uses them.
left_attr
	move	y:(r2)+,b
	move	y:(r0)+,x0
	sub	x0,b	x0,a
	move	b,x1
	mpyr	x1,y0,b	y:<dudx,x0
	add	x0,a	b1,x1
	sub	x1,a	b1,n5
	move	a1,r5
	move	y:(r2)+,b
	move	y:(r0)+,x0
	sub	x0,b	x0,a
	move	b,x1
	mpyr	x1,y0,b	y:<dvdx,x0
	add	x0,a	b1,x1
	sub	x1,a	b1,n6
	move	a1,r6
	rts

; The level is taken at the middle of a span, which is itself a straight line
; per half.  level starts it at the top corner -- or, with a level top edge,
; at that edge's middle -- and both set the step.  Z = no rows.
level
	move	y:<efl,x0
	tfr	x0,b	b1,x1
	move	b,y:<rdiv
	move	y1,b
	tst	b	y:<rdiv,b
	jne	<level_top
	move	y:<etl,x0
	add	x0,b
	asr	b
level_top
	IF	SCENE
	move	#3,r1			; the first run looks for room
level_step
	move	y:<h2,b			; rows below this half
	sub	y1,b	y1,y:<rows
	move	b1,y:<h2
	ELSE
	move	y:<tint,x0
	add	x0,b
	move	b1,r1
	move	x1,b
level_step
	asr	b	y:<ltb,x0
	add	x0,b	y1,y:<rows
	move	b1,n1
	ENDIF
	move	y1,b
	tst	b
	rts


; Corner words B0<<16|B1<<8|B2 to three Q8.8 values five words apart.
unpack
	move	x:<k8,x1
	tfr	x0,a	#5,n0
	and	y0,a
	or	y1,a	#0,n2
	mpy	x0,x1,b	a1,y:<rdiv
	and	y0,b	b0,x0
	or	y1,b
	move	b1,y:(r0)+n0
	mpy	x0,x1,b	y:<rdiv,x0
	and	y0,b	x0,y:(r0)+n0
	or	y1,b
	move	b1,y:(r0)
	rts

; Gradients per pixel: ((A1-A0)*dy02 - (A2-A0)*dy01) / cross.
grad_u
	move	y:<c2+3,b
	jmp	<grad_x
grad_v
	move	y:<c2+4,b
grad_x
	sub	x0,a
	sub	x0,b	a,x1
	move	b,x0
	mpy	x1,y0,a
	mac	-x0,y1,a
	asl	a
	asl	a
	asl	a
	rts


; -----------------------------------------------------------------------------
; The long way, for triangles that are wide, reach over the picture's edges or
; may hold see-through texels: row by row, with any number of words.
; -----------------------------------------------------------------------------
large
	move	(r4)-
	move	(r6)-
	move	r4,x:<pt
	move	r5,x:<pm
	move	r6,x:<pb
	clr	a
	move	a,x:<booked
	IF	WIDE
	move	y:<bmin,a
	tst	a	x:<k12,y1
	jpl	<large_base
	clr	a
large_base
	move	a1,x0
	mpy	x0,y1,a
	move	#>$fffffc,x0		; the stream has them in steps of four
	and	x0,a	#>64,x0
	sub	x0,a
	move	a1,x:<xoff
	ENDIF
	jclr	#F_HOLE,x:<flags,large_solid
	IF	LIST
	jsr	<ridge_save
	ELSE
	jsr	<hole_bands
	ENDIF
large_solid
	jsr	<shade
	IF	HIRES
	jsr	>pair_test
	ENDIF
	move	y:<rowy,a		; mask of the first row in the picture
	IF	HIRES
	move	x:<ktop,x0
	cmp	x0,a	LCOLS,y0
	tlt	x0,a
	move	a1,x0
	mpy	x0,y0,a	x:<kmap,x0
	ELSE
	tst	a	#>COLS,y0
	jpl	<large_row
	clr	a
large_row
	move	a1,x0
	mpy	x0,y0,a	#>mask,x0
	ENDIF
	asr	a
	move	a0,a
	add	x0,a	x:<pt,r0
	move	a1,x:<mptr
	move	x:<pb,r2
	jclr	#F_LEFT,x:<flags,mid_right

; The long edge is the right chain.
mid_left
	jsr	<edge
	IF	SCENE
	move	y1,y:<h2		; all rows
	ENDIF
	asr	b	a1,y:<xr
	move	y:<efx,x0
	move	x0,x:<xr
	move	b1,y:<ltb
	move	x:<pt,r0
	move	x:<pm,r2
	jsr	<edge
	jsr	<level
	jeq	<ml_lower
	move	a1,y:<xl
	move	y:<efx,x0
	move	x0,x:<xl
	jsr	<left_attr
	jsr	<walk_half
ml_lower
	move	x:<pm,r0
	move	x:<pb,r2
	jsr	<edge
	jsr	<level_step
	jeq	<tri_next
	move	a1,y:<xl
	move	y:<efx,x0
	move	x0,x:<xl
	jsr	<left_attr
	jsr	<walk_half
	jmp	<tri_next

; The long edge is the left chain.
mid_right
	jsr	<edge
	IF	SCENE
	move	y1,y:<h2		; all rows
	ENDIF
	asr	b	a1,y:<xl
	move	y:<efx,x0
	move	x0,x:<xl
	move	b1,y:<ltb
	jsr	<left_attr
	move	x:<pt,r0
	move	x:<pm,r2
	jsr	<edge
	jsr	<level
	jeq	<mr_lower
	move	a1,y:<xr
	move	y:<efx,x0
	move	x0,x:<xr
	jsr	<walk_half
mr_lower
	move	x:<pm,r0
	move	x:<pb,r2
	jsr	<edge
	jsr	<level_step
	jeq	<tri_next
	move	a1,y:<xr
	move	y:<efx,x0
	move	x0,x:<xr
	jsr	<walk_half
	jmp	<tri_next

	IF	LIST==0
; See-through triangles hide nothing, so the coverage mask does not know them:
; enter their whole extent in the band table.
hole_bands
	IF	HIRES			; first word, the one after the last
	move	x:<k12,y1
	move	y:<bmin,a
	tst	a	x:<k24th,y0
	jpl	<hole_left
	clr	a
hole_left
	move	a1,x0
	mpy	x0,y1,a	y:<bmax,x0
	mpy	x0,y1,b	a1,x0
	mpy	x0,y0,a	b1,x0
	mpy	x0,y0,b	#>1,x0
	add	x0,b	#>COLS,x0
	cmp	x0,b	a1,n1
	tgt	x0,b
	move	b1,n2
	ENDIF
	move	x:<pb,r2
	move	y:<rowy,a
	move	y:(r2),b
	move	#>SCREEN_H,x0
	cmp	x0,b	#>1,x1
	tgt	x0,b
	sub	x1,b	#$10,y0		; 2^-3
	tst	a	b1,x0
	jpl	<bands_first
	clr	a
bands_first
	mpy	x0,y0,b	a1,x0
	mpy	x0,y0,a	#>xbands,y0
	move	a1,a
	sub	a,b
	asl	a
	add	y0,a
	add	x1,b	a1,r0
	move	b1,b
	IF	HIRES
	move	n1,x0
	move	n2,x1
	ELSE
	move	y:<bmin,x0
	move	y:<bmax,x1
	ENDIF
	do	b1,bands_end
	move	x:(r0),a
	cmp	x0,a
	tgt	x0,a
	move	a,x:(r0)+
	move	x:(r0),a
	cmp	x1,a
	tlt	x1,a
	move	a,x:(r0)+
bands_end
	rts
	ENDIF				; LIST

; Next row: A = pixel after the last, Y0 = first pixel, B0 = fraction.
; The texture chains run one step ahead of their use.
ROWSTEP	macro
	move	l:<xl,x			; X1 = x, X0 = slope
	tfr	x1,a	x:<k12,y1
	add	x0,a	(r5)+n5
	mpy	x1,y1,b	a1,x:<xl
	move	l:<xr,x
	tfr	x1,a	b1,y0
	add	x0,a	b0,b
	mpy	x1,y1,a	a1,x:<xr
	endm

; One half of the triangle: Y:rows rows from row Y:rowy.
walk_half
	move	x:<mptr,r2
	move	NCOLS,n2
	move	y:<rowy,a
	IF	HIRES
	move	x:<ktop,x1
	cmp	x1,a	y:<rows,x0
	jlt	<walk_top
walk_top_ok
	tfr	a,b	x:<k240,x1
	ELSE
	tst	a	y:<rows,x0
	jmi	<walk_top
walk_top_ok
	tfr	a,b	#>SCREEN_H,x1
	ENDIF
	add	x0,a	b,x0		; X0 = first row
	cmp	x1,a	a1,y:<rowy
	tgt	x1,a
	sub	x0,a	a1,x:<yend
	jle	<wl_out
	do	a1,wl_end
	ROWSTEP
	lsr	b	#>SCREEN_W,x1
	move	a1,a
	cmp	x1,a	b1,x0
	tgt	x1,a
	sub	y0,a	(r6)+n6
	jle	<wl_empty
	tfr	y0,b	r5,y:<savr5
	tst	b	r6,y:<savr6
	jmi	<wl_left
	IF	SCENE
wl_go
	; A1 = pixels, Y0 = the first one, X0 = the edge's fraction / 2
	move	a1,x:<cn
	move	x0,y:<us
	move	y0,x:<sx
	move	x:<k24th,x1
	mpy	x1,y0,a	x:<kn12,x0
	move	a1,y1
	mpy	x0,y1,b	r2,a
	add	y1,a	b0,x1
	tfr	y0,b	a1,r0		; R0 = its first word
	sub	x1,b	x:<ktabs,x0
	add	x0,b	b1,y:<pk	; first pixel's bit
	move	x:<cn,y0
	add	y0,b	b1,r4
	move	x:<kdiff,x0
	add	x0,b	x:(r4),a
	move	x:<ktabe24,x0
	cmp	x0,b	b1,r4		; the bit after the last one
	jgt	<wl_wide
	; Most rows lie in one word: take the pixels that are free
	move	y:(r0),x0
	move	y:(r4),x1
	and	x1,a	x0,b
	move	a1,x1
	and	x0,a
	jeq	<wl_hidden
	move	a1,y0
	eor	y0,b
hide_1	move	b1,y:(r0)
	eor	x1,a			; what is not free
	jne	<wl_part_one
wl_whole				; all of the row shows
	move	(r1)+
	jsset	#2,r1,run_room
	IF	WIDE
	move	x:<sx,a
	move	x:<xoff,x1
	sub	x1,a	#>64,x1
	sub	x1,a	#>255,x0
	jsmi	<run_base
	cmp	x0,a
	jsgt	<run_base
	move	a1,x:<cx
	ENDIF
	jsset	#23,x:<lastbank,newrow
	move	r5,a			; U and V of its first pixel
	move	y:<us,x0
	move	y:<dudx,y1
	mac	-x0,y1,a	y:<dvdx,y1
	move	r6,b
	mac	-x0,y1,b	a1,r4
	IF	WIDE
	move	x:<cx,x1
	ELSE
	move	x:<sx,x1
	ENDIF
	move	x:<cn,y1
	jsr	<run_go
wl_next
	move	y:<savr5,r5
	move	y:<savr6,r6
wl_step
	move	(r2)+n2
wl_end
	move	r2,x:<mptr
wl_out
	rts
wl_hidden
	move	y:<savr5,r5
	move	y:<savr6,r6
wl_empty
	bset	#23,x:<lastbank
	move	r3,a			; many such rows in a row could let the
	move	r7,x0			; ring run dry
	sub	x0,a	x:<kqueue,x0
	and	x0,a
	jne	<wl_step
	bclr	#14,x:<<m_crb
	jmp	<wl_step

; More than one word: A = the first one's pixels, B1 = Y:tabe + the bit after
; the last one, X0 = Y:tabe + 24, R0 = the first word.  What is free goes to Y:lv.
WLWORD	macro	place			; X1 = pixels, Y1 = those that are not free
	move	y:(r0),x0
	tfr	x1,a
	and	x0,a	x0,b
	move	a1,y0
	eor	y0,b	a1,y:(r6)+
place	move	b1,y:(r0)+
	eor	x1,a	x:<runk,b
	or	y1,a
	or	y0,b	a1,y1
	move	b1,x:<runk		; those that are
	endm
wl_wide
	sub	x0,b	a1,x1
	move	r6,y:<vs
	move	#lv,r6
	clr	a	b1,n1		; pixels in the words to come
	move	a1,x:<runk
	move	a1,y1
	WLWORD	hide_2
	move	n1,b
	move	x:<kn24,x0
	cmp	x0,b	#>1,x0
	jle	<wl_last
	sub	x0,b	x:<k24th,y0
	move	b1,x0
	mpy	x0,y0,a	x:<kn12,y0
	move	a1,x0
	mpy	x0,y0,a	a1,x1		; X1 = words in between
	move	a0,y0
	sub	y0,b	#>1,y0
	add	y0,b	#0,y0
	clr	b	b1,n1		; pixels in the last one
	move	#>$ffffff,a
	do	x1,wl_middle
	move	y:(r0),x0
hide_3	move	y0,y:(r0)+
	or	x0,b	x0,y:(r6)+
	and	x0,a
wl_middle
	move	x:<runk,x0
	or	x0,b
	not	a	b1,x:<runk
	or	y1,a
	move	a1,y1
wl_last
	move	n1,b
	move	x:<ktabe,x0
	add	x0,b
	move	b1,r4
	nop
	move	y:(r4),x1
	WLWORD	hide_4
	move	y:<vs,r6
	move	x:<runk,b
	tst	b	y1,a
	jeq	<wl_hidden
	tst	a
	jne	<wl_part
	jmp	<wl_whole
	ELSE
	IF	HIRES
wl_go
	; A1 = pixels, Y0 = the first one, X0 = the edge's fraction / 2
	move	a1,x:<cn
	move	x0,y:<us
	move	y0,x:<sx
	move	x:<k24th,x1
	mpy	x1,y0,a	x:<kn12,x0
	move	a1,y1
	mpy	x0,y1,b	r2,a
	add	y1,a	b0,x1
	tfr	y0,b	a1,r0		; R0 = its first word
	sub	x1,b	x:<ktabs,x0
	add	x0,b	b1,y:<pk	; first pixel's bit
	move	x:<cn,y0
	add	y0,b	b1,r4
	move	x:<kdiff,x0
	add	x0,b	x:(r4),a
	move	#>tabe+24,x0
	cmp	x0,b	b1,r4		; the bit after the last one
	jgt	<wl_wide
	; Most rows lie in one word.  Take the pixels that are free, unless they
	; can be seen through, and keep them in Y:lv.
	move	y:(r0),x0
	move	y:(r4),x1
	and	x1,a	x0,b
	move	a1,x1
	and	x0,a			; free
	jeq	<wl_hidden
	move	a1,y:>lv
	eor	x1,a	a1,y0
	eor	y0,b	a1,y:<rdiv	; what is not
	jset	#F_HOLE,x:<flags,wl_seen
	move	b1,y:(r0)
wl_seen
	move	r5,a			; U and V of its first pixel
	move	y:<us,x0
	move	y:<dudx,y1
	mac	-x0,y1,a	y:<dvdx,y1
	move	r6,b
	mac	-x0,y1,b	a1,y:<us
	move	b1,y:<vs
	move	y:<rdiv,b
	tst	b	x:<cn,x0
	jne	<wl_part
	move	b,x:<runk
	move	x0,x:<runn
	jsr	<run_out
wl_next
	move	y:<savr5,r5
	move	y:<savr6,r6
wl_step
	move	(r1)+n1
	move	(r2)+n2
wl_end
	move	r2,x:<mptr
wl_out
	rts
wl_hidden
	move	y:<savr5,r5
	move	y:<savr6,r6
wl_empty
	bset	#23,x:<lastbank
	move	r3,a			; many such rows in a row could let the
	move	r7,x0			; ring run dry
	sub	x0,a	x:<kqueue,x0
	and	x0,a
	jne	<wl_step
	bclr	#14,x:<<m_crb
	jmp	<wl_step

; More than one word: A = the first one's pixels, B1 = Y:tabe + the bit after
; the last one, R0 = the first word.
wl_wide
	move	#>tabe,x0
	sub	x0,b	r6,y:<vs
	move	#lv,r6
	move	#0,x1
	move	b1,x:<runn
	move	x1,x:<runk		; what is free
	move	x1,y:<rdiv		; what is not
wl_word
	move	x:<runn,b
	move	x:<kn24,x0
	cmp	x0,b	#>tabe,x1
	jge	<wl_inside
	add	x1,b
	move	b1,r4
	move	#>0,b
	move	y:(r4),x1
	and	x1,a
wl_inside
	sub	x0,b	y:(r0),x0
	move	b1,x:<runn		; pixels in the words to come
	move	a1,x1
	and	x0,a	x:<runk,b
	move	a1,y0
	or	y0,b	a1,y:(r6)+
	eor	x1,a	b1,x:<runk
	move	y:<rdiv,x1
	or	x1,a
	move	a1,y:<rdiv
	tfr	x0,b
	eor	y0,b
	jset	#F_HOLE,x:<flags,wl_through
	move	b1,y:(r0)
wl_through
	move	(r0)+
	move	#>$ffffff,a
	move	x:<runn,b
	tst	b
	jgt	<wl_word
	move	y:<vs,r6
	move	x:<runk,a
	tst	a
	jeq	<wl_hidden
	jmp	<wl_seen
	ELSE
wl_go
	; A1 = pixels, Y0 = the first one, X0 = the edge's fraction / 2
	move	a1,x:<cn
	move	y0,x:<sx
	move	r5,a
	move	y:<dudx,y1
	mac	-x0,y1,a	y:<dvdx,y1
	move	r6,b
	mac	-x0,y1,b	a1,y:<us
	move	b1,y:<vs
	; Its words: take the pixels that are free, unless they can be seen
	; through, and keep them in Y:lv.
	move	x:<k24th,x1
	mpy	x1,y0,a	#>12,x0
	move	a1,y1
	mpy	x0,y1,b	r2,a
	add	y1,a	b0,x1
	move	a1,r5
	tfr	y0,b	#>tabs,x0
	sub	x1,b	x:<cn,y0
	add	x0,b	b1,y:<pk	; first pixel's bit
	move	b1,r4
	sub	x0,b	#lv,r6
	add	y0,b	#0,x1
	move	x:(r4),a
	move	b1,y:<pnew		; bit after the last pixel
	move	b1,x:<runn
	move	x1,x:<runk		; what is free
	move	x1,y:<rdiv		; what is not
wl_word
	move	x:<runn,b
	move	#>24,x0
	cmp	x0,b	#>tabe,x1
	jge	<wl_inside
	add	x1,b
	move	b1,r4
	move	#>0,b
	move	y:(r4),x1
	and	x1,a
wl_inside
	sub	x0,b	y:(r5),x0
	move	b1,x:<runn		; pixels in the words to come
	move	a1,x1
	and	x0,a	x:<runk,b
	move	a1,y0
	or	y0,b	a1,y:(r6)+
	eor	x1,a	b1,x:<runk
	move	y:<rdiv,x1
	or	x1,a
	move	a1,y:<rdiv
	tfr	x0,b
	eor	y0,b
	jset	#F_HOLE,x:<flags,wl_through
	move	b1,y:(r5)
wl_through
	move	(r5)+
	move	#>$ffffff,a
	move	x:<runn,b
	tst	b
	jgt	<wl_word

	move	x:<runk,a
	tst	a	y:<rdiv,b
	jeq	<wl_hidden
	tst	b
	jne	<wl_part
	move	b,x:<runk
	move	x:<cn,x0
	move	x0,x:<runn
	jsr	<run_out
wl_next
	move	y:<savr5,r5
	move	y:<savr6,r6
wl_step
	move	(r1)+n1
	move	(r2)+n2
wl_end
	move	r2,x:<mptr
wl_out
	rts
wl_hidden
	move	y:<savr5,r5
	move	y:<savr6,r6
wl_empty
	bset	#23,x:<lastbank
	move	#>0,x1			; many such rows in a row could let the
	jsr	<ring_wait		; ring run dry
	jmp	<wl_step
	ENDIF
	ENDIF

; Starts left of the picture: B = first pixel (< 0).
wl_left
	add	y0,a	#>0,y0
	jle	<wl_empty
	neg	b	y:<dudx,x1
	move	b1,y1			; pixels to skip
	mpy	x1,y1,b	r5,x1
	asr	b
	move	b0,b
	add	x1,b	y:<dvdx,x1
	move	b1,r5
	mpy	x1,y1,b	r6,x1
	asr	b
	move	b0,b
	add	x1,b
	move	b1,r6
	jmp	<wl_go

; Some of the row's pixels are free: find each run of them.  Y:efl = bit of a
; run's start, Y:etl = bit where it ends, both counted from the first word.
	IF	SCENE
wl_part_one
	move	y0,y:>lv
	ENDIF
wl_part
	IF	SCENE
	move	r5,a			; U and V of its first pixel
	move	y:<us,x0
	move	y:<dudx,y1
	mac	-x0,y1,a	y:<dvdx,y1
	move	r6,b
	mac	-x0,y1,b	a1,y:<us
	move	b1,y:<vs
	move	x:<cn,x0
	ENDIF
	IF	STEPS
	move	y:<pk,a
	add	x0,a	a1,y:<etl
	move	a1,y:<pnew		; bit after the last pixel
	ELSE
	move	y:<pk,x0
	move	x0,y:<etl
	ENDIF
wl_run
	clr	a	y:<etl,x0
	jsr	<find
	move	x0,y:<efl
	move	y:<pnew,a
	cmp	x0,a
	jle	<wl_next
	move	#>$ffffff,a
	jsr	<find
	move	y:<pnew,a
	cmp	x0,a
	tgt	x0,a
	move	a1,y:<etl
	move	y:<efl,x0
	sub	x0,a	x0,b
	move	y:<pk,x0
	sub	x0,b	a1,x:<runn
	move	b1,x:<runk
	jsr	<run_out
	move	y:<etl,x0
	move	y:<pnew,a
	cmp	x0,a
	jle	<wl_next
	bset	#23,x:<lastbank		; the same row once more
	jmp	<wl_run

; From bit X0 of the words in Y:lv, the first one that is set (A1 = 0) or
; clear (A1 = -1).  Out: X0 = that bit; Y:pnew or more if there is none.
find
	move	a1,y:<rdiv
find_word
	move	x:<k24th,y0
	mpy	x0,y0,a	#>12,y1
	move	a1,y0
	mpy	y0,y1,b	#>lv,y1
	add	y1,a	b0,x1		; X1 = the word's first bit
	move	a1,r4
	tfr	x0,b	y:<rdiv,y0
	sub	x1,b	y:(r4),a
	eor	y0,a
	tst	b	b1,y1		; bits to pass over
	jeq	<find_shifted
	rep	y1
	lsl	a
find_shifted
	move	a1,a
	tst	a	x0,r4
	jeq	<find_next
find_bit
	lsl	a	(r4)+
	jcc	<find_bit
	move	(r4)-
	move	r4,x0
	rts
find_next
	move	#>24,b
	add	x1,b	y:<pnew,a
	move	b1,x0
	cmp	x0,a
	jgt	<find_word
	rts

; Clipped at the top: advance the chains to its row, or over the whole half.
; A = first row (< 0), X0 = rows.
walk_top
	IF	HIRES
	sub	x1,a			; counted from the slice
	ENDIF
	neg	a
	cmp	x0,a
	tgt	x0,a
	tfr	x0,b	a1,y1
	sub	y1,b
	move	b1,y:<rows
	move	y:<rowy,b
	add	y1,b
	move	b1,y:<rowy
	move	l:<xl,x
	mpy	x0,y1,a
	asr	a
	move	a0,a
	add	x1,a
	move	a1,x:<xl
	move	l:<xr,x
	mpy	x0,y1,a
	asr	a
	move	a0,a
	add	x1,a
	move	a1,x:<xr
	move	n5,x0
	mpy	x0,y1,a	r5,b
	asr	a
	move	a0,a
	add	b,a	n6,x0
	move	a1,r5
	mpy	x0,y1,a	r6,b
	asr	a
	move	a0,a
	add	b,a	n1,x0
	move	a1,r6
	mpy	x0,y1,a	r1,b
	asr	a
	move	a0,a
	add	b,a	y:<rows,x0
	move	a1,r1
	move	y:<rowy,a
	jmp	<walk_top_ok



; ---- The end of the picture --------------------------------------------------
; The extent of what was drawn in each band of eight rows, for the next time
; this page is cleared, and the end of the stream.
build_done
	IF	HIRES
	move	x:<prev,r0		; the next slice's list ends here
	move	x:<ktop,a
	asr	a	#0,x0
	asr	a	x0,x:(r0)
	move	#>xbands,x0
	add	x0,a	x:<kcols,x0
	move	a1,r5
	move	x0,n0
	move	#>7,y0
	mpy	x0,y0,a	#>mask,r2
	asr	a	x:<ktop,x0
	move	a0,n2			; seven rows on
	move	x:<k240,a
	sub	x0,a
	lsr	a
	lsr	a
	lsr	a
	do	a1,extent_end
	ELSE
	IF	SCENE==0
	move	#>mask,r2
	move	#7*COLS,n2
	move	#COLS,n0
	move	#>xbands,r5
	do	#BANDS,extent_end
	ENDIF
	ENDIF
	IF	SCENE==0
	move	#>0,x1
	jsr	<ring_wait
	move	#lv,r4
	do	NCOLS,extent_and
	move	r2,r0
	move	(r2)+
	move	y:(r0)+n0,a
	move	y:(r0)+n0,x0
	rep	#7
	and	x0,a	y:(r0)+n0,x0
	move	a1,y:(r4)+
extent_and
	move	(r2)+n2
	IF	HIRES
	move	#>0,x0
	move	x0,y:(r4)		; stops the search
	move	r4,x1
	move	(r4)-
	move	x:>xspare,x0
	move	y:(r4),a
	or	x0,a	r4,r0
	move	a1,y:(r4)
	move	#lv,r4
	move	#>$ffffff,x0
extent_left
	move	y:(r4)+,a
	cmp	x0,a	r4,b
	jeq	<extent_left
	cmp	x1,b	#>lv+1,x1
	jgt	<extent_none		; all of it is free
	sub	x1,b	x:>xword,x1
	add	x1,b
extent_right
	move	y:(r0)-,a
	cmp	x0,a	r0,x1
	jeq	<extent_right
	move	x:(r5),a		; the first word and the one after the last
	cmp	b,a	#>lv-2,x0
	tgt	b,a
	tfr	x1,b	a,x:(r5)+
	sub	x0,b	x:>xword,x1
	add	x1,b	x:(r5),x0
	cmp	x0,b
	tlt	x0,b
	move	b,x:(r5)-
extent_none
	move	x:<kcols,n0
	move	(r5)+
	move	(r5)+
	ELSE
	move	#>0,x0
	move	x0,y:(r4)-		; stops the search
	move	#>$0000ff,x0
	move	y:(r4),a
	or	x0,a	#0,r0
	move	a1,y:(r4)
	move	#lv,r4
	move	#>$ffffff,x0
	move	#24,n0
extent_left
	move	y:(r4)+,a
	cmp	x0,a	(r0)+n0
	jeq	<extent_left
	move	#>COLS*24,x1
	move	r0,b
	cmp	x1,b
	jgt	<extent_none
	move	#24,n0
	nop
	move	(r0)-n0
extent_bit
	lsl	a	(r0)+
	jcs	<extent_bit
	move	r0,x0
	move	#lv+COLS-1,r4
	move	#>COLS*24+24,r0		; one word further
extent_right
	move	y:(r4)-,a
	move	#>$ffffff,x1
	cmp	x1,a	(r0)-n0
	jeq	<extent_right
extent_bit2
	lsr	a	(r0)-
	jcs	<extent_bit2
	; X0 = first + 1, R0 = last
	tfr	x0,a	#>1,x1
	sub	x1,a	#>2048,y0
	move	a1,x0
	mpy	x0,y0,a	x:(r5),b
	move	a0,x0
	cmp	x0,b	r0,x1
	tgt	x0,b
	mpy	x1,y0,a	b,x:(r5)+
	move	a0,x0
	move	x:(r5),b
	cmp	x0,b
	tlt	x0,b
	move	b,x:(r5)-
extent_none
	move	#COLS,n0
	move	(r5)+
	move	(r5)+
	ENDIF
extent_end
	ENDIF
	IF	HIRES
	jsr	>slice_fill
	move	x:<k240,a
	move	x:>xend,x0
	cmp	x0,a	a1,x:<ktop
	jge	<slices_end
	move	x:>xfirst,x0
	move	x0,x:<node
	jsr	<slice_open
	jmp	<tri_next
slices_end
	jsr	>keep_bands
	ENDIF
	move	#>FLUSH+8,x1
	jsr	<ring_wait
	IF	STEPS
	move	#>C_END<<16,x0
	ELSE
	move	#>C_TRI<<16,x0
	ENDIF
	move	x0,x:(r3)+
	move	#>$ffff00,x0
	rep	#FLUSH+1
	move	x0,x:(r3)+
	bset	#14,x:<<m_crb
	IF	LIVE			; while the rest goes out
	move	#>mask,r2
	move	#>xnode,r1
	move	#COLS,n0
	move	#3*COLS,n2
	IF	WINDOW
	move	#>window,r5
	move	n0,n6
	move	n2,n5
	ENDIF
	move	#>$7f7f7f,y1
	do	#SCREEN_H/4,cells_end
	clr	b
	IF	WIDE
	do	#3,cells_most
	ENDIF
	do	#8,cells_left
	jsr	<cells_word
	nop
cells_left
	move	b1,x:(r1)+
	clr	b
	IF	WIDE
	nop
cells_most
	ENDIF
	do	#COLS-8-16*WIDE,cells_right
	jsr	<cells_word
	nop
cells_right
	move	b1,x:(r1)+
	IF	WINDOW
	move	(r5)+n5
	ENDIF
	move	(r2)+n2
cells_end
	ENDIF
build_drain
	move	r7,a
	move	r3,x0
	cmp	x0,a
	jne	<build_drain
	bclr	#14,x:<<m_crb
	move	#-1,m3
	move	#-1,m7
	WAITTX
	IF	LIVE
	move	#>xnode,r0
	do	#SCREEN_H/2*(1+WIDE),build_sent
	ELSE
	move	#>xbands,r0
	do	#2*BANDS*(1-HIRES)+HIRES,build_sent
	ENDIF
	jclr	#m_htde,x:<<m_hsr,*
	movep	x:(r0)+,x:<<m_htx
build_sent
	IF	SCENE==0
	move	#>xproj,r0		; no offsets yet for the next picture
	clr	a
	rep	#N_VERT*2
	move	a,x:(r0)+
	rep	#N_VERT*2
	move	a,x:(r0)+
	ENDIF
	jmp	<main_loop

	IF	LIVE
; 24 x 4 pixels: three more bits at the right end of B
cells_word
	move	r2,r0
	move	(r2)+
	IF	WINDOW			; drawn: not free any more, but it was
	move	r5,r6
	move	(r5)+
	move	y:(r0)+n0,a
	move	y:(r6)+n6,x0
	eor	x0,a	y:(r0)+n0,y0
	move	y:(r6)+n6,x0
	tfr	y0,a	a1,x1
	eor	x0,a	y:(r0)+n0,y0
	or	x1,a	y:(r6)+n6,x0
	tfr	y0,a	a1,x1
	eor	x0,a	y:(r0)+n0,y0
	or	x1,a	y:(r6)+n6,x0
	tfr	y0,a	a1,x1
	eor	x0,a
	or	x1,a
	ELSE
	move	y:(r0)+n0,a
	move	y:(r0)+n0,x0
	and	x0,a	y:(r0)+n0,x0
	and	x0,a	y:(r0)+n0,x0
	and	x0,a
	not	a			; 1 = drawn
	ENDIF
	move	a1,x0
	and	y1,a
	add	y1,a			; a byte's upper bit: any of the lower ones
	or	x0,a
	lsl	a
	rol	b
	rep	#8
	lsl	a
	rol	b
	rep	#8
	lsl	a
	rol	b
	rts
	ENDIF

; Constants of the command at hand, from the list at P:(R0)
overlay
	move	#over,r1
	do	#OVER,overlay_end
	move	p:(r0)+,x0
	move	x0,x:(r1)+
overlay_end
	rts
	IF	LIST==0
over_frame
	dc	500,32,$ffffc0,320
	IF	WIDE
	dc	2048			; 4096 / 2
	ELSE
	dc	819			; .4 * 4096 / 2
	ENDIF
	IF	SCENE-SCHOOL
	dc	4095-2048		; first column with its middle at or right of
	ELSE				; an edge
	IF	WIDE
	dc	4095			; the original's own columns
	ELSE
	dc	4095-1101		; first column at or right of an edge
	ENDIF
	ENDIF
	dc	CENTRE_Y,1024,64000,$ffff00
	ENDIF				; LIST
over_picture
	dc	RING-MARGIN,RING-1,RING-24,64	; and 1/64 of a pixel
	dc	ytri-3*xnode,SCREEN_W*4096,$fff000,12,24,tabs,tabe,COLS,mask,xinv
	dc	SCREEN_H
	dc	2796203			; 2^23/3, rounded up
	dc	23*4096,PIECE

; ---- The other commands -----------------------------------------------------
cmd_loadx
	jsr	<range
	do	x0,main_loop_x
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x:(r0)+
main_loop_x
	jmp	<main_loop

cmd_readx
	jsr	<range
	do	x0,main_loop_r
	jclr	#m_htde,x:<<m_hsr,*
	movep	x:(r0)+,x:<<m_htx
main_loop_r
	jmp	<main_loop

; Of the 640-column program this part lies in X memory.
TARGETS	macro	entry
; One packed triple from the host, all three << 8: X1 = x, B0 = y, Y1 = z.
get_xyz
	GETW	x0
	move	#>$ffff00,y0
	tfr	x0,a	x:<k8,y1
	and	y0,a
	mpy	x0,y1,b	a1,x1
	GETW	x0
	tfr	x0,a	x:<k16,y1
	and	y0,a
	mac	x0,y1,b	a1,x0
	mac	-x0,y1,b
	move	x0,y1
	rts

; ---- TARGET: offset += (delta * weight) >> 12 -------------------------------
; Comes before FRAME; the end of the picture has cleared the offsets.
entry
	GETW	x0
	move	x0,y:<kr
	GETW	a
	asl	a
	asl	a	#>xproj,x0
	add	x0,a
	move	a1,r0
	GETW	x0
	do	x0,target_end
	jsr	GET_XYZ
	move	y1,y:<rdiv
	move	b0,y:<efx
	move	y:<kr,y0
	move	x:<k16,y1
	jsr	ADD_DELTA
	move	y:<efx,x1
	jsr	ADD_DELTA
	move	y:<rdiv,x1
	jsr	ADD_DELTA
	move	(r0)+
target_end
	jmp	<main_loop
add_delta
	mpy	x1,y0,a	x:(r0),b
	move	a1,x0
	mpy	x0,y1,a
	move	a0,x0
	add	x0,b
	move	b1,x:(r0)+
	rts
	endm

	IF	HIRES
	DEFINE	GET_XYZ	'>get_xyz'
	DEFINE	ADD_DELTA	'>add_delta'
cmd_target
	jmp	>target
	ELSE
	DEFINE	GET_XYZ	'<get_xyz'
	DEFINE	ADD_DELTA	'<add_delta'
	TARGETS	cmd_target
	ENDIF

	IF	HIRES
; =============================================================================
; The rest of the program lies in X memory, behind the texture coordinates.
; =============================================================================
	org	p:HIGH+xfirst
	dc	0,xbefore,0,0,0,0
	dup	3				; nothing drawn yet
	dup	BANDS
	dc	0
	endm
	dc	$7fffff,$800000,$7fffff,$800000
	endm

; Header of 0 to PAIRS pixels in pairs
pair_code
	dc	0,(LOOP-PIXEL)<<16
	dc	(C_PAIR-7)<<16,(C_ODD-6)<<16,(C_PAIR-14)<<16,(C_ODD-12)<<16
	dc	(C_PAIR-21)<<16,(C_ODD-18)<<16,(C_PAIR-28)<<16

; ---- The mask's place --------------------------------------------------------
; It covers the outline of the model and that of the page's last picture, so
; that it also knows what has to become black: X:xword the first word, X:kcols
; words a row, X:xrows rows at a time from X:ktop up to X:xend, all in eights.
outline
	move	#>xproj,r0
	jsr	>limits
	move	x:<kmargin,x0		; 1/64 of a pixel for the edges' rounding
	sub	x0,a	#>0,x1
	tmi	x1,a
	add	x0,b	#>SCREEN_W*4096-1,x0
	cmp	x0,b	#BANDS,n1
	tgt	x0,b
	move	x:>xpage,r1
	move	x:<k12,y1
	move	(r1)+n1
	jsr	>both
	move	x:<k24th,y0
	mpy	x0,y1,a
	move	a1,x0
	mpy	x0,y0,a	x1,x0		; A1 = first word
	mpy	x0,y1,b	a1,x:>xword
	move	b1,x0
	mpy	x0,y0,b	#>1,x1
	add	x1,b	a1,x0		; B1 = the one after the last
	move	b1,b
	sub	x0,b	b1,a
	move	b1,x:<kcols
	move	#>COLS,x0
	cmp	x0,a	#>0,x1
	jlt	>outline_whole
	move	#>$0000ff,x1
outline_whole
	move	x1,x:>xspare
	move	x:<kxinv,r0
	move	x:<kcols,n0
	move	#>MASKW-1,x0
	move	x:(r0+n0),y0
	mpy	x0,y0,a	#>$fffff8,x0
	and	x0,a	#>xproj+1,r0
	move	a1,x:>xrows
	jsr	>limits
	tst	a	#>0,x1
	tmi	x1,a
	move	#>SCREEN_H*4096,x0
	cmp	x0,b	x:<k12,y1
	tgt	x0,b
	jsr	>both
	mpy	x0,y1,a	#>$fffff8,x0
	and	x0,a	#>7,y0
	move	a1,x:<ktop
	mpy	x1,y1,b
	add	y0,b
	and	x0,b	#>8,x0
	cmp	a,b
	jgt	>outline_rows
	tfr	a,b
	add	x0,b
outline_rows
	move	b1,x:>xend
	rts

; Least and greatest of all vertices' coordinate X:(R0)
limits
	move	#4,n0
	move	#>$7fffff,a
	move	#>$800000,b
	move	x:(r0)+n0,x0
	do	#N_VERT/2,limits_end
	cmp	x0,a
	tgt	x0,a
	cmp	x0,b	x:(r0)+n0,x1
	tlt	x0,b
	cmp	x1,a
	tgt	x1,a
	cmp	x1,b	x:(r0)+n0,x0
	tlt	x1,b
limits_end
	rts

; A to B is this picture's, X:(R1)+ the last one's: remember the one, X0 to X1
; is the least and the greatest of both.
both
	move	x:(r1),x0
	move	a1,x:(r1)+
	move	x:(r1),x1
	move	b1,x:(r1)+
	cmp	x0,a
	tgt	x0,a
	cmp	x1,b
	tlt	x1,b
	cmp	a,b
	jge	>both_some
	clr	a
	clr	b			; there is nothing at all
both_some
	move	a1,x0
	move	b1,x1
	rts

	TARGETS	target

; Are its texels at least two pixels wide?
pair_test
	jset	#F_HOLE,x:<flags,pair_no
	move	y:<dudx,a
	abs	a	y:<dvdx,b
	abs	b	#>128,x0
	cmp	x0,a
	jgt	>pair_no
	cmp	x0,b
	jgt	>pair_no
	bset	#F_PAIR,x:<flags
pair_no
	rts

; A run in pairs: X1 = its first column, R4 and B1 = U and V there, Y1 = pixels.
; A pair has the texel of its middle.
run_pairs
	move	#>PAIRS,a
	cmp	y1,a	x:<k16,y0
	jlt	>pairs_long
	tfr	y1,a	#>pair_code-HIGH,x0
	add	x0,a
	move	a1,r0
	mpy	x1,y0,a	b1,x1
	mpy	x1,y0,b	a0,x0
	move	b0,b			; V<<16
	move	x:(r0),a
	or	x0,a
	move	a1,x:(r3)+
	move	x:<kv,y0
	jclr	#0,y1,pairs_even
	jsr	>pair_odd
pairs_even
	move	y:<dudx,a		; half a pixel on
	asr	a	r4,x1
	add	x1,a
	move	a1,r4
	move	y:<dvdx8,a
	asr	a
	add	a,b	y1,a
	lsr	a	y:<dudx,x0
	jeq	>pairs_done
	move	a1,y1
	tfr	x0,a	y:<dvdx8,x0
	asl	a
	move	a1,n4			; two pixels a step
	tfr	x0,a
	asl	a
	move	a1,x0
	do	y1,pairs_out
	tfr	b,a	r4,x1
	and	y0,a	(r4)+n4
	or	x1,a
	add	x0,b	a1,x:(r3)+
pairs_out
	move	y:<dudx,n4
pairs_done
	rts
pair_odd				; one pixel: B = V<<16, Y0 = $FF0000
	tfr	b,a	r4,x1
	and	y0,a	(r4)+n4
	or	x1,a	y:<dvdx8,x0
	add	x0,b	a1,x:(r3)+
	rts
pairs_long
	tfr	b,a			; keeps V
	jsclr	#F_STEP,x:<flags,steps_out
	move	x:<k16,y0
	mpy	x1,y0,b	#>C_LONG2<<16,x0
	move	b0,b
	or	x0,b	a1,x1
	move	b1,x:(r3)+
	tfr	y1,b	#>1,x0
	and	x0,b			; 1 if a pixel comes first
	asl	b
	sub	y1,b
	move	b1,x0
	mpy	x0,y0,b
	move	b0,x:(r3)+		; less that, -2 * pairs
	mpy	x1,y0,b	x:<kv,y0
	move	b0,b
	jclr	#0,y1,pairs_steps
	jsr	>pair_odd
pairs_steps
	move	y:<dudx,a
	asr	a	r4,x1
	add	x1,a
	move	a1,r4
	move	y:<dvdx8,a
	asr	a
	add	a,b	x:<k8,y0	; V<<16
	move	b1,x0
	mpy	x0,y0,b
	jmp	<long_uv

; What of this slice was drawn on the page and is free now becomes black.  From
; the last row up, for each row spoils the word behind its last one.
; Y:us = the row, Y:vs = its place << 8, Y:h1 = first column, Y:h2 = the one
; after the last, both at a word's edge.
slice_fill
	move	x:<k240,a
	asr	a	x:>xpage,x0
	asr	a
	asr	a	#>1,x1
	add	x0,a	x1,x0
	sub	x1,a
	move	a1,r5
	move	x:<k240,a
	sub	x0,a	#>20480,y0
	move	a1,x0
	mpy	x0,y0,b	x:<kcols,y0
	mpy	x0,y0,a	b0,y:<vs
	asr	a	x:<kmap,x0
	move	a0,a
	add	x0,a	x:>xword,x0
	add	x0,a	x:<ktop,x0
	move	a1,y:<us
	move	x:<k240,a
	sub	x0,a
	lsr	a
	lsr	a
	lsr	a
	do	a1,fill_end
	move	x:(r5)-,x0		; first word << 12 | the one after the last
	tfr	x0,b	#>$000fff,x1
	and	x1,b	x:<k12,y0
	jeq	>fill_none
	mpy	x0,y0,a	#>12,y0
	move	a1,x0
	mpy	x0,y0,a	b1,x1
	move	a0,y:<h1
	mpy	x1,y0,a	x:>xword,y1
	move	a0,y:<h2
	tfr	x0,a
	sub	y1,a
	sub	y1,b	a1,n1
	move	b1,n2
	move	y:<us,r6
	move	y:<vs,x0
	move	x0,y:<etl
	do	#8,fill_rows
	move	#>0,x1
	jsr	<ring_wait		; the ring must not run dry
	move	r6,r2
	move	r6,r1
	move	#>$555555,x0		; ends every search
	move	x0,y:(r2+n2)
	move	(r1)+n1
	move	y:<h1,r0
	move	#24,n0
fill_covered				; find a free pixel
	move	y:(r1)+,a
	tst	a	(r0)+n0
	jeq	>fill_covered
	move	r0,r2			; R2 = first column of the next word
	move	(r0)-n0
fill_bit
	lsl	a	(r0)+
	jcc	>fill_bit
	move	r0,b
	move	y:<h2,x0
	cmp	x0,b
	jgt	>fill_next
	move	r0,y:<efl		; first one + 1
fill_length				; and how many there are
	lsl	a	(r0)+
	jcs	>fill_length
	move	r2,x0
	move	r0,b
	sub	x0,b
	jle	>fill_emit
	move	r2,r0
	move	#>$ffffff,x0
fill_free
	move	y:(r1)+,a
	cmp	x0,a	(r0)+n0
	jeq	>fill_free
	move	r0,r2
	move	(r0)-n0
fill_bit2
	lsl	a	(r0)+
	jcs	>fill_bit2
fill_emit
	move	a1,y:<efx
	move	#>4,x1
	jsr	<ring_wait
	move	y:<efl,a
	move	#>1,x1
	sub	x1,a	#>32,y1
	move	a1,x0
	mpy	x0,y1,a	y:<etl,x0
	move	a0,a
	add	x0,a	#>$0000c0,x0	; place << 8 | (column & 3) << 6
	tfr	a,b	x:<k16,y1
	and	x0,b
	asl	b
	asl	b	#>C_FILL<<16,x0
	or	x0,b	y:<efl,x0
	move	b1,x:(r3)+
	move	r0,b
	sub	x0,b	a1,x:(r3)+
	move	b1,x0
	mpy	x0,y1,b	y:<efx,a
	tst	a	b0,x:(r3)+
	jne	>fill_bit
	move	r2,r0
	jmp	>fill_covered
fill_next
	move	y:<etl,a		; the row above
	move	#>160*256,x0
	sub	x0,a	x:<kcols,n6
	move	a1,y:<etl
	move	(r6)-n6
fill_rows
	nop
fill_none
	move	x:<kcols,a		; the band above
	asl	a
	asl	a
	asl	a	y:<us,b
	sub	a,b	#>8*160*256,x0
	move	y:<vs,a
	sub	x0,a	b1,y:<us
	move	a1,y:<vs
fill_end
	rts

; The picture is complete: its bands take the place of the page's last ones.
keep_bands
	move	x:>xpage,r1
	move	#>xbands,r0
	move	#>2048,y0
	move	x:(r0)+,x0
	do	#BANDS,keep_end
	mpy	x0,y0,a	x:(r0)+,x1
	move	a0,a
	add	x1,a	x:(r0)+,x0
	move	a1,x:(r1)+
keep_end
	move	#4,n1
	nop
	move	(r1)+n1
	move	r1,a
	move	#>xbefore+3*KEPT,x0
	cmp	x0,a	#>xbefore,x0
	tge	x0,a
	move	a1,x:>xpage
	rts
	ENDIF

	IF	SCHOOL
	include	'manta.asm'
	ENDIF

	IF	PORT
	include	'gte.asm'
	ENDIF

	end
