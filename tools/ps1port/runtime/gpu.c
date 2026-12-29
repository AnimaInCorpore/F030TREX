/* The graphics unit: its commands become surfaces for the DSP's renderer, near ones first.
 *
 * What a program draws is gathered until it shows it, has to be read back, or fills the list.  The 68030
 * draws texels that are screen words, so each texture is unpacked, with its colours and its light, into a
 * store that forgets the oldest ones.  Light that changes across a textured surface goes in steps of 8 texels, or
 * becomes its mean where that is hardly seen.
 * The video memory itself holds what programs load into it; pictures that are drawn lie in pages, each of
 * which stands for a part of that memory.  It is copied from one to the other only where a program asks for it. */
#include "system.h"
#include "gpu.h"
#include "pixels.h"

#ifdef HOST
void gpu_trace(const char *what, u32 a, u32 b, u32 c, u32 d);
#define TRACE(what, a, b, c, d) gpu_trace(what, a, b, c, d)
#elif defined TEST_TRACE
void test_trace(const char *what, u32 a, u32 b, u32 c, u32 d);
#define TRACE(what, a, b, c, d) test_trace(what, a, b, c, d)
#else
#define TRACE(what, a, b, c, d) ((void)0)
#endif
u16 vram[512][1024];
const u16 *texture_at[TEXTURES];

/* ---- State ------------------------------------------------------------------------------------- */
static u32 status = 0x14802000, mode, display_x, display_y, line_first = 16, line_last = 256, column_first, column_last, odd;
/* What falcon/lists.s works with, too, which has these places in it */
struct Page; struct Quad;
SHARED struct Front { u32 draw_mode; s32 offset_x, offset_y; struct Page *target; u32 quads, rows, rows_before, unfinished, loose, picture_serial, serial, skew, windowed; } front;
#ifndef HOST
#define AT(type, member, n) _Static_assert(__builtin_offsetof(struct type, member) == n, "falcon/lists.s")
AT(Front, target, 12); AT(Front, quads, 16); AT(Front, unfinished, 28); AT(Front, loose, 32); AT(Front, picture_serial, 36); AT(Front, serial, 40); AT(Front, skew, 44); AT(Front, windowed, 48);
#endif
#define draw_mode front.draw_mode
#define offset_x front.offset_x
#define offset_y front.offset_y
#define target front.target
#define quads front.quads		/* in the list */
#define rows front.rows			/* of all of them: the DSP's stream has its end, too */
#define rows_before front.rows_before
#define unfinished front.unfinished	/* the last surface still waits for its texture */
#define loose front.loose		/* the drawing area may have changed */
#define picture_serial front.picture_serial
#define skew front.skew						/* how far left of its place a pixel looks for its texel: gpu.h, struct Quad */
#define serial front.serial
#define windowed front.windowed		/* which of windows[] textures are seen through; 0: none, as nearly always */
static u32 window, windows[32], clip_x0, clip_y0, clip_x1, clip_y1;	/* in the video memory */
static u32 word[16], words, needed;			/* a command that is not complete */
static struct { u32 kind, x, y, w, h, at, left; } transfer;	/* 1 = to the video memory, 2 = from it */
static u32 line_open, line_colour, line_from, line_next, line_has;
static u32 answer;

/* Pages, and the parts of the video memory that they stand for */
struct Page { s32 x, y; u32 w, h, top, newer, fresh, last, part; s16 x0, y0, x1, y1; u32 still, left_out; };
	/* newer: than the memory; fresh: the memory is newer; w = 0: free; part: only from X0, Y0 to X1, Y1 has been drawn; still: see below */
static struct Page pages[PAGES];
static s32 aimed = -1, on = -1;				/* what is drawn, and what is shown */
static u32 behind;					/* pictures that were left out since then */
static struct { s16 x0, y0, x1, y1; } clip;		/* in pixels of the page */
static volatile u32 inside;				/* drawing, which an interrupt may come upon */
static u32 clipped, pages_used;
/* Column of the target to 1/16 columns of the page, + 15: the first pixel that is not left of it.  With as many columns as
 * the page has, edges are the original's; else each pixel shows the column that its middle lies in, and its texel */
SHARED s16 across[2048];
static u32 across_w;
SHARED struct Quad quad[QUADS + 2];
enum { ROWS = 40000 };
/* Large pictures of this list, which programs draw again and again as they fade: what the same one covers is taken out,
 * and their textures are unpacked with the last of them */
static struct Big { u32 page; u16 quad, texture, high; } big[16]; static u32 bigs, covered;
static void settle(void);

static void flush(void);
static void save_pages(u32 x, u32 y, u32 w, u32 h, u32 over);

/* ---- Textures ---------------------------------------------------------------------------------- */
enum { STORE_ROWS =
#ifdef HOST
	5120
#else
	STORE_KB * 2
#endif
};
u32 gpu_width(void);
extern u16 store[][256];				/* 256 texels in a row */
struct Texture { u32 page, look; u8 u0, v0, u1, v1; u16 next, number; u8 holes, mixes; /* 2: some texels do, not yet counted */ u8 waits; /* it is not unpacked yet */ u8 less; /* U0 to V1 count 2^LESS texels */ u16 checked; u32 made; u16 more; u16 soft[2]; /* with LOOK's bit 31 the light of the lower corners, as LOOK has that of the upper ones */ };
SHARED struct Texture texture[TEXTURES];
SHARED u16 hash[1024];
static u32 changed_row[16][512], changed_cell[16][32];	/* when what lies there was loaded */

static void touch(u32 x, u32 y, u32 w, u32 h) {			/* before that is loaded */
	u32 c, r;
	if (bigs) settle();
	serial++;
	for (c = x >> 6; c <= (x + w - 1) >> 6; c++) for (r = 0; r < h; r++) { u32 q = y + r & 511; changed_row[c & 15][q] = serial; changed_cell[c & 15][q >> 4] = serial; }
}
/* The colours of a texture in its light.  Many textures share theirs, and come one after the other */
static u32 changed_colours(u32 page) {				/* when they were loaded */
	u32 c = page >> 18 & 15, n = page & 0x80 ? (page >> 16 & 3) + 15 >> 2 : 0, row = page >> 22 & 511, last = 0;
	for (;; c = c + 1 & 15) { if (changed_row[c][row] > last) last = changed_row[c][row]; if (!n--) return last; }
}
static u16 palette[256]; static u32 pair[256], palette_of = ~0u, palette_look, palette_made, palette_said, paired;
static u32 colours(u32 page, u32 look) {			/* what light_row says of them */
	u32 key = page & 0x7fff0080;
	if (key == palette_of && look == palette_look && changed_colours(page) <= palette_made) return palette_said;
	palette_of = key; palette_look = look; palette_made = serial; paired = 0;
	{
		const u16 *clut = vram[page >> 22 & 511] + (page >> 16 & 63) * 16; u32 n = page & 0x80 ? 256 : 16, i;
		palette_said = light_row(palette, clut, n, look & 0x1ffff);
		if (look >> 17 & 3) for (i = 0; i < n; i++) if (palette[i] && clut[i] >> 15 == (look >> 18 & 1)) { palette[i] = 0; palette_said |= 1; }	/* only those that mix, or that do not */
	}
	return palette_said;
}
/* Is this colour in it?  A colour of 4 bits, or 8 */
static u32 any_of(const u16 *from, u32 n, u32 h, u32 bytes, u32 colour) {
	u32 ones = bytes ? 0x0101 : 0x1111, tops = ones << (bytes ? 7 : 3), i, x;
	colour *= ones;
	for (; h; h--, from += 1024) for (i = 0; i < n; i++) { x = from[i] ^ colour; if (x - ones & ~x & tops) return 1; }
	return 0;
}
static u32 any_hole(const u32 *p, u32 n, u32 h) {		/* one in what has been unpacked, 2 N wide */
	u32 i, x;
	for (; h; h--, p += 128) for (i = 0; i < n; i++) { x = p[i]; if (x - 0x10001 & ~x & 0x80008000) return 1; }
	return 0;
}
/* One texel for 2, 4 or 8 in each direction: from their middle, or just before it */
static u32 unpack_less(struct Texture *t, u16 *to, u32 px, u32 py, u32 w, u32 h) {
	u32 depth = t->page >> 7 & 3, s = t->less, u = ((u32)t->u0 << s) + (1u << s >> 1), v = ((u32)t->v0 << s) + (1u << s >> 1), said, x, y;
	if (depth < 2) said = colours(t->page, t->look); else said = 0;
	for (y = 0; y < h; y++, v += 1u << s, to += 256) {
		const u16 *from = vram[py + (v & 255) & 511] + px;
		if (depth == 0) { from += u >> 2; if (s == 1) for (x = 0; x < w; x += 2) { u32 q = *from++; to[x] = palette[q >> 4 & 15]; to[x + 1] = palette[q >> 12]; } else for (x = 0; x < w; x++, from += 1u << s >> 2) to[x] = palette[*from >> 8 & 15]; }
		else if (depth == 1) { from += u >> 1; if (s == 1) for (x = 0; x < w; x++) to[x] = palette[*from++ >> 8]; else for (x = 0; x < w; x++, from += 1u << s >> 1) to[x] = palette[*from & 255]; }
		else { from += u; for (x = 0; x < w; x++, from += 1u << s) to[x] = *from; said |= light_row(to, to, w, t->look); }
	}
	t->holes = (u8)((said & 1) && any_hole((const u32*)(to - 256 * h), w >> 1, h));
	return said;
}
/* Texture windows: 1/8 of the bits of U and V that are given, and of what they are.  PAGE's bits 11 to 15 say which */
static void through(u32 page, u32 *u, u32 *v) {
	u32 w = windows[page >> 11 & 31], mu = (w & 31) << 3, mv = (w >> 5 & 31) << 3;
	*u = (*u & ~mu) | ((w >> 10 & 31) << 3 & mu); *v = (*v & ~mv) | ((w >> 15 & 31) << 3 & mv);
}
static u32 unpack_window(struct Texture *t, u16 *to, u32 px, u32 py, u32 w, u32 h) {
	u32 depth = t->page >> 7 & 3, said = 0, win = windows[t->page >> 11 & 31], mu = (win & 31) << 3, mv = (win >> 5 & 31) << 3, x, y;
	u32 wide = 256 - mu, high = 256 - mv, cw = w < wide ? w : wide, ch = h < high ? h : high, m, n;
	if (depth < 2) said = colours(t->page, t->look);
	if ((wide & (wide - 1)) | (high & (high - 1))) for (y = 0; y < h; y++) {	/* no rectangle that repeats */
		for (x = 0; x < w; x++) {
			u32 u = t->u0 + x, v = t->v0 + y; const u16 *from; through(t->page, &u, &v); from = vram[py + v & 511] + px;
			to[y * 256 + x] = depth == 0 ? palette[from[u >> 2] >> 4 * (u & 3) & 15] : depth == 1 ? palette[from[u >> 1] >> 8 * (u & 1) & 255] : from[u];
		}
		if (depth > 1) said |= light_row(to + y * 256, to + y * 256, w, t->look);
	} else {						/* that once, in up to four parts, then copies of it */
		for (y = 0; y < ch; y += n) for (x = 0, n = 1; x < cw; x += m) {
			u32 u = t->u0 + x, v = t->v0 + y, i; const u16 *from; u16 *at = to + y * 256 + x;
			n = high - (v & (high - 1)); if (n > ch - y) n = ch - y;
			m = wide - (u & (wide - 1)); if (m > cw - x) m = cw - x;
			through(t->page, &u, &v); from = vram[py + v & 511] + px + (depth < 2 ? u >> 2 - depth : u);
			if (depth == 0) unpack_4_few(at, from, palette, m >> 2, n);
			else if (depth == 1) unpack_8(at, from, palette, m >> 1, n);
			else for (i = 0; i < n; i++, at += 256, from += 1024) said |= light_row(at, from, m, t->look);
		}
		for (y = 0; y < ch && w > wide; y++) { u32 *a = (u32*)(to + y * 256 + wide); const u32 *b = (const u32*)(to + y * 256); for (x = wide; x < w; x += 4) *a++ = *b++, *a++ = *b++; }
		for (; y < h; y++) if (y >= high) { u32 *a = (u32*)(to + y * 256); const u32 *b = a - high * 128; for (x = 0; x < w; x += 4) *a++ = *b++, *a++ = *b++; }
	}
	t->holes = (u8)((said & 1) && any_hole((const u32*)to, w >> 1, h));
	return said;
}
/* Light between that of four corners, each piece of 8 x 8 texels in one: its colours are made for each light once */
static u16 lit[16][256]; static u32 lit_page = ~0u, lit_look[16], lit_made;
static const u16 *lit_colours(u32 page, u32 look) {
	u32 k = (look ^ look >> 5 ^ look >> 10) & 15;
	if (lit_look[k] != look) { lit_look[k] = look; light_row(lit[k], vram[page >> 22 & 511] + (page >> 16 & 63) * 16, page & 0x80 ? 256 : 16, look); }
	return lit[k];
}
static u32 unpack_soft(const struct Texture *t, u16 *to, const u16 *from, u32 w, u32 h) {
	u32 depth = t->page >> 7 & 3, corner[4], x, y, k, i, said = 0, down = 65536 / h, along = 65536 / w;
	corner[0] = t->look & 0x7fff; corner[1] = t->look >> 15 & 0x7fff; corner[2] = t->soft[0]; corner[3] = t->soft[1];
	if (depth < 2 && (lit_page != (t->page & 0x7fff0080) || changed_colours(t->page) > lit_made)) { lit_page = t->page & 0x7fff0080; lit_made = serial; for (k = 0; k < 16; k++) lit_look[k] = ~0u; }
	for (y = 0; y < h; y += 8, to += 2048, from += 8 * 1024) {
		u32 high = h - y < 8 ? h - y : 8; s32 v[3], d[3], part = (s32)((2 * y + high) * down >> 9);	/* 1/256 */
		for (k = 0; k < 3; k++) {
			s32 a = corner[0] >> 5 * k & 31, b = corner[1] >> 5 * k & 31, l = a * 256 + ((s32)(corner[2] >> 5 * k & 31) - a) * part, r = b * 256 + ((s32)(corner[3] >> 5 * k & 31) - b) * part;
			d[k] = (s32)((r - l) * (s32)along) >> 13; v[k] = l + (d[k] >> 1) + 128;
		}
		for (x = 0; x < w; x += 8) {
			u32 wide = w - x < 8 ? w - x : 8, look = (u32)(v[0] >> 8) | (u32)(v[1] >> 8) << 5 | (u32)(v[2] >> 8) << 10;
			if (depth == 0) unpack_4_few(to + x, from + (x >> 2), lit_colours(t->page, look), wide >> 2, high);
			else if (depth == 1) unpack_8(to + x, from + (x >> 1), lit_colours(t->page, look), wide >> 1, high);
			else for (i = 0; i < high; i++) said |= light_row(to + i * 256 + x, from + i * 1024 + x, wide, look);
			v[0] += d[0]; v[1] += d[1]; v[2] += d[2];
		}
	}
	return said;
}
static void unpack(struct Texture *t) {				/* W is a multiple of 4, and U0, too */
	u32 depth = t->page >> 7 & 3, px = (t->page & 15) * 64, py = (t->page >> 4 & 1) * 256, w = t->u1 - t->u0 + 1, h = t->v1 - t->v0 + 1, i, said, holes = 0;
	const u16 *from; u16 *to = (u16*)texture_at[t->number] + t->v0 * 256 + t->u0;
	COUNT(4, w * h); TRACE("unpacked", t->u0 | (u32)t->v0 << 8, t->u1 | (u32)t->v1 << 8, t->page, t->look);
	save_pages(px, py, 256 >> (depth < 2 ? 2 - depth : 0), 256, 0);
	if (t->page >> 11 & 31 && t->page >> 31 == 0) { t->mixes = (u8)(unpack_window(t, to, px, py, w, h) & 2); return; }
	if (t->less) { t->mixes = (u8)(unpack_less(t, to, px, py, w, h) & 2); return; }
	from = vram[py + t->v0 & 511] + px + (depth < 2 ? t->u0 >> 2 - depth : t->u0);
	if (depth < 2) {
		u32 n = depth ? 256 : 16, words = w >> 2 - depth;
		said = colours(t->page, t->look >> 31 ? LIGHT_PLAIN : t->look);
		if (t->look >> 31) unpack_soft(t, to, from, w, h);
		else if (depth) unpack_8(to, from, palette, words, h);
		else if (paired || w * h >= 500) { if (!paired) { make_pairs(pair, palette); paired = 1; } unpack_4(to, from, pair, words, h); }
		else unpack_4_few(to, from, palette, words, h);
		if (said & 1) {
			u32 empty = 0, at = 0;
			for (i = 0; i < n; i++) if (!palette[i]) empty++, at = i;
			holes = empty > (depth ? 1 : 2) ? any_hole((const u32*)to, w >> 1, h) : 0;
			if (empty <= (depth ? 1 : 2)) for (i = 0; i <= at && !holes; i++) if (!palette[i]) holes = any_of(from, words, h, depth, i);
		}
	} else {
		if (t->look >> 31) said = unpack_soft(t, to, from, w, h);
		else for (said = 0; h; h--, to += 256, from += 1024) said |= t->look == LIGHT_PLAIN ? same_row(to, from, w) : light_row(to, from, w, t->look);
		holes = said & 1;
	}
	t->holes = (u8)holes; t->mixes = (u8)(said & 2);
}
/* A surface that mixes does so only where its texels say it.  If few say something else it is all of it or nothing (1 or 0),
 * what most of them say; else it is drawn twice (3): what mixes, then the rest */
static u32 mostly_mixes(struct Texture *t) {
	u32 depth = t->page >> 7 & 3, px = (t->page & 15) * 64, py = (t->page >> 4 & 1) * 256, x, y, n = 0, all = 0; const u16 *clut = vram[t->page >> 22 & 511] + (t->page >> 16 & 63) * 16;
	if (depth < 2) { for (x = depth ? 256 : 16; x; x--) if (clut[x - 1] && !(clut[x - 1] & 0x8000)) break; if (!x) return 1; }	/* all of them */
	for (y = (u32)t->v0 << t->less; y <= (u32)t->v1 << t->less; y += 1u << t->less) {
		for (x = (u32)t->u0 << t->less; x <= (u32)t->u1 << t->less; x += 1u << t->less) { u32 u = x, v = y & 255, c; const u16 *from; if (t->page >> 11 & 31) through(t->page, &u, &v); from = vram[py + v & 511] + px; c = depth == 0 ? clut[from[u >> 2] >> 4 * (u & 3) & 15] : depth == 1 ? clut[from[u >> 1] >> 8 * (u & 1) & 255] : from[u]; if (c) { all++; n += c >> 15; } }
	}
	if (depth < 2 && 16 * n > all && 16 * (all - n) > all) return 3;
	return 2 * n > all;
}
/* A chain has what begins in the same 32 x 32 texels */
static inline u32 chain(u32 page, u32 look, u32 u0, u32 v0) { look *= 37; return (page ^ page >> 13 ^ look ^ look >> 10 ^ (v0 & 0xe0) << 2 ^ (u0 & 0xe0) >> 1) & 1023; }
static void forget(struct Texture *t) {				/* takes it out of its chain */
	u32 k = chain(t->page, t->look, t->u0, t->v0); u16 *p = hash + k, n = (u16)(t - texture);
	while (*p && *p != n) p = &texture[*p].next;
	if (*p) *p = t->next;
	t->page = ~0u;
}
/* The store's rows are cut into shelves as high as what stands there, one after the other and round again.  Those in the
 * way of a new one go, unless the last two pictures have used something there: these are passed, but not many at a time */
struct Shelf { u16 row, high, x, first, next, unused; };
enum { SHELVES = STORE_ROWS / 8 + 2, HEIGHTS = 10 };
static struct Shelf shelves[SHELVES];
static u16 filling[HEIGHTS], free_shelf, free_texture;		/* 0 is none */
static u32 last_shelf, row_top, recent, shown;			/* the last one made or passed, and what is behind it */
static u16 *place;
static void store_start(void) {
	u32 i;
	for (i = 1; i < SHELVES; i++) shelves[i].next = (u16)(i + 1 < SHELVES ? i + 1 : 0);
	for (i = 1; i < TEXTURES; i++) texture[i].next = (u16)(i + 1 < TEXTURES ? i + 1 : 0);
	for (i = 0; i < HEIGHTS; i++) filling[i] = 0;
	for (i = 0; i < 1024; i++) hash[i] = 0;
	free_shelf = free_texture = 1; last_shelf = row_top = recent = shown = 0;
}
static void drop_shelf(void) {					/* the one behind the last one */
	u32 n = shelves[last_shelf].next, i, k; struct Shelf *s = shelves + n;
	TRACE("dropped", s->row, s->high, 0, 0);
	for (i = s->first; i; i = k) {
		struct Texture *t = texture + i;
		if (t->checked == (u16)picture_serial && quads) flush();	/* it is still to be drawn */
		if (t->page != ~0u) forget(t);
		k = t->more; t->next = free_texture; free_texture = (u16)i;
	}
	for (i = 0; i < HEIGHTS; i++) if (filling[i] == n) filling[i] = 0;
	if (n == last_shelf) last_shelf = 0; else shelves[last_shelf].next = s->next;
	s->next = free_shelf; free_shelf = (u16)n;
}
static u32 in_use(const struct Shelf *s) {
	u32 i, since = picture_serial - recent & 0xffff;
	for (i = s->first; i; i = texture[i].more) if ((picture_serial - texture[i].checked & 0xffff) <= since && texture[i].page != ~0u) return 1;
	return 0;
}
static u32 new_shelf(u32 h) {
	u32 top = row_top, passed = 0, n; struct Shelf *s;
	for (;;) {
		u32 end = STORE_ROWS;
		n = last_shelf ? shelves[last_shelf].next : 0; s = shelves + n;
		if (n && s->row >= top) end = s->row;
		if (top + h <= end && free_shelf) break;
		if (end == STORE_ROWS && top + h > end) top = 0;
		else if (passed < 12 && in_use(s)) { passed++; last_shelf = n; top = (u32)s->row + s->high; }
		else drop_shelf();
	}
	n = free_shelf; s = shelves + n; free_shelf = s->next;
	s->row = (u16)top; s->high = (u16)h; s->x = s->first = 0;
	if (last_shelf) { s->next = shelves[last_shelf].next; shelves[last_shelf].next = (u16)n; } else s->next = (u16)n;
	last_shelf = n; row_top = top + h;
	return n;
}
/* W texels in H rows: they begin at PLACE */
static struct Texture *room(u32 w, u32 h) {
	static const u8 heights[HEIGHTS - 1] = {16, 8, 16, 24, 32, 48, 64, 96, 128}; u32 c, n; struct Shelf *s; struct Texture *t;
	while (!free_texture) drop_shelf();
	if (h == 1) c = 0; else for (c = 1; c < HEIGHTS - 1 && heights[c] < h; c++);
	n = filling[c]; s = shelves + n;
	if (!n || (c ? s->x + w > 256 || s->high < h : s->x == 16)) { n = new_shelf(c < HEIGHTS - 1 ? heights[c] : h); filling[c] = (u16)n; s = shelves + n; }
	if (c) { place = store[s->row] + s->x; s->x = (u16)(s->x + w); } else { place = store[s->row + s->x]; s->x++; }	/* or rows of their own */
	n = free_texture; t = texture + n; free_texture = t->next;
	t->number = (u16)n; t->more = s->first; s->first = (u16)n; t->less = 0; t->checked = (u16)picture_serial;
	return t;
}
/* PAGE: bits 0 to 8 as in a draw mode, 16 to 30 the colours' place */
static u32 soft;						/* the lower corners' light, if LOOK's bit 31 is set */
static struct Texture *stored(u32 page, u32 look, u32 u0, u32 v0, u32 u1, u32 v1, u32 waits) {
	u32 n, c, r, depth = page >> 7 & 3, shift = depth == 0 ? 2 : depth == 1 ? 1 : 0, last = 0, end = u1 > u0 ? u1 - 1 : u1;	/* U1 itself is hardly seen when it is made smaller */
	struct Texture *t;
	for (n = hash[chain(page, look, u0, v0)]; n; n = t->next) {
		u32 less;
		t = texture + n;
		if (t->page != page || t->look != look || t->u0 > u0 || t->v0 > v0 || t->u1 < u1 || t->v1 < v1) continue;
		if (look >> 31 && (t->soft[0] != (u16)soft || t->soft[1] != soft >> 16 || t->u0 != (u0 & ~3u) || t->u1 != (u1 | 3) || t->v0 != v0 || t->v1 != v1)) continue;
		if (t->waits) { t->checked = (u16)picture_serial; if (!waits) { t->waits = 0; t->made = serial; unpack(t); } return t; }
		if (t->made == serial) { t->checked = (u16)picture_serial; return t; }	/* nothing has been loaded since: a list may go on across that */
		if (depth < 2) last = changed_colours(page);
		less = t->less; end = less ? (end << less) + (1u << less) - 1 : t->u1;	/* the mark below says it of all its columns */
		if (page >> 11 & 31) {				/* what the window shows, wherever it repeats */
			u32 u = 0, v = 0, x = 255, y = 255;
			through(page, &u, &v); through(page, &x, &y);
			for (c = (u >> shift) >> 6; c <= (x >> shift) >> 6; c++) for (r = v >> 4; r <= y >> 4; r++) { u32 s = changed_cell[(page & 15) + c & 15][(page & 16) + r]; if (s > last) last = s; }
			if (last <= t->made) { t->checked = (u16)picture_serial; t->made = serial; return t; }
			forget(t); break;
		}
		for (c = ((u32)t->u0 << less >> shift) >> 6; c <= (end >> shift) >> 6; c++) for (r = (u32)t->v0 << less >> 4; r <= ((u32)t->v1 << less) >> 4; r++) { u32 s = changed_cell[(page & 15) + c & 15][(page & 16) + (r & 15)]; if (s > last) last = s; }
		if (last <= t->made) { t->checked = (u16)picture_serial; t->made = serial; return t; }	/* without the mark its place may be given away while it waits to be drawn */
		forget(t); break;
	}
	return 0;
}
static struct Texture *store_it(u32 page, u32 look, u32 u0, u32 v0, u32 u1, u32 v1, u32 waits) {
	struct Texture *t; u16 *head;
	u0 &= ~3u; u1 |= 3;
	t = room(u1 - u0 + 1, v1 - v0 + 1);
	t->page = page; t->look = look; t->u0 = (u8)u0; t->v0 = (u8)v0; t->u1 = (u8)u1; t->v1 = (u8)v1; t->made = serial; t->less = (u8)(page >> 9 & 3); t->soft[0] = (u16)soft; t->soft[1] = (u16)(soft >> 16);
	texture_at[t->number] = place - (v0 * 256 + u0);
	head = hash + chain(page, look, u0, v0); t->next = *head; *head = t->number;
	if (!(t->waits = (u8)waits)) unpack(t);
	return t;
}
/* 256 texels of one colour */
static struct Texture *plain(u32 screen) {
	u32 k = (0x80000000u | screen), h = chain(k, 0, 0, 0), n, i; struct Texture *t; u16 *p;
	for (n = hash[h]; n; n = t->next) { t = texture + n; if (t->page == k && !t->look) { t->checked = (u16)picture_serial; return t; } }
	t = room(256, 1);
	t->page = k; t->look = 0; t->u0 = t->v0 = t->v1 = 0; t->u1 = 255; t->holes = t->mixes = t->waits = 0;
	texture_at[t->number] = p = place;
	for (i = 0; i < 128; i++) ((u32*)p)[i] = screen << 16 | screen;
	t->next = hash[h]; hash[h] = t->number;
	return t;
}
/* 16 x 16 texels between four colours, which count with 5 bits */
#define FEW(c) (((c) >> 3 & 31) << 10 | ((c) >> 11 & 31) << 5 | ((c) >> 19 & 31))
static u32 between(const u32 *c, u32 corners) {
	struct Texture *t; u16 *p; u32 x, y, k, n; s32 l[3], r[3], dl[3], dr[3];
	u32 page = 0xc0000000u | FEW(c[0]) << 15 | FEW(c[1]), look = FEW(c[2]) << 15 | (corners == 4 ? FEW(c[3]) : 0) | corners << 30;
	k = chain(page, look, 0, 0);
	for (n = hash[k]; n; n = t->next) { t = texture + n; if (t->page == page && t->look == look) { t->checked = (u16)picture_serial; return n; } }
	t = room(16, 16); p = place;
	t->page = page; t->look = look; t->u0 = t->v0 = 0; t->u1 = t->v1 = 15; t->holes = t->mixes = t->waits = 0; texture_at[t->number] = p;
	t->next = hash[k]; hash[k] = t->number;
	for (k = 0; k < 3; k++) {
		s32 a = c[0] >> 8 * k & 255, b = c[1] >> 8 * k & 255, d = c[2] >> 8 * k & 255, e = corners == 4 ? c[3] >> 8 * k & 255 : b + d - a;
		l[k] = a << 8; dl[k] = (d - a) * 256 / 15; r[k] = b << 8; dr[k] = (e - b) * 256 / 15;
	}
	for (y = 0; y < 16; y++, p += 256) {
		s32 v[3], dv[3];
		for (k = 0; k < 3; k++) { v[k] = l[k] + 128; dv[k] = (r[k] - l[k]) / 15; l[k] += dl[k]; r[k] += dr[k]; }
		for (x = 0; x < 16; x++) {
			s32 a[3];
			for (k = 0; k < 3; k++) { a[k] = v[k] >> 8; if (a[k] < 0) a[k] = 0; if (a[k] > 255) a[k] = 255; v[k] += dv[k]; }
			p[x] = (u16)((a[0] >> 3) << 11 | (a[1] >> 2) << 5 | a[2] >> 3);
		}
	}
	return t->number;
}

/* ---- Where it is drawn ------------------------------------------------------------------------- */
static const u16 widths[8] = {256, 368, 320, 368, 512, 368, 640, 368};
static u32 display_w(void) {				/* programs keep things beside what is seen */
	static const u8 clocks[8] = {10, 7, 8, 7, 5, 7, 4, 7}; u32 k = (mode & 3) << 1 | (mode >> 6 & 1), w = widths[k], seen = column_last > column_first ? ((column_last - column_first) / clocks[k] + 2) & ~3u : w;
	return seen < w && seen >= w / 2 ? seen : w;
}
static u32 display_h(void) { u32 h = line_last - line_first; return h > PAGE_H ? PAGE_H : h < 16 ? 240 : h; }
/* Pictures with three bytes a pixel (1) are only loaded and looked at: their pages show what the memory has, and nothing is
 * drawn on them.  Of 480 lines (2) a page has every second one, and what is drawn is put there half as high */
static u32 still_mode(void) { return (mode >> 4 & 1) | ((mode & 0x24) == 0x24) << 1; }
/* The page for a part of the video memory: the one that has it, or the one that was used least recently */
static s32 page_at(s32 x, s32 y, u32 within) {
	u32 w = display_w(), h = display_h(), i, best = 0, still = within ? still_mode() & 2 : still_mode(), high = h; struct Page *p;
	if (still & 1) w = w * 3 / 2; if (still & 2) h *= 2;
	for (i = 0; i < PAGES; i++) {
		p = pages + i;
		if (!p->w || (within ? x < p->x || x >= p->x + (s32)p->w || y < p->y || y >= p->y + (s32)p->h : x != p->x || y != p->y)) continue;
		if (p->w == w && p->h == h && p->still == still) { p->last = ++pages_used; return (s32)i; }
		x = p->x; y = p->y; best = i; goto take;		/* the display has changed its size */
	}
	for (i = 0; i < PAGES; i++) if ((s32)i != on && (s32)i != aimed && ((s32)best == on || (s32)best == aimed || pages[i].last < pages[best].last)) best = i;
take:	p = pages + best;
	if (p->w) save_pages((u32)p->x, (u32)p->y, 1, 1, 0);
	save_pages((u32)x, (u32)y, w, h, 0);			/* another one may have a part of it: 640x480 become two of 320x240 */
	p->x = x; p->y = y; p->w = w; p->h = h; p->still = still; p->top = (PAGE_H - high) / 2; p->newer = 0; p->fresh = 1; p->left_out = 0; p->last = ++pages_used;
	return (s32)best;
}
/* The program is about to draw where the picture was that is still shown, as those after it were left out: the page gets
 * other memory, whose FRESH is 2 until it is known whether the old picture is needed */
static s32 apart(s32 i) {
	s32 k, best = -1;
	pages[i].left_out = 0;
	if (i != on || !behind || (pages[i].x == (s32)display_x && pages[i].y == (s32)display_y)) return i;
	for (k = 0; k < PAGES; k++) if (k != on && k != aimed && (best < 0 || pages[k].last < pages[best].last)) best = k;
	if (pages[best].w) save_pages((u32)pages[best].x, (u32)pages[best].y, 1, 1, 0);
	pages[best] = pages[i]; if (!pages[best].fresh) pages[best].fresh = 2;
	pages[i].w = pages[i].last = pages[i].newer = 0;
	return best;
}
#define TWO (target->still >> 1)				/* 480 lines */
static s32 row(s32 y) { return (y + (s32)TWO >> TWO) + (s32)target->top; }	/* the first one of the page that is not above line Y of the target */
SHARED struct Quad *surface(void);
static s32 column(s32 x) {
	if (x >= -1024 && x < 1024) return across[x & 2047];
	if (x < -2047) x = -2047; if (x > 2047) x = 2047;
	return across_w == PAGE_W ? 16 * x + (x < 2047 ? 15 : 0) : (s32)((u32)(x + 2048) * 4096 / across_w) - (s32)(2048 * 4096 / across_w) + 7;
}
/* The list goes backwards to the DSP, so that what is said about the edges follows the surfaces that it is for */
static void say_clip(void) {
	struct Quad *q = quad + quads++;
	q->code = 0x4000; q->texture = 0; q->at[0] = clip.x0; q->at[1] = clip.y0; q->at[2] = clip.x1; q->at[3] = clip.y1;
}
static void aim_at(s32 t) {
	u32 i, w;
	if (t != aimed) { flush(); aimed = t; target = pages + t; clip.x0 = -1; }
	w = target->w;
	if (across_w != w) {
		across_w = w;
		skew = w == PAGE_W ? 0 : (32768 / w - 8) << 3;	/* in the middle of what keeps the first and the last column of a sprite inside it: 88 to 134 at a width of 320, 74 to 88 at 368, 36 to 82 at 640 */
		for (i = 0; i < 2048; i++) { s32 c = (s32)(i ^ 1024) - 1024; c = w == PAGE_W ? 16 * c + 15 : (s32)((u32)(c + 1024) * 4096 / w) - (s32)(1024 * 4096 / w) + 7; across[i] = (s16)c; }
	}
}
static void set_clip(s32 x0, s32 y0, s32 x1, s32 y1) {
	if (x0 == clip.x0 && y0 == clip.y0 && x1 == clip.x1 && y1 == clip.y1) return;
	if (bigs) settle();
	if (quads) { if (quads >= QUADS) flush(); else say_clip(); }
	clip.x0 = (s16)x0; clip.y0 = (s16)y0; clip.x1 = (s16)x1; clip.y1 = (s16)y1;
	clipped = x0 > 0 || y0 > 0 || x1 < PAGE_W || y1 < PAGE_H;
}
SHARED void aim(void) {
	s32 x0, y0, x1, y1;
	loose = 0; aim_at(apart(page_at((s32)clip_x0, (s32)clip_y0, 1)));
	x0 = column((s32)clip_x0 - target->x) >> 4; x1 = column((s32)clip_x1 + 1 - target->x) >> 4;
	y0 = row((s32)clip_y0 - target->y); y1 = row((s32)clip_y1 + 1 - target->y);
	if (x1 > PAGE_W) x1 = PAGE_W; if (y1 > row((s32)target->h)) y1 = row((s32)target->h);
	set_clip(x0, y0, x1, y1);
}
static void load_still(struct Page *t) {
	u16 *p = page_memory((u32)(t - pages)); u32 deep = t->still & 1, two = t->still >> 1, w = deep ? t->w * 2 / 3 : t->w, h = t->h >> two, x, y, k, a, b;
	for (y = 0; y < PAGE_H; y++) {
		const u16 *from = vram[t->y + ((y - t->top) << two) & 511] + t->x;
		if (y < t->top || y >= t->top + h) for (x = 0; x < PAGE_W / 2; x++, p += 2) *(u32*)p = 0;
		else for (x = 0; x < PAGE_W; x++) {
			k = (2 * x + 1) * w / (2 * PAGE_W);
			if (!deep) { a = from[k]; *p++ = (u16)((a & 31) << 11 | (a & 0x3e0) << 1 | (a >> 10 & 31)); continue; }
			k *= 3; a = from[k >> 1]; b = from[(k >> 1) + 1]; if (k & 1) { a = a >> 8 | (b & 255) << 8; b >>= 8; }
			*p++ = (u16)((a & 0xf8) << 8 | (a >> 10 & 63) << 5 | (b >> 3 & 31));
		}
	}
	t->fresh = 0; t->part = 0;
}
/* A page's part of the video memory onto it: all of it */
static void load_page(struct Page *t) {
	u16 *p = page_memory((u32)(t - pages)); u32 x, y; static u16 from[PAGE_W]; static u32 from_w;
	TRACE("page loaded", (u32)t->x, (u32)t->y, (u32)(t - pages), 0);
	if (t->fresh == 2) { const u32 *q = (const u32*)page_memory((u32)on); u32 *o = (u32*)p; for (x = PAGE_W * PAGE_H / 16; x; x--, o += 8, q += 8) { o[0] = q[0]; o[1] = q[1]; o[2] = q[2]; o[3] = q[3]; o[4] = q[4]; o[5] = q[5]; o[6] = q[6]; o[7] = q[7]; } t->fresh = 0; return; }
	if (t->still & 1) { load_still(t); return; }
	if (from_w != t->w) { from_w = t->w; for (x = 0; x < PAGE_W; x++) from[x] = (u16)((2 * x + 1) * t->w / (2 * PAGE_W) * 2); }
	for (y = 0; y < PAGE_H; y++, p += PAGE_W) {
		if (y < t->top || y >= t->top + (t->h >> t->still / 2)) for (x = 0; x < PAGE_W / 2; x++) ((u32*)p)[x] = 0;
		else screen_row(p, vram[t->y + ((y - t->top) << t->still / 2) & 511] + t->x, from);
	}
	t->fresh = 0; t->part = 1; t->x0 = t->y0 = 999; t->x1 = t->y1 = -999;
}
/* And back, for programs that go on with a picture; not the rows from FROM to UNTIL, which will be written next */
static void save_page(struct Page *t, s32 from, s32 until) {
	const u16 *page = page_memory((u32)(t - pages)); s32 x, y, x0 = 0, y0 = 0, x1 = (s32)t->w, y1 = (s32)t->h, two = (s32)t->still >> 1; static u16 to[1024];
	TRACE("page saved", (u32)t->x, (u32)t->y, (u32)(t - pages), 0);
	if (t->part) {						/* going there and back is not exact, and programs load things beside it */
		if (t->x0 > 0) x0 = t->x0 * (s32)t->w / PAGE_W; if (t->x1 < PAGE_W) x1 = (t->x1 * (s32)t->w + PAGE_W - 1) / PAGE_W;
		if (t->y0 - (s32)t->top > 0) y0 = t->y0 - (s32)t->top << two; if (t->y1 - (s32)t->top << two < y1) y1 = t->y1 - (s32)t->top << two;
		t->x0 = t->y0 = 999; t->x1 = t->y1 = -999;
	}
	t->newer = 0; if (x0 >= x1 || y0 >= y1) return;
	for (x = x0; x < x1; x++) to[x] = (u16)((2 * x + 1) * PAGE_W / (2 * t->w));
	for (y = y0; y < y1; y++) {
		if (y >= from && y < until) { y = until - 1; continue; }
		u16 *q = vram[t->y + y & 511] + t->x; const u16 *f = page + ((y >> two) + t->top) * PAGE_W;
		for (x = x0; x < x1; x++) { u32 c = f[to[x]]; q[x] = (u16)(c >> 11 | (c >> 1 & 0x3e0) | (c & 31) << 10); }
	}
	touch((u32)(t->x + x0), (u32)(t->y + y0), (u32)(x1 - x0), (u32)(y1 - y0));
}
static void nothing_left(void) { bigs = covered = quads = rows = 0; }	/* of what is in the list */
static int over(u32 x, u32 y, u32 w, u32 h, const struct Page *t) { return t->w && (s32)x < t->x + (s32)t->w && (s32)(x + w) > t->x && (s32)y < t->y + (s32)t->h && (s32)(y + h) > t->y; }
/* Programs look at single pixels, Kula at sixteen a step for the colour of its ball: those without the rest of the page.  Returns 0 where that does not do */
static u32 peek(struct Page *t, u32 x, u32 y, u32 w, u32 h) {
	struct Page *s = t; const u16 *page; u32 i, k; s32 u, v, two;
	if ((s32)x < t->x || (s32)y < t->y || (s32)(x + w) > t->x + (s32)t->w || (s32)(y + h) > t->y + (s32)t->h) return 0;
	if (t->left_out && on >= 0 && t != pages + on && pages[on].h == t->h) { s = pages + on; if ((s->w && s->w != t->w) || s->still != t->still || s->fresh) return 0; }	/* W is 0 where its place has gone to another page */
	else if ((t->left_out && t != pages + on) || t->fresh == 2) return 0;
	else if (!t->newer) return 1;
	if (s == pages + aimed) flush();
	page = page_memory((u32)(s - pages)); two = (s32)s->still >> 1;
	for (i = 0; i < h; i++) for (k = 0; k < w; k++) {
		u = (2 * (s32)(x + k - t->x) + 1) * PAGE_W / (s32)(2 * t->w); v = ((s32)(y + i - t->y) >> two) + (s32)t->top;
		if (s->part && (u < s->x0 || u >= s->x1 || v < s->y0 || v >= s->y1)) continue;
		u32 c = page[v * PAGE_W + u]; vram[y + i & 511][x + k & 1023] = (u16)(c >> 11 | (c >> 1 & 0x3e0) | (c & 31) << 10);
	}
	return 1;
}
static u32 peeked(u32 x, u32 y, u32 w, u32 h) {
	struct Page *t;
	if (w * h > 64) return 0;
	for (t = pages; t < pages + PAGES; t++) if (over(x, y, w, h, t) && !peek(t, x, y, w, h)) return 0;
	return 1;
}
/* That part of the video memory is about to be read or, with OVER, written: it has to hold what was drawn there,
 * and in the second case it will be newer than the pages */
static void save_pages(u32 x, u32 y, u32 w, u32 h, u32 write) {
	struct Page *t;
	for (t = pages; t < pages + PAGES; t++) {
		if (!over(x, y, w, h, t)) continue;
		if (write && (s32)x <= t->x && (s32)(x + w) >= t->x + (s32)t->w && (s32)y <= t->y && (s32)(y + h) >= t->y + (s32)t->h) {
			if (t == pages + aimed) nothing_left();
		} else {
			if (t == pages + aimed) flush();
			if (t->left_out && on >= 0 && t != pages + on && pages[on].h == t->h) { t->fresh = 2; t->part = 0; t->newer = 1; }	/* a picture that was left out is the last one */
			if (t->fresh == 2) load_page(t);
			t->left_out = 0;
			if (t->newer) { u32 all = write && (s32)x <= t->x && (s32)(x + w) >= t->x + (s32)t->w; save_page(t, all ? (s32)y - t->y : 0, all ? (s32)(y + h) - t->y : 0); }
		}
		if (write) { t->fresh = 1; t->newer = t->left_out = 0; }
	}
}

static void drawn_part(u32 n) {
	const struct Quad *q; s16 x0 = target->x0, y0 = target->y0, x1 = target->x1, y1 = target->y1; u32 k;
	for (q = quad; n; n--, q++) {
		if (q->code & 0x4000) continue;
		for (k = 0; k < 8; k += 2) { s16 x = q->at[k] >> 4, y = q->at[k + 1] >> 4; if (x < x0) x0 = x; if (x + 1 > x1) x1 = x + 1; if (y < y0) y0 = y; if (y > y1) y1 = y; }
	}
	target->x0 = x0; target->y0 = y0; target->x1 = x1; target->y1 = y1;
	if (x0 <= 0 && x1 >= PAGE_W && y0 <= (s32)target->top && y1 >= row((s32)target->h)) target->part = 0;
}
#ifdef TEST
static u32 show_count[5];				/* how often the display was set, switched on or off; pictures not shown as it was off, or as they were left out; lists without an end */
#define SHOW_COUNT(n) (show_count[n]++)
#else
#define SHOW_COUNT(n) ((void)0)
#endif
/* A list that comes back to one of its own packets has no end.  The original's DMA goes round there until the program begins
 * a new one, and nothing else comes of it; Tekken 3 makes such lists when much flies about.  When a list fills ours for the
 * first time this looks for that, and it ends where it would begin anew */
static u32 list_from, list_known, list_flushes; u16 list_walked;
#define NEXT(at) (LW(0x80000000u | (at)) & 0x1ffffc)
static void mend(u32 from) {
	u32 slow = from &= 0x1ffffc, fast = from, n;
	do { for (n = 0; n < 2; n++) { if (LW(0x80000000u | fast) & 0x800000) return; fast = NEXT(fast); } slow = NEXT(slow); } while (slow != fast);
	for (slow = from; slow != fast; ) slow = NEXT(slow), fast = NEXT(fast);
	while (NEXT(fast) != slow) fast = NEXT(fast);
	TRACE("list without an end", from, slow, fast, 0);
	SHOW_COUNT(4);
	SW(0x80000000u | fast, LW(0x80000000u | fast) | 0xffffff);
}
void list_mend(void) { mend(list_from); }				/* lists.s, after very many packets */
static void flush(void) {
	u32 n; struct Quad last;
	if (bigs) settle();
	n = quads - unfinished;
	if (!n || (s32)n < 0) return;
	if (unfinished) last = quad[n];
	if (covered) {						/* the DSP must not get what has been taken out: while it passes many of these, its ring runs dry and old runs go out again */
		u32 i, k = 0;
		for (i = 0; i < n; i++) if (quad[i].code) { if (k != i) quad[k] = quad[i]; k++; }
		n = k; covered = 0;
		if (!n) { if (unfinished) quad[0] = last; quads = unfinished; rows = rows_before = 0; return; }
	}
	if (target->part) drawn_part(n);
	quads = n; if (clipped) say_clip();
	picture_draw(page_memory((u32)aimed), quad, quads); TEST_DRAW(quads);
#ifndef HOST
	sound_feed();
#endif

	if (list_from && !(++list_flushes & 31)) mend(list_from);	/* one that never fills ours */
	target->newer = 1; picture_serial = picture_serial + 1 & 0xffff;
	if (unfinished) quad[0] = last;
	quads = unfinished; rows = rows_before = 0;
}
SHARED struct Quad *surface(void) {
	if (target->fresh && !quads) load_page(target);
	unfinished = 0;
	if (quads >= QUADS || rows > ROWS) { if (list_from && !list_known) list_known = 1, mend(list_from); flush(); }
	unfinished = 1;
	return quad + quads++;
}

static void set_window(u32 w) {
	window = w; windowed = 0;
	if (!(w & 0x3ff)) return;
	for (windowed = 1; windowed < 32 && windows[windowed] && windows[windowed] != w; windowed++);
	if (windowed == 32) { u32 i; flush(); for (i = 2; i < 32; i++) windows[i] = 0; windowed = 1; store_start(); }	/* everything anew */
	windows[windowed] = w;
}

/* ---- Primitives -------------------------------------------------------------------------------- */
#define FIELD(v) ((s32)((v) << 21) >> 21)
static u32 level(u32 c) {					/* a colour as light: 1/8 per 16 */
	u32 r = (c & 0xff) + 8 >> 4, g = (c >> 8 & 0xff) + 8 >> 4, b = (c >> 16 & 0xff) + 8 >> 4;
	return r | g << 5 | b << 10;
}
#define SCREEN(c) (((c) & 0xf8) << 8 | ((c) >> 5 & 0x7e0) | ((c) >> 19 & 31))
/* How a surface that mixes does it: the kinds of show.s, and what its texels have to be for that */
static u32 mixing(void) { return draw_mode >> 5 & 3; }

static void settle(void) {					/* what is still in the list needs its texture, and we know its holes */
	u32 i, n = bigs;
	bigs = 0;
	for (i = 0; i < n; i++) {
		struct Texture *t = texture + big[i].texture; struct Quad *q = quad + big[i].quad;
		if (!q->code) continue;				/* covered */
		if (t->waits) { t->waits = 0; t->made = serial; unpack(t); }
		if (t->holes) q->code |= 0x800;
	}
}
/* The last surface shows a texture that may wait: the same one before it is covered */
static void cover(struct Texture *t, u32 high) {
	const u32 *new = (const u32*)(quad + quads - 1); u32 i, k;
	for (i = 0; i < bigs; i++) {
		u32 *old = (u32*)(quad + big[i].quad);
		if (big[i].page != t->page) continue;
		for (k = 0; k < 7; k++) if (k != 4 && old[k] != new[k]) break;	/* the fifth is the code and the texture */
		if (k < 7 || !quad[big[i].quad].code) continue;
		quad[big[i].quad].code = 0; rows -= big[i].high; covered = 1;
		break;
	}
	if (i == bigs) { if (bigs == 16) settle(); i = bigs++; }
	big[i].page = t->page; big[i].quad = (u16)(quads - 1); big[i].texture = t->number; big[i].high = (u16)high;
}
static u32 may_wait(u32 page) {					/* nothing that is drawn lies there */
	u32 i, depth = page >> 7 & 3;
	for (i = 0; i < PAGES; i++) if (over((page & 15) * 64, (page & 16) * 16, 256 >> (depth < 2 ? 2 - depth : 0), 256, pages + i)) return 0;
	return 1;
}
static void finish_plain(struct Quad *q, u32 c, u32 mixes) {	/* one colour */
	u32 k;
	q->uv[0] = q->uv[1] = q->uv[2] = q->uv[3] = 0;
	if (mixes) {
		u32 s = SCREEN(c), m = mixing(), kind;
		if (m == 0) { s = s >> 1 & 0x7bef; kind = 4; } else if (m == 3) { s = s >> 2 & 0x39e7; kind = 2; } else kind = m == 1 ? 2 : 3;
		if (m && !s) { quads--; return; }
		q->code |= (u16)(0x800 | kind); k = plain(s)->number; quad[quads - 1].texture = (u16)k;
	} else { k = 0x8000 | plain(SCREEN(c))->number; quad[quads - 1].texture = (u16)k; }
}
/* A surface so small that it shows one of 2, 4 or 8 texels at most: this many are left out along each of its edges */
static u32 smaller(const struct Quad *q, u32 corners) {
	static const u8 round[2][5] = {{0, 1, 2, 0}, {0, 1, 3, 2, 0}}; const u8 *r = round[corners == 4]; u32 less = 3, i;
	for (i = 0; i < corners && less; i++) {
		u32 a = r[i], b = r[i + 1]; s32 x = q->at[2 * a] - q->at[2 * b], y = q->at[2 * a + 1] - q->at[2 * b + 1], u = (q->uv[a] >> 8) - (q->uv[b] >> 8), v = (q->uv[a] & 255) - (q->uv[b] & 255);
		if (x < 0) x = -x; if (y < 0) y = -y; if (u < 0) u = -u; if (v < 0) v = -v;
		if (y > x) x = y; if (v > u) u = v;
		while (less && u << 4 < x << less) less--;
	}
	return less;
}
/* CORNERS: 3 or 4, and bit 8 if it is known that nothing of this texture is there */
SHARED void finish_textured(struct Quad *q, u32 page, u32 light, u32 mixes, u32 corners) {
	u32 u0 = 255, v0 = 255, u1 = 0, v1 = 0, k, look = light, waits, absent = corners >> 8; struct Texture *t; static const u8 kinds[4] = {1, 2, 3, 2};
	corners &= 7;
	for (k = 0; k < corners; k++) { u32 u = q->uv[k] >> 8, v = q->uv[k] & 255; if (u < u0) u0 = u; if (u > u1) u1 = u; if (v < v0) v0 = v; if (v > v1) v1 = v; }
	if (mixes) { u32 m = page >> 5 & 3; if (m == 0) look |= 0x8000; else if (m == 3) look |= 0x10000; }
	page &= page & 0x100 ? 0x19f : 0x7fff019f; page |= windowed << 11;
	waits = !mixes && (u1 - u0) * (v1 - v0) >= 2000 && may_wait(page);
	t = absent ? 0 : stored(page, look, u0, v0, u1, v1, waits);
	if (!t) {
		if (!windowed && (u1 - u0) * (v1 - v0) >= 64 && (k = smaller(q, corners)) != 0) {
			page |= k << 9; u0 >>= k; v0 >>= k; u1 >>= k; v1 >>= k; waits = 0;
			q->uv[0] = q->uv[0] >> k & (0xff00 | 0xff >> k); q->uv[1] = q->uv[1] >> k & (0xff00 | 0xff >> k); q->uv[2] = q->uv[2] >> k & (0xff00 | 0xff >> k); q->uv[3] = q->uv[3] >> k & (0xff00 | 0xff >> k);
			t = stored(page, look, u0, v0, u1, v1, 0);
		}
		if (!t) t = store_it(page, look, u0, v0, u1, v1, waits);
	}
	if (waits) { quad[quads - 1].texture = t->number; cover(t, rows - rows_before); return; }
	if (mixes && t->mixes == 2) t->mixes = (u8)mostly_mixes(t);
	if (mixes && t->mixes == 3) {
		struct Quad again; u32 high = rows - rows_before;
		if (!(t = stored(page, look | 0x20000, u0, v0, u1, v1, 0))) t = store_it(page, look | 0x20000, u0, v0, u1, v1, 0);
		q = quad + quads - 1; again = *q; q->texture = t->number; q->code |= (u16)(0x800 | kinds[draw_mode >> 5 & 3]); unfinished = 0;
		if (!(t = stored(page, light | 0x40000, u0, v0, u1, v1, 0))) t = store_it(page, light | 0x40000, u0, v0, u1, v1, 0);
		q = surface(); *q = again; q->texture = t->number; q->code |= 0x800; rows_before = rows; rows += high;
		return;
	}
	if (mixes && !t->mixes) { mixes = 0; if (look >> 15 && !(t = stored(page, light, u0, v0, u1, v1, 0))) t = store_it(page, light, u0, v0, u1, v1, 0); }
	q = quad + quads - 1;					/* making room may have drawn what was there */
	q->texture = t->number;
	if (mixes) q->code |= (u16)(0x800 | kinds[draw_mode >> 5 & 3]);
	else if (t->holes) q->code |= 0x800;
}
static u32 mean(const u32 *c, u32 n) {
	if (n == 3) { u32 a = (c[0] & 0xff) + (c[1] & 0xff) + (c[2] & 0xff), b = (c[0] >> 8 & 0xff) + (c[1] >> 8 & 0xff) + (c[2] >> 8 & 0xff), d = (c[0] >> 16 & 0xff) + (c[1] >> 16 & 0xff) + (c[2] >> 16 & 0xff); return a * 85 >> 8 | (b * 85 >> 8) << 8 | (d * 85 >> 8) << 16; }
	return ((c[0] & 0xfcfcfc) >> 2) + ((c[1] & 0xfcfcfc) >> 2) + ((c[2] & 0xfcfcfc) >> 2) + ((c[3] & 0xfcfcfc) >> 2);
}
/* A textured surface whose light changes: 1 if that is done, else it gets the mean.  W: its command */
enum { SOFT_AREA = 600 };					/* pixels of the rectangle around it; lists.s asks, too */
#define DIFFER(c, a, b, d) ((((c) ^ (a)) | ((c) ^ (b)) | ((c) ^ (d))) & 0xe0e0e0)
SHARED u32 soft_textured(struct Quad *q, const u32 *w) {
	u32 n = w[0] >> 27 & 1 ? 4 : 3, page = (w[2] & 0x7fff0000) | (draw_mode & 0x1ff), u0 = 255, v0 = 255, u1 = 0, v1 = 0, k, seen = 0, light[4], look; struct Texture *t;
	if (windowed) return 0;
	for (k = 0; k < n; k++) { u32 c = w[3 * k + 2], u = c & 255, v = c >> 8 & 255; q->uv[k] = (u16)(u << 8 | v); if (u < u0) u0 = u; if (u > u1) u1 = u; if (v < v0) v0 = v; if (v > v1) v1 = v; }
	if (n == 3) q->uv[3] = q->uv[2];
	if (u0 == u1 || v0 == v1 || (u1 - u0 < 8 && v1 - v0 < 8)) return 0;
	for (k = 0; k < n; k++) {				/* each corner at one of the rectangle's */
		u32 u = q->uv[k] >> 8, v = q->uv[k] & 255, at = (u == u1) | (v == v1) << 1;
		if ((u != u0 && u != u1) || (v != v0 && v != v1)) return 0;
		light[at] = level(w[3 * k]); seen |= 1u << at;
	}
	if (seen != 15) {
		u32 at = 0, i;
		while (seen >> at & 1) at++;
		if ((seen | 1u << at) != 15) return 0;
		for (light[at] = 0, i = 0; i < 15; i += 5) { s32 l = (s32)(light[at ^ 1] >> i & 31) + (s32)(light[at ^ 2] >> i & 31) - (s32)(light[at ^ 3] >> i & 31); light[at] |= (u32)(l < 0 ? 0 : l > 31 ? 31 : l) << i; }
	}
	if (light[0] == light[1] && light[0] == light[2] && light[0] == light[3]) return 0;
	if (smaller(q, n)) return 0;
	page &= page & 0x100 ? 0x19f : 0x7fff019f; look = 0x80000000u | light[0] | light[1] << 15; soft = light[2] | light[3] << 16;
	t = stored(page, look, u0, v0, u1, v1, 0);
	if (!t) t = store_it(page, look, u0, v0, u1, v1, 0);
	q = quad + quads - 1; q->texture = t->number;
	if (t->holes) q->code |= 0x800;
	return 1;
}
SHARED void polygon_plain(struct Quad *q, const u32 *w, u32 area) {	/* without a texture; its corners are done */
	u32 c = *w, n = c >> 27 & 1 ? 4 : 3, k, colour[4];
	colour[0] = c;
	if (c >> 28 & 1) {
		for (k = 1; k < n; k++) colour[k] = w[2 * k];
		if (area >= (c >> 25 & 1 ? 64 : 400) && (((c ^ colour[1]) | (c ^ colour[2])) & 0xe0e0e0)) {
			if (c >> 25 & 1) {			/* glows: from bright to nothing */
				static const u8 kinds[4] = {4, 2, 3, 2}; u32 m = mixing();
				q->code |= (u16)(0x800 | kinds[m]);
				for (k = 0; k < n; k++) colour[k] = m == 0 ? colour[k] >> 1 & 0x7f7f7f : m == 3 ? colour[k] >> 2 & 0x3f3f3f : colour[k];
			}
			k = between(colour, n); q = quad + quads - 1; q->texture = (u16)k; q->uv[0] = 0; q->uv[1] = 15 << 8; q->uv[2] = 15; q->uv[3] = n == 4 ? 15 << 8 | 15 : 15;
			for (k = 0; k < 6; k++) {		/* of corners that are hardly apart all have the colour of one, first of one that both halves have: beside a thin surface there are no colours */
				static const u8 pair[6][2] = {{2, 0}, {2, 1}, {2, 3}, {1, 0}, {1, 3}, {0, 3}}; u32 a = pair[k][0], b = pair[k][1]; s32 x = q->at[2 * a] - q->at[2 * b], y = q->at[2 * a + 1] - q->at[2 * b + 1];
				if ((u32)(x + 32) <= 64 && (u32)(y + 32) <= 64) q->uv[b] = q->uv[a];
			}
			return;
		}
		c = mean(colour, n);
	}
	finish_plain(q, c, *w >> 25 & 1);
}
static u32 too_large(const s32 *x, const s32 *y) {
	s32 a = x[0], b = x[0], c = y[0], d = y[0], i;
	for (i = 1; i < 3; i++) { if (x[i] < a) a = x[i]; if (x[i] > b) b = x[i]; if (y[i] < c) c = y[i]; if (y[i] > d) d = y[i]; }
	return b - a > 1023 || d - c > 511;
}
/* falcon/lists.s does the same with what is usual */
SHARED void polygon(const u32 *w) {
	u32 c = *w, n = c >> 27 & 1 ? 4 : 3, gouraud = c >> 28 & 1, tex = c >> 26 & 1, k, colour[4], page = 0; struct Quad *q; const u32 *start = w;
	s32 top = 9999, bottom = -9999, left = 9999, right = -9999, xs[4], ys[4]; u32 whole = 1;
	if (loose) aim();
	if (tex) { const u32 *t = w + (gouraud ? 5 : 4); draw_mode = (draw_mode & ~0x9ffu) | (*t >> 16 & 0x1ff); }
	q = surface();
	for (k = 0; k < n; k++) {
		u32 p; s32 x, y;
		if (k == 0 || gouraud) colour[k] = *w++;
		p = *w++; x = FIELD(p) + offset_x - target->x; y = FIELD(p >> 16) + offset_y - target->y;
		if (x < left) left = x; if (x > right) right = x; if (y < top) top = y; if (y > bottom) bottom = y;
		xs[k] = x; ys[k] = y; q->at[2 * k] = (s16)column(x); q->at[2 * k + 1] = (s16)(row(y) << 4);
		if (tex) { u32 t = *w++; if (k == 0) page = t & 0x7fff0000; q->uv[k] = (u16)(t << 8 | (t >> 8 & 255)); }
	}
	if (left >= (s32)target->w || right <= 0 || top >= (s32)target->h || bottom <= 0) { quads--; return; }
	if (right - left > 1023 || bottom - top > 511) {	/* the original leaves out triangles that are so large, one by one */
		u32 first = too_large(xs, ys), second = n < 4 || too_large(xs + 1, ys + 1);
		if (first && second) { quads--; return; }
		if (first) for (k = 0; k < 3; k++) { q->at[2 * k] = q->at[2 * k + 2]; q->at[2 * k + 1] = q->at[2 * k + 3]; q->uv[k] = q->uv[k + 1]; colour[k] = colour[k + 1]; }
		if (first || second) n = 3, whole = 0;
	}
	rows_before = rows; rows += (bottom > (s32)target->h ? (s32)target->h : bottom) - (top < 0 ? 0 : top);
	if (n == 3) { q->at[6] = q->at[4]; q->at[7] = q->at[5]; q->uv[3] = q->uv[2]; q->code = (u16)(0x1000 | skew); } else q->code = (u16)(0x3000 | skew);
	if (tex && (c >> 24 & 0x13) == 0x10 && whole && (right - left) * (bottom - top) >= SOFT_AREA && DIFFER(c, colour[1], colour[2], colour[n - 1]) && soft_textured(q, start)) return;
	if (tex) finish_textured(q, page | (draw_mode & 0x1ff), c >> 24 & 1 ? 8 | 8 << 5 | 8 << 10 : level(gouraud ? mean(colour, n) : colour[0]), c >> 25 & 1, n);
	else polygon_plain(q, start, (u32)((right - left) * (bottom - top)));
}
static struct Quad *box(s32 x, s32 y, s32 w, s32 h) {		/* in the target; 0 if there is nothing to be seen of it */
	struct Quad *q;
	if (x >= (s32)target->w || y >= (s32)target->h || x + w <= 0 || y + h <= 0 || !w || !h) return 0;
	q = surface();
	q->at[0] = q->at[4] = (s16)column(x); q->at[2] = q->at[6] = (s16)column(x + w); q->at[1] = q->at[3] = (s16)(row(y) << 4); q->at[5] = q->at[7] = (s16)(row(y + h) << 4);
	q->code = (u16)(0x3000 | skew); rows_before = rows; rows += h > 240 ? 240 : h;
	return q;
}
static void rectangle(const u32 *w) {
	u32 c = *w++, p = *w++, tex = c >> 26 & 1, t = 0, size, wide, high; struct Quad *q;
	if (loose) aim();
	if (tex) t = *w++;
	switch (c >> 27 & 3) { case 0: size = *w; wide = size & 1023; high = size >> 16 & 511; break; case 1: wide = high = 1; break; case 2: wide = high = 8; break; default: wide = high = 16; }
	if (tex && ((t & 255) + wide > 256 || (t >> 8 & 255) + high > 256)) {	/* its texture begins anew: one for each time */
		u32 u = t & 255, v = t >> 8 & 255, part[4], x, y, n, m;
		if (windowed) { u32 mu = (window & 31) << 3, mv = (window >> 5 & 31) << 3; if (!((256 - mu) & (255 - mu))) u &= ~mu; if (!((256 - mv) & (255 - mv))) v &= ~mv; }	/* as soon as the window does, for fewer of them */
		for (y = 0; y < high; y += n) {
			u32 v0 = y ? 0 : v; n = 256 - v0; if (n > high - y) n = high - y;
			for (x = 0; x < wide; x += m) {
				u32 u0 = x ? 0 : u; m = 256 - u0; if (m > wide - x) m = wide - x;
				part[0] = (c & 0x07ffffff) | 0x60000000; part[1] = (p + x & 0xffff) | (p & 0xffff0000) + (y << 16); part[2] = (t & 0xffff0000) | v0 << 8 | u0; part[3] = n << 16 | m;
				rectangle(part);
			}
		}
		return;
	}
	q = box(FIELD(p) + offset_x - target->x, FIELD(p >> 16) + offset_y - target->y, (s32)wide, (s32)high);
	if (!q) return;
	if (!tex) { finish_plain(q, c, c >> 25 & 1); return; }
	{
		u32 u = t & 255, v = t >> 8 & 255, u1 = u + wide > 255 ? 255 : u + wide, v1 = v + high > 255 ? 255 : v + high;
		q->uv[0] = (u16)(u << 8 | v); q->uv[1] = (u16)(u1 << 8 | v); q->uv[2] = (u16)(u << 8 | v1); q->uv[3] = (u16)(u1 << 8 | v1);
		finish_textured(q, (t & 0x7fff0000) | (draw_mode & 0x1ff), c >> 24 & 1 ? 8 | 8 << 5 | 8 << 10 : level(c), c >> 25 & 1, 4);
	}
}
static void line(u32 from, u32 to, u32 c0, u32 c1, u32 mixes) {
	s32 x0, y0, x1, y1, a, b, dx, dy; u32 turned = 0; struct Quad *q;
	if (loose) aim();
	x0 = FIELD(from) + offset_x - target->x; y0 = row(FIELD(from >> 16) + offset_y - target->y); x1 = FIELD(to) + offset_x - target->x; y1 = row(FIELD(to >> 16) + offset_y - target->y);
	if ((x0 < 0 && x1 < 0) || (y0 < 0 && y1 < 0) || (x0 >= (s32)target->w && x1 >= (s32)target->w) || (y0 >= PAGE_H && y1 >= PAGE_H)) return;
	if (x1 < x0) { a = x0; x0 = x1; x1 = a; a = y0; y0 = y1; y1 = a; turned = 1; }
	a = column(x0); b = column(x1 + 1); dx = b - a; dy = (y1 - y0) * 16; if (dy < 0) dy = -dy;
	q = surface();
	if (dx >= dy) {						/* flat: one row high */
		if (dx < 16) b = a + 16;
		q->at[0] = q->at[4] = (s16)a; q->at[2] = q->at[6] = (s16)b; q->at[1] = (s16)(y0 << 4); q->at[3] = (s16)(y1 << 4); q->at[5] = (s16)(y0 + 1 << 4); q->at[7] = (s16)(y1 + 1 << 4);
	} else {						/* steep: one column wide */
		if (y1 < y0) { s32 k = a; a = column(x1); b = k; k = y0; y0 = y1; y1 = k; turned ^= 1; } else b = column(x1);
		q->at[0] = (s16)a; q->at[2] = (s16)(a + 16); q->at[4] = (s16)b; q->at[6] = (s16)(b + 16); q->at[1] = q->at[3] = (s16)(y0 << 4); q->at[5] = q->at[7] = (s16)(y1 + 1 << 4);
	}
	q->code = 0x3000;
	if (!mixes && DIFFER(c0, c1, c1, c1)) {
		u32 c[4], k;
		if (turned) { k = c0; c0 = c1; c1 = k; }
		c[0] = c0; c[3] = c1; if (dx >= dy) c[1] = c1, c[2] = c0; else c[1] = c0, c[2] = c1;
		k = between(c, 4); q = quad + quads - 1; q->texture = (u16)k; q->uv[0] = 0; q->uv[1] = 15 << 8; q->uv[2] = 15; q->uv[3] = 15 << 8 | 15;
		return;
	}
	finish_plain(q, ((c0 & 0xfefefe) >> 1) + ((c1 & 0xfefefe) >> 1), mixes);
}
static void memory_fill(u32 c, u32 x, u32 y, u32 w, u32 h) {
	u32 i, j, v = (c >> 3 & 31) | (c >> 11 & 31) << 5 | (c >> 19 & 31) << 10;
	if (!w) return;
	touch(x, y, w, h);
	COUNT(5, w * h);
	v |= v << 16;
	for (j = 0; j < h; j++) {
		u16 *p = vram[y + j & 511] + x; u32 n = x + w > 1024 ? 1024 - x : w;
		if (((x | n) & 1) == 0) { u32 *q = (u32*)p; for (i = n >> 4; i; i--, q += 8) q[0] = q[1] = q[2] = q[3] = q[4] = q[5] = q[6] = q[7] = v; for (i = n >> 1 & 7; i; i--) *q++ = v; }
		else for (i = 0; i < n; i++) p[i] = (u16)v;
		for (i = n; i < w; i++) p[(s32)i - 1024] = (u16)v;
	}
}
static void fill(const u32 *w) {				/* it does not end at the drawing area's edges, but at the page's */
	u32 c = w[0], x = w[1] & 0x3f0, y = w[1] >> 16 & 511, wide = (w[2] & 1023) + 15 & ~15u, high = w[2] >> 16 & 511, i, done = 0; struct Quad *q;
	if (!wide || !high) return;
	loose = 1;
	for (i = 0; i < PAGES; i++) if ((pages[i].still & 1) && over(x, y, wide, high, pages + i)) { save_pages(x, y, wide, high, 1); memory_fill(c, x, y, wide, high); return; }
	for (i = 0; i < PAGES; i++) if (over(x, y, wide, high, pages + i)) apart((s32)i);
	for (i = 0; i < PAGES; i++) {
		struct Page *t = pages + i;
		if (!over(x, y, wide, high, t)) continue;
		aim_at((s32)i);
		if ((s32)x <= t->x && (s32)(x + wide) >= t->x + (s32)t->w && (s32)y <= t->y && (s32)(y + high) >= t->y + (s32)t->h) { nothing_left(); t->fresh = t->part = 0; }
		set_clip(0, (s32)t->top, PAGE_W, row((s32)t->h));
		if ((q = box((s32)x - t->x, (s32)y - t->y, (s32)wide, (s32)high))) finish_plain(q, c, 0);
		if ((s32)y >= t->y && (s32)(y + high) <= t->y + (s32)t->h && !done) {	/* what is beside the page is only in the memory */
			s32 right = t->x + (s32)t->w;
			if ((s32)x < t->x) memory_fill(c, x, y, (s32)(x + wide) < t->x ? wide : (u32)t->x - x, high);
			if ((s32)(x + wide) > right) memory_fill(c, (s32)x > right ? x : (u32)right, y, (s32)x > right ? wide : x + wide - (u32)right, high);
			done = 1;
		}
	}
	if (!done) memory_fill(c, x, y, wide, high);
}
static void copy(const u32 *w) {
	u32 sx = w[1] & 1023, sy = w[1] >> 16 & 511, dx = w[2] & 1023, dy = w[2] >> 16 & 511, wide = ((w[3] & 0xffff) - 1 & 1023) + 1, high = ((w[3] >> 16) - 1 & 511) + 1, i, j;
	if (sx == dx && sy == dy) return;				/* Tekken 3 begins every list with such a one */
	TRACE("copied", sx | sy << 16, dx | dy << 16, wide, high);
	save_pages(sx, sy, wide, high, 0); save_pages(dx, dy, wide, high, 1); touch(dx, dy, wide, high);
	if (!((sx | dx | wide) & 1) && sx + wide <= 1024 && dx + wide <= 1024) for (j = 0; j < high; j++) { const u32 *p = (const u32*)(vram[sy + j & 511] + sx); u32 *q = (u32*)(vram[dy + j & 511] + dx); for (i = wide >> 1; i; i--) *q++ = *p++; }
	else for (j = 0; j < high; j++) { const u16 *p = vram[sy + j & 511]; u16 *q = vram[dy + j & 511]; for (i = 0; i < wide; i++) q[dx + i & 1023] = p[sx + i & 1023]; }
}

/* ---- Commands ---------------------------------------------------------------------------------- */
static u32 length_of(u32 c) {
	u32 o = c >> 24;
	switch (o >> 5) {
	case 1: { u32 n = o & 8 ? 4 : 3; return 1 + n + (o & 4 ? n : 0) + (o & 16 ? n - 1 : 0); }
	case 2: return o & 16 ? 4 : 3;
	case 3: return 2 + (o & 4 ? 1 : 0) + ((o >> 3 & 3) == 0 ? 1 : 0);
	case 4: return 4;
	case 5: case 6: return 3;
	}
	return o == 2 ? 3 : 1;
}
static void command(const u32 *w) {
	u32 c = *w, o = c >> 24;
	unfinished = 0;
	if (o >= 0x20 && o < 0x80) TRACE(0, 0, 0, 0, 0); else if (o >= 0xe3 && o < 0xe6) TRACE(o == 0xe3 ? "from" : o == 0xe4 ? "to" : "offset", c & (o == 0xe5 ? 2047 : 1023), c >> (o == 0xe5 ? 11 : 10) & 1023, 0, 0);
	else if (o == 2) TRACE("fill", w[1] & 1023, w[1] >> 16, w[2] & 1023, w[2] >> 16); else if (o >= 0x80 && o < 0xe0) TRACE(o < 0xa0 ? "copy" : o < 0xc0 ? "load" : "read", w[1] & 1023, w[1] >> 16, w[o < 0xa0 ? 3 : 2] & 0xffff, w[o < 0xa0 ? 3 : 2] >> 16);
	switch (o >> 5) {
	case 1: polygon(w); return;
	case 2:
		if (o & 16) line(w[1], w[3], c, w[2], o >> 1 & 1); else line(w[1], w[2], c, c, o >> 1 & 1);
		if (o & 8) { line_open = 1 | (o & 18); line_colour = o & 16 ? w[2] : c; line_from = o & 16 ? w[3] : w[2]; line_has = 0; }
		return;
	case 3: rectangle(w); return;
	case 4: copy(w); return;
	case 5: case 6:
		transfer.kind = o >> 5 == 5 ? 1 : 2; transfer.x = w[1] & 1023; transfer.y = w[1] >> 16 & 511;
		transfer.w = ((w[2] & 0xffff) - 1 & 1023) + 1; transfer.h = ((w[2] >> 16) - 1 & 511) + 1; transfer.at = 0; transfer.left = transfer.w * transfer.h;
		if (transfer.kind != 2 || !peeked(transfer.x, transfer.y, transfer.w, transfer.h)) save_pages(transfer.x, transfer.y, transfer.w, transfer.h, transfer.kind == 1);
		return;
	}
	switch (o) {
	case 0x02: fill(w); return;
	case 0xe1: draw_mode = c & 0x7ff; return;
	case 0xe2: set_window(c & 0xfffff); return;
	case 0xe3: clip_x0 = c & 1023; clip_y0 = c >> 10 & 511; loose = 1; return;
	case 0xe4: clip_x1 = c & 1023; clip_y1 = c >> 10 & 511; loose = 1; return;
	case 0xe5: offset_x = FIELD(c); offset_y = FIELD(c >> 11); return;
	case 0xe6: return;
	}
}
static void transfer_two(u32 w) {				/* one word: to the video memory */
	u32 k;
	for (k = 0; k < 2 && transfer.left; k++, w >>= 16) {
		vram[transfer.y & 511][transfer.x + transfer.at & 1023] = (u16)w; transfer.left--;
		if (++transfer.at == transfer.w) { transfer.at = 0; transfer.y++; }
	}
}
/* So many words go on in this row without a break */
static u32 transfer_run(u32 n) {
	u32 m = transfer.w - transfer.at >> 1, r = 1024 - (transfer.x + transfer.at & 1023) >> 1;
	if (r < m) m = r;
	return m < n ? m : n;
}
static void transfer_ran(u32 m) { transfer.left -= 2 * m; transfer.at += 2 * m; if (transfer.at == transfer.w) { transfer.at = 0; transfer.y++; } }
static void transfer_words(u32 at, u32 n) {			/* from the program's memory to the video memory */
	while (n && transfer.left) {
		u32 m = transfer_run(n);
		if (m) { row_in(vram[transfer.y & 511] + (transfer.x + transfer.at & 1023), at, m); transfer_ran(m); at += 4 * m; n -= m; }
		else { transfer_two(LW(at)); at += 4; n--; }
	}
	if (!transfer.left) transfer.kind = 0;
}
static void polyline(u32 w) {
	if ((w & 0xf000f000u) == 0x50005000u) { line_open = 0; return; }
	if ((line_open & 16) && !line_has) { line_next = w; line_has = 1; return; }
	if (!(line_open & 16)) line_next = line_colour;
	line(line_from, w, line_colour, line_next, line_open >> 1 & 1);
	line_from = w; line_colour = line_next; line_has = 0;
}
static void one_word(u32 w) {
	if (transfer.kind == 1) {
		transfer_two(w);
		if (!transfer.left) transfer.kind = 0;
		return;
	}
	if (line_open) { polyline(w); return; }
	if (!words) needed = length_of(w);
	word[words++] = w;
	if (words >= needed) {
		words = 0; command(word);
		if (transfer.kind == 1) touch(transfer.x, transfer.y, transfer.w, transfer.h);
	}
}
/* What an interrupt asks for while the program draws comes after that */
static void list(u32 at); static void show(void);
static struct { u32 what, a, b; } late[16]; static volatile u32 late_n;
static u32 enter(u32 what, u32 a, u32 b) {
	if (inside) { if (late_n < 16) { late[late_n].what = what; late[late_n].a = a; late[late_n].b = b; late_n++; } else SAY("too much at once", what, a); return 0; }
	inside = 1; return 1;
}
static void some_words(u32 at, u32 n);
static void leave(void) {
	u32 i;
	for (i = 0; i < late_n; i++) switch (late[i].what) { case 0: one_word(late[i].a); break; case 1: some_words(late[i].a, late[i].b); break; case 2: list(late[i].a); break; case 3: show(); break; }
	late_n = 0; inside = 0;
}
void gpu_word(u32 w) { if (enter(0, w, 0)) { one_word(w); leave(); } }
void gpu_words(u32 at, u32 n, u32 step) { if (enter(1, at, n)) { some_words(at, n); leave(); } }
void gpu_list(u32 at) { if (enter(2, at, 0)) { list(at); leave(); } }
static void some_words(u32 at, u32 n) {
	while (n) {
		if (transfer.kind == 1) {
			u32 m = transfer.left + 1 >> 1; if (m > n) m = n;
			transfer_words(at, m); at += 4 * m; n -= m; continue;
		}
		one_word(LW(at)); at += 4; n--;
	}
}
void gpu_fetch(u32 at, u32 n) {
	while (n) {
		u32 m = transfer.kind == 2 ? transfer_run(n) : 0;
		if (m) { row_out(at, vram[transfer.y & 511] + (transfer.x + transfer.at & 1023), m); transfer_ran(m); at += 4 * m; n -= m; if (!transfer.left) transfer.kind = 0; }
		else { SW(at, gpu_read()); at += 4; n--; }
	}
}
/* A list of primitives.  Most of an ordering table's entries are empty */
#ifndef HOST
u32 list_walk(u32 at), list_skip(u32 at), list_pass(u32 at); void list_one(u32 at);			/* falcon/lists.s, which has these numbers, too */
AT(Page, w, 8); AT(Page, h, 12); AT(Page, top, 16); AT(Page, still, 44); AT(Quad, code, 16); AT(Quad, uv, 20); _Static_assert(sizeof(struct Quad) == 28 && sizeof(struct Texture) == 32 && QUADS == 1390 && ROWS == 40000, "falcon/lists.s");
AT(Texture, look, 4); AT(Texture, u0, 8); AT(Texture, v1, 11); AT(Texture, next, 12); AT(Texture, number, 14); AT(Texture, holes, 16); AT(Texture, waits, 18); AT(Texture, checked, 20); AT(Texture, made, 22);
#ifdef TEST_LISTS						/* both ways, and the same comes out? */
u32 lists_done, lists_wrong, lists_what[8];
static void wrong(u32 at, u32 i, u32 c, u32 is) { if (!lists_wrong++) { lists_what[0] = LW(at + 4); lists_what[1] = i; lists_what[2] = c; lists_what[3] = is; } }
static void both(u32 at) {
	struct Front was = front, f; struct Quad q, *r = quad + quads; u32 i, n = quads, serial_was = picture_serial, skip = loose || !n, more;
	polygon((const u32*)(at + 4)); unfinished = 0;
	if (picture_serial != serial_was || skip) return;
	for (i = 0; i < bigs; i++) if (big[i].quad == n) return;	/* that remembers it */
	f = front; more = quads - n; q = *r;
	front = was; for (i = 0; i < sizeof q; i++) ((u8*)r)[i] = 0x55;
	if (more && (lists_done & 1)) texture[q.texture & 0xfff].checked--;
	list_one(at); lists_done++;
	for (i = 0; i < sizeof f / 4; i++) if (((u32*)&f)[i] != ((u32*)&front)[i]) { wrong(at, i, ((u32*)&f)[i], ((u32*)&front)[i]); more = 0; }
	if (more) for (i = 0; i < sizeof q / 2; i++) if (((u16*)&q)[i] != ((u16*)r)[i]) { wrong(at, 100 + i, ((u16*)&q)[i], ((u16*)r)[i]); break; }
	front = f; if (quads > n) *r = q;
}
#endif
#endif
/* ---- Steps without a picture -------------------------------------------------------------------- */
/* The program's drawing functions (translate.py --skip) return at once in all but one of so many steps.  A step in which none
 * of them was called is complete, and so is one that a program makes that does not come to its step any more.  For a
 * program without such functions a step is what lies between two pictures, and only its lists are passed over */
#ifndef STEPS
#define STEPS 1
#endif
u32 picture_flips, picture_flipped;				/* how often the program went to another picture, and when */
u32 steps_each = STEPS, step_skips, step_draws, step_skipped, step_late; static u32 step_number, step_flips, steps_told;
#ifdef TEST
u32 test_steps;
#endif
void program_step(void) {
#ifdef HOST
	host_step();
#endif
#ifdef TEST
	test_steps++;
#endif
	TRACE("STEP", step_number, step_skips, step_draws, 0);
	steps_told = 1;
	step_skipped = step_skips && step_draws; step_late = 0;
	if (!step_draws) step_number = 0;
	step_draws = 0; step_flips = 0; step_skips = step_number != 0;
	if (++step_number >= steps_each) step_number = 0;
}
/* Where the last two pictures were shown.  What is drawn elsewhere is no picture: MediEvil makes its dark palettes that way */
static struct { u32 x, y; } places[2];
static u32 seen(u32 x0, u32 y0, u32 x1, u32 y1) {
	u32 i, w = display_w(), h = display_h() << (still_mode() >> 1);
	for (i = 0; i < 2; i++) if (x0 < places[i].x + w && x1 >= places[i].x && y0 < places[i].y + h && y1 >= places[i].y) return 1;
	return x1 - x0 + 1 == w && y1 - y0 + 1 >= h;		/* the one that has not been shown yet */
}
/* Its list: only what changes settings and the memory beside the pictures */
static void pass_over(u32 at) {
	u32 h, n, p, m, c, picture = seen(clip_x0, clip_y0, clip_x1, clip_y1), left = 0, begins = 0, packets = 0;
	for (;;) {
		if (!(++packets & 16383)) mend(list_from);
#ifdef HOST
		while (!((h = LW(at)) >> 23)) at = 0x80000000u | (h & 0x1ffffc);
#else
		if (left && left == (clip_x0 | clip_y0 << 10 | 1u << 31) && !words && transfer.kind != 1 && !line_open) at = list_pass(at);
		else at = list_skip(at);
		h = LW(at);
#endif
		n = h >> 24; p = at + 4;
		while (n) {
			if (words || transfer.kind == 1 || line_open) { some_words(p, n); break; }
			c = LW(p) >> 24; m = length_of(LW(p));
			if (m > n || (c & 0xe8) == 0x48) { if (!picture) some_words(p, n); break; }	/* lines without an end, too */
			if (c == 2) {
				u32 x = LW(p + 4) & 0x3f0, y = LW(p + 4) >> 16 & 511, size = LW(p + 8);
				if (seen(x, y, x + ((size & 1023) + 15 & ~15u) - 1, y + (size >> 16 & 511) - 1)) c = 0x20, begins = 1;
			}
			if ((c - 0x20 & 255) >= 0x60 || (!picture && LW(p) >> 24 != 2)) {
#ifdef HOST
				u32 w[16], i; for (i = 0; i < m; i++) w[i] = LW(p + 4 * i); command(w);
#else
				command((const u32*)p);
#endif
				if (transfer.kind == 1) touch(transfer.x, transfer.y, transfer.w, transfer.h);
				if (c == 0xe3 || c == 0xe4) picture = seen(clip_x0, clip_y0, clip_x1, clip_y1), begins = 1;
			} else if (picture && left != (clip_x0 | clip_y0 << 10 | 1u << 31)) { left = clip_x0 | clip_y0 << 10 | 1u << 31; pages[page_at((s32)clip_x0, (s32)clip_y0, 1)].left_out = 1; TRACE("LEFT", clip_x0, clip_y0, 0, 0); }
			p += 4 * m; n -= m;
		}
		if (h & 0x800000) break;
		at = 0x80000000u | (h & 0x1ffffc);
	}
	if (!left && picture && begins) pages[page_at((s32)clip_x0, (s32)clip_y0, 1)].left_out = 1;	/* one that only loads something leaves the last picture as it is: Bust-a-Groove's fire */
}
#ifdef TEST_PASS					/* lists.s' ways past what is not drawn, over TEST_PASS lists of any kind */
static u32 any_packet(void) { static u32 x = 0x2545f491; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return x; }
static u32 passed(u32 at, u32 all) {
	for (;;) {
		u32 h = LW(at), c = LW(at + 4);
		if (h >> 23 && (!all || h & 0x800000 || (c >> 24) - 0x20 >= 0x60 || (c >> 29) == 2 || length_of(c) != h >> 24)) return at;
		at = 0x80000000u | (h & 0x1ffffc);
	}
}
void test_say(const char *what, u32 v);
void test_pass(void) {
	static u32 was[16384]; u32 i, k, n, bad = 0, first = 0, base = 0x80100000u, t0, t1, t2;
	for (i = 0; i < 16384; i++) was[i] = LW(base + 4 * i);
	for (k = 0; k < TEST_PASS; k++) {
		u32 at = base;
		for (n = 0; n < 200; n++) {
			u32 r = any_packet(), c = any_packet(), size = r & 7 ? 0 : r >> 3 & 15; if ((r & 7) > 2) c = (c & 0xffffff) | (r & 8 ? 0x20u + (r >> 8 & 31) : 0x60u + (r >> 8 & 31)) << 24, size = length_of(c);
			if ((r & 7) == 1) size = length_of(c);
			SW(at, size << 24 | (at + 64 & 0x1ffffc)); SW(at + 4, c); at += 64;
		}
		SW(at, k & 1 ? 0xffffff : 0x04ffffff); SW(at + 4, 0x24000000);
		for (at = base, n = 0; n < 400; n++) {
			u32 all = any_packet() & 1, a = passed(at, all), b = all ? list_pass(at) : list_skip(at);
			if (a != b) { if (!bad++) first = k << 16 | n; if (bad < 4) { test_say("pass: case", k << 16 | n), test_say("from", at), test_say("is", b), test_say("should be", a); } }
			if (LW(a) & 0x800000) break;
			at = 0x80000000u | (LW(a) & 0x1ffffc);
		}
	}
	test_say("pass cases", TEST_PASS); test_say("pass wrong", bad); test_say("pass first", first);
	for (n = 0; n < 1000; n++) SW(base + 64 * n, 0x09000000 | (base + 64 * (n + 1) & 0x1ffffc)), SW(base + 64 * n + 4, 0x2c808080);
	SW(base + 64000, 0xffffff);
	t0 = machine_fine(); list_pass(base); t1 = machine_fine(); test_say("past 1000 polygons in 7.56 us", t1 - t0);
	SW(base + 64000, 0x09000000 | (base & 0x1ffffc)); SW(base + 64004, 0x2c808080);	/* round and round */
	list_from = base; t0 = machine_fine(); i = list_pass(base); t1 = machine_fine(); test_say("a round one ends at", i); test_say("  after 7.56 us", t1 - t0);
	for (n = 0; n <= 1000; n++) SW(base + 64 * n, (base + 64 * (n < 1000 ? n + 1 : 0)) & 0x1ffffc);
	t1 = machine_fine(); i = list_skip(base); t2 = machine_fine(); test_say("one of empty packets at", i); test_say("  after 7.56 us", t2 - t1);
	SW(base + 64000, base & 0x1ffffc); i = list_pass(base); test_say("and passed over at", i);
	list_from = 0; for (i = 0; i < 16384; i++) SW(base + 4 * i, was[i]);
}
#endif
static void whole_list(u32 at) {
	u32 h, n, packets = 0;
	TRACE("LIST", step_number, step_skips, step_draws, at & 0x1fffff);
	if (step_late) step_late = 0;				/* that of the picture before */
	else if (step_skips && step_draws) { pass_over(at); return; }
#ifdef TEST_BLIND					/* how long a game takes without any drawing of ours */
	{ static u32 lists; if (lists > TEST_BLIND) { pass_over(at); TEST_SHOW(0); return; } lists++; }
#endif
	for (;;) {
		if (!(++packets & 16383)) mend(list_from);
#if !defined HOST && !defined TEST_LISTS
		if (!words && transfer.kind != 1 && !line_open && !(at = list_walk(at))) return;
#endif
		h = LW(at);
		n = h >> 24;
		if (n) {
			if (words || transfer.kind == 1 || line_open) some_words(at + 4, n);
			else {
				u32 p = at + 4;
				while (n) {
					u32 m = length_of(LW(p)), k;
					if (m > n) { some_words(p, n); break; }
#ifdef HOST
					{ u32 w[16]; for (k = 0; k < m; k++) w[k] = LW(p + 4 * k); command(w); }
#else
#ifdef TEST_LISTS
					if (m == n && p == at + 4 && LW(p) >> 29 == 1) both(at); else
#endif
					command((const u32*)p);
#endif
					p += 4 * m; n -= m;
					if (transfer.kind == 1) touch(transfer.x, transfer.y, transfer.w, transfer.h);
					if ((transfer.kind == 1 || line_open) && n) { some_words(p, n); break; }
				}
			}
		}
		if (h & 0x800000) break;
		at = 0x80000000u | (h & 0x1ffffc);
	}
}
static void list(u32 at) { list_from = at; list_known = list_flushes = list_walked = 0; whole_list(at); list_from = 0; }

#ifdef TEST
void gpu_say(void) {
	void test_say(const char *what, u32 v); u32 i;
	test_say("display set", show_count[0]); test_say("switched", show_count[1]); test_say("while off", show_count[2]); test_say("left out", show_count[3]); test_say("lists without an end", show_count[4]);
	test_say("gpu status", status); test_say("display at", display_x << 16 | display_y); test_say("shown, aimed at", (u32)on << 16 | (aimed & 0xffff)); test_say("inside, late", inside << 16 | late_n);
	for (i = 0; i < PAGES; i++) { test_say("page", (u32)pages[i].x << 16 | pages[i].y); test_say("  is", (u32)pages[i].w << 16 | (pages[i].fresh != 0) << 8 | (pages[i].left_out != 0) << 4 | (pages[i].still != 0)); }
}
#endif
/* While the program has the display switched off, the last picture stays: it loads the next one, or changes the mode */
static u32 dark(void) { return status >> 23 & 1; }
/* The picture at the display's place, if that is on a page and complete: this an interrupt may do at any time */
static u32 show_page(void) {
	u32 i; struct Page *p;
	if (dark()) return 1;
	for (i = 0; i < PAGES; i++) { p = pages + i; if (p->w && p->x == (s32)display_x && p->y == (s32)display_y && (s32)i != aimed && !p->fresh && !p->left_out && p->still == still_mode()) { on = (s32)i; behind = 0; page_show(i); TEST_SHOW(i); return 1; } }
	return 0;
}
static void show(void) {					/* and if it is not */
	s32 i;
	if (dark()) { SHOW_COUNT(2); return; }
	i = page_at((s32)display_x, (s32)display_y, 0);
	if (pages[i].left_out) { behind++; SHOW_COUNT(3); return; }
	unfinished = 0;
	if (i == aimed) flush();
	if (pages[i].fresh) load_page(pages + i);
	on = i; behind = 0; page_show((u32)i); TEST_SHOW((u32)i);
}
/* Programs that draw or load what is on the screen: when they seem to have finished */
static u32 settled;
void gpu_vblank(void) {
	u32 now = serial * 4096 + quads; s32 i = on;
	odd ^= 1;
	if (on < 0 || inside || dark()) return;
	if (behind) { for (i = 0; i < PAGES && !(pages[i].w && pages[i].x == (s32)display_x && pages[i].y == (s32)display_y); i++) ; if (i == PAGES || pages[i].left_out) return; }
	if (now == settled && (pages[i].fresh || (i == aimed && quads) || pages[i].still != still_mode())) { inside = 1; unfinished = 0; show(); leave(); picture_flips++; picture_flipped = machine_time(); }
	settled = now;
}
void gpu_control(u32 w) {
	switch (w >> 24) {
	case 0x00: status = 0x14802000; words = 0; transfer.kind = 0; line_open = 0; clip_x0 = clip_y0 = clip_x1 = clip_y1 = 0; offset_x = offset_y = 0; draw_mode = 0; set_window(0); return;
	case 0x01: words = 0; transfer.kind = 0; line_open = 0; return;
	case 0x03: SHOW_COUNT(1); { u32 was = dark(); status = (status & ~(1u << 23)) | (w & 1) << 23; if (was && !dark() && enter(3, 0, 0)) { show(); leave(); } return; }
	case 0x04: status = (status & ~(3u << 29)) | (w & 3) << 29; return;
	case 0x05: SHOW_COUNT(0); TRACE("SHOW", w & 1023, w >> 10 & 511, 0, 0); if (display_x != (w & 1023) || display_y != (w >> 10 & 511)) { recent = shown; shown = picture_serial; picture_flips++; picture_flipped = machine_time(); places[picture_flips & 1].x = w & 1023; places[picture_flips & 1].y = w >> 10 & 511; if (!steps_told && !program_marked) { if (++step_number >= steps_each) step_number = 0; step_skips = step_draws = step_number != 0; } else if (++step_flips > 2) step_skips = step_draws = step_skipped = step_number = 0; } display_x = w & 1023; display_y = w >> 10 & 511; if (inside && show_page()) return; if (enter(3, 0, 0)) { show(); leave(); } return;
	case 0x06: column_first = w & 0xfff; column_last = w >> 12 & 0xfff; loose = 1; TRACE("columns", column_first, column_last, display_w(), 0); return;
	case 0x07: line_first = w & 1023; line_last = w >> 10 & 1023; loose = 1; return;
	case 0x08: loose = 1; mode = w & 0xff; status = (status & ~0x7f4000u) | (w & 0x3f) << 17 | (w & 0x40) << 10 | (w & 0x80) << 7; return;
	case 0x10:
		switch (w & 15) { case 2: answer = window; break; case 3: answer = clip_x0 | clip_y0 << 10; break; case 4: answer = clip_x1 | clip_y1 << 10; break; case 5: answer = (offset_x & 2047) | (offset_y & 2047) << 11; break; case 7: answer = 2; break; }
		return;
	}
}
u32 gpu_read(void) {					/* what is read has been drawn, and nothing else is */
	if (transfer.kind == 2) {
		u32 v = 0, k;
		for (k = 0; k < 2 && transfer.left; k++) {
			v |= (u32)vram[transfer.y & 511][transfer.x + transfer.at & 1023] << 16 * k; transfer.left--;
			if (++transfer.at == transfer.w) { transfer.at = 0; transfer.y++; }
		}
		if (!transfer.left) transfer.kind = 0;
		return v;
	}
	return answer;
}
u32 gpu_status(void) {
	u32 s = (status & ~0x7ffu & ~0x86000000u) | (draw_mode & 0x7ff) | 0x14000000u, d = s >> 29 & 3;
	if (transfer.kind == 2) s |= 1u << 27;
	if (d == 1 || d == 2 || (d == 3 && transfer.kind == 2)) s |= 1u << 25;
	if (odd) s |= 1u << 31;
	if (inside) s &= ~0x14000000u;				/* it is at work */
	return s;
}
void gpu_start(void) { pixels_start(); store_start(); target = pages; loose = 1; serial = 1; }
u32 gpu_width(void) { return display_w(); }
