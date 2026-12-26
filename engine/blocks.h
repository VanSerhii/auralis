/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
 * Auralis - общие кирпичики обработки: фильтры и ограничитель. Подключается в dsp.c и mic.c. */
#pragma once
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#if defined(__SSE2__)
#include <immintrin.h>
#endif
#pragma GCC diagnostic ignored "-Wunused-function"

#define PI 3.14159265358979323846
#define SOUND 343.0
static inline float clampf(float x, float a, float b) { return x < a ? a : x > b ? b : x; }
static inline float db2lin(float d) { return expf(d * 0.11512925f); }
static inline float lin2db(float x) { return 8.6858896f * logf(x + 1e-9f); }

/* ───────── биквадратный фильтр (стерео, двойная точность, плавная смена коэффициентов) ───────── */
typedef struct { double b0, b1, b2, a1, a2; } Coef;
typedef struct { Coef c, t; double z1[2], z2[2]; int idle, moving; } Biq;
enum { F_OFF, F_PK, F_LS, F_HS, F_LP, F_HP, F_NOTCH };
static const Coef IDENT = {1, 0, 0, 0, 0};

static Coef design(int type, double f, double g, double q, double sr) {
  Coef c = IDENT;
  if (type == F_OFF) return c;
  if (f > sr * 0.49) { if (type == F_LP || type == F_PK || type == F_HS || type == F_NOTCH) return c; f = sr * 0.49; }
  double A = pow(10, g / 40), w = 2 * PI * f / sr, cs = cos(w), al = sin(w) / (2 * q), a0, sA = 2 * sqrt(A) * al;
  switch (type) {
  case F_PK: a0 = 1 + al / A; c = (Coef){1 + al * A, -2 * cs, 1 - al * A, -2 * cs, 1 - al / A}; break;
  case F_LS: a0 = (A + 1) + (A - 1) * cs + sA;
    c = (Coef){A * ((A + 1) - (A - 1) * cs + sA), 2 * A * ((A - 1) - (A + 1) * cs), A * ((A + 1) - (A - 1) * cs - sA),
               -2 * ((A - 1) + (A + 1) * cs), (A + 1) + (A - 1) * cs - sA}; break;
  case F_HS: a0 = (A + 1) - (A - 1) * cs + sA;
    c = (Coef){A * ((A + 1) + (A - 1) * cs + sA), -2 * A * ((A - 1) + (A + 1) * cs), A * ((A + 1) + (A - 1) * cs - sA),
               2 * ((A - 1) - (A + 1) * cs), (A + 1) - (A - 1) * cs - sA}; break;
  case F_LP: a0 = 1 + al; c = (Coef){(1 - cs) / 2, 1 - cs, (1 - cs) / 2, -2 * cs, 1 - al}; break;
  case F_HP: a0 = 1 + al; c = (Coef){(1 + cs) / 2, -(1 + cs), (1 + cs) / 2, -2 * cs, 1 - al}; break;
  default: a0 = 1 + al; c = (Coef){1, -2 * cs, 1, -2 * cs, 1 - al}; break;
  }
  c.b0 /= a0; c.b1 /= a0; c.b2 /= a0; c.a1 /= a0; c.a2 /= a0;
  return c;
}
static double resp_db(const Coef *c, double f, double sr) {
  double w = 2 * PI * f / sr, c1 = cos(w), s1 = sin(w), c2 = cos(2 * w), s2 = sin(2 * w);
  double nr = c->b0 + c->b1 * c1 + c->b2 * c2, ni = c->b1 * s1 + c->b2 * s2;
  double dr = 1 + c->a1 * c1 + c->a2 * c2, di = c->a1 * s1 + c->a2 * s2;
  return 10 * log10((nr * nr + ni * ni + 1e-20) / (dr * dr + di * di + 1e-20));
}
static void biq_target(Biq *b, Coef t) { b->t = t; b->moving = 1; }
static void biq_jump(Biq *b, Coef t) { memset(b, 0, sizeof *b); b->c = b->t = t; }
static void biq_init(Biq *b) { biq_jump(b, IDENT); b->idle = 1; }
static inline void biq_step(Biq *b) {
  if (!b->moving) return;
  double *c = (double *)&b->c, *t = (double *)&b->t, d = 0;
  for (int i = 0; i < 5; i++) { c[i] += (t[i] - c[i]) * 0.05; d += fabs(t[i] - c[i]); }
  if (d < 1e-9) { b->c = b->t; b->moving = 0; }
  b->idle = !b->moving && b->c.b0 == 1 && b->c.b1 == b->c.a1 && b->c.b2 == b->c.a2;
}
static void biq_run(Biq *b, float *L, float *R, int n) {
  biq_step(b);
  if (b->idle) return;
  const Coef c = b->c;
#if defined(__SSE2__)
  __m128d b0 = _mm_set1_pd(c.b0), b1 = _mm_set1_pd(c.b1), b2 = _mm_set1_pd(c.b2), a1 = _mm_set1_pd(c.a1), a2 = _mm_set1_pd(c.a2);
  __m128d z1 = _mm_loadu_pd(b->z1), z2 = _mm_loadu_pd(b->z2);
  for (int i = 0; i < n; i++) {
    __m128d x = _mm_cvtps_pd(_mm_unpacklo_ps(_mm_load_ss(L + i), _mm_load_ss(R + i)));
    __m128d y = _mm_add_pd(_mm_mul_pd(b0, x), z1);
    z1 = _mm_add_pd(_mm_sub_pd(_mm_mul_pd(b1, x), _mm_mul_pd(a1, y)), z2);
    z2 = _mm_sub_pd(_mm_mul_pd(b2, x), _mm_mul_pd(a2, y));
    __m128 o = _mm_cvtpd_ps(y);
    _mm_store_ss(L + i, o); _mm_store_ss(R + i, _mm_shuffle_ps(o, o, 1));
  }
  _mm_storeu_pd(b->z1, z1); _mm_storeu_pd(b->z2, z2);
#else
  float *ch[2] = {L, R};
  for (int k = 0; k < 2; k++) {
    double z1 = b->z1[k], z2 = b->z2[k]; float *p = ch[k];
    for (int i = 0; i < n; i++) { double x = p[i], y = c.b0 * x + z1; z1 = c.b1 * x - c.a1 * y + z2; z2 = c.b2 * x - c.a2 * y; p[i] = (float)y; }
    b->z1[k] = z1; b->z2[k] = z2;
  }
#endif
}

/* ───────── ограничитель пиков с упреждением ───────── */
#define LK 192
typedef struct { float dL[LK], dR[LK], box[LK]; float qv[LK + 1]; int64_t qi[LK + 1]; int qh, qn, p; int64_t t; float env; double sum; float hL[3], hR[3]; float slow; } Lim;
static void lim_init(Lim *l) { memset(l, 0, sizeof *l); l->env = 1; l->slow = 1; for (int i = 0; i < LK; i++) l->box[i] = 1; l->sum = LK; }
static float lim_run(Lim *l, float *L, float *R, int n, float ceil, float sr) {
  float rf = 1 - expf(-1.f / (0.06f * sr)), rs = 1 - expf(-1.f / (0.6f * sr)), as = 1 - expf(-1.f / (0.15f * sr)), mn = 1;
  for (int i = 0; i < n; i++) {
    float x = L[i], y = R[i];
    /* пик между отсчётами: кубическая оценка в середине */
    float mx = (-l->hL[2] + 9 * l->hL[1] + 9 * l->hL[0] - x) * 0.0625f, my = (-l->hR[2] + 9 * l->hR[1] + 9 * l->hR[0] - y) * 0.0625f;
    l->hL[2] = l->hL[1]; l->hL[1] = l->hL[0]; l->hL[0] = x; l->hR[2] = l->hR[1]; l->hR[1] = l->hR[0]; l->hR[0] = y;
    float pk = fmaxf(fmaxf(fabsf(x), fabsf(y)), fmaxf(fabsf(mx), fabsf(my))), g = pk > ceil ? ceil / pk : 1;
    while (l->qn && l->qv[(l->qh + l->qn - 1) % (LK + 1)] >= g) l->qn--;
    int e = (l->qh + l->qn) % (LK + 1); l->qv[e] = g; l->qi[e] = l->t; l->qn++;
    if (l->qi[l->qh] <= l->t - LK) { l->qh = (l->qh + 1) % (LK + 1); l->qn--; }
    float m = l->qv[l->qh];
    l->slow += (m - l->slow) * (m < l->slow ? as : rs);                /* медленная часть: меньше «дыхания» при сильном усилении */
    float rel = fminf(1, l->slow * 1.12f);
    if (m < l->env) l->env = m; else { l->env += (rel - l->env) * (l->env < rel ? rf : rs); if (l->env > m) l->env = m; }
    l->sum += l->env - l->box[l->p]; l->box[l->p] = l->env;
    float k = (float)(l->sum / LK); if (k < mn) mn = k;
    float ox = l->dL[l->p], oy = l->dR[l->p]; l->dL[l->p] = x; l->dR[l->p] = y; l->p = l->p + 1 == LK ? 0 : l->p + 1; l->t++;
    L[i] = clampf(ox * k, -ceil, ceil); R[i] = clampf(oy * k, -ceil, ceil);
  }
  if (l->p == 0) { double s = 0; for (int i = 0; i < LK; i++) s += l->box[i]; l->sum = s; }
  return mn;
}

/* ───────── БПФ ───────── */
typedef struct { int n; float *cs, *sn; int *rev; } Fft;
static void fft_init(Fft *f, int n) {
  f->n = n; f->cs = malloc(n / 2 * 4); f->sn = malloc(n / 2 * 4); f->rev = malloc(n * sizeof(int));
  for (int i = 0; i < n / 2; i++) { f->cs[i] = cos(2 * PI * i / n); f->sn[i] = -sin(2 * PI * i / n); }
  int b = 0; while ((1 << b) < n) b++;
  for (int i = 0; i < n; i++) { int r = 0; for (int k = 0; k < b; k++) if (i >> k & 1) r |= 1 << (b - 1 - k); f->rev[i] = r; }
}
static void fft_free(Fft *f) { free(f->cs); free(f->sn); free(f->rev); }
static void fft_run(const Fft *f, float *re, float *im) {
  const int n = f->n;
  for (int i = 0; i < n; i++) { int j = f->rev[i]; if (j > i) { float t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; } }
  for (int len = 2; len <= n; len <<= 1) {
    int h = len / 2, st = n / len;
    for (int s = 0; s < n; s += len) for (int k = 0; k < h; k++) {
      float wr = f->cs[k * st], wi = f->sn[k * st], xr = re[s + k + h], xi = im[s + k + h];
      float tr = xr * wr - xi * wi, ti = xr * wi + xi * wr;
      re[s + k + h] = re[s + k] - tr; im[s + k + h] = im[s + k] - ti; re[s + k] += tr; im[s + k] += ti;
    }
  }
}

