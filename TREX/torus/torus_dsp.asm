; -----------------------------------------------------------------------------
; Torus demo: the DSP turns textures of 16 colours into 68030 code
;
; Counterpart of torus.s; OPTIMIZATION.md section 3.23 has the results, and
; tools/make_torus_demo.py the tables and a model of this program's arithmetic.
;
; Four textures of 96 x 96 texels lie in X memory, 4 bits a texel, six to a
; word.  For every face the program sends, 16 bits at a time over the SSI, the
; instructions that draw it:
;
;   movem.l palette,d0-d7/a0-a5    if it is not the last face's: a texture at a
;                                  light level, each colour twice in a long
;   lea     d16(a6),a6             to the span (lea xxx.l,a6 if it is far)
;   move.w  Rn,(a6)+               a pixel
;   move.l  Rn,(a6)+               two pixels of the same colour
;
; and rts behind the last one.  The first unit of a picture is padding, FLUSH
; units of nop push the rts out of the DMA's FIFO.
;
; Faces come from back to front: buckets of equal depth, no hidden surfaces.
;
; Commands (first host word):
;   0 PING                       -> $505331
;   1 LOADX addr,count,words    2 LOADY addr,count,words
;   3 PICTURE  9 matrix words (rows z, x, y), 3 of the light in the model's
;              space, 2 scales, address of the page, address of the palettes;
;              the code over the SSI, then -> its units, FLUSH not counted, and what
;              the faces cover: left and right end * 512, first row, last one + 1
;
; X:0      colour -> move.l (a unit)                Y:0    -> move.w
; X:$40    texel column -> word of the row * 96     Y:$40  -> factor for the shift
;                                                   Y:$b0  colours of a span
; X:$200   depth buckets                            Y:$200 = P:$200, the program
; X:$800   1/width in 1/16 of a pixel
; X:$1000  transmit ring                            Y:$c00 vertices, then faces
; X:$1800  textures                                 (link, 4 corners, normal,
; X:$3000  corners on the screen: x, y, z;          texture, palette, u, v)
;          edges of a face                          X:$3ea9 TOS's loader: not touched
;
; x is in 1/512 of a pixel, so its upper bits are, 8 bits further up, a distance in
; bytes; y is in 1/4096.  u and v are in 1/65536 of 160 texels and start at 64, so
; the column is at once its address in the table.
; -----------------------------------------------------------------------------
	include	'ioequ.inc'
	include	'torus.inc'		; NVERT, NFACE, TILE_U, TILE_V, K_Z, K_NEAR,
					; LEVEL_SPAN, LEVEL_MIN, MOST (pixels of a span)

RING	equ	2048
PIECE	equ	256			; units between two looks at the ring
ROOM	equ	PIECE+16		; and with a palette and a lea before them
MARGIN	equ	288			; units that stay in the ring: more than it can
					; lose until the next look
FLUSH	equ	33
FAR	equ	61			; rows that lea d16(a6),a6 reaches for sure
XHEAD	equ	$0200
HEAD0	equ	448			; first bucket and number of them
HEADS	equ	544
XINV	equ	$0800
XRING	equ	$1000
XSV	equ	$3000
XEDGE	equ	XSV+3*NVERT
YBASE	equ	$0c00
YFACE	equ	YBASE+3*NVERT
RECORD	equ	12
COLUMN	equ	$40
ROW	equ	$b0

WAITTX	macro
	jclr	#m_tde,x:<<m_sr,*
	endm
GETW	macro	dst
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,dst
	endm

	org	x:$10
mat	ds	9			; what the host sends with a picture
light	ds	3
kx	ds	1
ky	ds	1
page	ds	1
palette	ds	1
konst					; constants, from P memory
k2048	ds	1
k128	ds	1
k32	ds	1
k3	ds	1
k255	ds	1
kmask	ds	1
k511	ds	1
kwidth	ds	1
k8192	ds	1
kcount	ds	1
kuv	ds	1
kspan	ds	1
klevel	ds	1
kinv	ds	1
klea	ds	1
kring	ds	1
kmargin	ds	1
kroom	ds	1
kvert	ds	1
kedge	ds	1
konst_end
texture	ds	1
last	ds	1			; palette in the registers
pos	ds	1			; where a6 is, and the row's start: address * 256,
line	ds	1			; so the upper 16 bits of a difference are d16
seen	ds	1			; row of the last span, as an address in the edges
pages	ds	1			; page * 256

	org	y:$10
konsty
kzoff	ds	1
knear	ds	1
kcx	ds	1
kcy	ds	1
k1024	ds	1
kfar	ds	1
kpiece	ds	1
kleast	ds	1
kmost	ds	1
konsty_end
node	ds	1
mark	ds	1			; ring_wait: units counted up to here
total	ds	1
where	ds	1			; row of a6 * 6
where0	ds	1
left	ds	1			; of all faces drawn: 1/512 of a pixel
right	ds	1
	org	y:$20
corners	ds	20			; row, y, x, u, v of each; modulo 20
top	ds	1
rows	ds	1
rows2	ds	1
dt	ds	1
ending	ds	1
count	ds	1
piece	ds	1
upper	ds	1			; and rows
lower	ds	1

	org	l:$3e
round	ds	1			; so that a multiplication by 2048 gives the
					; first pixel centre

	org	p:$0
	jmp	<main
	org	p:$10			; SSI transmitter empty
	movep	x:(r7)+,x:<<m_tx
	nop
	movep	x:(r7)+,x:<<m_tx	; the same after an underrun
	nop

	org	p:$40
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
	jmp	<cmd_picture

cmd_ping
	jclr	#m_htde,x:<<m_hsr,*
	movep	#$505331,x:<<m_htx
	jmp	<main_loop
cmd_loadx
	GETW	r0
	GETW	x0
	do	x0,loadx_end
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x:(r0)+
loadx_end
	jmp	<main_loop
cmd_loady
	GETW	r0
	GETW	x0
	do	x0,loady_end
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,y:(r0)+
loady_end
	jmp	<main_loop
cmd_picture
	jmp	>picture

; -----------------------------------------------------------------------------
; Transmit ring.  The SSI interrupt sends a unit whenever the transmitter is
; free.  A fast interrupt cannot test for the end, so the sender is off while
; fewer than MARGIN units are left.  R3 writes, R7 reads, both modulo RING.
; Counts what has been written and waits until ROOM units are free.
; Changes a, x0.
; -----------------------------------------------------------------------------
ring_wait
	move	r3,a
	move	y:<mark,x0
	sub	x0,a	x:<kring,x0
	and	x0,a	y:<total,x0
	add	x0,a	r3,y:<mark
	move	a1,y:<total
ring_look
	move	r3,a
	move	r7,x0
	sub	x0,a	x:<kring,x0
	and	x0,a	x:<kmargin,x0
	move	a1,a
	cmp	x0,a	x:<kroom,x0
	jlt	<ring_low
	bset	#14,x:<<m_crb
	cmp	x0,a
	jgt	<ring_look
	rts
ring_low
	bclr	#14,x:<<m_crb
	rts

; Address X0 as two units.  Changes a, x, y0.
address
	move	x:<k128,y0
	mpy	x0,y0,a	x:<k255,x0
	and	x0,a	a0,x1
	move	a1,x0
	mpy	x0,y0,a
	move	a0,x:(r3)+
	move	x1,x:(r3)+
	rts

; ---- A face -----------------------------------------------------------------
face_next
	move	y:<node,a
	tst	a	a1,r6
	jeq	<face_last
	move	#corners,r4
	move	y:(r6)+,x0
	move	x0,y:<node
	move	#3,n4
	move	x:<kvert,n0
	move	x:<k2048,y0
	do	#4,corner_end
	move	y:(r6)+,r0
	move	l:<round,b
	move	x:(r0)+n0,x0		; x
	move	x:(r0),y1		; y
	mac	y1,y0,b
	move	b1,y:(r4)+		; first row below it
	move	y1,y:(r4)+
	move	x0,y:(r4)+n4
corner_end

	; Light: cosine -> level -> palette
	move	#light,r2
	clr	b
	move	x:(r2)+,x0	y:(r6)+,y0
	mpy	x0,y0,a	x:(r2)+,x0	y:(r6)+,y0
	mac	x0,y0,a	x:(r2)+,x0	y:(r6)+,y0
	mac	x0,y0,a	x:<kspan,y0
	tmi	b,a
	move	a1,x0
	move	x:<klevel,b
	mac	x0,y0,b	x:<k32,y0
	move	b1,x0
	mpy	x0,y0,b	y:(r6)+,x1
	move	b0,x0
	move	x:<palette,a
	add	x0,a	x1,x:<texture
	move	y:(r6)+,x0
	add	x0,a	x:<last,x0
	cmp	x0,a	a1,x:<last
	jeq	<same_palette
	move	#>$4cf900,x0		; movem.l xxx.l,d0-d7/a0-a5
	move	x0,x:(r3)+
	move	#>$3fff00,x0
	move	x0,x:(r3)+
	move	a1,x0
	jsr	<address
same_palette

	; Texture coordinates of the corners
	move	y:(r6)+,x0
	move	y:(r6)+,x1
	move	#>TILE_U,a
	add	x0,a	#>TILE_V,b
	add	x1,b	#corners+3,r4
	move	#4,n4
	move	x0,y:(r4)+
	move	b1,y:(r4)+n4
	move	x0,y:(r4)+
	move	x1,y:(r4)+n4
	move	a1,y:(r4)+
	move	x1,y:(r4)+n4
	move	a1,y:(r4)+
	move	b1,y:(r4)+

	; Rows from A to B
	move	y:<corners,a
	tfr	a,b	y:<corners+5,x0
	cmp	x0,a	y:<corners+10,x1
	tgt	x0,a
	cmp	x0,b	y:<corners+15,y0
	tlt	x0,b
	cmp	x1,a
	tgt	x1,a
	cmp	x1,b
	tlt	x1,b
	cmp	y0,a
	tgt	y0,a
	cmp	y0,b
	tlt	y0,b
	move	y:<upper,x0
	cmp	x0,a	y:<lower,x1
	jge	<not_upper
	move	a1,y:<upper
not_upper
	cmp	x1,b	a1,y:<top
	jle	<not_lower
	move	b1,y:<lower
not_lower
	sub	a,b
	jeq	<face_next
	move	b1,y:<rows

	; How wide it is.  A face of more than PIECE units goes in pieces of three
	; rows: at most MOST pixels, two units of lea and four to spare in each.
	move	y:<corners+2,a
	tfr	a,b	y:<corners+7,x0
	cmp	x0,a	y:<corners+12,x1
	tgt	x0,a
	cmp	x0,b	y:<corners+17,y0
	tlt	x0,b
	cmp	x1,a
	tgt	x1,a
	cmp	x1,b
	tlt	x1,b
	cmp	y0,a
	tgt	y0,a
	cmp	y0,b
	tlt	y0,b
	move	y:<left,x0
	cmp	x0,a	y:<right,x1
	jge	<not_left
	move	a1,y:<left
not_left
	cmp	x1,b
	jle	<not_right
	move	b1,y:<right
not_right
	sub	a,b	y:<kmost,x1
	cmp	x1,b	y:<rows,y0
	jgt	<face_next		; no room for it in Y:ROW
	move	y:<kleast,x0
	add	x0,b	y:<kpiece,x0
	move	b,x1
	mpy	x1,y0,a	y0,b
	move	a0,a
	cmp	x0,a	x:<k3,x0
	tgt	x0,b
	move	b1,y:<piece

	; Edges.  Seen from the front the corners run clockwise: an edge that
	; leads down is a right one.  Each row gets x, u, v left and right.
	move	#corners,r1
	move	#corners+5,r2
	move	#5,n1
	move	#5,n2
	move	#19,m1
	move	#19,m2
	move	#4,n0
	move	#>-2,n4
	do	#4,edge_end
	move	y:(r1),x0
	move	y:(r2),a
	cmp	x0,a	x:<kedge,b
	jeq	<edge_next
	jgt	<edge_right
	move	a1,x1			; leads up: turn it round
	tfr	x0,a	x1,x0
	move	r2,r4
	move	r1,r5
	jmp	<edge_go
edge_right
	move	x:<k3,x1
	add	x1,b	r1,r4
	move	r2,r5
edge_go					; X0 first row, A last one + 1
	sub	x0,a	y:<top,x1
	move	a1,y:<rows2
	tfr	x0,a	x:<k3,y0
	sub	x1,a	x:<k2048,y1
	move	a1,x1
	mpy	x1,y0,a	(r4)+
	move	a0,x1
	add	x1,b	(r5)+
	move	b1,r0
	mpy	x0,y1,a	y:(r4)+,x1
	move	a0,a
	add	y1,a	y:(r5)+,b
	sub	x1,a			; how far the first centre is below the
	sub	x1,b	y:<rows2,x0	; upper corner, and the lower corner
	move	b,y0
	tfr	x0,b	a1,x1
	lsr	b	y1,a
	jeq	<edge_one
	asl	a			; a row's part of the edge,
	andi	#$fe,ccr
	rep	#24
	div	y0,a
	move	a0,x0
	move	x0,y:<dt
	move	y:<k1024,y1
	mpy	x1,y1,a			; and the first centre's
	move	a0,x1
	mpy	x1,x0,a
	move	a1,y0
edge_part
	move	y:(r5)+,a
	move	y:(r4)+,x0
	sub	x0,a	y:(r5)+,b
	move	y:(r4)+,x1
	sub	x1,b	a,x0
	move	y:(r5)+,a
	move	y:(r4)+n4,y1
	sub	y1,a	b,x1
	move	a,y1
	move	y:(r4)+,a
	do	y:<rows2,edge_rows
	mac	x0,y0,a	y:(r4)+,b
	mac	x1,y0,b	a,x:(r0)+	y:(r4)+n4,a
	mac	y1,y0,a	b,x:(r0)+
	tfr	y0,b	a,x:(r0)+n0	y:(r4)+,a
	move	y:<dt,y0
	add	y0,b
	move	b,y0
edge_rows
edge_next
	move	(r1)+n1
	move	(r2)+n2
edge_end
	move	#>-1,m1
	move	m1,m2

	; ---- Spans.  Each begins with lea d16(a6),a6.  If some row of the face may
	; be out of its reach, lea xxx.l,a6 to the face's first row goes before.
	move	y:<top,x0
	move	#$01,y0			; $010000
	mpy	x0,y0,a	x:<pages,b
	move	a0,x1
	add	x1,b	x:<k3,y0
	mpy	x0,y0,a	b1,x:<line
	move	a0,a
	tfr	a,b	x:<kedge,x1
	sub	x1,a	y:<where,x1
	sub	x1,b	a1,y:<where0
	move	y:<rows,x1		; the farthest row is the first one or, if
	mpy	x1,y0,a			; the face lies below, the last one
	move	a0,x1
	clr	a
	tst	b
	tpl	x1,a
	abs	b	y:<kfar,x1
	add	a,b
	cmp	x1,b	#0,x1
	move	x1,x:<seen
	jgt	<face_far
face_near
	move	#3,n0
	move	x:<kedge,r0
piece_next
	jsr	<ring_wait
	do	y:<piece,row_end
	move	x:<k255,y1
	move	x:(r0)+n0,a
	add	y1,a	x:(r0)-n0,b
	add	y1,b	a,x0
	move	x:<kmask,y0
	and	y0,a	b,y1
	and	y0,b	a1,x1		; X1 first pixel, ending the one after the
	sub	x1,b	b1,y:<ending	; last, * 512
	jle	<row_none
	move	b1,y:<count
	tfr	y1,b	x:<kwidth,y1
	sub	x0,b
	sub	x0,a	b,x0
	move	x:<kinv,b
	mac	x0,y1,b	x:<k511,x0
	add	x0,a	b1,r2
	move	x:<line,b
	add	x1,b	x:<pos,x0
	sub	x0,b	x:<klea,x1
	move	x1,x:(r3)+		; lea d16(a6),a6
	move	b1,x:(r3)+
	move	x:<line,b
	move	y:<ending,x0
	add	x0,b	x:(r2),y0	; Y0 = 1/width
	move	b1,x:<pos
	move	a1,x0
	move	x:<k8192,y1
	mpy	x0,y1,a	(r0)+
	move	a0,y1			; Y1 = from the edge to the first centre
	move	r0,x:<seen
	move	x:(r0)+n0,x0
	move	x:(r0)-,a
	sub	x0,a	(r0)-
	move	a,x1
	mpy	x1,y0,a
	tfr	x0,b	a1,x1
	mac	x1,y1,b	x1,n4
	move	b1,r4			; u, and its step
	move	x:(r0)+n0,x0
	move	x:(r0)+,a
	sub	x0,a
	move	a,x1
	mpy	x1,y0,a
	tfr	x0,b	a1,x1
	mac	x1,y1,b	x1,n5
	move	b1,r5			; v
	move	y:<count,x0
	move	x:<kcount,y1
	mpy	x0,y1,a	x:<kuv,y0
	move	a1,y:<count		; pixels

	; Colours of the span.  The multiplication brings the texel down to bits
	; 0 to 3; for the first of a word it is one by -1, so that lies negated.
	move	#ROW,r6
	move	x:<texture,y1
	move	r4,x0
	do	a1,texel_end
	mpy	x0,y0,a	r5,x1
	mpy	x1,y0,b	a1,r1
	add	y1,b	(r5)+n5
	move	l:(r1),x
	add	x1,b	(r4)+n4
	move	b1,r2
	nop
	move	x:(r2),x1
	mpy	x1,x0,a	n3,x1
	and	x1,a	r4,x0
	move	a1,y:(r6)+
texel_end

	; Instructions.  A second pixel of the same colour turns the last move.w
	; into a move.l; the ring's margin keeps that one from being sent yet.
	move	#ROW,r5
	move	#$ff,a			; no colour
	move	y:(r5)+,y0
	do	y:<count,pixel_end
	cmp	y0,a	y0,r2
	jeq	<pixel_pair
	tfr	y0,a	y:(r2),x1
pixel_put
	move	x1,x:(r3)+	y:(r5)+,y0
pixel_end
row_next
	move	x:<line,a
	move	#$02,x0			; $020000: 512 bytes
	add	x0,a
	move	a1,x:<line
row_end
	move	y:<rows,a
	move	y:<piece,x0
	sub	x0,a
	jgt	<piece_more
	move	x:<seen,a		; the row a6 is in, if there was any
	tst	a	y:<where0,x0
	jeq	<face_next
	add	x0,a
	move	a1,y:<where
	jmp	<face_next

piece_more
	tfr	x0,b	a1,y:<rows
	cmp	x0,a
	tlt	a,b
	move	b1,y:<piece
	jmp	<piece_next
pixel_pair
	move	x:(r2),x1
	move	#$ff,a
	move	(r3)-
	jmp	<pixel_put
row_none
	move	(r0)+n0
	move	(r0)+n0
	jmp	<row_next
edge_one				; an edge of one row
	tfr	x1,a
	andi	#$fe,ccr
	rep	#24
	div	y0,a
	move	a0,y0
	jmp	<edge_part
face_far
	move	#>$4df900,x1		; lea xxx.l,a6
	move	x1,x:(r3)+
	move	x:<k128,y0
	mpy	x0,y0,a	x:<page,b
	asl	a	x:<line,x1
	move	a0,x0
	add	x0,b	x1,x:<pos
	move	x:<kedge,x1		; a6 is in the first row now, even if the face
	move	x1,x:<seen		; turns out to have no pixel
	move	b1,x0
	jsr	<address
	jmp	<face_near
face_last
	jmp	>picture_end

; =============================================================================
; The rest lies in external memory, where a fetch and a data access take turns
; =============================================================================
	org	p:$200
constants
	dc	2048,128,32,3,255,$fffe00,511
	dc	$040000			; width -> 1/16 of a pixel
	dc	8192
	dc	16384			; 1/512 -> pixels
	dc	160*128			; u, v -> column and row
	dc	LEVEL_SPAN,LEVEL_MIN
	dc	XINV,$4dee00,RING-1,MARGIN,RING-24-ROOM,NVERT,XEDGE
constantsy
	dc	K_Z,K_NEAR
	dc	128*512,120*4096	; the middle
	dc	1024
	dc	6*FAR+1			; (see where: one more than the row * 6)
	dc	PIECE*1024,2048,(MOST-1)*512

picture
	move	#mat,r0
	do	#16,picture_words
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x:(r0)+
picture_words
	move	#>constants,r4
	move	#konst,r0
	do	#konst_end-konst,konst_copied
	movem	p:(r4)+,x0
	move	x0,x:(r0)+
konst_copied
	move	#konsty,r0
	do	#konsty_end-konsty,konsty_copied
	movem	p:(r4)+,x0
	move	x0,y:(r0)+
konsty_copied
	clr	a	#>$7ff000,x0
	move	a,x:<round
	move	x0,y:<round

	; ---- Corners on the screen
	move	#mat,r1
	move	#8,m1
	move	#>YBASE,r4
	move	#>-2,n4
	move	#>XSV,r0
	move	#>XSV+NVERT,r2
	move	#>XSV+2*NVERT,r5
	do	#NVERT,corners_end
	move	x:(r1)+,x0	y:(r4)+,y0
	move	y:<kzoff,a
	mac	x0,y0,a	x:(r1)+,x0	y:(r4)+,y0
	mac	x0,y0,a	x:(r1)+,x0	y:(r4)+n4,y0
	mac	x0,y0,a	x:(r1)+,x0	y:(r4)+,y0
	mpy	x0,y0,b	x:(r1)+,x0	y:(r4)+,y0
	mac	x0,y0,b	x:(r1)+,x0	y:(r4)+n4,y0
	mac	x0,y0,b	a1,x:(r5)+
	move	a1,x1
	move	y:<knear,a
	andi	#$fe,ccr
	rep	#24
	div	x1,a
	move	a0,y1			; near / z
	move	b1,x0
	mpy	x0,y1,a	x:<kx,y0
	move	y:<kcx,b
	move	a1,x0
	mac	x0,y0,b
	move	b1,x:(r0)+
	move	x:(r1)+,x0	y:(r4)+,y0
	mpy	x0,y0,b	x:(r1)+,x0	y:(r4)+,y0
	mac	x0,y0,b	x:(r1)+,x0	y:(r4)+,y0
	mac	x0,y0,b	x:<ky,y0
	move	b1,x0
	mpy	x0,y1,a	y:<kcy,b
	move	a1,x0
	mac	x0,y0,b
	move	b1,x:(r2)+
corners_end
	move	#>-1,m1

	; ---- Front faces, into buckets of equal depth
	move	#>XHEAD+HEAD0,r0
	clr	a
	rep	#HEADS
	move	a,x:(r0)+
	move	#>-1,m3
	move	#>YFACE+1,r6
	move	#9,n6
	move	#>YFACE,r3
	move	#RECORD,n3
	move	#>NVERT,n0
	move	n0,n1
	move	n0,n2
	move	n0,n5
	do	#NFACE,cull_end
	move	y:(r6)+,r0
	move	y:(r6)+,r1
	move	y:(r6)+,r2
	move	y:(r6)+n6,r5
	move	x:(r2)+n2,a
	move	x:(r0)+n0,x0
	sub	x0,a	x:(r5)+n5,b
	move	x:(r1)+n1,x0
	sub	x0,b	a,y0
	move	b,y1
	move	x:(r2)+n2,a
	move	x:(r0)+n0,x0
	sub	x0,a	x:(r5),b
	move	x:(r1),x0
	sub	x0,b	a,x0
	move	b,x1
	mpy	x1,y0,a
	mac	-x0,y1,a
	jle	<cull_next
	move	x:(r0),a		; the depth of two opposite corners
	move	x:(r2),x0
	add	x0,a	y:<k1024,y0
	asr	a	#>XHEAD,b
	move	a1,x0
	mac	x0,y0,b
	move	b1,r4
	nop
	move	x:(r4),x0
	move	r3,x:(r4)
	move	x0,y:(r3)
cull_next
	move	(r3)+n3
cull_end

	; One chain out of all, farthest first
	clr	a	#>node,r5
	move	a,y:<node
	move	#>XHEAD+HEAD0+HEADS-1,r1
	do	#HEADS,chain_end
	move	x:(r1)-,a
	tst	a	a1,r4
	jeq	<chain_next
	move	r4,y:(r5)
chain_walk
	move	y:(r4),a
	move	r4,r5
	tst	a	a1,r4
	jne	<chain_walk
chain_next
	nop
chain_end

	; ---- The code
	move	#>XRING,r3
	move	r3,r7
	move	r3,y:<mark
	move	#>RING-1,m3
	move	m3,m7
	move	#15,n3
	clr	a	#>1,x0
	move	x0,y:<total		; the padding
	move	a,x:<last
	move	a,x:<pos
	move	a,y:<right
	move	a,y:<lower
	move	#>$7fffff,x0
	move	x0,y:<left
	move	x0,y:<upper
	move	#>-10000,x0
	move	x0,y:<where		; far from anything
	move	x:<page,x0
	move	x:<k128,y0
	mpy	x0,y0,a
	move	a0,x:<pages
	WAITTX
	movep	#0,x:<<m_tx
	jmp	<face_next

picture_end
	jsr	<ring_wait
	move	#>$4e7500,x0		; rts
	move	x0,x:(r3)+
	move	#>1,x0
	move	y:<total,a
	add	x0,a	#>$4e7100,x0	; nop
	move	a1,x1
	rep	#FLUSH
	move	x0,x:(r3)+
	bset	#14,x:<<m_crb
picture_drain
	move	r7,a
	move	r3,x0
	cmp	x0,a
	jne	<picture_drain
	bclr	#14,x:<<m_crb
	WAITTX
	jclr	#m_htde,x:<<m_hsr,*
	movep	x1,x:<<m_htx		; units, with the padding and the rts
	jclr	#m_htde,x:<<m_hsr,*
	movep	y:<left,x:<<m_htx
	jclr	#m_htde,x:<<m_hsr,*
	movep	y:<right,x:<<m_htx
	jclr	#m_htde,x:<<m_hsr,*
	movep	y:<upper,x:<<m_htx
	jclr	#m_htde,x:<<m_hsr,*
	movep	y:<lower,x:<<m_htx
	jmp	<main_loop

	end
