; -----------------------------------------------------------------------------
; The manta demo's part of ps1_dsp.asm (OPTIMIZATION.md section 1.5b)
;
; It lies in X memory from X:XHIGH on, together with its tables, and holds what the
; original computes on the PlayStation's CPU: the behaviour of 200 fish, the morphs,
; the directions of the three nearest ones, which are models, and the pictures of the
; others.  So the host only sends some fifty words a picture.
;
; FRAME (3): n, then n steps of: 1 if the fish take fright, the manta's place (x, y, z)
;            the manta's matrix in the order of the T-Rex's: z, m6 m7 m8,
;            x, m2 m0 m1, y, m3 m4 m5 (the nine << 3)
;            the camera's z in view space, the viewer's in the world
;            weights << 9 of the manta's three keys and the fish's two
;
; A fish, nine words from Y:YSTATE: x y z, its velocity, its direction (0..31), its
; picture counter and the angle it was last shown at.
; A fish's picture, eight words from X:XRECORD: depth (0: none), then as in the
; original's 640 x 240 its left edge, width, top and height, 16 * pose + angle, and
; 16 * pose + haze.
; -----------------------------------------------------------------------------
KICK48		equ	174763			; 2^23/48, rounded up
FAR48		equ	32640			; more depth than HEADS buckets of 16

; ---- Variables of FRAME.  They take the place of the triangles' constants, which
; are kept in X:v_kept meanwhile, but for K12 and those of over_frame.
s_800		equ	k12
s_500		equ	k500
s_round		equ	kround
s_mask		equ	kmask
s_qmin		equ	kqmin
s_inc		equ	0			; L: 0 : 12345
	org	x:k16
s_360		ds	1			; from the list at s_list
s_20		ds	1
s_15		ds	1
s_221		ds	1
s_442		ds	1
s_383		ds	1
s_151		ds	1
s_1023		ds	1
s_16		ds	1
s_31		ds	1
s_8		ds	1
s_400		ds	1
s_300		ds	1
s_140		ds	1
s_35		ds	1
s_k48		ds	1
s_24		ds	1
s_al		ds	1			; 1103515245 mod 2^24, and
s_ah		ds	1			; what is above it, + 1 as that is negative
s_way		ds	1			; 1, -4 or -1 ways to the manta, << 19
s_way4		ds	1
s_wayb		ds	1
S_LISTED	equ	*-k16
	IF	S_LISTED>over-k16
	FAIL	'constants of FRAME'
	ENDIF
	org	x:kbytes
s_near0		ds	1			; from the list, too.  The nearest three:
s_near1		ds	1			; depth
s_near2		ds	1
s_idx0		ds	1			; and record
s_idx1		ds	1
s_idx2		ds	1
s_zmin		ds	1			; of the pictures
s_zmax		ds	1
S_LISTED2	equ	*-kbytes
s_low		ds	1			; random number, 24 bits and the rest
s_high		ds	1
s_mx		ds	1			; the manta
s_my		ds	1
s_mz		ds	1
s_dx		ds	1			; from it to the fish
s_dy		ds	1
s_dz		ds	1
s_rnd		ds	1			; 15 bits
s_ex		ds	1			; change of its velocity
s_ez		ds	1
s_all		ds	1			; ways to the manta for all of them, or
s_in		ds	1			; bit 0: one has been inside its box
s_vx		ds	1
s_vz		ds	1
s_tz		ds	1			; the camera's z
s_eye		ds	1			; the viewer's
S_LAST		equ	*-kbytes
	IF	S_LAST>xtop-kbytes
	FAIL	'variables of FRAME'
	ENDIF
s_depth		equ	s_dy
s_haze		equ	s_dz
	org	y:rowy
s_left		ds	1
s_at		ds	1			; the next one
s_w		ds	5			; weights
	org	y:lse
s_steps		ds	48			; up to twelve

; Variables of PICTURE, where the T-Rex has constants for its light, and of the
; triangles' edges
p_grain		equ	kfogk			; buckets per depth
p_c0		equ	xl			; L: column where U would be 0
p_v		equ	xr			; L: row of the picture : fraction
p_dv		equ	stl
p_inv		equ	knormk			; columns per texel / 8
p_u		equ	knorm			; its place in the texture, a step added
p_vt		equ	kamb
p_lines		equ	kfogk			; its rows' runs
p_run		equ	kfogc
p_word		equ	kfogmax			; mask of the next row

	org	p:HIGH+XHIGH
v_low		equ	XHIGH			; X: kept between pictures
	dc	V_LOW
v_high		equ	XHIGH+1
	dc	V_HIGH
v_count		equ	XHIGH+2			; steps of fright
	dc	10
v_zmin		equ	XHIGH+3			; nearest and farthest picture
	dc	0
v_zmax		equ	XHIGH+4
	dc	0
v_kept		equ	XHIGH+5
	dup	64
	dc	0
	endm

s_list
	dc	360,20,15,221,442,383,151,1023,16,31,8
	dc	400,300,140,35,KICK48,24,$c64e6d,$42
	dc	$080000,-$200000,-$080000
s_list2
	dc	$7fffff,$7fffff,$7fffff,XRECORD,XRECORD+8,XRECORD+16
	dc	$7fffff,0

; Direction of (A, B), 0..31 as the original's table has it: A1.  R1 = X:XANGLE
DIRECTION	macro
	move	a,x1
	move	b,y1
	abs	a
	abs	b	a,x0
	cmp	x0,b	b,y0
	jgt	>_steep
	asr	b				; C = 0
	rep	#8
	div	x0,b				; 64 * |y| / |x|
	move	b0,n1
	nop
	move	x:(r1+n1),a
	jmp	>_signs
_steep	tfr	x0,a
	asr	a
	rep	#8
	div	y0,a
	move	a0,n1
	move	x:<s_8,a
	move	x:(r1+n1),x0
	sub	x0,a
_signs	jclr	#23,x1,_right
	neg	a	x:<s_16,x0
	add	x0,a
_right	jclr	#23,y1,_up
	neg	a
_up	move	x:<s_31,x0
	and	x0,a
	endm

; =============================================================================
school_frame
	jsr	<overlay			; the projection's constants
	move	#0,r0
	move	#>v_kept,r1
	do	#64,frame_keep
	move	x:(r0)+,x0
	move	x0,x:(r1)+
frame_keep
	move	#>s_list,r0
	move	#k16,r1
	do	#S_LISTED,frame_list
	move	p:(r0)+,x0
	move	x0,x:(r1)+
frame_list
	move	#kbytes,r1
	do	#S_LISTED2,frame_list2
	move	p:(r0)+,x0
	move	x0,x:(r1)+
frame_list2
	move	#0,x0
	move	x0,x:<s_inc
	move	#>12345,x0
	move	x0,y:<s_inc
	move	x:>v_low,x0
	move	x0,x:<s_low
	move	x:>v_high,x0
	move	x0,x:<s_high

	GETW	x0				; all of it, then the host is free
	move	x0,y:<s_left
	move	#s_steps,r4
	do	x0,frame_steps
	do	#4,frame_step
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,y:(r4)+
frame_step
	nop
frame_steps
	move	#matrix,r4
	do	#12,frame_matrix
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,y:(r4)+
frame_matrix
	GETW	x0
	move	x0,x:<s_tz
	GETW	x0
	move	x0,x:<s_eye
	move	#s_w,r4
	do	#5,frame_weights
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,y:(r4)+
frame_weights

; ---- The school's steps ------------------------------------------------------
	move	#>s_steps,x0
	move	x0,y:<s_at
	move	#>XWAY,r0
	move	#>XANGLE,r1
	move	#>XKICK,r2
step_next
	move	y:<s_at,r4
	move	x:>v_count,b		; fright wears off in as many steps
	move	y:(r4)+,a			; as it lasted, 31 at most
	tst	a	#>1,x0
	jne	>step_fright
	tst	b	x:<s_way,x1
	jeq	>step_go
	sub	x0,b
	jmp	>step_count
step_fright
	add	x0,b	x:<s_31,x1
	and	x1,b	x:<s_way,x1
step_count
	tst	b
	jeq	>step_go
	move	x:<s_way4,x1
step_go
	move	b1,x:>v_count
	move	x1,x:<s_all
	clr	a
	move	a,x:<s_in
	move	y:(r4)+,x0
	move	x0,x:<s_mx
	move	y:(r4)+,x0
	move	x0,x:<s_my
	move	y:(r4)+,x0
	move	x0,x:<s_mz
	move	r4,y:<s_at
	move	#>YSTATE,r6
	do	#N_FISH,fish_end
	move	r6,r5
	; From the manta to it, and whether it is inside the manta's box
	move	x:<s_mx,x0
	move	y:(r6)+,a
	sub	x0,a	x:<s_my,x0
	move	a1,x:<s_dx
	abs	a	y:(r6)+,b
	sub	x0,b	x:<s_400,x0
	cmp	x0,a	x:<s_mz,x1
	move	b1,x:<s_dy
	move	y:(r6)+,a
	jge	>fish_out_x
	sub	x1,a
	move	a1,x:<s_dz
	abs	a
	cmp	x0,a	b,a
	jge	>fish_out
	abs	a	x:<s_300,x0
	cmp	x0,a
	jge	>fish_out
	bset	#0,x:<s_in			; and for all that follow
	jmp	>fish_out
fish_out_x
	sub	x1,a
	move	a1,x:<s_dz
fish_out
	; The BIOS's random number: x * 1103515245 + 12345, bits 16 to 30
	move	x:<s_low,x0
	move	x:<s_al,y0
	mpy	x0,y0,a	x:<s_high,x1
	asr	a	x:<s_ah,y1
	mpy	x0,y1,b
	mac	x1,y0,b
	asr	b	l:<s_inc,y
	add	y,a	b0,x0
	add	x0,a	#>1,x0
	move	a0,x:<s_low
	tfr	a,b	#>$007fff,x1
	jclr	#23,x:<s_low,fish_rnd		; signed: the rest makes up for it
	add	x0,b
fish_rnd
	move	b1,x:<s_high
	rep	#8
	asl	a
	and	x1,a	x:<s_k48,y0
	move	a1,x0
	mpy	x0,y0,b	a1,x:<s_rnd
	move	b1,x1
	move	x:<s_24,y0
	mpy	x1,y0,b
	tfr	x0,a	b0,x1
	sub	x1,a				; r % 48
	lsl	a
	move	a1,n2
	move	x:<s_dx,a
	lua	(r2)+n2,r3
	move	x:<s_dz,b
	move	x:(r3)+,x0
	move	x0,x:<s_ex
	move	x:(r3),x0
	move	x0,x:<s_ez
	; Which way the manta is, in eighths
	DIRECTION
	move	#>%11100,x0
	and	x0,a	x:<s_all,y0
	lsr	a
	move	a1,n0
	jclr	#0,x:<s_in,fish_way
	clr	a	x:<s_wayb,y0
	jset	#8,x:<s_rnd,fish_way
	move	a,y0
fish_way
	lua	(r0)+n0,r3
	; The new velocity
	move	x:<s_ex,a
	move	x:(r3)+,x0
	mac	x0,y0,a	y:(r6)+,x1
	add	x1,a	x:<s_140,x0
	cmp	x0,a	x:<s_ez,b
	tgt	x0,a
	move	x:(r3)-,x1
	mac	x1,y0,b	y:(r6)+,y1		; Y1 = vy
	neg	a	y:(r6)+,x1
	cmp	x0,a
	tgt	x0,a
	add	x1,b	a1,y0			; Y0 = -vx
	cmp	x0,b	x:<s_rnd,x1
	tgt	x0,b
	neg	b
	cmp	x0,b	#>$4000,x0
	jle	>fish_vz
	move	x:<s_140,b
fish_vz
	move	b1,x:<s_vz			; -vz
	; Up or down: 0..3 less 1 below the manta (y is down) or less 2
	mpy	x1,x0,a	#>3,x0			; r >> 9
	and	x0,a	x:<s_dy,b
	move	a1,a
	tst	b	#>1,x0
	jmi	>fish_down
	sub	x0,a
fish_down
	sub	x0,a	x:<s_35,x0
	add	y1,a
	cmp	x0,a
	tgt	x0,a
	neg	a
	cmp	x0,a
	tgt	x0,a
	neg	a	#>50,x1
	move	a1,y1				; Y1 = vy
	; Nearly still: along the way
	move	x:<s_vz,b
	tfr	y0,a
	abs	a
	abs	b
	add	b,a	x:<s_vz,b
	cmp	x1,a	y0,a
	jge	>fish_moves
	move	x:<s_way,y0
	move	x:(r3)+,x0
	mac	-x0,y0,a
	move	x:(r3),x0
	mac	-x0,y0,b
fish_moves
	move	a1,x:<s_vx
	move	b1,x:<s_vz
	; It moves on by half of that
	neg	a	y:(r5),x0
	neg	b	a1,x1
	asr	a
	move	a1,a
	add	x0,a	b1,y0
	asr	b	a1,y:(r5)+
	tfr	y1,a	y:(r5),x0
	asr	a	b1,b
	move	a1,a
	add	x0,a
	move	a1,y:(r5)+
	move	y:(r5),x0
	add	x0,b
	move	b1,y:(r5)+
	move	x1,y:(r5)+
	move	y1,y:(r5)+
	move	y0,y:(r5)+
	move	x:<s_vx,a
	move	x:<s_vz,b
	DIRECTION
	move	a1,y:(r6)+
	; and sometimes its picture changes
	move	x:<s_rnd,a
	move	#>$7000,x0
	and	x0,a	y:(r6),b
	jne	>fish_same
	move	#>1,x0
	add	x0,b
fish_same
	move	b1,y:(r6)+
	move	(r6)+
fish_end
	move	y:<s_left,a
	move	#>1,x0
	sub	x0,a
	move	a1,y:<s_left
	jne	>step_next
	move	x:<s_low,x0
	move	x0,x:>v_low
	move	x:<s_high,x0
	move	x0,x:>v_high

; ---- Morphs: x' = x + (delta * weight >> 12) for each key ---------------------
MORPHED	macro	base,from,moved			; back to the pose without a key
	move	#>base,r4
	move	#>XWORK+3*(from),r0
	do	#3*(moved),_copied
	move	y:(r4)+,x0
	move	x0,x:(r0)+
_copied
	endm
KEY	macro	weight,delta,from,moved
	move	y:<weight,x0
	tfr	x0,a	#>$ffff00,x1
	tst	a	#>delta,r4
	jeq	>_none
	move	#>XWORK+3*(from),r0
	move	y:(r4)+,y1
	do	#3*(moved),_keyed
	mpy	x0,y1,a	x:(r0),b	y:(r4)+,y1
	and	x1,a
	add	a,b
	move	b1,x:(r0)+
_keyed
_none
	endm
school_morphs
	MORPHED	YBMANTA,MANTA_FROM,MANTA_MOVED
	KEY	s_w,YKMANTA0,MANTA_KEY0,MANTA_LEN0
	KEY	s_w+1,YKMANTA1,MANTA_KEY1,MANTA_LEN1
	KEY	s_w+2,YKMANTA2,MANTA_KEY2,MANTA_LEN2
	MORPHED	YBFISH,N_MANTA+FISH_FROM,FISH_MOVED
	KEY	s_w+3,YKFISH0,N_MANTA+FISH_KEY0,FISH_LEN0
	KEY	s_w+4,YKFISH1,N_MANTA+FISH_KEY1,FISH_LEN1

; ---- The manta ---------------------------------------------------------------
	move	#>XWORK,r0
	move	#>xproj+3,r1
	move	#>N_MANTA,x0
	jsr	>vertices

; ---- Pictures of the fish ----------------------------------------------------
; A rectangle of 442 x 176 around each that faces the viewer; the three nearest
; ones among those that are to be seen become models instead.
school_shown
	move	r1,x:<s_dx			; where their vertices go
	move	#>YSTATE,r6
	move	#>XRECORD,r5
	move	#>XANGLE,r1
	move	#>XPICTURE,r2
	move	#8,n5
	move	#9,n6
	do	#N_FISH,show_end
	move	r6,r4
	move	x:<s_800,y1
	move	(r4)+
	move	(r4)+
	move	y:(r4)-,x0
	mpy	x0,y1,a	x:<s_tz,x1		; z * 4097 >> 12
	add	x0,a	(r4)-
	add	x1,a
	move	a1,x1				; X1 = depth
	move	x:<s_500,a
	cmp	x1,a	x:<s_round,y0
	jge	>show_none
	andi	#$fe,ccr
	rep	#24
	div	x1,a
	move	a0,a
	add	y0,a	x:<s_mask,x0
	and	x0,a	x:<s_qmin,x0
	cmp	x0,a	a1,y0			; Y0 = H / z << 22
	jlt	>show_none
	lua	(r5)+,r3
	move	y:(r4)+,a			; left and right
	move	x:<s_221,x0
	sub	x0,a	x1,x:<s_depth
	move	a1,x0
	mpy	x0,y1,b	x:<s_442,x1
	add	x0,b
	add	x1,a	b1,x0
	mpy	x0,y0,b	a1,x1
	mpy	x1,y1,a
	add	x1,a
	asl	b	a1,x1
	mpy	x1,y0,a	b1,b
	asl	a	x:<s_383,x0
	cmpm	x0,b	a1,a
	jgt	>show_none
	move	x:<s_1023,x1
	cmp	x1,a	#>320,x0
	jgt	>show_none
	sub	b,a
	add	x0,b	#>88,x0
	move	b1,x:(r3)+
	move	a1,x:(r3)+
	move	y:(r4)+,a			; top and bottom
	tfr	a,b
	sub	x0,a
	add	x0,b
	asr	a
	asr	b	a1,x0
	mpy	x0,y0,a	b1,x0
	mpy	x0,y0,b	x:<s_151,x0
	asl	a
	asl	b	a1,a
	cmpm	x0,a	b1,b
	jgt	>show_none
	cmp	x1,b	#>120,x0
	jgt	>show_none
	sub	a,b
	add	x0,a
	move	a1,x:(r3)+
	move	b1,x:(r3)+
	; Haze: 0x1400000 - 2880 * H / z in steps of 2^20, 0..15
	move	x:<s_20,b
	move	x:<s_360,x1
	mac	-x1,y0,b	x:<s_15,x0
	move	b1,b
	tst	b	#>0,x1
	tmi	x1,b
	cmp	x0,b
	tgt	x0,b
	move	b1,x:<s_haze
	; From the viewer to it, from there its own direction, two of 32 a picture
	move	x:<s_eye,b
	move	y:(r4)-,x0
	sub	x0,b	(r4)-
	move	y:(r4),a
	neg	a	#6,n4
	DIRECTION
	neg	a	(r4)+n4
	move	y:(r4)+,x0			; its direction
	add	x0,a	x:<s_16,x1
	add	x1,a	x:<s_31,x0
	and	x0,a	y:(r4)+,b		; its picture counter
	lsr	a	#>3,x0
	and	x0,b	a1,x1
	cmp	x0,b	#>1,x0
	teq	x0,b
	asl	b
	asl	b
	asl	b
	asl	b	y:(r4),a		; the angle it had
	asl	a
	asl	a
	asl	a
	asl	a
	add	x1,a
	move	a1,n2
	nop
	move	x:(r2+n2),x0
	move	x0,y:(r4)
	tfr	b,a
	add	x0,b	x:<s_haze,x0
	move	b1,x:(r3)+
	add	x0,a	x:<s_depth,x1
	move	a1,x:(r3)+
	move	x1,x:(r5)
	; Among the nearest three?  Of two at the same depth the later one is.
	move	x:<s_zmin,a
	cmp	x1,a	x:<s_zmax,b
	tgt	x1,a
	cmp	x1,b	a1,x:<s_zmin
	tlt	x1,b
	tfr	x1,a	b1,x:<s_zmax
	lsr	a
	lsr	a	x:<s_near2,x0
	cmp	x0,a	x:<s_near1,x0
	jgt	>show_next
	cmp	x0,a	x:<s_near0,x1
	jle	>show_nearer
	move	a1,x:<s_near2
	move	r5,x:<s_idx2
	jmp	>show_next
show_nearer
	move	x0,x:<s_near2
	move	x:<s_idx1,y1
	move	y1,x:<s_idx2
	cmp	x1,a
	jle	>show_nearest
	move	a1,x:<s_near1
	move	r5,x:<s_idx1
	jmp	>show_next
show_nearest
	move	x1,x:<s_near1
	move	x:<s_idx0,y1
	move	y1,x:<s_idx1
	move	a1,x:<s_near0
	move	r5,x:<s_idx0
	jmp	>show_next
show_none
	move	#0,x0
	move	x0,x:(r5)
show_next
	move	(r5)+n5
	move	(r6)+n6
show_end

; ---- The three nearest fish ---------------------------------------------------
	move	x:<s_idx0,r5
	jsr	>near_fish
	move	x:<s_idx1,r5
	jsr	>near_fish
	move	x:<s_idx2,r5
	jsr	>near_fish
	move	x:<s_zmin,x0
	move	x0,x:>v_zmin
	move	x:<s_zmax,x0
	move	x0,x:>v_zmax
	move	#0,r1
	move	#>v_kept,r0
	do	#64,frame_back
	move	x:(r0)+,x0
	move	x0,x:(r1)+
frame_back
	jmp	<main_loop

; The fish of record R5 as a model: turned to where it swims, as the original
; computes it, with its own square root and arctangent
near_fish
	move	#0,x0				; no picture of it
	move	r5,a
	move	x0,x:(r5)
	move	#>XRECORD,x0
	sub	x0,a
	tfr	a,b	#>YSTATE,x0
	lsr	b
	lsr	b
	lsr	b
	add	b,a
	add	x0,a	#3,n4
	move	a1,r4
	move	a1,x:<s_dy
	move	#>XROOT-64,r2
	move	(r4)+n4
	move	y:(r4)+,x0			; velocity
	move	y:(r4)+,y0
	move	x0,x:<s_vx
	mpy	x0,x0,b	y:(r4),x1
	mac	y0,y0,b	x1,x:<s_vz
	asr	b	y0,x:<s_rnd
	move	b0,b
	tst	b	#>-1024,a
	jeq	>near_level
	; Up or down.  Square root of B1, Q12: B1 into 64..255 by fours, the table
	move	#>8,a
	move	#>64,x0
	move	#>256,x1
near_small
	cmp	x0,b
	jge	>near_large
	asl	b
	asl	b
	lsr	a
	jmp	>near_small
near_large
	cmp	x1,b
	jlt	>near_root
	asr	b
	asr	b
	asl	a
	jmp	>near_large
near_root
	move	b1,n2
	move	a1,x0
	move	x:(r2+n2),x1
	mpy	x0,x1,a	x:<s_rnd,b
	asr	a
	abs	b	a0,x0
	asl	b
	andi	#$fe,ccr
	rep	#24
	div	x0,b
	move	b0,a
	jclr	#23,x:<s_rnd,near_up
	neg	a
near_up
	jsr	>arctan
near_level
	; A1 = its angle; minus a quarter of that, towards 0
	move	a1,a
	tst	a	#>$200000,y0
	jmi	>near_down
	move	a1,x0
	mpy	x0,y0,a
	move	a1,a
	neg	a
	jmp	>near_tilt
near_down
	neg	a
	move	a1,x0
	mpy	x0,y0,a
	move	a1,a
near_tilt
	jsr	>sincos
	move	x0,x:<s_ex			; s1
	move	x1,x:<s_ez			; c1
	; Left or right
	move	x:<s_vx,a
	move	x:<s_vz,b
	tst	b
	jne	>near_turned
	tst	a	#>-1024,a
	jle	>near_turn
	move	#>1024,a
	jmp	>near_turn
near_turned
	abs	b	#>1024,y0
	abs	a	b,x0
	mpy	x0,y0,b
	move	b0,x0				; |vz| << 11
	andi	#$fe,ccr
	rep	#24
	div	x0,a
	move	a0,a
	move	x:<s_vx,b
	move	x:<s_vz,x0
	eor	x0,b
	jclr	#23,b1,near_side
	neg	a
near_side
	jsr	>arctan
	jclr	#23,x:<s_vz,near_turn
	move	#>2048,x0
	add	x0,a
near_turn
	jsr	>sincos

	; The matrix, a sixteenth of it, seen by the camera: rows 1 and 3 * 4097/4096,
	; row 2 * 1/2.  X0 = s2, X1 = c2
	move	x:<s_dy,r5
	move	#matrix,r4
	move	x0,x:<s_vx
	move	x1,x:<s_vz
	move	(r5)+
	move	(r5)+
	move	y:(r5)-,x0			; z
	move	x:<s_tz,a
	jsr	>near_place
	move	x:<s_vx,b
	neg	b
	jsr	>near_part			; -s2
	move	x:<s_ex,x0
	move	x:<s_vz,x1
	jsr	>near_product			; c2 * s1
	move	x:<s_ez,x0
	move	x:<s_vz,x1
	jsr	>near_product			; c2 * c1
	move	(r5)-
	move	y:(r5)+,x0			; x
	clr	a
	jsr	>near_place
	move	x:<s_ez,x0
	move	x:<s_vx,x1
	jsr	>near_product			; s2 * c1
	move	x:<s_vz,b
	jsr	>near_part			; c2
	move	x:<s_ex,x0
	move	x:<s_vx,x1
	jsr	>near_product			; s2 * s1
	move	y:(r5),a			; y
	asr	a	#0,x0
	move	a1,y:(r4)+
	move	x0,y:(r4)+			; 0
	move	x:<s_ez,b
	jsr	>near_half			; c1
	move	x:<s_ex,b
	neg	b
	jsr	>near_half			; -s1
	move	#>XWORK+3*N_MANTA,r0
	move	x:<s_dx,r1
	move	#>N_NEAR,x0
	jsr	<vertices
	move	r1,x:<s_dx
	rts

near_place					; Y:(R4)+ = A + X0 * 4097 >> 12
	add	x0,a	x:<s_800,y0
	mac	x0,y0,a
	move	a1,y:(r4)+
	rts
near_part					; Y:(R4)+ = ((B >> 4) * 4097 >> 12) << 3
	move	b,x0
	move	#>$080000,y0
	mpy	x0,y0,a
	jmp	>near_put
near_product					; the same with X0 * X1 >> 12 for B
	move	#>64,y0
	mpy	x0,y0,a
	move	a0,x0				; << 7
	mpy	x0,x1,a
near_put
	move	a1,x0
	move	a1,a
	move	x:<s_800,y0
	mac	x0,y0,a	#>4,y0
	move	a1,x0
	mpy	x0,y0,a
	move	a0,y:(r4)+
	rts
near_half					; Y:(R4)+ = (B >> 5) << 3
	move	b,x0
	move	#>$040000,y0
	mpy	x0,y0,a	#>4,y0
	move	a1,x0
	mpy	x0,y0,a
	move	a0,y:(r4)+
	rts

; Arctangent of A1, Q12: A1 = its angle of 4096, by turning in twelve steps
arctan
	move	a1,x0
	move	#>4096,x1
	clr	b	#>XCATAN,r2
	move	#>$400000,y0
	do	#12,arctan_end
	mpy	x1,y0,a
	asl	a
	mpy	x0,y0,a	a1,y1			; Y1 = x >> i
	asl	a				; A1 = y >> i
	move	a1,a
	jset	#23,x0,arctan_neg
	add	x1,a
	move	a1,x1
	tfr	x0,a	x:(r2)+,x0
	sub	y1,a
	add	x0,b
	jmp	>arctan_next
arctan_neg
	sub	x1,a
	neg	a
	move	a1,x1
	tfr	x0,a	x:(r2)+,x0
	add	y1,a
	sub	x0,b
arctan_next
	move	a1,x0
	tfr	y0,a
	asr	a
	move	a1,y0
arctan_end
	tfr	b,a
	rts

; X0 = sine, X1 = cosine of A, -1024..3072 of 4096
sincos
	move	a,x:<s_haze
	abs	a	#>XSINE,r2
	clr	b	#>1024,x0
sin_quarter
	sub	x0,a	#>1,x1
	jmi	>sin_found
	add	x1,b
	jmp	>sin_quarter
sin_found
	add	x0,a	b1,y1			; quarters
	move	a1,n2
	neg	a	#>1023,x0
	add	x0,a
	move	x:(r2+n2),b
	move	a1,n2
	tfr	y1,a
	move	x:(r2+n2),x1			; B = sine, X1 = cosine
sin_turn
	tst	a	#>1,x0
	jeq	>sin_sign
	sub	x0,a	b,y0
	tfr	x1,b
	tfr	y0,b	b,y1			; (s, c) becomes (c, -s)
	neg	b
	move	b,x1
	tfr	y1,b
	jmp	>sin_turn
sin_sign
	jclr	#23,x:<s_haze,sin_done
	neg	b
sin_done
	move	b,x0
	rts

; =============================================================================
; PICTURE
; =============================================================================
; Where the buckets begin, and how deep one is: 16, or 32 if the nearest vertex or
; picture and the farthest are more than HEADS buckets apart.
school_near
	move	#>xproj+3,r0
	move	#4,n0
	move	x:>v_zmin,a
	move	x:>v_zmax,b
	move	x:(r0)+n0,x0
	do	#N_VERT/2,school_depth
	cmp	x0,a	x:(r0)+n0,x1
	tgt	x0,a
	cmp	x0,b
	tlt	x0,b
	cmp	x1,a	x:(r0)+n0,x0
	tgt	x1,a
	cmp	x1,b
	tlt	x1,b
school_depth
	move	#>500,x0
	cmp	x0,a	#>341*512,y0
	tlt	x0,a
	sub	a,b	#>$080000,y1
	move	#>FAR48,x0
	cmp	x0,b
	jlt	>school_grain
	move	#>341*256,y0
	move	#>$040000,y1
school_grain
	move	y0,x:<kotz
	move	y1,x:<p_grain
	tfr	a,b
	asl	a
	add	b,a
	move	a1,x0
	mpy	x0,y0,a	#>HEADS-1,x0
	and	x0,a	#>heads,x0
	or	x0,a
	move	a1,y:<pk
	rts

; The fish's pictures come first: in a bucket they are in front of the triangles.
school_link
	move	#>XRECORD,r0
	move	#>xnode+N_TRI,r5
	move	#8,n0
	do	#N_FISH,linked
	move	x:(r0)+n0,a
	tst	a	x:<p_grain,y0
	jeq	>link_none
	move	a1,x0
	mpy	x0,y0,a	#>HEADS-1,x0
	and	x0,a	#>heads,x0
	or	x0,a
	move	a1,r4
	nop
	move	y:(r4),a
	tst	a	a1,r1
	jeq	>link_first
	move	x:(r1),x0
	move	r5,x:(r1)
	move	x0,x:(r5)
	jmp	>link_last
link_first
	move	r5,x:(r5)
link_last
	move	r5,y:(r4)
link_none
	move	(r5)+
linked
	rts

; ---- A fish's picture: node B1, X0 = the next one ------------------------------
; Row by row, and of each only the runs with something in them.  They go the way
; of a large triangle's rows; V does not change along one.
picture
	move	x0,x:<node
	tfr	b,a	#>xnode+N_TRI,x0
	sub	x0,a	#>XRECORD+1,x0
	lsl	a
	lsl	a
	lsl	a
	add	x0,a	#>-1,x0
	move	a1,r6
	move	x0,x:<lastbank
	clr	a	#3,r1			; the first run looks for room
	move	a,x:<flags
	move	x:(r6)+,x1			; left edge
	move	x:(r6)+,b			; width
	tst	b	b1,y1
	jeq	<tri_next
	; Column where U is 0: .4 left - .3 - .2 / 63 width, rounded up
	move	#>3355443,x0
	mpy	x0,x1,a	#>26631,x0
	mac	-x0,y1,a	#0,x1
	move	#>$b33000,x0
	add	x,a	#>4096,x0
	mpy	x0,y1,b	a10,l:<p_c0
	move	b0,x0				; columns per texel: .4 / 63 width
	move	#>6817413,x1
	mpyr	x0,x1,b	y1,n0
	move	#xgrad,r0
	move	b1,x:<p_inv
	move	x:(r0+n0),x0			; texels per column, Q8.8
	move	#>80640,x1
	mpyr	x0,x1,b	#0,x0
	move	b1,y:<dudx
	move	b1,n4
	move	x0,y:<dvdx
	move	x0,y:<dvdx8
	move	x0,y:<h2
	; Rows of it that are in the picture
	move	x:(r6)+,x0			; top
	move	x:(r6)+,y0			; height
	tfr	x0,a	#0,x1
	tst	a	#>xinv,r0
	tmi	x1,a
	move	a1,y1				; Y1 = the first one
	sub	x0,a	y0,n0
	move	a1,x1				; so many are above
	tfr	x0,b	#>SCREEN_H,a
	add	y0,b	x:(r0+n0),y0
	cmp	b,a
	tgt	b,a
	move	a1,x:<yend
	sub	y1,a
	jle	<tri_next
	move	a1,y:<rows
	; The picture's rows: .5 + 25 / height a row
	move	#>25,x0
	mpy	x0,x1,b
	asr	b
	move	b0,x1
	mpy	x1,y0,a	#0,x1
	mpy	x0,y0,b	#>$801000,x0
	add	x,a	b10,l:<p_dv
	move	y1,x0
	move	a10,l:<p_v
	move	#>COLS,y0
	mpy	x0,y0,a	#>mask,x0
	asr	a
	move	a0,a
	add	x0,a
	move	a1,x:<p_word
	; Its place in the texture: four pictures of 64 x 26 a row
	move	x:(r6)+,b			; 16 * pose + picture
	move	b1,x0
	move	#>13,y0
	mpy	x0,y0,a	#>XROWS,x0
	move	a0,a
	add	x0,a	#>3,x0
	and	x0,b	a1,x:<p_lines
	move	b1,x0
	move	#>64*128,y0
	mpy	x0,y0,a	n4,x0			; U, and a step more
	move	a0,a
	add	x0,a	x:-(r6),b
	move	a1,x:<p_u
	lsr	b	(r6)+
	lsr	b	#>3,x0
	and	x0,b	#>26*128,y0
	move	b1,x0
	mpy	x0,y0,a	#>128,x0
	move	a0,a
	add	x0,a	x:(r6)-,b		; 16 * pose + haze
	move	a1,x:<p_vt
	; Its colours: they depend on the row of its middle, too
	move	b1,x0
	move	#>BANDS_Y,y0
	mpy	x0,y0,a	(r6)-
	asr	a	x:(r6)-,b		; height
	lsr	b	x:(r6),x0
	add	x0,b	a0,x0
	move	#0,x1
	tst	b	#>SCREEN_H-1,y0
	tmi	x1,b
	cmp	y0,b	#>$080000,y0
	jle	>picture_middle
	move	#>SCREEN_H-1,b
picture_middle
	move	b1,x1
	mpy	x1,y0,a	#>N_TRI,b
	move	a1,a
	add	x0,b	#0,n2
	add	b,a
	move	a1,x:<tri

	do	y:<rows,picture_end
	move	l:<p_v,a
	move	l:<p_dv,x
	add	x,a	a1,x0			; X0 = row of the picture
	move	a10,l:<p_v
	move	x:<p_lines,a
	add	x0,a	#>128,y0
	mpy	x0,y0,a	a1,r4
	move	x:<p_vt,x0
	move	a0,a
	add	x0,a	x:<p_word,b
	move	a1,r6				; V
	move	x:(r4),r5
	move	b1,r2
	move	#>COLS,x0
	add	x0,b	y:(r5)+,a
	tst	a	b1,x:<p_word
	jeq	>picture_none
	move	r6,y:<savr6
picture_run
	move	a1,x1				; its end
	move	l:<p_c0,a
	move	x:<p_inv,y0
	tfr	a,b	y:(r5)+,x0		; its first texel
	mac	x0,y0,a	y:(r5)+,x0		; A = where that begins, X0 = its U
	mac	x1,y0,b	a1,y0			; B = where the run ends
	move	a0,a
	lsr	a	x:<p_u,y1
	tfr	x0,a	a1,x0			; X0 = fraction / 2
	add	y1,a	r5,x:<p_run
	move	a1,r5				; U, a step ahead
	move	b1,a
	move	#>SCREEN_W,x1
	cmp	x1,a	r5,y:<savr5
	tgt	x1,a
	sub	y0,a	y0,b
	jle	>picture_skip
	tst	b
	jmi	>picture_left
	jsr	<wl_go
picture_next
	move	x:<p_run,r5
	nop
	move	y:(r5)+,a
	tst	a
	jeq	>picture_row
	bset	#23,x:<lastbank			; the same row once more
	jmp	>picture_run
picture_left
	jsr	<wl_left
	jmp	>picture_next
picture_skip
	bset	#23,x:<lastbank
	jmp	>picture_next
picture_none
	bset	#23,x:<lastbank
	move	r3,a				; as at wl_empty
	move	r7,x0
	sub	x0,a	x:<kqueue,x0
	and	x0,a
	jne	>picture_row
	bclr	#14,x:<<m_crb
picture_row
	nop
picture_end
	jmp	<tri_next
