/* The geometry unit (gte.c).  Registers are kept as the program reads them, but for those that are made
   of others: 15 pushes into 12 to 14, 28 and 29 are IR1 to 3, 30 sets 31. */
#ifndef GTE_H
#define GTE_H
extern u32 gte_data[32], gte_control[32];
void gte(u32 op); u32 gte_orgb(void); void gte_irgb(u32 v); void gte_lzcs(u32 v);
void gte_rtps(void); void gte_rtpt(void); void gte_nclip(void); void gte_avsz3(void); void gte_avsz4(void); void gte_mvmva(u32 op); void gte_gpf(u32 op);
void gte_ncs(void); void gte_nct(void); void gte_nccs(void); void gte_ncct(void); void gte_ncds(void); void gte_ncdt(void);
#ifdef HOST
#define FRESH(what) ((void)0)
#define CHANGED(what) ((void)0)
#define UNLIT(what) ((void)0)
#define MOVED ((void)0)
#define NCLIPPED 0
#define DONE(what) ((void)0)
#else
/* The DSP does the perspective transforms (falcon/gte.s) and keeps what is hardly ever asked for: 1 = MAC0, 2 = MAC1 to 3, IR1 to 3, 4 = IR0 */
extern u8 gte_stale, gte_dirty, gte_crossed, gte_unlit; void gte_rest(void); void gte_fog(void);
#define FRESH(what) do { if (gte_stale & (what) & 2) gte_rest(); if (gte_stale & (what) & 5) gte_fog(); } while (0)
#define CHANGED(what) (gte_dirty |= (what))
#define UNLIT(what) (gte_unlit |= (what))			/* 1 = the light matrix, 2 = colours */
#define MOVED (gte_crossed = 0)
#define NCLIPPED gte_crossed				/* the DSP has done it with the corners */
#define DONE(what) (gte_stale &= ~(what))
#endif
#define KEPT_BY_DSP(n) ((n) == 24 ? 1 : (n) == 8 ? 4 : ((n) >= 9 && (n) <= 11) || ((n) >= 25 && (n) <= 29) ? 2 : 0)
static inline __attribute__((always_inline)) u32 gte_get(u32 n) { if (KEPT_BY_DSP(n)) FRESH(KEPT_BY_DSP(n)); return n == 28 || n == 29 ? gte_orgb() : gte_data[n == 15 ? 14 : n]; }
static inline __attribute__((always_inline)) void gte_set(u32 n, u32 v) {
	if (KEPT_BY_DSP(n)) FRESH(KEPT_BY_DSP(n));
	if ((n >= 12 && n <= 15) || n == 24) MOVED;
	if (n == 1 || n == 3 || n == 5 || (n >= 8 && n <= 11)) v = (u32)(s32)(s16)v;
	else if (n == 7 || (n >= 16 && n <= 19)) v = (u16)v;
	else if (n == 15) { gte_data[12] = gte_data[13]; gte_data[13] = gte_data[14]; n = 14; }
	else if (n == 28) { gte_irgb(v); return; }
	else if (n == 30) { gte_lzcs(v); return; }
	else if (n == 29 || n == 31) return;
	gte_data[n] = v;
}
static inline __attribute__((always_inline)) void gte_set_control(u32 n, u32 v) {
	if (n == 4 || n == 12 || n == 20 || n == 26 || n == 27 || n == 29 || n == 30) v = (u32)(s32)(s16)v;
	if (n < 8) CHANGED(1); else if (n >= 24 && n <= 28) CHANGED(2); else if (n < 13) UNLIT(1); else if (n < 24) UNLIT(2);
	gte_control[n] = v;
}
static inline __attribute__((always_inline)) void gte_do(u32 op) {	/* OP is a constant */
	switch (op & 63) {
	case 0x01: gte_rtps(); return; case 0x30: gte_rtpt(); return; case 0x06: if (NCLIPPED) { DONE(1); gte_control[31] = 0; COUNT(2, 1); } else gte_nclip(); return;
	case 0x2d: gte_avsz3(); return; case 0x2e: gte_avsz4(); return; case 0x12: gte_mvmva(op); return; case 0x3d: gte_gpf(op); return;
	case 0x1e: gte_ncs(); return; case 0x20: gte_nct(); return; case 0x1b: gte_nccs(); return; case 0x3f: gte_ncct(); return; case 0x13: gte_ncds(); return; case 0x16: gte_ncdt(); return;
	default: gte(op);
	}
}
#endif
