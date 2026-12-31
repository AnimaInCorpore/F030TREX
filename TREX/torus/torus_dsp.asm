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
; PAIR_STREAM instead sends two-word commands to resident 68030 code.
; A span carries a byte offset into draw_pairs and an absolute pixel index,
; then colour pairs (left + 16 * right) and a single if the count is odd.
; PAIR_PAL changes palettes. PAIR_PAL+2 ends with the same $4e75 marker.
; HIRES has 640 x 240 pixels, more than 16 bits count.  There the index is from a base
; row that PAIR_BASE moves (its argument is row * 160, 8 bytes each).
; SHIP inserts first and past byte offsets for all 240 rows between
; PAIR_PAL+2 and $4e75. X:$600..$7df holds them in subpixels.
; X:0 and Y:0 hold shifted nibbles, Y:$a0..$ee holds span entry offsets (HIRES: up to
; $130 or, for the X-wing, $148; from $100 on in external memory).
;
; Faces come from back to front: buckets of equal depth, no hidden surfaces.
;
; Commands (first host word):
;   0 PING                       -> $505331
;   1 LOADX addr,count,words    2 LOADY addr,count,words
;   3 PICTURE  9 matrix words (rows z, x, y), 3 of the light in the model's
;              space, 2 scales, address of the page, address of the palettes;
;              SHIP uses the two address slots for biased screen x and screen y.
;              the code over the SSI, then -> its units, FLUSH not counted
;
; X:0      colour -> move.l (a unit)                Y:0    -> move.w
; X:$40    texel column -> word of the row * 96     Y:$40  -> factor for the shift
; X:$200   depth buckets                            Y:$200 = P:$200, the program
; X:$800   1/width in 1/16 of a pixel (HIRES: 1/8)
; X:$1000  transmit ring                            Y:$c00 vertices, then faces
; X:$1800  textures                                 (link, 4 corners, normal,
; X:$3000  corners on the screen: x, y, z;          texture, palette, u, v; SHIP
;          edges of a face                          has no palette, but the tile's
; X:$3ea9  TOS's loader: not touched                size after u and v, < 0 flips it)
;
; RECORD = 15, the X-wing: after the corners XHEAD + an offset to the face's depth, for a
; better order, and at the end U of the last corner. A triangle's is its first one again.
;
; x is in 1/512 of a pixel with 255 added at projection for rounding. Its upper
; bits are a byte distance shifted left by 8. y is in 1/4096.
; u and v are in 1/65536 of 160 texels and start at 64, so
; the column is at once its address in the table.
; -----------------------------------------------------------------------------
	include	'ioequ.inc'
	include	'torus.inc'		; NVERT, NFACE, RECORD, TILE_U, TILE_V, K_Z, K_NEAR,
					; LEVEL_SPAN, LEVEL_MIN, MOST (pixels of a span),
					; HEAD0 (first depth bucket)

RING	equ	2048
PIECE	equ	256			; units between two looks at the ring
ROOM	equ	PIECE+16		; and with a palette and a lea before them
MARGIN	equ	288			; units that stay in the ring: more than it can
					; lose until the next look
FLUSH	equ	33
FAR	equ	61			; rows that lea d16(a6),a6 reaches for sure
XHEAD	equ	$0200
HEADS	equ	544			; buckets, from HEAD0 (torus.inc) on
XDIRTY	equ	$0600			; SHIP: first and past x for each scanline
XINV	equ	$0800
XRING	equ	$1000
XSV	equ	$3000
XEDGE	equ	XSV+3*NVERT
YBASE	equ	$0c00
YFACE	equ	YBASE+3*NVERT
COLUMN	equ	$40

WAITTX	macro
	jclr	#m_tde,x:<<m_sr,*
	endm
GETW	macro	dst
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,dst
	endm

; Step U/V in R4/R5. On the second sample, use the R2 address delay
; to fetch the low nibble saved by the first. A1 returns the colour.
PAIR_TEXEL macro second
	mpy	x0,y0,a	r5,x1
	mpy	x1,y0,b	a1,r1
	add	y1,b	(r5)+n5
	move	l:(r1),x
	add	x1,b	(r4)+n4
	move	b1,r2
	IF	second
	move	y:(r6),b		; first colour in bits 8..11
	ELSE
	nop
	ENDIF
	move	x:(r2),x1
	mpy	x1,x0,a	n3,x1
	and	x1,a	r4,x0
	endm

; Only the pair build has room for projection on chip.
PROJECT_VERTICES macro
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
	IF	SHIP
	move	x:<page,b		; host supplied centre, including x rounding
	ELSE
	move	y:<kcx,b
	ENDIF
	move	a1,x0
	mac	x0,y0,b
	move	b1,x:(r0)+
	move	x:(r1)+,x0	y:(r4)+,y0
	mpy	x0,y0,b	x:(r1)+,x0	y:(r4)+,y0
	mac	x0,y0,b	x:(r1)+,x0	y:(r4)+,y0
	mac	x0,y0,b	x:<ky,y0
	move	b1,x0
	IF	SHIP
	mpy	x0,y1,a	x:<palette,b
	ELSE
	mpy	x0,y1,a	y:<kcy,b
	ENDIF
	move	a1,x0
	mac	x0,y0,b
	move	b1,x:(r2)+
corners_end
	endm

	org	x:$10
mat	ds	9			; what the host sends with a picture
light	ds	3
kx	ds	1
ky	ds	1
page	ds	1
palette	ds	1
	org	x:$22			; put kcount just beyond Y:corners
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
kspan	ds	1
klevel	ds	1
kinv	ds	1
klea	ds	1
kring	ds	1
kmargin	ds	1
kroom	ds	1
kvert	ds	1
kedge	ds	1
kcount	ds	1			; L:kcount = scale, width in 1/512 pixels
konst_end
texture	ds	1			; L:texture = texture base, coordinate scale
disp	ds	1			; L:disp = lea displacement, end x
last	ds	1			; palette in the registers
pos	ds	1			; A6 between faces, row start minus A6 within a face
line	ds	1			; first row, then row past the face (both in bytes * 256)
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
kstride	equ	kfar			; HIRES: a row in a pixel index << 8
	org	y:$20
corners	ds	20			; row, y, x, u, v of each; modulo 20
count	ds	1
kuv	ds	1
ending	ds	1
top	ds	1
rows	ds	1
rows2	ds	1
dt	ds	1
piece	ds	1
	IF	kcount-mat!=count-kzoff
	FAIL	'X and Y span variables must align for L reads'
	ENDIF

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

	IF	PAIR_STREAM==0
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

	ENDIF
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
	IF	RECORD==15
	clr	b	(r6)+		; not the offset to the depth
	ELSE
	clr	b
	ENDIF
	move	x:(r2)+,x0	y:(r6)+,y0
	mpy	x0,y0,a	x:(r2)+,x0	y:(r6)+,y0
	mac	x0,y0,a	x:(r2)+,x0	y:(r6)+,y0
	mac	x0,y0,a	x:<kspan,y0
	tmi	b,a
	move	a,x0			; saturate a rounded cosine >= 1 before scaling
	move	x:<klevel,b
	mac	x0,y0,b	x:<k32,y0
	move	b1,x0
	mpy	x0,y0,b	y:(r6)+,x1
	move	b0,x0
	IF	PAIR_STREAM
	IF	SHIP
	tfr	x0,a	x1,x:<texture		; a single palette
	ELSE
	move	y:(r6)+,a
	add	x0,a	x1,x:<texture
	ENDIF
	move	x:<last,x0
	cmp	x0,a	a1,x:<last
	jeq	<same_palette
	move	#>PAIR_PAL*256,x0
	move	x0,x:(r3)+
	move	#>256,y1		; level * 64 -> level * 128 in SSI bits 23..8
	move	a1,x0
	mpy	x0,y1,a
	move	a0,x:(r3)+
	ELSE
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
	ENDIF
same_palette

	; Texture coordinates of the corners
	move	y:(r6)+,x0
	move	y:(r6)+,x1
	IF	SHIP
	move	y:(r6)+,a
	add	x0,a	y:(r6)+,b
	ELSE
	move	#>TILE_U,a
	add	x0,a	#>TILE_V,b
	ENDIF
	add	x1,b	#corners+3,r4
	move	#4,n4
	move	x0,y:(r4)+
	move	b1,y:(r4)+n4
	move	x0,y:(r4)+
	move	x1,y:(r4)+n4
	move	a1,y:(r4)+
	move	x1,y:(r4)+n4
	IF	RECORD==15
	move	y:(r6)+,a		; a triangle ends where it started
	ENDIF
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
	sub	a,b	a1,y:<top
	jeq	<face_next
	move	b1,y:<rows

	IF	PAIR_STREAM
	; Two header words and at most ceil(SPAN_LIMIT/2) per row.
	move	#>PIECE/(2+(SPAN_LIMIT+1)/2),x0
	cmp	x0,b
	tgt	x0,b
	move	b1,y:<piece
	ELSE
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
	sub	a,b	y:<kmost,x1
	cmp	x1,b	y:<rows,y0
	jgt	<face_next		; outside the bound used for pieces
	move	y:<kleast,x0
	add	x0,b	y:<kpiece,x0
	move	b,x1
	mpy	x1,y0,a	y0,b
	move	a0,a
	cmp	x0,a	x:<k3,x0
	tgt	x0,b
	move	b1,y:<piece
	ENDIF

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
	move	#dt,r5			; fetch the step beside the last MAC
	move	y:(r4)+,a
	do	y:<rows2,edge_rows
	mac	x0,y0,a	y:(r4)+,b
	mac	x1,y0,b	a,x:(r0)+	y:(r4)+n4,a
	mac	y1,y0,a	b,x:(r0)+	y:(r5),b
	add	y0,b	a,x:(r0)+n0	y:(r4)+,a
	move	b,y0
edge_rows
edge_next
	move	(r1)+n1
	move	(r2)+n2
edge_end
	move	#>-1,m1
	move	m1,m2

	IF	PAIR_STREAM
	IF	HIRES
	jsr	<face_base
	ELSE
	move	y:<top,x0
	move	#>$8000,y0		; row * 256 pixels, shifted for SSI
	mpy	x0,y0,a
	move	a0,x:<line
	IF	SHIP
	move	x0,a
	asl	a	#>XDIRTY,x1
	add	x1,a
	move	a1,r1
	ENDIF
	ENDIF
	ELSE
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
	; Carry the distance from A6 to this row, in bytes * 256.  Save the
	; address just past the rows to recover absolute A6 once per face.
	move	x:<line,b
	move	x:<pos,x0
	sub	x0,b	y:<rows,x0
	move	b1,x:<pos
	move	#$01,y0
	mpy	x0,y0,a	x:<line,b
	move	a0,x1
	add	x1,b
	move	b1,x:<line
	ENDIF
	move	#3,n0
	move	x:<kedge,r0
piece_next
	jsr	<ring_wait
	do	y:<piece,row_end
	move	x:(r0)+n0,a
	move	x:<kmask,y0
	and	y0,a	a1,x0
	move	x:(r0)-n0,b
	and	y0,b	b1,y1
	move	a1,x1			; X1 first pixel, ending the one after the
	sub	x1,b	b1,y:<ending	; last, * 512
	jle	<row_none
	move	b1,y:<count
	IF	SHIP
	move	x:(r1),b			; dirty interval of this row, in 1/512 pixels
	cmp	x1,b	y:<ending,y0
	tgt	x1,b
	move	b1,x:(r1)+
	move	x:(r1),b
	cmp	y0,b
	tlt	y0,b
	move	b1,x:(r1)+
	move	r1,n2			; R1 is scratch during texture lookup
	ENDIF
	tfr	y1,b	x:<kwidth,y1
	sub	x0,b
	sub	x0,a	b,x0
	move	x:<kinv,b
	mac	x0,y1,b	x:<k511,x0
	add	x0,a	b1,r2
	IF	PAIR_STREAM
	move	x1,b
	lsr	b	x:<line,x0	; first x * 512 -> pixel index << 8
	add	x0,b	a1,x0
	move	x:<k8192,y1
	mpy	x0,y1,a	l:<kcount,x
	move	a0,y1
	mpy	x0,x1,a	x:(r2),y0
	move	a1,r6			; keep count while setting up both UV steps
	move	(r0)+
	move	y:(r6+n6),x1
	move	x1,x:(r3)+
	move	b1,x:(r3)+
	ELSE
	move	x:<pos,b
	add	x1,b	x:<klea,x1
	move	x1,x:(r3)+		; lea d16(a6),a6
	move	b1,x:<disp		; displacement, emitted by the first pixel
	move	x:(r2),y0		; Y0 = 1/width
	move	a1,x0
	move	x:<k8192,y1
	mpy	x0,y1,a	(r0)+
	move	a0,y1			; Y1 = from the edge to the first centre
	move	r0,x:<seen
	ENDIF
	move	x:(r0)+n0,x0
	move	x:(r0)-,a
	sub	x0,a	(r0)-
	tfr	x0,b	a,x1
	mpy	x1,y0,a	x:(r0)+n0,x0
	move	a1,x1
	mac	x1,y1,b	x1,n4
	move	x:(r0)+,a
	sub	x0,a	b1,r4
	tfr	x0,b	a,x1
	mpy	x1,y0,a
	move	a1,x1
	mac	x1,y1,b	x1,n5
	IF	PAIR_STREAM
	move	r6,a
	lsr	a	b1,r5
	move	l:<texture,y
	move	r4,x0			; a one-pixel span skips DO
	jeq	<odd_tail
	do	a1,pair_end
	PAIR_TEXEL	0
	move	a1,r6
	PAIR_TEXEL	1
	move	a1,r1
	nop
	move	x:(r1),x1		; second colour in bits 12..15
	add	x1,b
	move	b1,x:(r3)+
pair_end
	jclr	#9,y:<count,row_next	; count is still in units of 1/512
odd_tail
	PAIR_TEXEL	0		; the final increments never feed another fetch
	move	a1,r1
	nop
	move	y:(r1),x1
	move	x1,x:(r3)+
row_next
	IF	SHIP
	move	n2,r1
	ENDIF
	move	x:<line,a
	IF	HIRES
	move	y:<kstride,x0
	ELSE
	move	#$01,x0
	ENDIF
	add	x0,a
	move	a1,x:<line
	ELSE
	move	b1,r5
	move	l:<kcount,x
	mpy	x0,x1,a	l:<texture,y
	move	l:<disp,b		; B0 = end x > 0, so even a displacement of
					; $3cc0 cannot compare equal to a move.w
	move	r4,x0

	; Each pixel writes the pending word, starting with the lea displacement.
	; Keep its slot in R6.  L:colour gives both opcodes: if B already holds
	; this move.w, replace it in the same slot with move.l.  A third equal
	; pixel cannot match the long.  The ring margin protects that last slot.
	do	a1,pixel_end
	mpy	x0,y0,a	r5,x1
	tfr	y1,a	a1,r1
	mac	x1,y0,a	(r5)+n5
	move	l:(r1),x		; X1 = column offset, X0 = shift factor
	add	x1,a	(r4)+n4
	move	a1,r2
	move	r3,r6
	move	x:(r2),x1
	mpy	x1,x0,a	n3,x1		; low nibble (first texel stored negated)
	and	x1,a
	move	a1,r1
	move	b1,x:(r3)+
	move	l:(r1),x
	cmp	x0,b	x0,b		; compare old B, default to the new move.w
	teq	x1,b	r6,r3		; select move.l and rewind together
	move	r4,x0
pixel_end
	move	b1,x:(r3)+
	move	y:<ending,x0
	move	#$02,a			; 512 bytes to the next row, less the end x
	sub	x0,a
row_next
	move	a1,x:<pos
	ENDIF
row_end
	move	y:<rows,a
	move	y:<piece,x0
	sub	x0,a
	jgt	<piece_more
	IF	PAIR_STREAM==0
	move	x:<line,b
	move	x:<pos,x0
	sub	x0,b
	move	b1,x:<pos
	move	x:<seen,a		; the row a6 is in, if there was any
	tst	a	y:<where0,x0
	jeq	<face_next
	add	x0,a
	move	a1,y:<where
	ENDIF
	jmp	<face_next

piece_more
	tfr	x0,b	a1,y:<rows
	cmp	x0,a
	tlt	a,b
	move	b1,y:<piece
	jmp	<piece_next
row_none
	IF	SHIP
	move	(r1)+
	move	(r1)+
	move	r1,n2
	ENDIF
	IF	PAIR_STREAM
	move	(r0)+n0
	move	(r0)+n0
	ELSE
	move	x:<pos,a
	move	#$02,x0
	add	x0,a	(r0)+n0
	move	(r0)+n0
	ENDIF
	jmp	<row_next
edge_one				; an edge of one row
	tfr	x1,a
	andi	#$fe,ccr
	rep	#24
	div	y0,a
	move	a0,y0
	jmp	<edge_part
face_last
	jmp	>picture_end

; Keep the cull loop on chip: each corner needs several external reads.
cull_faces
	do	#NFACE,cull_end
	move	y:(r6)+,r0
	move	y:(r6)+,r1
	move	y:(r6)+,r2
	IF	RECORD==15
	move	y:(r6)+,r5
	move	y:(r6)+n6,r4		; XHEAD + the face's offset to the depth
	ELSE
	move	y:(r6)+n6,r5
	ENDIF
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
	IF	RECORD==15
	asr	a	r4,b
	ELSE
	asr	a	#>XHEAD,b
	ENDIF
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
	rts
	IF	PAIR_STREAM
project
	PROJECT_VERTICES
	rts
	ENDIF
	IF	*-main>$1c0
	FAIL	'on-chip program overflow'
	ENDIF

; =============================================================================
; The rest lies in external memory, where a fetch and a data access take turns
; =============================================================================
	org	p:$200
constants
	dc	2048,128,32,3,255,$fffe00,511
	dc	$040000>>HIRES		; width -> 1/16 of a pixel, HIRES 1/8
	dc	8192
	dc	LEVEL_SPAN,LEVEL_MIN
	dc	XINV,$4dee00,RING-1,MARGIN,RING-24-ROOM,NVERT,XEDGE
	dc	16384			; 1/512 -> pixels
constantsy
	dc	K_Z,K_NEAR
	dc	128*512+255,120*4096	; bias every x once for rounding at pixel centres
	dc	1024
	IF	HIRES
	dc	WIDTH*256
	ELSE
	dc	6*FAR+1			; (see where: one more than the row * 6)
	ENDIF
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
	move	#>160*128,x0		; u, v -> column and row
	move	x0,y:<kuv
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
	IF	PAIR_STREAM
	jsr	<project
	ELSE
	PROJECT_VERTICES
	ENDIF
	move	#>-1,m1

	; ---- Front faces, into buckets of equal depth
	move	#>XHEAD+HEAD0,r0
	clr	a
	rep	#HEADS
	move	a,x:(r0)+
	move	#>-1,m3
	move	#>YFACE+1,r6
	move	#RECORD-3-(RECORD==15),n6
	move	#>YFACE,r3
	move	#RECORD,n3
	move	#>NVERT,n0
	move	n0,n1
	move	n0,n2
	move	n0,n5
	jsr	<cull_faces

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

	IF	SHIP
	move	#>XDIRTY,r1
	clr	a	#>WIDTH*512,x0
	do	#240,clear_bounds
	move	x0,x:(r1)+
	move	a,x:(r1)+
clear_bounds
	ENDIF

	; ---- The code
	move	#>XRING,r3
	move	r3,r7
	move	r3,y:<mark
	move	#>RING-1,m3
	move	m3,m7
	move	#15,n3
	IF	PAIR_STREAM
	move	#>$a0,n6		; span length -> byte offset from .even
	ENDIF
	clr	a	#>1,x0
	move	x0,y:<total		; the padding
	move	a,x:<last
	IF	PAIR_STREAM==0
	move	a,x:<pos
	move	#>-10000,x0
	move	x0,y:<where		; far from anything
	move	x:<page,x0
	move	x:<k128,y0
	mpy	x0,y0,a
	move	a0,x:<pages
	ENDIF
	WAITTX
	movep	#0,x:<<m_tx
	IF	HIRES
	move	x:<palette,x0		; the ship's middle row * 4096
	move	x:<k2048,y0
	mpy	x0,y0,a
	jsr	<base_move
	ENDIF
	jmp	<face_next

	IF	HIRES
; LINE = the face's first row as a pixel index from the base row, which moves first if the
; face is not within REACH rows of it.  R1 = the dirty bounds of that row.
face_base
	move	y:<top,b
	tfr	b,a	y:<where,x0
	sub	x0,a	y:<rows,x1
	jmi	<base_new
	move	a1,y0
	add	x1,a	#>REACH,y1
	cmp	y1,a	#>WIDTH*128,x1
	jgt	<base_new
	mpy	x1,y0,a
	asl	b	a0,x:<line
	move	#>XDIRTY,x0
	add	x0,b
	move	b1,r1
	rts
base_new
	move	y:<rows,a
	lsr	a	y:<top,x0
	add	x0,a			; around the middle of the face
	jsr	<base_move
	jmp	<face_base
; A = the row that shall be in the middle.  Changes a, b, x0, x1.
base_move
	move	a1,a			; drop a fraction
	move	#>REACH/2,x0
	sub	x0,a	#>240-REACH,x0
	cmp	x0,a	#0,b
	tgt	x0,a
	tst	a
	tmi	b,a
	move	a1,y:<where
	move	#>PAIR_BASE*256,x0
	move	x0,x:(r3)+
	move	a1,x0
	move	#>WIDTH/4*128,x1	; row -> 8 bytes << 8
	mpy	x0,x1,a
	move	a0,x:(r3)+
	rts
	ENDIF

	IF	PAIR_STREAM==0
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
	ENDIF

picture_end
	jsr	<ring_wait
	IF	PAIR_STREAM
	move	#>(PAIR_PAL+2)*256,x0
	move	x0,x:(r3)+
	IF	SHIP
	; The host returns before the bounds. Split the 480 words at ROOM.
	move	#>XDIRTY,r1
	do	#2,bounds_sent
	do	#240,half_sent
	move	x:(r1)+,x0
	move	x0,x:(r3)+		; SSI takes x * 2, a byte offset
half_sent
	jsr	<ring_wait
	nop
bounds_sent
	ENDIF
	ENDIF
	move	#>$4e7500,x0		; rts
	move	x0,x:(r3)+
	move	#>1+PAIR_STREAM-SHIP,x0	; SHIP counted the return at ring_wait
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
	jmp	<main_loop

	end
