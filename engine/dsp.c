/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
 * Auralis - цифровая обработка звука. В потоке реального времени нет ни выделения памяти, ни блокировок. */
#include "auralis.h"
#include "blocks.h"
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#if defined(__SSE2__)
#include <immintrin.h>
#endif

/* ───────── параметры ───────── */
static const AuParam fixed[] = {
#define X(id,n,a,b,c) {n,a,b,c},
  AU_PARAMS(X)
#undef X
};
static const float hp_min[4] = {0, 10, -30, 0.05f}, hp_max[4] = {3, 22000, 30, 20}, hp_def[4] = {0, 1000, 0, 0.7f};
int au_param_count(void) { return P_COUNT; }
int au_param_info(int i, char *name, float *mn, float *mx, float *def) {
  if (i < 0 || i >= P_COUNT) return -1;
  if (i < P_FIXED) { snprintf(name, 32, "%s", fixed[i].name); *mn = fixed[i].min; *mx = fixed[i].max; *def = fixed[i].def; }
  else if (i < P_HP0) { snprintf(name, 32, "eq.b%d", i - P_EQ0); *mn = -15; *mx = 15; *def = 0; }
  else { int k = (i - P_HP0) % 4; snprintf(name, 32, "hp.%d.%c", (i - P_HP0) / 4, "tfgq"[k]); *mn = hp_min[k]; *mx = hp_max[k]; *def = hp_def[k]; }
  return 0;
}

/* ───────── эквалайзер: полосы и точное решение ───────── */
static const double F10[10] = {31.25, 62.5, 125, 250, 500, 1000, 2000, 4000, 8000, 16000};
static const double F31[31] = {20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500,
  3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000};
int au_eq_freqs(int mode, double *out) { int n = mode ? 31 : 10; memcpy(out, mode ? F31 : F10, n * sizeof(double)); return n; }

/* Соседние полосы графического эквалайзера влияют друг на друга, поэтому обычные программы показывают одно, а звучит другое.
 * Здесь решается система уравнений: усиления подбираются так, чтобы на частоте каждой полосы получилось ровно то, что на ползунке. */
static void eq_solve(int mode, const float *want, double sr, Coef *out) {
  const int n = mode ? 31 : 10; const double *F = mode ? F31 : F10, q0 = mode ? 2.6 : 1.1; double qs[31];
  /* у верхней границы цифровой фильтр сужается - расширяем его, чтобы между полосами не было провалов */
  for (int i = 0; i < n; i++) { double w = 2 * PI * F[i] / sr; qs[i] = q0 * fmax(.35, w < PI ? sin(w) / w : .35); }
  double g[31], M[31][32];
  for (int i = 0; i < n; i++) g[i] = want[i];
  int any = 0; for (int i = 0; i < n; i++) any |= fabsf(want[i]) > 0.01f;
  if (!any) { for (int i = 0; i < AU_BANDS; i++) out[i] = IDENT; return; }
  for (int it = 0; it < 2; it++) {
    for (int b = 0; b < n; b++) {
      double gb = fabs(g[b]) < 0.5 ? 0.5 : g[b]; Coef c = design(F_PK, F[b], gb, qs[b], sr);
      for (int j = 0; j < n; j++) M[j][b] = (F[j] < sr * 0.49 && F[b] < sr * 0.49) ? resp_db(&c, F[j], sr) / gb : (j == b);
    }
    for (int j = 0; j < n; j++) M[j][n] = want[j];
    for (int p = 0; p < n; p++) {
      int m = p; for (int r = p + 1; r < n; r++) if (fabs(M[r][p]) > fabs(M[m][p])) m = r;
      if (m != p) for (int k = p; k <= n; k++) { double t = M[p][k]; M[p][k] = M[m][k]; M[m][k] = t; }
      for (int r = p + 1; r < n; r++) { double f = M[r][p] / M[p][p]; if (f != 0) for (int k = p; k <= n; k++) M[r][k] -= f * M[p][k]; }
    }
    for (int p = n - 1; p >= 0; p--) { double s = M[p][n]; for (int k = p + 1; k < n; k++) s -= M[p][k] * g[k]; g[p] = clampf(s / M[p][p], -30, 30); }
  }
  for (int i = 0; i < AU_BANDS; i++) out[i] = i < n && fabs(g[i]) > 0.005 ? design(F_PK, F[i], g[i], qs[i], sr) : IDENT;
}
static int hp_type(float t) { return t < 0.5f ? F_OFF : t < 1.5f ? F_PK : t < 2.5f ? F_LS : F_HS; }
/* Для графиков в интерфейсе: суммарная кривая в дБ на заданных частотах. */
void au_eq_curve(int mode, const float *gains, const double *f, double *out, int n) {
  Coef c[AU_BANDS]; eq_solve(mode, gains, 48000, c);
  for (int i = 0; i < n; i++) { double s = 0; for (int b = 0; b < AU_BANDS; b++) if (c[b].b0 != 1 || c[b].b1 != c[b].a1) s += resp_db(&c[b], f[i], 48000); out[i] = s; }
}
void au_hp_curve(const float *tfgq, int nf, const double *f, double *out, int n) {
  for (int i = 0; i < n; i++) out[i] = 0;
  for (int k = 0; k < nf; k++) { Coef c = design(hp_type(tfgq[k * 4]), tfgq[k * 4 + 1], tfgq[k * 4 + 2], tfgq[k * 4 + 3], 48000);
    for (int i = 0; i < n; i++) out[i] += resp_db(&c, f[i], 48000); }
}

/* ───────── свёртка с импульсом (блоки по 256) ───────── */
#define CB 256
#define CN 512
#define CH (CB + 1)
typedef struct { int parts, pos, fill; float *H, *X; float inL[CN], inR[CN], outL[CB], outR[CB]; Fft fft; } Conv;
static void conv_free(Conv *c) { if (!c) return; free(c->H); free(c->X); fft_free(&c->fft); free(c); }
static void conv_split(const float *re, const float *im, float *o) { /* спектр L+iR -> раздельно: Lre,Lim,Rre,Rim */
  for (int k = 0; k < CH; k++) { int m = (CN - k) & (CN - 1);
    o[k] = .5f * (re[k] + re[m]); o[CH + k] = .5f * (im[k] - im[m]); o[2 * CH + k] = .5f * (im[k] + im[m]); o[3 * CH + k] = .5f * (re[m] - re[k]); }
}
static Conv *conv_new(const float *l, const float *r, int n) {
  Conv *c = calloc(1, sizeof *c); fft_init(&c->fft, CN);
  c->parts = (n + CB - 1) / CB; c->H = calloc(c->parts * 4 * CH, 4); c->X = calloc(c->parts * 4 * CH, 4);
  for (int p = 0; p < c->parts; p++) { float re[CN] = {0}, im[CN] = {0};
    for (int i = 0; i < CB && p * CB + i < n; i++) { re[i] = l[p * CB + i]; im[i] = r[p * CB + i]; }
    fft_run(&c->fft, re, im); conv_split(re, im, c->H + p * 4 * CH); }
  return c;
}
static void conv_block(Conv *c) {
  float re[CN], im[CN]; memcpy(re, c->inL, sizeof re); memcpy(im, c->inR, sizeof im);
  fft_run(&c->fft, re, im); c->pos = (c->pos + c->parts - 1) % c->parts; conv_split(re, im, c->X + c->pos * 4 * CH);
  float a[4 * CH] = {0};
  for (int p = 0; p < c->parts; p++) { const float *x = c->X + ((c->pos + p) % c->parts) * 4 * CH, *h = c->H + p * 4 * CH;
    for (int s = 0; s < 4 * CH; s += 2 * CH) { const float *xr = x + s, *xi = xr + CH, *hr = h + s, *hi = hr + CH; float *ar = a + s, *ai = ar + CH;
      for (int k = 0; k < CH; k++) { ar[k] += xr[k] * hr[k] - xi[k] * hi[k]; ai[k] += xr[k] * hi[k] + xi[k] * hr[k]; } } }
  /* обратное БПФ через сопряжение: Y = YL + iYR */
  const float *Lr = a, *Li = a + CH, *Rr = a + 2 * CH, *Ri = a + 3 * CH;
  for (int k = 0; k < CH; k++) { re[k] = Lr[k] - Ri[k]; im[k] = -(Li[k] + Rr[k]); }
  for (int k = 1; k < CB; k++) { re[CN - k] = Lr[k] + Ri[k]; im[CN - k] = -(-Li[k] + Rr[k]); }
  fft_run(&c->fft, re, im);
  for (int i = 0; i < CB; i++) { c->outL[i] = re[CB + i] / CN; c->outR[i] = -im[CB + i] / CN; }
  memmove(c->inL, c->inL + CB, CB * 4); memmove(c->inR, c->inR + CB, CB * 4);
}

/* ───────── линия задержки и реверберация (FDN на 8 линий) ───────── */
typedef struct { float *b; int m, w; } Delay;
static void dl_init(Delay *d, int len) { int s = 1; while (s < len + 4) s <<= 1; d->b = calloc(s, 4); d->m = s - 1; d->w = 0; }
static inline void dl_push(Delay *d, float x) { d->b[d->w = (d->w + 1) & d->m] = x; }
static inline float dl_at(const Delay *d, int k) { return d->b[(d->w - k) & d->m]; }
static inline float dl_frac(const Delay *d, float k) { int i = (int)k; float f = k - i; return dl_at(d, i) * (1 - f) + dl_at(d, i + 1) * f; }

typedef struct { Delay d[8], pre, ap[2][2]; float lp[8], hp[2]; int len[8]; float fb[8], damp; float lfo; } Verb;
static void verb_init(Verb *v, float sr, float scale) {
  /* чётные линии - левые, нечётные - правые: пары почти равны и опережают друг друга по очереди, иначе звук тянет в сторону */
  static const float ms[8] = {30.1f, 30.7f, 40.9f, 40.3f, 53.9f, 53.3f, 69.7f, 70.3f};
  memset(v, 0, sizeof *v);
  for (int i = 0; i < 8; i++) { v->len[i] = (int)(ms[i] * scale * sr / 1000) | 1; dl_init(&v->d[i], v->len[i] + 32); }
  dl_init(&v->pre, sr * 0.06f);
  for (int c = 0; c < 2; c++) for (int k = 0; k < 2; k++) dl_init(&v->ap[c][k], 1024);
}
static void verb_free(Verb *v) { for (int i = 0; i < 8; i++) free(v->d[i].b); free(v->pre.b); for (int c = 0; c < 4; c++) free(v->ap[c >> 1][c & 1].b); }
static void verb_time(Verb *v, float rt, float damp, float sr) { for (int i = 0; i < 8; i++) v->fb[i] = powf(10, -3.f * v->len[i] / (rt * sr)); v->damp = damp; }
static void verb_run(Verb *v, const float *L, const float *R, float *oL, float *oR, int n) {
  static const int apn[2][2] = {{241, 521}, {263, 499}};
  for (int i = 0; i < n; i++) {
    float in[2] = {L[i], R[i]};
    for (int c = 0; c < 2; c++) for (int k = 0; k < 2; k++) { float d = dl_at(&v->ap[c][k], apn[c][k] - 1), x = in[c] - 0.6f * d; dl_push(&v->ap[c][k], x); in[c] = d + 0.6f * x; }
    float x[8], s = 0;
    for (int k = 0; k < 8; k++) { float d = dl_at(&v->d[k], v->len[k] - 1); v->lp[k] += (d - v->lp[k]) * (1 - v->damp); x[k] = v->lp[k] * v->fb[k]; s += x[k]; }
    s *= 0.25f;
    for (int k = 0; k < 8; k++) dl_push(&v->d[k], x[k] - s + in[k & 1] * 0.35f + 1e-18f);
    oL[i] = (x[0] - x[2] + x[4] - x[6]) * 0.7f; oR[i] = (x[1] - x[3] + x[5] - x[7]) * 0.7f;
  }
}

/* ───────── виртуальная колонка: сферическая модель головы (Вудворт + Браун-Дуда) ───────── */
typedef struct { float dl[2], b0[2], b1[2], a1[2], g; float cd[2], cb0[2], cb1[2], ca1[2], cg; float zx[2], zy[2]; Delay line; Biq ear; } Spk;
/* far - сколько оставить дальнему уху: чистая модель головы почти не разделяет низы, и бок слышен «с обеих сторон сразу» */
static void spk_aim(Spk *s, double az, double dist, double refaz, double head, double sr, float level, float far) {
  double w0 = SOUND / head, k = sr / w0; /* 2*sr/(2*w0) */
  double ref = 1.05 + 0.95 * cos((90 - refaz) * 180 / 150 * PI / 180);
  double t[2], tm = 1e9;
  for (int e = 0; e < 2; e++) {
    double ph = fabs(remainder(az - (e ? 90 : -90), 360.0));
    double r = ph * PI / 180; t[e] = ph < 90 ? -head / SOUND * cos(r) : head / SOUND * (r - PI / 2); t[e] += head / SOUND; if (t[e] < tm) tm = t[e];
    double al = 1.05 + 0.95 * cos(ph * 180 / 150 * PI / 180), a0 = 1 + ref * k;
    s->b0[e] = (1 + al * k) / a0; s->b1[e] = (1 - al * k) / a0; s->a1[e] = (1 - ref * k) / a0;
    if (az != 0 && e != (az > 0)) { s->b0[e] *= far; s->b1[e] *= far; }
  }
  for (int e = 0; e < 2; e++) s->dl[e] = (t[e] - tm) * sr + (dist - 0.5) * 0.0015 * sr;
  s->g = level / (0.35 + 0.65 * dist);
  double back = fabs(remainder(az, 360.0)); back = back > 90 ? (back - 90) / 90 : 0;           /* звук сзади глуше: ушная раковина */
  biq_target(&s->ear, back > 0.01 ? design(F_HS, 5200, -7.5 * sqrt(back), 0.7, sr) : design(F_PK, 3000, 0, 1, sr));
}
static void spk_run(Spk *s, const float *in, float *oL, float *oR, int n) {
  float t[AU_BLOCK], u[AU_BLOCK]; memcpy(t, in, n * 4); memcpy(u, in, n * 4); biq_run(&s->ear, t, u, n);
  for (int e = 0; e < 2; e++) { s->cd[e] += (s->dl[e] - s->cd[e]) * 0.05f; s->cb0[e] += (s->b0[e] - s->cb0[e]) * 0.1f; s->cb1[e] += (s->b1[e] - s->cb1[e]) * 0.1f; s->ca1[e] += (s->a1[e] - s->ca1[e]) * 0.1f; }
  float g0 = s->cg, dg = (s->g - s->cg) * 0.1f / n; s->cg += (s->g - s->cg) * 0.1f;
  for (int i = 0; i < n; i++) {
    dl_push(&s->line, t[i] * (g0 + dg * i));
    for (int e = 0; e < 2; e++) { float x = dl_frac(&s->line, s->cd[e]), y = s->cb0[e] * x + s->cb1[e] * s->zx[e] - s->ca1[e] * s->zy[e]; s->zx[e] = x; s->zy[e] = y; if (e) oR[i] += y; else oL[i] += y; }
  }
}

/* ───────── состояние ───────── */
typedef struct { float v, t; } Sm;                       /* сглаженная величина */
static inline float sm(Sm *s) { s->v += (s->t - s->v) * 0.06f; if (fabsf(s->t - s->v) < 1e-5f) s->v = s->t; return s->v; }

struct Dsp {
  float sr; _Atomic float p[P_COUNT]; atomic_int dirty; atomic_int nch; _Atomic float vol; float heard;
  Sm on, pre, hppre, boost, bal, mono, comp, spA, spB, room, lfe, race, up, bh, fid, amb, night, voice, wide, xf, warm, lev, pit, conv, post;
  Biq eq[AU_BANDS], hp[AU_HPF], bshelf, blp, bhp2, blp2, fhp, fhp2, fshelf, vpk, vcut, xlp, dcb, k1, k2, lfelp, ndet, nbass, rband, rband2;
  Spk spk[7]; Verb rv, av; Delay decL, decR, rL, rR, pL, pR, mid, sid; float midd; Sm sep, rfr, duck; atomic_int treq; int tch, tpos; float tlp, tlp2; unsigned trnd; float bpow, trF, trS; float pph; float nenv, ngain; double lms; float lgain;
  float rlp[2]; float rear, plr, pfc; Sm cen; Lim lim; Conv *_Atomic pend, *cv, *_Atomic trash; int cf, lay7;
  Biq kw1, kw2, kd1, kd2; double wms, dms; Lim lim2; atomic_int creq; int cst, cw; float cg; Sm cx;  /* сравнение «было» на равной громкости */
  Biq low, high, ear[2][6]; atomic_int te; _Atomic float tf, tg; Sm tm, ta[2]; double tph; float tfr;      /* тихо, но полно; поправка для каждого уха; тон проверки слуха */
  _Atomic float fto, fsec; float fpos;                                                                /* плавное затихание */
  float ringL[AU_RING]; atomic_uint rw; _Atomic float met[M_COUNT]; Fft fft; float byL[LK], byR[LK]; int byp;
};

Dsp *dsp_new(float sr) {
  Dsp *d = calloc(1, sizeof *d); d->sr = sr; char nm[32]; float a, b, df;
  for (int i = 0; i < P_COUNT; i++) { au_param_info(i, nm, &a, &b, &df); atomic_store(&d->p[i], df); }
  for (Biq *b2 = d->eq; b2 < d->eq + AU_BANDS; b2++) biq_init(b2);
  for (int i = 0; i < AU_HPF; i++) biq_init(&d->hp[i]);
  Biq *id[] = {&d->bshelf, &d->fshelf, &d->vpk, &d->vcut, &d->nbass}; for (int i = 0; i < 5; i++) biq_init(id[i]);
  biq_init(&d->low); biq_init(&d->high); for (int i = 0; i < 12; i++) biq_init(&d->ear[i / 6][i % 6]); d->te = -1; d->tm.v = d->tm.t = 1;
  biq_jump(&d->fhp, design(F_HP, 4500, 0, 0.7, sr)); biq_jump(&d->fhp2, design(F_HP, 6500, 0, 0.7, sr));
  biq_jump(&d->xlp, design(F_LP, 700, 0, 0.5, sr)); biq_jump(&d->dcb, design(F_HP, 8, 0, 0.7, sr));
  biq_jump(&d->k1, design(F_HS, 1500, 4, 0.7, sr)); biq_jump(&d->k2, design(F_HP, 38, 0, 0.5, sr));
  biq_jump(&d->kw1, design(F_HS, 1500, 4, 0.7, sr)); biq_jump(&d->kw2, design(F_HP, 38, 0, 0.5, sr)); biq_jump(&d->kd1, design(F_HS, 1500, 4, 0.7, sr)); biq_jump(&d->kd2, design(F_HP, 38, 0, 0.5, sr));
  d->wms = d->dms = 1e-4; d->cg = 1; d->fpos = 1; d->fto = 1; d->fsec = 1;
  biq_jump(&d->lfelp, design(F_LP, 120, 0, 0.7, sr)); biq_jump(&d->ndet, design(F_HP, 120, 0, 0.5, sr));
  biq_jump(&d->rband, design(F_HP, 250, 0, 0.5, sr)); biq_jump(&d->rband2, design(F_LP, 5000, 0, 0.5, sr));
  biq_jump(&d->blp, design(F_LP, 90, 0, 0.7, sr)); biq_jump(&d->bhp2, design(F_HP, 100, 0, 0.7, sr)); biq_jump(&d->blp2, design(F_LP, 380, 0, 0.7, sr));
  for (int i = 0; i < 7; i++) { dl_init(&d->spk[i].line, 1024); biq_init(&d->spk[i].ear); }
  verb_init(&d->rv, sr, 0.42f); verb_init(&d->av, sr, 1.0f);
  dl_init(&d->decL, sr * 0.03f); dl_init(&d->decR, sr * 0.03f); dl_init(&d->rL, 64); dl_init(&d->rR, 64); dl_init(&d->mid, 1024); dl_init(&d->sid, 1024); d->tch = -1; d->trnd = 22222; d->duck.v = d->duck.t = 1; dl_init(&d->pL, 8192); dl_init(&d->pR, 8192);
  lim_init(&d->lim); fft_init(&d->fft, 8192); d->lgain = 1; d->ngain = 1; d->nch = 2; d->vol = d->heard = 1; d->comp.v = d->comp.t = 1;
  d->cen.v = d->cen.t = .707f; d->on.v = 1; d->pre.v = d->hppre.v = d->boost.v = d->post.v = 1; d->dirty = 1; d->lms = 1e-4;
  return d;
}
void dsp_free(Dsp *d) {
  verb_free(&d->rv); verb_free(&d->av); fft_free(&d->fft); conv_free(d->cv); conv_free(d->pend); conv_free(d->trash);
  for (int i = 0; i < 7; i++) free(d->spk[i].line.b);
  free(d->decL.b); free(d->decR.b); free(d->rL.b); free(d->rR.b); free(d->pL.b); free(d->pR.b); free(d->mid.b); free(d->sid.b); free(d);
}
void dsp_channels(Dsp *d, int ch) { atomic_store(&d->nch, ch); atomic_store(&d->dirty, 1); }
void dsp_cancel(Dsp *d, float v) { d->heard = v; }
void dsp_volume(Dsp *d, float v) { if (atomic_exchange(&d->vol, v) != v && atomic_load(&d->p[P_LOUD_ON]) > .5f) atomic_store(&d->dirty, 1); }
void dsp_set(Dsp *d, int i, float v) {
  char nm[32]; float a, b, df; if (au_param_info(i, nm, &a, &b, &df) || !(v == v)) return;
  atomic_store(&d->p[i], clampf(v, a, b)); atomic_store(&d->dirty, 1);
}
float dsp_get(Dsp *d, int i) { return i >= 0 && i < P_COUNT ? atomic_load(&d->p[i]) : 0; }
#define G(x) atomic_load_explicit(&d->p[P_##x], memory_order_relaxed)

static void refresh(Dsp *d) {
  const double sr = d->sr; int mode = G(EQ_MODE) > .5f, eqon = G(EQ_ON) > .5f; float w[AU_BANDS]; Coef c[AU_BANDS];
  for (int i = 0; i < AU_BANDS; i++) w[i] = eqon ? atomic_load(&d->p[P_EQ0 + i]) : 0;
  eq_solve(mode, w, sr, c); for (int i = 0; i < AU_BANDS; i++) biq_target(&d->eq[i], c[i]);
  int hp = G(HP_ON) > .5f; float ha = G(HP_AMT);
  for (int i = 0; i < AU_HPF; i++) { float t = d->p[P_HP0 + i * 4], f = d->p[P_HP0 + i * 4 + 1], g = d->p[P_HP0 + i * 4 + 2], q = d->p[P_HP0 + i * 4 + 3];
    biq_target(&d->hp[i], hp && hp_type(t) ? design(hp_type(t), f, g * ha, q, sr) : IDENT); }
  d->hppre.t = hp ? db2lin(G(HP_PRE) * ha) : 1;
  /* запас под подъём эквалайзера, чтобы не гонять ограничитель зря */
  float head = 0;
  if (eqon && G(EQ_AUTO) > .5f) for (int j = 0; j < 48; j++) { double f = 22 * pow(2, j * 0.2), s = 0; if (f > sr * .48) break; for (int b = 0; b < AU_BANDS; b++) if (c[b].b0 != 1) s += resp_db(&c[b], f, sr); if (s > head) head = s; }
  /* тихо, но полно: чем тише, тем хуже ухо слышит края. Добавляем столько, сколько оно теряет, а запас под это берём наполовину из общей громкости */
  float qv = d->vol, qt = G(LOUD_ON) > .5f ? clampf(-lin2db(fmaxf(qv, .01f)), 0, 40) * G(LOUD_AMT) : 0, lb = fminf(.35f * qt, 11), lh = fminf(.10f * qt, 4);
  biq_target(&d->low, lb > .05f ? design(F_LS, 110, lb, .6, sr) : IDENT); biq_target(&d->high, lh > .05f ? design(F_HS, 8000, lh, .7, sr) : IDENT);
  static const float ef[6] = {250, 500, 1000, 2000, 4000, 8000}; float eh = 0; int eo = G(EAR_ON) > .5f;
  for (int k = 0; k < 12; k++) { float g = eo ? atomic_load(&d->p[P_EAR_L0 + k]) * G(EAR_AMT) : 0; eh = fmaxf(eh, g); biq_target(&d->ear[k / 6][k % 6], g > .05f ? design(k % 6 == 5 ? F_HS : F_PK, k % 6 == 5 ? 6500 : ef[k % 6], g, k % 6 == 5 ? .7 : 1.1, sr) : IDENT); }
  d->pre.t = db2lin(G(PREAMP) - head * 0.75f - lb * .5f - eh * .4f); d->boost.t = db2lin(G(BOOST)); d->bal.t = G(BALANCE); d->mono.t = G(MONO); d->on.t = G(POWER);

  float mo = G(SP_MODE); int m = mo < .5f ? 0 : mo < 1.5f ? 1 : 2, spk = G(SP_OUT) > .5f; float amt = G(SP_AMT);
  d->spA.t = m == 1 ? 1 : 0; d->spB.t = m == 2 ? 1 : 0; d->room.t = m ? G(SP_ROOM) * (m == 1 ? amt : 1) * (spk ? .5f : 1) : 0; d->lfe.t = G(SP_LFE); d->race.t = m && spk ? 0.3f + 0.25f * amt : 0;
  int solo = d->tch >= 0; /* проверка колонок: только направление, без эффектов, которые смешивают каналы */
  if (solo) { d->mono.t = 0; d->room.t *= .25f; }
  double hd = G(SP_HEAD), fa = G(SP_FAZ), fd = G(SP_FD), sa = G(SP_SAZ), sd = G(SP_SD), cd = G(SP_CD); float srnd = m == 1 ? 0.35f + 0.95f * amt : 0.55f + 0.75f * amt;
  float far = spk ? .2f : .55f; d->sep.t = spk ? 1 : .4f; d->rfr.t = .45f * clampf(fa / 30, .3f, 1.6f);
  spk_aim(&d->spk[0], -fa, fd, fa, hd, sr, 1, 1); spk_aim(&d->spk[1], fa, fd, fa, hd, sr, 1, 1); spk_aim(&d->spk[2], 0, cd, fa, hd, sr, 0.72f, 1);
  int lay7 = m == 2 && d->nch == 8 && G(SP_LAY) > .5f; d->lay7 = lay7; double back = lay7 ? fmin(sa + 35, 165) : sa;
  spk_aim(&d->spk[3], -back, sd, fa, hd, sr, srnd, far); spk_aim(&d->spk[4], back, sd, fa, hd, sr, srnd, far);
  double side = lay7 ? fmin(sa, 110) : sa; spk_aim(&d->spk[5], -side, sd, fa, hd, sr, srnd, far); spk_aim(&d->spk[6], side, sd, fa, hd, sr, srnd, far);
  verb_time(&d->rv, 0.18f + 0.5f * G(SP_ROOM), 0.35f, sr);

  float ba = G(BASS_ON) > .5f ? G(BASS_AMT) : 0, bf = G(BASS_FREQ); biq_target(&d->bshelf, ba > 0 ? design(F_LS, bf, 11 * ba, 0.75, sr) : IDENT);
  d->bh.t = G(BASS_ON) > .5f ? G(BASS_HARM) * (0.4f + 0.6f * ba) : 0;
  biq_target(&d->blp, design(F_LP, bf * 1.1, 0, 0.7, sr)); biq_target(&d->bhp2, design(F_HP, bf * 1.3, 0, 0.7, sr)); biq_target(&d->blp2, design(F_LP, bf * 5, 0, 0.7, sr));
  d->fid.t = G(FID_ON) > .5f ? G(FID_AMT) : 0; biq_target(&d->fshelf, d->fid.t > 0 ? design(F_HS, 9000, 4.5 * d->fid.t, 0.7, sr) : IDENT);
  d->amb.t = G(AMB_ON) > .5f ? G(AMB_AMT) : 0; verb_time(&d->av, 0.5f + 2.8f * G(AMB_SIZE), 0.45f - 0.2f * G(AMB_SIZE), sr);
  d->night.t = G(NIGHT_ON) > .5f ? G(NIGHT_AMT) : 0; biq_target(&d->nbass, d->night.t > 0 ? design(F_LS, 110, -8 * d->night.t, 0.7, sr) : IDENT);
  d->voice.t = G(VOICE_ON) > .5f && !solo ? G(VOICE_AMT) : 0; biq_target(&d->vpk, d->voice.t > 0 ? design(F_PK, 2600, 8 * d->voice.t, 0.8, sr) : IDENT); biq_target(&d->vcut, d->voice.t > 0 ? design(F_PK, 220, -5 * d->voice.t, 0.8, sr) : IDENT);
  d->wide.t = G(WIDE_ON) > .5f ? G(WIDE_AMT) : 0; d->xf.t = G(XF_ON) > .5f && !m && !spk ? G(XF_AMT) : 0; /* на колонках уши и так слышат обе */ d->warm.t = G(WARM_ON) > .5f ? G(WARM_AMT) : 0;
  d->lev.t = G(LEV_ON) > .5f ? 1 : 0; d->pit.t = G(PITCH_ON) > .5f && fabsf(G(PITCH_ST)) > 0.01f ? 1 : 0; d->conv.t = G(CONV_ON) > .5f && (d->cv || d->pend) ? G(CONV_MIX) : 0;
  if (solo) d->amb.t = d->wide.t = d->xf.t = d->bh.t = d->conv.t = 0;
}

static void spatial(Dsp *d, float in[AU_MAXCH][AU_BLOCK], int nch, float *L, float *R, int n) {
  float a = sm(&d->spA), b = sm(&d->spB), room = sm(&d->room), lfe = sm(&d->lfe), race = sm(&d->race);
  float dry[2][AU_BLOCK], oL[AU_BLOCK] = {0}, oR[AU_BLOCK] = {0}, mL[AU_BLOCK], mR[AU_BLOCK];
  /* простое сведение - когда объём выключен */
  for (int i = 0; i < n; i++) {
    dry[0][i] = in[0][i]; dry[1][i] = in[1][i];
    if (nch >= 6) { float c = in[2][i] * d->cen.v + in[3][i] * 0.5f; dry[0][i] += c + in[4][i] * 0.707f; dry[1][i] += c + in[5][i] * 0.707f; }
    if (nch >= 8) { dry[0][i] += in[6][i] * 0.707f; dry[1][i] += in[7][i] * 0.707f; }
  }
  float wet = fminf(1, a + b);
  if (wet < 1e-4f && race < 1e-4f && room < 1e-4f) { memcpy(L, dry[0], n * 4); memcpy(R, dry[1], n * 4); return; }
  /* есть ли в сигнале настоящие тыловые каналы: если нет - достраиваем их из стерео */
  float e = 0; if (nch >= 6) for (int c = 4; c < nch; c++) for (int i = 0; i < n; i++) e += in[c][i] * in[c][i];
  d->rear = fmaxf(e / n, d->rear * 0.9995f); d->up.t = d->tch < 0 && (nch < 6 || d->rear < 1e-8f) ? 1 : 0; float up = sm(&d->up);
  float sL[AU_BLOCK], sR[AU_BLOCK], bL[AU_BLOCK], bR[AU_BLOCK]; int dt = (int)(d->sr * 0.0129f); /* обе стороны - строго одновременно: опоздавшая на 3 мс уже слышна тише */
  for (int i = 0; i < n; i++) {
    float s = 0.5f * (in[0][i] - in[1][i]); s *= 0.75f; dl_push(&d->decL, s + 0.22f * in[0][i]); dl_push(&d->decR, -s + 0.22f * in[1][i]);
    sL[i] = up * dl_at(&d->decL, dt); sR[i] = up * dl_at(&d->decR, dt);
    bL[i] = bR[i] = 0;
    if (nch == 6) { sL[i] += in[4][i]; sR[i] += in[5][i]; }
    else if (nch == 8 && !d->lay7) { sL[i] += in[4][i] + in[6][i]; sR[i] += in[5][i] + in[7][i]; }
    else if (nch == 8) { bL[i] = in[4][i]; bR[i] = in[5][i]; sL[i] += in[6][i]; sR[i] += in[7][i]; }
  }
  /* передняя пара: общая часть (голос, бас) идёт без окраски, модель головы работает только с разницей каналов */
  float sp = sm(&d->sep), kf = sm(&d->rfr), fL[AU_BLOCK], fR[AU_BLOCK], uL[AU_BLOCK] = {0}, uR[AU_BLOCK] = {0};
  float sd[AU_BLOCK], sn[AU_BLOCK], md = (G(SP_FD) - .5f) * .0015f * d->sr, mg = d->spk[0].cg; Spk *fc = &d->spk[2]; float cg = fc->cg += (fc->g - fc->cg) * .1f; int cen = nch >= 6;
  for (int i = 0; i < n; i++) { float s = .5f * (in[0][i] - in[1][i]); sd[i] = s * (1 - sp); sn[i] = -sd[i]; dl_push(&d->sid, s); d->midd += (md - d->midd) * .002f; dl_push(&d->mid, .5f * (in[0][i] + in[1][i])); float m = dl_frac(&d->mid, d->midd) * mg, q = dl_frac(&d->sid, d->midd) * mg; fL[i] = m + q; fR[i] = m - q; oL[i] += q * sp; oR[i] -= q * sp; if (cen) m += in[2][i] * cg * d->cen.v * 1.414f; oL[i] += m; oR[i] += m; }
  spk_run(&d->spk[0], sd, oL, oR, n); spk_run(&d->spk[1], sn, oL, oR, n);
  spk_run(&d->spk[5], sL, uL, uR, n); spk_run(&d->spk[6], sR, uL, uR, n);
  if (nch >= 6) {
    if (d->lay7) { spk_run(&d->spk[3], bL, uL, uR, n); spk_run(&d->spk[4], bR, uL, uR, n); }
    float s[AU_BLOCK], s2[AU_BLOCK]; memcpy(s, in[3], n * 4); memcpy(s2, s, n * 4); biq_run(&d->lfelp, s, s2, n);
    for (int i = 0; i < n; i++) { oL[i] += s[i] * lfe * 0.9f; oR[i] += s[i] * lfe * 0.9f; }
  }
  for (int i = 0; i < n; i++) { mL[i] = (in[0][i] * .5f + sL[i] + bL[i] + (nch >= 6 ? in[2][i] * .3f : 0)); mR[i] = (in[1][i] * .5f + sR[i] + bR[i] + (nch >= 6 ? in[2][i] * .3f : 0)); }
  float vL[AU_BLOCK], vR[AU_BLOCK]; verb_run(&d->rv, mL, mR, vL, vR, n);
  float nrm = 0.86f;
  for (int i = 0; i < n; i++) { oL[i] = (oL[i] + uL[i] + vL[i] * room * 0.9f) * nrm; oR[i] = (oR[i] + uR[i] + vR[i] * room * 0.9f) * nrm; }
  if (race > 1e-3f) { /* колонки: гасим «перетекание» левого канала в правое ухо и наоборот (RACE) */
    /* бока - в полную силу, передняя пара - слегка: левая колонка должна оставаться слева */
    float hL[AU_BLOCK], hR[AU_BLOCK]; for (int i = 0; i < n; i++) { hL[i] = (uL[i] + fL[i] * kf) * nrm; hR[i] = (uR[i] + fR[i] * kf) * nrm; } biq_run(&d->rband, hL, hR, n); biq_run(&d->rband2, hL, hR, n);
    int k = (int)(d->sr * 0.000068f + .5f); if (k < 1) k = 1;
    for (int i = 0; i < n; i++) { float x = hL[i] - race * dl_at(&d->rR, k - 1), y = hR[i] - race * dl_at(&d->rL, k - 1); dl_push(&d->rL, x); dl_push(&d->rR, y); oL[i] += x - hL[i]; oR[i] += y - hR[i]; }
  }
  for (int i = 0; i < n; i++) { L[i] = dry[0][i] + (oL[i] - dry[0][i]) * wet; R[i] = dry[1][i] + (oR[i] - dry[1][i]) * wet; }
}

static void effects(Dsp *d, float *L, float *R, int n) {
  float A[AU_BLOCK], B[AU_BLOCK]; const float sr = d->sr;
  float pit = sm(&d->pit);
  if (pit > 1e-4f) { /* высота тона: две головки чтения со встречным затуханием */
    float r = powf(2, G(PITCH_ST) / 12), W = 0.046f * sr;
    for (int i = 0; i < n; i++) { dl_push(&d->pL, L[i]); dl_push(&d->pR, R[i]); d->pph += (1 - r) / W; d->pph -= floorf(d->pph);
      float p2 = d->pph + .5f; p2 -= floorf(p2); float w1 = sinf(PI * d->pph); w1 *= w1; float w2 = 1 - w1;
      L[i] += pit * (dl_frac(&d->pL, d->pph * W + 1) * w1 + dl_frac(&d->pL, p2 * W + 1) * w2 - L[i]); R[i] += pit * (dl_frac(&d->pR, d->pph * W + 1) * w1 + dl_frac(&d->pR, p2 * W + 1) * w2 - R[i]); }
  } else for (int i = 0; i < n; i++) { dl_push(&d->pL, L[i]); dl_push(&d->pR, R[i]); }

  float bh = sm(&d->bh); /* басовые гармоники: слышен бас, который маленький динамик сыграть не может */
  memcpy(A, L, n * 4); memcpy(B, R, n * 4); biq_run(&d->blp, A, B, n);
  if (bh > 1e-4f) { for (int i = 0; i < n; i++) { float m = 0.5f * (A[i] + B[i]); d->bpow += (m * m - d->bpow) * 0.002f; float rm = sqrtf(d->bpow) + 1e-5f, u = m / (rm * 1.2f); A[i] = B[i] = (fabsf(u) * 0.9f + tanhf(2.5f * u)) * rm; }
    biq_run(&d->bhp2, A, B, n); biq_run(&d->blp2, A, B, n); for (int i = 0; i < n; i++) { L[i] += A[i] * bh * 1.3f; R[i] += B[i] * bh * 1.3f; } }
  biq_run(&d->bshelf, L, R, n);

  float w = sm(&d->warm);
  if (w > 1e-4f) { float k = 0.6f + 2.4f * w, bi = 0.25f * w, tb = tanhf(bi), nr = 1 / (k * (1 - tb * tb)); for (int i = 0; i < n; i++) { L[i] += w * ((tanhf(k * L[i] + bi) - tb) * nr - L[i]); R[i] += w * ((tanhf(k * R[i] + bi) - tb) * nr - R[i]); } biq_run(&d->dcb, L, R, n); }

  float vo = sm(&d->voice);
  if (vo > 1e-4f || !d->vpk.idle) { for (int i = 0; i < n; i++) { float m = .5f * (L[i] + R[i]), s = .5f * (L[i] - R[i]); A[i] = m; B[i] = s; } float z[AU_BLOCK]; memcpy(z, A, n * 4); biq_run(&d->vpk, A, z, n); biq_run(&d->vcut, A, z, n);
    float sg = 1 - 0.35f * vo; for (int i = 0; i < n; i++) { L[i] = A[i] + B[i] * sg; R[i] = A[i] - B[i] * sg; } }

  float fi = sm(&d->fid);
  if (fi > 1e-4f) { /* чёткость: добавляет верхние гармоники и подчёркивает атаки */
    memcpy(A, L, n * 4); memcpy(B, R, n * 4); biq_run(&d->fhp, A, B, n);
    for (int i = 0; i < n; i++) { float p = fabsf(A[i]) + fabsf(B[i]); d->trF += (p - d->trF) * 0.03f; d->trS += (p - d->trS) * 0.0008f; float tr = clampf((d->trF - d->trS) / (d->trS + 1e-4f), 0, 1.5f);
      L[i] += A[i] * tr * fi * 0.6f; R[i] += B[i] * tr * fi * 0.6f; A[i] = tanhf(A[i] * 6) * 0.25f; B[i] = tanhf(B[i] * 6) * 0.25f; }
    biq_run(&d->fhp2, A, B, n); for (int i = 0; i < n; i++) { L[i] += A[i] * fi * 0.4f; R[i] += B[i] * fi * 0.4f; }
  }
  biq_run(&d->fshelf, L, R, n);

  float xf = sm(&d->xf);
  if (xf > 1e-4f) { for (int i = 0; i < n; i++) { A[i] = R[i]; B[i] = L[i]; } biq_run(&d->xlp, A, B, n); float g = xf * 0.55f, nn = 1 / (1 + g * 0.5f); for (int i = 0; i < n; i++) { L[i] = (L[i] + A[i] * g) * nn; R[i] = (R[i] + B[i] * g) * nn; } }
  float wd = sm(&d->wide); if (fabsf(wd) > 1e-4f) { float sg = wd > 0 ? 1 + 1.3f * wd : 1 + wd, nn = 1 / sqrtf(.5f + .5f * sg * sg); if (wd < 0) nn = 1; nn = .5f + .5f * nn; for (int i = 0; i < n; i++) { float m = .5f * (L[i] + R[i]), s = .5f * (L[i] - R[i]) * sg; L[i] = (m + s) * nn; R[i] = (m - s) * nn; } }
  float am = sm(&d->amb); if (am > 1e-4f) { verb_run(&d->av, L, R, A, B, n); for (int i = 0; i < n; i++) { L[i] = L[i] * (1 - .25f * am) + A[i] * am * .8f; R[i] = R[i] * (1 - .25f * am) + B[i] * am * .8f; } }

  /* свёртка */
  Conv *nw = atomic_load(&d->pend); if (nw && !atomic_load(&d->trash)) { atomic_store(&d->trash, d->cv); d->cv = nw; atomic_store(&d->pend, NULL); d->cf = 0; }
  float cm = sm(&d->conv);
  if (d->cv && cm > 1e-4f) { Conv *c = d->cv; for (int i = 0; i < n; i++) { c->inL[CB + d->cf] = L[i]; c->inR[CB + d->cf] = R[i]; L[i] += cm * (c->outL[d->cf] - L[i]); R[i] += cm * (c->outR[d->cf] - R[i]); if (++d->cf == CB) { conv_block(c); d->cf = 0; } } }

  /* ночной режим: тихое громче, громкое тише */
  float nt = sm(&d->night); biq_run(&d->nbass, L, R, n);
  if (nt > 1e-4f) { memcpy(A, L, n * 4); memcpy(B, R, n * 4); biq_run(&d->ndet, A, B, n); float p = 0; for (int i = 0; i < n; i++) p += A[i] * A[i] + B[i] * B[i]; p /= 2 * n;
    d->nenv += (p - d->nenv) * (p > d->nenv ? 0.12f : 0.003f); float db = lin2db(sqrtf(d->nenv)), g = (-26 - db) * (0.75f * nt); g = clampf(g, -18, 14 * nt); if (db < -55) g *= clampf((db + 75) / 20, 0, 1);
    float t = db2lin(g), g0 = d->ngain; d->ngain += (t - d->ngain) * (t < d->ngain ? 0.25f : 0.02f); float st = (d->ngain - g0) / n; for (int i = 0; i < n; i++) { float k = g0 + st * i; L[i] *= k; R[i] *= k; } }
  else d->ngain = 1;
}

/* Проверка колонок: три коротких шороха строго в одном канале. Остальной звук на это время стихает. */
enum { TP = 13440, TN = 3 * TP, TT = 28800 };             /* шорох с паузой 0,28 с; хвост 0,6 с, чтобы музыка не вклинивалась между колонками */
static void solo_run(Dsp *d, float in[AU_MAXCH][AU_BLOCK], int nch, float *pk, int n) {
  d->duck.t = d->tch >= 0 ? 0 : 1; float g0 = d->duck.v, st = (sm(&d->duck) - g0) / n;
  if (g0 < 1 || st != 0) for (int c = 0; c < nch; c++) { for (int i = 0; i < n; i++) in[c][i] *= g0 + st * i; pk[c] *= g0; }
  if (d->tch < 0) return;
  for (int i = 0; i < n; i++, d->tpos++) {
    if (d->tpos >= TN) continue;
    int k = d->tpos % TP; float e = clampf(fminf(k / 240.f, (TP * .72f - k) / 1800.f), 0, 1), x;
    if (d->tch == 3) x = .5f * sinf(2 * PI * 52 * d->tpos / d->sr);
    else { d->trnd = d->trnd * 1664525u + 1013904223u; float w = (int)d->trnd * (1.f / 2147483648.f); d->tlp += (w - d->tlp) * .3f; d->tlp2 += (d->tlp - d->tlp2) * .02f; x = (d->tlp - d->tlp2) * .55f; }
    in[d->tch][i] += x * e; pk[d->tch] = fmaxf(pk[d->tch], fabsf(x * e));
  }
  if (d->tpos >= TN + TT) { d->tch = -1; d->dirty = 1; }
}
void dsp_tone(Dsp *d, int ear, float f, float g) { atomic_store(&d->tf, f); atomic_store(&d->tg, clampf(g, 0, .5f)); atomic_store(&d->te, ear); }
void dsp_compare(Dsp *d, int on) { atomic_store(&d->creq, on != 0); }
void dsp_fade(Dsp *d, float to, float sec) { atomic_store(&d->fsec, fmaxf(sec, .05f)); atomic_store(&d->fto, clampf(to, 0, 1)); }
void dsp_test(Dsp *d, int ch) { atomic_store(&d->treq, ch < 0 ? -1 : ch + 1); }

static void block(Dsp *d, const float *const *src, int off, int nch, float *outL, float *outR, int n) {
  float in[AU_MAXCH][AU_BLOCK], *L = outL, *R = outR, tL[AU_BLOCK], tR[AU_BLOCK], uL[AU_BLOCK], uR[AU_BLOCK]; const float sr = d->sr;
  /* отменяем громкость, которую система уже применила: обработка всегда работает на полном уровне,
   * а саму громкость выставляет устройство. Всё, что выше 100 %, идёт в усилитель перед ограничителем. */
  /* Система меняет громкость скачком на границе буфера, поэтому и отмена - ровно тем же скачком: в сумме сигнал не дрогнет. */
  float v = d->heard, inv = v < 1e-4f ? 0 : 1 / v; d->comp.t = v > 1 ? v : 1;
  float c0 = d->comp.v * inv; d->comp.v += (d->comp.t - d->comp.v) * 0.05f; float cs = (d->comp.v * inv - c0) / n, pk[AU_MAXCH] = {0};
  for (int c = 0; c < nch; c++) { const float *s = src[c]; if (!s) { memset(in[c], 0, sizeof in[c]); continue; }
    for (int i = 0; i < n; i++) { float x = s[off + i] * (c0 + cs * i); if (!(fabsf(x) < 64)) x = 0; in[c][i] = x; pk[c] = fmaxf(pk[c], fabsf(x)); } }
  for (int c = nch; c < AU_MAXCH; c++) memset(in[c], 0, sizeof in[c]);
  solo_run(d, in, nch, pk, n);
  float dec = 1 - n / (0.18f * sr); for (int c = 0; c < AU_MAXCH; c++) { float m = d->met[M_CH0 + c] * dec; d->met[M_CH0 + c] = fmaxf(m, pk[c]); }

  /* моно приходит только в центральный канал: играем его в полную силу, а не на 3 дБ тише */
  if (nch >= 6) { float a = 0, b = 0; for (int i = 0; i < n; i++) { a += in[0][i] * in[0][i] + in[1][i] * in[1][i]; b += in[2][i] * in[2][i]; } d->plr = fmaxf(a, d->plr * .9995f); d->pfc = fmaxf(b, d->pfc * .9995f); d->cen.t = d->pfc > 1e-7f && d->plr < d->pfc * 1e-3f ? 1 : .707f; sm(&d->cen); }
  /* эталон для «выключено»: то же сведение без обработки, с той же задержкой */
  for (int i = 0; i < n; i++) { tL[i] = in[0][i]; tR[i] = in[1][i]; if (nch >= 6) { float c = in[2][i] * d->cen.v + in[3][i] * .5f; tL[i] += c + in[4][i] * .707f; tR[i] += c + in[5][i] * .707f; if (nch >= 8) { tL[i] += in[6][i] * .707f; tR[i] += in[7][i] * .707f; } }
    float a = uL[i] = tL[i], b = uR[i] = tR[i]; tL[i] = d->byL[d->byp]; tR[i] = d->byR[d->byp]; d->byL[d->byp] = a; d->byR[d->byp] = b; if (++d->byp == LK) d->byp = 0; }
  float inl = d->met[M_IN_L] * dec, inr = d->met[M_IN_R] * dec; for (int i = 0; i < n; i++) { inl = fmaxf(inl, fabsf(tL[i])); inr = fmaxf(inr, fabsf(tR[i])); } d->met[M_IN_L] = inl; d->met[M_IN_R] = inr;

  spatial(d, in, nch, L, R, n);
  float g0 = d->pre.v * d->hppre.v; sm(&d->pre); sm(&d->hppre); float g1 = d->pre.v * d->hppre.v, st = (g1 - g0) / n;
  for (int i = 0; i < n; i++) { float k = g0 + st * i; L[i] *= k; R[i] *= k; }
  for (int i = 0; i < AU_HPF; i++) biq_run(&d->hp[i], L, R, n);
  for (int i = 0; i < AU_BANDS; i++) biq_run(&d->eq[i], L, R, n);
  biq_run(&d->low, L, R, n); biq_run(&d->high, L, R, n);
  for (int k = 0; k < 6; k++) { float z[AU_BLOCK] = {0}; biq_run(&d->ear[0][k], L, z, n); memset(z, 0, sizeof z); biq_run(&d->ear[1][k], z, R, n); }
  effects(d, L, R, n);

  /* измерение громкости (K-взвешивание) и выравнивание */
  float A[AU_BLOCK], B[AU_BLOCK]; memcpy(A, L, n * 4); memcpy(B, R, n * 4); biq_run(&d->k1, A, B, n); biq_run(&d->k2, A, B, n); double p = 0; for (int i = 0; i < n; i++) p += A[i] * A[i] + B[i] * B[i]; p /= n;
  if (p > 1e-7) d->lms += (p - d->lms) * (n / (1.8 * sr));
  float lufs = -0.691f + 10 * log10f(d->lms + 1e-12); d->met[M_LUFS] = p > 1e-7 ? lufs : -70;
  float lv = sm(&d->lev); if (lv > 1e-4f) { if (p > 1e-7) { float t = db2lin(clampf(G(LEV_TGT) - lufs, -14, 14)); float r = t < d->lgain ? 0.9f : 0.35f; d->lgain += (t - d->lgain) * (r * n / sr); } } else d->lgain = 1;
  float kg = 1 + (d->lgain - 1) * lv; float b0 = d->boost.v * d->post.v; sm(&d->boost); d->post.t = kg; sm(&d->post); float b1 = d->boost.v * d->post.v; st = (b1 - b0) / n;
  float bal = sm(&d->bal), mo = sm(&d->mono), gl = bal > 0 ? 1 - bal : 1, gr = bal < 0 ? 1 + bal : 1;
  for (int i = 0; i < n; i++) { float k = b0 + st * i, x = L[i] * k, y = R[i] * k, m = .5f * (x + y); L[i] = (x + (m - x) * mo) * gl; R[i] = (y + (m - y) * mo) * gr; }
  float gr_ = lim_run(&d->lim, L, R, n, db2lin(G(CEIL)), sr);

  /* сравнение: исходный звук подводится к той же громкости, что и обработанный. Громкости обоих меряются всё время, поэтому ответ готов сразу.
   * Своему ограничителю нужно заполниться, только потом начинается переход. */
  memcpy(A, L, n * 4); memcpy(B, R, n * 4); biq_run(&d->kw1, A, B, n); biq_run(&d->kw2, A, B, n); double pw = 0, pd = 0; for (int i = 0; i < n; i++) pw += A[i] * A[i] + B[i] * B[i];
  memcpy(A, tL, n * 4); memcpy(B, tR, n * 4); biq_run(&d->kd1, A, B, n); biq_run(&d->kd2, A, B, n); for (int i = 0; i < n; i++) pd += A[i] * A[i] + B[i] * B[i];
  if (pd > 1e-7 * n) { double r = n / (1.8 * sr); d->wms += (pw / n - d->wms) * r; d->dms += (pd / n - d->dms) * r; }
  int cq = atomic_load_explicit(&d->creq, memory_order_relaxed), pwr = G(POWER) > .5f;
  if (cq || d->cst) { float tg = clampf(sqrt(d->wms / (d->dms + 1e-12)), .05f, 16);
    if (!d->cst) { d->cst = 1; lim_init(&d->lim2); d->cw = 2 * LK; d->cg = tg; }
    float c1 = d->cg; d->cg += (tg - d->cg) * .02f; float cd = (d->cg - c1) / n; for (int i = 0; i < n; i++) { uL[i] *= c1 + cd * i; uR[i] *= c1 + cd * i; }
    lim_run(&d->lim2, uL, uR, n, db2lin(G(CEIL)), sr); if (d->cw > 0) d->cw -= n;
    d->cx.t = cq || pwr; if (cq && d->on.v >= 1) d->cx.v = 1;
    float x0 = d->cx.v, xd = (sm(&d->cx) - x0) / n; for (int i = 0; i < n; i++) { float k = x0 + xd * i; tL[i] += (uL[i] - tL[i]) * k; tR[i] += (uR[i] - tR[i]) * k; }
    if (!cq && (d->on.v >= 1 || d->cx.v < 1e-4f)) { d->cst = 0; d->cx.v = 0; } }
  d->on.t = cq && d->cw <= 0 ? 0 : G(POWER);
  float on = d->on.v; sm(&d->on); st = (d->on.v - on) / n; if (on < 1 || d->on.v < 1) for (int i = 0; i < n; i++) { float k = on + st * i; L[i] = tL[i] + (L[i] - tL[i]) * k; R[i] = tR[i] + (R[i] - tR[i]) * k; }

  /* проверка слуха: музыка стихает, тон идёт мимо всей обработки */
  int te = atomic_load_explicit(&d->te, memory_order_relaxed); d->tm.t = te < 0;
  if (te >= 0 || d->tm.v < 1 || d->ta[0].v > 0 || d->ta[1].v > 0) {
    float tg = atomic_load_explicit(&d->tg, memory_order_relaxed), tf = atomic_load_explicit(&d->tf, memory_order_relaxed), a0 = d->ta[0].v, a1 = d->ta[1].v, m0 = d->tm.v;
    if (tf != d->tfr && a0 + a1 < 1e-6f) d->tfr = tf;                     /* частота меняется только в тишине */
    d->ta[0].t = te == 0 && tf == d->tfr ? tg : 0; d->ta[1].t = te == 1 && tf == d->tfr ? tg : 0;
    for (int c = 0; c < 2; c++) { Sm *s = &d->ta[c]; s->v += (s->t - s->v) * .03f; if (s->t == 0 && s->v < 1e-7f) s->v = 0; } sm(&d->tm);
    for (int i = 0; i < n; i++) { float k = (float)i / n, s = sinf((float)d->tph), q = m0 + (d->tm.v - m0) * k; d->tph += 2 * PI * d->tfr / sr; if (d->tph > 2 * PI) d->tph -= 2 * PI;
      L[i] = L[i] * q + s * (a0 + (d->ta[0].v - a0) * k); R[i] = R[i] * q + s * (a1 + (d->ta[1].v - a1) * k); } }

  /* таймер сна: по квадрату, на слух это ровное убывание */
  float ft = atomic_load_explicit(&d->fto, memory_order_relaxed);
  if (d->fpos != ft || ft < 1) { float f0 = d->fpos, s = n / (sr * atomic_load_explicit(&d->fsec, memory_order_relaxed)); d->fpos += clampf(ft - f0, -s, s); float fd = (d->fpos - f0) / n;
    for (int i = 0; i < n; i++) { float k = f0 + fd * i; k *= k; L[i] *= k; R[i] *= k; } }

  float ol = d->met[M_OUT_L] * dec, or_ = d->met[M_OUT_R] * dec; unsigned w = d->rw;
  for (int i = 0; i < n; i++) { ol = fmaxf(ol, fabsf(L[i])); or_ = fmaxf(or_, fabsf(R[i])); d->ringL[(w + i) & (AU_RING - 1)] = .5f * (L[i] + R[i]); } d->rw = w + n; d->met[M_OUT_L] = ol; d->met[M_OUT_R] = or_;
  float gd = lin2db(gr_); d->met[M_LIMIT] = d->on.v > .5f ? fminf(gd, d->met[M_LIMIT] * dec) : 0; d->met[M_LEVEL] = lin2db(kg); d->met[M_NIGHT] = lin2db(d->ngain);
}

void dsp_process(Dsp *d, const float *const *in, float *L, float *R, int n) {
#if defined(__SSE2__)
  unsigned csr = _mm_getcsr(); _mm_setcsr(csr | 0x8040);   /* без денормализованных чисел */
#endif
  int tr = atomic_exchange(&d->treq, 0); if (tr) { d->tch = tr < 0 || tr > d->nch ? -1 : tr - 1; d->tpos = 0; d->dirty = 1; }
  if (atomic_exchange(&d->dirty, 0)) refresh(d);
  int nch = d->nch;
  for (int o = 0; o < n; o += AU_BLOCK) { int k = n - o < AU_BLOCK ? n - o : AU_BLOCK; block(d, in, o, nch, L + o, R + o, k); }
#if defined(__SSE2__)
  _mm_setcsr(csr);
#endif
}
void dsp_meters(Dsp *d, float *o) { for (int i = 0; i < M_COUNT; i++) o[i] = d->met[i]; }
void dsp_cpu(Dsp *d, float l) { d->met[M_CPU] += (l - d->met[M_CPU]) * .02f; }

/* спектр выхода: логарифмические полосы 20 Гц - 20 кГц, 0..1 (−78..−6 дБ с наклоном 3 дБ/окт) */
void dsp_spectrum(Dsp *d, float *out, int nb) {
  enum { N = 8192 }; static _Thread_local float re[N], im[N], win[N]; if (win[N / 2] == 0) for (int i = 0; i < N; i++) win[i] = .5f - .5f * cosf(2 * PI * i / N); unsigned w = d->rw;
  for (int i = 0; i < N; i++) { float x = d->ringL[(w - N + i) & (AU_RING - 1)]; re[i] = x * win[i]; im[i] = 0; }
  fft_run(&d->fft, re, im);
  for (int b = 0; b < nb; b++) {
    float f0 = 20 * powf(1000, (float)b / nb), f1 = 20 * powf(1000, (float)(b + 1) / nb), k0 = f0 * N / d->sr, k1 = f1 * N / d->sr, m = 0;
    if (k1 - k0 < 2) { float k = .5f * (k0 + k1); int i = (int)k; float t = k - i, a = re[i] * re[i] + im[i] * im[i], c = re[i + 1] * re[i + 1] + im[i + 1] * im[i + 1]; m = a + (c - a) * t; }
    else for (int i = (int)k0; i <= (int)k1 && i < N / 2; i++) { float a = re[i] * re[i] + im[i] * im[i]; if (a > m) m = a; }
    float db = 10 * log10f(m * 16.f / ((float)N * N) + 1e-12f) + 3 * log2f(sqrtf(f0 * f1) / 1000);
    out[b] = clampf((db + 78) / 66, 0, 1);
  }
}

int dsp_set_ir(Dsp *d, const float *l, const float *r, int n, float rate) {
  Conv *old = atomic_exchange(&d->trash, NULL); conv_free(old);
  if (n <= 0) return 0;
  double ratio = rate / d->sr; int m = (int)(n / ratio); int mx = (int)(d->sr * 2.5f); if (m > mx) m = mx; if (m < 1) return -1;
  float *a = calloc(m, 4), *b = calloc(m, 4); double cut = ratio > 1 ? 1 / ratio : 1, pw = 0;
  for (int i = 0; i < m; i++) { double c = i * ratio; int k0 = (int)floor(c);
    if (ratio == 1) { a[i] = l[i]; b[i] = r[i]; }
    else for (int k = k0 - 31; k <= k0 + 32; k++) if (k >= 0 && k < n) { double x = c - k, s = fabs(x) < 1e-9 ? 1 : sin(PI * x * cut) / (PI * x * cut), wn = .5 + .5 * cos(PI * x / 33); a[i] += l[k] * s * wn * cut; b[i] += r[k] * s * wn * cut; }
  }
  /* громкость с импульсом и без него - примерно одинаковая: нормируем по средней АЧХ */
  for (int i = 0; i < m; i++) pw += .5 * (a[i] * (double)a[i] + b[i] * (double)b[i]);
  float g = pw > 0 ? 1 / sqrt(pw) : 1; for (int i = 0; i < m; i++) { a[i] *= g; b[i] *= g; }
  Conv *c = conv_new(a, b, m); free(a); free(b);
  old = atomic_exchange(&d->pend, c); conv_free(old); atomic_store(&d->dirty, 1);
  return m;
}
