/* An audio track of a disc as the runtime plays it (runtime/sound.c): 49,169.92 Hz / FRAMES, one channel, 4 bits a sample.
 *   music IMAGE FIRST SECTORS OUT FRAMES [decoded.raw]        IMAGE has 2352 bytes a sector, FRAMES is SOUND_FRAMES
 *   music IMAGE FIRST SECTORS OUT FRAMES file/channel [decoded.raw]        the same for one channel of compressed sound (XA) in these sectors
 * Blocks of 64 samples: a shift (0 to 12), a spare byte, 32 bytes with two samples each, first the upper one.
 * A sample = its 4 bits, signed, << 12 >> shift, + x - (x >> 4) of the one before, which never leaves 16 bits. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#define TAPS 96
/* Sectors of compressed sound: 18 groups of 8 (two channels: 2 x 4) units of 28 samples with 4 bits, each with a shift and a filter.  Returns how many samples */
static long decode(FILE *f, long sectors, int file, int channel, float *to, int *hertz) {
	static const int filter[4][2] = {{0, 0}, {60, 0}, {115, -52}, {98, -55}}; uint8_t s[2352]; int was[2][2] = {{0}}; long n = 0;
	while (sectors-- > 0 && fread(s, sizeof s, 1, f) == 1) {
		if (s[16] != file || s[17] != channel || !(s[18] & 4)) continue;
		int stereo = s[19] & 1, g, u, k; *hertz = s[19] & 4 ? 18900 : 37800; if (s[19] & 0x10) return fprintf(stderr, "8 bits a sample are not known here\n"), 0;
		for (g = 0; g < 18; g++) for (u = 0; u < 8; u++) {
			const uint8_t *p = s + 24 + 128 * g; int *w = was[stereo ? u & 1 : 0], shift = p[4 + u] & 15, a = filter[p[4 + u] >> 4 & 3][0], b = filter[p[4 + u] >> 4 & 3][1]; long at = n + (stereo ? u / 2 : u) * 28;
			for (k = 0; k < 28; k++) {
				int q = p[16 + 4 * k + u / 2] >> (u & 1) * 4 & 15, x = (int16_t)(q << 12) >> (shift > 12 ? 12 : shift); x += w[0] * a + w[1] * b + 32 >> 6; x = x > 32767 ? 32767 : x < -32768 ? -32768 : x; w[1] = w[0]; w[0] = x;
				to[at + k] += stereo ? x * .5f : x;
			}
			if (u == 7) n += stereo ? 112 : 224;
		}
	}
	return n;
}
int main(int c, char **v) {
	if (c < 6) return fprintf(stderr, "music IMAGE FIRST SECTORS OUT FRAMES [file/channel] [decoded.raw]\n"), 1;
	int file, channel, hertz = 44100, xa = c > 6 && sscanf(v[6], "%d/%d", &file, &channel) == 2;
	FILE *f = fopen(v[1], "rb"), *o = fopen(v[4], "wb"), *d = c > 6 + xa ? fopen(v[6 + xa], "wb") : 0; long first = atol(v[2]), sectors = atol(v[3]), n = sectors * (xa ? 4032 : 588), k, i, m;
	if (!f || !o) return 1;
	int16_t *in = malloc(n * 4); float *mono = calloc(n + 2 * TAPS, sizeof *mono); fseeko64(f, first * 2352LL, SEEK_SET);
	if (xa) n = decode(f, sectors, file, channel, mono + TAPS, &hertz);
	else { if (fread(in, 4, n, f) != (size_t)n) return fprintf(stderr, "the image is too short\n"), 1; for (k = 0; k < n; k++) mono[k + TAPS] = (in[2 * k] + in[2 * k + 1]) * .5f; }
	double ours = 49169.92 / atoi(v[5]), rate = ours / hertz, sum = 0, noise = 0;
	long out = (long)ceil(n * rate / 64) * 64; int16_t *s = calloc(out, 2);
	for (k = 0; k < out; k++) {				/* windowed sinc */
		double at = k / rate, x = 0, w = 0, cut = .927 * rate; long mid = (long)at;
		for (i = mid - TAPS + 1; i < mid + TAPS; i++) if (i >= 0 && i < n) { double t = i - at, g = .5 + .5 * cos(M_PI * t / TAPS), h = (fabs(t) < 1e-9 ? cut : sin(M_PI * cut * t) / (M_PI * t)) * g; x += mono[i + TAPS] * h; w += h; }
		x = floor(x + .5); s[k] = x > 32000 ? 32000 : x < -32000 ? -32000 : (int16_t)x;
	}
	int last = 0;
	for (k = 0; k < out; k += 64) {
		double best = 1e300; int shift, end = 0; uint8_t block[34] = {0}, tried[34]; int16_t kept[64], now[64];
		for (shift = 0; shift <= 12; shift++) {
			int x = last, q; double e = 0; tried[0] = shift; tried[1] = 0;
			for (i = 0; i < 64; i++) {
				int p = x - (x >> 4), unit = 4096 >> shift; q = (int)floor((s[k + i] - p) / (double)unit + .5); if (q > 7) q = 7; if (q < -8) q = -8;
				while (p + q * unit > 32767) q--; while (p + q * unit < -32768) q++;
				x = p + q * unit; e += (double)(x - s[k + i]) * (x - s[k + i]); now[i] = x;
				if (i & 1) tried[2 + i / 2] |= q & 15; else tried[2 + i / 2] = (q & 15) << 4;
			}
			if (e < best) { best = e; end = x; for (m = 0; m < 34; m++) block[m] = tried[m]; for (m = 0; m < 64; m++) kept[m] = now[m]; }
		}
		last = end; noise += best; for (i = 0; i < 64; i++) sum += (double)s[k + i] * s[k + i]; fwrite(block, 1, 34, o); if (d) fwrite(kept, 2, 64, d);
	}
	printf("%ld blocks, %.1f s, %.1f dB above its noise\n", out / 64, out / ours, 10 * log10(sum / (noise + 1))); return 0;
}
