/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
 * Auralis - живая картина звука, посчитанная по точкам. Волна - это высота в каждом столбце, поэтому заливку, свечение и отражение
 * дешевле вычислить прямо здесь (векторными командами), чем собирать из десятка слоёв с размытием на видеокарте.
 * На выходе одна готовая картинка с прозрачностью. Со звуковым потоком этот файл никак не связан. */
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#if defined(__x86_64__) && defined(__GNUC__) && !defined(__clang__)
#define FAST __attribute__((target_clones("arch=x86-64-v3", "default"), noinline))
#else
#define FAST
#endif
#define NB 96
#define NW 54
#define PIf 3.14159265f
#define MAXW 8192

#define NK 72
#define NBAR 40
#define NG 48
#define NN 24
typedef struct { float slow, lit, held, f; int on; } Key;                                 /* клавиша: нажата ли и как светится */
typedef struct { int key; float y, len, f; int grow, live; } Bar;                          /* полоска над клавишей */
typedef struct { float a, slow, ph; } Str;
typedef struct { float x; int pos, kind; float lit, b, e; } Note;
#define SP 130
typedef struct { float x, y, vx, vy, life, span, r, c; } Spark;
typedef struct { float lay[3][NW], idle, ker[NW][34]; int k0[NW], kn[NW]; float *mem; size_t cap;
  float dt; Spark sp[SP]; unsigned rnd; Key key[NK]; Bar bar[NBAR]; int kn_, began; Str str[6]; float gro[NG], spin, run; Note note[NN]; float nslow[NB], bslow, loud; uint8_t *mix; size_t mcap; } Vis;
typedef struct { float w, h, clear, scale, t, bass; int pw, ph, dark; float c[3][3], fg[3]; } Pic;      /* c - три цвета палитры */

static inline float cl01(float x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
static inline float minf(float a, float b) { return a < b ? a : b; }
static inline float maxf(float a, float b) { return a > b ? a : b; }
static inline void pal3(const Pic *p, float t, float *o) { t = cl01(t) * 2; int i = t >= 1; t -= i; for (int k = 0; k < 3; k++) o[k] = p->c[i][k] + (p->c[i + 1][k] - p->c[i][k]) * t; }

Vis *au_vis_new(void) {
  Vis *v = calloc(1, sizeof *v); v->idle = 1;
  for (int i = 0; i < NW; i++) {                       /* холм выше соседей - ещё выше: рельеф вместо плато */
    float c = i / (float)(NW - 1) * (NB - 1), a[34], b[34], sa = 0, sb = 0; int j0 = (int)c - 16, j1 = (int)c + 18; if (j0 < 0) j0 = 0; if (j1 > NB) j1 = NB;
    for (int j = j0; j < j1; j++) { float x = (j - c) / 1.7f, y = (j - c) / 8; sa += a[j - j0] = expf(-x * x / 2); sb += b[j - j0] = expf(-y * y / 2); }
    v->k0[i] = j0; v->kn[i] = j1 - j0; for (int j = 0; j < j1 - j0; j++) v->ker[i][j] = 2 * a[j] / sa - b[j] / sb;
  }
  return v;
}
void au_vis_free(Vis *v) { free(v->mix); free(v->mem); free(v); }

/* плавно вести полосы и пики к свежему спектру; возвращает самую громкую полосу */
float au_follow(const uint8_t *raw, float *b, float *pk, int n, float dt) {
  float up = 1 - expf(-dt * 32), dn = 1 - expf(-dt * 7), m = 0;
  for (int i = 0; i < n; i++) { float r = raw[i] / 255.f, v = b[i]; m = maxf(m, r); b[i] = v += (r - v) * (r > v ? up : dn); pk[i] = v > pk[i] ? v : maxf(v, pk[i] - dt * .22f); }
  return m;
}

/* три слоя: первый идёт за звуком, второй за первым, третий за вторым */
void au_vis_flow(Vis *v, const float *b, float t, float dt, int quiet) {
  v->dt = dt;
  v->idle += (quiet - v->idle) * (1 - expf(-dt * 2.4f)); float *a = v->lay[0], up = 1 - expf(-dt * 20), dn = 1 - expf(-dt * 6.5f);
  for (int i = 0; i < NW; i++) {
    float x = i / (float)(NW - 1), s = 0; for (int j = 0; j < v->kn[i]; j++) s += b[v->k0[i] + j] * v->ker[i][j];
    s = s > 0 ? 1 - expf(-2 * powf(s, 1.45f)) : 0;
    s = maxf(s, (.15f + .07f * sinf(x * 7 + t * .8f) + .05f * sinf(x * 12.5f - t * .55f)) * v->idle);
    s += (.030f * sinf(x * 10 - t * 1.5f) + .018f * sinf(x * 19 + t * 1.1f)) * minf(1, s * 3);
    a[i] += (s - a[i]) * (s > a[i] ? up : dn);
  }
  for (int l = 1; l < 3; l++) { float *s = v->lay[l - 1], *d = v->lay[l], k = 1 - expf(-dt * (l == 1 ? 7.f : 3.6f)), k0 = l == 1 ? 2.3f : 1.5f;
    for (int i = 0; i < NW; i++) { float x = (s[i ? i - 1 : 0] + 2 * s[i] + s[i + 1 < NW ? i + 1 : NW - 1]) / 4; d[i] += (x * (1 + .16f * sinf(i * 3.f / NW * k0 - t * .9f * k0)) - d[i]) * k; } }
}

/* ───────── волна ───────── */
/* Мягкое (свечение и отражение) считается на редкой сетке: размытому подробности не нужны. */
typedef struct { int w, h, at, on[2]; float step, y0, *a, *up[2]; } Soft;
/* Все слои волны в одном столбце одного цвета, поэтому складывать их по цветам незачем: перемножается только прозрачность T,
 * а цвет добавляется один раз в конце. Функции нарочно крошечные: компилятор превращает каждую в векторные команды (по 8 точек). */
FAST static void lay_soft(float *restrict T, const float *restrict m, float k, int n) { for (int x = 0; x < n; x++) T[x] *= 1 - m[x] * k; }
FAST static void lay_fill(float *restrict T, const float *restrict F, const float *restrict S, float y, float sc, float k, int n) { for (int x = 0; x < n; x++) { float a = (y - F[x]) * S[x] * sc + .5f; a = a < 0 ? 0 : a; T[x] *= 1 - (a > 1 ? 1 : a) * k; } }
FAST static void lay_line(float *restrict T, const float *restrict E, const float *restrict F, const float *restrict S, float y, float sc, float hw, float k, int n) { for (int x = 0; x < n; x++) { float a = (hw - fabsf(y - F[x]) * S[x]) * sc + .5f; a = a < 0 ? 0 : a; T[x] *= 1 - (a > 1 ? 1 : a) * k * E[x]; } }
FAST static void over_row(float *restrict r, float *restrict g, float *restrict b, float *restrict a, const float *restrict T, const float *restrict U, const float *restrict R, const float *restrict G, const float *restrict B, int n) {
  for (int x = 0; x < n; x++) { float q = T[x], z = 1 - q, u = U[x], w = 1 - u; r[x] = (r[x] * q + R[x] * z) * u + w; g[x] = (g[x] * q + G[x] * z) * u + w; b[x] = (b[x] * q + B[x] * z) * u + w; a[x] = (a[x] * q + z) * u + w; } }
FAST static void stretch(float *restrict o, const float *restrict t, float k, int n) { for (int x = 0; x < n; x++) { float u = (x + .5f) * k + .5f; int i = (int)u; u -= i; o[x] = t[i] + (t[i + 1] - t[i]) * u; } }
FAST static void mix_rows(float *restrict o, const float *restrict p, const float *restrict q, float a, float b, int n) { for (int x = 0; x < n; x++) o[x] = p[x] * a + q[x] * b; }
FAST static void add_row(float *restrict o, const float *restrict p, float q, int n) { for (int x = 0; x < n; x++) o[x] += p[x] * q; }
FAST static void pack(uint32_t *restrict d, const float *restrict r, const float *restrict g, const float *restrict b, const float *restrict a, const float *restrict q, int w) {
  for (int x = 0; x < w; x++) { int B = (int)(b[x] * 255 + q[x]), G = (int)(g[x] * 255 + q[x]), R = (int)(r[x] * 255 + q[x]), A = (int)(a[x] * 255 + q[x]); A = A > 255 ? 255 : A; B = B > A ? A : B; G = G > A ? A : G; R = R > A ? A : R; d[x] = (uint32_t)B | (uint32_t)G << 8 | (uint32_t)R << 16 | (uint32_t)A << 24; } }
static float *need(Vis *v, size_t n) { if (v->cap < n) { free(v->mem); v->mem = aligned_alloc(64, (n * 4 + 63) & ~63ul); v->cap = n; } return v->mem; }

static void soft_blur(Soft *s, float sigma, float *tmp) {
  float g[17], z = 0; int r = (int)ceilf(sigma * 3 / s->step); if (r > 8) r = 8;
  for (int i = -r; i <= r; i++) { float x = i * s->step / sigma; z += g[i + r] = expf(-x * x / 2); } for (int i = 0; i <= 2 * r; i++) g[i] /= z;
  int w = s->w, h = s->h; memset(tmp, 0, sizeof(float) * w * h);
  for (int y = 0; y < h; y++) for (int k = -r; k <= r; k++) { if (y + k < 0 || y + k >= h) continue; add_row(tmp + y * w, s->a + (y + k) * w, g[k + r], w); }
  memset(s->a, 0, sizeof(float) * w * h);
  for (int y = 0; y < h; y++) for (int k = -r; k <= r; k++) { int a = k < 0 ? -k : 0, b = k > 0 ? w - k : w; add_row(s->a + y * w + a, tmp + y * w + k + a, g[k + r], b - a); }
}
/* Строка редкой сетки, растянутая до полного размера. Соседние строки картинки берут одни и те же две строки сетки, поэтому растянутые держим в памяти. */
static int soft_row(Soft *s, float y, float sx, int n, float *o, float *t) {
  float v = (y - s->y0) / s->step - .5f; int j = (int)floorf(v); if (j < -1 || j >= s->h) return 0; v -= j;
  if (s->at != j) {
    float *z = s->up[0]; if (s->at == j - 1) { s->up[0] = s->up[1]; s->up[1] = z; s->on[0] = s->on[1]; }
    for (int k = s->at == j - 1; k < 2; k++) { int q = j + k; float m = 0; if (q >= 0 && q < s->h) { memcpy(t + 1, s->a + q * s->w, s->w * 4); for (int x = 1; x <= s->w; x++) m = maxf(m, t[x]); }
      if ((s->on[k] = m > .002f)) { t[0] = t[s->w + 1] = t[s->w + 2] = 0; stretch(s->up[k], t, sx / s->step, n); } else memset(s->up[k], 0, n * 4); }
    s->at = j;
  }
  if (!s->on[0] && !s->on[1]) return 0;
  mix_rows(o, s->up[0], s->up[1], 1 - v, v, n); return 1;
}

/* Рисует строки [y0; возвращаемое значение) в out; y0 - первая непустая строка. */
int au_wave(Vis *v, const Pic *p, uint8_t *out, int stride, int *first) {
  const int W = p->pw > MAXW ? MAXW : p->pw, H = p->ph; const float sc = p->scale, w = p->w, h = p->h, base = h * .735f, amp = h * .5f, px = 1 / sc;
  const float span = w > p->clear * 2.2f ? w - p->clear : w; int N = (int)ceilf(span * sc); if (N > W) N = W;
  Soft s1 = {.step = 4}, s2 = {.step = 2}, s3 = {.step = 2}; s1.w = (int)ceilf(span / 4) + 1; s2.w = s3.w = (int)ceilf(span / 2) + 1;
  /* высоты трёх слоёв в каждом столбце: кубический B-сплайн */
  float cp[3][NW + 2], top = base; static const float sk[3] = {1, 1.10f, 1.16f}; float loud = 0;
  for (int l = 0; l < 3; l++) { for (int i = 0; i < NW; i++) { float e = sinf(PIf / 2 * minf(1, minf(i / (NW * .10f), (NW - 1 - i) / (NW * .16f)))); cp[l][i + 1] = base - amp * sk[l] * e * e * v->lay[l][i]; top = minf(top, cp[l][i + 1]); if (!l) loud = maxf(loud, v->lay[0][i]); } cp[l][0] = cp[l][1]; cp[l][NW + 1] = cp[l][NW]; }
  loud = minf(1, loud * 1.5f);
  float ytop = floorf(maxf(0, top - 34) / 8) * 8, ybot = minf(h, base + amp * .36f + 12); int Y0 = (int)(ytop * sc), Y1 = (int)ceilf(ybot * sc); if (Y1 > H) Y1 = H;
  s1.y0 = s2.y0 = ytop; s1.h = (int)ceilf((base + 32 - ytop) / 4) + 1; s2.h = (int)ceilf((base + 14 - ytop) / 2) + 1; s3.y0 = base - 9; s3.h = (int)ceilf((amp * .42f + 20) / 2) + 1;
  size_t P = (W + 71) & ~7; float *m = need(v, P * 36 + 2 * ((size_t)s1.w * s1.h + (size_t)s2.w * s2.h + (size_t)s3.w * s3.h) + 4096), *R_[36]; for (int i = 0; i < 36; i++) R_[i] = m + P * i;
  float *q = m + P * 36; s1.a = q; q += s1.w * s1.h; s2.a = q; q += s2.w * s2.h; s3.a = q; q += s3.w * s3.h; float *tmp = q;
  Soft *sa[3] = {&s1, &s2, &s3}; for (int i = 0; i < 3; i++) { sa[i]->at = -9; sa[i]->up[0] = R_[27 + 2 * i]; sa[i]->up[1] = R_[28 + 2 * i]; } float *T = R_[8], *U = R_[9];
  float *restrict r = R_[0], *restrict g = R_[1], *restrict b = R_[2], *restrict al = R_[3], *restrict cr = R_[4], *restrict cg = R_[5], *restrict cb = R_[6], *restrict ea = R_[7], *restrict sf = R_[20], *restrict st = R_[21];
  float *f[3] = {R_[11], R_[12], R_[13]}, *n[3] = {R_[14], R_[15], R_[16]}, *restrict hr = R_[17], *restrict hg = R_[18], *restrict hb = R_[19], *restrict ha = R_[22];
  float dx = span / (NW - 1), lo[3] = {1e9f, 1e9f, 1e9f};
  for (int l = 0; l < 3; l++) for (int x = 0; x < N; x++) { float u = minf((x + .5f) * px / dx, NW - 1.001f); int i = (int)u; u -= i; const float *c = cp[l] + i; float d = i + 3 < NW + 2 ? c[3] : c[2], u2 = u * u, u3 = u2 * u;
    f[l][x] = ((1 - 3 * u + 3 * u2 - u3) * c[0] + (4 - 6 * u2 + 3 * u3) * c[1] + (1 + 3 * u + 3 * u2 - 3 * u3) * c[2] + u3 * d) / 6;
    float k = ((-1 + 2 * u - u2) * c[0] + (-4 * u + 3 * u2) * c[1] + (1 + 2 * u - 3 * u2) * c[2] + u2 * d) / 2 / dx; n[l][x] = 1 / sqrtf(1 + k * k); lo[l] = minf(lo[l], f[l][x]); }
  /* цвета вдоль волны; у линий концы сходят на нет */
  for (int x = 0; x < N; x++) { float c[3], t = (x + .5f) * px / span, i = t * 8, a[2]; pal3(p, t, c); cr[x] = c[0]; cg[x] = c[1]; cb[x] = c[2]; int k = (int)i; if (k > 7) k = 7; i -= k; for (int j = 0; j < 2; j++) a[j] = minf(1, minf(k + j, (8 - k - j) / 1.5f)); float e = a[0] + (a[1] - a[0]) * i; ea[x] = e; }
  static const float hs[5] = {0, .18f, .5f, .82f, 1}, hk[5] = {0, .45f, .45f, .22f, 0};
  for (int x = 0; x < W; x++) { float t = (x + .5f) / W; int i = t < .18f ? 0 : t < .5f ? 1 : t < .82f ? 2 : 3; t = (t - hs[i]) / (hs[i + 1] - hs[i]); int ci[5] = {0, 0, 1, 2, 2}; ha[x] = hk[i] + (hk[i + 1] - hk[i]) * t; float *o[3] = {hr, hg, hb}; for (int k = 0; k < 3; k++) { float A = p->c[ci[i]][k] * hk[i], B = p->c[ci[i + 1]][k] * hk[i + 1]; o[k][x] = A + (B - A) * t; } }
  /* свечение: след линии на редкой сетке, потом размытие */
  for (int pass = 0; pass < 2; pass++) { Soft *s = pass ? &s2 : &s1; float half = pass ? 2 : 4.5f; memset(s->a, 0, sizeof(float) * s->w * s->h);
    for (int x = 0; x < s->w; x++) for (int k = 0; k < 2; k++) { int X = (int)((x + .25f + k * .5f) * s->step * sc); if (X >= N) continue; float hw = half / n[0][X], a = (f[0][X] - hw - s->y0) / s->step, c = (f[0][X] + hw - s->y0) / s->step; for (int y = (int)maxf(0, a); y < s->h && y < c; y++) s->a[y * s->w + x] += .5f * ea[X] * maxf(0, minf(y + 1, c) - maxf(y, a)); }
    soft_blur(s, pass ? 3 : 10, tmp); }
  memset(s3.a, 0, sizeof(float) * s3.w * s3.h);
  for (int x = 0; x < s3.w; x++) { int X = (int)((x + .5f) * 2 * sc); if (X >= N) continue; float a = (base + 1 - s3.y0) / 2, c = (base + 1 + (base - f[0][X]) * .36f - s3.y0) / 2; for (int y = (int)a; y < s3.h && y < c; y++) s3.a[y * s3.w + x] = maxf(0, minf(y + 1, c) - maxf(y, a)); }
  soft_blur(&s3, 2.5f, tmp);
  /* едва заметный растр убирает «ступени» на плавных переходах */
  static const float dith[4][4] = {{.03f, .53f, .16f, .66f}, {.78f, .28f, .91f, .41f}, {.22f, .72f, .09f, .59f}, {.97f, .47f, .84f, .34f}}; const float *dq[4] = {R_[23], R_[24], R_[25], R_[26]}; for (int i = 0; i < 4; i++) for (int x = 0; x < W; x++) R_[23 + i][x] = dith[i][x & 3];
  const float g1 = (.20f + .30f * loud) * (p->dark ? 1 : .6f), g2 = .45f * (p->dark ? 1 : .6f), mt = base - amp * .95f, r0 = p->dark ? .30f : .22f; static const float fm[3] = {.80f, .46f, .34f}, sm[3] = {0, .34f, .20f};
  for (int Y = Y0; Y < Y1; Y++) {
    float y = (Y + .5f) * px; memset(r, 0, W * 4); memset(g, 0, W * 4); memset(b, 0, W * 4); memset(al, 0, W * 4); for (int x = 0; x < N; x++) T[x] = U[x] = 1;
    float hc = cl01((base + .5f - y) * sc + .5f) * cl01((y - base + .5f) * sc + .5f); if (hc > 0) for (int x = 0; x < W; x++) { r[x] = hr[x] * hc; g[x] = hg[x] * hc; b[x] = hb[x] * hc; al[x] = ha[x] * hc; }
    if (y > base) { float t = (y - base) / (amp * .36f), k = t < .45f ? r0 + (.10f - r0) * t / .45f : t < 1 ? .10f * (1 - t) / .55f : 0; if (k > 0 && soft_row(&s3, y, px, N, sf, st)) lay_soft(T, sf, k, N); }
    float t = cl01((y - mt) / (base - mt)), mk = t < .55f ? 1 - .45f * t / .55f : .55f * (1 - t) / .45f; mk *= cl01((base - y) * sc + .5f);
    for (int l = 2; l >= 0; l--) { const float *F = f[l], *S = n[l];
      if (y > lo[l] - 1 && mk > 0) lay_fill(T, F, S, y, sc, fm[l] * mk, N);
      if (l && y > lo[l] - 2 && y < base + 2) lay_line(T, ea, F, S, y, sc, .6f, sm[l], N); }
    if (soft_row(&s1, y, px, N, sf, st)) lay_soft(T, sf, g1, N);
    if (soft_row(&s2, y, px, N, sf, st)) lay_soft(T, sf, g2, N);
    if (y > lo[0] - 3 && y < base + 3) { lay_line(T, ea, f[0], n[0], y, sc, 1.2f, 1, N); if (p->dark) lay_line(U, ea, f[0], n[0], y, sc, .45f, .55f * minf(1, .9f * sc), N); }
    over_row(r, g, b, al, T, U, cr, cg, cb, N);
    pack((uint32_t *)(out + (size_t)(Y - Y0) * stride), r, g, b, al, dq[Y & 3], W);
  }
  *first = Y0; return Y1;
}

/* строка готовой картинки: умноженная прозрачность, лёгкий растр против ступеней. Пустые строки пропускаются */
FAST static void row8(uint32_t *restrict o, const float *restrict q, const float *restrict d, int n) {
  for (int x = 0; x < n; x++) { int R = (int)(q[4 * x] * 255 + d[x & 7]), G = (int)(q[4 * x + 1] * 255 + d[x & 7]), B = (int)(q[4 * x + 2] * 255 + d[x & 7]), A = (int)(q[4 * x + 3] * 255 + d[x & 7]); A = A > 255 ? 255 : A; R = R > A ? A : R; G = G > A ? A : G; B = B > A ? A : B; o[x] = (uint32_t)B | (uint32_t)G << 8 | (uint32_t)R << 16 | (uint32_t)A << 24; } }
FAST static float peak4(const float *restrict q, int n) { float m = 0; for (int i = 0; i < n; i++) m = q[i] > m ? q[i] : m; return m; }
static void line8(uint8_t *out, const float *q, int y, int W) { float d[8]; if (peak4(q, W * 4) < .0005f) { memset(out, 0, W * 4); return; } for (int x = 0; x < 8; x++) d[x] = ((x * 5 + y * 3) & 7) / 8.f + .06f; row8((uint32_t *)out, q, d, W); }
static void store(const float *m, int W, int H, uint8_t *out, int stride) { for (int y = 0; y < H; y++) line8(out + (size_t)y * stride, m + 4 * (size_t)y * W, y, W); }
/* ───────── столбики и орбита ───────── */
static inline float w_(const Pic *p, float clear) { return p->clear > 0 && p->w > p->clear * 2.2f ? p->w - clear : p->w; }
typedef struct { float *a; int w, h; } Buf;                                                                    /* RGBA с умноженной прозрачностью */
static inline void dot(float *o, const float *c, float a) { float q = 1 - a; o[0] = o[0] * q + c[0] * a; o[1] = o[1] * q + c[1] * a; o[2] = o[2] * q + c[2] * a; o[3] = o[3] * q + a; }
static void values(Vis *v, const float *b, const Pic *p, int n, float *o) {
  for (int i = 0; i < n; i++) { int j = (int)(i * (NB / (float)n)); float x = i / (float)n, z = .10f + .05f * sinf(x * 9 + p->t * .9f) + .035f * sinf(x * 17 - p->t * .6f); o[i] = maxf(powf(b[j < NB ? j : NB - 1], 1.25f), z * v->idle * powf(sinf(PIf * x), .6f)); }
}
static void capsule(Buf *B, float s, float x0, float y0, float x1, float y1, float hw, const float *c, float al) {
  int a = (int)floorf((minf(x0, x1) - hw) * s - 1), b = (int)ceilf((maxf(x0, x1) + hw) * s + 1), u = (int)floorf((minf(y0, y1) - hw) * s - 1), v = (int)ceilf((maxf(y0, y1) + hw) * s + 1); if (a < 0) a = 0; if (u < 0) u = 0; if (b > B->w) b = B->w; if (v > B->h) v = B->h;
  float dx = x1 - x0, dy = y1 - y0, L = dx * dx + dy * dy + 1e-9f;
  for (int y = u; y < v; y++) for (int x = a; x < b; x++) { float X = (x + .5f) / s - x0, Y = (y + .5f) / s - y0, t = cl01((X * dx + Y * dy) / L), e = X - t * dx, f = Y - t * dy, k = cl01((hw - sqrtf(e * e + f * f)) * s + .5f); if (k > 0) dot(B->a + 4 * ((size_t)y * B->w + x), c, k * al); }
}
static void ring(Buf *B, float s, float cx, float cy, float r, float a0, float a1, const float *c, float al) { /* тонкая дуга: одна плотность, без бусин на стыках */
  int u = (int)maxf(0, (cy - r - 2) * s), v = (int)minf(B->h, (cy + r + 2) * s); float mid = (a0 + a1) / 2 * PIf / 180, half = (a1 - a0) / 2 * PIf / 180, cm = cosf(mid), sn = sinf(mid), lim = cosf(half);
  for (int y = u; y < v; y++) { float Y = (y + .5f) / s - cy, o = (r + 2) * (r + 2) - Y * Y, i = (r - 2) * (r - 2) - Y * Y; if (o <= 0) continue; float xo = sqrtf(o), xi = i > 0 ? sqrtf(i) : 0;
    for (int side = -1; side <= 1; side += 2) { float A = cx + (side < 0 ? -xo : xi), Z = cx + (side < 0 ? -xi : xo); for (int x = (int)maxf(0, A * s); x < Z * s + 1 && x < B->w; x++) { if (side > 0 && xi == 0 && x < cx * s) continue; if (side < 0 && xi == 0 && x >= cx * s) break; float X = (x + .5f) / s - cx, d = sqrtf(X * X + Y * Y), k = cl01((.75f - fabsf(d - r)) * s + .5f); if (k > 0 && (X * cm + Y * sn) / d >= lim) dot(B->a + 4 * ((size_t)y * B->w + x), c, k * al); } } }
}
void au_bars(Vis *v, const Pic *p, const float *bands, const float *peaks, uint8_t *out, int stride) {
  const float clr = p->clear + 24, span = w_(p, clr);          /* справа живёт ручка усиления: столбики заканчиваются перед ней */
  int n = (int)(span / 15), W = p->pw, H = p->ph; n = n < 24 ? 24 : n > 72 ? 72 : n; float val[72], s = p->scale, bw = span / n, base = p->h * .78f, h = p->h, hw = bw * .32f, *m = need(v, (size_t)W * H * 4 + 16); values(v, bands, p, n, val); memset(m, 0, (size_t)W * H * 16);
  for (int i = 0; i < n; i++) { float x0 = i * bw + bw * .18f, cx = x0 + hw, hh = maxf(4, val[i] * h * .70f), rh = hh * .26f, pk = powf(peaks[(int)(i * (NB / (float)n))], 1.25f), c[3]; int a = (int)maxf(0, x0 * s - 1), b = (int)minf(W, (x0 + 2 * hw) * s + 2);
    for (int part = 0; part < 2; part++) { float t = part ? base + 5 : base - hh, L = part ? rh : hh, r = minf(hw, L / 2), cy = t + L / 2; for (int y = (int)maxf(0, t * s - 1); y < H && y < (t + L) * s + 1; y++) { float Y = (y + .5f) / s, al; if (part) { pal3(p, 0, c); al = .35f * (1 - cl01((Y - base) / (h - base))); } else { pal3(p, (base - Y) / (base - h * .08f), c); al = 1; }
        for (int x = a; x < b; x++) { float dx = maxf(0, fabsf((x + .5f) / s - cx) - hw + r), dy = maxf(0, fabsf(Y - cy) - L / 2 + r), k = cl01((r - sqrtf(dx * dx + dy * dy)) * s + .5f); if (k > 0) dot(m + 4 * ((size_t)y * W + x), c, k * al); } } }
    if (pk > .03f) { float t = base - pk * h * .70f - 6; pal3(p, pk, c); for (int y = (int)maxf(0, t * s - 1); y < H && y < (t + 2) * s + 1; y++) { float k = cl01((y + 1) - t * s) * cl01((t + 2) * s - y); for (int x = a; x < b; x++) { float q = k * cl01((x + 1) - x0 * s) * cl01((x0 + 2 * hw) * s - x); if (q > 0) dot(m + 4 * ((size_t)y * W + x), c, q * .9f); } } } }
  store(m, W, H, out, stride);
}
void au_orbit(Vis *v, const Pic *p, const float *bands, uint8_t *out, int stride) {
  int W = p->pw, H = p->ph; float val[48], s = p->scale, h = p->h, cx = p->w / 2, cy = h / 2; if (p->clear > 0 && p->w < 420) { cx = (p->w - p->clear) / 2; cy = h - 60; h *= .62f; }      /* в мини-окне - под названием, слева от ручки */
  float r = h * .23f, bass = 0, c[3], *m = need(v, (size_t)W * H * 4 + 16); values(v, bands, p, 48, val); memset(m, 0, (size_t)W * H * 16); Buf B = {m, W, H}; for (int i = 0; i < 10; i++) bass += val[i] / 10;
  float R = h * (.5f + .25f * bass), ga = .32f + .4f * bass; pal3(p, .45f, c);
  for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { float X = (x + .5f) / s - cx, Y = (y + .5f) / s - cy, d = sqrtf(X * X + Y * Y) / R; if (d < 1) dot(m + 4 * ((size_t)y * W + x), c, ga * (d < .45f ? 1 - .65f * d / .45f : .35f * (1 - d) / .55f)); }
  for (int i = 0; i < 96; i++) { float x = val[i < 48 ? i : 95 - i], a = 2 * PIf * i / 96 + PIf / 2, r0 = r * (1 + .12f * bass), r1 = r0 + 3 + x * h * .27f; pal3(p, minf(1, x * 1.3f), c); capsule(&B, s, cx + r0 * cosf(a), cy + r0 * sinf(a), cx + r1 * cosf(a), cy + r1 * sinf(a), 1.5f, c, 1); }
  for (int j = 0; j < 3; j++) { float rr = r * (1.9f + j * .75f) + 6 * sinf(p->t * .7f + j), q = j * 9 + p->t * 5, z = p->t * 5 - j * 9; ring(&B, s, cx, cy, rr, 200 + q, 340 + z, p->fg, .10f); ring(&B, s, cx, cy, rr, 20 + q, 160 + z, p->fg, .10f); }
  store(m, W, H, out, stride);
}

/* ───────── клавиши, струны, пластинка, ноты, искры ───────── */
static float curve(const float *a, float u, float *k) { /* гладкая кривая по NW точкам; k - наклон */
  float x = cl01(u) * (NW - 1); int i = (int)x; if (i > NW - 2) i = NW - 2; x -= i; float p0 = a[i ? i - 1 : 0], p1 = a[i], p2 = a[i + 1], p3 = a[i + 2 < NW ? i + 2 : NW - 1], x2 = x * x, x3 = x2 * x;
  *k = ((-1 + 2 * x - x2) * p0 + (-4 * x + 3 * x2) * p1 + (1 + 2 * x - 3 * x2) * p2 + x2 * p3) / 2 * (NW - 1); return ((1 - 3 * x + 3 * x2 - x3) * p0 + (4 - 6 * x2 + 3 * x3) * p1 + (1 + 3 * x + 3 * x2 - 3 * x3) * p2 + x3 * p3) / 6;
}
static float rnd(Vis *v) { if (!v->rnd) v->rnd = 9; v->rnd = v->rnd * 1664525u + 1013904223u; return (v->rnd >> 8) / 16777216.f; }
static int small_(const Pic *p) { return p->clear > 0 && p->w < 420; }
/* где картине можно быть по высоте: в «Студии» сверху название, снизу громкость; в мини-окне сверху название */
static void zone(const Pic *p, float *a, float *b) { *a = p->h * (small_(p) ? .40f : p->clear > 0 ? .31f : .06f); *b = p->h * (small_(p) ? .97f : p->clear > 0 ? .81f : .94f); }
static Buf blank(Vis *v, const Pic *p) { size_t n = (size_t)p->pw * p->ph * 4; float *m = need(v, n + 16); memset(m, 0, n * 4); return (Buf){m, p->pw, p->ph}; }
/* прямоугольник со скруглением, прозрачность меняется сверху вниз от a0 к a1 */
static void slab(Buf *B, float s, float x0, float y0, float x1, float y1, float r, const float *c, float a0, float a1) {
  int a = (int)maxf(0, x0 * s - 1), b = (int)minf(B->w, x1 * s + 2), u = (int)maxf(0, y0 * s - 1), v = (int)minf(B->h, y1 * s + 2); if (y1 <= y0 || x1 <= x0) return; r = minf(r, minf(x1 - x0, y1 - y0) / 2); float cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, hx = (x1 - x0) / 2 - r, hy = (y1 - y0) / 2 - r;
  for (int y = u; y < v; y++) { float Y = (y + .5f) / s, al = a0 + (a1 - a0) * cl01((Y - y0) / (y1 - y0)), dy = maxf(0, fabsf(Y - cy) - hy); if (al <= 0) continue; float *o = B->a + 4 * ((size_t)y * B->w + a);
    for (int x = a; x < b; x++, o += 4) { float dx = maxf(0, fabsf((x + .5f) / s - cx) - hx), k = dy == 0 ? cl01((r - dx) * s + .5f) : dx == 0 ? cl01((r - dy) * s + .5f) : cl01((r - sqrtf(dx * dx + dy * dy)) * s + .5f); if (k > 0) dot(o, c, k * al); } }
}
static void halo(Buf *B, float s, float X, float Y, float rx, float ry, const float *c, float al) {
  int x0 = (int)maxf(0, (X - rx) * s), x1 = (int)minf(B->w, (X + rx) * s + 1), y0 = (int)maxf(0, (Y - ry) * s), y1 = (int)minf(B->h, (Y + ry) * s + 1);
  for (int y = y0; y < y1; y++) for (int x = x0; x < x1; x++) { float dx = ((x + .5f) / s - X) / rx, dy = ((y + .5f) / s - Y) / ry, d = 1 - dx * dx - dy * dy; if (d > 0) dot(B->a + 4 * ((size_t)y * B->w + x), c, al * d * d); }
}
/* Какие ноты слышны: клавиша нажимается, когда её частота выделяется среди соседних и набирает силу, и отпускается, когда стихает. */
static void play(Vis *v, const Pic *p, const float *bands, int n) {
  float dt = minf(.05f, v->dt), b[NK]; if (v->kn_ != n) { v->kn_ = n; memset(v->key, 0, sizeof v->key); memset(v->bar, 0, sizeof v->bar); }
  for (int i = 0; i < n; i++) { float x = (.06f + .80f * i / n) * (NB - 1); int j = (int)x; x -= j; b[i] = bands[j] + (bands[j + 1] - bands[j]) * x; }
  for (int i = 0; i < n; i++) { Key *k = &v->key[i]; float near = 0; for (int j = -3; j <= 3; j++) if (j && i + j >= 0 && i + j < n) near = maxf(near, v->key[i + j].on ? 1 : 0);
    int top = i && i < n - 1 && b[i] >= b[i - 1] && b[i] >= b[i + 1]; k->held += dt;
    if (!k->on) { if (k->held > .09f && !near && ((top && b[i] > .10f && b[i] > k->slow * 1.05f + .015f) || (v->idle > .7f && rnd(v) < dt * .9f / n * 2))) { k->on = 1; k->held = 0; k->f = maxf(.35f, minf(1, .45f + b[i])); 
        int q = 0; for (int j = 1; j < NBAR; j++) if (!v->bar[j].live || (v->bar[q].live && v->bar[j].y > v->bar[q].y)) q = j; v->bar[q] = (Bar){i, 0, 0, k->f, 1, 1}; } }
    else if (k->held > (v->idle > .7f ? .45f : .11f) && (b[i] < k->slow * .98f || k->held > .9f)) { k->on = 0; k->held = 0; for (int j = 0; j < NBAR; j++) if (v->bar[j].key == i) v->bar[j].grow = 0; }
    k->slow += (b[i] - k->slow) * (1 - expf(-dt * 5)); k->lit += ((k->on ? k->f : 0) - k->lit) * (1 - expf(-dt * (k->on ? 40 : 7))); }
  for (int j = 0; j < NBAR; j++) { Bar *q = &v->bar[j]; if (!q->live) continue; float d = dt * .30f; if (q->grow) q->len += d; else q->y += d; if (q->y > 1.1f) q->live = 0; }
  (void)p;
}
static int black(int i) { i %= 12; return i == 1 || i == 3 || i == 6 || i == 8 || i == 10; }
/* Клавиши: звучащие ноты нажимают клавиши, и над ними поднимаются полоски длиной с ноту. */
void au_keys(Vis *v, const Pic *p, const float *bands, uint8_t *out, int stride) {
  float s = p->scale, span = w_(p, p->clear + 16), top, bot, x0 = p->clear > 0 ? (small_(p) ? 12 : 22) : 14, L = (p->clear > 0 ? span : p->w - 14) - x0; zone(p, &top, &bot); Buf B = blank(v, p);
  int oct = (int)(L / 7 / (small_(p) ? 15 : 24) + .5f); oct = oct < 2 ? 2 : oct > 5 ? 5 : oct; int n = oct * 12; float ww = L / (oct * 7), kh = minf((bot - top) * .36f, ww * 3.6f), yk = bot - kh, H = yk - top, dk[3] = {.03f, .05f, .07f}, lt[3] = {1, 1, 1}, c[3];
  play(v, p, bands, n);
  float cx[NK], hw[NK]; for (int i = 0, w = 0; i < n; i++) { if (black(i)) { cx[i] = x0 + w * ww; hw[i] = ww * .29f; } else { cx[i] = x0 + (w + .5f) * ww; hw[i] = ww * .5f - .7f; w++; } }
  for (int j = 0; j < NBAR; j++) { Bar *q = &v->bar[j]; if (!q->live || q->key >= n) continue; int i = q->key; float yb = yk - q->y * H, yt = yb - maxf(q->len * H, ww * .5f), f = cl01((yt - (yk - H)) / (H * .45f) + .25f) * q->f, w = black(i) ? hw[i] : hw[i] * .62f; if (yb < yk - H) continue; pal3(p, (i + .5f) / n, c);
    halo(&B, s, cx[i], (yt + yb) / 2, w + 11, (yb - yt) / 2 + 13, c, .30f * f); slab(&B, s, cx[i] - w, yt, cx[i] + w, yb, 4, c, .55f * f, .95f * f); }
  for (int i = 0; i < n; i++) if (v->key[i].lit > .02f) { pal3(p, (i + .5f) / n, c); halo(&B, s, cx[i], yk, ww * 1.5f, H * .30f, c, .34f * v->key[i].lit); }
  for (int pass = 0; pass < 2; pass++) for (int i = 0; i < n; i++) { if (black(i) != pass) continue; float l = v->key[i].lit, e = pass ? yk + kh * .60f : bot, dn = l * (pass ? 1.5f : 2); pal3(p, (i + .5f) / n, c);
    if (pass) { slab(&B, s, cx[i] - hw[i] - .8f, yk, cx[i] + hw[i] + .8f, e + dn + .8f, 2.5f, dk, p->dark ? 1 : .9f, p->dark ? 1 : .9f); slab(&B, s, cx[i] - hw[i], yk, cx[i] + hw[i], e + dn, 2, c, .10f + .9f * l, .22f + .75f * l); }
    else { if (!p->dark) slab(&B, s, cx[i] - hw[i] - .7f, yk, cx[i] + hw[i] + .7f, e + .8f, 3.5f, dk, .16f, .30f); slab(&B, s, cx[i] - hw[i], yk, cx[i] + hw[i], e, 3, lt, p->dark ? .62f : .90f, p->dark ? .86f : 1); slab(&B, s, cx[i] - hw[i], yk, cx[i] + hw[i], e, 3, c, .10f + .80f * l, .04f + .90f * l); if (!p->dark) slab(&B, s, cx[i] - hw[i], e - 2, cx[i] + hw[i], e, 2, dk, .10f, .22f); } }
  pal3(p, .5f, c); for (int x = 0; x < B.w; x++) { float u = ((x + .5f) / s - x0) / L; if (u < 0 || u > 1) continue; pal3(p, u, c); for (int y = (int)((yk - 1.5f) * s); y < yk * s; y++) if (y >= 0 && y < B.h) dot(B.a + 4 * ((size_t)y * B.w + x), c, .9f); }
  store(B.a, B.w, B.h, out, stride);
}
/* Струны: каждая дрожит от своей части звука, от баса к верхам. Размытая струна - это плотность, с которой она бывает в каждой точке. */
void au_strings(Vis *v, const Pic *p, const float *bands, uint8_t *out, int stride) {
  float s = p->scale, top, bot, x0 = 0, L = p->clear > 0 ? w_(p, p->clear + 6) : p->w, dt = minf(.05f, v->dt), c[3]; zone(p, &top, &bot); Buf B = blank(v, p); float gap = (bot - top) / 6.4f;
  for (int k = 1; k < 20; k++) { float x = x0 + L * (1 - powf(2, -k / 12.f)) * 1.35f; if (x > L - 8) break; slab(&B, s, x - .6f, top + gap * .25f, x + .6f, bot - gap * .25f, .5f, p->fg, .10f, .10f);      /* лады и метки грифа */
    if (k == 3 || k == 5 || k == 7 || k == 9 || k == 15) { float q = x - L * .5f * (powf(2, -(k - 1) / 12.f) - powf(2, -k / 12.f)) * 1.35f; halo(&B, s, q, (top + bot) / 2, 6, 6, p->fg, .28f); } }
  for (int i = 0; i < 6; i++) { float a = 0; int j0 = 3 + i * 13, j1 = j0 + 15; for (int j = j0; j < j1 && j < NB; j++) a = maxf(a, bands[j]); Str *q = &v->str[i];
    float hit = a - q->slow; q->slow += (a - q->slow) * (1 - expf(-dt * 6)); float to = maxf(minf(1, powf(a, 1.1f) * .80f + maxf(0, hit) * 3.4f), v->idle * (.10f + .07f * sinf(p->t * .7f + i * 1.3f))); q->a += (to - q->a) * (1 - expf(-dt * (to > q->a ? 30 : 3.2f))); q->ph += dt * (7 + i * 1.7f);
    float y0 = top + gap * (.7f + i), A = q->a * gap * .95f, th = 2.5f - i * .26f; int X1 = (int)minf(B.w, L * s);
    for (int x = 0; x < X1; x++) { float u = (x + .5f) / s / L, e = sinf(PIf * u), m2 = sinf(2 * PIf * u), m3 = sinf(3 * PIf * u), w1 = .72f + .1f * sinf(q->ph * .21f + i), E = A * fabsf(w1 * e) + A * .30f * fabsf(m2) + A * .12f * fabsf(m3), Y = A * (w1 * e * sinf(q->ph) + .30f * m2 * sinf(q->ph * 1.9f + 1) + .12f * m3 * sinf(q->ph * 2.7f)), ed = minf(1, minf(u, 1 - u) * 14); pal3(p, u, c);
      int ya = (int)maxf(0, (y0 - E - 10) * s), yb = (int)minf(B.h, (y0 + E + 10) * s + 1); float *o = B.a + 4 * ((size_t)ya * B.w + x);
      for (int y = ya; y < yb; y++, o += 4 * B.w) { float d = (y + .5f) / s - y0, z = E > .6f ? fabsf(d) / E : 2, k = z < 1 ? (.05f + .10f / sqrtf(maxf(.035f, 1 - z * z))) * minf(1, E / 3) * cl01((E - fabsf(d)) * s + .2f) : 0, l = cl01((th / 2 + .3f - fabsf(d - Y)) * s + .5f), g = maxf(0, 1 - fabsf(d - Y) / 10); k = maxf(k, l); k += (1 - k) * g * g * .46f * minf(1, .35f + q->a * 1.6f); if (k > .004f) dot(o, c, k * ed * (.55f + .45f * minf(1, .3f + q->a * 2))); } } }
  store(B.a, B.w, B.h, out, stride);
}
/* Пластинка: крутится под музыку, дорожки светятся тем, что только что прозвучало, вокруг - спектр. */
void au_vinyl(Vis *v, const Pic *p, const float *bands, uint8_t *out, int stride) {
  float s = p->scale, h = p->h, top, bot, dt = minf(.05f, v->dt), c[3], c2[3], val[64], bass = 0; zone(p, &top, &bot); int sm = small_(p); Buf B = blank(v, p); values(v, bands, p, 64, val); for (int i = 0; i < 12; i++) bass += val[i] / 12;
  float R = sm ? (bot - top) * .37f : p->clear > 0 ? h * .31f : h * .34f, cx = p->clear > 0 && !sm ? w_(p, p->clear) - R * 1.75f : (p->clear > 0 ? w_(p, p->clear) : p->w) / 2, cy = sm ? (top + bot) / 2 : p->clear > 0 ? h * .47f : h / 2; v->spin = fmodf(v->spin + dt * 3.49f * (1 - v->idle * .85f), 2 * PIf * 1000);
  v->run += dt / .045f; while (v->run >= 1) { v->run -= 1; memmove(v->gro + 1, v->gro, sizeof(float) * (NG - 1)); v->gro[0] = minf(1, bass * 1.5f); }
  pal3(p, .5f, c); halo(&B, s, cx, cy, R * (1.9f + .5f * bass), R * (1.5f + .3f * bass), c, .22f + .35f * bass);
  float lim = maxf(cx, R * 2.2f); for (int k = 0; k < 7; k++) { float z = fmodf(k / 7.f + p->t * .09f, 1), rr = R * 1.45f + z * (lim - R * 1.45f), e = v->gro[(int)(z * (NG - 1))]; if (rr < R * 1.4f) continue; pal3(p, .15f + .7f * z, c); ring(&B, s, cx, cy, rr, -30, 30, c, (1 - z) * minf(1, z * 6) * (.14f + .6f * e)); ring(&B, s, cx, cy, rr, 150, 210, c, (1 - z) * minf(1, z * 6) * (.14f + .6f * e)); }
  for (int i = 0; i < 90; i++) { float x = val[i < 45 ? i : 89 - i], a = 2 * PIf * i / 90 + PIf / 2, r0 = R + 5, r1 = r0 + 1.5f + x * R * .42f; pal3(p, (i < 45 ? i : 89 - i) / 44.f, c); capsule(&B, s, cx + r0 * cosf(a), cy + r0 * sinf(a), cx + r1 * cosf(a), cy + r1 * sinf(a), sm ? 1 : 1.5f, c, .95f); }
  float rl = R * .36f, ca = cosf(v->spin), sa = sinf(v->spin); pal3(p, .0f, c); pal3(p, .62f, c2);
  for (int y = (int)maxf(0, (cy - R - 1) * s); y < B.h && y < (cy + R + 1) * s; y++) for (int x = (int)maxf(0, (cx - R - 1) * s); x < B.w && x < (cx + R + 1) * s; x++) {
    float X = (x + .5f) / s - cx, Y = (y + .5f) / s - cy, d = sqrtf(X * X + Y * Y), k = cl01((R - d) * s + .5f); if (k <= 0) continue; float *o = B.a + 4 * ((size_t)y * B.w + x), q[3], px = (X * ca + Y * sa) / (d + 1e-4f), py = (Y * ca - X * sa) / (d + 1e-4f);
    if (d > rl) { float z = (d - rl) / (R - rl), gr = z < .95f ? .5f + .5f * sinf(d * 2.6f) : .2f, e = v->gro[(int)((1 - z) * (NG - 1))], nx = X / d, ny = Y / d, l1 = nx * .82f - ny * .57f, l2 = nx * .45f + ny * .89f, sh = powf(l1 * l1, 14) * .46f + powf(l2 * l2, 30) * .18f, w = .045f + .035f * gr + .012f * px * py; pal3(p, z, q); for (int j = 0; j < 3; j++) q[j] = w + sh * (.30f + .5f * q[j]) * (.7f + .3f * gr) + q[j] * e * e * .75f * (.35f + .65f * gr) * (z < .95f); dot(o, q, k); }
    else { float u = .5f + .5f * px * minf(1, d / rl * 1.3f); for (int j = 0; j < 3; j++) q[j] = c[j] + (c2[j] - c[j]) * u; if (d > rl * .80f && d < rl * .86f) for (int j = 0; j < 3; j++) q[j] *= .72f; float hole = cl01((R * .035f - d) * s + .5f), mk = cl01((rl * .10f - sqrtf((px * d - rl * .55f) * (px * d - rl * .55f) + py * d * py * d)) * s + .5f); for (int j = 0; j < 3; j++) q[j] = (q[j] + (1 - q[j]) * mk * .9f) * (1 - hole * .9f); dot(o, q, k); } }
  float px = cx + R * 1.34f, py = cy - R * .86f, ta = -.02f + .01f * sinf(p->t * 3) * bass, ex = cx + R * .70f * cosf(ta + .18f), ey = cy + R * .70f * sinf(ta + .18f), mx = px - R * .02f, my = cy - R * .22f, arm[3]; for (int j = 0; j < 3; j++) arm[j] = p->dark ? .82f : .42f; float dk[3] = {.10f, .11f, .13f};      /* тонарм */
  halo(&B, s, px + 2, py + 3, R * .24f, R * .24f, dk, .5f); capsule(&B, s, px, py, px, py, R * .125f, arm, 1); capsule(&B, s, px, py, px, py, R * .065f, dk, 1); capsule(&B, s, px, py, mx, my, R * .024f, arm, 1); capsule(&B, s, mx, my, ex, ey, R * .024f, arm, 1); float hx = ex - mx, hy = ey - my, hl = sqrtf(hx * hx + hy * hy); hx /= hl; hy /= hl; capsule(&B, s, ex - hx * R * .10f, ey - hy * R * .10f, ex + hx * R * .03f, ey + hy * R * .03f, R * .055f, arm, 1); pal3(p, .5f, c); capsule(&B, s, ex, ey, ex, ey, R * .022f, c, 1);
  store(B.a, B.w, B.h, out, stride);
}
/* Ноты: нотный стан колышется, ноты приходят справа в ритм музыки, высота - от самой заметной частоты. */
static float sway(const Pic *p, float u, float amp) { return amp * (sinf(u * 5.2f - p->t * 1.1f) + .45f * sinf(u * 9.1f - p->t * 1.7f + 1)); }
static void head(Buf *B, float s, float X, float Y, float r, const float *c, float al) {
  int x0 = (int)maxf(0, (X - r * 1.5f) * s), x1 = (int)minf(B->w, (X + r * 1.5f) * s + 1), y0 = (int)maxf(0, (Y - r * 1.5f) * s), y1 = (int)minf(B->h, (Y + r * 1.5f) * s + 1);
  for (int y = y0; y < y1; y++) for (int x = x0; x < x1; x++) { float dx = (x + .5f) / s - X, dy = (y + .5f) / s - Y, a = (dx * .91f - dy * .41f) / 1.28f, b = (dx * .41f + dy * .91f) / .86f, k = cl01((r - sqrtf(a * a + b * b)) * s + .5f); if (k > 0) dot(B->a + 4 * ((size_t)y * B->w + x), c, k * al); }
}
void au_notes(Vis *v, const Pic *p, const float *bands, uint8_t *out, int stride) {
  static const float clef[][2] = {{.1f, -.5f}, {-.45f, -.2f}, {-.45f, .45f}, {.15f, .8f}, {.85f, .4f}, {.85f, -.5f}, {.2f, -1.05f}, {-.7f, -.85f}, {-1.2f, .1f}, {-.85f, 1.3f}, {0, 2.4f}, {.55f, 3.5f}, {.45f, 4.6f}, {.1f, 4.9f}, {-.3f, 4.2f}, {-.25f, 3}, {.2f, 0}, {.5f, -2}, {.3f, -2.8f}, {-.35f, -2.9f}, {-.6f, -2.4f}};
  float s = p->scale, top, bot, dt = minf(.05f, v->dt), c[3], loud = 0; zone(p, &top, &bot); int sm = small_(p); Buf B = blank(v, p); float L = p->clear > 0 ? w_(p, p->clear + 8) : p->w, g = (bot - top) * (sm ? .115f : .125f), mid = (top + bot) / 2 + g * (sm ? -.1f : .35f); for (int i = 0; i < NB; i++) loud += bands[i] / NB;
  v->loud += (loud - v->loud) * (1 - expf(-dt * 8)); float amp = g * (.16f + .9f * minf(1, v->loud * 2.2f)), cl = sm ? 24 : 44;
  for (int i = 0; i < 5; i++) for (int x = 0; x < B.w && x < L * s; x++) { float u = (x + .5f) / s / L, y = mid + (i - 2) * g + sway(p, u, amp), a = minf(1, minf(u * 12, (1 - u) * 7)); pal3(p, u, c); for (int Y = (int)maxf(0, (y - 2) * s); Y < B.h && Y < (y + 2) * s; Y++) { float k = cl01((.62f - fabsf((Y + .5f) / s - y)) * s + .5f); if (k > 0) dot(B.a + 4 * ((size_t)Y * B.w + x), c, k * a * (p->dark ? .42f : .55f)); } }
  float uc = cl / L, yc = mid + g + sway(p, uc, amp), lw = g * .13f; pal3(p, .05f, c); halo(&B, s, cl, yc - g, g * 2.6f, g * 4.4f, c, .20f + .3f * minf(1, loud * 2));
  { int n = sizeof clef / sizeof *clef; float X = 0, Y = 0; for (int i = 0; i < n - 1; i++) for (int k = i ? 1 : 0; k <= 8; k++) { float t = k / 8.f, q[2]; for (int j = 0; j < 2; j++) { float a = clef[i ? i - 1 : 0][j], b = clef[i][j], d = clef[i + 1][j], e = clef[i + 2 < n ? i + 2 : n - 1][j]; q[j] = .5f * (2 * b + (d - a) * t + (2 * a - 5 * b + 4 * d - e) * t * t + (3 * b - a - 3 * d + e) * t * t * t); } float x = cl + q[0] * g, y = yc - q[1] * g; if (i || k) capsule(&B, s, X, Y, x, y, lw * (i > 6 && i < 11 ? 1.45f : 1), c, 1); X = x; Y = y; } capsule(&B, s, X, Y, X, Y, g * .30f, c, 1); }
  float beat = 0; for (int i = 4; i < 60; i++) beat += bands[i] / 56; v->bslow += (beat - v->bslow) * (1 - expf(-dt * 5)); float vel = .13f; float free = 9; for (int i = 0; i < NN; i++) if (v->note[i].kind) free = minf(free, 1.02f - v->note[i].x - g * (v->note[i].kind == 3 ? 4.7f : 2.9f) / L); int go = v->began && free > 0 && (beat > v->bslow * 1.06f + .008f || free > (v->idle > .7f ? .14f : .05f));
  if (!v->began) { v->began = 1; float x = (cl + g * 3) / L; for (int i = 0; i < NN && x < 1; i++) { int k = 1 + (int)(rnd(v) * 3); v->note[i] = (Note){x, (int)(rnd(v) * 8) - 3, k, .3f, rnd(v), .5f}; x += g * (k == 3 ? 4.7f : 2.9f) / L; } }
  if (go) { float e = 0, b = .4f; for (int i = 8; i < 72; i++) { float z = bands[i] - v->nslow[i] * .9f; if (z > e) { e = z; b = (i - 8) / 64.f; } } if (v->idle > .7f) b = rnd(v); for (int i = 0; i < NN; i++) if (!v->note[i].kind) { v->note[i] = (Note){1.02f, (int)roundf(-4 + 8 * minf(1, b * 1.25f)), 1 + (int)(rnd(v) * 3), 0, b, 1}; break; } }
  for (int i = 0; i < NB; i++) v->nslow[i] += (bands[i] - v->nslow[i]) * (1 - expf(-dt * 4));
  for (int i = 0; i < NN; i++) { Note *q = &v->note[i]; if (!q->kind) continue; q->x -= vel * dt; float lo = (cl + g * 1.9f) / L; if (q->x < lo) { q->kind = 0; continue; }
    int j = (int)(8 + q->b * 64); float e = minf(1, bands[j] * 1.5f); q->lit += (e - q->lit) * (1 - expf(-dt * (e > q->lit ? 25 : 5))); float X = q->x * L, Y = mid - q->pos * g / 2 + sway(p, q->x, amp), a = minf(1, minf((1.02f - q->x) * 12, (q->x - lo) * 14)), r = g * .50f * (1 + .22f * q->lit), dir = q->pos > 0 ? 1 : -1, st = g * 2.9f, sx = X - dir * r * 1.08f, tw = lw * .62f; if (a <= 0) continue; pal3(p, q->x, c);
    halo(&B, s, X, Y, g * (1.5f + 1.6f * q->lit), g * (1.5f + 1.6f * q->lit), c, a * (.16f + .5f * q->lit)); head(&B, s, X, Y, r, c, a); capsule(&B, s, sx, Y, sx, Y + dir * st, tw, c, a);
    if (q->kind == 2) { float ye = Y + dir * st; for (int k = 0; k < 5; k++) { float t0 = k / 5.f, t1 = (k + 1) / 5.f; capsule(&B, s, sx + g * .95f * sinf(t0 * 1.7f), ye - dir * g * 1.5f * t0, sx + g * .95f * sinf(t1 * 1.7f), ye - dir * g * 1.5f * t1, tw * (1.7f - t0), c, a); } }
    if (q->kind == 3) { float X2 = X + g * 2.1f, Y2 = Y + sway(p, q->x + g * 2.1f / L, amp) - sway(p, q->x, amp) - g * .5f; if (X2 < L - 6) { head(&B, s, X2, Y2, r, c, a); float s2 = X2 - dir * r * 1.08f; capsule(&B, s, s2, Y2, s2, Y2 + dir * st, tw, c, a); capsule(&B, s, sx, Y + dir * st, s2, Y2 + dir * st, lw * 1.5f, c, a); } } }
  store(B.a, B.w, B.h, out, stride);
}
/* Искры: взлетают оттуда, где сейчас звучит; громче - выше и чаще. В тишине остаются редкие медленные огоньки. */
void au_sparks(Vis *v, const Pic *p, const float *bands, uint8_t *out, int stride) {
  int W = p->pw, H = p->ph, small = p->clear > 0 && p->w < 420; float s = p->scale, h = p->h, span = w_(p, p->clear + 10), base = h * (small ? .96f : p->clear > 0 ? .80f : .90f), dt = minf(.05f, v->dt), *m = need(v, (size_t)W * H * 4 + 16); memset(m, 0, (size_t)W * H * 16); Buf B = {m, W, H}; if (!v->rnd) v->rnd = 9;
  float loud = 0; for (int i = 0; i < NB; i++) loud += bands[i] / NB;
  for (int x = 0; x < W; x++) { float X = (x + .5f) / s, u = X / span, k, c[3]; if (u >= 1) break; float q = curve(v->lay[0], u, &k) * powf(sinf(PIf * u), .5f), len = h * (.06f + .42f * q), A = (.10f + .60f * q) * minf(1, sinf(PIf * u) * 4); pal3(p, u, c);      /* жар у земли */
    for (int y = (int)maxf(0, (base - len) * s); y < H; y++) { float d = (base - (y + .5f) / s) / len; d = d < 0 ? 1 + d * 5 : 1 - d; if (d > 0) dot(m + 4 * ((size_t)y * W + x), c, A * d * d); } }
  int born = 0; float room = (small ? 1.2f : 2.2f) * (1 + 9 * loud);
  for (int i = 0; i < SP; i++) { Spark *q = &v->sp[i];
    if (q->life >= q->span) { if (born > room || rnd(v) > dt * (1.2f + 26 * loud) * (small ? .6f : 1)) continue;
      float u = 0, e = 0; for (int k = 0; k < 4; k++) { float a = rnd(v), b = bands[(int)(a * (NB - 1))] + .02f; if (b > e) { e = b; u = a; } }      /* из четырёх мест - самое громкое */
      born++; *q = (Spark){u, 0, (rnd(v) - .5f) * .05f, .16f + e * (.55f + .5f * rnd(v)), 0, 1.3f + 1.6f * rnd(v), 1.1f + 2.2f * rnd(v) * (.4f + e), u}; }
    q->life += dt; q->y += q->vy * dt; q->vy *= 1 - .55f * dt; q->x += (q->vx + .018f * sinf(p->t * 1.7f + i)) * dt;
    float z = q->life / q->span, a = minf(1, z * 9) * (1 - z) * (1 - z * .4f), X = span * (.03f + .94f * q->x), Y = base - q->y * h * .80f, c[3], r = q->r * (small ? .8f : 1); if (a <= .01f || Y < 2) continue; pal3(p, q->c, c);
    float R = r * 5.5f; int x0 = (int)maxf(0, (X - R) * s), x1 = (int)minf(W, (X + R) * s + 1), y0 = (int)maxf(0, (Y - R) * s), y1 = (int)minf(H, (Y + R) * s + 1);
    for (int y = y0; y < y1; y++) for (int x = x0; x < x1; x++) { float dx = (x + .5f) / s - X, dy = (y + .5f) / s - Y, d = 1 - sqrtf(dx * dx + dy * dy) / R; if (d > 0) dot(m + 4 * ((size_t)y * W + x), c, .42f * a * d * d); }
    for (int k = 4; k >= 0; k--) { float w = k / 5.f, L = minf(20, 5 + q->vy * 34) * w; capsule(&B, s, X - q->vx * 60 * w, Y + L, X - q->vx * 60 * w, Y + L, r * (1 - .75f * w), c, a * (k ? .34f * (1 - w) : 1)); }
    if (p->dark) { float w[3] = {1, 1, 1}; capsule(&B, s, X, Y, X, Y, r * .5f, w, a * .75f); } }
  store(m, W, H, out, stride);
}
enum { WAVE, BARS, ORBIT, KEYS, STRINGS, VINYL, NOTES, SPARKS };
static void one(Vis *v, const Pic *p, int kind, const float *bands, const float *peaks, uint8_t *out, int stride) {
  if (kind == BARS) au_bars(v, p, bands, peaks, out, stride);
  else if (kind == ORBIT) au_orbit(v, p, bands, out, stride);
  else if (kind == KEYS) au_keys(v, p, bands, out, stride);
  else if (kind == STRINGS) au_strings(v, p, bands, out, stride);
  else if (kind == VINYL) au_vinyl(v, p, bands, out, stride);
  else if (kind == NOTES) au_notes(v, p, bands, out, stride);
  else if (kind == SPARKS) au_sparks(v, p, bands, out, stride);
}
/* Картина целиком. old >= 0: идёт смена, k - доля новой. Возвращает, какие строки заполнены. */
int au_draw(Vis *v, const Pic *p, int kind, int old, float k, const float *bands, const float *peaks, uint8_t *out, int stride, int *first) {
  if (old < 0) { if (kind == WAVE) return au_wave(v, p, out, stride, first); one(v, p, kind, bands, peaks, out, stride); *first = 0; return p->ph; }
  size_t n = (size_t)stride * p->ph; if (v->mcap < n) { free(v->mix); v->mix = malloc(n); v->mcap = n; }
  for (int i = 0; i < 2; i++) { uint8_t *o = i ? v->mix : out; int q = i ? old : kind; if (i && q == kind) break;
    if (q != WAVE) { one(v, p, q, bands, peaks, o, stride); continue; }
    int a, b = au_wave(v, p, o, stride, &a); if (b < a) b = a; memmove(o + (size_t)a * stride, o, (size_t)(b - a) * stride); memset(o, 0, (size_t)a * stride); memset(o + (size_t)b * stride, 0, (size_t)(p->ph - b) * stride); }
  int w = (int)(k * 256); const uint8_t *m = v->mix; for (size_t i = 0; i < n; i++) out[i] = (uint8_t)((out[i] * w + m[i] * (256 - w) + 128) >> 8);
  *first = 0; return p->ph;
}
