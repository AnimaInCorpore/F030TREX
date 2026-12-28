/* The tables for falcon/pixels.s; and its work in C, for a PC and to compare both (build.py -DTEST -DTEST_PIXELS) */
#include "pixels.h"
#include "gpu.h"

u16 light_red[32][32], light_green[32][32], light_blue[32][32];	/* by light in 1/8, then by the colour's five bits */
u16 screen_of[65536];
void pixels_start(void) {
	u32 l, c, r, g;
	for (l = 0; l < 32; l++) for (c = 0; c < 32; c++) {
		r = c * l >> 3; if (r > 31) r = 31; g = c * l >> 2; if (g > 63) g = 63;
		light_red[l][c] = (u16)(r << 11); light_green[l][c] = (u16)(g << 5); light_blue[l][c] = (u16)r;
	}
	for (c = 0; c < 65536; c++) screen_of[c] = (u16)((c & 31) << 11 | (c & 0x3e0) << 1 | (c >> 10 & 31));
	screen_of[0x8000] = 0x0020;				/* the darkest green looks most like black */
}

#if defined HOST || defined TEST_PIXELS
#ifdef HOST
#define C(name) name
void row_in(u16 *to, u32 at, u32 n) { for (; n; n--, at += 4) { u32 w = LW(at); *to++ = (u16)w; *to++ = (u16)(w >> 16); } }
void row_out(u32 at, const u16 *from, u32 n) { for (; n; n--, at += 4, from += 2) SW(at, from[0] | (u32)from[1] << 16); }
#else
#define C(name) c_##name
static void c_swap_row(u32 *to, const u32 *from, u32 n) { for (; n; n--) { u32 w = *from++; *to++ = w >> 16 | w << 16; } }
#endif
u32 C(light_row)(u16 *to, const u16 *from, u32 n, u32 look) {
	const u16 *r = light_red[look & 31], *g = light_green[look >> 5 & 31], *b = light_blue[look >> 10 & 31]; u32 kind = look >> 15 & 3, said = 0;
	for (; n; n--) {
		u32 c = *from++, w;
		if (!c) { said |= 1; *to++ = 0; continue; }
		if (c & 0x8000) said |= 2;
		w = r[c & 31] | g[c >> 5 & 31] | b[c >> 10 & 31];
		if (kind) w = kind == 1 ? w >> 1 & 0x7bef : w >> 2 & 0x39e7;
		*to++ = (u16)(w ? w : 0x0020);
	}
	return said;
}
u32 C(same_row)(u16 *to, const u16 *from, u32 n) { return C(light_row)(to, from, n, LIGHT_PLAIN); }
void C(screen_row)(u16 *to, const u16 *from, const u16 *offsets) { u32 i; for (i = 0; i < PAGE_W; i++) *to++ = screen_of[from[*offsets++ >> 1]]; }
void C(make_pairs)(u32 *pair, const u16 *palette) { u32 i; for (i = 0; i < 256; i++) pair[i] = (u32)palette[i & 15] << 16 | palette[i >> 4]; }
void C(unpack_4)(u16 *to, const u16 *from, const u32 *pair, u32 n, u32 rows) {
	u32 i;
	for (; rows; rows--, to += 256, from += 1024) for (i = 0; i < n; i++) { u32 q = from[i], a = pair[q & 255], b = pair[q >> 8]; to[4 * i] = (u16)(a >> 16); to[4 * i + 1] = (u16)a; to[4 * i + 2] = (u16)(b >> 16); to[4 * i + 3] = (u16)b; }
}
void C(unpack_4_few)(u16 *to, const u16 *from, const u16 *palette, u32 n, u32 rows) {
	u32 i;
	for (; rows; rows--, to += 256, from += 1024) for (i = 0; i < n; i++) { u32 q = from[i]; to[4 * i] = palette[q & 15]; to[4 * i + 1] = palette[q >> 4 & 15]; to[4 * i + 2] = palette[q >> 8 & 15]; to[4 * i + 3] = palette[q >> 12]; }
}
void C(unpack_8)(u16 *to, const u16 *from, const u16 *palette, u32 n, u32 rows) {
	u32 i;
	for (; rows; rows--, to += 256, from += 1024) for (i = 0; i < n; i++) { u32 q = from[i]; to[2 * i] = palette[q & 255]; to[2 * i + 1] = palette[q >> 8]; }
}
#endif

#ifdef TEST_PIXELS
void test_say(const char *what, u32 v); u32 machine_fine(void);
static u32 seed = 1;
static u32 any(void) { seed = seed * 0x41c64e6du + 0x3039; return seed >> 16 | seed << 16; }
static u16 a_[65536], b_[65536];
static u32 differ(const char *what, u32 i) { u32 k, n = 0; for (k = 0; k < 65536; k++) if (a_[k] != b_[k]) { if (!n++) { test_say(what, i << 16 | k); test_say(" is", a_[k]); test_say(" should be", b_[k]); } a_[k] = b_[k]; } return n; }
void test_pixels(void) {
	u32 i, k, wrong = 0, t0, t1; static u16 palette[256], offsets[PAGE_W]; static u32 pair[256];
	for (k = 0; k < 65536; k++) a_[k] = b_[k] = 0;
	for (k = 0; k < 512 * 1024; k++) vram[k >> 10][k & 1023] = (u16)(any() & (any() & 7 ? ~0u : 0) & (k & 4096 ? 0x7fff : 0xffff));
	for (i = 0; i < 24; i++) {
		const u16 *from = vram[any() % 200] + any() % 256; u16 *to = a_ + any() % 256; u16 *too = b_ + (to - a_); u32 n = any() % 64 + 1, r = any() % 200, look = any() & 0x1ffff, x, y;
		if (look >> 15 == 3) look &= 0xffff;
		swap_row(to, from, 4 * n); c_swap_row((u32*)too, (const u32*)from, 4 * n); wrong += differ("swap", i);
		x = light_row(to, from, 4 * n, look); y = c_light_row(too, from, 4 * n, look); if (x != y) wrong++, test_say("light says", x << 16 | y); wrong += differ("light", i);
		x = same_row(to, from, 4 * n); y = c_same_row(too, from, 4 * n); if (x != y) wrong++, test_say("same says", x << 16 | y); wrong += differ("same", i);
		for (k = 0; k < PAGE_W; k++) offsets[k] = (u16)(any() % 1000 * 2);
		screen_row(to, from, offsets); c_screen_row(too, from, offsets); wrong += differ("screen", i);
		for (k = 0; k < 256; k++) palette[k] = (u16)any();
		make_pairs(pair, palette); for (k = 0; k < 256; k++) if (pair[k] != ((u32)palette[k & 15] << 16 | palette[k >> 4])) wrong++, test_say("pair", k);
		unpack_4(a_, from, pair, n, r); c_unpack_4(b_, from, pair, n, r); wrong += differ("4", i);
		unpack_4_few(a_ + 3, from, palette, n, r); c_unpack_4_few(b_ + 3, from, palette, n, r); wrong += differ("few", i);
		unpack_8(a_ + 1, from, palette, n, r); c_unpack_8(b_ + 1, from, palette, n, r); wrong += differ("8", i);
	}
	test_say("pixels wrong", wrong);
#define TIME(what, call) t0 = machine_fine(); call; t1 = machine_fine(); test_say(what " in 7.56 us", t1 - t0)
	TIME("320 x 240 swapped", for (k = 0; k < 240; k++) swap_row(vram[k + 256], vram[k], 160));
	TIME("a page of rows", for (k = 0; k < 256; k++) screen_row(a_ + 256 * k, vram[k], offsets));
	TIME("10 x 16 colours lit", for (k = 0; k < 10; k++) light_row(a_, vram[k], 16, 0x5a5a & 0x7fff));
	TIME("10 pairs", for (k = 0; k < 10; k++) make_pairs(pair, palette));
	TIME("256 x 256 of 4 bits", unpack_4(a_, vram[0], pair, 64, 256));
	TIME("256 x 256 of 4 bits, few", unpack_4_few(a_, vram[0], palette, 64, 256));
	TIME("256 x 256 of 8 bits", unpack_8(a_, vram[0], palette, 128, 256));
	TIME("256 x 256 same", for (k = 0; k < 256; k++) same_row(a_, vram[k], 256));
	TIME("256 x 256 lit", for (k = 0; k < 256; k++) light_row(a_, vram[k], 256, 0x5a5a & 0x7fff));
	for (k = 0; k < 512 * 1024; k++) vram[k >> 10][k & 1023] = 0;
}
#endif
