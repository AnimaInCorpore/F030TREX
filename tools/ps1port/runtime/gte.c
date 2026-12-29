/* The geometry unit's operations as far as the programs use them, with the results and flags of the original.
 * Its registers are gte_data and gte_control as falcon.h says; gte_test.cpp compares all this with the
 * reference.  32 bits hold a row's sum of products unless the matrix is far from a rotation: then 64 are used. */
#include "machine.h"
#include "gte.h"

u32 gte_data[32], gte_control[32];
#define D gte_data
#define C gte_control
#define S(x) ((s32)(s16)(x))
#define HIGH(x) ((s32)(x) >> 16)
#define FLAG gte_control[31]

static const u8 reciprocal[257] = {
	0xff,0xfd,0xfb,0xf9,0xf7,0xf5,0xf3,0xf1,0xef,0xee,0xec,0xea,0xe8,0xe6,0xe4,0xe3,0xe1,0xdf,0xdd,0xdc,0xda,0xd8,0xd6,0xd5,0xd3,0xd1,0xd0,0xce,0xcd,0xcb,0xc9,0xc8,
	0xc6,0xc5,0xc3,0xc1,0xc0,0xbe,0xbd,0xbb,0xba,0xb8,0xb7,0xb5,0xb4,0xb2,0xb1,0xb0,0xae,0xad,0xab,0xaa,0xa9,0xa7,0xa6,0xa4,0xa3,0xa2,0xa0,0x9f,0x9e,0x9c,0x9b,0x9a,
	0x99,0x97,0x96,0x95,0x94,0x92,0x91,0x90,0x8f,0x8d,0x8c,0x8b,0x8a,0x89,0x87,0x86,0x85,0x84,0x83,0x82,0x81,0x7f,0x7e,0x7d,0x7c,0x7b,0x7a,0x79,0x78,0x77,0x75,0x74,
	0x73,0x72,0x71,0x70,0x6f,0x6e,0x6d,0x6c,0x6b,0x6a,0x69,0x68,0x67,0x66,0x65,0x64,0x63,0x62,0x61,0x60,0x5f,0x5e,0x5d,0x5d,0x5c,0x5b,0x5a,0x59,0x58,0x57,0x56,0x55,
	0x54,0x53,0x53,0x52,0x51,0x50,0x4f,0x4e,0x4d,0x4d,0x4c,0x4b,0x4a,0x49,0x48,0x48,0x47,0x46,0x45,0x44,0x43,0x43,0x42,0x41,0x40,0x3f,0x3f,0x3e,0x3d,0x3c,0x3c,0x3b,
	0x3a,0x39,0x39,0x38,0x37,0x36,0x36,0x35,0x34,0x33,0x33,0x32,0x31,0x31,0x30,0x2f,0x2e,0x2e,0x2d,0x2c,0x2c,0x2b,0x2a,0x2a,0x29,0x28,0x28,0x27,0x26,0x26,0x25,0x24,
	0x24,0x23,0x22,0x22,0x21,0x20,0x20,0x1f,0x1e,0x1e,0x1d,0x1d,0x1c,0x1b,0x1b,0x1a,0x19,0x19,0x18,0x18,0x17,0x16,0x16,0x15,0x15,0x14,0x14,0x13,0x12,0x12,0x11,0x11,
	0x10,0x0f,0x0f,0x0e,0x0e,0x0d,0x0d,0x0c,0x0c,0x0b,0x0a,0x0a,0x09,0x09,0x08,0x08,0x07,0x07,0x06,0x06,0x05,0x05,0x04,0x04,0x03,0x03,0x02,0x02,0x01,0x01,0x00,0x00,0x00};

/* H / z as the original finds it, in 1/65536 */
static u32 quotient(u32 h, u32 z) {
	u32 shift, d, u;
	if (h >= z * 2) { FLAG |= 1u << 17; return 0x1ffff; }
	shift = z ? __builtin_clz(z) - 16 : 16;
	d = z << shift;
	u = reciprocal[(d - 0x7fc0) >> 7] + 0x101;
	d = 0x2000080 - d * u >> 8;
	d = 0x80 + d * u >> 8;
#ifdef HOST
	u = (u32)((u64)(h << shift) * d + 0x8000 >> 16);
#else
	{ u32 hi, lo = h << shift; asm("mulu.l %3,%0:%1" : "=d" (hi), "=d" (lo) : "1" (lo), "d" (d)); lo += 0x8000; if (lo < 0x8000) hi++; u = hi << 16 | lo >> 16; }
#endif
	return u > 0x1ffff ? 0x1ffff : u;
}
static s32 limit(s32 v, s32 low, u32 flag) {			/* IR1 to IR3 */
	if (v > 0x7fff) { FLAG |= flag; return 0x7fff; }
	if (v < low) { FLAG |= flag; return low; }
	return v;
}
#define SUM(shift) do { if ((FLAG & 0x7f87e000) != 0) FLAG |= 1u << 31; } while (0)

/* One row: T + (a x + b y + c z >> 12) */
static inline s32 row(s32 t, s32 a, s32 b, s32 c, s32 x, s32 y, s32 z) {
	s32 p = a * x, q = b * y, r = c * z, s;
	if (__builtin_expect(__builtin_add_overflow(p, q, &s) || __builtin_add_overflow(s, r, &s), 0)) return t + (s32)((s64)p + q + r >> 12);
	return t + (s >> 12);
}
static u32 screen(s64 v, u32 flag) {
	s32 w;
	if (v > 0x7fffffffLL) FLAG |= 1u << 16; else if (v < -0x80000000LL) FLAG |= 1u << 15;
	w = (s32)(v >> 16);
	if (w > 1023) { FLAG |= flag; w = 1023; } else if (w < -1024) { FLAG |= flag; w = -1024; }
	return (u32)w;
}
/* What a product of a 17-bit and a 16-bit number and 32 bits more are; most of the time 32 bits do */
static inline s64 wide(u32 q, s32 v, u32 add) { return (s64)(s32)add + (s64)(s32)q * v; }

static void point(u32 xy, u32 vz, int last) {
	s32 x = S(xy), y = HIGH(xy), z = S(vz), m1, m2, m3, i1, i2; u32 q, sz; s64 m;
	m1 = row((s32)C[5], S(C[0]), HIGH(C[0]), S(C[1]), x, y, z);
	m2 = row((s32)C[6], HIGH(C[1]), S(C[2]), HIGH(C[2]), x, y, z);
	m3 = row((s32)C[7], S(C[3]), HIGH(C[3]), S(C[4]), x, y, z);
	i1 = limit(m1, -0x8000, 1u << 24); i2 = limit(m2, -0x8000, 1u << 23);
	sz = (u32)m3;
	if (m3 < 0) { sz = 0; FLAG |= 1u << 18; } else if (m3 > 0xffff) { sz = 0xffff; FLAG |= 1u << 18; }
	D[16] = D[17]; D[17] = D[18]; D[18] = D[19]; D[19] = sz;
	q = quotient(C[26] & 0xffff, sz);
	{
		u32 sx, sy;
		sx = screen(wide(q, i1, C[24]), 1u << 14); sy = screen(wide(q, i2, C[25]), 1u << 13);
		D[12] = D[13]; D[13] = D[14]; D[14] = sy << 16 | (sx & 0xffff);
	}
	if (last) {
		D[25] = (u32)m1; D[26] = (u32)m2; D[27] = (u32)m3; D[9] = (u32)i1; D[10] = (u32)i2;
		D[11] = (u32)limit(m3, -0x8000, 1u << 22);
		m = wide(q, S(C[27]), C[28]);
		if (m > 0x7fffffffLL) FLAG |= 1u << 16; else if (m < -0x80000000LL) FLAG |= 1u << 15;
		D[24] = (u32)m;
		m >>= 12;
		if (m < 0) { m = 0; FLAG |= 1u << 12; } else if (m > 0x1000) { m = 0x1000; FLAG |= 1u << 12; }
		D[8] = (u32)m;
	} else if (m3 > 0x7fff || m3 < -0x8000) FLAG |= 1u << 22;
}
/* On the Falcon the DSP does these two and the light, falcon/gte.s, and falcon/gte_short.s what follows, but for numbers that do not fit; the names with _c are there for those and to compare them */
#ifndef HOST
#define gte_nclip gte_nclip_c
#define gte_mvmva gte_mvmva_c
#define gte_gpf gte_gpf_c
#define gte_avsz3 gte_avsz3_c
#define gte_avsz4 gte_avsz4_c
#define gte_rtps gte_rtps_c
#define gte_rtpt gte_rtpt_c
#define gte_ncs gte_ncs_c
#define gte_nct gte_nct_c
#define gte_nccs gte_nccs_c
#define gte_ncct gte_ncct_c
#define gte_ncds gte_ncds_c
#define gte_ncdt gte_ncdt_c
#endif
void gte_rtps(void) { FLAG = 0; point(D[0], D[1], 1); SUM(); }
void gte_rtpt(void) { FLAG = 0; point(D[0], D[1], 0); point(D[2], D[3], 0); point(D[4], D[5], 1); SUM(); }

void gte_nclip(void) {
	s32 x0 = S(D[12]), y0 = HIGH(D[12]), x1 = S(D[13]), y1 = HIGH(D[13]), x2 = S(D[14]), y2 = HIGH(D[14]);
	s32 d1 = x1 - x0, e1 = y1 - y0, d2 = x2 - x0, e2 = y2 - y0;
	COUNT(2, 1); FLAG = 0; DONE(1);
#ifndef HOST
	if (gte_crossed) return;
#endif
	if ((s16)d1 == d1 && (s16)d2 == d2 && (s16)e1 == e1 && (s16)e2 == e2) {
		s32 p = (s16)d1 * (s16)e2, q = (s16)d2 * (s16)e1, r;
		if (!__builtin_sub_overflow(p, q, &r)) { D[24] = (u32)r; return; }
	}
	{
		s64 m = (s64)d1 * e2 - (s64)d2 * e1;
		if (m > 0x7fffffffLL) FLAG = 1u << 31 | 1u << 16; else if (m < -0x80000000LL) FLAG = 1u << 31 | 1u << 15;
		D[24] = (u32)m;
	}
}
static void average(s32 factor, u32 sum) {
	s64 m = (s64)factor * (s32)sum; s32 v;
	FLAG = 0; DONE(1); MOVED;
	if (m > 0x7fffffffLL) FLAG |= 1u << 16; else if (m < -0x80000000LL) FLAG |= 1u << 15;
	D[24] = (u32)m; v = (s32)(m >> 12);
	if (v < 0) { v = 0; FLAG |= 1u << 18; } else if (v > 0xffff) { v = 0xffff; FLAG |= 1u << 18; }
	D[7] = (u32)v; SUM();
}
void gte_avsz3(void) { average(S(C[29]), D[17] + D[18] + D[19]); }
void gte_avsz4(void) { average(S(C[30]), D[16] + D[17] + D[18] + D[19]); }

/* What most others end in: MAC1 to 3 to IR1 to 3, and colours */
static void take(s32 a, s32 b, s32 c, s32 low) {
	D[25] = (u32)a; D[26] = (u32)b; D[27] = (u32)c;
	D[9] = (u32)limit(a, low, 1u << 24); D[10] = (u32)limit(b, low, 1u << 23); D[11] = (u32)limit(c, low, 1u << 22);
}
static u32 shade(s32 v, u32 flag) { v >>= 4; if (v < 0) { FLAG |= flag; return 0; } if (v > 255) { FLAG |= flag; return 255; } return (u32)v; }
static void colour(void) {
	u32 r = shade((s32)D[25], 1u << 21), g = shade((s32)D[26], 1u << 20), b = shade((s32)D[27], 1u << 19);
	D[20] = D[21]; D[21] = D[22]; D[22] = (D[6] & 0xff000000u) | b << 16 | g << 8 | r;
}
static void light(u32 xy, u32 vz) {				/* the light matrix, then colours of the three lights and the ground's */
	s32 x = S(xy), y = HIGH(xy), z = S(vz);
	take(row(0, S(C[8]), HIGH(C[8]), S(C[9]), x, y, z), row(0, HIGH(C[9]), S(C[10]), HIGH(C[10]), x, y, z), row(0, S(C[11]), HIGH(C[11]), S(C[12]), x, y, z), 0);
	x = (s32)D[9]; y = (s32)D[10]; z = (s32)D[11];
	take(row((s32)C[13], S(C[16]), HIGH(C[16]), S(C[17]), x, y, z), row((s32)C[14], HIGH(C[17]), S(C[18]), HIGH(C[18]), x, y, z), row((s32)C[15], S(C[19]), HIGH(C[19]), S(C[20]), x, y, z), 0);
}
static void tint(void) { take((s32)((D[6] & 255) << 4) * (s32)D[9] >> 12, (s32)((D[6] >> 8 & 255) << 4) * (s32)D[10] >> 12, (s32)((D[6] >> 16 & 255) << 4) * (s32)D[11] >> 12, 0); }
/* The way to the far colour by IR0, for A, B, C in 1/4096 */
static void far_away(s32 a, s32 b, s32 c, s32 low) {
	s32 i0 = (s32)D[8]; s32 p = limit((s32)C[21] + (0 - a >> 12), -0x8000, 1u << 24), q = limit((s32)C[22] + (0 - b >> 12), -0x8000, 1u << 23), r = limit((s32)C[23] + (0 - c >> 12), -0x8000, 1u << 22);
	take(a + p * i0 >> 12, b + q * i0 >> 12, c + r * i0 >> 12, low);
}
void gte_ncs(void) { DONE(2); FLAG = 0; light(D[0], D[1]); colour(); SUM(); }
void gte_nct(void) { DONE(2); FLAG = 0; light(D[0], D[1]); colour(); light(D[2], D[3]); colour(); light(D[4], D[5]); colour(); SUM(); }
void gte_nccs(void) { DONE(2); FLAG = 0; light(D[0], D[1]); tint(); colour(); SUM(); }
void gte_ncct(void) { DONE(2); FLAG = 0; light(D[0], D[1]); tint(); colour(); light(D[2], D[3]); tint(); colour(); light(D[4], D[5]); tint(); colour(); SUM(); }
void gte_ncds(void) { DONE(2); FRESH(4);
	FLAG = 0; light(D[0], D[1]);
	far_away((s32)((D[6] & 255) << 4) * (s32)D[9], (s32)((D[6] >> 8 & 255) << 4) * (s32)D[10], (s32)((D[6] >> 16 & 255) << 4) * (s32)D[11], 0);
	colour(); SUM();
}
void gte_ncdt(void) { u32 i; DONE(2); FRESH(4);
	FLAG = 0;
	for (i = 0; i < 6; i += 2) {
		light(D[i], D[i + 1]); far_away((s32)((D[6] & 255) << 4) * (s32)D[9], (s32)((D[6] >> 8 & 255) << 4) * (s32)D[10], (s32)((D[6] >> 16 & 255) << 4) * (s32)D[11], 0); colour();
	}
	SUM();
}
static void ground(void) {					/* the colour matrix and the ground's light for IR1 to 3 */
	s32 x = (s32)D[9], y = (s32)D[10], z = (s32)D[11];
	take(row((s32)C[13], S(C[16]), HIGH(C[16]), S(C[17]), x, y, z), row((s32)C[14], HIGH(C[17]), S(C[18]), HIGH(C[18]), x, y, z), row((s32)C[15], S(C[19]), HIGH(C[19]), S(C[20]), x, y, z), 0);
}
void gte_cc(void) { FRESH(2); FLAG = 0; ground(); tint(); colour(); SUM(); }
void gte_cdp(void) { FRESH(6);
	FLAG = 0; ground();
	far_away((s32)((D[6] & 255) << 4) * (s32)D[9], (s32)((D[6] >> 8 & 255) << 4) * (s32)D[10], (s32)((D[6] >> 16 & 255) << 4) * (s32)D[11], 0);
	colour(); SUM();
}
#define LOW(op) ((op) >> 10 & 1 ? 0 : -0x8000)
void gte_dpct(u32 op) { u32 i; DONE(2); FRESH(4);		/* each time the oldest of the three colours */
	FLAG = 0; for (i = 0; i < 3; i++) { u32 c = D[20]; far_away((c & 255) << 16, (c >> 8 & 255) << 16, (c >> 16 & 255) << 16, LOW(op)); colour(); }
	SUM();
}
void gte_intpl(u32 op) { FRESH(6); FLAG = 0; far_away((s32)D[9] << 12, (s32)D[10] << 12, (s32)D[11] << 12, LOW(op)); colour(); SUM(); }
/* The outer product of the matrix's diagonal and IR1 to 3 */
void gte_op(u32 op) { FRESH(2);
	s32 a = S(C[0]), b = S(C[2]), c = S(C[4]), x = (s32)D[9], y = (s32)D[10], z = (s32)D[11], n = op >> 19 & 1 ? 12 : 0;
	FLAG = 0; take((s32)((s64)b * z - (s64)c * y >> n), (s32)((s64)c * x - (s64)a * z >> n), (s32)((s64)a * y - (s64)b * x >> n), LOW(op)); SUM();
}
void gte_dpcs(u32 op) { DONE(2); FRESH(4); FLAG = 0; far_away((D[6] & 255) << 16, (D[6] >> 8 & 255) << 16, (D[6] >> 16 & 255) << 16, LOW(op)); colour(); SUM(); }
void gte_dcpl(u32 op) { FRESH(6);
	FLAG = 0;
	far_away((s32)((D[6] & 255) << 4) * (s32)D[9], (s32)((D[6] >> 8 & 255) << 4) * (s32)D[10], (s32)((D[6] >> 16 & 255) << 4) * (s32)D[11], LOW(op));
	colour(); SUM();
}
void gte_sqr(u32 op) { FRESH(2);
	s32 a = (s32)D[9], b = (s32)D[10], c = (s32)D[11], n = op >> 19 & 1 ? 12 : 0;
	FLAG = 0; take(a * a >> n, b * b >> n, c * c >> n, 0); SUM();
}
void gte_gpf(u32 op) { FRESH(6);
	s32 i = (s32)D[8], n = op >> 19 & 1 ? 12 : 0;
	FLAG = 0; take(i * (s32)D[9] >> n, i * (s32)D[10] >> n, i * (s32)D[11] >> n, LOW(op)); colour(); SUM();
}
void gte_gpl(u32 op) { FRESH(6);
	s32 i = (s32)D[8], n = op >> 19 & 1 ? 12 : 0;
	FLAG = 0; take((s32)D[25] + (i * (s32)D[9] >> n), (s32)D[26] + (i * (s32)D[10] >> n), (s32)D[27] + (i * (s32)D[11] >> n), LOW(op)); colour(); SUM();
}
/* Matrix times vector plus vector.  The original's is wrong with the far colour, which nobody asks for */
void gte_mvmva(u32 op) {
	const u32 *m = C + (op >> 17 & 3) * 8; u32 v = op >> 15 & 3, t = op >> 13 & 3; s32 x, y, z, low = LOW(op);
	s32 a = 0, b = 0, c = 0;
	if (v == 3) FRESH(2); else DONE(2);
	if (v == 3) { x = (s32)D[9]; y = (s32)D[10]; z = (s32)D[11]; } else { x = S(D[2 * v]); y = HIGH(D[2 * v]); z = S(D[2 * v + 1]); }
	COUNT(3, 1);
	if (t != 3) { const u32 *p = C + 5 + 8 * t; a = (s32)p[0]; b = (s32)p[1]; c = (s32)p[2]; }
	FLAG = 0;
	if (op >> 19 & 1)
		take(row(a, S(m[0]), HIGH(m[0]), S(m[1]), x, y, z), row(b, HIGH(m[1]), S(m[2]), HIGH(m[2]), x, y, z), row(c, S(m[3]), HIGH(m[3]), S(m[4]), x, y, z), low);
	else
		take((a << 12) + S(m[0]) * x + HIGH(m[0]) * y + S(m[1]) * z, (b << 12) + HIGH(m[1]) * x + S(m[2]) * y + HIGH(m[2]) * z, (c << 12) + S(m[3]) * x + HIGH(m[3]) * y + S(m[4]) * z, low);
	SUM();
}

u32 gte_orgb(void) {
	u32 v = 0, i;
	FRESH(2);
	for (i = 0; i < 3; i++) { s32 c = (s32)D[9 + i] >> 7; v |= (u32)(c < 0 ? 0 : c > 31 ? 31 : c) << 5 * i; }
	return v;
}
void gte_irgb(u32 v) { FRESH(2); D[28] = v & 0x7fff; D[9] = (v & 31) << 7; D[10] = (v >> 5 & 31) << 7; D[11] = (v >> 10 & 31) << 7; }
void gte_lzcs(u32 v) { D[30] = v; if ((s32)v < 0) v = ~v; D[31] = v ? __builtin_clz(v) : 32; }
void gte(u32 op) {						/* any, by number */
	switch (op & 63) {
	case 0x0c: gte_op(op); return; case 0x11: gte_intpl(op); return; case 0x14: gte_cdp(); return; case 0x16: gte_ncdt(); return;
	case 0x1c: gte_cc(); return; case 0x2a: gte_dpct(op); return; case 0x3e: gte_gpl(op); return;
	case 0x01: gte_rtps(); return; case 0x06: gte_nclip(); return; case 0x10: gte_dpcs(op); return; case 0x12: gte_mvmva(op); return;
	case 0x13: gte_ncds(); return; case 0x1b: gte_nccs(); return; case 0x1e: gte_ncs(); return; case 0x20: gte_nct(); return;
	case 0x28: gte_sqr(op); return; case 0x29: gte_dcpl(op); return; case 0x2d: gte_avsz3(); return; case 0x2e: gte_avsz4(); return;
	case 0x30: gte_rtpt(); return; case 0x3d: gte_gpf(op); return; case 0x3f: gte_ncct(); return;
	}
}
