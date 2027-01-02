; -----------------------------------------------------------------------------
; The start page of the demos built with SCENE (ps1_demo.s, info_show): what each
; one shows and the keys it takes.  The Makefile says which by INFO_<name>; the
; counts and the picture's size are scene.i's.  40 columns at most.
; -----------------------------------------------------------------------------
text_about	dc.b	27,"E",27,"f"		; clear, no cursor
	ifd	INFO_manta
	dc.b	"MANTA - PlayStation Demo One, 1995",13,10
	dc.b	"on the Atari Falcon030",13,10,13,10
	dc.b	"A manta ray that follows your keys, and",13,10
	dc.b	"200 fish that keep away from it.",13,10
	endc
	ifd	INFO_ridge
	dc.b	"RIDGE RACER drives by itself",13,10
	dc.b	"on the Atari Falcon030",13,10,13,10
	dc.b	"The drives of the 1995 game's own",13,10
	dc.b	"demonstration, recorded and played",13,10
	dc.b	"back.  Nobody can drive here.",13,10
	endc
	ifd	LV_SHOW				; all of tools/make_show_demo.py's
	dc.b	"A SHOW FROM A PLAYSTATION DEMO DISC",13,10
	dc.b	"on the Atari Falcon030",13,10,13,10
	dc.b	"A run of the original program, recorded",13,10
	dc.b	"and played back.  Nobody can play here.",13,10
	endc
	ifd	INFO_frost
	dc.b	"FROSTLINE",13,10,13,10
	dc.b	"Gliders attack two walking ice-drilling",13,10
	dc.b	"rigs on a frozen sea.  Endless, never",13,10
	dc.b	"the same twice.",13,10
	endc
	ifd	INFO_keep
	dc.b	"GLOAMKEEP",13,10,13,10
	dc.b	"A run through a castle's seven rooms,",13,10
	dc.b	"24 seconds, every pixel from a polygon.",13,10
	dc.b	"A benchmark.  It goes round until Esc.",13,10
	endc
	ifd	INFO_keep_lit
	dc.b	"GLOAMKEEP, lit",13,10,13,10
	dc.b	"A run through a castle's seven rooms,",13,10
	dc.b	"light and shadows painted into the",13,10
	dc.b	"textures.  It goes round until Esc.",13,10
	endc
	ifd	INFO_church
	dc.b	"SUNFALL MINSTER",13,10,13,10
	dc.b	"A slow flight through a church with",13,10
	dc.b	"coloured windows, 46 seconds, lit by",13,10
	dc.b	"radiosity.  It goes round until Esc.",13,10
	endc
	ifd	INFO_church_hires
	dc.b	"SUNFALL MINSTER",13,10,13,10
	dc.b	"Five minutes of flight through a church",13,10
	dc.b	"with coloured windows, also behind its",13,10
	dc.b	"pillars.  Lit by radiosity.",13,10
	endc
	ifd	INFO_destroyer
	dc.b	"STAR DESTROYER",13,10,13,10
	dc.b	"A Star Destroyer cruises past the",13,10
	dc.b	"second Death Star: three shots, 25 s.",13,10
	endc
	ifd	INFO_chase
	dc.b	"X-WING AND TIE FIGHTER",13,10,13,10
	dc.b	"A chase through an asteroid field.",13,10
	dc.b	"Endless, never the same twice.",13,10
	endc
	ifd	INFO_hoth
	dc.b	"HOTH",13,10,13,10
	dc.b	"Two AT-ATs in a snowstorm,",13,10
	dc.b	"two shots, 16 seconds.",13,10
	endc
	ifd	INFO_hoth_hires
	dc.b	"HOTH",13,10,13,10
	dc.b	"The large walker alone in a snowstorm,",13,10
	dc.b	"two shots, 16 seconds.",13,10
	endc
	dc.b	13,10,0

text_model	dc.b	"Models     ",0
text_vertices	dc.b	" vertices",13,10,"           ",0
text_triangles	dc.b	" triangles",13,10,0
text_picture	dc.b	"Picture    ",0
text_by		dc.b	" x ",0
text_colour	dc.b	", true colour",13,10,13,10,0

text_keys	dc.b	"KEYS",13,10
	ifd	INFO_manta			; manta.s's, not a film's
	dc.b	" Arrows  move        A, D  turn",13,10
	dc.b	" W, S    tilt        Q, E  far, near",13,10
	dc.b	" Return  scare the fish",13,10
	dc.b	" Space   every step / keep time",13,10
	else
	dc.b	" Space   every picture / keep time",13,10
	endc
	if	MUSIC
	dc.b	" M       music off, on",13,10
	endc
	dc.b	" Esc     quit",13,10,13,10
	ifd	INFO_manta
	dc.b	"Without a key it ends after 100 s.",13,10,13,10
	endc
	dc.b	"Press a key to start, Esc to leave.",13,10
	dc.b	"It starts by itself in 20 seconds.",0
