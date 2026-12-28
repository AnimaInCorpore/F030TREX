// Runs what translate.py made of a program on a PC, against the reference machine of tools/ps1ref/psx.cpp.
//
//   host check EVERY psx's arguments: every function is run twice from the same state, by the reference and in C,
//     and what they leave is compared: registers, memory, geometry unit.  The first 20 calls of each, then one in EVERY.
//   host at RAM.BIN ADDRESS A0...: the same for one function on a memory that was kept
//   host run psx's arguments: the C runs, only the BIOS and what is not translated goes through the reference.
#define main psx_main
#include "../ps1ref/psx.cpp"
#undef main
#include "runtime/machine.h"
#include <set>
#include <unordered_map>
#include <setjmp.h>
extern "C" { u32 steps_each = 1, step_skips, step_draws, step_skipped, step_late; void program_step(void) {} int host_draws(void) { return 0; } u32 sp; extern const u32 program_gp; void interrupt_handler(void); extern const struct HostKnown { u32 at; void (*call)(u32*); u32 gives; const char *name; } host_known[]; }
static std::unordered_map<u32, const HostKnown*> table;
static bool checking = false, nested = false; static u64 wrong_low = 0; static bool io_seen = false;
static jmp_buf abandoned;
static const u32 SENTINEL = 0x80000ff0;

extern "C" {
u32 host_rd32(u32 a) { return ::rd32(a); } u32 host_rd16(u32 a) { return ::rd16(a); } u32 host_rd8(u32 a) { return ::rd8(a); }
void host_wr32(u32 a, u32 v) { ::wr32(a, v); } void host_wr16(u32 a, u32 v) { ::wr16(a, v); } void host_wr8(u32 a, u32 v) { ::wr8(a, v); }
u32 host_at(u32 a, u32 low, const char *file, int line) { static std::set<std::pair<const char*, int>> said; if ((a & 3) != low && ++wrong_low && said.insert({file, line}).second) fprintf(stderr, "%s:%d: %08x is not at %u of 4\n", file, line, a, low); return a; }
u32 host_any(u32 a) { u32 v = 0; for (int k = 0; k < 4; k++) v |= ::rd8(a + k) << 8 * k; return v; }
void host_any_set(u32 a, u32 v) { for (int k = 0; k < 4; k++) ::wr8(a + k, v >> 8 * k); }
u32 host_lwl(u32 a, u32 t) { u32 w = ::rd32(a & ~3u); int k = (a & 3) * 8; return t & 0x00ffffffu >> k | w << (24 - k); }
u32 host_lwr(u32 a, u32 t) { u32 w = ::rd32(a & ~3u); int k = (a & 3) * 8; return k ? t & 0xffffffffu << (32 - k) | w >> k : w; }
void host_swl(u32 a, u32 t) { int k = (a & 3) * 8; u32 w = ::rd32(a & ~3u); ::wr32(a & ~3u, w & (k == 24 ? 0 : 0xffffff00u << k) | t >> (24 - k)); }
void host_swr(u32 a, u32 t) { int k = (a & 3) * 8; u32 w = ::rd32(a & ~3u); ::wr32(a & ~3u, w & (k ? (1u << k) - 1 : 0) | t << k); }
void host_gte(u32 op) { g.docop2(0, op); }
u32 host_gte_get(u32 n) { return g.getcp2dr(0, n); } void host_gte_set(u32 n, u32 v) { g.setcp2dr(0, n, v); }
u32 host_gte_control(u32 n) { return g.getcp2cr(0, n); } void host_gte_set_control(u32 n, u32 v) { g.setcp2cr(0, n, v); }
u32 machine_cop0(u32 n) { return n == 12 ? sr : n == 13 ? cause : n == 14 ? epc : n == 15 ? 2 : 0; }
void machine_cop0_set(u32 n, u32 v) { if (n == 12) sr = v; else if (n == 13) cause = cause & ~0x300u | v & 0x300; }
void machine_break(u32 code) { fprintf(stderr, "break %x\n", code); exit(1); }
u32 machine_low(u32 a) { return 0x80000000u + a; }
}

// The clock and what follows it, as in psx.cpp's main
static u64 next_v = 0, last_tick = 0; static const u64 VB_ = 680688;
static void clocks() {
  if (dmacost) { cyc += dmacost; dmacost = 0; }
  if (cyc - last_tick >= 32) { ticktimers(cyc - last_tick); last_tick = cyc; if (sirqat && cyc >= sirqat) { sirqat = 0; sirq = true; if (sctrl & 0x1000) irq(7); } cdtick();
    if (cyc >= next_v) { next_v += VB_; gpu::odd = !gpu::odd; irq(0); } }
}

static bool in_interrupt = false;
static void dump() {
  FILE *f = fopen((outdir + "/ram.bin").c_str(), "wb"); fwrite(ram, 1, sizeof ram, f); fclose(f); f = fopen((outdir + "/vram.bin").c_str(), "wb"); fwrite(vram, 1, sizeof vram, f); fclose(f);
}
// Interrupts wait: the reference's BIOS sees to them and comes back by the program's setjmp, then it is the C's turn
static void interrupts(u32 stack) {
  if (istat & imask) cause |= 0x400; else cause &= ~0x400u;
  while ((sr & 1) && (sr & cause & 0xff00)) {
    u32 keep[34], h = hi, l = lo; memcpy(keep, r, sizeof keep); u32 p0 = pc, n0 = npc, before = sr, lv = ldv; bool s0 = nslot; int ld = ldr;
    r[29] = stack - 64; r[28] = gpval; exc(0, SENTINEL, false);
    u32 q = pc; u64 limit = cyc + 33868800; while (pc != SENTINEL) { step(); clocks(); if (cyc > limit) { fprintf(stderr, "interrupt at %08x does not come back\n", q); exit(1); } }
    if ((sr & 0x3f) != (before & 0x3f)) { u32 was = sp; sp = r[29] - 64; in_interrupt = true; interrupt_handler(); in_interrupt = false; sp = was; }
    memcpy(r, keep, sizeof keep); hi = h; lo = l; pc = p0; npc = n0; nslot = s0; ldr = ld; ldv = lv; sr = before; if (istat & imask) cause |= 0x400; else cause &= ~0x400u;
  }
}

// The reference machine goes on at AT until it comes back
static void interpret(u32 at, bool call) {
  u32 number = r[9], first = r[4], second = r[5];
  u32 p0 = pc, n0 = npc; bool s0 = nslot; u32 ra0 = r[31];
  if (call) r[31] = SENTINEL; else { epc = SENTINEL; }
  if (call) { pc = at; npc = at + 4; } nslot = false; ldr = 32; u32 was = r[29];
  u64 limit = cyc + 33868800ull * (checking ? 1 : 20);
  while (pc != SENTINEL) { if (!checking) interrupts(r[29]); step(); if (!checking) clocks(); if (checking && cyc > limit) longjmp(abandoned, 1); if (cyc > limit) { fprintf(stderr, "%08x (%x, %x) does not come back, now at %08x, sr %x, wants %x, has %x, picture %d\n", at, number, first, pc, sr, imask, istat, frameno); dump(); exit(1); } }
  (void)was; pc = p0; npc = n0; nslot = s0; if (call) r[31] = ra0; ldr = 32;
}

extern "C" { extern u32 r_a0, r_a1, r_a2, r_a3, r_v0, r_v1; }
extern "C" u64 machine_through(u32 at, u32 a0, u32 a1, u32 a2, u32 a3);
extern "C" void machine_wide(u32 at) { for (const Wide *k = wide_calls; k->at; k++) if (k->at == at) { k->call(); return; } u64 x = machine_through(at, r_a0, r_a1, r_a2, r_a3); r_v0 = FIRST(x); r_v1 = SECOND(x); }
extern "C" u64 machine_lost(u32 at) { fprintf(stderr, "unknown code at %08x\n", at); return 0; }
extern "C" void machine_exit(void) { fprintf(stderr, "the program has ended\n"); ended = 1; }
extern "C" u64 machine_through(u32 at, u32 a0, u32 a1, u32 a2, u32 a3) {
  auto k = table.find(at);
  if (k != table.end()) for (u32 i = 0; i < known_functions; i++) if (known[i].at == at) return known[i].call(a0, a1, a2, a3);
  static std::map<u32, int> odd; if (!checking && !odd[at]++) fprintf(stderr, "not translated: %08x\n", at);
  u32 keep[34]; memcpy(keep, r, sizeof keep); r[4] = a0; r[5] = a1; r[6] = a2; r[7] = a3; r[29] = sp; r[28] = gpval; interpret(at, true);
  u64 x = PAIR(r[2], r[3]); memcpy(r, keep, sizeof keep); return x;
}
extern "C" u64 machine_bios(u32 t, u32 n, u32 a0, u32 a1, u32 a2, u32 a3) {
  if (t == 0xa0 && n == 0x13) { ::wr32(a0, SENTINEL); ::wr32(a0 + 4, sp); return PAIR(0, a0); }   // an interrupt comes back to host_pass
  if (t == 0xb0 && n == 0x17) return 0;                                                            // which ends it itself
  u32 keep[34]; memcpy(keep, r, sizeof keep); r[4] = a0; r[5] = a1; r[6] = a2; r[7] = a3; r[29] = sp; r[28] = gpval; r[9] = n; r[8] = r[10] = t;
  if ((t == 0xa0 && n == 0x3c) || (t == 0xb0 && n == 0x3d)) fputc(a0 & 255, tty);
  interpret(t, true); u64 x = PAIR(r[2], r[3]); memcpy(r, keep, sizeof keep); return x;
}
static const u32 SYSCALL_AT = 0x80000fe0;
extern "C" u32 machine_syscall(u32 a0, u32 a1, u32 a2, u32 a3) {
  // the BIOS's: 1 off, 2 on; done here as an exception would
  if (a0 == 1) { u32 was = (sr & 0x401) == 0x401; sr &= ~0x401u; return was; } if (a0 == 2) sr |= 0x401; return 0;
}
// INSIDE=ADDRESS,CALL in the environment: that one check, seen from inside.  Every function's start is kept with the
// fast memory and the geometry unit, once by the original and once in C; the first difference is told
struct Inside { u32 at, a[4]; u8 scr[1024]; u32 dr[32]; }; static std::vector<Inside> inside[2]; static int insides = -1;
static void see_inside(u32 at, u32 a0, u32 a1, u32 a2, u32 a3) {
  if (insides < 0 || inside[insides].size() > 60000) return;
  Inside x; x.at = at; x.a[0] = a0; x.a[1] = a1; x.a[2] = a2; x.a[3] = a3; memcpy(x.scr, scr, 1024); for (int i = 0; i < 32; i++) x.dr[i] = i == 15 || i == 28 || i == 29 ? 0 : g.getcp2dr(0, i); inside[insides].push_back(x);
}
static void tell_inside() {
  auto &w = inside[0], &h = inside[1]; size_t i = 0, j = 0; if (getenv("STARTS")) for (int k = 0; k < atoi(getenv("STARTS")); k++) fprintf(stderr, "%4d %08x %08x %08x | %08x %08x %08x\n", k, k < w.size() ? w[k].at : 0, k < w.size() ? w[k].a[0] : 0, k < w.size() ? w[k].a[1] : 0, k < h.size() ? h[k].at : 0, k < h.size() ? h[k].a[0] : 0, k < h.size() ? h[k].a[1] : 0); std::map<u32, bool> inc; for (auto &x : h) inc[x.at] = true; int told = 0;
  while (i < w.size() && j < h.size() && told < 12) {
    if (!inc.count(w[i].at)) { i++; continue; }
    if (w[i].at != h[j].at) { size_t k = i; while (k < w.size() && k < i + 40 && w[k].at != h[j].at) k++; if (k < w.size() && w[k].at == h[j].at) i = k; }      // the original comes to starts from before them, too
    if (w[i].at != h[j].at) { fprintf(stderr, "inside: at start %zu of the original and %zu in C: %08x, not %08x; before it %08x\n", i, j, h[j].at, w[i].at, j ? h[j - 1].at : 0); return; }
    std::string s; char b[80]; static bool known_bad[256];
    for (int k = 0; k < 256; k++) { u32 x = ((u32*)w[i].scr)[k], y = ((u32*)h[j].scr)[k]; if (x != y && !known_bad[k]) { known_bad[k] = true; if (x - 0x80010000u < 0x60000) continue; snprintf(b, sizeof b, " fast %x: %08x, not %08x;", k * 4, y, x); s += b; } }
    static bool gte_bad = false; if (!gte_bad) for (int k = 0; k < 32; k++) if (w[i].dr[k] != h[j].dr[k]) { snprintf(b, sizeof b, " geometry %d: %08x, not %08x;", k, h[j].dr[k], w[i].dr[k]); s += b; gte_bad = true; }
    if (s.size()) { told++; fprintf(stderr, "inside: start %zu and %zu, %08x after %08x:%s\n", i, j, w[i].at, j ? h[j - 1].at : 0, s.c_str()); }
    i++; j++;
  }
  fprintf(stderr, "inside: the same functions up to %zu of %zu and %zu of %zu\n", i, w.size(), j, h.size());
}
extern "C" void host_enter(u32 at, u32 a0, u32 a1, u32 a2, u32 a3) { if (insides == 1) see_inside(at, a0, a1, a2, a3); if (callsleft && !in_interrupt && !checking) { u32 x[4] = {a0, a1, a2, a3}; called(at, x); } }
// Time passes; an interrupt is taken where the C allows it
static u64 run_limit = ~0ull;
extern "C" void host_pass(int n, const char *who) {
  if (checking) return;
  static const char *last[8]; static int at = 0; if (last[at & 7] != who) last[++at & 7] = who;
  cyc += n + ::wait; ::wait = 0; clocks();                       // waiting for memory counts as in the reference
  if (cyc > run_limit || frameno >= maxframes || ended) { fprintf(stderr, "ends in"); for (int k = 0; k < 8; k++) fprintf(stderr, " %s", last[(at - k) & 7] ? last[(at - k) & 7] : "-"); fprintf(stderr, ", picture %d, sr %x, wants %x, has %x\n", frameno, sr, imask, istat); dump(); fflush(0); exit(0); }
  interrupts(sp);
}

struct State { std::vector<u8> ram_, scr_; u32 r_[33], hi_, lo_, sr_, cause_, dr[32], cr[32]; u32 pc_, npc_; bool slot_; int ldr_; u32 ldv_; u64 cyc_; };
static void save(State &s) {
  s.ram_.assign(ram, ram + sizeof ram); s.scr_.assign(scr, scr + sizeof scr); memcpy(s.r_, r, sizeof r); s.hi_ = hi; s.lo_ = lo; s.sr_ = sr; s.cause_ = cause;
  for (int i = 0; i < 32; i++) { s.dr[i] = g.getcp2dr(0, i); s.cr[i] = g.getcp2cr(0, i); } s.pc_ = pc; s.npc_ = npc; s.slot_ = nslot; s.ldr_ = ldr; s.ldv_ = ldv; s.cyc_ = cyc;
}
static u32 raw_dr[32], raw_cr[32];
static void restore(const State &s, const gte &unit) {
  memcpy(ram, s.ram_.data(), sizeof ram); memcpy(scr, s.scr_.data(), sizeof scr); memcpy(r, s.r_, sizeof r); hi = s.hi_; lo = s.lo_; sr = s.sr_; cause = s.cause_; g = unit;
  pc = s.pc_; npc = s.npc_; nslot = s.slot_; ldr = s.ldr_; ldv = s.ldv_; cyc = s.cyc_;
}

struct Tally { u64 calls = 0, done = 0, bad = 0, hardware = 0, longer = 0; }; static std::map<u32, Tally> tally;
static u32 every = 64;
static void check(const HostKnown *f) {
  static State before, want, got; Tally &t = tally[f->at]; checking = true; bool on = sr & 1;
  save(before); gte unit = g; sr &= ~1u; u32 back = r[31], stack = r[29]; bool io = false; u64 n = 0;
  static const u32 in_at = getenv("INSIDE") ? strtoul(getenv("INSIDE"), 0, 16) : 0; static const u64 in_call = in_at && strchr(getenv("INSIDE"), ',') ? atoi(strchr(getenv("INSIDE"), ',') + 1) : 1;
  bool look = f->at == in_at && t.calls == in_call; if (look) insides = 0;
  while (!(pc == back && r[29] == stack && n)) {
    if (insides == 0 && !nslot && table.count(pc)) { u32 lr = ldr < 32 ? ldr : 0, lv = lr ? r[lr] : 0; if (lr) r[lr] = ldv; see_inside(pc, r[4], r[5], r[6], r[7]); if (lr) r[lr] = lv; }
    step(); n++; io |= madeio;
    if (io || n > 3000000) break;
  }
  if (io || n > 3000000) {                              // cannot be done twice: it goes on as the reference has it
    (io ? t.hardware : t.longer)++; checking = false;
    if (!io) restore(before, unit);
    if (on) sr |= 1;
    return;
  }
  if (ldr < 32) { r[ldr] = ldv; ldr = 32; r[0] = 0; }
  save(want); gte done = g; restore(before, unit); sr &= ~1u; if (ldr < 32) { r[ldr] = ldv; ldr = 32; r[0] = 0; }
  sp = r[29]; u32 x[34]; memcpy(x, r, 33 * 4); x[32] = hi; x[33] = lo; u64 low = wrong_low;
  if (setjmp(abandoned)) { t.longer++; restore(before, unit); checking = false; if (on) sr |= 1; return; }
  if (look) insides = 1;
  f->call(x); save(got); t.done++;
  if (look) { insides = -1; tell_inside(); }
  std::string text; char b[200]; auto differ = [&](const char *what, u32 a, u32 w, u32 h) { snprintf(b, sizeof b, " %s %x: %08x, not %08x;", what, a, h, w); if (text.size() < 600) text += b; };
  for (int i = 1; i < 32; i++) if ((f->gives >> i & 1) && x[i] != want.r_[i]) differ("register", i, want.r_[i], x[i]);
  if (sp != want.r_[29]) differ("register", 29, want.r_[29], sp);
  if (memcmp(ram, want.ram_.data(), sizeof ram)) { u32 top = stack & 0x1ffffc; for (u32 a = 0; a < sizeof ram; a += 4) { if (a < top && a >= top - 0x3000 && (stack >> 20 & 0xfff) != 0x1f8) continue; if (memcmp(ram + a, &want.ram_[a], 4)) differ("memory", a, *(u32*)&want.ram_[a], *(u32*)(ram + a)); } }
  if (memcmp(scr, want.scr_.data(), sizeof scr)) for (u32 a = 0; a < sizeof scr; a += 4) if (memcmp(scr + a, &want.scr_[a], 4)) differ("scratch", a, *(u32*)&want.scr_[a], *(u32*)(scr + a));
  for (int i = 0; i < 32; i++) { if (got.dr[i] != want.dr[i]) differ("geometry", i, want.dr[i], got.dr[i]); if (got.cr[i] != want.cr[i]) differ("control", i, want.cr[i], got.cr[i]); }
  if (low != wrong_low) text += " alignment;";
  if (text.size() && t.bad++ < 2) fprintf(stderr, "%s, call %llu, picture %d:%s\n", f->name, (unsigned long long)t.calls, frameno, text.c_str());
  restore(want, done); sr = want.sr_ & ~1u; if (on) sr |= 1; checking = false;
}

int main(int c, char **v) {
  if (!strcmp(v[1], "at")) {                            // one function on a kept memory: host at RAM.BIN ADDRESS A0 A1 A2 A3
    FILE *f = fopen(v[2], "rb"); fread(ram, 1, sizeof ram, f); fclose(f); for (const HostKnown *k = host_known; k->at; k++) table[k->at] = k;
    pc = strtoul(v[3], 0, 16); npc = pc + 4; for (int i = 4; i < c && i < 8; i++) r[i] = strtoul(v[i], 0, 16); r[31] = SENTINEL; r[29] = 0x801fff00; gpval = r[28] = program_gp;
    setvbuf(stderr, 0, _IONBF, 0); const HostKnown *k = table[pc]; check(k); Tally &t = tally[k->at]; fprintf(stderr, "compared %llu, wrong %llu, too long for the original %llu\n", (unsigned long long)t.done, (unsigned long long)t.bad, (unsigned long long)t.longer); return 0;
  }
  bool checks = !strcmp(v[1], "check"); int first = 2; if (checks) every = atoi(v[first++]);
  c -= first - 1; v += first - 1;
  FILE *f = fopen(v[1], "rb"); fread(bios, 1, sizeof bios, f); fclose(f); f = fopen(v[2], "rb"); static u8 exe[4 << 20]; size_t n = fread(exe, 1, sizeof exe, f); fclose(f);
  outdir = v[3]; maxframes = atoi(v[4]); flog = fopen((outdir + "/log.txt").c_str(), "w"); dumpfrom = 1 << 30;
  auto list = [](char *p, auto each) { while (*p) { each(p); if (*p == ',') p++; } };
  for (int i = 5; i < c; i++) {
    if (!strncmp(v[i], "pad=", 4)) list(v[i] + 4, [](char *&p) { PadEv e; e.f = strtol(p, &p, 10); p++; e.v = 0xffff ^ (u16)strtol(p, &p, 16); padev.push_back(e); });
    if (!strncmp(v[i], "args=", 5)) list(v[i] + 5, [](char *&p) { args.push_back(strtol(p, &p, 10)); });
    if (!strncmp(v[i], "poke=", 5)) list(v[i] + 5, [](char *&p) { Poke e; e.f = strtol(p, &p, 10); e.to = *p == '-' ? strtol(p + 1, &p, 10) : 1 << 30; p++; e.a = strtoul(p, &p, 16); p++; e.v = strtoul(p, &p, 16); pokes.push_back(e); });
    if (!strncmp(v[i], "cd=", 3)) { cdf = fopen(v[i] + 3, "rb"); cdlog = fopen((outdir + "/cd.log").c_str(), "w"); }
    if (!strncmp(v[i], "tracks=", 7)) { list(v[i] + 7, [](char *&p) { trk[++ntrk] = strtoul(p, &p, 10); }); ntrk--; }
    if (!strncmp(v[i], "calls=", 6)) callsto(v[i] + 6, outdir + "/calls.bin");
    if (!strcmp(v[i], "stop")) callstop = true;
    if (!strncmp(v[i], "seconds=", 8)) seconds = atoi(v[i] + 8);
    if (!strncmp(v[i], "rows=", 5)) rows = atoi(v[i] + 5);
    if (!strncmp(v[i], "from=", 5)) dumpfrom = atoi(v[i] + 5);
  }
  for (const HostKnown *k = host_known; k->at; k++) table[k->at] = k;
  pc = 0xbfc00000; npc = pc + 4; sr = 0x400000; u64 limit = 33868800ull * seconds; srand(1);
  u32 entry = 0;
  while (frameno < maxframes && cyc < limit && !ended) {
    if (!loaded && pc == 0x80030000) {
      u32 e = *(u32*)(exe + 16), gp = *(u32*)(exe + 20), ta = *(u32*)(exe + 24), ts = *(u32*)(exe + 28), s = *(u32*)(exe + 48);
      memcpy(ram + (ta & 0x1fffff), exe + 2048, std::min<size_t>(ts, n - 2048)); memset(r, 0, sizeof r); if (s >> 20 != 0x801 && s >> 20 != 0x800) s = 0x801ffff0;
      r[28] = gp; r[29] = r[30] = s; r[4] = args.size(); r[5] = 0; if (args.size()) { r[29] = r[30] = s = (s - 4 * args.size() - 32) & ~7u; r[5] = s + 24; memcpy(ram + (r[5] & 0x1fffff), args.data(), 4 * args.size()); }
      pc = entry = e; npc = pc + 4; nslot = false; ldr = 32; loaded = true; gpval = program_gp;
      if (!checks) { run_limit = limit; sp = r[29]; auto k = table.find(e); u32 x[34]; memcpy(x, r, 33 * 4); k->second->call(x); fprintf(stderr, "the program has ended\n"); break; }
    }
    if (checks && loaded && !nslot && pc != entry) {
      auto k = table.find(pc);
      if (k != table.end()) { Tally &t = tally[pc]; t.calls++; gpval = r[28]; if (t.longer < 2 && t.hardware < 5 && (t.calls <= 20 || rand() % every == 0)) { check(k->second); clocks(); continue; } }
    }
    step(); clocks();
  }
  if (checks) {
    u64 done = 0, bad = 0, functions = 0, wrong = 0, hard = 0;
    for (auto &t : tally) { done += t.second.done; bad += t.second.bad; functions += t.second.done > 0; wrong += t.second.bad > 0; hard += !t.second.done; }
    fprintf(stderr, "\n%llu functions compared in %llu calls: %llu calls of %llu functions differ; %llu functions called only with hardware or for long; picture %d\n",
            (unsigned long long)functions, (unsigned long long)done, (unsigned long long)bad, (unsigned long long)wrong, (unsigned long long)hard, frameno);
    fprintf(stderr, "wrong last bits: %llu\n", (unsigned long long)wrong_low);
  }
  return 0;
}
