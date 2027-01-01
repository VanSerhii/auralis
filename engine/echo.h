/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
 * Auralis - подавление эха: из микрофона вычитается то, что в этот момент играют колонки. Подключается в mic.c после блока Den.
 * Путь «колонки -> комната -> микрофон» оценивается фильтром Калмана в частотной области: он сам решает, насколько верить каждому кадру,
 * поэтому не портится, когда человек и колонки говорят одновременно. То, что не вычлось, приглушает den_run. */
#define EP 30                       /* кусков по 10 мс: эхо ищется в пределах 300 мс */
#define EA 0.9997f
typedef struct { float re[NB], im[NB]; } Cx;
typedef struct {
  Cx X[2][EP], W[2][EP]; float P[2][EP][NB], psi[NB], xt[2][NF]; int head, quiet, turn, bad, hold, age; float sd, se, tl[2][EP * FR + NF];
} Aec;
static void aec_reset(Aec *a) { memset(a->W, 0, sizeof a->W); for (int c = 0; c < 2; c++) for (int p = 0; p < EP; p++) for (int k = 0; k < NB; k++) a->P[c][p][k] = .25f; a->bad = a->age = a->hold = 0; a->sd = a->se = 0; }
static void aec_init(Aec *a) { memset(a, 0, sizeof *a); aec_reset(a); a->quiet = EP + 2; }
/* два вещественных спектра из одного комплексного преобразования и обратно */
static void split(const float *re, const float *im, Cx *a, Cx *b) {
  for (int k = 0; k < NB; k++) { int j = (NF - k) & (NF - 1); a->re[k] = .5f * (re[k] + re[j]); a->im[k] = .5f * (im[k] - im[j]); b->re[k] = .5f * (im[k] + im[j]); b->im[k] = .5f * (re[j] - re[k]); }
}
static void join(const Cx *a, const Cx *b, float *re, float *im) { /* сразу сопряжённое: прямое БПФ даст обратное, im с минусом */
  for (int k = 0; k < NB; k++) { float r = a->re[k] - (b ? b->im[k] : 0), i = a->im[k] + (b ? b->re[k] : 0); re[k] = r; im[k] = -i;
    if (k && k < NB - 1) { re[NF - k] = a->re[k] + (b ? b->im[k] : 0); im[NF - k] = a->im[k] - (b ? b->re[k] : 0); } }
}
/* Звук колонок стал приходить раньше или позже на d отсчётов (система поменяла порядок потоков): комната та же, поэтому найденный путь
 * не учим заново, а сдвигаем на столько же. */
static void aec_shift(Aec *a, const Fft *f, int d) {
  if (!d) return;
  if (abs(d) >= EP * FR || a->age < 60) { aec_reset(a); return; }                 /* почти ничему не научились - проще начать с начала */
  float re[NF], im[NF]; memset(a->tl, 0, sizeof a->tl);
  for (int p = 0; p < EP; p++) { join(&a->W[0][p], &a->W[1][p], re, im); fft_run(f, re, im); for (int i = 0; i < FR; i++) { a->tl[0][p * FR + i] = re[i] / NF; a->tl[1][p * FR + i] = -im[i] / NF; } }
  for (int p = 0; p < EP; p++) { memset(re, 0, sizeof re); memset(im, 0, sizeof im);
    for (int i = 0; i < FR; i++) { int j = p * FR + i - d; if (j >= 0 && j < EP * FR) { re[i] = a->tl[0][j]; im[i] = a->tl[1][j]; } }
    fft_run(f, re, im); split(re, im, &a->W[0][p], &a->W[1][p]); }
  /* вместе с путём переезжает и уверенность в нём */
  float pk[EP]; for (int c = 0; c < 2; c++) for (int k = 0; k < NB; k++) { for (int p = 0; p < EP; p++) pk[p] = a->P[c][p][k]; for (int p = 0; p < EP; p++) { float x = p - (float)d / FR; int j = (int)floorf(x); float a0 = j >= 0 && j < EP ? pk[j] : .01f, a1 = j + 1 >= 0 && j + 1 < EP ? pk[j + 1] : .01f; a->P[c][p][k] = fmaxf(a0, a1); } }
  memset(a->X, 0, sizeof a->X); memset(a->xt, 0, sizeof a->xt); a->hold = EP + 2; a->bad = 0;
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
  a->sd += (pd - a->sd) * .03f; a->se += (pe - a->se) * .03f; a->bad = !a->hold && a->se > 1.5f * a->sd + 1e-4f ? a->bad + 1 : 0;
  if (a->bad > 15) { aec_reset(a); memcpy(e, d, FR * 4); memset(y, 0, FR * 4); return; }
  if (a->hold) { a->hold--; if (pe > pd) memcpy(e, d, FR * 4); return; }              /* история звука после сдвига ещё неполная: не учимся */
  a->age++;
  for (int k = 0; k < NB; k++) { float q = E.re[k] * E.re[k] + E.im[k] * E.im[k]; a->psi[k] += (q - a->psi[k]) * .1f; D[k] = 1 / (D[k] + fmaxf(a->psi[k], q) * ((float)NF / FR) * .3f + 1e-6f); }
  for (int c = 0; c < 2; c++) for (int p = 0; p < EP; p++) { const Cx *X = &a->X[c][(a->head + p) % EP]; Cx *W = &a->W[c][p]; float *P = a->P[c][p];
    for (int k = 0; k < NB; k++) { float mu = P[k] * D[k], xr = X->re[k], xi = X->im[k], x2 = xr * xr + xi * xi; W->re[k] = EA * (W->re[k] + mu * (xr * E.re[k] + xi * E.im[k])); W->im[k] = EA * (W->im[k] + mu * (xr * E.im[k] - xi * E.re[k]));
      P[k] = EA * EA * (1 - (float)FR / NF * mu * x2) * P[k] + (1 - EA * EA) * (W->re[k] * W->re[k] + W->im[k] * W->im[k]) + 1e-9f; } }
  /* каждый кусок отвечает только за свои 10 мс: по очереди убираем лишнее */
  for (int q = 0; q < 5; q++) { int p = a->turn = (a->turn + 1) % EP; join(&a->W[0][p], &a->W[1][p], re, im); fft_run(f, re, im);
    for (int i = 0; i < NF; i++) { re[i] = i < FR ? re[i] / NF : 0; im[i] = i < FR ? -im[i] / NF : 0; } fft_run(f, re, im); split(re, im, &a->W[0][p], &a->W[1][p]); }
  if (pe > pd) memcpy(e, d, FR * 4);                                          /* хуже, чем было, не делаем */
}
