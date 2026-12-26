; -----------------------------------------------------------------------------
; The Ridge Racer drive's part of ps1_dsp.asm (OPTIMIZATION.md section 1.5c)
;
; A picture is a list of quads from the nearest to the farthest, which
; tools/make_ridge_demo.py has made of the original's draw calls: what shows, in the
; order of the original's own table.  So nothing gets culled or sorted here.  A quad
; stays in one of N_SLOT places as long as pictures need it, and only new ones come
; from the host: a few hundred words instead of all vertices.
;
; FRAME (3): n, then n quads: place; x y z of its four corners; U << 8 | V of each;
;                             texture, bit 15: it is as wide as on the screen, and
;                             its rows are the screen's (the sky)
;            m, then m matrices of twelve words as in the other films
;            l, then the l words of the list:
;               $8000 | matrix            of the quads from here on
;               $C000                     the end
;               place | bits              a quad: bit 14 its texture's number follows,
;                                         13 and 12 its second and its first triangle
;                                         show, 11 it darkens what is behind it
; Only the lower 16 bits of a quad's and of the list's words count: the host writes
; just these.
;
; The original draws a quad as the triangles 0 1 2 and 1 2 3, so front to back the
; second one comes first.
;
; Memory: Y:ymat N_MATRIX matrices, 16 words apart; Y:yslot 8 words per place, two per
; corner, packed as a film's vertices are; X:xquv U and V of its corners, X:xqid its
; texture; X:qxy the corners of the quad at hand: x << 12, y << 12.
; -----------------------------------------------------------------------------
qxy		equ	xring+RING+2		; behind the two words for the host
xquv		equ	qxy+8
xqid		equ	xquv+4*N_SLOT
xlist		equ	xqid+N_SLOT
xsave		equ	xlist+N_LIST		; the mask's rows behind a shadow
ymat		equ	$1280			; matrices are read modulo 12
yslot		equ	ymat+N_MATRIX*16
	IF	xsave+SCREEN_H*COLS>$3EA9
	FAIL	'X memory'
	ENDIF
	IF	mask+SCREEN_H*COLS>ymat
	FAIL	'the mask'
	ENDIF
	IF	yslot+8*N_SLOT>$4000
	FAIL	'Y memory'
	ENDIF
F_SAVED		equ	21			; those rows have to go back
F_COPY		equ	8			; one texel per pixel along a row
F_BACK		equ	9			; pairs: this run's first pixel is a pair's second
	IF	SMALL				; draw_film.s: darken a run
C_DARK		equ	C_STEPS+26+BLOCK*STEP_BYTES/2
	ELSE
C_DARK		equ	C_TRI+32
	ENDIF
C_COPY		equ	C_DARK+10		; copy a run
C_PAIR		equ	C_COPY+2		; pixels in pairs, from an even column on
C_ODD		equ	C_PAIR+2		; or an odd one

svat		equ	lights			; the rows' place and size, where the T-Rex has
svn		equ	lights+1		; its lights

; ---- Commands ---------------------------------------------------------------
RIDGE_FRAME	macro
	GETW	a
	tst	a	x:<k16,y1
	jeq	<ridge_mats
	do	a1,ridge_quads
	GETW	x0
	move	#>$7ff,a
	and	x0,a	#>4,y0
	move	a1,x0
	mpy	x0,y0,b	#>2,y0
	mpy	x0,y0,a	b0,b
	move	a0,a
	move	#>yslot,x1
	add	x1,b	#>xquv,x1
	add	x1,a	b1,r1
	tfr	x0,a	a1,r2
	move	#>xqid,x1
	add	x1,a	#>$ff,y0
	move	a1,r4
	do	#4,ridge_corners
	GETW	x0
	mpy	x0,y1,b				; B0 = x << 8
	GETW	x0
	mpy	x0,y1,a	b0,b
	move	a0,x1				; y << 8
	mpy	x1,y1,a
	and	y0,a	b1,x1			; y >> 8
	or	x1,a
	tfr	x0,b	a1,y:(r1)+
	and	y0,b				; y's lower byte
	GETW	x0
	mpy	x0,y1,a
	move	a0,x1
	or	x1,b
	move	b1,y:(r1)+
ridge_corners
	do	#4,ridge_uvs
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x:(r2)+
ridge_uvs
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x:(r4)
	nop
ridge_quads
ridge_mats
	GETW	x0
	move	#>ymat,r1
	move	#4,n1
	do	x0,ridge_mats_end
	do	#12,ridge_mat
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,y:(r1)+
ridge_mat
	nop
	move	(r1)+n1
ridge_mats_end
	GETW	x0
	move	#>xlist,r1
	do	x0,ridge_list_end
	jclr	#m_hrdf,x:<<m_hsr,*
	movep	x:<<m_hrx,x:(r1)+
ridge_list_end
	jmp	<main_loop
	endm

RIDGE_PICTURE	macro
	move	#>xlist,x0
	move	x0,x:<node
	clr	a
	move	a,x:<entry
	move	a,x:<flags
	jmp	<build
	endm

; ---- The next triangle ------------------------------------------------------
RIDGE_NEXT	macro
	bclr	#13,x:<entry
	jcs	<quad_second
	bclr	#12,x:<entry
	jcc	<quad_next
	move	#>quad_a,r6
	jmp	<quad_tri
quad_second
	move	#>quad_b,r6
quad_tri
	clr	a
	move	a,x:<flags
	jclr	#11,x:<entry,quad_solid
	bset	#F_HOLE,x:<flags
quad_solid
	move	r6,x:<ptri
	move	y:(r6)+,r0
	move	y:(r6)+,r1
	move	y:(r6),r2
	; Which way round it is on the screen
	move	x:(r0)+,x0
	move	x:(r1)+,a
	sub	x0,a	x:(r2)+,b
	sub	x0,b	x:(r0)+,x1	a,y0
	move		x:(r1)+,a	b,y1
	sub	x1,a	x:(r2)+,b
	sub	x1,b	a,x0
	move	b,x1
	mpy	x1,y0,a	x:<ptri,r6
	mac	-x0,y1,a
	jgt	<quad_front
	jeq	<tri_next
	move	#6,n6
	nop
	move	(r6)+n6
	nop
quad_front
	move	r6,x:<ptri
	move	y:(r6)+,r0
	move	y:(r6)+,r2
	move	y:(r6),r4
	endm

; Near the viewer the GTE's quotient stops just below 2.
quad_code	macro
quad_near
	move	#>$7fffc0,x0
	jmp	<quad_q
quad_x
	tst	b	#>1023,b
	jpl	<quad_x_ok
	move	#>-1024,b
	jmp	<quad_x_ok
quad_y
	tst	a	#>1023,a
	jpl	<quad_y_ok
	move	#>-1024,a
	jmp	<quad_y_ok
quad_state
	jset	#14,x:<entry,build_done
	move	#>63,a
	and	x0,a	#>8,y0
	move	a1,x0
	mpy	x0,y0,a	#>ymat,x0
	move	a0,a
	add	x0,a
	move	a1,x:<matp
quad_next
	move	x:<node,r0
	nop
	move	x:(r0)+,x0
	move	r0,x:<node
	move	x0,x:<entry
	jset	#15,x:<entry,quad_state
	move	#>$7ff,a
	and	x0,a	#>4,y0
	move	a1,x0
	mpy	x0,y0,b	#>2,y0
	mpy	x0,y0,a	b0,b
	move	a0,a
	move	#>yslot,x1
	add	x1,b	#>xquv,x1
	add	x1,a	b1,r5
	tfr	x0,a	a1,x:<uvp
	move	#>xqid,x1
	add	x1,a
	move	a1,r2
	jclr	#14,x:<entry,quad_own
	move	x:<node,r2
	move	(r0)+
	move	r0,x:<node
quad_own
	move	#11,m4
	move	x:(r2),x0
	move	x0,x:<tri

	; Its corners.  The GTE's arithmetic: MAC >> 12 floored, H/z rounded to
	; 1/65536, floored again to whole pixels of the 320-column picture.
	move	x:<matp,r4
	move	#tv,r0
	move	#-2,n0
	move	#>qxy,r1
	do	#4,quad_corners
	move	y:(r5)+,x0
	tfr	x0,a	x:<kbyt,y0
	and	y0,a	x:<k8,y1
	mpy	x0,y1,b	x:<k16,y1
	move	a1,x:(r0)+
	move	y:(r5)+,x0
	tfr	x0,a
	and	y0,a
	mac	x0,y1,b	a1,x0
	mac	-x0,y1,b
	move	b0,x:(r0)+
	move	a1,x:(r0)+n0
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
	mac	x0,y0,a	x:(r1),x0	y:(r4)+,y0
	mac	x1,y0,a	x:(r0)+n0,x1	y:(r4)+,y0
	mac	x1,y0,a	b,x1
	move	a1,y1
	move	x:<kofx,a			; H/2 = 160, and so is the middle column
	cmp	x0,a	x:<kq32,y0
	jge	<quad_near
	andi	#$fe,ccr
	rep	#24
	div	x0,a
	move	a0,a
	add	y0,a	x:<kqmask,x0
	and	x0,a
	move	a1,x0
quad_q
	mpy	x0,y1,a	x:<kofx,y1
	mpy	x0,x1,b	x:<k1k,y0
	asl	b
	add	y1,b	x:<kcy,y1
	cmpm	y0,b
	jge	<quad_x
quad_x_ok
	asl	a	b1,x1
	add	y1,a	x:<k12,y1
	cmpm	y0,a	x:<kfx,y0
	jge	<quad_y
quad_y_ok
	mpy	x1,y0,b	a1,x1
	mpy	x1,y1,a	x:<kfb,y0
	move	b0,b
	add	y0,b
	move	b1,x:(r1)+
	move	a0,x:(r1)+
quad_corners
	move	#-1,m4
	jmp	<tri_go

; Per triangle its corners in X:qxy and their numbers, then both for the other way
; round.  Read as Y memory, so this has to lie above P:$200.
quad_a
	dc	qxy,qxy+2,qxy+4,0,1,2
	dc	qxy,qxy+4,qxy+2,0,2,1
quad_b
	dc	qxy+2,qxy+6,qxy+4,1,3,2
	dc	qxy+2,qxy+4,qxy+6,1,2,3

; A shadow hides nothing: the mask's rows it reaches are kept, and go back after it.
; Both can take longer than the ring lasts, so the sender has to stop for that.
ridge_save
	bclr	#14,x:<<m_crb
	move	x:<pb,r2
	move	y:<rowy,a
	tst	a	y:(r2),b
	jpl	<ridge_top
	clr	a
ridge_top
	move	#>SCREEN_H,x0
	cmp	x0,b	#>COLS,y0
	tgt	x0,b
	sub	a,b	a1,x0
	jle	<ridge_none
	mpy	x0,y0,a	b1,x0
	mpy	x0,y0,b	#>mask,x0
	asr	a
	asr	b	a0,a
	add	x0,a	b0,b
	move	a1,y:<svat
	move	b1,y:<svn
	move	a1,r0
	move	#>xsave,r2
	do	b1,ridge_saved
	move	y:(r0)+,x0
	move	x0,x:(r2)+
ridge_saved
	bset	#F_SAVED,x:<flags
ridge_none
	rts
ridge_restore
	bclr	#14,x:<<m_crb
	bclr	#F_SAVED,x:<flags
	move	y:<svat,r0
	move	#>xsave,r2
	do	y:<svn,ridge_restored
	move	x:(r2)+,x0
	move	x0,y:(r0)+
ridge_restored
	rts

; The start of a long run in pairs, or to be copied: code | column, pixels
pair_head
	move	#>(C_PAIR-LOOP)<<16,x0
	add	x0,a	y1,b
	jclr	#8,a1,head_out
	bset	#F_BACK,x:<flags
	move	#>(C_ODD-C_PAIR)<<16,x0
	add	x0,a	#>1,x0			; and those after the first
	sub	x0,b
head_out
	move	a1,x:(r3)+
	move	b1,x0
	move	x:<k16,y0
	mpy	x0,y0,b
	move	b0,x:(r3)+
	rts
copy_head
	move	#>(C_COPY-LOOP)<<16,x0
	add	x0,a	y1,b
	jmp	<head_out

; A shadow's run: Y1 pixels from column X1 on
ridge_dark
	move	#>C_DARK<<16,a0
	mac	x1,y0,a
	move	a0,x:(r3)+
	mpy	y0,y1,a
	move	a0,x:(r3)+
	rts
	endm

; ---- Long runs --------------------------------------------------------------
; Two savings for the 68030.  Where a texel is at least two pixels wide, it looks up
; one for two pixels, always an even column and the one after it, so that the rows
; agree.  And the sky gets copied.

; After the gradients, X0 = V's: which way do the triangle's long runs go out?
RIDGE_KIND	macro
	jset	#15,x:<tri,kind_copy
	tfr	x0,a	#>$80,x0
	abs	a	y:<dudx,b
	cmp	x0,a
	jgt	<kind_known
	abs	b
	cmp	x0,b
	jgt	<kind_known
	bset	#F_PAIR,x:<flags
	jmp	<kind_known
kind_copy
	bset	#F_COPY,x:<flags
	bset	#F_STEP,x:<flags		; no steps to be sent
kind_known
	endm

; A1 = the run's column << 8 | LOOP << 16, Y1 = pixels
RIDGE_LONG	macro
	jset	#F_PAIR,x:<flags,pair_head
	jset	#F_COPY,x:<flags,copy_head
	endm

; An odd run starts with its first pixel alone: its step is the pairs', from the
; pixel before it.
RIDGE_START	macro
	jclr	#F_BACK,x:<flags,start_here
	bclr	#F_BACK,x:<flags
	move	r4,a
	move	y:<dudx,x0
	sub	x0,a	y:<dvdx,x0
	sub	x0,b	a1,r4
start_here
	endm

; U and V of the triangle's corners, half a texel added: Y:(R6) has their numbers
RIDGE_UV	macro
	move	x:<uvp,r1
	move	#c0+3,r0
	move	#4,n0
	move	x:<k16,x1
	do	#3,ridge_uv
	move	y:(r6)+,n1
	nop
	move	x:(r1+n1),x0
	tfr	x0,a
	and	y0,a
	or	y1,a
	mpy	x0,x1,b	a1,y:(r0)+
	move	b0,b
	and	y0,b
	or	y1,b
	move	b1,y:(r0)+n0
ridge_uv
	endm
