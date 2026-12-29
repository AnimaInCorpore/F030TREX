// What a recorded run of a PlayStation program shows on the Falcon, for tools/make_show_demo.py.
//
//   show RUN_DIRECTORY out.bin COLUMNS LINES HEIGHT FIRST-LAST[,FIRST-LAST...]
//
// The run is psx.cpp's with the option `corners` (and rows=LINES).  Its picture is COLUMNS x LINES,
// the Falcon's 256 x HEIGHT; the DSP counts columns in 640ths of the picture.  For every picture
// FIRST..LAST it goes through all the original drew, from the last command to the first, and finds what
// each of its surfaces still shows, by the DSP's arithmetic (TREX/ps1/ridge_dsp.asm, ps1_dsp.asm).
// out.bin gets a record for each that shows anything, nearest first (that is, the last one drawn), and one with op 0 for the pixels
// that nothing covers.
//
// Triangles of which no more than FEW pixels show are not worth the DSP's time.  They leave the list, and
// RUN_DIRECTORY/dots.bin gets those pixels with their final colours: per picture its number, how many, and for
// each its place, row << 8 | column, and 15 bits of colour.
//
// Surfaces that only add light leave the list, too, where many of them lie on each other and one more changes
// next to nothing: explosions close to the camera are up to a dozen of them, all over the picture.
//
// Everything becomes surfaces of four or three corners: rectangles, lines (one pixel wide) and fills,
// too.  The corners are those that the geometry unit got, with a matrix that has the original's
// lens, middle and size of the picture in it, or the screen's own.
//
// RUN_DIRECTORY/uploads.bin gets what changed in the video memory: the first picture drawn after
// that, x, y, width, height and the words, an even number of them.  RUN_DIRECTORY/lens.bin gets the
// matrices as the DSP reads them, twelve numbers each.  RUN_DIRECTORY/looks.bin gets the pictures as they would
// be with every colour, 256 x HEIGHT words of 15 bits each.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <queue>
#include <string>
#include <vector>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef int16_t s16; typedef int64_t s64;

// How a surface goes over what lies behind it.  The last two: there is only black, so it can be solid
enum { SOLID, HOLES, HALF, ADD, SUBTRACT, QUARTER, HALF_BLACK, QUARTER_BLACK, KINDS };
struct Record {                                         // mixed: 1 also solid texels, 2 a rectangle, 4 a few holes to be filled
  u32 frame; u8 op, n, kind, mixed; u32 colour[4]; u8 u[4], v[4]; u16 clut, page;
  s16 x[4], y[4], z[4], sx[4], sy[4]; u32 lens; int pixels[2], spans[2];
  u32 window; int clip[4];                              // the original's clipping, in the picture
  u32 state;                                            // so many of the uploads came before it
  u32 through;                                          // how much of it is see-through, of 255
};
struct Drawn {                                          // pixels of its triangles, and those that were not black before;
  std::vector<u16> all[2], over[2], colour[2];          // each one's own colour, + 0x8000: it mixes
  bool gone;
};
struct Matrix { int r[9], t[3], ofx, ofy, h; };
struct Lens { int m[12]; bool operator<(const Lens &o) const { return memcmp(m, o.m, sizeof m) < 0; } };

static const int UNITS = 640;                           // columns of the DSP's picture
static const size_t FEW = 12;
static u16 vram[512][1024];
static u8 is_free[256][256];
static int columns, lines, height;
static int pictures_later[4]; static u16 look[256][256];
static std::vector<Lens> lenses; static std::map<Lens, u32> lens_number;

static std::vector<u32> load(const std::string &name) {
  FILE *f = fopen(name.c_str(), "rb");
  if (!f) { fprintf(stderr, "no %s\n", name.c_str()); exit(1); }
  std::vector<u32> d; std::vector<u32> part(1 << 20); size_t n;
  while ((n = fread(part.data(), 4, part.size(), f)) > 0) d.insert(d.end(), part.begin(), part.begin() + n);
  fclose(f); return d;
}

static u32 number(const Lens &l) {
  auto it = lens_number.find(l);
  if (it != lens_number.end()) return it->second;
  lenses.push_back(l); return lens_number[l] = lenses.size() - 1;
}

// The DSP's: x = 160 + X * 320 / Z, y = CENTRE_Y + Y * 320 / Z, both floored; near from Z = 160 on, where the
// original's quotient stops, too.  So Z has to be the original's * 320 / H.
static u32 lens(const Matrix &m, int ox, int oy) {
  double wide = (double)UNITS / columns, tall = (double)height / lines, size = 320. / m.h;
  double cx = ((m.ofx / 65536. + ox) * wide - 160) / 320, cy = ((m.ofy / 65536. + oy) * tall - height / 2) / 320;
  Lens l; auto put = [&](int at, double x, double y, double z, double t) {
    l.m[at] = (int)lrint(t); double k[3] = {x, y, z}; static const int plain[3] = {1, 2, 3}, second[3] = {2, 3, 1};
    for (int i = 0; i < 3; i++) l.m[at + (at == 4 ? second : plain)[i]] = (int)lrint(k[i] * 8);
  };
  double r[3][3], t[3];
  for (int i = 0; i < 3; i++) { for (int k = 0; k < 3; k++) r[i][k] = m.r[3 * i + k]; t[i] = m.t[i]; }
  for (int k = 0; k < 3; k++) r[2][k] *= size;
  t[2] *= size;
  // X' / Z' * 320 = X * H * wide / Z + cx * 320, and 320 / Z' = H / Z
  for (int k = 0; k < 3; k++) { r[0][k] = r[0][k] * wide + r[2][k] * cx; r[1][k] = r[1][k] * tall + r[2][k] * cy; }
  t[0] = t[0] * wide + t[2] * cx; t[1] = t[1] * tall + t[2] * cy;
  put(0, r[2][0], r[2][1], r[2][2], t[2]); put(4, r[0][0], r[0][1], r[0][2], t[0]); put(8, r[1][0], r[1][1], r[1][2], t[1]);
  return number(l);
}

// The Falcon's own columns and rows: which of them has its middle right of x, or below y
static int column(double x) { return (int)ceil(x * 256 / columns - .5); }
static int row_at(double y) { return (int)ceil(y * height / lines - .5); }
static int unit(int c) { return (int)floor(c * UNITS / 256. - 1) - 160; }       // the DSP's x that begins column c, and is
                                                        // half a pixel before its middle

// 2^23 / rows as the DSP has it
static s64 inverse(int rows) {
  if (rows < 1) rows = 1;
  return rows < 256 ? std::min<s64>(0x7fffff, ((1 << 24) / rows + 1) / 2) : (1 << 23) / rows;
}

static void project(const Record &r, int *px, int *py) {
  const int *m = lenses[r.lens].m;
  for (int i = 0; i < r.n; i++) {
    s64 x = r.x[i], y = r.y[i], z = r.z[i];
    s64 c2 = (((s64)m[0] << 15) + m[1] * x + m[2] * y + m[3] * z) >> 15;
    s64 c0 = (((s64)m[4] << 15) + m[5] * z + m[6] * x + m[7] * y) >> 15;
    s64 c1 = (((s64)m[8] << 15) + m[9] * x + m[10] * y + m[11] * z) >> 15;
    s64 q = c2 <= 160 ? 131071 : ((((s64)160 << 23) / c2) + 32) >> 6;
    px[i] = std::clamp<s64>(160 + (c0 * q >> 16), -1024, 1023);
    py[i] = std::clamp<s64>(height / 2 + (c1 * q >> 16), -1024, 1023);
  }
}

static int texel(const Record &r, int u, int v) {       // the original's word, -1: see-through
  int fu = (r.window & 31) * 8, fv = (r.window >> 5 & 31) * 8, ou = (r.window >> 10 & 31) * 8, ov = (r.window >> 15 & 31) * 8;
  u = ((u & ~fu) | (ou & fu)) & 255; v = ((v & ~fv) | (ov & fv)) & 255;
  int px = (r.page & 15) * 64, py = (r.page >> 4 & 1) * 256, cx = (r.clut & 63) * 16, cy = r.clut >> 6 & 511; u16 w;
  switch (r.page >> 7 & 3) {
    case 0: w = vram[(py + v) & 511][(px + (u >> 2)) & 1023]; w = vram[cy][(cx + (w >> (u & 3) * 4 & 15)) & 1023]; break;
    case 1: w = vram[(py + v) & 511][(px + (u >> 1)) & 1023]; w = vram[cy][(cx + (w >> (u & 1) * 8 & 255)) & 1023]; break;
    default: w = vram[(py + v) & 511][(px + u) & 1023];
  }
  return w ? w : -1;
}

static int inside(double value, const u8 *w, int n) { return std::clamp<int>(floor(value), *std::min_element(w, w + n), *std::max_element(w, w + n)); }

// The GPU leaves out triangles of more than 1023 columns or 511 rows
static bool too_large(const Record &r, const int *id) {
  auto far = [&](const s16 *w) { int a = w[id[0]], b = w[id[1]], c = w[id[2]]; return std::max({a, b, c}) - std::min({a, b, c}); };
  return r.op >> 5 == 1 && (far(r.sx) > 1023 || far(r.sy) > 511);
}

// What triangle `which` covers of what is still free: `see` = 1 only looks whether it has see-through texels (1) or
// ones that mix with what is behind them (2) or not (4), 0 counts, and hides it if it is solid
static bool hides(const Record &r) { return r.kind == SOLID || r.kind >= HALF_BLACK; }
static size_t holes_in, texels_in;                      // see-through texels and all, of the last ones looked at
static int triangle(Record &r, const int *px, const int *py, int which, bool see) {
  static const int corners[2][3] = {{0, 1, 2}, {1, 3, 2}};
  const int *id = corners[which]; s64 x[3], y[3]; int found = 0;
  for (int i = 0; i < 3; i++) { x[i] = (s64)px[id[i]] * 1638 + 3813; y[i] = py[id[i]]; }
  if (too_large(r, id)) return 0;
  s64 cross = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0]);
  if (!cross) return 0;
  bool left = cross < 0; int o[3] = {0, 1, 2};
  auto order = [&](int i, int j) { if (y[o[i]] > y[o[j]]) { std::swap(o[i], o[j]); left = !left; } };
  order(0, 1); order(1, 2); order(0, 1);
  s64 x0 = x[o[0]], x1 = x[o[1]], x2 = x[o[2]]; int y0 = y[o[0]], y1 = y[o[1]], y2 = y[o[2]];
  if (y2 <= 0 || y0 >= height || y0 == y2) return 0;
  s64 along = (x2 - x0) * inverse(y2 - y0) >> 23, upper = (x1 - x0) * inverse(y1 - y0) >> 23, lower = (x2 - x1) * inverse(y2 - y1) >> 23;
  double cr = (double)cross, du[2] = {}, dv[2] = {}; bool textured = r.op & 4;
  if (see && textured) for (int k = 0; k < 2; k++) {
    const u8 *w = k ? r.v : r.u; double a = w[id[1]] - w[id[0]], b = w[id[2]] - w[id[0]];
    (k ? dv : du)[0] = (a * (y[2] - y[0]) - b * (y[1] - y[0])) / cr; (k ? dv : du)[1] = (b * (x[1] - x[0]) - a * (x[2] - x[0])) / cr;
  }
  for (int row = std::max(0, y0); row < std::min(height, y2); row++) {
    s64 a = x0 + (row - y0) * along, b = row >= y1 ? x1 + (row - y1) * lower : x0 + (row - y0) * upper;
    if (!left) std::swap(a, b);                         // the middle corner is on the left or the right
    int from = std::clamp<s64>(b >> 12, 0, 256), to = std::clamp<s64>(a >> 12, 0, 256); bool in = false;
    for (int k = from; k < to; k++)
      if (see) {
        double u = r.u[id[0]] + ((double)k * 4096 + 2048 - x[0]) * du[0] + (row - y[0]) * du[1] + .5, v = r.v[id[0]] + ((double)k * 4096 + 2048 - x[0]) * dv[0] + (row - y[0]) * dv[1] + .5;
        int t = texel(r, inside(u, r.u, r.n), inside(v, r.v, r.n));
        found |= t < 0 ? 1 : t & 0x8000 ? 2 : 4; holes_in += t < 0; texels_in++;
      } else if (is_free[row][k] == 1) { r.pixels[which]++; r.spans[which] += !in; in = true; if (hides(r)) is_free[row][k] = 0; }
      else in = false;
  }
  return found;
}

// The picture as the DSP's arithmetic and all colours would have it, for comparisons
static void paint(const Record &r, const int *px, const int *py, int which, Drawn &drawn) {
  static const int corners[2][3] = {{0, 1, 2}, {1, 3, 2}};
  const int *id = corners[which]; s64 x[3], y[3];
  for (int i = 0; i < 3; i++) { x[i] = (s64)px[id[i]] * 1638 + 3813; y[i] = py[id[i]]; }
  if (too_large(r, id)) return;
  s64 cross = (x[1] - x[0]) * (y[2] - y[0]) - (x[2] - x[0]) * (y[1] - y[0]);
  if (!cross) return;
  bool left = cross < 0; int o[3] = {0, 1, 2};
  auto order = [&](int i, int j) { if (y[o[i]] > y[o[j]]) { std::swap(o[i], o[j]); left = !left; } };
  order(0, 1); order(1, 2); order(0, 1);
  s64 x0 = x[o[0]], x1 = x[o[1]], x2 = x[o[2]]; int y0 = y[o[0]], y1 = y[o[1]], y2 = y[o[2]];
  if (y2 <= 0 || y0 >= height || y0 == y2) return;
  auto &colours = drawn.colour[which];
  s64 along = (x2 - x0) * inverse(y2 - y0) >> 23, upper = (x1 - x0) * inverse(y1 - y0) >> 23, lower = (x2 - x1) * inverse(y2 - y1) >> 23;
  double g[5][3], cr = (double)cross;
  for (int k = 0; k < 5; k++) {
    double w[3]; for (int i = 0; i < 3; i++) w[i] = k == 0 ? r.u[id[i]] : k == 1 ? r.v[id[i]] : r.colour[id[i]] >> 8 * (k - 2) & 255;
    double a = w[1] - w[0], b = w[2] - w[0]; g[k][0] = w[0]; g[k][1] = (a * (y[2] - y[0]) - b * (y[1] - y[0])) / cr; g[k][2] = (b * (x[1] - x[0]) - a * (x[2] - x[0])) / cr;
  }
  int cl = (int)ceil(r.clip[0] * 256. / columns - .5), cR = (int)ceil((r.clip[2] + 1) * 256. / columns - .5);
  int ct = (int)ceil(r.clip[1] * (double)height / lines - .5), cb = (int)ceil((r.clip[3] + 1) * (double)height / lines - .5);
  for (int row = std::max({0, y0, ct}); row < std::min({height, y2, cb}); row++) {
    s64 a = x0 + (row - y0) * along, b = row >= y1 ? x1 + (row - y1) * lower : x0 + (row - y0) * upper;
    if (!left) std::swap(a, b);
    int from = std::max(cl, (int)std::clamp<s64>(b >> 12, 0, 256)), to = std::min(cR, (int)std::clamp<s64>(a >> 12, 0, 256));
    for (int k = from; k < to; k++) {
      double v[5]; for (int q = 0; q < 5; q++) v[q] = g[q][0] + ((double)k * 4096 + 2048 - x[0]) * g[q][1] + (row - y[0]) * g[q][2];
      int c[3]; bool semi = r.op & 2;
      if (r.op & 4) {
        int t = texel(r, inside(v[0] + .5, r.u, r.n), inside(v[1] + .5, r.v, r.n));
        if (t < 0) continue;
        semi &= t >> 15; for (int q = 0; q < 3; q++) { c[q] = (t >> 5 * q & 31) * 8; if (!(r.op & 1)) c[q] = std::min(255, (int)(c[q] * std::clamp(v[2 + q], 0., 255.) / 128)); }
      } else for (int q = 0; q < 3; q++) c[q] = (int)std::clamp(v[2 + q], 0., 255.);
      u16 &d = look[row][k]; int w = 0; drawn.all[which].push_back(row << 8 | k); if (d) drawn.over[which].push_back(row << 8 | k);
      for (int q = 0; q < 3; q++) {
        int f = c[q] >> 3, b = d >> 5 * q & 31;
        if (semi) switch (r.page >> 5 & 3) { case 0: f = (b + f) >> 1; break; case 1: f = std::min(31, b + f); break; case 2: f = std::max(0, b - f); break; default: f = std::min(31, b + (f >> 2)); }
        w |= f << 5 * q;
      }
      d = w; colours.push_back(c[0] >> 3 | c[1] >> 3 << 5 | c[2] >> 3 << 10 | semi << 15);
    }
  }
}

// What lies on each other at one pixel, and what comes out of it
struct Layer { u32 surface; u16 colour; };
static std::vector<Layer> layers[256 * 256];
static size_t thinned, thinned_pixels;

static u16 together(const std::vector<Layer> &on, const std::vector<Record> &list, const std::vector<Drawn> &drawn, u32 without) {
  int c[3] = {};
  for (const Layer &l : on) {
    if (l.surface == without || drawn[l.surface].gone) continue;
    int how = l.colour >> 15 ? list[l.surface].page >> 5 & 3 : 4;
    for (int q = 0; q < 3; q++) {
      int f = l.colour >> 5 * q & 31, &b = c[q];
      b = how == 0 ? (b + f) >> 1 : how == 1 ? std::min(31, b + f) : how == 2 ? std::max(0, b - f) : how == 3 ? std::min(31, b + (f >> 2)) : f;
    }
  }
  return c[0] | c[1] << 5 | c[2] << 10;
}

static int apart(u16 a, u16 b) { int d = 0; for (int q = 0; q < 15; q += 5) d = std::max(d, abs((a >> q & 31) - (b >> q & 31))); return d; }

// Takes out surfaces that add light, first that which changes the picture least for its pixels: all that change it by
// less than MILD of 31 for each of them, and more the more pixels are mixed
static void thin(const std::vector<Record> &list, std::vector<Drawn> &drawn) {
  const double MILD = .25, MOST = 4, MANY = 10000;
  static u16 now[256 * 256]; size_t mixed = 0;
  auto adds = [&](size_t i) { return (list[i].kind == ADD || list[i].kind == QUARTER) && !(list[i].mixed & 1); };
  for (size_t i = 0; i < list.size(); i++) if (adds(i)) mixed += drawn[i].all[0].size() + drawn[i].all[1].size();
  if (!mixed) return;
  for (auto &l : layers) l.clear();
  for (u32 i = 0; i < list.size(); i++) for (int t = 0; t < 2; t++) for (size_t k = 0; k < drawn[i].all[t].size(); k++) {
    std::vector<Layer> &on = layers[drawn[i].all[t][k]];
    if (!(drawn[i].colour[t][k] >> 15)) on.clear();
    on.push_back({i, drawn[i].colour[t][k]});
  }
  mixed = 0;
  for (int k = 0; k < 256 * 256; k++) { for (Layer &l : layers[k]) mixed += l.colour >> 15; if (layers[k].size()) now[k] = together(layers[k], list, drawn, ~0u); }
  // the change a surface makes, for each of its pixels that would be drawn, and how many those are
  auto change = [&](u32 i, size_t &there) {
    double sum = 0; there = 0;
    for (auto &v : drawn[i].all) for (u16 k : v) {
      bool in = false; for (Layer &l : layers[k]) in |= l.surface == i;
      if (in) { there++; int y = k >> 8, x = k & 255; sum += apart(together(layers[k], list, drawn, i), look[y][x]) - apart(now[k], look[y][x]); }
    }
    return there ? sum / there : 0.;
  };
  std::priority_queue<std::pair<double, u32>> next; size_t there;
  for (u32 i = 0; i < list.size(); i++) if (adds(i)) { double d = change(i, there); if (there) next.push({-d, i}); }
  while (!next.empty()) {
    u32 i = next.top().second; next.pop(); double d = change(i, there);
    if (!next.empty() && -d < next.top().first) { next.push({-d, i}); continue; }       // the others that went made it matter more
    if (d > std::max(MILD, std::min(MOST, mixed / MANY - 1))) break;
    drawn[i].gone = true; thinned++; thinned_pixels += there; mixed -= there;
    for (auto &v : drawn[i].all) for (u16 k : v) now[k] = together(layers[k], list, drawn, ~0u);
  }
}

int main(int argc, char **argv) {
  if (argc != 7) { fprintf(stderr, "show RUN_DIRECTORY out.bin COLUMNS LINES HEIGHT FIRST-LAST[,...]\n"); return 1; }
  std::string run = argv[1]; columns = atoi(argv[3]); lines = atoi(argv[4]); height = atoi(argv[5]);
  std::vector<std::pair<u32, u32>> wanted;
  for (char *p = argv[6]; *p;) { u32 a = strtoul(p, &p, 10); if (*p == '-') p++; u32 b = strtoul(p, &p, 10); if (*p == ',') p++; wanted.push_back({a, b}); }
  std::vector<u32> words = load(run + "/corners.bin"), m = load(run + "/matrix.bin");
  std::vector<Matrix> matrices(m.size() / 14 + 1);
  for (size_t i = 0; i + 14 <= m.size(); i += 14) {     // number, frame, pc, five words of R, T, OFX, OFY, H
    Matrix &t = matrices.at(m[i]);
    for (int k = 0; k < 9; k++) t.r[k] = (s16)(m[i + 3 + k / 2] >> 16 * (k & 1));
    for (int k = 0; k < 3; k++) t.t[k] = (int)m[i + 8 + k];
    t.ofx = (int)m[i + 11]; t.ofy = (int)m[i + 12]; t.h = m[i + 13] & 0xffff;
  }
  std::vector<std::pair<int, int>> shown_at;            // where in the video memory each picture is
  { FILE *f = fopen((run + "/log.txt").c_str(), "r"); char s[400]; int n, x, y; unsigned long long c;
    while (f && fgets(s, sizeof s, f)) if (sscanf(s, "frame %d cycle %llu disp %d,%d", &n, &c, &x, &y) == 4) { shown_at.resize(n + 1); shown_at[n] = {x, y}; } }
  FILE *out = fopen(argv[2], "wb"), *uploads = fopen((run + "/uploads.bin").c_str(), "wb"), *looks = fopen((run + "/looks.bin").c_str(), "wb");
  FILE *few = fopen((run + "/dots.bin").c_str(), "wb"); size_t all_dots = 0, saved = 0;
  std::vector<Record> list; std::vector<Drawn> drawn; size_t at = 0, pictures = 0, bare = 0, shown[KINDS] = {}, pixels[KINDS] = {}, triangles = 0, spans = 0; u32 frame = 0;
  std::pair<int, int> to = {0, 0}; bool known = false; std::vector<Record> later;
  u32 states = 0, window = 0, page = 0, image = 0; int clip[4] = {0, 0, 1023, 511}, ox = 0, oy = 0;
  auto finish = [&]() {
    bool take = false; for (auto &w : wanted) take |= frame >= w.first && frame <= w.second;
    if (take) {
      for (int row = 0; row < height; row++) fwrite(look[row], 2, 256, looks);
      memset(is_free, 1, sizeof is_free); thin(list, drawn);
      std::vector<u16> dots; std::vector<Record> kept;
      auto dot = [&](u16 k) { is_free[k >> 8][k & 255] = 0; dots.push_back(k); dots.push_back(look[k >> 8][k & 255]); };
      auto still = [&](const std::vector<u16> &v) { size_t n = 0; for (u16 k : v) n += is_free[k >> 8][k & 255]; return n; };
      for (size_t i = list.size(); i-- > 0;) {
        Record &r = list[i]; Drawn &d = drawn[i]; int px[4], py[4]; bool worth[2];
        if (d.gone) continue;
        size_t there = still(d.all[0]) + still(d.all[1]), over = still(d.over[0]) + still(d.over[1]);
        // only black behind it, or nearly so
        if (r.kind >= HALF && r.kind != SUBTRACT && !(r.mixed & 1) && !r.through && over * 8 <= there) {
          r.kind = r.kind == HALF ? HALF_BLACK : r.kind == QUARTER ? QUARTER_BLACK : SOLID;
          for (auto &v : d.over) for (u16 k : v) if (is_free[k >> 8][k & 255]) dot(k);
        }
        for (int t = 1; t >= 0; t--) {
          size_t n = still(d.all[t]); worth[t] = n > FEW; saved += n && !worth[t];
          if (!worth[t]) for (u16 k : d.all[t]) if (is_free[k >> 8][k & 255]) dot(k);
        }
        if (!worth[0] && !worth[1]) continue;
        // the original's clipping, if it is less than the picture: mark what it leaves out as 2
        int cl = (int)ceil(r.clip[0] * 256. / columns - .5), cr = (int)ceil((r.clip[2] + 1) * 256. / columns - .5);
        int ct = (int)ceil(r.clip[1] * (double)height / lines - .5), cb = (int)ceil((r.clip[3] + 1) * (double)height / lines - .5);
        bool part = cl > 0 || cr < 256 || ct > 0 || cb < height;
        if (part) for (int y = 0; y < height; y++) for (int x = 0; x < 256; x++) if (is_free[y][x] && (x < cl || x >= cr || y < ct || y >= cb)) is_free[y][x] = 2;
        project(r, px, py);
        if (worth[1]) triangle(r, px, py, 1, false);
        if (worth[0]) triangle(r, px, py, 0, false);
        if (part) for (int y = 0; y < height; y++) for (int x = 0; x < 256; x++) if (is_free[y][x] == 2) is_free[y][x] = 1;
        if (r.pixels[0] + r.pixels[1]) kept.push_back(r);
      }
      // Once more as the DSP will do it: it knows neither of the dots nor of the clipping
      std::vector<u8> left(is_free[0], is_free[0] + sizeof is_free); memset(is_free, 1, sizeof is_free);
      for (Record &r : kept) {
        int px[4], py[4], seen[2] = {r.pixels[0], r.pixels[1]}; project(r, px, py); r.pixels[0] = r.pixels[1] = r.spans[0] = r.spans[1] = 0;
        for (int t = 1; t >= 0; t--) if (seen[t]) { triangle(r, px, py, t, false); if (!r.pixels[t]) r.pixels[t] = seen[t]; }
        fwrite(&r, sizeof r, 1, out); shown[r.kind]++; pixels[r.kind] += r.pixels[0] + r.pixels[1]; triangles += (r.pixels[0] > 0) + (r.pixels[1] > 0); spans += r.spans[0] + r.spans[1];
      }
      memcpy(is_free, left.data(), sizeof is_free);
      Record r; memset(&r, 0, sizeof r); r.frame = frame;
      for (int row = 0; row < height; row++) for (int k = 0; k < 256; k++)
        if (is_free[row][k]) { r.pixels[0]++; r.spans[0] += !k || !is_free[row][k - 1]; }
      fwrite(&r, sizeof r, 1, out); pictures++; bare += r.pixels[0];
      u32 head[2] = {frame, (u32)dots.size() / 2}; fwrite(head, 4, 2, few); fwrite(dots.data(), 2, dots.size(), few); all_dots += head[1];
    }
    list.clear(); drawn.clear(); memset(look, 0, sizeof look);
  };
  // A surface as it is drawn: the program may change its texture in the same picture
  auto draw = [&](Record r) {
    if (r.op & 2 && !(r.op & 4) && r.page >> 5 & 3) {   // a fade that has not begun adds or takes black
      u32 all = 0; for (int q = 0; q < r.n; q++) all |= r.colour[q];
      if (!(all & 0xf8f8f8)) return;
    }
    r.state = states; r.frame = frame; drawn.emplace_back();
    bool take = false; for (auto &w : wanted) take |= frame >= w.first && frame <= w.second;
    if (take) {
      int px[4], py[4], found = 0; project(r, px, py); holes_in = texels_in = 0;
      if (r.op & 4) { found = triangle(r, px, py, 0, true); if (r.n == 4) found |= triangle(r, px, py, 1, true); }
      static const u8 mix[4] = {HALF, ADD, SUBTRACT, QUARTER};
      if (r.op & 2 && (!(r.op & 4) || found & 2)) { r.kind = mix[r.page >> 5 & 3]; r.mixed |= found & 4 ? 1 : 0; }
      else r.kind = found & 1 ? HOLES : SOLID;
      r.through = texels_in ? holes_in * 255 / texels_in : 0;
      if (r.kind == HOLES && r.through <= 5) { r.kind = SOLID; r.mixed |= 4; }        // it might as well be solid
      paint(r, px, py, 0, drawn.back()); if (r.n == 4) paint(r, px, py, 1, drawn.back());
    }
    list.push_back(r);
  };
  while (at < words.size()) {
    u32 k = words[at];
    if (k == 0xffffffff) { finish(); frame = words[at + 1]; known = false; for (Record &r : later) draw(r); later.clear(); at += 2; continue; }
    if (k == 0xfffffffe) {                              // frame counts the pictures shown: the next one is being drawn
      int x = words[at + 1], y = words[at + 2], w = words[at + 3], h = words[at + 4]; const u16 *d = (const u16 *)&words[at + 5];
      for (int i = 0; i < h; i++) for (int j = 0; j < w; j++) vram[(y + i) & 511][(x + j) & 1023] = d[i * w + j];
      size_t n = 5 + (w * h + 1) / 2; u32 before = frame + !list.empty();
      states++; fwrite(&before, 4, 1, uploads); fwrite(&words[at + 1], 4, n - 1, uploads); at += n; continue;
    }
    const u32 *w = &words[at + 1], *xy = w + k, *z = xy + k, *more = z + k; at += 1 + 4 * (size_t)k;
    u32 skip = std::min(k, image); image -= skip;       // an image for the video memory between the commands
    for (u32 i = skip; i < k;) {
      u32 op = w[i] >> 24, colour = w[i] & 0xffffff; Record r; memset(&r, 0, sizeof r);
      if (!known && op >> 5 >= 1 && op >> 5 <= 3)       // the next picture that lies here; some programs have three
        for (u32 q = frame + 1; q < shown_at.size() && q < frame + 4 && !known; q++)
          if (clip[0] >= shown_at[q].first && clip[0] < shown_at[q].first + columns && clip[1] >= shown_at[q].second && clip[1] < shown_at[q].second + lines)
            { to = shown_at[q]; known = true; pictures_later[q - frame]++; }
      r.frame = frame; r.op = op; r.window = window; r.colour[0] = r.colour[1] = r.colour[2] = r.colour[3] = colour;
      r.clip[0] = clip[0] - to.first; r.clip[1] = clip[1] - to.second; r.clip[2] = clip[2] - to.first; r.clip[3] = clip[3] - to.second;
      int dx = ox - to.first, dy = oy - to.second;
      auto screen = [&]() { Matrix t = {{4096, 0, 0, 0, 4096, 0, 0, 0, 4096}, {0, 0, 320}, 0, 0, 320}; return t; };
      auto own = [&]() { Lens l = {{320, 0, 0, 0, 0, 0, 32768, 0, 0, 0, 32768, 0}}; return number(l); };     // the Falcon's own pixels
      auto flat = [&](int x0, int y0, int x1, int y1, int gx, int gy) {
        r.n = 4; r.lens = own(); int c0 = column(x0 + gx), c1 = column(x1 + gx), r0 = row_at(y0 + gy), r1 = row_at(y1 + gy);
        for (int q = 0; q < 4; q++) {
          r.sx[q] = (q & 1 ? x1 : x0) + gx; r.sy[q] = (q & 2 ? y1 : y0) + gy;
          r.x[q] = unit(std::clamp(q & 1 ? c1 : c0, -300, 500)); r.y[q] = (q & 2 ? r1 : r0) - height / 2;
        }
      };
      if (op >> 5 == 1) {
        r.n = op & 8 ? 4 : 3; bool textured = op & 4, shaded = op & 16; u32 j = i, id[4]; s16 gx[4], gy[4], gz[4]; bool one = true;
        for (int q = 0; q < r.n; q++) {
          if (shaded || !q) colour = w[j++] & 0xffffff;
          r.colour[q] = colour; id[q] = z[j] >> 16 | (more[j] & 255) << 16; one &= id[q] && id[q] == id[0];
          gx[q] = xy[j]; gy[q] = xy[j] >> 16; gz[q] = z[j];
          r.sx[q] = (s16)((w[j] & 0x7ff) << 5) >> 5; r.sy[q] = (s16)((w[j] >> 16 & 0x7ff) << 5) >> 5; j++;
          if (textured) { r.u[q] = w[j]; r.v[q] = w[j] >> 8; if (q == 0) r.clut = w[j] >> 16; if (q == 1) page = (page & ~0x9ffu) | (w[j] >> 16 & 0x1ff); j++; }
        }
        i = j; r.page = page;
        if (one) { r.lens = lens(matrices[id[0]], dx, dy); for (int q = 0; q < r.n; q++) { r.x[q] = gx[q]; r.y[q] = gy[q]; r.z[q] = gz[q]; } }
        else if (r.n == 4 && r.sx[0] == r.sx[2] && r.sx[1] == r.sx[3] && r.sy[0] == r.sy[1] && r.sy[2] == r.sy[3] && r.sx[0] < r.sx[1] && r.sy[0] < r.sy[2]) {
          flat(r.sx[0], r.sy[0], r.sx[1], r.sy[2], dx, dy); dx = dy = 0;
          if (r.u[0] == r.u[2] && r.u[1] == r.u[3] && r.v[0] == r.v[1] && r.v[2] == r.v[3] && r.u[0] <= r.u[1] && r.v[0] <= r.v[2]) r.mixed = 2;
        }
        else { r.lens = lens(screen(), dx, dy); for (int q = 0; q < r.n; q++) { r.x[q] = r.sx[q]; r.y[q] = r.sy[q]; } }
        for (int q = 0; q < r.n; q++) { r.sx[q] += dx; r.sy[q] += dy; }
      } else if (op >> 5 == 2) {                        // a line: as wide as one of the Falcon's columns
        bool shaded = op & 16, chain = op & 8; u32 from = w[i + 1], c = colour; i += 2; r.page = page;
        do {                                            // a chain goes on until a word that says so
          Record s = r; u32 c0 = c, c1 = shaded ? w[i++] & 0xffffff : c, e = w[i++];
          int x0 = (s16)((from & 0x7ff) << 5) >> 5, y0 = (s16)((from >> 16 & 0x7ff) << 5) >> 5, x1 = (s16)((e & 0x7ff) << 5) >> 5, y1 = (s16)((e >> 16 & 0x7ff) << 5) >> 5;
          from = e; c = c1;
          bool flatter = abs(x1 - x0) >= abs(y1 - y0);
          if (flatter ? x1 < x0 : y1 < y0) { std::swap(x0, x1); std::swap(y0, y1); std::swap(c0, c1); }
          x0 += dx; x1 += dx; y0 += dy; y1 += dy; s.n = 4; s.lens = own();
          for (int q = 0; q < 4; q++) {
            bool end = flatter ? q & 1 : q & 2; s.colour[q] = end ? c1 : c0; s.sx[q] = end ? x1 : x0; s.sy[q] = end ? y1 : y0;
            if (flatter) { s.x[q] = unit(column(end ? x1 + 1 : x0)); s.y[q] = (int)floor((end ? y1 : y0) * (double)height / lines) + (q >> 1) - height / 2; }
            else { s.x[q] = unit((int)floor((end ? x1 : x0) * 256. / columns) + (q & 1)); s.y[q] = row_at(end ? y1 + 1 : y0) - height / 2; }
          }
          draw(s);
        } while (chain && i < k && (w[i] & 0xf000f000) != 0x50005000);
        if (chain) i++;
        continue;
      } else if (op >> 5 == 3) {
        int x = (s16)((w[i + 1] & 0x7ff) << 5) >> 5, y = (s16)((w[i + 1] >> 16 & 0x7ff) << 5) >> 5, u = 0, v = 0, wide, tall; i += 2;
        if (op & 4) { u = w[i] & 255; v = w[i] >> 8 & 255; r.clut = w[i] >> 16; i++; }
        switch (op >> 3 & 3) { case 0: wide = w[i] & 1023; tall = w[i] >> 16 & 511; i++; break; case 1: wide = tall = 1; break; case 2: wide = tall = 8; break; default: wide = tall = 16; }
        r.page = page; flat(x, y, x + wide, y + tall, dx, dy);
        for (int q = 0; q < 4; q++) { r.u[q] = std::min(255, u + (q & 1 ? wide : 0)); r.v[q] = std::min(255, v + (q & 2 ? tall : 0)); }
        r.mixed = 2;                                    // (as large as on the screen)
      } else if (op == 2) {                             // a fill knows neither offset nor clipping
        int x = w[i + 1] & 0x3f0, y = w[i + 1] >> 16 & 511, wide = ((w[i + 2] & 1023) + 15) & ~15, tall = w[i + 2] >> 16 & 511; i += 3;
        bool next = known && (x < to.first || x >= to.first + columns || y < to.second || y >= to.second + lines);
        std::pair<int, int> here = known && !next ? to : std::pair<int, int>{x, y};     // it comes with the drawing environment,
        r.clip[0] = r.clip[1] = 0; r.clip[2] = columns - 1; r.clip[3] = lines - 1;       // maybe the next picture's
        r.op = 0x28; flat(x, y, x + wide, y + tall, -here.first, -here.second);
        if (next) { later.push_back(r); continue; }
      } else {
        if (op == 0xe1) page = w[i] & 0x7ff; else if (op == 0xe2) window = w[i] & 0xfffff;
        else if (op == 0xe3) { clip[0] = w[i] & 1023; clip[1] = w[i] >> 10 & 511; } else if (op == 0xe4) { clip[2] = w[i] & 1023; clip[3] = w[i] >> 10 & 511; }
        if (op == 0xe5) { ox = (s16)((w[i] & 0x7ff) << 5) >> 5; oy = (s16)((w[i] >> 11 & 0x7ff) << 5) >> 5; }
        if (op >> 5 == 5 && i + 3 < k) {                // its words follow, maybe in the next parts of the list, too
          u32 all = ((((w[i + 2] & 0xffff) - 1 & 1023) + 1) * (((w[i + 2] >> 16) - 1 & 511) + 1) + 1) / 2, here = std::min(k - i - 3, all);
          image = all - here; i += here;
        }
        i += op >> 5 == 4 ? 4 : op >> 5 == 5 || op >> 5 == 6 ? 3 : 1; continue;
      }
      draw(r);
    }
  }
  finish(); fclose(out); fclose(uploads); fclose(looks); fclose(few);
  fprintf(stderr, "drawn 1, 2, 3 pictures ahead: %d %d %d\n", pictures_later[1], pictures_later[2], pictures_later[3]);
  FILE *f = fopen((run + "/lens.bin").c_str(), "wb"); for (Lens &l : lenses) fwrite(l.m, 4, 12, f); fclose(f);
  fprintf(stderr, "%zu pictures; surfaces that show: %.1f solid, %.1f with holes, %.1f half, %.1f add, %.1f subtract, %.1f quarter; %.0f triangles, %.0f spans\n", pictures,
          (double)shown[0] / pictures, (double)shown[1] / pictures, (double)shown[2] / pictures, (double)shown[3] / pictures, (double)shown[4] / pictures, (double)shown[5] / pictures, (double)triangles / pictures, (double)spans / pictures);
  fprintf(stderr, "%.0f dots a picture in place of %.0f triangles\n", (double)all_dots / pictures, (double)saved / pictures);
  fprintf(stderr, "left out: %.1f that add light, with %.0f pixels\n", (double)thinned / pictures, (double)thinned_pixels / pictures);
  fprintf(stderr, "over black: %.1f half, %.1f quarter\n", (double)shown[6] / pictures, (double)shown[7] / pictures);
  fprintf(stderr, "pixels: %.0f solid, %.0f with holes, %.0f half, %.0f add, %.0f subtract, %.0f quarter, %.0f nothing; %zu matrices\n",
          (double)pixels[0] / pictures, (double)pixels[1] / pictures, (double)pixels[2] / pictures, (double)pixels[3] / pictures, (double)pixels[4] / pictures, (double)pixels[5] / pictures, (double)bare / pictures, lenses.size());
}
