// The Falcon's runtime on a PC: runtime/kernel.c and hardware.c with the C that translate.py made of a program.
// Pictures come from the reference's graphics unit, so that they can be compared with the original's.
//   port_host EXE OUTDIR PICTURES options as for psx.cpp
#define main psx_main
#include "../ps1ref/psx.cpp"
#undef main
#include "runtime/system.h"
#include <set>
#include <unordered_map>
extern "C" { u32 sp; extern const u32 program_gp; extern const struct HostKnown { u32 at; void (*call)(u32*); u32 gives; const char *name; } host_known[]; }
extern "C" u16 own_vram[512][1024];
static const u64 TICK = 680688 / 4;
static u64 next_tick = TICK, limit_; static u32 ticks_;
static u32 calls_[2][64][3], calls_n[2]; extern "C" void sound_tick(u32); extern "C" void sound_feed(void); extern "C" volatile u32 sound_runs; extern "C" u32 in_interrupt;
extern "C" { static void last_calls(); }
static void finish(const char *why) {
  last_calls();
  fprintf(stderr, "%s at picture %d, %.1f s; sr %x, wants %x, has %x\n", why, frameno, cyc / 33868800., status_register, i_mask, i_stat);
  FILE *f = fopen((outdir + "/ram.bin").c_str(), "wb"); fwrite(ram, 1, sizeof ram, f); fclose(f); f = fopen((outdir + "/vram.bin").c_str(), "wb"); fwrite(vram, 1, sizeof vram, f); fclose(f); f = fopen((outdir + "/own_vram.bin").c_str(), "wb"); fwrite(own_vram, 1, sizeof own_vram, f); fclose(f); fflush(0); exit(0);
}
static std::map<std::string, int> said;
extern "C" {
void host_say(const char *what, u32 a, u32 b) { char t[200]; snprintf(t, sizeof t, "%s %x (%x)", what, a, b); if (said[t]++ < 30) fprintf(stderr, "picture %d: %s\n", frameno, t); }
static void trouble(const char *what, u32 a, u32 b);
static u8 *memory(u32 a, bool write = false) { u32 p = a & 0x1fffffff; if (p < 0x200000) { if (p < 0x10000 && !(p >= 0x8000 && p < 0xc000)) write ? trouble("WRITES low memory", a, 0) : host_say("reads low memory", a, 0); return ram + p; } if (p >= 0x1f800000 && p < 0x1f800400) return scr + (p & 1023); return 0; }
static void last_calls() { if (getenv("CALLS")) for (int i = atoi(getenv("CALLS")); i > 0; i--) { auto &c = calls_[0][calls_n[0] - i & 63], &d = calls_[1][calls_n[1] - i & 63]; fprintf(stderr, "  %08x(%x, %x)   in interrupts: %08x\n", c[0], c[1], c[2], d[0]); } }
static FILE *drive_file() { static FILE *f = getenv("DRIVE") ? fopen((outdir + "/drive.txt").c_str(), "w") : 0; return f; }
void host_transfer(u32 at, u32 n, u32 sector) { if (drive_file()) fprintf(drive_file(), "to %08x words %u sector %u\n", at, n, sector); }
void host_drive(u32 now, u32 c, u32 first, u32 sector) { FILE *f = drive_file(); if (f) fprintf(f, "picture %d, tick %u: %02x %02x, sector %u\n", frameno, now, c, first, sector); }	// DRIVE=1: all commands to it
extern "C" void machine_exit(void);
static void *came_from;						// who asked for memory
static void trouble(const char *what, u32 a, u32 b) { static int n; if (!n++ && getenv("CALLS")) { last_calls(); fprintf(stderr, "  from %p, machine_exit is at %p\n", came_from, (void*)machine_exit); } host_say(what, a, b); }
static u32 strange(u32 a) { trouble("no memory at", a, 0); return 0; }
static bool io(u32 a) { u32 p = a & 0x1fffffff; return p >= 0x1f801000u && p < 0x1f803000u; }
u32 host_rd32(u32 a) { came_from = __builtin_return_address(0); ::wait += 4; if (io(a)) return io_read(a, 4); u8 *m = memory(a); return m ? *(u32*)m : strange(a); }
u32 host_rd16(u32 a) { came_from = __builtin_return_address(0); ::wait += 4; if (io(a)) return io_read(a, 2); u8 *m = memory(a); return m ? *(u16*)m : strange(a); }
u32 host_rd8(u32 a) { came_from = __builtin_return_address(0); ::wait += 4; if (io(a)) return io_read(a, 1); u8 *m = memory(a); return m ? *m : strange(a); }
void host_wr32(u32 a, u32 v) { came_from = __builtin_return_address(0); if (io(a)) { io_write(a, v, 4); return; } u8 *m = memory(a, true); if (m) *(u32*)m = v; else strange(a); }
void host_wr16(u32 a, u32 v) { came_from = __builtin_return_address(0); if (io(a)) { io_write(a, v, 2); return; } u8 *m = memory(a, true); if (m) *(u16*)m = v; else strange(a); }
void host_wr8(u32 a, u32 v) { came_from = __builtin_return_address(0); if (io(a)) { io_write(a, v, 1); return; } u8 *m = memory(a, true); if (m) *m = v; else strange(a); }
u32 host_at(u32 a, u32 low, const char *file, int line) { static std::set<std::pair<const char*, int>> said; if ((a & 3) != low && said.insert({file, line}).second) fprintf(stderr, "%s:%d: %08x is not at %u of 4\n", file, line, a, low); return a; }
u32 host_any(u32 a) { u32 v = 0; for (int k = 0; k < 4; k++) v |= host_rd8(a + k) << 8 * k; return v; }
void host_any_set(u32 a, u32 v) { for (int k = 0; k < 4; k++) host_wr8(a + k, v >> 8 * k & 255); }
u32 host_lwl(u32 a, u32 t) { u32 w = host_rd32(a & ~3u); int k = (a & 3) * 8; return t & 0x00ffffffu >> k | w << (24 - k); }
u32 host_lwr(u32 a, u32 t) { u32 w = host_rd32(a & ~3u); int k = (a & 3) * 8; return k ? t & 0xffffffffu << (32 - k) | w >> k : w; }
void host_swl(u32 a, u32 t) { int k = (a & 3) * 8; u32 w = host_rd32(a & ~3u); host_wr32(a & ~3u, w & (k == 24 ? 0 : 0xffffff00u << k) | t >> (24 - k)); }
void host_swr(u32 a, u32 t) { int k = (a & 3) * 8; u32 w = host_rd32(a & ~3u); host_wr32(a & ~3u, w & (k ? (1u << k) - 1 : 0) | t << k); }
void host_gte(u32 op) { g.docop2(0, op); }
u32 host_gte_get(u32 n) { return g.getcp2dr(0, n); } void host_gte_set(u32 n, u32 v) { g.setcp2dr(0, n, v); }
u32 host_gte_control(u32 n) { return g.getcp2cr(0, n); } void host_gte_set_control(u32 n, u32 v) { g.setcp2cr(0, n, v); }

void host_text(u32 at, u32 n) { static FILE *f = fopen((outdir + "/text.txt").c_str(), "wb"); fwrite(ram + (at & 0x1fffff), 1, n, f); fflush(f); }
extern u32 r_a0, r_a1, r_a2, r_a3, r_v0, r_v1;
static void *wide_from;
u64 machine_through(u32 at, u32 a0, u32 a1, u32 a2, u32 a3) {
  static std::unordered_map<u32, Shape> table; if (table.empty()) for (u32 i = 0; i < known_functions; i++) table[known[i].at] = known[i].call;
  auto k = table.find(at); if (k != table.end()) return k->second(a0, a1, a2, a3);
  if (at - 0x80008000u < 0x2000) return 0;		/* the BIOS's own, which programs find by its tables */
  if (!wide_from) came_from = __builtin_return_address(0); else came_from = wide_from; trouble("not translated", at, a0); return 0;
}
void machine_wide(u32 at) { static std::unordered_map<u32, void (*)()> table; if (table.empty()) for (const Wide *k = wide_calls; k->at; k++) table[k->at] = k->call; auto k = table.find(at); if (k != table.end()) k->second(); else { wide_from = __builtin_return_address(0); u64 x = machine_through(at, r_a0, r_a1, r_a2, r_a3); r_v0 = FIRST(x); r_v1 = SECOND(x); wide_from = 0; } }
u64 machine_lost(u32 at) { host_say("unknown code", at, *(u32*)(ram + (at & 0x1ffffc))); return 0; }
// The program's threads (kernel.c)
void thread_begin(void); static void *now_runs;
#ifdef _WIN32							// not windows.h, whose names are in the way
__declspec(dllimport) void *__stdcall ConvertThreadToFiber(void*); __declspec(dllimport) void *__stdcall CreateFiber(size_t, void (__stdcall*)(void*), void*); __declspec(dllimport) void __stdcall SwitchToFiber(void*);
static void __stdcall fibre(void*) { thread_begin(); }
void *thread_new(u32, u32) { if (!now_runs) now_runs = ConvertThreadToFiber(0); return CreateFiber(1 << 20, fibre, 0); }
void thread_switch(void **leaves, void *to) { *leaves = now_runs; now_runs = to; SwitchToFiber(to); }
#else
#include <ucontext.h>
void *thread_new(u32, u32) { ucontext_t *c = new ucontext_t; getcontext(c); c->uc_stack.ss_sp = malloc(1 << 20); c->uc_stack.ss_size = 1 << 20; makecontext(c, thread_begin, 0); return c; }
void thread_switch(void **leaves, void *to) { ucontext_t *was = (ucontext_t*)now_runs; if (!was) was = new ucontext_t; *leaves = was; now_runs = to; swapcontext(was, (ucontext_t*)to); }
#endif
extern u32 in_interrupt;
static void watched(u32 at, u32 a0, u32 a1, u32 a2, u32 a3) {	/* WATCH=address,...: these functions' arguments */
  static std::vector<u32> w; static bool read = false;
  if (!read) { read = true; for (const char *e = getenv("WATCH"); e && *e;) { char *p; w.push_back(strtoul(e, &p, 16)); e = *p ? p + 1 : p; } }
  for (u32 x : w) if (x == at) printf("%d %08x(%08x, %08x, %08x, %08x)\n", frameno, at, a0, a1, a2, a3);
}
void host_enter(u32 at, u32 a0, u32 a1, u32 a2, u32 a3) { watched(at, a0, a1, a2, a3); if (callsleft && !in_interrupt) { u32 x[4] = {a0, a1, a2, a3}; called(at, x); if (!callsleft) finish("so many calls"); } int k = in_interrupt != 0; if (!calls_n[k] || calls_[k][calls_n[k] - 1 & 63][0] != at) calls_n[k]++; auto &c = calls_[k][calls_n[k] - 1 & 63]; c[0] = at; c[1] = a0; c[2] = a1; if (sp - 0x80010000u >= 0x1f0000 && sp - 0x1f800000u > 1024) host_say("odd stack", at, sp); }
int host_draws(void) {						// ALWAYS=address,...: those are not left out
  static std::vector<u32> w; static bool read = false; u32 at = calls_[in_interrupt != 0][calls_n[in_interrupt != 0] - 1 & 63][0];
  if (!read) { read = true; for (const char *e = getenv("ALWAYS"); e && *e;) { char *p; w.push_back(strtoul(e, &p, 16)); e = *p ? p + 1 : p; } }
  for (u32 x : w) if (x == at) return 0;
  step_draws = 1; return step_skips;
}
void machine_exit(void) { finish("the program has ended"); }
u32 machine_time(void) { return ticks_; }
static int even = 0;						// with even=N each step takes at least N blanks, however much of it is left out, and the clock is no finer than ticks
u32 machine_fine(void) { return even ? ticks_ * 665 : (u32)(cyc >> 8); }
static bool within = false;
static void time_goes_on() {
  while (cyc >= next_tick) { next_tick += TICK; ticks_++; hardware_tick(ticks_); sound_tick(ticks_); sound_feed(); if (!(ticks_ & 3)) { gpu::odd = !gpu::odd; padclock(); pad_buttons = padstate; hardware_vblank(); if (idle && cyc - gpu::dumped >= idle * 680688) gpu::dump(); } }
  if (cyc > limit_ || frameno >= maxframes) finish("stopped");
  deliver_interrupts();
}
void host_pass(int n, const char*) { cyc += (n + ::wait) * (u64)slow; ::wait = 0; time_goes_on(); }
void host_step(void) { static u64 last; static int k; static FILE *f; static int from, to; k++; if (k == 1 && getenv("STEPS_RAM")) sscanf(getenv("STEPS_RAM"), "%d,%d", &from, &to); if (k >= from && k < to) { if (!f) f = fopen((outdir + "/steps.bin").c_str(), "wb"); fwrite(ram, 1, sizeof ram, f); fwrite(&frameno, 4, 1, f); fwrite(&ticks_, 4, 1, f); } last += even * 4 * TICK; if (cyc > last) last = (cyc / TICK / 4 + 1) * 4 * TICK; while (even && cyc < last) { cyc += 1000; time_goes_on(); } }
void interrupt_exit(void) {}

// The graphics unit: the reference's, and with the option "own" gpu.c beside it, whose surfaces are drawn as the DSP does
void own_gpu_word(u32); void own_gpu_words(u32, u32, u32); void own_gpu_list(u32); void own_gpu_control(u32); void own_gpu_vblank(void); void own_gpu_start(void); u32 own_gpu_status(void); u32 own_gpu_read(void);
static bool own = false;
void gpu_word(u32 w) { gpu::gp0(w); if (own) own_gpu_word(w); }
void gpu_words(u32 at, u32 n, u32) { if (own) own_gpu_words(at, n, 0); for (; n; n--, at += 4) gpu::gp0(*(u32*)(ram + (at & 0x1ffffc))); cyc += n; }
void gpu_fetch(u32 at, u32 n) { for (; n; n--, at += 4) { if (own) own_gpu_read(); *(u32*)(ram + (at & 0x1ffffc)) = gpu::read(); } }
void gpu_list(u32 at) { if (own) own_gpu_list(at); u32 p = at & 0x1ffffc; int guard = 0; for (;;) { u32 h = *(u32*)(ram + p), n = h >> 24; for (u32 i = 0; i < n; i++) gpu::gp0(*(u32*)(ram + ((p + 4 + 4 * i) & 0x1ffffc))); cyc += n + 1; if ((h & 0x800000) || ++guard > 200000) break; p = h & 0x1ffffc; } gpu::busy = 0; }
void gpu_control(u32 w) { gpu::gp1(w); if (own) own_gpu_control(w); }
u32 gpu_read(void) { if (own) own_gpu_read(); return gpu::read(); } u32 gpu_status(void) { ::wait += 16; if (own) own_gpu_status(); return gpu::status(); }
void gpu_vblank(void) { if (own) own_gpu_vblank(); }

static u32 page_loads, texels;
void gpu_trace(const char *what, u32 a, u32 b, u32 c, u32 d) {
  if (what && !strcmp(what, "page loaded")) page_loads++; if (what && !strcmp(what, "unpacked")) texels += ((b & 255) - (a & 255) + 1) * ((b >> 8) - (a >> 8) + 1);
  static int f = -1, t; static int prims; if (f < 0) { f = 0; const char *e = getenv("TRACE"); if (e) sscanf(e, "%d,%d", &f, &t); }
  if (frameno < f || frameno > t || !f) return; if (!what) { prims++; return; }
  if (prims) fprintf(stderr, "%d:   %d primitives\n", frameno, prims); prims = 0; fprintf(stderr, "%d: %s %d,%d %dx%d\n", frameno, what, a, b, c, d);
}
#define OWN_GPU_H
#include "runtime/gpu.h"
u32 gpu_width(void);
u16 store[12288 + 256][256];
static u16 pages4[PAGES][256][256]; static FILE *pages, *surfaces;
u16 *page_memory(u32 n) { return pages4[n][0]; }
static int each = 0; static FILE *marks;
// Our page and the reference's picture side by side in pages.bin (one in EACH), and how far they are apart in pages.txt
void page_show(u32 shown) {
  u16 (*own_page)[256] = pages4[shown]; if (!each) return;
  static u16 there[256][256]; int w = gpu_width(), h = (gpu::vr >> 10 & 1023) - (gpu::vr & 1023); if (h > 256) h = 256; if (h < 16) h = 240; int top = (256 - h) / 2; long far = 0, sum = 0;
  int two = (gpu::mode & 0x24) == 0x24, three = gpu::mode >> 4 & 1;	/* 480 lines, of which our page has every second one; three bytes a pixel */
  for (int y = 0; y < 256; y++) for (int x = 0; x < 256; x++) {
    u32 c = 0, d = own_page[y][x], at = (2 * x + 1) * w / 512;
    if (y >= top && y < top + h) {
      const u16 *line = vram[((gpu::dispstart >> 10 & 511) + ((y - top) << two)) & 511]; u32 from = gpu::dispstart & 1023;
      if (three) { const u8 *q = (const u8*)(line + from) + 3 * at; c = q[0] >> 3 | (q[1] >> 3) << 5 | (q[2] >> 3) << 10; } else c = line[(from + at) & 1023];
    }
    there[y][x] = (c & 31) << 11 | (c & 0x3e0) << 1 | (c >> 10 & 31);
    int k = abs(int(c & 31) - int(d >> 11)) + abs(int(c >> 5 & 31) - int(d >> 6 & 31)) + abs(int(c >> 10 & 31) - int(d & 31)); sum += k; if (k > 12) far++;
  }
  if (!marks) marks = fopen((outdir + "/pages.txt").c_str(), "w"); fprintf(marks, "%d %.2f %.2f\n", frameno, far / 655.36, sum / 65536. / 3 * 8); fflush(marks);
  if (frameno % each) return; if (!pages) pages = fopen((outdir + "/pages.bin").c_str(), "wb"); fwrite(&frameno, 4, 1, pages); fwrite(own_page, 2, 65536, pages); fwrite(there, 2, 65536, pages);
}
struct Run { u16 x, y; u32 colour; }; static int edge[4];
static void triangle(const Quad &q, int a, int b, int c, std::vector<Run> &out, bool keep, const bool *hidden) {
  double shift = (q.code >> 3 & 255) / 16.;
  int ax = q.at[2 * a] - 15, ay = q.at[2 * a + 1] / 16, bx = q.at[2 * b] - 15, by = q.at[2 * b + 1] / 16, cx = q.at[2 * c] - 15, cy = q.at[2 * c + 1] / 16; double area = double(bx - ax) * (cy - ay) - double(cx - ax) * (by - ay); if (!area) return;
  auto U = [&](int k) { return (q.uv[k] >> 8) + .5; }; auto V = [&](int k) { return (q.uv[k] & 255) + .5; }; const u16 *t = texture_at[q.texture & 0x7fff];
  int top = std::max(edge[1], std::min(ay, std::min(by, cy))), bottom = std::min(edge[3], std::max(ay, std::max(by, cy)));
  for (int y = top; y < bottom; y++) {
    double l = 1e9, r = -1e9; int e[3][4] = {{ax, ay, bx, by}, {bx, by, cx, cy}, {cx, cy, ax, ay}};
    for (auto &k : e) { if (k[1] == k[3]) continue; int lo = std::min(k[1], k[3]), hi = std::max(k[1], k[3]); if (y < lo || y >= hi) continue; double x = k[0] + double(k[2] - k[0]) * (y - k[1]) / (k[3] - k[1]); l = std::min(l, x); r = std::max(r, x); }
    int x0 = std::max(edge[0], (int)ceil(l / 16 - 1e-9)), x1 = std::min(edge[2], (int)ceil(r / 16 - 1e-9));
    for (int x = x0; x < x1; x++) {
      if (hidden[y * 256 + x]) continue;
      double at = x * 16 - shift, wb = ((at - ax) * (cy - ay) - double(cx - ax) * (y - ay)) / area, wc = (double(bx - ax) * (y - ay) - (at - ax) * (by - ay)) / area;
      int u = (int)floor(U(a) + wb * (U(b) - U(a)) + wc * (U(c) - U(a))), v = (int)floor(V(a) + wb * (V(b) - V(a)) + wc * (V(c) - V(a)));
      out.push_back({(u16)x, (u16)y, t[(v & 255) << 8 | (u & 255)]});
    }
  }
}
void picture_draw(u16 *to, const Quad *q, u32 n) {
  u16 (*page)[256] = (u16(*)[256])to; edge[0] = edge[1] = 0; edge[2] = edge[3] = 256;
  static bool hidden[65536]; memset(hidden, 0, sizeof hidden); std::vector<std::pair<int, std::vector<Run>>> late; u32 mixed = 0, kinds[8] = {}, solid = 0;
  for (u32 i = n; i--;) for (int second = 1; second >= 0; second--) {
    if (q[i].code & 0x4000) { for (int k = 0; k < 4; k++) edge[k] = std::max(0, std::min(256, (int)q[i].at[k])); break; }
    if (!(q[i].code >> (12 + second) & 1)) continue; std::vector<Run> r; bool wait = q[i].code & 0x800; second ? triangle(q[i], 1, 3, 2, r, wait, hidden) : triangle(q[i], 0, 1, 2, r, wait, hidden);
    if (wait) { mixed += r.size(); kinds[q[i].code & 7] += r.size(); late.push_back({q[i].code & 7, r}); } else for (auto &p : r) { solid++; page[p.y][p.x] = p.colour; hidden[p.y * 256 + p.x] = true; }
  }
  for (size_t i = late.size(); i--;) for (auto &p : late[i].second) {
    u16 &d = page[p.y][p.x]; u32 c = p.colour; int k = late[i].first; if (!c && k != 4) continue;
    auto sat = [](u32 a, u32 b) { u32 r = (a >> 11) + (b >> 11), g = (a >> 5 & 63) + (b >> 5 & 63), l = (a & 31) + (b & 31); return std::min(r, 31u) << 11 | std::min(g, 63u) << 5 | std::min(l, 31u); };
    if (k == 0) d = c; else if (k == 1 || k == 4) d = (d >> 1 & 0x7bef) + c; else if (k == 2) d = sat(d, c); else d = ~sat(~d & 0xffff, c);
  }
  static int show = getenv("SURFACES") ? atoi(getenv("SURFACES")) : -9; if (frameno == show) for (u32 i = 0; i < n; i++) fprintf(stderr, "%u: code %04x texture %04x kind %d  %d,%d %d,%d %d,%d %d,%d  uv %04x %04x %04x %04x\n", i, q[i].code, q[i].texture, q[i].code & 7, q[i].at[0] / 16, q[i].at[1] / 16, q[i].at[2] / 16, q[i].at[3] / 16, q[i].at[4] / 16, q[i].at[5] / 16, q[i].at[6] / 16, q[i].at[7] / 16, q[i].uv[0], q[i].uv[1], q[i].uv[2], q[i].uv[3]);
  if (!surfaces) surfaces = fopen((outdir + "/surfaces.txt").c_str(), "w"); fprintf(surfaces, "%d %u %u  %u: %u %u %u %u %u  %u %u %u\n", frameno, n, mixed, solid, kinds[0], kinds[1], kinds[2], kinds[3], kinds[4], gpu_width(), page_loads, texels); page_loads = texels = 0;
}

// The sound unit: sound.c, and with SOUND=1 what it makes (sound.raw, one channel, 49,170 Hz / SOUND_FRAMES) and what the program has told it, for ../ps1ref/spu.c (spu.log)
u32 own_spu_read(u32 a); void own_spu_write(u32 a, u32 v); void own_spu_put(u32 at, u32 n); void spu_get(u32 at, u32 n); void sound_tick(u32 time); void sound_start(void); void sound_feed(void); void sound_room(u8 *at, u32 n);
u32 music_first, music_sectors, disc_streams, disc_stream[1000][6]; char music_name[300]; static u32 spu_place; static bool loud = getenv("SOUND");
static void spu_says(u32 a, u32 v) { static FILE *f = loud ? fopen((outdir + "/spu.log").c_str(), "wb") : 0; if (!f) return; u32 m[3] = {(u32)(cyc >> 8), a, v}; fwrite(m, 4, 3, f); }
void host_sound(const s16 *mix, u32 n) { static FILE *f = loud ? fopen((outdir + "/sound.raw").c_str(), "wb") : 0; if (!f) return; for (; n; n--) { s16 w = std::max(-32768, std::min(32767, *mix++ * 2)); fwrite(&w, 2, 1, f); } }
s32 file_read(const char *name, u32 from, void *at, u32 n) { FILE *f = fopen(name, "rb"); if (!f) return -1; fseek(f, from, 0); n = fread(at, 1, n, f); fclose(f); return n; }
u32 spu_read(u32 a) { return own_spu_read(a); }
void spu_write(u32 a, u32 v) { spu_says(a & 0xfff, v & 0xffff); if ((a & 0x3fe) == 0x1a6) spu_place = v * 8; if ((a & 0x3fe) == 0x1a8) { static u16 half; if (spu_place & 2) spu_says(0x80000 | spu_place / 4 & 0x9ffff, v << 16 | half); else half = v; spu_place += 2; } if ((a & 0x3fe) == 0x1aa && (v & 0x40)) host_say("wants the sound's interrupt", v, spureg[0x1a4 / 2]); if ((a & 0x3fc) == 0x194 && v) host_say("noise", a & 2, v); if ((a & 0x3fc) == 0x190 && v) host_say("voices bend", a & 2, v); if ((a & 0x3ff) < 0x180 && !(a & 12) && (v & 0x8000)) host_say("moving volume", 0, v); spureg[(a & 0x3ff) / 2] = v; own_spu_write(a, v); }
void spu_put(u32 at, u32 n) { if (loud) { fprintf(stderr, "picture %d: %u words to %x of the sound's memory%s\n", frameno, n, spu_place, in_interrupt ? " in an interrupt" : ""); for (u32 i = 0; i < n; i++) spu_says(0x80000 | (spu_place / 4 + i & 0x1ffff), *(u32*)(ram + (at + 4 * i & 0x1ffffc))); } spu_place += 4 * n; own_spu_put(at, n); }
void own_sound_track(u32 a, u32 b); void own_sound_silence(void);
void sound_track(u32 a, u32 b) { fprintf(stderr, "picture %d: plays %u to %u\n", frameno, a, b); own_sound_track(a, b); } void sound_silence(void) { own_sound_silence(); }
u32 disc_has(u32) { return 1; }
const u8 *disc_sector(u32 n) { static u8 s[2352]; static std::map<u32, int> asked; static FILE *list = fopen((outdir + "/sectors.txt").c_str(), "w"); if (!asked[n]++) { fprintf(list, "%u\n", n); fflush(list); } fseek(cdf, n * 2352L, 0); return fread(s, 1, 2352, cdf) == 2352 ? s : 0; }
}

static std::vector<std::pair<u32, std::string>> others;
extern "C" u32 program_exec(u32 h, u32 count, u32 arguments) {
  last_calls();
  u32 from = LW(h), s = LW(h + 32) + LW(h + 36);
  for (auto &o : others) if (o.first == from) {
    static u8 exe[4 << 20]; FILE *f = fopen(o.second.c_str(), "rb"); size_t n = fread(exe, 1, sizeof exe, f); fclose(f); u32 at = *(u32*)(exe + 24);
    fprintf(stderr, "picture %d: starts the program of %08x\n", frameno, from); memcpy(ram + (at & 0x1fffff), exe + 2048, n - 2048); sp = s ? s : *(u32*)(exe + 48);
    machine_through(*(u32*)(exe + 16), count, arguments, 0, 0); finish("the program has returned");
  }
  host_say("another program", from, 0); return 0;
}

int main(int c, char **v) {
  static u8 exe[4 << 20]; FILE *f = fopen(v[1], "rb"); size_t n = fread(exe, 1, sizeof exe, f); fclose(f);
  outdir = v[2]; maxframes = atoi(v[3]); flog = fopen((outdir + "/log.txt").c_str(), "w"); dumpfrom = 1 << 30; seconds = 400;
  auto list = [](char *p, auto each) { while (*p) { each(p); if (*p == ',') p++; } };
  for (int i = 4; i < c; i++) {
    if (!strncmp(v[i], "padat=", 6)) { char *p; padcount = strtoul(v[i] + 6, &p, 16); padfrom = strtol(p + 1, &p, 10); padbase = strtol(p + 1, &p, 10); }
    if (!strncmp(v[i], "pad=", 4)) list(v[i] + 4, [](char *&p) { PadEv e; e.f = strtol(p, &p, 10); p++; e.v = 0xffff ^ (u16)strtol(p, &p, 16); padev.push_back(e); });
    if (!strncmp(v[i], "poke=", 5)) list(v[i] + 5, [](char *&p) { Poke e; e.f = strtol(p, &p, 10); e.to = *p == '-' ? strtol(p + 1, &p, 10) : 1 << 30; p++; e.a = strtoul(p, &p, 16); p++; e.v = strtoul(p, &p, 16); pokes.push_back(e); });
    if (!strncmp(v[i], "args=", 5)) list(v[i] + 5, [](char *&p) { args.push_back(strtol(p, &p, 10)); });
    if (!strncmp(v[i], "cd=", 3)) cdf = fopen(v[i] + 3, "rb");
    if (!strncmp(v[i], "tracks=", 7)) { list(v[i] + 7, [](char *&p) { disc_track[++disc_tracks] = strtoul(p, &p, 10); }); disc_tracks--; }
    if (!strncmp(v[i], "seconds=", 8)) seconds = atoi(v[i] + 8);
    if (!strncmp(v[i], "rows=", 5)) rows = atoi(v[i] + 5);
    if (!strncmp(v[i], "from=", 5)) dumpfrom = atoi(v[i] + 5);
    if (!strncmp(v[i], "calls=", 6)) callsto(v[i] + 6, outdir + "/calls.bin");
    if (!strncmp(v[i], "own", 3)) { own = true; own_gpu_start(); each = v[i][3] == '=' ? atoi(v[i] + 4) : 1; }
    if (!strncmp(v[i], "music=", 6)) { static u8 room[4 << 20]; sscanf(v[i] + 6, "%u,%u,%299s", &music_first, &music_sectors, music_name); sound_room(room, sizeof room); }	// first sector, sectors, music.c's file
    if (!strncmp(v[i], "streams=", 8)) {			// the files that demos.py makes for compressed sound: the table, music
      char t[300]; sscanf(v[i] + 8, "%299[^,],%299s", t, music_name); FILE *s = fopen(t, "r"); for (u32 *q = disc_stream[0]; s && disc_streams < 1000 && fscanf(s, "%u %u %u %u %u %u", q, q + 1, q + 2, q + 3, q + 4, q + 5) == 6; q += 6) disc_streams++;
      if (s) fclose(s); static u8 room[8 << 20]; sound_room(room, sizeof room);
    }
    if (!strncmp(v[i], "others=", 7)) { std::string t = v[i] + 7; for (size_t p = 0, q; p < t.size(); p = q + 1) { q = std::min(t.find(',', p), t.size()); size_t k = t.find(':', p); others.push_back({(u32)strtoul(t.c_str() + p, 0, 16), t.substr(k + 1, q - k - 1)}); } }	// ENTRY:FILE,...: programs that this one starts, unpacked
    if (!strncmp(v[i], "even=", 5)) even = atoi(v[i] + 5);
    if (!strncmp(v[i], "idle=", 5)) idle = atoi(v[i] + 5);
    if (!strncmp(v[i], "slow=", 5)) slow = atoi(v[i] + 5);		// each instruction takes so many times as long, as on the Falcon
    if (!strncmp(v[i], "steps=", 6)) steps_each = atoi(v[i] + 6);
    if (!strcmp(v[i], "nopad")) pads_connected = 0;
  }
  limit_ = 33868800ull * seconds;
  u32 e = *(u32*)(exe + 16), ta = *(u32*)(exe + 24), ts = *(u32*)(exe + 28), s = *(u32*)(exe + 48);
  memcpy(ram + (ta & 0x1fffff), exe + 2048, std::min<size_t>(ts, n - 2048)); if (s >> 20 != 0x801 && s >> 20 != 0x800) s = 0x801ffff0;
  sp = s; u32 a1 = 0; if (args.size()) { sp = s = (s - 4 * args.size() - 32) & ~7u; a1 = s + 24; memcpy(ram + (a1 & 0x1fffff), args.data(), 4 * args.size()); }
  loaded = true; gpu::gp1(0); kernel_start(); hardware_start(); sound_start(); sound_runs = 1;
  u32 x[34] = {}; x[4] = args.size(); x[5] = a1; x[28] = program_gp; x[29] = x[30] = s;
  for (const HostKnown *k = host_known; k->at; k++) if (k->at == e) { k->call(x); finish("the program has returned"); }
  machine_through(e, x[4], x[5], 0, 0); finish("the program has returned");	// one of several there
  fprintf(stderr, "no entry\n"); return 1;
}
