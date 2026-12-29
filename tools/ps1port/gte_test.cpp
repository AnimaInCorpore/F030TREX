// runtime/gte.c against the reference's geometry unit: random registers, near what programs use and far from it
#define main psx_main
#include "../ps1ref/psx.cpp"
#undef main
#include "runtime/machine.h"
extern "C" {
#include "runtime/gte.h"
}
static u32 rnd() { return (u32)rand() << 30 ^ (u32)rand() << 15 ^ (u32)rand(); }
int main() {
  const u32 ops[] = {0x0180001, 0x0280030, 0x0486012, 0x041e012, 0x0498012, 0x049e012, 0x04a6012, 0x04ae012, 0x04b6012, 0x0480012, 0x1400006, 0x158002d, 0x168002e, 0x0680029, 0x0a00428, 0x0e80413, 0x0780010, 0x198003d, 0x0c8041e, 0x0d80420, 0x108041b, 0x118043f,
    0x170000c, 0x178000c, 0x0980011, 0x0406012, 0x042e012, 0x0446012, 0x045e012, 0x0488012, 0x048e012, 0x0490012, 0x0496012, 0x0498412, 0x04a2012, 0x04a6412, 0x04aa012, 0x04b2012, 0x04be012, 0x04c6012, 0x04ce012, 0x04d6012,
    0x1280414, 0x0f80416, 0x138041c, 0x0a80428, 0x0f8002a, 0x190003d, 0x1a0003e, 0x1a8003e};
  srand(3); int all = 0;
  for (u32 op : ops) for (int wild = 0; wild < 3; wild++) {
    int bad = 0, n = 200000;
    for (int k = 0; k < n; k++) {
      for (int i = 0; i < 31; i++) {
        u32 v = rnd(); if (i == 31) continue;
        if (wild < 2) {
          if (i <= 4 || (i >= 8 && i <= 12) || (i >= 16 && i <= 20)) { v = (u32)((s32)(s16)(rnd() % 8193 - 4096)) & 0xffff | (rnd() % 8193 - 4096) << 16; if (i == 4 || i == 12 || i == 20) v = (s32)(s16)v; }
          else if (i >= 5 && i <= 7) v = (s32)v >> (wild ? 12 : 17); else if (i >= 13 && i <= 15 || i >= 21 && i <= 23) v = (s32)v >> 18;
          else if (i == 24 || i == 25) v = (rnd() % 400) << 16; else if (i == 26) v = 200 + rnd() % 900; else if (i == 27) v = (s32)v >> 18; else if (i == 28) v = (s32)v >> 6; else if (i == 29) v = 0x555; else if (i == 30) v = 0x400;
        }
        g.setcp2cr(0, i, v); gte_set_control(i, v);
      }
      for (int i = 0; i < 31; i++) { u32 v = rnd(); if (i == 15 || i == 28 || i == 29 || i == 30 || i == 23) continue;
        if (wild < 2) { if (i < 6) v = i & 1 ? (s32)v >> (wild ? 17 : 20) : (u32)((s32)v >> (wild ? 17 : 20)) & 0xffff | ((s32)rnd() >> (wild ? 17 : 20)) << 16; else if (i == 8) v &= 0xfff; else if (i >= 9 && i <= 11) v = (s32)v >> 19; else if (i >= 12 && i <= 14) v = (rnd() % 2048 - 1024) << 16 | (rnd() % 2048 - 1024) & 0xffff; else if (i >= 16 && i <= 19) v &= 0x3fff; }
        g.setcp2dr(0, i, v); gte_set(i, v); }
      g.docop2(0, op); gte_do(op);
      bool ok = true; for (int i = 0; i < 31; i++) if (i != 23 && i != 15 && i < 28 && g.getcp2dr(0, i) != gte_get(i)) ok = false;
      if (g.getcp2cr(0, 31) != gte_control[31]) ok = false;
      if (!ok && !bad++) { printf("%07x wild %d:", op, wild); for (int i = 0; i < 28; i++) if (g.getcp2dr(0, i) != gte_get(i)) printf(" d%d %08x not %08x", i, gte_get(i), g.getcp2dr(0, i)); if (g.getcp2cr(0, 31) != gte_control[31]) printf(" flags %08x not %08x", gte_control[31], g.getcp2cr(0, 31)); printf("\n"); }
    }
    printf("%07x wild %d: %d of %d differ\n", op, wild, bad, n); all += bad;
  }
  return 0;
}
