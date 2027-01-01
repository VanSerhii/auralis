/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
 * Auralis - звук, подписанный временем: передаётся между потоками, у которых разные циклы и часы. Нужен подавлению эха и второму устройству. */
#pragma once
#include <math.h>
#include <stdatomic.h>
#include <stdint.h>
#include <string.h>
#define FAR 65536
/* ───────── что играют колонки: буфер между двумя потоками ─────────
 * Воспроизведение и микрофон работают в разных циклах, иногда с разными часами. Каждая порция звука подписана временем, когда она выйдет из колонок;
 * микрофон берёт ту часть, которая звучала, когда он слушал, и плавно подстраивает скорость чтения, если часы расходятся. */
typedef struct { float m[FAR], s[FAR]; atomic_ullong w; atomic_uint seq; uint64_t aw; int64_t at; double rp, avg, intg; double lead, shift; int live, off; atomic_int want; } Far;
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
      if (r->rp + n + v * dt + 4 > (double)w) { double lack = r->rp + left + 8 - (double)w; double c = lack > 0 ? lack + 128 : 256; r->live = 0; r->lead -= c; r->shift -= c; }                /* колонки ещё не успели дать столько вперёд: берём чуть более ранний звук */
      else { double st = 1 + v / 48000, p = r->rp; if (v == 0) p = floor(p + .5);
        if (v == 0) for (int i = 0; i < n; i++) { uint64_t j = (uint64_t)p + i; m[i] = r->m[j & (FAR - 1)]; s[i] = r->s[j & (FAR - 1)]; }
        else for (int i = 0; i < n; i++) { double x1 = p + st * i; uint64_t j = (uint64_t)x1; float f = x1 - j; m[i] = cub(r->m, j, f); s[i] = cub(r->s, j, f); }
        r->rp = p + st * n; return; } } }
  /* начало: встаём на своё место; если нужного звука ещё нет, уменьшаем запас и запоминаем его, чтобы потом попадать в ту же точку */
  double room = (double)w - left - 8 - pos; if (r->lead > room) { r->shift += room - 128 - r->lead; r->lead = room - 128; }
  if (pos + r->lead < 4096) { memset(m, 0, n * 4); memset(s, 0, n * 4); return; }
  r->rp = floor(pos + r->lead); r->avg = r->off = 0; r->live = 1;
  for (int i = 0; i < n; i++) { uint64_t j = (uint64_t)r->rp + i; m[i] = r->m[j & (FAR - 1)]; s[i] = r->s[j & (FAR - 1)]; } r->rp += n;
}
