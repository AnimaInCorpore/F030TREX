; -----------------------------------------------------------------------------
; Sound of a scene that has a record of it in every picture's (chase_sound.s;
; OPTIMIZATION.md 1.6): up to four voices, mixed by the 68030.
;
; Playback shares the DMA's mode with the DSP's record route, as the T-Rex's
; music does: 49.17 kHz and two tracks, of which the DAC gets the first.  A
; sample makes four frames, two of them the mean of it and the one before.
; The second track is silent but clocks the DSP's link twice as fast; four
; tracks take more of the bus than they save (1.7).
;
; The mixing is done in the vertical blank, SOUND_AHEAD pieces ahead of the
; playback, so that no picture that takes its time can make the sound stop.  Where
; the program waits it does up to SOUND_SPARE pieces instead, which the blanks of a
; picture that is short of time need not do then.  A picture's sounds are mixed as
; soon as the one before it is on the screen, and so are heard with it.  The blank
; must not look at the DMA's registers, they may be the record channel's just then:
; it reckons the place from the last one that music_where saw and the 200 Hz clock.
;
; A sample is a byte, the number of its value in a table: one table of 256 longs
; (left, right) per level and side.  sound.bin's levels are such that four voices
; never exceed 16 bits (tools/make_chase_sounds.py).
; -----------------------------------------------------------------------------
	include	"sound.i"

SOUND_TRACKS	equ	2
SOUND_FRAME	equ	4*SOUND_TRACKS
SOUND_PIECE	equ	SND_CHUNK*4*SOUND_FRAME	; 5.2 ms
SOUND_SHIFT	equ	11			; 1<<SOUND_SHIFT = SOUND_PIECE
	if	SOUND_PIECE-(1<<SOUND_SHIFT)
	fail	SOUND_SHIFT does not fit SOUND_PIECE
	endc
SOUND_PIECES	equ	32
SOUND_RING	equ	SOUND_PIECES*SOUND_PIECE
SOUND_AHEAD	equ	8			; a blank and what the clock is out by
SOUND_SPARE	equ	18
SOUND_TICK	equ	(49170*SOUND_FRAME+100)/200	; bytes in 5 ms

SR_FRESH	equ	0			; a picture's record, a byte: after a cut
SR_PILOT	equ	1			; a byte: 1 or 2 is heard from its seat
SR_ENGINES	equ	2			; level, side of either ship's
SR_COUNT	equ	10
SR_EVENTS	equ	12			; sound, level, side, voice or -1
SR_MOST		equ	4
SR_SIZE		equ	SR_EVENTS+SR_MOST*8

V_AT		equ	0			; next code, 0: silent
V_END		equ	4
V_BACK		equ	8			; from there, 0: it is over
V_NEXT		equ	12			; the sound that comes when this one has
						; been faded out, 0: none
V_NEXT_LEVEL	equ	16
V_NEXT_SIDE	equ	18
V_LEVEL		equ	20			; now
V_SIDE		equ	22
V_TO		equ	24			; one step a piece towards these
V_TO_SIDE	equ	26
V_RANK		equ	28
V_LOOP		equ	30			; it has its ship's engines: the sound + 1
V_TABLE		equ	32			; number of its first code's, <0: unheard
V_CODES		equ	34			; in a piece
V_SIZE		equ	36

music_open
	lea	sound_table,a2
	lea	sound_bank+SND_GAINS,a3
	moveq	#SND_LEVELS-1,d7
.level	lea	sound_bank+SND_SIDES_AT,a4
	moveq	#SND_SIDES-1,d6
.side	move.w	(a3),d4
	muls.w	(a4)+,d4
	Q14	d4
	move.w	(a3),d5
	muls.w	(a4)+,d5
	Q14	d5
	lea	sound_bank+SND_CURVE,a0
	move.w	#256-1,d3
.code	move.w	(a0)+,d0
	move.w	d0,d1
	muls.w	d4,d0
	lsl.l	#2,d0
	clr.w	d0
	muls.w	d5,d1
	Q14	d1
	ext.l	d1
	add.l	d1,d0
	move.l	d0,(a2)+
	dbra	d3,.code
	dbra	d6,.side
	addq.l	#2,a3
	dbra	d7,.level
	Settracks #SOUND_TRACKS-1,#SOUND_TRACKS-1 ; playback and record still stopped
	tst.l	d0
	bmi.s	.none				; cannot play these frames at another stride
	Devconnect #0,#8,#0,#1,#1		; DMA playback to the DAC, 25.175 MHz / 512
	ifd	SOUND_TRACE
	move.l	#sound_pieces,sound_log
	move.l	#sound_taken,sound_log2
	endc
	st	music_on
.none	rts

music_close
	tst.b	music_on
	beq.s	.no
	sf	music_on
	sf	music_running
	move.l	sound_slot_at,d0
	beq.s	.no_slot
	move.l	d0,a0
	clr.l	(a0)
.no_slot
	move.b	$ffff8901.w,d0
	andi.b	#$fc,d0
	move.b	d0,$ffff8901.w
	ifd	SOUND_TRACE
	bsr	sound_write_trace
	endc
.no
music_fill_from
	rts

music_switch				; M: silence, or sound again
	tst.b	music_key
	beq.s	.no
	sf	music_key
	not.b	music_off
.no	rts

; A picture has been handed to the vertical blank: when it is on the screen it is
; time for the next one's sounds, which the DSP has.  The first one starts the
; playback.
music_start
	tst.b	music_on
	beq	.no
	move.w	built_step,d0
	bsr	frame_record
	lea	L_SOUND(a6),a6
	move.l	a6,sound_due
	tst.b	music_running
	bne	.no
	move.l	$456.w,a0			; TOS's list of routines, behind flip
	move.w	$454.w,d0
	bra.s	.next
.slot	tst.l	(a0)+
	bne.s	.next
	subq.l	#4,a0
	PLAY	sound_ring,SOUND_RING
	clr.l	sound_place
	move.l	HZ200.w,sound_tick
	st	music_running
	move.l	#sound_blank,(a0)
	move.l	a0,sound_slot_at
	rts
.next	dbra	d0,.slot
	sf	music_on			; full: no sound
.no	rts

; While the record channel is off: where the playback is.  The rest is up to
; the vertical blank.
music_where
	tst.b	music_running
	beq.s	.off
	move.w	sr,-(sp)
	ori.w	#$700,sr
	PLAYED
	sub.l	#sound_ring,d0
	move.l	d0,sound_place
	move.l	HZ200.w,sound_tick
	move.w	(sp)+,sr
.off	moveq	#-1,d0
	rts

; Called by TOS in every vertical blank
sound_blank
	tst.b	sound_busy
	beq.s	sound_work
	st	sound_missed			; sound_idle does it, right away
	rts
sound_work
	move.l	sound_due,d0
	beq.s	.mix
	ifnd	PS1_BENCH
	tst.b	flip_waits			; it is not on the screen yet
	bne.s	.mix
	endc
	clr.l	sound_due
	move.l	d0,a0
	bsr	sound_take
.mix	moveq	#SOUND_AHEAD,d0
	bsr.s	sound_room
	move.w	d0,sound_todo
.next	subq.w	#1,sound_todo
	bmi.s	.none
	bsr	sound_piece
	bra.s	.next
.none	rts

; d0 = pieces to do till it is d0 ahead of the playback; uses d1
sound_room
	move.w	d0,d1
	mulu.w	#SOUND_PIECE,d1
	move.l	HZ200.w,d0
	sub.l	sound_tick,d0
	mulu.l	#SOUND_TICK,d0
	add.l	sound_place,d0
	add.l	d1,d0
	sub.l	sound_write,d0
	andi.l	#SOUND_RING-1,d0
	moveq	#SOUND_SHIFT,d1
	lsr.l	d1,d0
	cmpi.w	#SOUND_PIECES/2,d0		; more: it is further already
	bls.s	.some
	moveq	#0,d0
.some	rts

; The program has to wait: a piece in advance.  Keeps d2-d7/a2-a6
sound_idle
	tst.b	music_running
	beq.s	.no
	st	sound_busy
	moveq	#SOUND_SPARE,d0
	bsr.s	sound_room
	tst.w	d0
	beq.s	.enough
	movem.l	d2-d7/a2-a6,-(sp)
	bsr	sound_piece
	movem.l	(sp)+,d2-d7/a2-a6
.enough	sf	sound_busy
	tst.b	sound_missed			; a blank has come meanwhile
	beq.s	.no
	st	sound_busy
	sf	sound_missed
	movem.l	d2-d7/a2-a6,-(sp)
	bsr	sound_work
	movem.l	(sp)+,d2-d7/a2-a6
	bra.s	.enough
.no	rts

; A picture's record (a0): the engines follow their ships, new sounds begin
sound_take
	ifd	SOUND_TRACE
	move.l	sound_log2,a1
	cmpa.l	#sound_taken+SOUND_TAKES*(4+SR_SIZE),a1
	bhs.s	.logged
	move.l	sound_log,d0
	sub.l	#sound_pieces,d0
	move.l	d0,(a1)+
	moveq	#SR_SIZE/4-1,d0
.log	move.l	(a0)+,(a1)+
	dbra	d0,.log
	lea	-SR_SIZE(a0),a0
	move.l	a1,sound_log2
.logged
	endc
	lea	sound_voices,a2
	lea	sound_bases(pc),a3
	moveq	#0,d3
.engine	movem.w	SR_ENGINES(a0,d3.w*4),d1-d2
	add.w	(a3)+,d1
	cmpi.w	#SND_LEVELS,d1
	bls.s	.level
	move.w	#SND_LEVELS,d1
.level	moveq	#1,d0				; the loops are the first two sounds
	add.w	d3,d0
	ifd	SND_XSEAT			; and the next two
	cmp.b	SR_PILOT(a0),d0
	bne.s	.outside
	addq.w	#2,d0
.outside
	endc
	tst.b	V_LOOP(a2)
	beq.s	.other_sound
	cmp.b	V_LOOP(a2),d0
	beq.s	.follows
	bra.s	.again
.other_sound
	tst.b	SR_FRESH(a0)
	bne.s	.again
	tst.l	V_AT(a2)			; what tears past is not over yet
	bne.s	.engine_next
	tst.l	V_NEXT(a2)
	bne.s	.engine_next
.again	move.b	d0,V_LOOP(a2)
	subq.w	#1,d0
	bsr	sound_set
	bra.s	.engine_next
.follows
	movem.w	d1-d2,V_TO(a2)
	movem.w	d1-d2,V_NEXT_LEVEL(a2)
.engine_next
	lea	V_SIZE(a2),a2
	addq.w	#1,d3
	cmpi.w	#2,d3
	bne.s	.engine

	move.w	SR_COUNT(a0),d7
	lea	SR_EVENTS(a0),a0
	bra.s	.next
.event	movem.w	(a0)+,d0-d3
	tst.w	d3
	bmi.s	.any
	mulu.w	#V_SIZE,d3
	lea	(sound_voices,d3.w),a2
	sf	V_LOOP(a2)
	bra	.set
.any	lea	sound_voices+2*V_SIZE,a2	; one that is silent, or the lower
	lea	V_SIZE(a2),a3			; rank, or what is over sooner
	move.l	V_AT(a2),d4
	or.l	V_NEXT(a2),d4
	beq.s	.set
	move.l	V_AT(a3),d4
	or.l	V_NEXT(a3),d4
	beq.s	.other
	move.w	V_RANK(a3),d4
	cmp.w	V_RANK(a2),d4
	blo.s	.lower
	bhi.s	.chosen
	move.l	V_END(a3),d4
	sub.l	V_AT(a3),d4
	add.l	V_AT(a2),d4
	cmp.l	V_END(a2),d4
	bge.s	.chosen
.lower	move.l	a3,a2
.chosen	move.w	d0,d4				; it must not be of a higher one
	lsl.w	#4,d4
	move.l	(sound_bank+SND_LIST+12,d4.w),d4
	cmp.w	V_RANK(a2),d4
	blo.s	.next
	bra.s	.set
.other	move.l	a3,a2
.set	bsr	sound_set
.next	dbra	d7,.event
	rts

sound_bases
	dc.w	SND_BASE_X,SND_BASE_T

; Voice a2 gets sound d0 at level d1 and side d2 next.  Uses d0/a1
sound_set
	lsl.w	#4,d0
	lea	(sound_bank+SND_LIST,d0.w),a1
	move.l	a1,V_NEXT(a2)
	movem.w	d1-d2,V_NEXT_LEVEL(a2)
	move.w	14(a1),V_RANK(a2)
	rts

; The next SND_CHUNK samples of all voices
sound_piece
	lea	sound_voices,a2
	lea	sound_ready,a0
	lea	16(a0),a1
	moveq	#0,d3				; to be heard: with all samples,
	moveq	#0,d5				; and engines, which come first
	moveq	#4-1,d7
	tst.b	music_off
	bne	.nothing
.voice	move.l	V_NEXT(a2),d0
	bne.s	.pending
	move.l	V_AT(a2),d1
	beq	.silent
	move.l	V_LEVEL(a2),d0			; and V_SIDE
	cmp.l	V_TO(a2),d0
	bne	.moves
.play	move.w	V_TABLE(a2),d0
	bmi.s	.unheard
	cmpi.w	#SND_CHUNK,V_CODES(a2)
	bne.s	.engine
	addq.w	#1,d3
	move.l	d1,(a0)+
	move.w	d0,(a1)+
.unheard
	ifd	SOUND_TRACE
	bsr	sound_trace
	endc
	moveq	#0,d0
	move.w	V_CODES(a2),d0
	add.l	d0,d1
	cmp.l	V_END(a2),d1
	blo.s	.goes_on
	sub.l	V_BACK(a2),d1
	cmp.l	V_END(a2),d1
	blo.s	.goes_on
	moveq	#0,d1
.goes_on
	move.l	d1,V_AT(a2)
.next	lea	V_SIZE(a2),a2
	dbra	d7,.voice
	bra	.mix

.engine	addq.w	#1,d5
	tst.w	d3
	beq.s	.first
	move.l	-4(a0),(a0)			; the X-wing tears past just now, its
	move.w	-2(a1),(a1)			; voice is the only one before this
	move.l	d1,-4(a0)
	move.w	d0,-2(a1)
	addq.l	#4,a0
	addq.l	#2,a1
	bra.s	.unheard
.first	move.l	d1,(a0)+
	move.w	d0,(a1)+
	bra.s	.unheard

.pending
	tst.l	V_AT(a2)
	beq.s	.begins
	cmpi.w	#SND_LEVELS-1,V_LEVEL(a2)
	bhs.s	.begins
	addq.w	#4,V_LEVEL(a2)			; away with the old one, 5 dB a piece
	cmpi.w	#SND_LEVELS,V_LEVEL(a2)
	bls.s	.changed
	move.w	#SND_LEVELS,V_LEVEL(a2)
	bra.s	.changed
.begins	clr.l	V_NEXT(a2)
	move.l	d0,a3
	movem.l	(a3)+,d0-d1/d4
	add.l	#sound_bank,d0
	add.l	#sound_bank,d1
	movem.l	d0-d1/d4,V_AT(a2)
	move.w	(a3),V_CODES(a2)
	movem.w	V_NEXT_LEVEL(a2),d0-d1
	movem.w	d0-d1,V_TO(a2)
	movem.w	d0-d1,V_LEVEL(a2)
	tst.l	d4
	beq.s	.changed
	move.w	#SND_LEVELS-1,V_LEVEL(a2)	; engines fade in
	bra.s	.changed
.moves	move.w	V_LEVEL(a2),d0			; a step towards where it should be
	cmp.w	V_TO(a2),d0
	beq.s	.level_set
	blt.s	.softer
	subq.w	#2,d0
.softer	addq.w	#1,d0
	move.w	d0,V_LEVEL(a2)
.level_set
	move.w	V_SIDE(a2),d0
	cmp.w	V_TO_SIDE(a2),d0
	beq.s	.changed
	blt.s	.right
	subq.w	#2,d0
.right	addq.w	#1,d0
	move.w	d0,V_SIDE(a2)
.changed
	moveq	#-1,d0
	cmpi.w	#SND_LEVELS,V_LEVEL(a2)
	bhs.s	.table
	move.w	V_LEVEL(a2),d0
	mulu.w	#SND_SIDES,d0
	add.w	V_SIDE(a2),d0
	lsl.w	#8,d0
.table	move.w	d0,V_TABLE(a2)
	move.l	V_AT(a2),d1
	bra	.play
.silent
	ifd	SOUND_TRACE
	bsr	sound_trace
	endc
	bra	.next
.nothing
	clr.l	V_AT(a2)
	clr.l	V_NEXT(a2)
	sf	V_LOOP(a2)
	lea	V_SIZE(a2),a2
	dbra	d7,.nothing

.mix	move.l	sound_write,d0
	lea	(sound_ring,d0.l),a3
	add.l	#SOUND_PIECE,d0
	andi.l	#SOUND_RING-1,d0
	move.l	d0,sound_write
	lea	sound_table,a4
	move.l	sound_last,d1
	move.l	sound_engines,a6
	moveq	#SND_CHUNK/4-1,d2
	tst.w	d5
	bne.s	.engines
	sub.l	a6,a6
.engines
	mulu.w	#5,d5
	add.w	d5,d3
	move.w	(.ways,pc,d3.w*2),d3
	movem.l	sound_ready,a0-a2/a5
	movem.w	sound_ready+16,d4-d7
	jmp	(.ways,pc,d3.w)
.mixed	move.l	d1,sound_last
	move.l	a6,sound_engines
	rts
.ways	dc.w	.mix00-.ways,.mix01-.ways,.mix02-.ways,.mix03-.ways,.mix04-.ways
	dc.w	.mix10-.ways,.mix11-.ways,.mix12-.ways,.mix13-.ways,0
	dc.w	.mix20-.ways,.mix21-.ways,.mix22-.ways

; Both ears in one register: a carry from right to left is one step of 65536.
; Values have half their size: two make a frame.  The engines have half the
; samples: in between is the mean of two, for which theirs are halved again.  The
; loops fit the instruction cache.
VOICE	macro					; number, instruction, target
	if	(\1)=0
	move.b	(a0)+,d4
	\2.l	(a4,d4.w*4),\3
	endc
	if	(\1)=1
	move.b	(a1)+,d5
	\2.l	(a4,d5.w*4),\3
	endc
	if	(\1)=2
	move.b	(a2)+,d6
	\2.l	(a4,d6.w*4),\3
	endc
	if	(\1)=3
	move.b	(a5)+,d7
	\2.l	(a4,d7.w*4),\3
	endc
	endm
SAMPLE	macro					; \2 voices from number \1 on, to the
	if	(\1)=0				; engines in d0
	if	\2
	VOICE	0,move,d0
	else
	moveq	#0,d0
	endc
	else
	if	\2
	VOICE	\1,add,d0
	endc
	endc
	if	\2>1
	VOICE	\1+1,add,d0
	endc
	if	\2>2
	VOICE	\1+2,add,d0
	endc
	if	\2>3
	VOICE	\1+3,add,d0
	endc
	add.l	d0,d1				; between the last one and this
	move.l	d1,SOUND_AT(a3)
	move.l	d1,SOUND_AT+SOUND_FRAME(a3)
	move.l	d0,d1
	add.l	d0,d0
	move.l	d0,SOUND_AT+2*SOUND_FRAME(a3)
	move.l	d0,SOUND_AT+3*SOUND_FRAME(a3)
SOUND_AT	set	SOUND_AT+4*SOUND_FRAME
	endm
PAIR	macro					; \1 engines and \2 others; the
	if	\1				; engines' last sample and the next one
	VOICE	0,move,\4
	if	\1>1
	VOICE	1,add,\4
	endc
	move.l	\3,d0
	add.l	\4,d0
	endc
	SAMPLE	\1,\2
	if	\1
	move.l	\4,d0
	add.l	d0,d0
	endc
	SAMPLE	\1,\2
	endm
MIX	macro					; \1 engines and \2 others
	cnop	0,4
.mix\1\2
SOUND_AT	set	0
	PAIR	\1,\2,a6,d3
	PAIR	\1,\2,d3,a6
	lea	4*4*SOUND_FRAME(a3),a3
	dbra	d2,.mix\1\2
	bra	.mixed
	endm
	MIX	0,0
	MIX	0,1
	MIX	0,2
	MIX	0,3
	MIX	0,4
	MIX	1,0
	MIX	1,1
	MIX	1,2
	MIX	1,3
	MIX	2,0
	MIX	2,1
	MIX	2,2

	ifd	SOUND_TRACE
; For tests: what every voice did in every piece and every record that was
; taken, with the number of pieces before it * 32, in SOUND.RES at the end
SOUND_LOGS	equ	12288			; 64 s
SOUND_TAKES	equ	1200
sound_trace				; voice a2 is at d1
	movem.l	d0/a3,-(sp)
	move.l	sound_log,a3
	cmpa.l	#sound_pieces+SOUND_LOGS*32,a3
	bhs.s	.full
	move.l	d1,d0
	beq.s	.idle
	sub.l	#sound_bank,d0
.idle	move.l	d0,(a3)+
	move.l	V_LEVEL(a2),(a3)+
	move.l	a3,sound_log
.full	movem.l	(sp)+,d0/a3
	rts
sound_write_trace
	clr.w	-(sp)
	pea	sound_res(pc)
	move.w	#60,-(sp)			; Fcreate
	trap	#1
	addq.l	#8,sp
	move.w	d0,d7
	bmi.s	.no
	sub.l	#sound_pieces,sound_log
	sub.l	#sound_taken,sound_log2
	lea	sound_log,a0
	moveq	#8,d0
	bsr.s	.write
	lea	sound_pieces,a0
	move.l	sound_log,d0
	bsr.s	.write
	lea	sound_taken,a0
	move.l	sound_log2,d0
	bsr.s	.write
	move.w	d7,-(sp)
	move.w	#62,-(sp)
	trap	#1
	addq.l	#4,sp
.no	rts
.write	pea	(a0)
	move.l	d0,-(sp)
	move.w	d7,-(sp)
	move.w	#64,-(sp)
	trap	#1
	lea	12(sp),sp
	rts
sound_res
	dc.b	"SOUND.RES",0
	even
	endc

	data
	cnop	0,4
sound_bank	incbin	"sound.bin"
	bss
	cnop	0,4
sound_due	ds.l	1			; record of the picture that comes next, 0: none
sound_slot_at	ds.l	1			; in TOS's list
sound_place	ds.l	1			; the playback was here in the ring
sound_tick	ds.l	1			; when
sound_write	ds.l	1			; and it is filled up to here
sound_last	ds.l	1			; sample, both ears
sound_engines	ds.l	1			; and only theirs, halved
sound_ready	ds.l	4			; the voices to be heard: codes,
		ds.w	4			; tables * 256
sound_todo	ds.w	1
sound_busy	ds.b	1			; the program is mixing
sound_missed	ds.b	1			; and a blank could not
sound_voices	ds.b	4*V_SIZE
	ifd	SOUND_TRACE
sound_log	ds.l	1
sound_log2	ds.l	1
sound_pieces	ds.b	SOUND_LOGS*32
sound_taken	ds.b	SOUND_TAKES*(4+SR_SIZE)
	endc
sound_table	ds.l	256*SND_LEVELS*SND_SIDES
sound_ring	ds.b	SOUND_RING
	text
