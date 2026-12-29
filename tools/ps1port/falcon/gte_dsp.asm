; -----------------------------------------------------------------------------
; The original's geometry unit on the DSP (docs/ps1port.md): included by ps1_dsp.asm if PORT.
;
; Between pictures the DSP has nothing to do while the program's logic runs, and that asks for
; a few thousand perspective transforms a picture.  Results and flags are the original's bit for
; bit, as in runtime/gte.c.
;
; Commands of the host (ps1_dsp.asm's table), whose numbers count 16 bits in the lower part of a word:
;    7 matrix  16 words: R12 R11 R21 R13 R23 R22 R32 R31 - R33, then TRX TRY TRZ high and low half
;    9 screen  10 words: OFX OFY high and low half, - H, - DQA, DQB high and low half
;   11 rtpt    y x z of three vertices   -> of each SZ SY SX as soon as they are known, then flags, MAC0 of NCLIP.
;              All nine words are taken before the first SY.  The host relies on it that SX follows SY within
;              15 cycles and MAC0 the flags within 30
;   13 rtps    y x z                     -> SZ SY SX flags
;   15 rest    -> of the last vertex MAC1 MAC2 MAC3 (bits 24 to 31, then 0 to 23)
;   17 fog     -> of the last vertex IR0, MAC0 >> 12, the rest of it << 12
;   19 lights  10 words: the light matrix in the order of 7
;   21 colours 22 words: the ground's colour, three times high and low half, the lights' in the order of 7, and
;              the far colour as the ground's
;   23, 25     y x z of one or three vertices, NCS and NCT -> of each its colour, 24 bits, as soon as it is known
;   27, 29     RGB's 24 bits and the same: NCCS and NCCT
;   31, 33     RGB and one vertex: NCDS with IR0 as the last vertex left it, or with the one that comes behind RGB
;              Afterwards 15 has MAC1 to MAC3 of the last one.  The host is not told of flags
;   35 sound   a block of ADPCM: 2^(22 - shift), the filter's second and first factor << 16, the sample two before it and
;              the last one << 8 (24 bits each), then seven times four samples in 16 bits, the first one lowest
;              -> fourteen times the codes (runtime/sound.c) of two samples and of one at half the rate, 24 bits, then
;              the last sample and the one before, << 8
; Flags are those of the original >> 8.
;
; Memory: Y:$10 to $2d, X:$a2 to $cf (lights and colours up to $bf) and the first 18 words of X:over and X:0, all of it on chip and the
; renderer's while it works; X:$c0 to $e5 and Y:$e0 to $ef besides, for a command only.  So the host has to send both sets of numbers again after a PICTURE.  r5 to r7
; and the modifiers stay as they are.
; -----------------------------------------------------------------------------
gm		equ	$10		; Y: per row TR bits 0 to 23, 24 to 31, the factors of y x z << 3
gofx		equ	$1f		; whole and fraction << 8
gofy		equ	$21
gh		equ	$23
gdqa		equ	$24		; << 5
gdqb		equ	$25		; >> 12, and the rest << 12
gc80		equ	$27		; constants, set with the screen's numbers: $80
gc32k		equ	$28		; 32768
gc1k		equ	$29		; 1024
gcnorm		equ	$2a		; $3fe000
gc512		equ	$2b
gc20000		equ	$2c		; $20000
gc8		equ	$2d		; $800000
gflag		equ	over		; X
gres		equ	over+1		; SY SX three times
gmac		equ	over+7		; high and low, three times
gir		equ	over+13		; IR1 and IR2, twice
gquot		equ	over+15		; the quotient << 6
gir0		equ	over+16
gmac0		equ	0		; two words
gtmp		equ	$c0
ginput		equ	$c0		; the second and the third vertex
glm		equ	$a2		; X: the light matrix << 3, each row for y x z
gbk		equ	$ab		; per colour the ground's bits 0 to 23, 24 to 31, the lights' << 3 for IR2 IR1 IR3
gfc		equ	$ba		; and the far one's two parts
gnow		equ	gres		; IR1 to IR3 of the vertex at work; the renderer's memory, like the next ones
gtint		equ	gres+3		; RGB << 15, as long as no RTPT comes; behind gmac's first words
gkind		equ	gquot		; bit 0 RGB, 1 fog, 2 with IR0
gcount		equ	gflag
gfog		equ	gir		; IR0 << 8

GFLAG	macro	n
	bset	#n-8,x:<gflag
	endm
GSEND	macro	reg
	jclr	#m_htde,x:<<m_hsr,*
	movep	reg,x:<<m_htx
	endm

	org	p:HIGH+xat+8*N_SLOT
gte_matrix
	move	#>gtmp,r1
	move	#>$80,y0
	move	#>$40000,y1
	do	#10,gm_factors
	GETW	x0
	mpy	x0,y0,a
	move	a0,x0			; << 8
	mpy	x0,y1,a
	move	a1,x:(r1)+		; << 3
gm_factors
	move	#gm,r4
	move	#4,n4
	do	#3,gm_places
	GETW	x0
	mpy	x0,y0,a
	move	a0,x0
	mpy	x0,y0,b			; the upper half << 16
	GETW	x0
	move	#>$ffff,a
	and	x0,a	b0,x0
	or	x0,a	b1,x1
	move	a1,y:(r4)+
	move	x1,y:(r4)+n4
gm_places
	move	#gm+2,r4
	move	#>gtmp,r1
	move	#3,n4
	move	x:(r1)+,x0		; R12 R11 R21 R13 R23 R22 R32 R31 - R33
	move	x0,y:(r4)+
	move	x:(r1)+,x0
	move	x0,y:(r4)+
	move	x:(r1)+,x1
	move	x:(r1)+,x0
	move	x0,y:(r4)+n4
	move	x:(r1)+,y0
	move	x:(r1)+,x0
	move	x0,y:(r4)+		; R22 R21 R23
	move	x1,y:(r4)+
	move	y0,y:(r4)+n4
	move	x:(r1)+,x0
	move	x0,y:(r4)+		; R32 R31 R33
	move	x:(r1)+,x0
	move	x0,y:(r4)+
	move	(r1)+
	move	x:(r1)+,x0
	move	x0,y:(r4)+
	jmp	<main_loop

gte_screen
	move	#gofx,r4
	move	#>$80,y0
	move	#>$8000,y1
	do	#2,gs_offsets
	GETW	x0
	mpy	x0,y0,a
	move	a0,x0
	mpy	x0,y1,a
	move	a1,y:(r4)+
	GETW	x0
	mpy	x0,y0,a
	move	a0,y:(r4)+
gs_offsets
	GETW	x0
	GETW	x0
	move	#>$ffff,a
	and	x0,a	#>$100000,y1
	move	a1,y:(r4)+
	GETW	x0
	GETW	x0
	mpy	x0,y0,a
	move	a0,x0
	mpy	x0,y1,a
	move	a1,y:(r4)+
	GETW	x0
	mpy	x0,y0,a	#>$80000,y1
	move	a0,x0
	mpy	x0,y1,a			; DQB's upper half << 28
	GETW	x0
	move	#>$ffff,b
	and	x0,b	#>$800,y1
	move	b1,x0
	mac	x0,y1,a
	move	a1,y:(r4)+
	move	a0,y:(r4)+
	move	#>gconst,r1
	do	#7,gs_constants
	move	p:(r1)+,x0
	move	x0,y:(r4)+
gs_constants
	jmp	<main_loop
gconst	dc	$80,32768,1024,$3fe000,512,$20000,$800000

GBEGIN	macro
	clr	a	#gres,r0
	move	a,x:<gflag
	move	#>gtab-HIGH,r3
	endm
; A word of the next vertices, taken while this one is at work
GNEXT	macro	more
	IF	more
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x:(r1)+
	ENDIF
	endm
; ac = MAC1 or MAC2, too large for 16 bits or -32768; may use y0
G16	macro	ac,n,back
	tst	ac	#>-32768,y0
	jmi	>_less
	move	#>32767,ac
	GFLAG	n
	jmp	>back
_less	cmp	y0,ac
	jge	>back
	tfr	y0,ac
	GFLAG	n
	jmp	>back
	endm
; a = a screen coordinate, whole part in a1, at or beyond +-1024: to its limits, flag n.  Keeps x1, y1
GSCREEN	macro	n,back
	move	#>32768,x0
	cmp	x0,a	#>-32768,x0
	jlt	>_a
	GFLAG	16
_a	cmp	x0,a
	jge	>_b
	GFLAG	15
_b	tst	a	#>-1024,x0
	jmi	>_c
	GFLAG	n
	move	#>1023,a
	jmp	>back
_c	cmp	x0,a
	jge	>back
	GFLAG	n
	move	#>-1024,a
	jmp	>back
	endm
; One vertex, its y x z in x1, x0, y1, all << 8: SZ SY SX to the host; SY and SX to X:(r0)+, too.  With MORE = 1
; it takes the six words of two more into X:(r1)+ on its way.  K names it; what is rare lies in GRARE
GPOINT	macro	k,more
	move	#gm,r4
	nop
	move	y:(r4)+,a
	move	y:(r4)+,a2
	move	y:(r4)+,y0
	mac	x1,y0,a	y:(r4)+,y0
	mac	x0,y0,a	y:(r4)+,y0
	mac	y1,y0,a	y:<gc32k,y0
	cmpm	y0,a	a1,x:<gmac+1
	move	a2,x:<gmac
	jge	>gp_1_\k
gp_1_good_\k
	GNEXT	more
	move	a1,a			; without the fraction
	asl	a	y:(r4)+,b
	move	y:(r4)+,b2
	move	a1,x:<gir
	move	y:(r4)+,y0
	mac	x1,y0,b	y:(r4)+,y0
	mac	x0,y0,b	y:(r4)+,y0
	mac	y1,y0,b	y:<gc32k,y0
	cmpm	y0,b	b1,x:<gmac+3
	move	b2,x:<gmac+2
	jge	>gp_2_\k
gp_2_good_\k
	GNEXT	more
	move	b1,b
	asl	b	y:(r4)+,a
	move	y:(r4)+,a2
	move	b1,x:<gir+1
	move	y:(r4)+,y0
	mac	x1,y0,a	y:(r4)+,y0
	mac	x0,y0,a	y:(r4)+,y0
	mac	y1,y0,a	y:<gc32k,y0
	tst	a	a1,x:<gmac+5
	move	a2,x:<gmac+4
	jmi	>gp_3_\k
	cmp	y0,a
	jge	>gp_3_\k
gp_3_good_\k
	move	a1,x0
	GSEND	a1
	GNEXT	more

	; H / SZ as the original finds it, in 1/65536
	move	x0,a
	asl	a	y:<gh,b
	cmp	a,b	#>64,y0
	jge	>gq_most_\k
	mpy	x0,y0,a	#>gpow-HIGH,r2
	move	a0,a
	rep	#5
	norm	r2,a
	tst	a	y:<gcnorm,x0
	jnn	>gq_near_\k
gq_normal_\k
	move	a1,x1			; SZ with its highest bit at bit 22
	GNEXT	more
	sub	x0,a	y:<gc512,y0
	move	a1,x0
	mpy	x0,y0,a	y:<gc8,y0
	move	a1,n3
	move	y:<gc20000,a
	move	x:(r3+n3),y1
	move	y0,a0
	mac	-x1,y1,a	#>32,y0
	move	a1,x0
	mpy	x0,y0,a	y1,b
	asl	b	a0,x0
	clr	a	b1,y0
	GNEXT	more
	move	y:<gc8,a0
	mac	x0,y0,a	y:<gh,x1
	move	x:(r2),y0
	mpy	x1,y0,b	a1,x0
	clr	b	b0,y0
	mpy	x0,y0,a	y:<gc8,b0
	asl	a	#>$1ffff,x0
	add	b,a
	cmp	x0,a	#>32,y0
	tgt	x0,a
	GNEXT	more
gq_have_\k
	move	a1,x0
	mpy	x0,y0,a	y:<gc1k,y1
	move	a0,x1
	move	x1,x:<gquot

	move	y:<gofy,a
	move	y:<gofy+1,a0
	move	x:<gir+1,y0
	mac	x1,y0,a
	cmpm	y1,a
	jge	>gp_4_\k
gp_4_good_\k
	move	a1,x:(r0)+
	move	a1,n4
	move	y:<gofx,a
	move	y:<gofx+1,a0
	move	x:<gir,y0
	mac	x1,y0,a
	cmpm	y1,a
	jge	>gp_5_\k
gp_5_good_\k
	move	a1,x:(r0)+
	GSEND	n4			; both at once: the host looks for the first only
	GSEND	a1
	endm
GRARE	macro	k,more
gp_1_\k
	G16	a,24,gp_1_good_\k
gp_2_\k
	G16	b,23,gp_2_good_\k
gp_3_\k
	cmp	y0,a	#>-32768,y1	; MAC3 < 0 or >= 32768
	jge	>gp_far_\k
	cmp	y1,a
	jge	>gp_near_\k
gp_far_\k
	GFLAG	22
gp_near_\k
	tst	a	#>65536,x0
	jmi	>gp_behind_\k
	cmp	x0,a
	jlt	>gp_3_good_\k
	move	#>65535,a
	GFLAG	18
	jmp	>gp_3_good_\k
gp_behind_\k
	clr	a
	GFLAG	18
	jmp	>gp_3_good_\k
gq_near_\k
	rep	#10
	norm	r2,a
	jmp	>gq_normal_\k
gq_most_\k
	GNEXT	more
	GNEXT	more
	GNEXT	more
	GFLAG	17
	move	#>$1ffff,a
	move	#>32,y0
	jmp	>gq_have_\k
gp_4_\k
	GSCREEN	13,gp_4_good_\k
gp_5_\k
	GSCREEN	14,gp_5_good_\k
	endm
; The next vertex from X:(r1)+ or from the host
GTAKE	macro
	move	x:(r1)+,x0
	mpy	x0,y0,a	x:(r1)+,x0
	mpy	x0,y0,b	x:(r1)+,x0
	mpy	x0,y0,a	a0,x1
	move	b0,x0
	move	a0,y1
	endm
GVERTEX	macro
	move	y:<gc80,y0
	GETW	x0
	mpy	x0,y0,a
	GETW	x0
	mpy	x0,y0,b	a0,x1
	GETW	x0
	mpy	x0,y0,a	b0,x0
	move	a0,y1
	endm

gte_rtps
	GBEGIN
	GVERTEX
	GPOINT	s,0
	jsr	>gte_last
	GSEND	a1
	jmp	<main_loop
gte_rtpt
	GBEGIN
	GVERTEX
	move	#ginput,r1
	GPOINT	a,1
	move	#ginput,r1
	move	y:<gc80,y0
	GTAKE
	GPOINT	b,0
	move	y:<gc80,y0
	GTAKE
	GPOINT	c,0
	jsr	>gte_last
	GSEND	a1
	move	x:<gres+1,x0		; twice the triangle's area
	move	x:<gres+3,a
	sub	x0,a	x:<gres+5,b
	sub	x0,b	x:<gres,x1
	move	a1,x0
	move	x:<gres+2,a
	sub	x1,a	b1,y0
	move	x:<gres+4,b
	sub	x1,b	a1,x1
	move	b1,y1
	mpy	x0,y1,a
	mac	-x1,y0,a
	asr	a
	GSEND	a0
	jmp	<main_loop
; What the last vertex left behind
gte_rest
	move	#gmac,r1
	do	#6,gr_places
	jclr	#m_htde,x:<<m_hsr,*
	movep	x:(r1)+,x:<<m_htx
gr_places
	jmp	<main_loop
gte_fog
	move	x:<gir0,x0
	GSEND	x0
	move	x:<gmac0,x0
	GSEND	x0
	move	x:<gmac0+1,x0
	GSEND	x0
	jmp	<main_loop

; ---- Light ------------------------------------------------------------------
; Ten words in the order of a matrix to nine factors << 3 at X:(r3)+, N3 more behind each third.  A place's
; order: for y x z, or IR2 IR1 IR3
gl_matrix
	move	#gtmp,r1
	move	#>$80,y0
	move	#>$40000,y1
	do	#10,gl_ten
	GETW	x0
	mpy	x0,y0,a
	move	a0,x0
	mpy	x0,y1,a
	move	a1,x:(r1)+
gl_ten
	move	#gtmp,r1
	move	#>gorder-HIGH,r2
	do	#3,gl_rows
	do	#3,gl_row
	move	x:(r2)+,n1
	nop
	move	x:(r1+n1),x0
	move	x0,x:(r3)+
gl_row
	move	(r3)+n3
gl_rows
	rts
gorder	dc	0,1,3,5,2,4,6,7,9
; Three long numbers to two words each at X:(r3)+, N3 more behind them
gl_longs
	move	#>$80,y0
	do	#3,gl_three
	GETW	x0
	mpy	x0,y0,a
	move	a0,x0
	mpy	x0,y0,b
	GETW	x0
	move	#>$ffff,a
	and	x0,a	b0,x0
	or	x0,a	b1,x1
	move	a1,x:(r3)+
	move	x1,x:(r3)+
	move	(r3)+n3
gl_three
	rts
gte_lights
	move	#glm,r3
	move	#0,n3
	jsr	>gl_matrix
	jmp	<main_loop
gte_colours
	move	#gbk,r3
	move	#3,n3
	jsr	>gl_longs
	move	#gbk+2,r3
	move	#2,n3
	jsr	>gl_matrix
	move	#gfc,r3
	move	#0,n3
	jsr	>gl_longs
	jmp	<main_loop

; IR1 to IR3 one after the other to a byte in b, y0 = 2^(8 * k), and the next y0
GBYTE	macro	next
	move	x:(r1)+,a
	cmp	x1,a
	tgt	x1,a
	move	a1,x0
	mpy	x0,y1,a
	move	a1,x0
	mac	x0,y0,b	#>next,y0
	endm
GKIND	macro	vertices,kind
	move	#>vertices,x0
	move	#>kind,a
	jmp	>gl_start
	endm
gte_ncs	GKIND	1,0
gte_nct	GKIND	3,0
gte_nccs
	GKIND	1,1
gte_ncct
	GKIND	3,1
gte_ncds
	GKIND	1,3
gte_ncds0
	GKIND	1,7
gl_start
	move	a1,x:<gkind
	move	x0,x:<gcount
	jclr	#0,x:<gkind,gl_white
	GETW	x0
	move	x0,a
	lsr	a	#>$7f8000,y0
	and	y0,a	#>$ff00,b
	and	x0,b	a1,x:<gtint+2
	move	b1,x1
	move	#>$40,y1
	mpy	x1,y1,b	#>$ff,a
	and	x0,a	b0,x:<gtint+1
	move	a1,x1
	move	#>$4000,y1
	mpy	x1,y1,a
	move	a0,x:<gtint
	jclr	#1,x:<gkind,gl_white
	jclr	#2,x:<gkind,gl_has
	GETW	x0
	move	x0,x:<gir0
gl_has	move	x:<gir0,x0
	move	#>$80,y0
	mpy	x0,y0,a
	move	a0,x:<gfog
gl_white
	do	x:<gcount,gl_vertices
	jsr	>gl_vertex
	GSEND	b0
gl_vertices
	jmp	<main_loop

gl_vertex
	GVERTEX
	move	#glm,r4
	move	#gnow,r1
	move	#>32767,b
	move	x:(r4)+,y0
	do	#3,gl_dim
	mpy	x1,y0,a	x:(r4)+,y0
	mac	x0,y0,a	x:(r4)+,y0
	mac	y1,y0,a	#0,y0
	tst	a
	tmi	y0,a
	cmp	b,a	x:(r4)+,y0		; the next row's first one
	tgt	b,a
	move	a1,x:(r1)+
gl_dim
	move	#gnow,r1
	move	#>$80,y0
	move	x:(r1)+,x0
	mpy	x0,y0,a	x:(r1)+,x0
	mpy	x0,y0,b	x:(r1)+,x0
	mpy	x0,y0,a	a0,x0			; IR1, IR2 and IR3 << 8
	move	b0,x1
	move	a0,y1
	move	#gbk,r4
	move	#gnow,r1
	move	#gmac,r0
	move	#>32767,b
	do	#3,gl_lit
	move	x:(r4)+,a
	move	x:(r4)+,a2
	move	x:(r4)+,y0
	mac	x1,y0,a	x:(r4)+,y0
	mac	x0,y0,a	x:(r4)+,y0
	mac	y1,y0,a	#0,y0
	move	a2,x:(r0)+
	tst	a	a1,x:(r0)+
	tmi	y0,a
	cmp	b,a
	tgt	b,a
	move	a1,x:(r1)+
gl_lit
	jclr	#0,x:<gkind,gl_bytes
	move	#gnow,r1
	move	#gtint,r2
	move	#gmac,r0
	jset	#1,x:<gkind,gl_foggy
	clr	b
	do	#3,gl_bytes
	move	x:(r1),x0
	move	x:(r2)+,y0
	mpy	x0,y0,a	b,x:(r0)+
	move	a1,x:(r1)+
	move	a1,x:(r0)+
gl_bytes				; at most 4095, without its last four bits
	move	#gnow,r1
	move	#>$fff,x1
	move	#>$80000,y1
	clr	b	#>1,y0
	GBYTE	$100
	GBYTE	$10000
	GBYTE	0
	asr	b
	rts
gl_foggy				; and the way to the far colour, as far as the fog goes
	move	#gfc,r4
	move	#>32767,x1
	move	#>-32768,y1
	do	#3,gl_fogged
	move	x:(r4)+,b
	move	x:(r4)+,b2
	move	x:(r1),x0
	move	x:(r2)+,y0
	mac	-x0,y0,b
	cmp	x1,b
	tgt	x1,b
	cmp	y1,b
	tlt	y1,b
	mpy	x0,y0,a	#>4,y0
	move	b1,x0
	mpy	x0,y0,b	x:<gfog,y0
	move	b0,x0
	mac	x0,y0,a	#0,x0
	move	a2,x:(r0)+
	tst	a	a1,x:(r0)+
	tmi	x0,a
	cmp	x1,a
	tgt	x1,a
	move	a1,x:(r1)+
gl_fogged
	jmp	>gl_bytes
	GRARE	s,0
	GRARE	a,1
	GRARE	b,0
	GRARE	c,0

; What only the last vertex has: IR0 and MAC0, and the flags' sum, which come back in a1
gte_last
	move	y:<gdqb,a
	move	y:<gdqb+1,a0
	move	x:<gquot,x1
	move	y:<gdqa,y0
	mac	x1,y0,a	#>$80000,x0
	move	a1,x:<gmac0
	move	a0,x:<gmac0+1
	cmp	x0,a	#>-$80000,x0
	jlt	>gl_under
	GFLAG	16
gl_under
	cmp	x0,a	#>$1001,x0
	jge	>gl_over
	GFLAG	15
gl_over	tst	a
	jmi	>gl_none
	cmp	x0,a
	jlt	>gl_fog
	move	#>$1000,a
	jmp	>gl_most
gl_none	clr	a
gl_most	GFLAG	12
gl_fog	move	a1,x:<gir0
	move	x:<gflag,a
	tst	a	#>$187e0,x0
	jeq	>gl_end
	move	a1,y0
	and	x0,a	y0,b
	jeq	>gl_few
	move	#>$800000,x0
	or	x0,b
gl_few	move	b1,a
gl_end	rts

; ---- A block of a sound's samples ----------------------------------------------------------------------------------------
; First all 28 of them, x = the four bits >> shift + (last * f + before * g + 32) / 64, half of it at first; then the codes
; of the means of the means of neighbours, and of every other mean.
sbuf		equ	$c0		; X: the two before and 28
smean		equ	$de		; the last two's mean
sones		equ	$e0		; to get four bits to the top: modulo 4
smade		equ	$e4		; two codes
sring		equ	$e0		; Y: modulo 5 and
sring2		equ	$e8		; modulo 8

CODE	macro				; B: a value; A1: its code, bits 14 to 21.  Linear up to 1/8, then an eighth as steep
	tfr	y0,a	b,x0	y:(r4)+,y0
	tmi	y0,a
	mac	x0,x1,a	y:(r4)+,y0
	cmpm	x1,b
	tlt	x0,a
	and	y1,a
	endm
MEANS	macro				; the next sample's in X:smean, that with the one before in B
	move	x:(r1)+,x0
	move	x:(r1),a
	add	x0,a	x:(r2),b
	asr	a
	add	a,b	a,x:(r2)
	asr	b
	endm
gte_sound
	move	#>sring,r4
	move	#>sbuf,r1
	do	#3,gs_factors
	GETW	y0
	move	y0,y:(r4)+
gs_factors
	do	#2,gs_state
	GETW	x0
	move	x0,x:(r1)+
gs_state
	move	#>$40,y0
	move	y0,y:(r4)+
	move	#>$ffff00,y0
	move	y0,y:(r4)+
	move	#>sones,r0
	move	#>$80000,x0
	move	x0,x:(r0)+
	move	#>$8000,x0
	move	x0,x:(r0)+
	move	#>$800,x0
	move	x0,x:(r0)+
	move	#>$80,x0
	move	x0,x:(r0)+
	move	#>sones,r0
	move	#>sring,r4
	move	#>sbuf,r1
	move	#3,m0
	move	#4,m4
	move	#>$f00000,y1
	move	x:(r0)+,x0
	do	#7,gs_four
	GETW	x1
	dup	4
	mpy	x0,x1,a	y:(r4)+,y0
	move	a0,a1
	and	y1,a
	move	a1,x0
	mpy	x0,y0,a	x:(r1)+,x0	y:(r4)+,y0
	mac	x0,y0,a	x:(r1)+,x0	y:(r4)+,y0
	mac	x0,y0,a	y:(r4)+,y0
	add	y0,a	y:(r4)+,y0
	asl	a
	and	y0,a	x:(r0)+,x0
	move	a,x:(r1)-
	endm
gs_four
	move	#>$ffff,m0
	move	#>sring2,r4
	move	#7,m4
	move	#>$f20000,x1		; -56/512, 56/512
	move	#>$0e0000,y0
	do	#2,gs_ring
	move	x1,y:(r4)+
	move	y0,y:(r4)+
gs_ring
	move	x1,y:(r4)+
	move	#>$80,x1
	move	x1,y:(r4)+
	move	#>$8000,x1
	move	x1,y:(r4)+
	move	y0,y:(r4)+		; and r4 is where it was
	move	#>$100000,x1
	move	#>$3fc000,y1
	move	#>smean,r2
	move	#>smade,r3
	move	#>sbuf,r1
	nop
	move	x:(r1)+,x0
	move	x:(r1),a
	add	x0,a
	asr	a
	move	a,x:(r2)
	do	#14,gs_two
	MEANS
	CODE
	move	a1,x:(r3)+
	MEANS
	CODE
	move	a1,x:(r3)
	move	x:(r2),b
	tst	b
	CODE
	move	a1,x0
	mpy	x0,y0,a	x:(r3)-,x0	y:(r4)+,y0
	mac	x0,y0,a	x:(r3),x0	y:(r4)+,y0
	add	x0,a
	asl	a
	asl	a
	GSEND	a1
gs_two
	move	#>$ffff,m4
	GSEND	x:(r1)-
	GSEND	x:(r1)
	jmp	<main_loop

; 2^(5 + shift), backwards; and what the original starts its division with, << 8
	dc	$100000,$80000,$40000,$20000,$10000,$8000,$4000,$2000
	dc	$1000,$800,$400,$200,$100,$80,$40
gpow	dc	$20
gtab
	dc	$20000,$1fe00,$1fc00,$1fa00,$1f800,$1f600,$1f400,$1f200
	dc	$1f000,$1ef00,$1ed00,$1eb00,$1e900,$1e700,$1e500,$1e400
	dc	$1e200,$1e000,$1de00,$1dd00,$1db00,$1d900,$1d700,$1d600
	dc	$1d400,$1d200,$1d100,$1cf00,$1ce00,$1cc00,$1ca00,$1c900
	dc	$1c700,$1c600,$1c400,$1c200,$1c100,$1bf00,$1be00,$1bc00
	dc	$1bb00,$1b900,$1b800,$1b600,$1b500,$1b300,$1b200,$1b100
	dc	$1af00,$1ae00,$1ac00,$1ab00,$1aa00,$1a800,$1a700,$1a500
	dc	$1a400,$1a300,$1a100,$1a000,$19f00,$19d00,$19c00,$19b00
	dc	$19a00,$19800,$19700,$19600,$19500,$19300,$19200,$19100
	dc	$19000,$18e00,$18d00,$18c00,$18b00,$18a00,$18800,$18700
	dc	$18600,$18500,$18400,$18300,$18200,$18000,$17f00,$17e00
	dc	$17d00,$17c00,$17b00,$17a00,$17900,$17800,$17600,$17500
	dc	$17400,$17300,$17200,$17100,$17000,$16f00,$16e00,$16d00
	dc	$16c00,$16b00,$16a00,$16900,$16800,$16700,$16600,$16500
	dc	$16400,$16300,$16200,$16100,$16000,$15f00,$15e00,$15e00
	dc	$15d00,$15c00,$15b00,$15a00,$15900,$15800,$15700,$15600
	dc	$15500,$15400,$15400,$15300,$15200,$15100,$15000,$14f00
	dc	$14e00,$14e00,$14d00,$14c00,$14b00,$14a00,$14900,$14900
	dc	$14800,$14700,$14600,$14500,$14400,$14400,$14300,$14200
	dc	$14100,$14000,$14000,$13f00,$13e00,$13d00,$13d00,$13c00
	dc	$13b00,$13a00,$13a00,$13900,$13800,$13700,$13700,$13600
	dc	$13500,$13400,$13400,$13300,$13200,$13200,$13100,$13000
	dc	$12f00,$12f00,$12e00,$12d00,$12d00,$12c00,$12b00,$12b00
	dc	$12a00,$12900,$12900,$12800,$12700,$12700,$12600,$12500
	dc	$12500,$12400,$12300,$12300,$12200,$12100,$12100,$12000
	dc	$11f00,$11f00,$11e00,$11e00,$11d00,$11c00,$11c00,$11b00
	dc	$11a00,$11a00,$11900,$11900,$11800,$11700,$11700,$11600
	dc	$11600,$11500,$11500,$11400,$11300,$11300,$11200,$11200
	dc	$11100,$11000,$11000,$10f00,$10f00,$10e00,$10e00,$10d00
	dc	$10d00,$10c00,$10b00,$10b00,$10a00,$10a00,$10900,$10900
	dc	$10800,$10800,$10700,$10700,$10600,$10600,$10500,$10500
	dc	$10400,$10400,$10300,$10300,$10200,$10200,$10100,$10100
	dc	$10100
