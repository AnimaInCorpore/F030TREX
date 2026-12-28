/* The film decoder (MDEC): pictures from the frequencies in pieces of 16 x 16 pixels (docs/ps1port.md).
 *
 * What goes in stays in the program's memory and is read as it is needed: the DMA that sends it is done when all of it has
 * been used, as the original's.  The DMA that fetches the picture makes it on the way.  A piece has six blocks of 8 x 8,
 * two of colour and four of light; a picture of 640 x 480 has 1,200 pieces. */
#include "system.h"
void dma_over(u32 c);						/* hardware.c */

static u32 command, left, enabled;				/* words of the command still to come */
static u32 in_runs, in_at, in_words, half, word;		/* HALF: WORD's upper half is still to be read */
static u32 out_runs, out_at, out_words, made[192], made_at, made_n;	/* one piece, and how much of it has gone */
static u8 quant[128]; static s16 factor[64];
static const u8 place[64] = {0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
	35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63};

static u32 next(void) {
	if (half) { half = 0; return word >> 16; }
	word = LW(in_at); in_at += 4; in_words--; half = 1;
	return word & 0xffff;
}
/* Eight values STEP apart from their frequencies, after Arai, Agui and Nakajima: five products, as FACTOR has the rest */
#define TIMES(v, c) ((v) * (c) >> 8)
static inline void eight(const s32 *f, s32 *o, u32 step) {
	s32 a = f[0] + f[4 * step], b = f[0] - f[4 * step], c = f[2 * step] + f[6 * step], d = TIMES(f[2 * step] - f[6 * step], 362) - c, e0 = a + c, e1 = b + d, e2 = b - d, e3 = a - c;
	s32 p = f[5 * step] + f[3 * step], q = f[5 * step] - f[3 * step], r = f[step] + f[7 * step], s = f[step] - f[7 * step], z = TIMES(q + s, 473);
	s32 o7 = r + p, o6 = TIMES(q, -669) + z - o7, o5 = TIMES(r - p, 362) - o6, o4 = TIMES(s, 277) - z + o5;
	o[0] = e0 + o7; o[7 * step] = e0 - o7; o[step] = e1 + o6; o[6 * step] = e1 - o6;
	o[2 * step] = e2 + o5; o[5 * step] = e2 - o5; o[4 * step] = e3 + o4; o[3 * step] = e3 - o4;
}
/* One block: 0 if there is none */
static u32 block(const u8 *q, s32 *o) {
	s32 f[64], v, scale; u32 n, k = 0, at, x, down = 0, along = 0;
	do { if (!half && !in_words) return 0; n = next(); } while (n == 0xfe00);
	for (x = 0; x < 64; x += 8) f[x] = f[x + 1] = f[x + 2] = f[x + 3] = f[x + 4] = f[x + 5] = f[x + 6] = f[x + 7] = 0;
	scale = n >> 10; v = (s32)(n << 22) >> 22; v = scale ? v * q[0] : v * 2;
	for (;;) {
		at = scale ? place[k] : k;
		if (v > 1023) v = 1023; if (v < -1024) v = -1024;
		f[at] = v * factor[at] + 4 >> 3; along |= at & 7; if (at > 7) down |= 1u << (at & 7);
		if (!half && !in_words) break;
		n = next(); k += (n >> 10) + 1; if (k > 63) break;
		v = (s32)(n << 22) >> 22; v = scale ? (v * q[k] * scale + 4) / 8 : v * 2;
	}
	f[0] += 64;						/* rounds what comes out */
	if (!down && !along) { v = f[0] >> 7; for (x = 0; x < 64; x += 8) o[x] = o[x + 1] = o[x + 2] = o[x + 3] = o[x + 4] = o[x + 5] = o[x + 6] = o[x + 7] = v; return 1; }
	for (x = 0; x < 8; x++) {
		if (down >> x & 1) eight(f + x, f + x, 8);
		else if (f[x]) f[x + 8] = f[x + 16] = f[x + 24] = f[x + 32] = f[x + 40] = f[x + 48] = f[x + 56] = f[x];
	}
	for (x = 0; x < 64; x += 8) {
		if (along) eight(f + x, o + x, 1); else o[x] = o[x + 1] = o[x + 2] = o[x + 3] = o[x + 4] = o[x + 5] = o[x + 6] = o[x + 7] = f[x];
		o[x] >>= 7; o[x + 1] >>= 7; o[x + 2] >>= 7; o[x + 3] >>= 7; o[x + 4] >>= 7; o[x + 5] >>= 7; o[x + 6] >>= 7; o[x + 7] >>= 7;
	}
	return 1;
}
#define FITS(v) ((u32)(v) < 256 ? (u32)(v) : (v) < 0 ? 0 : 255)
/* The next piece into MADE: 0 if there is none */
static u32 piece(void) {
	static s32 b[6][64]; u32 deep = command >> 27 & 3, change = command >> 26 & 1 ? 0x80 : 0, top = (command >> 25 & 1) << 15, x, y, k, *o = made; s32 v;
	made_at = made_n = 0;
	if (command >> 29 != 1) return 0;
	if (deep < 2) {						/* light only, a block at a time */
		if (!block(quant, b[0])) return 0;
		for (k = 0; k < 64; o++) for (*o = 0, x = 0; x < 32; k++, x += deep ? 8 : 4) { v = b[0][k] + 128; v = FITS(v) ^ change; *o |= (u32)(deep ? v : v >> 4) << x; }
		made_n = deep ? 16 : 8; return 1;
	}
	for (k = 0; k < 6; k++) if (!block(k < 2 ? quant + 64 : quant, b[k])) return 0;
	for (y = 0; y < 16; y++) {
		const s32 *light = b[2 + (y >> 3) * 2] + (y & 7) * 8, *red = b[0] + (y >> 1) * 8, *blue = red + 64; u32 row[16], *p = row;
		for (x = 0; x < 8; x++, light += x == 4 ? 57 : 1) {
			s32 r = (red[x] * 359 >> 8) + 128, g = (-88 * blue[x] - 183 * red[x] >> 8) + 128, bl = (blue[x] * 454 >> 8) + 128, r0, g0, b0;
			for (k = 0; k < 2; k++) {
				v = light[k]; r0 = r + v; g0 = g + v; b0 = bl + v;
				if ((r0 | g0 | b0) & ~255) { r0 = FITS(r0); g0 = FITS(g0); b0 = FITS(b0); }
				*p++ = (u32)(r0 | g0 << 8 | b0 << 16);
			}
			light++;
		}
		if (change) for (x = 0; x < 16; x++) row[x] ^= 0x808080;
		if (deep == 2) for (x = 0; x < 16; x += 4) { *o++ = row[x] | row[x + 1] << 24; *o++ = row[x + 1] >> 8 | row[x + 2] << 16; *o++ = row[x + 2] >> 16 | row[x + 3] << 8; }
		else for (x = 0; x < 16; x += 2) {
			u32 c = row[x], d = row[x + 1];
			*o++ = (c >> 3 & 31) | (c >> 6 & 0x3e0) | (c >> 9 & 0x7c00) | top | ((d >> 3 & 31) | (d >> 6 & 0x3e0) | (d >> 9 & 0x7c00) | top) << 16;
		}
	}
	made_n = deep == 2 ? 192 : 128;
	return 1;
}
static void go_on(void) {
	while (out_runs) {
		for (; out_words && made_at < made_n; out_words--, out_at += 4) SW(out_at, made[made_at++]);
		if (!out_words) { out_runs = 0; dma_over(1); }
		else if (!piece()) break;
	}
	if (in_runs) {						/* what fills the last words */
		if (half && word >> 16 == 0xfe00) half = 0;
		if (!half) while (in_words && LW(in_at) == 0xfe00fe00u) in_at += 4, in_words--;
		if (!in_words) { in_runs = 0; dma_over(0); }
	}
}
void mdec_put(u32 w) {						/* a word of a command */
	if (!left) {
		u32 c = w >> 29;
		command = w; half = in_words = 0; left = c == 1 ? w & 0xffff : c == 2 ? (w & 1 ? 32 : 16) : c == 3 ? 32 : 0;
		return;
	}
	if (command >> 29 == 1) { SAY("MDEC data without DMA", w, left); left--; return; }
	if (command >> 29 == 2) { u32 at = ((command & 1 ? 32 : 16) - left) * 4; quant[at] = (u8)w; quant[at + 1] = (u8)(w >> 8); quant[at + 2] = (u8)(w >> 16); quant[at + 3] = (u8)(w >> 24); }
	left--;							/* the third command's table is always the same: the cosines */
}
void mdec_take(u32 at, u32 n) {					/* DMA 0 */
	for (; n; n--, at += 4) {
		if (left && command >> 29 == 1) {
			in_at = at; in_words = n < left ? n : left; left -= in_words; in_runs = 1; half = 0;
			if (left) SAY("MDEC data in parts", in_words, left);
			go_on(); return;
		}
		mdec_put(LW(at));
	}
	dma_over(0);
}
void mdec_give(u32 at, u32 n) { out_at = at; out_words = n; out_runs = 1; go_on(); }	/* DMA 1 */
void mdec_stop(u32 c) { if (c) out_runs = 0; else in_runs = 0; }
u32 mdec_get(void) { if (made_at == made_n && !piece()) return 0; return made[made_at++]; }
u32 mdec_status(void) {
	u32 ready = made_at < made_n || in_words;
	return (ready ? 0 : 1u << 31) | (left || ready ? 1u << 29 : 0) | (enabled >> 30 & 1) << 28 | (enabled >> 29 & 1 && ready ? 1u << 27 : 0) | (command >> 25 & 15) << 23 | (left - 1 & 0xffff);
}
void mdec_control(u32 w) {
	enabled = w;
	if (w >> 31) { command = left = half = in_words = made_at = made_n = 0; if (in_runs) { in_runs = 0; dma_over(0); } }	/* a DMA that waits for a picture goes on waiting */
}
void mdec_start(void) {
	static const u16 one[8] = {1024, 1420, 1338, 1204, 1024, 805, 554, 283}; u32 k;
	for (k = 0; k < 64; k++) factor[k] = (s16)(one[k >> 3] * one[k & 7] + 4096 >> 13);
	command = left = enabled = half = in_words = in_runs = out_runs = made_at = made_n = 0;
}
