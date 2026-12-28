/* The sound unit and the disc's music.
 *
 * A sample is decoded when the program sends it to the unit, into bytes: once as it is and once at half its rate, for
 * notes that are much faster than our own 49,170 Hz / SOUND_FRAMES.  A byte is the number of a value (code_of), and there is
 * a table of 256 words for each of 24 levels, 2 dB apart.  Left and right become one: two would cost half as much again.
 *
 * The clock's interrupt (port.s) calls sound_tick, which mixes pieces of 128 samples into a ring that the sound DMA
 * plays over and over, two pieces ahead of it: so no picture that takes its time can stop the sound.  Notes and levels
 * change with a piece.  The DMA's registers may be the record channel's just then, therefore the place is reckoned from
 * the clock, and put right when a picture is done (sound_is_at).
 *
 * Playback shares the DMA's mode with the DSP's record link: 49,170 Hz and four tracks, of which only the first is heard.
 * One of our samples makes SOUND_FRAMES frames of 16 bytes, half of them the mean of it and the one before.
 *
 * The disc's music is in a file of its own (tools/ps1port/music.c): 4 bits a sample at the same rate, which the interrupt
 * decodes as it plays.  Not here: the echo, noise, voices that bend each other, volumes that move by themselves. */
#include "system.h"

SHARED u16 spu_voices[512];					/* the registers; the voices come first (regs.s) */
#define shadow spu_voices
enum { FRAMES = SOUND_FRAMES, PIECE = 128, PIECE_BYTES = PIECE * FRAMES * 16, RING = 4, AHEAD = 2, VOICES = 24, BLOCKS = 32768, LEVELS = 24, MOST = SOUND_NOTES,
	MUSIC_BLOCK = 34, HALF_FROM = 6850 / FRAMES,		/* pitches from there on, one and a half, take the samples at half rate */
	THEIRS = 44100 * PIECE * FRAMES / 49170 };		/* the unit's samples in a piece */
#ifdef HOST
static u8 full[BLOCKS * 28], half[BLOCKS * 14], marks[BLOCKS], ring[RING * PIECE_BYTES]; static u16 ends[BLOCKS]; static s16 tables[LEVELS][256];
void host_sound(const s16 *mix, u32 n);
#define WRITE_SET(what, bits) (what |= (bits))
#define WRITE_KEEP(what, bits) (what &= (bits))
#else
extern u8 sound_low[];						/* build.py's place */
#define full sound_low
#define half (sound_low + BLOCKS * 28)
#define marks (half + BLOCKS * 14)				/* the blocks' second bytes: 1 end, 2 repeat, 4 the loop's first */
#define ends ((u16*)(marks + BLOCKS))				/* which block a sample ends with */
#define ring (marks + BLOCKS * 3)
static s16 tables[LEVELS][256];
/* in one instruction, as the interrupt changes them, too */
#define WRITE_SET(what, bits) do { u32 b_ = (bits); __asm__ volatile ("or.l %1,%0" : "+m" (what) : "d" (b_) : "cc"); } while (0)
#define WRITE_KEEP(what, bits) do { u32 b_ = (bits); __asm__ volatile ("and.l %1,%0" : "+m" (what) : "d" (b_) : "cc"); } while (0)
#endif
enum { NONE = 0xffff };

/* ---- Samples ----------------------------------------------------------------------------------- */
static u8 code_of[1024];					/* by a value's upper ten bits: steps of 64, from 4096 on of 512, rounded down */
static s32 value_of(u32 code) { s32 c = (s8)code, a = c < 0 ? ~c : c; a = a < 64 ? a * 64 + 32 : (a - 56) * 512 + 256; return c < 0 ? -a : a; }
static s32 last, before; static u32 to_come = ~0u, open_from, place;
static void decode_here(const u32 *from, u32 block) {
	static const s16 filters[8][2] = {{0, 0}, {60, 0}, {115, -52}, {98, -55}, {122, -60}, {0, 0}, {0, 0}, {0, 0}};
	u32 w = *from++, shift = (w & 15) > 12 ? 9 : w & 15, i; s32 f = filters[w >> 4 & 7][0], g = filters[w >> 4 & 7][1], x, y = last, z = before;
	u8 *to = full + block * 28, *less = half + block * 14;
	marks[block] = w >> 8; w >>= 16; shift += 16;
	for (i = 0; i < 28; i++) {
		if ((i & 7) == 4) w = *from++;
		x = ((s32)(w << 28) >> shift) + ((y * f + z * g + 32) >> 6); w >>= 4;
		if (x > 32767) x = 32767; else if (x < -32768) x = -32768;
		*to++ = code_of[(x + 2 * y + z >> 8) + 512];			/* softened as the unit does it between two samples */
		if (i & 1) *less++ = code_of[(x + y >> 7) + 512];
		z = y; y = x;
	}
	if (w = marks[block] & 1) y = z = 0;				/* another sample begins */
	last = y; before = z;
}
#ifdef HOST
#define decode decode_here
#else								/* on the DSP, ten times as fast (gte.s), unless an interrupt might disturb it */
void sound_block(const u32 *from, u8 *to, u8 *less, s32 *state, u32 scale, u32 g, u32 f);
static void decode(const u32 *from, u32 block) {
	static const s32 filters[8][2] = {{0, 0}, {60 << 16, 0}, {115 << 16, -(52 << 16)}, {98 << 16, -(55 << 16)}, {122 << 16, -(60 << 16)}, {0, 0}, {0, 0}, {0, 0}};
	extern u32 in_interrupt; u32 w = *from, shift = (w & 15) > 12 ? 9 : w & 15; s32 state[2];
	if (in_interrupt) { decode_here(from, block); return; }
	state[0] = last << 8; state[1] = before << 8;
	sound_block(from, full + block * 28, half + block * 14, state, 0x400000 >> shift, filters[w >> 4 & 7][1], filters[w >> 4 & 7][0]);
	marks[block] = w >> 8;
	if (w >> 8 & 1) last = before = 0; else last = state[0] << 8 >> 16, before = state[1] << 8 >> 16;	/* another sample begins */
}
#endif
u32 sound_blocks, sound_blocks_late;				/* how many have come, and in an interrupt, for test.c */
static void unroll(u32 first, u32 until);
static void put(u32 at, u32 n) {
	u32 block = place >> 4, first = block, k;
	if (place != to_come) { open_from = block; last = before = 0; }
	place += n * 4;
	for (n >>= 2; n; n--, at += 16, block++) {
		if (block >= BLOCKS) break;
		sound_blocks++;
#ifdef HOST
		{ u32 four[4]; for (k = 0; k < 4; k++) four[k] = LW(at + 4 * k); decode(four, block); }
#else
		decode((const u32*)at, block);
#endif
		if (marks[block] & 1) { for (k = open_from; k <= block; k++) ends[k] = block; open_from = block + 1; }
	}
	for (k = open_from; k < block; k++) ends[k] = NONE;
	to_come = place; unroll(first, block);
}
static u16 by_hand[8]; static u32 in_hand;
#if defined HOST || defined SOUND_KEPT				/* for programs that keep other things there and read them back */
static u32 kept[131072];
#endif
void spu_put(u32 at, u32 n) {					/* N words by DMA */
#if defined HOST || defined SOUND_KEPT
	u32 i; for (i = 0; i < n; i++) kept[(place >> 2) + i & 131071] = LW(at + 4 * i);
#endif
	in_hand = 0; put(at, n);
}
static void spu_hand(u32 v) {					/* a halfword: Sony's library makes its silent block with them */
	u32 k, block = place >> 4, w[4];
	by_hand[in_hand++] = v; if (in_hand < 8) return;
	in_hand = 0; for (k = 0; k < 4; k++) w[k] = by_hand[2 * k + 1] << 16 | by_hand[2 * k];
	if (place != to_come) last = before = 0;
	if (block < BLOCKS) { decode(w, block); ends[block] = marks[block] & 1 ? block : NONE; unroll(block, block + 1); }
	place += 16; to_come = ~0u;
}
void spu_get(u32 at, u32 n) {
#if defined HOST || defined SOUND_KEPT
	for (; n; n--, at += 4, place += 4) SW(at, kept[place >> 2 & 131071]);
#endif
}

/* ---- Envelopes --------------------------------------------------------------------------------- */
/* What THEIRS samples (a piece) make of a level of 0 to 32767, in 1/256.  A rate is a shift and a step */
static u32 rises[128], falls[128], keeps[128];			/* keeps: what is left of 65536 */
static void envelopes_start(void) {
	u32 r, i, n, x;
	for (r = 0; r < 128; r++) {
		u32 s = r >> 2, up = 7 - (r & 3), down = 8 - (r & 3);
		rises[r] = s < 11 ? up << (11 - s) : up; falls[r] = s < 11 ? down << (11 - s) : down;
		x = falls[r] >= 32768 ? 0 : 0x80000000u - (s < 11 ? falls[r] << 16 : (falls[r] << 16) >> (s - 11));
		rises[r] = s < 11 ? rises[r] >= 32768 / THEIRS ? 32767 << 8 : rises[r] * THEIRS << 8 : (rises[r] * THEIRS << 8) >> (s - 11);
		falls[r] = s < 11 ? falls[r] >= 32768 / THEIRS ? 32767 << 8 : falls[r] * THEIRS << 8 : (falls[r] * THEIRS << 8) >> (s - 11);
		for (n = 0x80000000u, i = THEIRS; i; i >>= 1) { if (i & 1) n = (u32)((u64)n * x >> 31); x = (u32)((u64)x * x >> 31); }
		keeps[r] = n >> 15;
	}
}
static struct Voice { u32 at, part; s32 level; u32 step, volumes, end; u16 first, stop, loop, start, pitch, heard; u8 phase, halved, gain, spare; } voice[VOICES];	/* phase: 0 silent, 1 attack, 2 decay, 3 sustain, 4 release */
static s32 fallen(s32 level, u32 rate) { return (level >> 8) * (s32)keeps[rate] >> 8; }
static void envelope(struct Voice *v, u32 low, u32 high) {
	s32 e = v->level; u32 r;
	if (v->phase == 1) { r = low >> 8 & 127; e += low & 0x8000 && e > 0x6000 << 8 ? rises[r] >> 2 : rises[r]; if (e >= 32767 << 8) { e = 32767 << 8; v->phase = 2; } }
	else if (v->phase == 2) { s32 to = ((low & 15) + 1) << 19; e = fallen(e, low >> 2 & 60); if (e <= to) { if (to < 32767 << 8) e = to; v->phase = 3; } }
	else if (v->phase == 3) {
		r = high >> 6 & 127;
		if (!(high & 0x4000)) { e += high & 0x8000 && e > 0x6000 << 8 ? rises[r] >> 2 : rises[r]; if (e > 32767 << 8) e = 32767 << 8; }
		else e = high & 0x8000 ? fallen(e, r) : e - (s32)falls[r];
	} else { r = (high & 31) << 2; e = high & 32 ? fallen(e, r) : e - (s32)falls[r]; if (e < 256) v->phase = 0; }
	v->level = e < 0 ? 0 : e;
}

/* ---- The registers ----------------------------------------------------------------------------- */
static volatile u32 keyed, released, looped, playing, ended;	/* a bit for each voice; looped: the program has said where it goes on */
u32 spu_read(u32 a) {
	a &= 0x3fe;
	if (a == 0x1ae) return shadow[0x1aa / 2] & 0x3f;
	if (a == 0x19c) return ended & 0xffff; if (a == 0x19e) return ended >> 16;
	return shadow[a / 2];
}
void spu_write(u32 a, u32 v) {
	u32 i;
	a &= 0x3fe; shadow[a / 2] = (u16)v;
	if (a < 0x180) { if ((a & 14) == 14) WRITE_SET(looped, 1u << (a >> 4)); return; }
	switch (a) {
	case 0x18a: v = (v & 0xff) << 16;
	case 0x188:
		v &= 0xffffff; if (!v) return;
		for (i = 0; i < VOICES; i++) if (v >> i & 1) { voice[i].start = shadow[i * 8 + 3]; shadow[i * 8 + 6] = 1; }
		WRITE_KEEP(looped, ~v); WRITE_KEEP(ended, ~v); WRITE_KEEP(released, ~v); WRITE_SET(keyed, v); return;
	case 0x18e: v = (v & 0xff) << 16;
	case 0x18c: WRITE_SET(released, v & 0xffffff); return;
	case 0x1a6: place = v << 3; in_hand = 0; return;
	case 0x1a8: spu_hand(v); return;
	}
}

/* ---- The mixer --------------------------------------------------------------------------------- */
static s16 mix[PIECE]; static u16 gains[LEVELS]; static u8 level_of[512];
struct Run { const u8 *from; u32 place, step; const s16 *table; };	/* place and step: the fraction above, whole ones below */
#ifdef HOST
static void mix_add(s16 *to, u32 n, const struct Run *r) { u32 p = r->place << 16 | r->place >> 16, s = r->step << 16 | r->step >> 16; for (; n; n--, p += s) *to++ += r->table[r->from[p >> 16]]; }
static void mix_first(s16 *to, const struct Run *r) { u32 i; for (i = 0; i < PIECE; i++) to[i] = 0; mix_add(to, PIECE, r); }
static void mix_two(s16 *to, const struct Run *r) { mix_add(to, PIECE, r); mix_add(to, PIECE, r + 1); }
static void mix_first_two(s16 *to, const struct Run *r) { mix_first(to, r); mix_add(to, PIECE, r + 1); }
static void sound_out(const s16 *from, u8 *to) { host_sound(from, PIECE); }
#else								/* mix.s: whole pieces but for mix_add */
void mix_add(s16 *to, u32 n, const struct Run *r); void mix_first(s16 *to, const struct Run *r); void mix_two(s16 *to, const struct Run *r); void mix_first_two(s16 *to, const struct Run *r); void sound_out(const s16 *from, u8 *to);
#endif
static volatile u32 music_on; static u32 mixed;			/* there is something in the mix */
static void mix_clear(void) { u32 i, *p = (u32*)mix; for (i = 0; i < PIECE / 2; i++) p[i] = 0; mixed = 1; }
static u32 loop_of(struct Voice *v) {				/* where V goes on behind its end */
	u32 k;
	if (v->loop == NONE) { for (k = v->stop; k > v->first && !(marks[k] & 4); k--); v->loop = k; }
	return v->loop;
}
static void loudness(struct Voice *v, u32 e) {			/* the table for its level and its volumes: the mean of left and right */
	s32 l = (s16)(v->volumes >> 16), m = (s16)v->volumes; u32 a = shadow[0x180 / 2] & 0x7fff;
	if (l < 0) l = l & 0x4000 ? -l & 0x7fff : 0x3fff; if (m < 0) m = m & 0x4000 ? -m & 0x7fff : 0x3fff;	/* bit 15 moves it by itself: we take it for loud */
	if (l & 0x4000) l = 0x8000 - l; if (m & 0x4000) m = 0x8000 - m; if (a & 0x4000) a = 0x8000 - a;		/* turned round */
	l = ((u32)(l + m) * e >> 15) * a >> 14; l >>= 6; v->gain = level_of[l > 511 ? 511 : l];
}
static void silent(struct Voice *v, u32 i) { v->phase = 0; v->level = 0; shadow[i * 8 + 6] = 0; playing &= ~(1u << i); }
/* V goes on for N samples behind its end, over and over or not at all.  Is it still there? */
static u32 again(struct Voice *v, u32 i, u32 size) {
	u32 from, long_, over = v->at - v->end;
	ended |= 1u << i;
	if (!(marks[v->stop] & 2)) return 0;
	from = looped >> i & 1 ? shadow[i * 8 + 7] >> 1 : loop_of(v);
	if (from >= BLOCKS || ends[from] == NONE) return 0;
	if (from != v->first || ends[from] != v->stop) { v->stop = ends[from]; v->first = from; v->loop = NONE; }
	v->end = (v->stop + 1) * size; long_ = (v->stop + 1 - from) * size; if (over >= long_) over %= long_;
	v->at = from * size + over;
	return 1;
}
static void other_pitch(struct Voice *v, u32 pitch) {
	u32 halved; v->pitch = pitch; if (pitch > 0x4000) pitch = 0x4000;
	halved = pitch > HALF_FROM; v->step = pitch * (3674 * FRAMES) >> (8 + halved);	/* 44100 / 49169.92 / 4096 * 65536 * 256 */
	if (halved != v->halved) {
		if (halved) { v->part = v->part >> 1 | (v->at & 1) << 15; v->at >>= 1; } else { v->at = v->at << 1 | v->part >> 15; v->part = v->part << 1 & 0xffff; }
		v->halved = halved; v->end = (v->stop + 1) * (halved ? 14 : 28);
	}
}
/* A loop of a block or two comes round some twenty times in a piece.  So it is written out over and over, once, and is a run
 * like any other then.  0: V is not in one */
enum { SHORT = 256, ROLLED = SHORT + 128 * 11 };			/* 11: more than the largest step */
static struct Rolled { u32 from, long_, have; u8 at[ROLLED]; } rolled[VOICES];
static const u8 *rolled_loop(struct Voice *v, u32 i, u32 went) {
	struct Rolled *r = rolled + i; u32 size = v->halved ? 14 : 28, from, long_, need, k;
	if (!(marks[v->stop] & 2)) return 0;
	from = looped >> i & 1 ? shadow[i * 8 + 7] >> 1 : loop_of(v);
	if (from >= BLOCKS || ends[from] != v->stop || from > v->stop) return 0;
	long_ = (v->stop + 1 - from) * size; from *= size;
	if (long_ > SHORT || v->at < from) return 0;
	need = long_ + went + 1; if (need > ROLLED) return 0;
	from += v->halved ? BLOCKS * 28 : 0;
	if (r->from != from || r->long_ != long_) { r->from = from; r->long_ = long_; r->have = 0; }
	if (r->have < need) {
		if (r->have < long_) { const u8 *of = v->halved ? half - BLOCKS * 28 : full; for (k = 0; k < long_; k++) r->at[k] = of[from + k]; r->have = long_; }
		for (k = r->have; k < need; k++) r->at[k] = r->at[k - long_];
		r->have = need;
	}
	return r->at + (v->at - (v->end - long_));
}
static void unroll(u32 first, u32 until) {			/* other samples have come there */
	u32 i, a, b;
	for (i = 0; i < VOICES; i++) {
		struct Rolled *r = rolled + i;
		if (r->from < BLOCKS * 28) { a = first * 28; b = until * 28; } else { a = BLOCKS * 28 + first * 14; b = BLOCKS * 28 + until * 14; }
		if (r->from < b && r->from + r->long_ > a) r->long_ = 0;
	}
}
static void to_its_end(struct Voice *v, u32 i, const s16 *t) {	/* a piece with a sample's end in it */
	u32 done = 0, went;
	if (!t) {
		went = v->part + v->step * PIECE; v->at += went >> 16; v->part = went & 0xffff;
		if (!again(v, i, v->halved ? 14 : 28)) silent(v, i);
		return;
	}
	if (!mixed) mix_clear();
	while (done < PIECE) {
		u32 n = PIECE - done, gap = v->end - v->at;
		if (gap < 65536 / 4) { u32 enough = v->step ? ((gap << 16) - v->part + v->step - 1) / v->step : n; if (enough < n) n = enough; }
		if (n) { struct Run r; r.from = (v->halved ? half : full) + v->at; r.place = v->part << 16; r.step = v->step << 16 | v->step >> 16; r.table = t; mix_add(mix + done, n, &r); }
		went = v->part + v->step * n; v->at += went >> 16; v->part = went & 0xffff; done += n;
		if (v->at >= v->end && !again(v, i, v->halved ? 14 : 28)) { silent(v, i); break; }
	}
}
/* No more than MOST notes are heard, the loudest of the piece before (all above the level LIMIT and FEW with it), and never
 * more than the sum of four full ones: that would run over */
static void voices(u32 heard) {
	static struct Run whole[2]; static u32 limit = LEVELS, few; u32 left = 0, some = few, room = music_on ? 94000 : 127000, bits, i, count = 0; u8 levels[VOICES];
	for (bits = playing; bits; bits &= bits - 1) {
		struct Voice *v; const u16 *r; const s16 *t = 0; const u8 *from; u32 e, volumes, went, over;
		i = 31 - __builtin_clz(bits & -bits); v = voice + i; r = shadow + i * 8;
		envelope(v, r[4], r[5]);
		if (!v->phase) { silent(v, i); continue; }
		e = v->level >> 8; shadow[i * 8 + 6] = (u16)(e | !e);
		volumes = *(const u32*)r;
		if ((v->heard ^ e) & 0xff80 || volumes != v->volumes) { v->heard = e; v->volumes = volumes; loudness(v, e | 0x40); }
		if (r[2] != v->pitch) other_pitch(v, r[2]);
		levels[count++] = v->gain;
		if (heard && (v->gain < limit || v->gain == limit && some && some--) && gains[v->gain] <= room) { t = tables[v->gain]; room -= gains[v->gain]; }
		went = v->part + v->step * PIECE;
		over = v->at + (went >> 16) >= v->end; from = 0;
		if (over && (!t || !(from = rolled_loop(v, i, went >> 16)))) { to_its_end(v, i, t); continue; }
		if (t) {
			struct Run *w = whole + left; w->from = from ? from : (v->halved ? half : full) + v->at; w->place = v->part << 16; w->step = v->step << 16 | v->step >> 16; w->table = t;
			if (left ^= 1) ; else if (mixed) mix_two(mix, whole); else { mix_first_two(mix, whole); mixed = 1; }
		}
		v->at += went >> 16; v->part = went & 0xffff;
		if (over) again(v, i, v->halved ? 14 : 28);
	}
	if (left) { if (mixed) mix_add(mix, PIECE, whole); else { mix_first(mix, whole); mixed = 1; } }
	limit = LEVELS; few = 0;
	if (count > MOST) {
		u32 k; u8 many[LEVELS + 1]; for (k = 0; k <= LEVELS; k++) many[k] = 0;
		for (k = 0; k < count; k++) many[levels[k]]++;
		for (few = MOST, k = 0; k < LEVELS && many[k] <= few; k++) few -= many[k];
		if (k == LEVELS) few = 0;
		limit = k;
	}
}

/* ---- The disc's music -------------------------------------------------------------------------- */
/* music.c's file: blocks of a shift, a spare byte and 64 samples of 4 bits, first the upper ones.  A sample is that many
 * shifted, and fifteen sixteenths of the one before */
extern const char music_name[]; extern const u32 music_first, music_sectors;	/* what part of the disc is in it */
static u32 music_at, music_end, music_from, music_have, music_room; static u8 *music_place;	/* in blocks */
static s32 music_value; static s32 music_pairs[13][256]; static u32 music_level;
static void music_volume(u32 v) {				/* 0 to 256, a quarter as loud, as the notes' tables */
	u32 s, i;
	if (v == music_level) return;
	music_level = v;
	for (s = 0; s < 13; s++) for (i = 0; i < 256; i++) music_pairs[s][i] = ((s32)(((s32)(i << 24) >> 28 << 12 >> s) * (s32)v) >> 10) << 16 | ((s32)(((s32)(i << 28) >> 28 << 12 >> s) * (s32)v) >> 10 & 0xffff);
}
#ifdef HOST
static s32 music_piece(s16 *to, const u8 *from, s32 x, const s32 *pairs) {
	u32 i, k; for (i = 0; i < 32; i++) for (k = 0; k < 2; k++) { s32 p = pairs[from[i]]; *to++ = x = (s16)(x - (x >> 4) + (k ? (s16)p : p >> 16)); }
	return x;
}
#else
s32 music_piece(s16 *to, const u8 *from, s32 x, const s32 *pairs);
#endif
s32 file_read(const char *name, u32 from, void *at, u32 n);
#ifndef HOST
u32 sound_wanted; extern volatile u32 sound_off; void sound_play(void); void sound_stop(void); void sound_wake(void); void sound_sleep(void);
#endif
void sound_feed(void) {						/* not in an interrupt: the next part, when this one is over */
	extern u32 in_interrupt; u32 n;
	if (in_interrupt) return;
#ifndef HOST
	if (sound_off == sound_wanted) { sound_wanted = !sound_off; if (sound_off) sound_stop(); else sound_play(); }
#endif
	if (!music_on || music_at - music_from < music_have) return;
	n = music_end - music_at; if (n > music_room) n = music_room;
	if (!n) { music_on = 0; return; }
	music_have = 0; music_from = music_at;
	if (file_read(music_name, music_at * MUSIC_BLOCK, music_place, n * MUSIC_BLOCK) != (s32)(n * MUSIC_BLOCK)) { music_on = 0; return; }
	music_have = n;
}
void sound_track(u32 sector, u32 end) {				/* from that sector on */
	music_on = 0;
	if (!music_sectors || !music_room || sector + 150 < music_first || sector >= music_first + music_sectors) return;
	music_at = sector < music_first ? 0 : (u32)((u64)(sector - music_first) * MUSIC_RATE >> 16);
	music_end = (u32)((u64)music_sectors * MUSIC_RATE >> 16); music_value = 0; music_on = 1;
}
void sound_stream(u32 from, u32 to) { music_on = 0; if (!music_room) return; music_at = from; music_end = to; music_value = 0; music_on = 1; }		/* blocks of the file: compressed sound of the disc (hardware.c) */
void sound_silence(void) { music_on = 0; }
void sound_room(u8 *at, u32 bytes) { music_place = at; music_room = bytes / MUSIC_BLOCK; }

/* ---- The clock's turn -------------------------------------------------------------------------- */
static u32 due, made, last_time; volatile u32 sound_runs, sound_off;	/* pieces: 1/65536, whole ones */
static u32 still;						/* silent pieces: the ring needs no more of them, and after a second the DMA sleeps, which
								 * takes a tenth of the bus and more */
enum { AWAKE = 1, ASLEEP = 2, SLEEP = 64 };			/* sound_runs: 0 while TOS is at work or nobody wants sound */
static void piece(u8 *to) {
	u32 control = shadow[0x1aa / 2], now, i, quiet = sound_off;	/* the program looks at the notes even if nobody hears them */
	if ((now = keyed) != 0) {
		WRITE_KEEP(keyed, ~now);
		for (i = 0; i < VOICES; i++) if (now >> i & 1) {
			struct Voice *v = voice + i; u32 b = v->start >> 1;
			if (ends[b] == NONE) { playing &= ~(1u << i); v->phase = 0; shadow[i * 8 + 6] = 0; continue; }
			v->halved = 0; v->pitch = 0; v->step = 0; v->volumes = ~0u; v->first = b; v->stop = ends[b]; v->loop = NONE; v->at = b * 28; v->end = (v->stop + 1) * 28; v->part = 0; v->level = 0; v->phase = 1; playing |= 1u << i;
		}
	}
	if ((now = released & ~keyed) != 0) { WRITE_KEEP(released, ~now); for (i = 0; i < VOICES; i++) if (now >> i & 1 && voice[i].phase) voice[i].phase = 4; }
	mixed = 0;
	for (i = 0; i < PIECE / 64; i++) if (music_on && music_at - music_from < music_have) {
		if (!quiet) {
			const u8 *b = music_place + (music_at - music_from) * MUSIC_BLOCK;
			if (!i) music_volume(control & 1 && control & 0xc000 ? (shadow[0x1b0 / 2] & 0x7fff) >> 7 : 0); else if (!mixed) mix_clear();
			music_value = music_piece(mix + i * 64, b + 2, music_value, music_pairs[b[0] > 12 ? 12 : b[0]]); mixed = 1;
		}
		music_at++;
	} else if (mixed) { u32 k; for (k = 0; k < 64; k++) mix[i * 64 + k] = 0; }
#ifdef TEST_MUTE						/* the playback alone */
	quiet = 1;
#endif
	if (playing) voices((control & 0xc000) == 0xc000 && !quiet);
	if (mixed) still = 0; else if (still < SLEEP) still++;
	if (quiet) return;
#ifndef HOST
	if (sound_runs == ASLEEP) { if (!mixed) return; to = ring + PIECE_BYTES; }	/* the first piece of the ring stays silent */
#else
	still = 0;						/* sound.raw has the silence, too */
#endif
	if (still <= RING) { if (!mixed) mix_clear(); sound_out(mix, to); }
#ifdef TEST_SOUND
	{ void test_sound(const s16 *mix); test_sound(mix); }
#endif
}
void sound_tick(u32 time) {
	if (!(sound_runs | sound_off)) { last_time = time; return; }	/* TOS is at work */
	due += (time - last_time) * (125875 / FRAMES); last_time = time;	/* 49169.92 / 200 / 128 * 65536 */
	if ((s16)((due >> 16) + 1 - made) > 0) made = (due >> 16) + 1;	/* late: those are over */
	while ((s16)((due >> 16) + AHEAD - made) > 0) {
#ifdef TEST
		extern u32 test_mixing[4]; u32 t = machine_fine(), i, n = 0;
		piece(ring + made % RING * PIECE_BYTES);
		for (i = playing; i; i &= i - 1) n++;
		test_mixing[0] += machine_fine() - t; test_mixing[1]++; test_mixing[2] += n; if (music_on) test_mixing[3]++;
#else
		piece(ring + made % RING * PIECE_BYTES);
#endif
		made++;
#ifndef HOST
		if (sound_runs == ASLEEP && mixed) { sound_wake(); due = 0; made = 2; }
		else if (sound_runs == AWAKE && still == SLEEP) sound_sleep();
#endif
	}
}
#ifndef HOST
/* What the DMA says, bytes from the ring's start.  Interrupts off */
void sound_is_at(u32 at) {
	s32 far = (s32)((at * 32 / FRAMES - due) << 14) >> 14;	/* the ring's four pieces: 18 bits */
	if (far < 0 || far > 0x14000) due += far;
}
u8 *sound_ring(void) { return ring; }
void sound_clear(void) {					/* it is stopped and sleeps then */
	 u32 i, *p = (u32*)ring; for (i = 0; i < RING * PIECE_BYTES / 4; i++) p[i] = 0; due = made = 0; still = SLEEP; }
#endif
void sound_start(void) {					/* the memory is not in the image */
	u32 i, k; s32 g = 32768;
	for (i = 0; i < 1024; i++) { s32 x = ((s32)i - 512) * 64, a = x < 0 ? ~x : x; a = a < 4096 ? a >> 6 : 56 + (a >> 9); code_of[i] = (u8)(x < 0 ? ~a : a); }
	for (i = 0; i < LEVELS; i++) { gains[i] = g; g = g * 26008 >> 15; }	/* 2 dB */
	for (i = 0; i < 512; i++) { for (k = 0; k < LEVELS && (s32)(i * 64 + 32) < (s32)(gains[k] * 29205 >> 15); k++); level_of[i] = k; }
	for (k = 0; k < LEVELS; k++) for (i = 0; i < 256; i++) tables[k][i] = value_of(i) * gains[k] >> 17;	/* a quarter as loud */
	for (i = 0; i < BLOCKS; i++) ends[i] = NONE, marks[i] = 0;
	envelopes_start(); music_level = ~0u;
#ifndef HOST
	sound_wanted = 1; sound_play();
#ifdef TEST_SILENCE
	sound_off = 1; sound_feed();
#endif
#endif
}
#ifdef TEST_MIX							/* how long its parts take */
void test_say(const char *what, u32 v);
void test_mix(void) {
	static struct Run r[2]; u32 i, t; static u8 some[64];
	for (i = 0; i < 2; i++) r[i].from = full + 1000 * i, r[i].place = 0, r[i].step = 0x80000001, r[i].table = tables[5 * i];
	sound_runs = 0;
	{ u32 seed = 1, k, n, wrong = 0, far = 0, b[4]; s32 d;	/* the DSP's codes against ours */
		for (n = 0; n < 400; n++) {
			for (k = 0; k < 4; k++) { seed = seed * 1103515245 + 12345; b[k] = seed >> 16; seed = seed * 1103515245 + 12345; b[k] |= seed & 0xffff0000; }
			b[0] = b[0] & 0xffff0000 | (n % 5) << 4 | (n / 5 % 13); last = b[1] >> 18; before = b[2] >> 18; if (n & 1) before = -before;
			{ s32 l = last, z = before, m; decode_here(b, 0); m = last; last = l; l = before; before = z; decode(b, 1);
				if (last - m > 1 || m - last > 1 || before - l > 1 || l - before > 1) wrong += 10000; last = before = 0; }
			for (k = 0; k < 28; k++) { d = (s8)full[k] - (s8)full[28 + k]; if (d) wrong++; if (d > 1 || d < -1) far++; }
			for (k = 0; k < 14; k++) { d = (s8)half[k] - (s8)half[14 + k]; if (d) wrong++; if (d > 1 || d < -1) far++; }
		}
		test_say("codes of 16800 that differ:", wrong); test_say("by more than one:", far);
		t = machine_fine(); for (i = 0; i < 1000; i++) decode(b, 0); test_say("ns: decode", (machine_fine() - t) * 7559 / 1000);
		t = machine_fine(); for (i = 0; i < 100; i++) decode_here(b, 0); test_say("ns: decode_here", (machine_fine() - t) * 7559 / 100);
		for (i = 0; i < 28; i++) full[i] = full[28 + i] = half[i] = 0; marks[0] = marks[1] = 0; last = before = 0; }
#define TIMES(what, call) t = machine_fine(); for (i = 0; i < 1000; i++) call; test_say(what, (machine_fine() - t) * 7559 / 1000)
	TIMES("ns: sound_out", sound_out(mix, ring)); TIMES("ns: mix_two", mix_two(mix, r)); TIMES("ns: mix_first_two", mix_first_two(mix, r)); TIMES("ns: mix_add", mix_add(mix, PIECE, r)); TIMES("ns: music_piece", music_piece(mix, some, 0, music_pairs[3]));
	for (i = 0; i < 4; i++) voice[i].phase = 3, voice[i].level = 30000 << 8, voice[i].stop = 9000, voice[i].pitch = 0, voice[i].volumes = 0, shadow[8 * i] = shadow[8 * i + 1] = 0x3000 - i * 256, shadow[8 * i + 5] = 0x1fc0, shadow[8 * i + 2] = 0x700; shadow[0x180 / 2] = shadow[0x182 / 2] = 0x3fff;
	playing = 15; TIMES("ns: four notes", (voice[0].at = voice[1].at = voice[2].at = voice[3].at = 0, voices(1))); TIMES("ns: four unheard", (voice[0].at = voice[1].at = voice[2].at = voice[3].at = 0, voices(0)));
	playing = 0; sound_play();
}
#endif
