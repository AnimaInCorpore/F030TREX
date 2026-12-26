// What a run of psx.cpp with the option `corners` shows on the Falcon, for tools/make_ridge_demo.py.
//
//   polygons RUN_DIRECTORY out.bin HEIGHT FIRST-LAST[,FIRST-LAST...]
//
// Reads the run's corners.bin and matrix.bin.  For every picture FIRST..LAST it goes through the
// original's list from the nearest polygon to the farthest and finds what each of its triangles still
// shows of 256 x HEIGHT pixels, by the DSP's arithmetic (TREX/ps1/ridge_dsp.asm, ps1_dsp.asm): the
// corners' projection, the edges, the first and last column of each row.  out.bin gets a record per
// polygon that shows anything, nearest first, and one with op 0 for the pixels nothing covers.
// RUN_DIRECTORY/uploads.bin gets what changed in the video memory besides the pictures: the first
// picture drawn after that, x, y, width, height and the words, an even number of them.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef int16_t s16; typedef int64_t s64;

struct Record {
  u32 frame; u8 op, n; u16 spare; u32 colour[4]; u8 u[4], v[4]; u16 clut, page;
  s16 x[4], y[4], z[4], sx[4], sy[4]; u32 matrix; int pixels[2], spans[2];
  u32 window;                                           // the GPU's texture window, command E2
};
struct Matrix { int r[9], t[3]; };

static u8 is_free[240][256];
static int height, top;

static std::vector<u32> load(const std::string &name) {
  FILE *f = fopen(name.c_str(), "rb");
  if (!f) { fprintf(stderr, "no %s\n", name.c_str()); exit(1); }
  std::vector<u32> d; std::vector<u32> part(1 << 20); size_t n;
  while ((n = fread(part.data(), 4, part.size(), f)) > 0) d.insert(d.end(), part.begin(), part.begin() + n);
  fclose(f); return d;
}

// 2^23 / rows as the DSP has it
static s64 inverse(int rows) {
  if (rows < 1) rows = 1;
  return rows < 256 ? std::min<s64>(0x7fffff, ((1 << 24) / rows + 1) / 2) : (1 << 23) / rows;
}

static void project(Record &r, const Matrix &m) {
  for (int i = 0; i < r.n; i++) {
    s64 c[3];
    for (int k = 0; k < 3; k++)
      c[k] = (((s64)m.t[k] << 12) + (s64)m.r[3 * k] * r.x[i] + (s64)m.r[3 * k + 1] * r.y[i] + (s64)m.r[3 * k + 2] * r.z[i]) >> 12;
    s64 q = c[2] <= 160 ? 131071 : ((((s64)160 << 23) / c[2]) + 32) >> 6;
    r.sx[i] = std::clamp<s64>(160 + (c[0] * q >> 16), -1024, 1023);
    r.sy[i] = std::clamp<s64>(120 + (c[1] * q >> 16), -1024, 1023);
  }
}

static void triangle(Record &r, int which) {
  static const int corners[2][3] = {{0, 1, 2}, {1, 3, 2}};
  const int *id = corners[which]; s64 x[3], y[3]; int lx = 9999, hx = -9999, ly = 9999, hy = -9999;
  for (int i = 0; i < 3; i++) {
    int a = r.sx[id[i]], b = r.sy[id[i]];
    lx = std::min(lx, a); hx = std::max(hx, a); ly = std::min(ly, b); hy = std::max(hy, b);
    x[i] = (s64)a * 3276 + 3813; y[i] = b - top;
  }
  if (hx - lx > 1023 || hy - ly > 511) return;          // the GPU does not draw these
  s64 cross = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0]);
  if (!cross) return;
  bool left = cross < 0; int o[3] = {0, 1, 2};
  auto order = [&](int i, int j) { if (y[o[i]] > y[o[j]]) { std::swap(o[i], o[j]); left = !left; } };
  order(0, 1); order(1, 2); order(0, 1);
  s64 x0 = x[o[0]], x1 = x[o[1]], x2 = x[o[2]]; int y0 = y[o[0]], y1 = y[o[1]], y2 = y[o[2]];
  if (y2 <= 0 || y0 >= height || y0 == y2) return;
  s64 along = (x2 - x0) * inverse(y2 - y0) >> 23, upper = (x1 - x0) * inverse(y1 - y0) >> 23, lower = (x2 - x1) * inverse(y2 - y1) >> 23;
  bool hides = !(r.op & 2);
  for (int row = std::max(0, y0); row < std::min(height, y2); row++) {
    s64 a = x0 + (row - y0) * along, b = row >= y1 ? x1 + (row - y1) * lower : x0 + (row - y0) * upper;
    if (!left) std::swap(a, b);                         // the middle corner is on the left or the right
    int from = std::clamp<s64>(b >> 12, 0, 256), to = std::clamp<s64>(a >> 12, 0, 256); bool in = false;
    for (int k = from; k < to; k++)
      if (is_free[row][k]) { r.pixels[which]++; r.spans[which] += !in; in = true; if (hides) is_free[row][k] = 0; }
      else in = false;
  }
}

int main(int argc, char **argv) {
  if (argc != 5) { fprintf(stderr, "polygons RUN_DIRECTORY out.bin HEIGHT FIRST-LAST[,...]\n"); return 1; }
  std::string run = argv[1]; height = atoi(argv[3]); top = (240 - height) / 2;
  std::vector<std::pair<u32, u32>> wanted;
  for (char *p = argv[4]; *p;) { u32 a = strtoul(p, &p, 10); if (*p == '-') p++; u32 b = strtoul(p, &p, 10); if (*p == ',') p++; wanted.push_back({a, b}); }
  std::vector<u32> words = load(run + "/corners.bin"), m = load(run + "/matrix.bin");
  std::vector<Matrix> matrices(m.size() / 14 + 1);
  for (size_t i = 0; i + 14 <= m.size(); i += 14) {     // number, frame, pc, five words of R, T, OFX, OFY, H
    Matrix &t = matrices.at(m[i]);
    for (int k = 0; k < 9; k++) t.r[k] = (s16)(m[i + 3 + k / 2] >> 16 * (k & 1));
    for (int k = 0; k < 3; k++) t.t[k] = (int)m[i + 8 + k];
    if (m[i + 11] != 160 << 16 || m[i + 12] != 120 << 16 || (m[i + 13] & 0xffff) != 320) { fprintf(stderr, "another projection\n"); return 1; }
  }
  matrices[0] = {{4096, 0, 0, 0, 4096, 0, 0, 0, 4096}, {0, 0, 320}};    // for what comes without: the screen itself
  FILE *out = fopen(argv[2], "wb"), *uploads = fopen((run + "/uploads.bin").c_str(), "wb"); std::vector<Record> list; size_t at = 0, pictures = 0, shown = 0, bare = 0; u32 frame = 0, window = 0;
  auto finish = [&]() {
    bool take = false; for (auto &w : wanted) take |= frame >= w.first && frame <= w.second;
    if (take && !list.empty()) {
      memset(is_free, 1, sizeof is_free);
      for (size_t i = list.size(); i-- > 0;) {
        Record &r = list[i]; project(r, matrices[r.matrix]);
        if (r.n == 4) triangle(r, 1);
        triangle(r, 0);
        if (r.pixels[0] + r.pixels[1]) { fwrite(&r, sizeof r, 1, out); shown++; }
      }
      Record r; memset(&r, 0, sizeof r); r.frame = frame;
      for (int row = 0; row < height; row++) for (int k = 0; k < 256; k++)
        if (is_free[row][k]) { r.pixels[0]++; r.spans[0] += !k || !is_free[row][k - 1]; }
      fwrite(&r, sizeof r, 1, out); pictures++; bare += r.pixels[0];
    }
    list.clear();
  };
  while (at < words.size()) {
    u32 k = words[at];
    if (k == 0xffffffff) { finish(); frame = words[at + 1]; at += 2; continue; }
    if (k == 0xfffffffe) {                              // frame counts the pictures shown: the next one is being drawn
      size_t n = 5 + (words[at + 3] * words[at + 4] + 1) / 2; u32 before = frame + !list.empty();
      fwrite(&before, 4, 1, uploads); fwrite(&words[at + 1], 4, n - 1, uploads); at += n; continue;
    }
    const u32 *w = &words[at + 1], *xy = w + k, *z = xy + k, *more = z + k; at += 1 + 4 * (size_t)k;
    u32 op = w[0] >> 24;
    for (u32 i = 0; i < k && w[i] >> 29 == 7; i++) if (w[i] >> 24 == 0xe2) window = w[i] & 0xfffff;
    if (op >> 5 != 1) continue;                         // no polygon
    Record r; memset(&r, 0, sizeof r); r.frame = frame; r.window = window; r.op = op; r.n = op & 8 ? 4 : 3;
    bool textured = op & 4, shaded = op & 16; u32 j = 0, colour = w[0] & 0xffffff;
    for (int i = 0; i < r.n; i++) {
      if (shaded || !i) colour = w[j++] & 0xffffff;
      r.colour[i] = colour;
      u32 id = z[j] >> 16 | (more[j] & 255) << 16;
      if (id) { r.x[i] = (s16)xy[j]; r.y[i] = (s16)(xy[j] >> 16); r.z[i] = (s16)z[j]; }
      else { r.x[i] = ((s16)((w[j] & 0x7ff) << 5) >> 5) - 160; r.y[i] = ((s16)((w[j] >> 16 & 0x7ff) << 5) >> 5) - 120; }
      if (i && id != r.matrix) { fprintf(stderr, "a polygon with two matrices in picture %u\n", frame); return 1; }
      r.matrix = id; j++;
      if (textured) { r.u[i] = w[j]; r.v[i] = w[j] >> 8; if (i == 0) r.clut = w[j] >> 16; if (i == 1) r.page = w[j] >> 16; j++; }
    }
    list.push_back(r);
  }
  finish(); fclose(out); fclose(uploads);
  fprintf(stderr, "%zu pictures, %.1f polygons in each show, %.1f pixels nothing covers\n", pictures, (double)shown / pictures, (double)bare / pictures);
}
