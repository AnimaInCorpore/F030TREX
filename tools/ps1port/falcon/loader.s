; -----------------------------------------------------------------------------
; Loads a game's image to its place at $200000 and starts it (port.s).  This is the
; only part that TOS knows of.  name.i comes from build.py.
; -----------------------------------------------------------------------------
IMAGE	equ	$200000
	text
start	move.l	4(sp),a5
	lea	stack_top,sp
	move.l	12(a5),d0			; text, data and BSS and the page before them
	add.l	20(a5),d0
	add.l	28(a5),d0
	addi.l	#256,d0
	move.l	d0,-(sp)
	move.l	a5,-(sp)
	clr.w	-(sp)
	move.w	#74,-(sp)			; Mshrink
	trap	#1
	lea	12(sp),sp
	pea	-1.w
	move.w	#72,-(sp)			; Malloc: how much is there in one piece?
	trap	#1
	addq.l	#6,sp
	move.l	d0,d7
	move.l	d0,-(sp)
	move.w	#72,-(sp)
	trap	#1
	addq.l	#6,sp
	move.l	d0,d6
	beq	.memory
	add.l	d6,d7				; its end
	cmpi.l	#IMAGE,d6
	bhi	.memory
	clr.w	-(sp)
	pea	name(pc)
	move.w	#61,-(sp)			; Fopen
	trap	#1
	addq.l	#8,sp
	lea	text_file(pc),a0
	move.l	d0,d5
	bmi	.say
	pea	head
	pea	16.w
	move.w	d5,-(sp)
	move.w	#63,-(sp)			; Fread
	trap	#1
	lea	12(sp),sp
	lea	text_file(pc),a0
	cmpi.l	#"PS1P",head+4
	bne.s	.say
	cmp.l	head+8,d7
	blo.s	.memory
	cmp.l	head+12,d7
	blo.s	.memory
	lea	IMAGE,a0
	movem.l	head,d0-d3
	movem.l	d0-d3,(a0)
	pea	16(a0)
	move.l	d7,d0
	sub.l	#IMAGE+16,d0
	move.l	d0,-(sp)
	move.w	d5,-(sp)
	move.w	#63,-(sp)
	trap	#1
	lea	12(sp),sp
	move.w	d5,-(sp)
	move.w	#62,-(sp)			; Fclose
	trap	#1
	addq.l	#4,sp
	move.l	d6,a0
	move.l	d7,a1
	jsr	IMAGE
	tst.l	d0
	beq.s	.end
	bra.s	.say
.memory	lea	text_memory(pc),a0
.say	pea	(a0)
	move.w	#9,-(sp)
	trap	#1
	addq.l	#6,sp
	move.w	#7,-(sp)
	trap	#1
	addq.l	#2,sp
.end	clr.w	-(sp)
	trap	#1
name		include	"name.i"
		dc.b	0
text_file	dc.b	"The game's image is missing.",13,10,0
text_memory	dc.b	"This game needs 14 MB, all in one piece.",13,10,0
	bss
	even
head		ds.l	4
		ds.l	512
stack_top	ds.l	1
