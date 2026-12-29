/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
 * Auralis - подавление эха: из микрофона вычитается то, что в этот момент играют колонки. Подключается в mic.c после блока Den.
 * Путь «колонки -> комната -> микрофон» оценивается фильтром Калмана в частотной области: он сам решает, насколько верить каждому кадру,
 * поэтому не портится, когда человек и колонки говорят одновременно. То, что не вычлось, приглушает den_run. */
#define EP 30                       /* кусков по 10 мс: эхо ищется в пределах 300 мс */
#define EA 0.9997f
#define FAR 65536
typedef struct { float re[NB], im[NB]; } Cx;
typedef struct {
  Cx X[2][EP], W[2][EP]; float P[2][EP][NB], psi[NB], xt[2][NF]; int head, quiet, turn, bad; float sd, se;
} Aec;
static void aec_reset(Aec *a) { memset(a->W, 0, sizeof a->W); for (int c = 0; c < 2; c++) for (int p = 0; p < EP; p++) for (int k = 0; k < NB; k++) a->P[c][p][k] = .25f; a->bad = 0; a->sd = a->se = 0; }
static void aec_init(Aec *a) { memset(a, 0, sizeof *a); aec_reset(a); a->quiet = EP + 2; }
/* два вещественных спектра из одного комплексного преобразования и обратно */
static void split(const float *re, const float *im, Cx *a, Cx *b) {
  for (int k = 0; k < NB; k++) { int j = (NF - k) & (NF - 1); a->re[k] = .5f * (re[k] + re[j]); a->im[k] = .5f * (im[k] - im[j]); b->re[k] = .5f * (im[k] + im[j]); b->im[k] = .5f * (re[j] - re[k]); }
}
static void join(const Cx *a, const Cx *b, float *re, float *im) { /* сразу сопряжённое: прямое БПФ даст обратное, im с минусом */
  for (int k = 0; k < NB; k++) { float r = a->re[k] - (b ? b->im[k] : 0), i = a->im[k] + (b ? b->re[k] : 0); re[k] = r; im[k] = -i;
    if (k && k < NB - 1) { re[NF - k] = a->re[k] + (b ? b->im[k] : 0); im[NF - k] = a->im[k] - (b ? b->re[k] : 0); } }
}
/* d - микрофон, m и s - сумма и разность каналов колонок; e - без эха, y - найденное эхо */
static void aec_run(Aec *a, const Fft *f, const float *d, const float *m, const float *s, float *e, float *y) {
  float re[NF], im[NF], pw = 0; for (int i = 0; i < FR; i++) pw += m[i] * m[i] + s[i] * s[i];
  a->quiet = pw > 1e-8f ? 0 : a->quiet + 1;
  if (a->quiet > EP + 2) { memcpy(e, d, FR * 4); memset(y, 0, FR * 4); return; }     /* колонки молчат: считать нечего */
  memmove(a->xt[0], a->xt[0] + FR, (NF - FR) * 4); memcpy(a->xt[0] + NF - FR, m, FR * 4); memmove(a->xt[1], a->xt[1] + FR, (NF - FR) * 4); memcpy(a->xt[1] + NF - FR, s, FR * 4);
  a->head = (a->head + EP - 1) % EP; memcpy(re, a->xt[0], sizeof re); memcpy(im, a->xt[1], sizeof im); fft_run(f, re, im); split(re, im, &a->X[0][a->head], &a->X[1][a->head]);
  Cx Y = {0}, E; float D[NB] = {0};
  for (int c = 0; c < 2; c++) for (int p = 0; p < EP; p++) { const Cx *X = &a->X[c][(a->head + p) % EP], *W = &a->W[c][p]; const float *P = a->P[c][p];
    for (int k = 0; k < NB; k++) { Y.re[k] += X->re[k] * W->re[k] - X->im[k] * W->im[k]; Y.im[k] += X->re[k] * W->im[k] + X->im[k] * W->re[k]; D[k] += P[k] * (X->re[k] * X->re[k] + X->im[k] * X->im[k]); } }
  join(&Y, NULL, re, im); fft_run(f, re, im); float pd = 0, pe = 0;
  for (int i = 0; i < FR; i++) { y[i] = re[NF - FR + i] / NF; e[i] = d[i] - y[i]; pd += d[i] * d[i]; pe += e[i] * e[i]; }
  memset(re, 0, sizeof re); memset(im, 0, sizeof im); memcpy(re + NF - FR, e, FR * 4); fft_run(f, re, im); memcpy(E.re, re, sizeof E.re); memcpy(E.im, im, sizeof E.im);
  /* устройство сменилось или задержка прыгнула: оценка только вредит - начинаем заново */
  a->sd += (pd - a->sd) * .03f; a->se += (pe - a->se) * .03f; a->bad = a->se > 1.5f * a->sd + 1e-4f ? a->bad + 1 : 0;
  if (a->bad > 15) { aec_reset(a); memcpy(e, d, FR * 4); memset(y, 0, FR * 4); return; }
  for (int k = 0; k < NB; k++) { float q = E.re[k] * E.re[k] + E.im[k] * E.im[k]; a->psi[k] += (q - a->psi[k]) * .1f; D[k] = 1 / (D[k] + fmaxf(a->psi[k], q) * ((float)NF / FR) * .3f + 1e-6f); }
  for (int c = 0; c < 2; c++) for (int p = 0; p < EP; p++) { const Cx *X = &a->X[c][(a->head + p) % EP]; Cx *W = &a->W[c][p]; float *P = a->P[c][p];
    for (int k = 0; k < NB; k++) { float mu = P[k] * D[k], xr = X->re[k], xi = X->im[k], x2 = xr * xr + xi * xi; W->re[k] = EA * (W->re[k] + mu * (xr * E.re[k] + xi * E.im[k])); W->im[k] = EA * (W->im[k] + mu * (xr * E.im[k] - xi * E.re[k]));
      P[k] = EA * EA * (1 - (float)FR / NF * mu * x2) * P[k] + (1 - EA * EA) * (W->re[k] * W->re[k] + W->im[k] * W->im[k]) + 1e-9f; } }
  /* каждый кусок отвечает только за свои 10 мс: по очереди убираем лишнее */
  for (int q = 0; q < 5; q++) { int p = a->turn = (a->turn + 1) % EP; join(&a->W[0][p], &a->W[1][p], re, im); fft_run(f, re, im);
    for (int i = 0; i < NF; i++) { re[i] = i < FR ? re[i] / NF : 0; im[i] = i < FR ? -im[i] / NF : 0; } fft_run(f, re, im); split(re, im, &a->W[0][p], &a->W[1][p]); }
  if (pe > pd) memcpy(e, d, FR * 4);                                          /* хуже, чем было, не делаем */
}

/* ───────── что играют колонки: буфер между двумя потоками ─────────
 * Воспроизведение и микрофон работают в разных циклах, иногда с разными часами. Каждая порция звука подписана временем, когда она выйдет из колонок;
 * микрофон берёт ту часть, которая звучала, когда он слушал, и плавно подстраивает скорость чтения, если часы расходятся. */
typedef struct { float m[FAR], s[FAR]; atomic_ullong w; atomic_uint seq; uint64_t aw; int64_t at; double rp, avg, intg; double lead; int live, off; atomic_int want; } Far;
static void far_put(Far *r, const float *L, const float *R, int n, int64_t t) {
  uint64_t w = atomic_load_explicit(&r->w, memory_order_relaxed);
  for (int i = 0; i < n; i++) { r->m[(w + i) & (FAR - 1)] = .5f * (L[i] + R[i]); r->s[(w + i) & (FAR - 1)] = .5f * (L[i] - R[i]); }
  atomic_fetch_add(&r->seq, 1); r->aw = w; r->at = t; atomic_fetch_add(&r->seq, 1); atomic_store_explicit(&r->w, w + n, memory_order_release);
}
static float cub(const float *b, uint64_t i, float f) { float a = b[(i - 1) & (FAR - 1)], c = b[i & (FAR - 1)], d = b[(i + 1) & (FAR - 1)], e = b[(i + 2) & (FAR - 1)]; return c + .5f * f * (d - a + f * (2 * a - 5 * c + 4 * d - e + f * (3 * (c - d) + e - a))); }
/* left - сколько ещё отсчётов этой порции микрофона впереди: запас считается сразу на всю порцию */
static void far_get(Far *r, float *m, float *s, int n, int left, int64_t t) {
  uint64_t aw, w; int64_t at; unsigned q; int tries = 0;
  do { q = atomic_load(&r->seq); aw = r->aw; at = r->at; w = atomic_load_explicit(&r->w, memory_order_acquire); } while ((q & 1 || q != atomic_load(&r->seq)) && ++tries < 50);
  double pos = (double)aw + (double)(t - at) * 48e-6; int fresh = w > 4096 && fabs((double)(t - at)) < 4e8 && tries < 50;
  if (!fresh) { r->live = 0; memset(m, 0, n * 4); memset(s, 0, n * 4); return; }
  double tgt = pos + r->lead;
  if (r->live) { double e = tgt - r->rp; if (fabs(e) > 1500) r->live = 0; else {
      double dt = n / 48000.0;
      /* скачок в сообщаемом времени: короткий пропускаем, а если новое время держится, встаём на него сразу, не растягивая звук */
      if (fabs(e - r->avg) > 96) { r->off += n; if (r->off > 9600) { r->rp = floor(r->rp + e + .5); r->avg = e = 0; r->off = 0; } else e = r->avg; } else r->off = 0;
      r->avg += (e - r->avg) * fmin(1, dt / .8); double x = fabs(r->avg) < 1 ? 0 : r->avg - copysign(1, r->avg); r->intg = fmin(20, fmax(-20, r->intg + .03 * x * dt)); double v = .35 * x + r->intg;
      if (fabs(v) < .05) v = 0;
      if (r->rp + n + v * dt + 4 > (double)w) { double lack = r->rp + left + 8 - (double)w; r->live = 0; r->lead -= lack > 0 ? lack + 128 : 256; }                /* колонки ещё не успели дать столько вперёд: берём чуть более ранний звук */
      else { double st = 1 + v / 48000, p = r->rp; if (v == 0) p = floor(p + .5);
        if (v == 0) for (int i = 0; i < n; i++) { uint64_t j = (uint64_t)p + i; m[i] = r->m[j & (FAR - 1)]; s[i] = r->s[j & (FAR - 1)]; }
        else for (int i = 0; i < n; i++) { double x1 = p + st * i; uint64_t j = (uint64_t)x1; float f = x1 - j; m[i] = cub(r->m, j, f); s[i] = cub(r->s, j, f); }
        r->rp = p + st * n; return; } } }
  /* начало: встаём на своё место; если нужного звука ещё нет, уменьшаем запас и запоминаем его, чтобы потом попадать в ту же точку */
  double room = (double)w - left - 8 - pos; if (r->lead > room) r->lead = room - 128; if (pos + r->lead > 4096) { r->rp = floor(pos + r->lead + n); r->avg = r->off = 0; r->live = 1; }
  memset(m, 0, n * 4); memset(s, 0, n * 4);
}
