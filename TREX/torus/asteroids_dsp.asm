; -----------------------------------------------------------------------------
; Asteroid field: many objects a picture, for a window on a larger page
;
; Counterpart of asteroids.s; OPTIMIZATION.md section 3.23f has the results, and
; tools/make_asteroid_demo.py the tables and a model of this program's arithmetic.
; It is torus_dsp.asm's pair stream (textures of 96 x 96 texels and 16 colours, faces
; from back to front in buckets of equal depth, records of 15 words) with
;
;   objects   a picture is a row of them, farthest first, each with a mesh, a matrix, a
;             light, a place and a palette of its own.  Faces are sorted within an object.
;   clipping  at the four sides of the window, for objects that say they need it.  There is
;             none at the near plane: the film keeps such objects off the window.
;   bounds    of each object for itself: what the page has to get back later.
;   PAGE      pixels a row, so a pixel index reaches REACH rows from the last base.
;             HIRES has a window of 640 columns, as wide as the page.
;   shapes    a rock is a mixture of four forms, heights over the same directions, in one of 24
;             ratios.  Its corners are made when it is its turn, in the same place for all rocks.
;
; The stream, 16-bit units: one of padding, then commands of two units
;   entry of a span in resident code, pixel index; then the pairs of colours
;   PAIR_PAL   palette in units of 8 bytes
;   PAIR_BASE  row the indices count from * PAGE/4
;   PAIR_ROWS  first row; then their count, and for each first and past byte, 512 and 0 if empty
;   PAIR_END   $4e75
; and FLUSH units of nop to push the last one out of the DMA's FIFO.
;
; Commands (first host word):
;   0 PING                       -> $505331
;   1 LOADX addr,count,words    2 LOADY addr,count,words
;   3 PICTURE  count, then OBJECT words for each: 9 of the matrix (rows z, x, y; a quarter
;              of x, half of y), 3 of the light in the mesh's space, scales of x and y, middle x * 512
;              + 255 and y * 4096, palette * 2048, shape * 2048 + mesh * 8 + 1 if it needs
;              clipping;
;              the stream over the SSI, then -> its units, FLUSH not counted
;
; X:0      colour << 12 (second of a pair)          Y:0    -> colour << 8 (first)
; X:$40    texel column -> word of the row * 96     Y:$40  -> factor for the shift
; X:$a0    a rock's weights and lights, to $cb      Y:$a0  span length -> entry (HIRES: to $148)
; X:$200   depth buckets                            Y:$200 = P:$200, the program
; X:$420   objects of this picture                  Y:LOW_ROOM   YWORK, a rock's corners, then
; X:$600   XDIRTY, first and past x of each row            small meshes
; X:$800   1/width in 1/8 of a pixel                Y:$c00 the ship, then the largest rock
; X:XSHAPES the mixtures, coarser bodies' heights
; X:$1000  transmit ring                            Corners are 3 words, faces 15: link,
; X:$1800  textures                                 4 corners, XHEAD + offset to the depth,
; X:$3000  corners x, y, z; edges of a face         normal, texture, u, v, their size, last u.
; X:XFORMS directions and heights of the rocks      A rock's normal is its cosine and those of
; X:$3ea9  TOS's loader: not touched                two forms, 8 bits a part; the others' lie apart.
;                                                   The top byte of a rock's XHEAD + offset is the
;                                                   number of the coarser mesh's face around this one
; -----------------------------------------------------------------------------
	include	'ioequ.inc'
	include	'torus.inc'		; numbers, and the table MESH_TABLE

RING	equ	2048
PIECE	equ	256			; units between two looks at the ring
ROOM	equ	PIECE+16		; and with a palette and a base before them
MARGIN	equ	288			; units that stay in the ring: more than it can
					; lose until the next look
FLUSH	equ	33
HEIGHT	equ	240
XHEAD	equ	$0200
XOBJECT	equ	$0420
OBJECT	equ	18
XDIRTY	equ	$0600
XINV	equ	$0800
XRING	equ	$1000
XSV	equ	$3000
XEDGE	equ	XSV+3*NVERT		; NVERT: the most corners of a mesh
BUNCH	equ	34			; buckets between two looks at the ring
MANY	equ	150			; corners or faces between them
XMIX	equ	$a0			; at a multiple of 16
XLIT	equ	$b0			; the same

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

	org	x:$10
mat	ds	9			; what the host sends for an object
light	ds	3
kx	ds	1
ky	ds	1
middle	ds	1
centre	ds	1
pal	ds	1
clip	ds	1			; first the mesh, then bit 0: clip this one
	org	x:$25			; so that kcount is just beyond Y:corners
konst					; constants, from P memory
k2048	ds	1
k32	ds	1
k3	ds	1
kmask	ds	1
k511	ds	1
kwidth	ds	1
k8192	ds	1
kspan	ds	1
klevel	ds	1
kinv	ds	1
kring	ds	1
kmargin	ds	1
kroom	ds	1
kvert	ds	1
kedge	ds	1
kcount	ds	1			; L:kcount = scale, width in 1/512 pixels
konst_end
texture	ds	1			; L:texture = texture base, coordinate scale
last	ds	1			; palette in the registers
line	ds	1			; the row's pixel index << 8
kpiece	ds	1			; most rows between two looks at the ring

	org	y:$10
konsty
kzoff	ds	1
knear	ds	1
k1024	ds	1
kstride	ds	1			; a row in a pixel index << 8
konsty_end
node	ds	1
mark	ds	1			; ring_wait: units counted up to here
total	ds	1
where	ds	1			; row the indices count from
first	ds	1			; row in which an edge begins
kdepth	ds	1			; depth -> bucket
	org	y:$20
corners	ds	20			; row, y, x, u, v of each; modulo 20
	org	y:kcount-mat+kzoff	; the same address as X:kcount
count	ds	1
kuv	ds	1
ending	ds	1
top	ds	1
rows	ds	1
rows2	ds	1
dt	ds	1
piece	ds	1

; Used from external memory only, so they need no short address
	IF	HIRES
	org	y:$150			; the entries of the spans reach Y:$148
	ELSE
	org	y:$f0
	ENDIF
left	ds	1			; objects, corners, faces, buckets to go
objects	ds	1
next	ds	1			; address of the next object
face	ds	1			; a face, while R3 is needed for the ring
ring_r3	ds	1
low	ds	1			; rows that the object has touched
high	ds	1
skip	ds	1			; pixels of a span left of the window
mesh	ds	1
rock	ds	1			; its row of FORM_TABLE, 0 for the ship
coarse	ds	2			; normals of the mesh that it grows from, 0: none

	org	l:$3e
round	ds	1			; so that a multiplication by 2048 gives the
					; first pixel centre

	org	l:$3c
faceplace ds	1			; a rock's face -> place of its two other normals

; Two forms' parts of a corner's height: a word of their heights, 12 bits each, and X:(R0)+ their
; weights.  Y1 = 2048.  Changes a, x0, y0.
HEIGHTS	macro	from
	move	x:from,x0
	move	x:(r0)+,y0
	mac	x0,y0,b	x:(r0)+,y0
	mpy	x0,y1,a
	move	a0,x0
	mac	x0,y0,b
	endm

; The height B over the direction X:(R4)+ -> the corner Y:(R1)+
CORNER	macro
	move	x:(r4)+,x0
	move	b1,y0
	mpy	x0,y0,a	x:(r4)+,x0
	mpy	x0,y0,b	x:(r4)+,x0	a,y:(r1)+
	mpy	x0,y0,a	b,y:(r1)+
	move	a,y:(r1)+
	endm

; One form's part of a cosine: X:(R1)+ its light, X1 = 128.  The parts of a normal share a word;
; what is below a part is less than one step of it.  Changes a, x0, y1.
NORMAL	macro	from
	move	x:(r1)+,x0	y:from,y1
	mac	x0,y1,b	x:(r1)+,x0
	mpy	x1,y1,a
	move	a0,y1
	mac	x0,y1,b	x:(r1)+,x0
	mpy	x1,y1,a
	move	a0,y1
	mac	x0,y1,b
	endm

	org	p:$0
	jmp	<main
	org	p:$10			; SSI transmitter empty
	movep	x:(r7)+,x:<<m_tx
	nop
	movep	x:(r7)+,x:<<m_tx	; the same after an underrun
	nop

; No other interrupt is used, so their vectors have room for this.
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
	jmp	<main_on
main_loop
	GETW	n0
	move	#>commands,r0
	nop
	jmp	(r0+n0)
commands
	jmp	<cmd_ping
	jmp	<cmd_loadx
	jmp	<cmd_loady
	jmp	>picture

cmd_ping
	jclr	#m_htde,x:<<m_hsr,*
	movep	#$505331,x:<<m_htx
	jmp	<main_loop

	org	p:$40			; the assembler wants neither of these among the vectors
main_on
	andi	#$fc,mr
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
	clr	b	(r6)+		; not the offset to the depth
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
	move	x:<pal,a
	add	x0,a	x1,x:<texture
	move	x:<last,x0
	cmp	x0,a	a1,x:<last
	jeq	<same_palette
	move	#>PAIR_PAL*256,x0
	move	x0,x:(r3)+
	move	#>256,y1		; level * 64 -> level * 128 in SSI bits 23..8
	move	a1,x0
	mpy	x0,y1,a
	move	a0,x:(r3)+
same_palette

	; Texture coordinates of the corners
	move	y:(r6)+,x0
	move	y:(r6)+,x1
	move	y:(r6)+,a
	add	x0,a	y:(r6)+,b
	add	x1,b	#corners+3,r4
	move	#4,n4
	move	x0,y:(r4)+
	move	b1,y:(r4)+n4
	move	x0,y:(r4)+
	move	x1,y:(r4)+n4
	move	a1,y:(r4)+
	move	x1,y:(r4)+n4
	move	y:(r6)+,a		; a triangle ends where it started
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
	jeq	>face_gone
	jset	#0,x:<clip,clip_face	; it changes A, B, or goes to face_next
face_rows
	move	b1,y:<rows
	move	x:<kpiece,x0
	cmp	x0,b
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
	sub	x1,a	x0,y:<first
	move	a1,x1
	mpy	x1,y0,a	x:<k2048,y1
	move	a0,x1
	add	x1,b	(r4)+
	move	b1,r0
	mpy	x0,y1,a	(r5)+
	move	a0,a
	add	y1,a	y:(r4)+,x1
	sub	x1,a	y:(r5)+,b	; how far the first centre is below the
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
	jset	#0,x:<clip,clip_edge	; it changes ROWS2, R0, Y0, or goes to edge_next
edge_rest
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

	jsr	>face_base		; LINE and R1, the bounds of the first row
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
	move	a1,x1			; X1 first pixel, B the one after the last, * 512
	jset	#0,x:<clip,clip_row	; it changes these two
row_clipped
	sub	x1,b	b1,y:<ending
	jle	<row_none
	move	b1,y:<count
	move	x:(r1),b		; bounds of this row, in 1/512 pixels
	cmp	x1,b	y:<ending,y0
	tgt	x1,b
	move	b1,x:(r1)+
	move	x:(r1),b
	cmp	y0,b
	tlt	y0,b
	move	b1,x:(r1)+
	move	r1,n2			; R1 is scratch during texture lookup
	tfr	y1,b	x:<kwidth,y1
	sub	x0,b
	sub	x0,a	b,x0
	move	x:<kinv,b
	mac	x0,y1,b	x:<k511,x0
	add	x0,a	b1,r2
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
	jset	#0,x:<clip,clip_uv	; it changes R4 and B
uv_clipped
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
	move	n2,r1
	move	x:<line,a
	move	y:<kstride,x0
	add	x0,a
	move	a1,x:<line
row_end
	move	y:<rows,a
	move	y:<piece,x0
	sub	x0,a
	jle	<face_next
	tfr	x0,b	a1,y:<rows
	cmp	x0,a
	tlt	a,b
	move	b1,y:<piece
	jmp	<piece_next
row_none
	move	(r1)+
	move	(r1)+
	move	r1,n2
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
face_last
	jmp	>object_end

; X0 faces from R3 on, into buckets.  On chip: each corner needs several external reads.
cull_faces
	do	x0,cull_end
	move	y:(r6)+,r0
	move	y:(r6)+,r1
	move	y:(r6)+,r2
	move	y:(r6)+,r5
	move	y:(r6)+n6,r4		; XHEAD + the face's offset to the depth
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
	add	x0,a	y:<kdepth,y0
	asr	a	r4,b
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

; X0 corners from Y:(R4) on, to the screen
project
	do	x0,corners_end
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
	move	x:<middle,b		; includes the rounding of x
	move	a1,x0
	mac	x0,y0,b
	move	b1,x:(r0)+
	move	x:(r1)+,x0	y:(r4)+,y0
	mpy	x0,y0,b	x:(r1)+,x0	y:(r4)+,y0
	mac	x0,y0,b	x:(r1)+,x0	y:(r4)+,y0
	mac	x0,y0,b	x:<ky,y0
	asl	b			; the row is a half; x has its quarter in KX
	move	b1,x0
	mpy	x0,y1,a	x:<centre,b
	move	a1,x0
	mac	x0,y0,b
	move	b1,x:(r2)+
corners_end
	rts
	IF	*-main>$1ec
	FAIL	'on-chip program overflow'
	ENDIF

; =============================================================================
; The rest lies in external memory, where a fetch and a data access take turns
; =============================================================================
	org	p:$200
constants
	dc	2048,32,3,$fffe00,511
	dc	$020000			; width -> 1/8 of a pixel
	dc	8192
	dc	LEVEL_SPAN,LEVEL_MIN
	dc	XINV,RING-1,MARGIN,RING-24-ROOM,NVERT,XEDGE
	dc	16384			; 1/512 -> pixels
constantsy
	dc	K_Z,K_NEAR
	dc	1024
	dc	PAGE*256
meshes					; corners, how many; faces, how many; depth ->
	MESH_TABLE			; bucket, first bucket, BUNCHes of them; forms or 0
forms					; directions, heights, how many; a long number
	FORM_TABLE			; for FACEPLACE; of the coarser mesh, normals
					; of two forms, of the others, and heights

picture
	GETW	x1
	move	x1,y:>objects
	move	#>XOBJECT,r0
	move	x1,a
	tst	a
	jeq	>objects_here
	do	x1,objects_here
	do	#OBJECT,object_here
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x:(r0)+
object_here
	nop
objects_here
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
	; Two header words and at most MOST/2 per row.
	move	#>PIECE/(2+(MOST+1)/2),x0
	move	x0,x:<kpiece
	clr	a	#>$7ff000,x0
	move	a,x:<round
	move	x0,y:<round

	move	#>XHEAD,r1		; the buckets are empty; chain_all leaves them so
	do	#XOBJECT-XHEAD,clear_buckets
	move	a,x:(r1)+
clear_buckets
	move	#>XDIRTY,r1		; no row has been touched; object_end leaves it so
	move	#>WINDOW*512,x0
	do	#HEIGHT,clear_bounds
	move	x0,x:(r1)+
	move	a,x:(r1)+
clear_bounds

	move	#>XRING,r3
	move	r3,r7
	move	r3,y:<mark
	move	#>RING-1,m3
	move	m3,m7
	move	#15,n3
	move	#>$a0,n6		; span length -> byte offset from .even
	move	a,y:<where
	move	#>1,x0
	move	x0,y:<total		; the padding
	move	#>-1,x0
	move	x0,x:<last
	move	#>XOBJECT,x0
	move	x0,y:>next
	WAITTX
	movep	#0,x:<<m_tx

; ---- An object ---------------------------------------------------------------
object_next
	move	y:>objects,a
	move	#>1,x0
	sub	x0,a	y:>next,r0
	jmi	>picture_end
	move	a1,y:>objects
	move	#mat,r1
	do	#OBJECT,object_copied
	move	x:(r0)+,x0
	move	x0,x:(r1)+
object_copied
	move	r0,y:>next
	move	x:<clip,a
	move	#>$38,x0
	and	x0,a	#>meshes,x0
	add	x0,a	#>HEIGHT,x0
	move	a1,r6
	move	x0,y:>low
	clr	a	#7,n6
	move	a,y:>high
	move	y:(r6+n6),a
	tst	a	a1,y:>rock
	jne	>shape_rock
shaped

	; Corners on the screen
	move	#mat,r1
	move	#8,m1
	move	#>XSV,r0
	move	#>XSV+NVERT,r2
	move	#>XSV+2*NVERT,r5
	move	y:(r6)+,r4
	move	#>-2,n4
	move	y:(r6)+,a
	move	r6,y:>mesh
corners_more
	jsr	>some
	jsr	<project
	jsr	>ring_keep
	move	y:>left,a
	tst	a
	jgt	>corners_more
	move	#>-1,m1

	; Front faces, into buckets of equal depth, which chain_all has emptied
	move	y:>mesh,r6
	move	#11,n6
	move	#>NVERT,n0
	move	y:(r6)+,x1
	move	y:(r6)+,a
	move	y:(r6)+,x0
	move	x1,y:>face
	move	x0,y:<kdepth
	move	r6,y:>mesh
	move	n0,n1
	move	n0,n2
	move	n0,n5
faces_more
	jsr	>some
	move	r3,y:>ring_r3
	move	y:>face,r3
	move	#>-1,m3
	move	r3,r6
	nop
	move	(r6)+
	jsr	<cull_faces
	move	r3,y:>face
	move	y:>ring_r3,r3
	move	#>RING-1,m3
	jsr	>ring_keep
	move	y:>left,a
	tst	a
	jgt	>faces_more

	; One chain out of all, farthest first
	move	y:>mesh,r6
	clr	a	#>node,r5
	move	a,y:<node
	clr	b	y:(r6)+,r1
	move	y:(r6)+,x0
	do	x0,chain_all
	do	#BUNCH,chain_end
	move	x:(r1),a
	tst	a	b,x:(r1)-
	jeq	>chain_next
	move	a1,r4
	move	a1,y:(r5)
chain_walk
	move	y:(r4),a
	move	r4,r5
	tst	a	a1,r4
	jne	>chain_walk
chain_next
	nop
chain_end
	jsr	>ring_keep
	nop
chain_all
	move	#>$a0,n6
	move	y:>rock,a
	tst	a
	jeq	<face_next

; The light on a rock's faces, for those in the chain: the forms' cosines, mixed
	move	y:<node,a
	tst	a	a1,r4
	jeq	<face_next
	move	#>XLIT,r1
	move	#11,m1
	move	#>128,x1
	move	#>TWO_15THS,y0
	move	#7,n4
light_more
	move	r4,x0
	move	l:<faceplace,a
	mac	x0,y0,a	y:(r4)+n4,n2
	clr	b	a1,r5
	jsr	>cosine
	move	y:>coarse,a
	tst	a	(r4)-
	jeq	>light_made
	; The coarser mesh's part: Y:-(R4) has the number of its face in the top byte
	move	r4,r0
	move	#>$ff0000,a
	move	y:-(r4),x0
	and	x0,a	#>15*128,y1
	move	a1,x0
	mpy	x0,y1,a	y:>coarse,y1
	add	y1,a
	move	#>2*128,y1
	move	a1,r4
	mpy	x0,y1,a	y:>coarse+1,y1
	add	y1,a	#>XLIT+16,r1
	move	a1,r5
	jsr	>cosine
	move	#>XLIT,r1
	move	r0,r4
light_made
	asl	b	n2,a
	tst	a	b,y:(r4)
	move	a1,r4
	jne	>light_more
	move	#>-1,m1
	jsr	>ring_keep
	jmp	<face_next

; A face's normals at Y:(R4) and Y:(R5): adds its cosine to B.  Changes a, x0, y1, r5.
cosine
	NORMAL	(r4)+
	NORMAL	(r4)-
	NORMAL	(r5)+
	NORMAL	(r5)+
	rts

; A = a rock's row of FORM_TABLE, R6 its mesh.  Makes its corners and the lights of its forms.
; As much of them as bits 16 to 22 of the object's last word say are the coarser mesh's.
shape_rock
	move	a1,r5
	move	x:<clip,a
	move	#>$00f800,x0
	and	x0,a	#>$8000,y0
	move	a1,x0
	mpy	x0,y0,a	#>XSHAPES,x0	; shape * 8
	add	x0,a	#>XMIX,r0
	move	a1,r4
	move	x:<clip,a
	move	#>$7f0000,x0
	and	x0,a	#4,n0
	move	a1,y1
	do	#2,weights_made		; of the heights, of the normals
	do	#4,weight_made
	move	x:(r4)+,x0
	mpy	x0,y1,b
	tfr	x0,a	b,x:(r0+n0)	; the coarser mesh's
	sub	b,a
	move	a,x:(r0)+
weight_made
	move	(r0)+n0
weights_made
	move	#>XLIT,r0
	move	#>XMIX+8,r4
	do	#2,lights_made
	do	#4,light_formed
	move	#light,r1
	move	x:(r4)+,y0
	do	#3,part_made
	move	x:(r1)+,x0
	mpy	x0,y0,a
	move	a1,x:(r0)+
part_made
	nop
light_formed
	move	(r0)+n0
lights_made
	clr	a	#>$7fffff,x0	; the faces will hold their cosines
	move	x0,x:<light
	move	a,x:<light+1
	move	a,x:<light+2
	move	y:(r5)+,r4
	move	y:(r5)+,r2
	move	y:(r5)+,x1
	move	y:(r5)+,a
	move	y:(r5)+,a0
	move	a10,l:<faceplace
	move	#>XMIX,r0
	move	#>YWORK,r1
	tfr	y1,a	x:<k2048,y1
	tst	a
	jne	>shape_both
	move	a,y:>coarse
	move	#3,m0
	do	x1,rock_shaped
	clr	b
	HEIGHTS	(r2)+
	HEIGHTS	(r2)+
	CORNER
rock_shaped
	jmp	>shape_end
shape_both
	move	y:(r5)+,x0		; where the coarser mesh's normals are
	move	x0,y:>coarse
	move	y:(r5)+,x0
	move	x0,y:>coarse+1
	move	y:(r5)+,r5		; and its heights
	move	#7,m0
	do	x1,both_shaped
	clr	b
	HEIGHTS	(r2)+
	HEIGHTS	(r2)+
	HEIGHTS	(r5)+
	HEIGHTS	(r5)+
	CORNER
both_shaped
shape_end
	move	#>-1,m0
	jsr	>ring_keep
	jmp	>shaped

; X0 = what comes next of the A that are to do, LEFT = the others.  Changes a.
some
	move	#>MANY,x0
	sub	x0,a
	move	a1,y:>left
	jge	>some_done
	add	x0,a
	move	a1,x0
some_done
	rts

; The sender goes on during all this if the ring has enough for it until the next look, and
; pauses otherwise.  Does not wait for room.  Changes a, x0.
ring_keep
	move	r3,a
	move	r7,x0
	sub	x0,a	x:<kring,x0
	and	x0,a	x:<kmargin,x0
	move	a1,a
	cmp	x0,a
	jlt	<ring_low
	bset	#14,x:<<m_crb
	rts

; The bounds go along, and the table is empty again
object_end
	jsr	<ring_wait
	move	y:>high,a
	move	y:>low,x0
	sub	x0,a	#>PAIR_ROWS*256,x1
	jle	>object_next
	move	x1,x:(r3)+
	move	a1,y:>left
	move	a1,x1
	move	#>128,y0		; row -> SSI bits 23..8
	mpy	x0,y0,b
	move	b0,x:(r3)+
	mpy	x1,y0,b
	move	b0,x:(r3)+
	move	x0,b
	asl	b	#>XDIRTY,x0
	add	x0,b
	move	b1,r1
bounds_more
	move	y:>left,a
	move	#>120,x0
	sub	x0,a
	move	a1,y:>left
	jge	>bounds_some
	add	x0,a
	move	a1,x0
bounds_some
	move	#>WINDOW*512,x1
	clr	b
	do	x0,bounds_sent
	move	x:(r1),a
	move	x1,x:(r1)+
	move	a1,x:(r3)+		; SSI takes x * 2, a byte offset
	move	x:(r1),a
	move	b,x:(r1)+
	move	a1,x:(r3)+
bounds_sent
	jsr	<ring_wait
	move	y:>left,a
	tst	a
	jgt	>bounds_more
	jmp	>object_next

picture_end
	move	#>PAIR_END*256,x0
	move	x0,x:(r3)+
	move	#>$4e7500,x0
	move	x0,x:(r3)+
	jsr	<ring_wait
	move	#>$4e7100,x0		; nop
	move	y:<total,x1
	rep	#FLUSH
	move	x0,x:(r3)+
	bset	#14,x:<<m_crb
picture_drain
	move	r7,a
	move	r3,x0
	cmp	x0,a
	jne	>picture_drain
	bclr	#14,x:<<m_crb
	WAITTX
	jclr	#m_htde,x:<<m_hsr,*
	movep	x1,x:<<m_htx		; units, with the padding and the $4e75
	jmp	<main_loop

; ---- Parts of a face ----------------------------------------------------------
; LINE = the face's first row as a pixel index from the base row, which moves first if the
; face is not within REACH rows of it.  R1 = the bounds of that row.  Notes the rows.
face_base
	move	y:<top,b
	move	y:>low,a
	cmp	b,a	y:<rows,x1
	tgt	b,a
	move	a1,y:>low
	tfr	b,a
	add	x1,a	y:>high,x0
	cmp	x0,a
	tlt	x0,a
	move	a1,y:>high
base_look
	move	y:<top,b
	tfr	b,a	y:<where,x0
	sub	x0,a	y:<rows,x1
	jmi	>base_move
	move	a1,y0
	add	x1,a	#>REACH,y1
	cmp	y1,a	#>PAGE*128,x1
	jgt	>base_move
	mpy	x1,y0,a
	asl	b	a0,x:<line
	move	#>XDIRTY,x0
	add	x0,b
	move	b1,r1
	rts
base_move				; around the middle of the face
	move	y:<rows,a
	lsr	a	y:<top,x0
	add	x0,a	#>REACH/2,x0
	move	a1,a			; drop a fraction
	sub	x0,a	#>HEIGHT-REACH,x0
	cmp	x0,a	#0,b
	tgt	x0,a
	tst	a
	tmi	b,a
	move	a1,y:<where
	move	#>PAIR_BASE*256,x0
	move	x0,x:(r3)+
	move	a1,x0
	move	#>PAGE/4*128,x1		; row -> 8 bytes << 8
	mpy	x0,x1,a
	move	a0,x:(r3)+
	jmp	>base_look

; A = the face's first row, B = how many: only those in the window, TOP, too.  Leaves out
; faces that lie wholly beside it.
clip_face
	add	a,b	#0,x1		; B = the row after it
	tst	a
	tmi	x1,a
	move	#>HEIGHT,x0
	cmp	x0,b
	tgt	x0,b
	sub	a,b	a1,y:<top
	jle	>face_gone
	move	#>512,x0
	move	#>WINDOW*512,x1
	move	y:<corners+2,a
	cmp	x0,a	y:<corners+7,y0
	jge	>not_left
	tfr	y0,a	y:<corners+12,y1
	cmp	x0,a
	jge	>not_left
	tfr	y1,a	y:<corners+17,y0
	cmp	x0,a
	jge	>not_left
	tfr	y0,a
	cmp	x0,a
	jlt	>face_gone
not_left
	move	y:<corners+2,a
	cmp	x1,a	y:<corners+7,y0
	jlt	<face_rows
	tfr	y0,a	y:<corners+12,y1
	cmp	x1,a
	jlt	<face_rows
	tfr	y1,a	y:<corners+17,y0
	cmp	x1,a
	jlt	<face_rows
	tfr	y0,a
	cmp	x1,a
	jlt	<face_rows

; Nothing of it is seen, but its palette may be on its way: many of these in a row must not
; fill the ring, nor let it run dry.
face_gone
	jsr	<ring_wait
	jmp	<face_next

; An edge of ROWS2 rows from FIRST on, its first centre at Y0 of it: only what is in the
; face's rows.  Changes a, b, x0, x1, y1.
clip_edge
	move	y:<top,a
	move	y:<first,x0
	sub	x0,a	y:<rows2,b
	jle	>edge_low
	sub	a,b	a1,x0		; rows above the window
	jle	<edge_next
	move	b1,y:<rows2
	move	#>3,y1
	mpy	x0,y1,a	r0,b
	move	a0,y1			; six words each
	add	y1,b	y:<dt,y1
	move	b1,r0
	mpy	x0,y1,a
	asr	a
	move	a0,a
	add	y0,a	y:<top,x0
	move	a,y0
edge_low				; X0 = its first row now
	move	y:<top,a
	move	y:<rows,x1
	add	x1,a	y:<rows2,x1
	sub	x0,a
	jle	<edge_next
	cmp	x1,a
	tgt	x1,a
	move	a1,y:<rows2
	jmp	<edge_rest

; A row's pixels from X1 to B, * 512: only those in the window.  SKIP = pixels before it.
; Leaves a, x0, y1.
clip_row
	move	#>WINDOW*512,y0
	cmp	y0,b	#0,y0
	jle	>row_right
	move	#>WINDOW*512,b
row_right
	move	y0,y:>skip
	jclr	#23,x1,row_clipped
	move	a1,y:>ring_r3		; A comes back: the first pixel, before the window
	tfr	y0,a	#>16384,y0
	sub	x1,a	#0,x1
	move	y1,y:>face
	move	a1,y1
	mpy	y1,y0,a
	move	a1,y:>skip
	move	y:>face,y1
	move	y:>ring_r3,a
	jmp	<row_clipped

; U in R4 with step N4, V in B with step N5: SKIP pixels on.  Changes a, x0, x1.
clip_uv
	move	y:>skip,a
	tst	a	a1,x0
	jeq	<uv_clipped
	move	n5,x1
	mpy	x0,x1,a
	asr	a
	move	a0,x1
	add	x1,b	n4,x1
	mpy	x0,x1,a	r4,x1
	asr	a
	move	a0,a
	add	x1,a
	move	a1,r4
	jmp	<uv_clipped

	end
