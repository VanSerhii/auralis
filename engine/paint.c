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

#define HR 15
#define SP 130
typedef struct { float x, y, vx, vy, life, span, r, c; } Spark;
typedef struct { float lay[3][NW], idle, ker[NW][34]; int k0[NW], kn[NW]; float *mem; size_t cap;
  float hist[HR + 1][NW], ph, dt; Spark sp[SP]; unsigned rnd; uint8_t *mix; size_t mcap; } Vis;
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
FAST static void wide4(float *restrict o, const float *restrict a, float k, int n) { for (int x = 0; x < n; x++) { float f = (x + .5f) * k; int i = (int)f; f -= i; const float *q = a + 4 * i; for (int j = 0; j < 4; j++) o[4 * x + j] = q[j] + (q[4 + j] - q[j]) * f; } }
FAST static void mix4(float *restrict o, const float *restrict a, const float *restrict b, float f, int n) { for (int i = 0; i < n; i++) o[i] = a[i] + (b[i] - a[i]) * f; }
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

/* ───────── гребни, северный свет, искры ───────── */
static float curve(const float *a, float u, float *k) { /* гладкая кривая по NW точкам; k - наклон */
  float x = cl01(u) * (NW - 1); int i = (int)x; if (i > NW - 2) i = NW - 2; x -= i; float p0 = a[i ? i - 1 : 0], p1 = a[i], p2 = a[i + 1], p3 = a[i + 2 < NW ? i + 2 : NW - 1], x2 = x * x, x3 = x2 * x;
  *k = ((-1 + 2 * x - x2) * p0 + (-4 * x + 3 * x2) * p1 + (1 + 2 * x - 3 * x2) * p2 + x2 * p3) / 2 * (NW - 1); return ((1 - 3 * x + 3 * x2 - x3) * p0 + (4 - 6 * x2 + 3 * x3) * p1 + (1 + 3 * x + 3 * x2 - 3 * x3) * p2 + x3 * p3) / 6;
}
/* Гребни: звук последних секунд уходит вдаль ряд за рядом. Ближний ряд закрывает дальние, поэтому рисуем от ближнего и помним, что уже закрыто. */
void au_ridge(Vis *v, const Pic *p, uint8_t *out, int stride) {
  int W = p->pw, H = p->ph, small = p->clear > 0 && p->w < 420; float s = p->scale, h = p->h, span = w_(p, p->clear + 18), base = h * .84f, deep = h * (small ? .30f : .46f), amp = h * (small ? .32f : .44f), *m = need(v, (size_t)W * H * 4 + W + 16), *hz = m + (size_t)W * H * 4; memset(m, 0, (size_t)W * H * 16);
  v->ph += v->dt / .15f; while (v->ph >= 1) { v->ph -= 1; memmove(v->hist[1], v->hist[0], sizeof v->hist[0] * HR); memcpy(v->hist[0], v->lay[0], sizeof v->hist[0]); }
  for (int i = 0; i < NW; i++) v->hist[0][i] += (v->lay[0][i] - v->hist[0][i]) * .3f;
  for (int x = 0; x < W; x++) hz[x] = 1e9f;
  for (int r = 0; r < HR; r++) {
    float z = (r + v->ph) / HR, sx = (1 - .34f * z) * .96f, yb = base - deep * (1 - (1 - z) * (1 - z) * .75f - .25f * (1 - z)), A = amp * (1 - .45f * z), al = (1 - z) * (r ? 1 : .35f + .65f * v->ph) * (p->dark ? 1 : .95f); al = powf(al, .7f);
    for (int x = 0; x < W; x++) { float X = (x + .5f) / s, u = (X - span * .5f) / (span * sx) + .5f; if (u < 0 || u > 1) continue;
      float e = sinf(PIf * cl01(u)), k, q = curve(v->hist[r], u, &k), ed = powf(e, .7f), y = yb - A * q * ed, sl = A * k * ed / (span * sx), g = sqrtf(1 + sl * sl), hw = (r ? .8f : 1.15f) * g, c[3]; pal3(p, u, c);
      float la = al * minf(1, e * 3.2f); int a = (int)maxf(0, floorf((y - hw) * s - 1)), b = (int)minf(H, ceilf((y + hw) * s + 1));
      for (int Y = a; Y < b; Y++) { float d = (Y + .5f) / s, cv = cl01((hw - fabsf(d - y)) * s / g + .5f) * cl01((hz[x] - d) * s + .5f); if (cv > 0) { float *o = m + 4 * ((size_t)Y * W + x), t = cv * la * (1 - o[3]); for (int j = 0; j < 3; j++) o[j] += c[j] * t; o[3] += t; } }
      float end = minf(hz[x], minf(yb + 3, y + 46)), f0 = .20f * la; for (int Y = (int)maxf(0, (y + hw) * s); Y < H && Y < end * s; Y++) { float d = ((Y + .5f) / s - y) / 46, t = f0 * maxf(0, 1 - d); float *o = m + 4 * ((size_t)Y * W + x); t *= 1 - o[3]; for (int j = 0; j < 3; j++) o[j] += c[j] * t; o[3] += t; }
      hz[x] = minf(hz[x], y - hw * .5f); } }
  store(m, W, H, out, stride);
}
/* Северный свет: мягкие занавеси. Размытому подробности не нужны, поэтому считаем на сетке в 2 точки и растягиваем. */
void au_lights(Vis *v, const Pic *p, uint8_t *out, int stride) {
  const float G = 3; int W = p->pw, H = p->ph, gw = (int)(p->w / G) + 3, gh = (int)(p->h / G) + 3; float s = p->scale, h = p->h, t = p->t, span = w_(p, p->clear * .8f), lift = p->clear > 0 && p->w > 420 ? .09f : 0, *g = need(v, (size_t)gw * gh * 4 + (size_t)W * 12 + 64), *up[2], *ln; memset(g, 0, (size_t)gw * gh * 16); up[0] = g + (size_t)gw * gh * 4; up[1] = up[0] + 4 * W; ln = up[1] + 4 * W;
  for (int l = 2; l >= 0; l--) { const float *b = v->lay[l]; float sp = .5f + .22f * l, k0 = 5.2f - l * 1.1f;
    for (int x = 0; x < gw; x++) { float u = x * G / span, k, edge = u < 1 ? minf(1, sinf(PIf * cl01(u)) * 2.2f) : 0; edge = edge * edge * (3 - 2 * edge); if (edge <= 0) continue;
      float q = curve(b, u, &k), fold = .5f + .5f * sinf(u * k0 * 4.1f + t * sp + 2.2f * sinf(u * k0 + t * .31f * sp + l * 2)); q = minf(1, q * 1.25f); fold = .38f + .62f * fold;
      float ray = .84f + .16f * sinf(u * 71 + t * 1.7f * sp + l * 4) * sinf(u * 27 - t * .9f), y0 = h * (.84f - lift - .09f * l) + h * .05f * sinf(u * k0 + t * .37f * sp + l * 1.7f), len = h * (.24f + (.66f - lift) * q) * (.75f + .25f * fold), A = (.34f + .66f * q) * fold * ray * edge * (l ? .74f - .10f * l : .98f) * (p->dark ? 1 : .92f), c0[3], c1[3];
      pal3(p, .18f + .62f * u + .10f * l, c0); pal3(p, l == 1 ? 1 - .5f * u : .55f * u, c1);
      for (int y = (int)maxf(0, (y0 - len) / G); y < gh; y++) { float d = (y0 - y * G) / len; if (d > 1) continue; float f = d < 0 ? 1 + d * 9 : (1 - d) * (1 - .55f * d); if (f <= 0) break; f = minf(1, f * A); float c[3], w = cl01(d * 1.35f); for (int j = 0; j < 3; j++) c[j] = c0[j] + (c1[j] - c0[j]) * w; dot(g + 4 * (y * gw + x), c, f); } } }
  int at = -9; for (int Y = 0; Y < H; Y++) { float fy = (Y + .5f) / s / G; int y = (int)fy; fy -= y; if (y != at) { if (y == at + 1) { float *z = up[0]; up[0] = up[1]; up[1] = z; } else wide4(up[0], g + 4 * (size_t)y * gw, 1 / (s * G), W); wide4(up[1], g + 4 * (size_t)(y + 1) * gw, 1 / (s * G), W); at = y; }
    mix4(ln, up[0], up[1], fy, W * 4); line8(out + (size_t)Y * stride, ln, Y, W); }
}
static float rnd(Vis *v) { v->rnd = v->rnd * 1664525u + 1013904223u; return (v->rnd >> 8) / 16777216.f; }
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
enum { WAVE, BARS, ORBIT, RIDGE, LIGHTS, SPARKS };
static void one(Vis *v, const Pic *p, int kind, const float *bands, const float *peaks, uint8_t *out, int stride) {
  if (kind == BARS) au_bars(v, p, bands, peaks, out, stride);
  else if (kind == ORBIT) au_orbit(v, p, bands, out, stride);
  else if (kind == RIDGE) au_ridge(v, p, out, stride);
  else if (kind == LIGHTS) au_lights(v, p, out, stride);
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
