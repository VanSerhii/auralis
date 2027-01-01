/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
 * Auralis - микрофон: шумоподавление, тишина в паузах, чёткость, мягкие «с», ровная громкость.
 * В системе появляется устройство записи «Auralis Mic». Настоящий микрофон работает, только пока его кто-то слушает. */
#include "auralis.h"
#include "blocks.h"
#include "far.h"
#include "denoise/nsr.h"
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#define FR 480
#define SR 48000.0
#define RN 32768

/* Ровный шум (шипение, вентилятор, гул сети): измеряем фон в каждой частоте по самым тихим мгновениям и вычитаем его. */
#define NF 1024
#define NB (NF / 2 + 1)
#define EB 33                        /* полос, в которых оценивается остаток эха */
#include "echo.h"
typedef struct { Fft fft; float win[2 * FR], prev[FR], prevy[FR], ola[FR], psd[NB], mn[NB], cur[NB], noise[NB], xi[NB], g[NB]; int t, init; float snr; float em[EB], ym[EB], ey[EB], yy[EB], ge[NB], tail[NB], echo, near; } Den;
static void den_init(Den *d) { fft_init(&d->fft, NF); for (int i = 0; i < 2 * FR; i++) d->win[i] = sinf(PI * (i + .5) / (2 * FR)); for (int k = 0; k < NB; k++) d->ge[k] = 1; }
/* Остаток эха: то, что колонки исказили сами, вычесть нельзя, но можно приглушить там, где его больше, чем голоса.
 * Доля остатка измеряется по тому, как громкость сигнала повторяет громкость найденного эха. */
static void echo_gain(Den *d, const float *sm, const float *yp) {
  float a = 0, b = 0, c = 0;
  for (int q = 0; q < EB; q++) { int k0 = q * 16, k1 = SPA_MIN(k0 + 16, NB); float e = 0, y = 0; for (int k = k0; k < k1; k++) { e += sm[k]; y += yp[k]; }
    e = sqrtf(e); y = sqrtf(y); d->em[q] += (e - d->em[q]) * .03f; d->ym[q] += (y - d->ym[q]) * .03f; float de = e - d->em[q], dy = y - d->ym[q];
    d->ey[q] += (de * dy - d->ey[q]) * .02f; d->yy[q] += (dy * dy - d->yy[q]) * .02f; float lk = clampf(d->ey[q] / (d->yy[q] + 1e-9f), .06f, 1); lk = lk * lk * 2.2f;
    for (int k = k0; k < k1; k++) { float r = lk * yp[k]; r = d->tail[k] = fmaxf(r, d->tail[k] * .55f); float h = clampf(1 - r / (sm[k] + 1e-9f), .012f, 1); d->ge[k] += (h - d->ge[k]) * (h < d->ge[k] ? .75f : .45f); if (k > 6 && k < 120) { a += sm[k] + yp[k]; b += sm[k] * d->ge[k] * d->ge[k]; c += r; } } }
  d->echo = (b + 1e-9f) / (a + 1e-9f);                                       /* доля оставленного: 1 - эха нет, 0 - один только звук колонок */
  float near = clampf((b / (c + 1e-9f) - 1.5f) / 4, 0, 1); d->near += (near - d->near) * (near > d->near ? .6f : .25f);   /* говорит ли человек, а не колонки */
}
static void den_run(Den *d, const float *x, const float *echo, float *y, float amount) { /* задержка - один кадр */
  float re[NF] = {0}, im[NF] = {0}; for (int i = 0; i < FR; i++) { re[i] = d->prev[i] * d->win[i]; re[FR + i] = x[i] * d->win[FR + i]; } memcpy(d->prev, x, sizeof d->prev);
  int ec = 0; for (int i = 0; i < FR; i++) { im[i] = d->prevy[i] * d->win[i]; im[FR + i] = echo[i] * d->win[FR + i]; ec |= echo[i] != 0 || d->prevy[i] != 0; } memcpy(d->prevy, echo, sizeof d->prevy);
  fft_run(&d->fft, re, im); float es = 0, en = 0, sm[NB];
  if (ec) { Cx a, b; float yp[NB]; split(re, im, &a, &b); for (int k = 0; k < NB; k++) { re[k] = a.re[k]; im[k] = a.im[k]; sm[k] = re[k] * re[k] + im[k] * im[k]; yp[k] = b.re[k] * b.re[k] + b.im[k] * b.im[k]; } echo_gain(d, sm, yp); }
  else { d->echo = d->near = 1; for (int k = 0; k < NB; k++) { d->ge[k] += (1 - d->ge[k]) * .5f; d->tail[k] = 0; sm[k] = re[k] * re[k] + im[k] * im[k]; } }
  for (int k = 0; k < NB; k++) { float p = k > 1 && k < NB - 2 ? (sm[k - 2] + sm[k - 1] + sm[k] + sm[k + 1] + sm[k + 2]) * .2f : sm[k]; d->psd[k] = d->t ? d->psd[k] * .85f + p * .15f : p;
    if (!d->t) { d->mn[k] = d->cur[k] = d->psd[k]; }
    d->cur[k] = fminf(d->cur[k], d->psd[k]); }
  if (++d->t % 90 == 0) for (int k = 0; k < NB; k++) { d->mn[k] = d->cur[k]; d->cur[k] = d->psd[k]; }
  for (int k = 0; k < NB; k++) {
    float nz = fminf(d->mn[k], d->cur[k]) * 1.55f + 1e-9f; d->noise[k] += (nz - d->noise[k]) * (d->t < 40 || nz < d->noise[k] ? .3f : .05f); nz = d->noise[k];
    float post = sm[k] / nz, xi = .96f * d->g[k] * d->g[k] * d->xi[k] + .04f * fmaxf(post - 1, 0); d->xi[k] = post; xi = fmaxf(xi, .003f); float g = xi / (1 + xi); d->g[k] = g;
    if (k > 6 && k < 90) { es += sm[k]; en += nz; }
    g = powf(fmaxf(g, .035f), amount) * d->ge[k]; re[k] *= g; im[k] *= g; if (k && k < NB - 1) { re[NF - k] = re[k]; im[NF - k] = -im[k]; } }
  d->snr = 10 * log10f((es + 1e-12f) / (en + 1e-12f));
  for (int k = 0; k < NF; k++) { im[k] = -im[k]; }
  fft_run(&d->fft, re, im);
  for (int i = 0; i < FR; i++) { y[i] = d->ola[i] + re[i] / NF * d->win[i]; d->ola[i] = re[FR + i] / NF * d->win[FR + i]; }
}

struct Mic {
  Den den; Aec aec; Far far; float fm[FR], fs[FR]; _Atomic float echo;
  Dsp *par; atomic_int dirty; DenoiseState *rn;
  float in[FR], out[FR], dry[FR]; int pos;
  Biq hp, hp2, low, pres, air, sdet; float gate, lev, ess, ssd, nr; Lim lim; float hold;
  _Atomic float mi, mo, vad;
  struct pw_thread_loop *loop; struct pw_stream *cap, *src; struct spa_hook lc, ls; atomic_int cs, ss;
  float ring[RN]; unsigned rw, rr; int primed, q; float cll, crr, clr; atomic_int under, over, cyc, quant; _Atomic float corr;
};

Mic *mic_new(Dsp *p) {
  Mic *m = calloc(1, sizeof *m); m->par = p; m->rn = nsr_create(NULL); m->dirty = 1; m->gate = m->lev = m->ess = 1; m->nr = 1; lim_init(&m->lim); den_init(&m->den); aec_init(&m->aec); m->far.lead = 2880;
  biq_jump(&m->hp, design(F_HP, 80, 0, .54, SR)); biq_jump(&m->hp2, design(F_HP, 80, 0, 1.3, SR)); biq_jump(&m->sdet, design(F_HP, 5500, 0, .8, SR));
  biq_init(&m->low); biq_init(&m->pres); biq_init(&m->air); m->cs = m->ss = PW_STREAM_STATE_UNCONNECTED; return m;
}
void mic_free(Mic *m) { mic_stop(m); nsr_destroy(m->rn); fft_free(&m->den.fft); free(m); }
void mic_dirty(Mic *m) { atomic_store(&m->dirty, 1); }
#define G(x) dsp_get(m->par, P_##x)

static void frame(Mic *m) {
  float x[FR], r[FR], z[FR], eh[FR] = {0}; memcpy(x, m->in, sizeof x);
  if (atomic_exchange(&m->dirty, 0)) { float c = G(MIC_CLAR);
    biq_target(&m->low, c > .01f ? design(F_PK, 260, -5 * c, .8, SR) : IDENT); biq_target(&m->pres, c > .01f ? design(F_PK, 3300, 6 * c, .8, SR) : IDENT); biq_target(&m->air, c > .01f ? design(F_HS, 9000, 4 * c, .7, SR) : IDENT); }
  float pi = 0; for (int i = 0; i < FR; i++) { if (!(fabsf(x[i]) < 8)) x[i] = 0; pi = fmaxf(pi, fabsf(x[i])); }
  if (fabs(m->far.shift) >= 1) { aec_shift(&m->aec, &m->den.fft, (int)lrint(m->far.shift)); m->far.shift = 0; }
  if (G(MIC_ECHO) > .5f) { memcpy(z, x, sizeof z); aec_run(&m->aec, &m->den.fft, z, m->fm, m->fs, x, eh); }
  for (int o = 0; o < FR; o += AU_BLOCK) { biq_run(&m->hp, x + o, eh + o, AU_BLOCK); biq_run(&m->hp2, x + o, eh + o, AU_BLOCK); }
  /* нейросеть отдаёт результат с задержкой в один кадр: исходный звук придерживаем на столько же, чтобы их можно было смешивать */
  float nr = G(MIC_NR), y[FR]; den_run(&m->den, x, eh, y, nr); memcpy(x, y, sizeof x);
  float s[FR]; for (int i = 0; i < FR; i++) s[i] = x[i] * 32768;
  float vad = nsr_process_frame(m->rn, r, s), n0 = m->nr, w = 0; vad *= clampf((m->den.snr - 3) / 5, 0, 1) * m->den.near; m->echo = m->den.echo;   /* голос из колонок - не речь человека */ m->nr += (nr - m->nr) * .2f;
  for (int i = 0; i < FR; i++) { float k = n0 + (m->nr - n0) * i / FR; r[i] = m->dry[i] + (r[i] / 32768 - m->dry[i]) * k; w += r[i] * r[i]; }
  memcpy(m->dry, x, sizeof x); w = sqrtf(w / FR);
  /* между словами - тише; начало слова не съедается: открываемся быстро, закрываемся через треть секунды */
  if (vad > .45f) m->hold = .35f; else m->hold -= FR / SR;
  float gt = m->hold > 0 ? 1 : 1 - .456f * G(MIC_NR), g0 = m->gate; m->gate += (gt - m->gate) * (gt > m->gate ? .7f : .12f);
  /* ровная громкость: подстраивается только по речи */
  float lt = m->lev; if (G(MIC_LEV) > .5f) { if (vad > .6f && w > 1e-4f) lt = clampf(.11f / w, .25f, 14); if (m->den.near < .95f && lt > m->lev) lt = m->lev; } else lt = 1;
  float l0 = m->lev; m->lev += (lt - m->lev) * (lt < m->lev ? .06f : .012f); float mg = db2lin(G(MIC_GAIN)), soft = G(MIC_SOFT);
  for (int o = 0; o < FR; o += AU_BLOCK) {
    float *p = r + o, d[AU_BLOCK], e = 0, a = 0; memset(z, 0, AU_BLOCK * 4);
    biq_run(&m->low, p, z, AU_BLOCK); memset(z, 0, AU_BLOCK * 4); biq_run(&m->pres, p, z, AU_BLOCK); memset(z, 0, AU_BLOCK * 4); biq_run(&m->air, p, z, AU_BLOCK);
    memcpy(d, p, sizeof d); memset(z, 0, AU_BLOCK * 4); biq_run(&m->sdet, d, z, AU_BLOCK);
    for (int i = 0; i < AU_BLOCK; i++) { e += d[i] * d[i]; a += p[i] * p[i]; }
    m->ssd += (e - m->ssd) * .3f; float over = m->ssd > 1e-7f ? m->ssd / (a + 1e-6f) : 0, st = over > .35f ? 1 - soft * clampf((over - .35f) * 2.2f, 0, .85f) : 1, s0 = m->ess; m->ess += (st - m->ess) * .25f;
    for (int i = 0; i < AU_BLOCK; i++) { float t = (float)(o + i) / FR, se = s0 + (m->ess - s0) * i / AU_BLOCK; p[i] = (p[i] - d[i] * (1 - se)) * (g0 + (m->gate - g0) * t) * (l0 + (m->lev - l0) * t) * mg; }
  }
  memcpy(z, r, sizeof z); lim_run(&m->lim, r, z, FR, .8f, SR);
  float po = 0; for (int i = 0; i < FR; i++) po = fmaxf(po, fabsf(r[i]));
  memcpy(m->out, r, sizeof r); m->mi = fmaxf(pi, m->mi * .8f); m->mo = fmaxf(po, m->mo * .8f); m->vad = vad;
}
void mic_process(Mic *m, const float *in, const float *fm, const float *fs, float *out, int n) {
#if defined(__SSE2__)
  unsigned csr = _mm_getcsr(); _mm_setcsr(csr | 0x8040);
#endif
  for (int i = 0; i < n; i++) { float x = in ? in[i] : 0; if (out) out[i] = m->out[m->pos]; m->in[m->pos] = x; m->fm[m->pos] = fm ? fm[i] : 0; m->fs[m->pos] = fs ? fs[i] : 0; if (++m->pos == FR) { frame(m); m->pos = 0; } }
#if defined(__SSE2__)
  _mm_setcsr(csr);
#endif
}

/* ───────── PipeWire: настоящий микрофон -> обработка -> виртуальный микрофон ───────── */
/* Вход и выход не зависят от порядка, в котором их вызывает сервер: между ними буфер с запасом в один цикл. */
static void cap_process(void *u) {
  Mic *m = u; struct pw_buffer *b;
  while ((b = pw_stream_dequeue_buffer(m->cap))) {
    struct spa_buffer *sb = b->buffer; const float *c[2] = {NULL, NULL}; uint32_t n = UINT32_MAX;
    for (uint32_t k = 0; k < sb->n_datas && k < 2; k++) { struct spa_data *d = &sb->datas[k]; if (!d->data) continue; uint32_t off = SPA_MIN(d->chunk->offset, d->maxsize); c[k] = SPA_PTROFF(d->data, off, float); n = SPA_MIN(n, SPA_MIN(d->chunk->size, d->maxsize - off) / 4); }
    if (n != UINT32_MAX && c[0]) {
      const float *l = c[0], *r = c[1] ? c[1] : c[0]; float ll = 0, rr = 0, lr = 0;
      for (uint32_t i = 0; i < n; i++) { ll += l[i] * l[i]; rr += r[i] * r[i]; lr += l[i] * r[i]; }
      float k = fminf(1, n / 24000.f); m->cll += (ll - m->cll) * k; m->crr += (rr - m->crr) * k; m->clr += (lr - m->clr) * k; float co = m->clr / (sqrtf(m->cll * m->crr) + 1e-9f); m->corr = co;
      /* два микрофона ноутбука бывают включены в противофазе: сумма погасила бы голос, поэтому берём разность */
      float sg = co < -.25f ? -.5f : .5f, t[256], o[256], fm[256], fs[256];
      int ec = dsp_get(m->par, P_MIC_ECHO) > .5f; atomic_store_explicit(&m->far.want, ec, memory_order_relaxed);
      struct pw_time tm = {0}; if (ec) pw_stream_get_time_n(m->cap, &tm, sizeof tm);
      int64_t tc = tm.now - (tm.rate.denom ? (int64_t)(tm.delay + (int64_t)tm.buffered) * 1000000000LL * tm.rate.num / tm.rate.denom : 0) - (int64_t)n * 1000000000LL / 48000;
      if ((int)n > m->q || (int)n < m->q / 2) m->q = n;
      for (uint32_t p = 0; p < n; p += 256) { int z = SPA_MIN(256u, n - p); for (int i = 0; i < z; i++) t[i] = .5f * l[p + i] + sg * r[p + i]; if (ec) far_get(&m->far, fm, fs, z, (int)(n - p), tc + (int64_t)p * 1000000000LL / 48000); mic_process(m, t, ec ? fm : NULL, ec ? fs : NULL, o, z); for (int i = 0; i < z; i++) m->ring[m->rw++ & (RN - 1)] = o[i]; }
      if (m->rw - m->rr > RN) { m->rr = m->rw - RN / 2; m->over++; }
    }
    pw_stream_queue_buffer(m->cap, b);
  }
}
static void src_process(void *u) {
  Mic *m = u; struct pw_buffer *b = pw_stream_dequeue_buffer(m->src); if (!b) { m->under++; return; }
  struct spa_data *d = &b->buffer->datas[0]; int n = b->requested ? (int)b->requested : m->q ? m->q : 1024; n = SPA_MIN(n, (int)(d->maxsize / 4)); float *o = d->data; int have = (int)(m->rw - m->rr); m->cyc++; m->quant = n;
  if (o) {
    if (!m->primed && have >= n + m->q / 2 && m->q) { m->primed = 1; }
    if (m->primed && have > 2 * (n + m->q) + 2048) { m->rr = m->rw - (n + m->q); m->over++; have = n + m->q; }   /* часы разошлись: догоняем */
    int k = m->primed ? SPA_MIN(have, n) : 0;
    for (int i = 0; i < k; i++) o[i] = m->ring[m->rr++ & (RN - 1)];
    for (int i = k; i < n; i++) o[i] = 0;
    if (m->primed && k < n) { m->under++; m->primed = 0; }
  }
  d->chunk->offset = 0; d->chunk->stride = 4; d->chunk->size = n * 4; pw_stream_queue_buffer(m->src, b);
}
static void cap_state(void *u, enum pw_stream_state o, enum pw_stream_state s, const char *e) { Mic *m = u; m->cs = s; if (s != PW_STREAM_STATE_STREAMING) { m->far.want = 0; m->echo = 1; } }
/* вызывается из потока воспроизведения: только копирует звук */
int  mic_wants(Mic *m) { return atomic_load_explicit(&m->far.want, memory_order_relaxed); }
void mic_far(Mic *m, const float *L, const float *R, int n, int64_t t) { far_put(&m->far, L, R, n, t); }
static void src_state(void *u, enum pw_stream_state o, enum pw_stream_state s, const char *e) { Mic *m = u; m->ss = s; if (s != PW_STREAM_STATE_STREAMING) { m->mi = m->mo = m->vad = 0; m->primed = 0; m->rr = m->rw; } }
static const struct pw_stream_events cap_ev = {PW_VERSION_STREAM_EVENTS, .process = cap_process, .state_changed = cap_state};
static const struct pw_stream_events src_ev = {PW_VERSION_STREAM_EVENTS, .process = src_process, .state_changed = src_state};

void mic_stop(Mic *m) {
  if (!m->loop) return;
  pw_thread_loop_lock(m->loop); if (m->src) pw_stream_destroy(m->src); if (m->cap) pw_stream_destroy(m->cap); m->cap = m->src = NULL; pw_thread_loop_unlock(m->loop);
  pw_thread_loop_stop(m->loop); pw_thread_loop_destroy(m->loop); m->loop = NULL; m->cs = m->ss = PW_STREAM_STATE_UNCONNECTED; m->mi = m->mo = m->vad = 0;
}
int mic_start(Mic *m, const char *target, const char *desc) {
  mic_stop(m); m->loop = pw_thread_loop_new("auralis-mic", NULL); if (!m->loop) return -1;
  char g[64]; snprintf(g, sizeof g, "auralis-mic-%d", (int)getpid());
  /* класс Internal: служебный поток не показывается как «программа записывает звук», пока микрофон никто не слушает */
  struct pw_properties *cp = pw_properties_new(PW_KEY_MEDIA_TYPE, "Audio", PW_KEY_MEDIA_CATEGORY, "Capture", PW_KEY_MEDIA_ROLE, "DSP", PW_KEY_MEDIA_CLASS, "Stream/Input/Audio/Internal", PW_KEY_NODE_NAME, "auralis.mic.input", PW_KEY_NODE_DESCRIPTION, desc, PW_KEY_APP_NAME, "Auralis",
      PW_KEY_APP_ID, "io.github.vanserhii.Auralis", PW_KEY_NODE_LINK_GROUP, g, PW_KEY_NODE_GROUP, g, PW_KEY_NODE_PASSIVE, "in", "state.restore-props", "false", "state.restore-target", "false", NULL);
  struct pw_properties *sp = pw_properties_new(PW_KEY_MEDIA_CLASS, "Audio/Source", PW_KEY_NODE_NAME, "auralis_mic", PW_KEY_NODE_DESCRIPTION, desc, PW_KEY_NODE_VIRTUAL, "true", PW_KEY_NODE_LINK_GROUP, g, PW_KEY_NODE_GROUP, g,
      PW_KEY_APP_ID, "io.github.vanserhii.Auralis", PW_KEY_DEVICE_ICON_NAME, "audio-input-microphone", "priority.session", "50", NULL);
  if (target && *target) pw_properties_set(cp, PW_KEY_TARGET_OBJECT, target);
  pw_thread_loop_lock(m->loop);
  m->cap = pw_stream_new_simple(pw_thread_loop_get_loop(m->loop), "Auralis Mic input", cp, &cap_ev, m); m->src = pw_stream_new_simple(pw_thread_loop_get_loop(m->loop), "Auralis Mic", sp, &src_ev, m);
  int r = -1;
  if (m->cap && m->src) {
    uint8_t buf[1024]; struct spa_pod_builder b = SPA_POD_BUILDER_INIT(buf, sizeof buf); struct spa_audio_info_raw i = SPA_AUDIO_INFO_RAW_INIT(.format = SPA_AUDIO_FORMAT_F32P, .rate = 48000, .channels = 2); i.position[0] = SPA_AUDIO_CHANNEL_FL; i.position[1] = SPA_AUDIO_CHANNEL_FR;
    const struct spa_pod *p = spa_format_audio_raw_build(&b, SPA_PARAM_EnumFormat, &i);
    r = pw_stream_connect(m->cap, PW_DIRECTION_INPUT, PW_ID_ANY, PW_STREAM_FLAG_AUTOCONNECT | PW_STREAM_FLAG_MAP_BUFFERS | PW_STREAM_FLAG_RT_PROCESS, &p, 1);
    i.channels = 1; i.position[0] = SPA_AUDIO_CHANNEL_MONO; b = SPA_POD_BUILDER_INIT(buf, sizeof buf); p = spa_format_audio_raw_build(&b, SPA_PARAM_EnumFormat, &i);
    if (r >= 0) r = pw_stream_connect(m->src, PW_DIRECTION_OUTPUT, PW_ID_ANY, PW_STREAM_FLAG_MAP_BUFFERS | PW_STREAM_FLAG_RT_PROCESS, &p, 1);
  }
  pw_thread_loop_unlock(m->loop); if (r < 0 || pw_thread_loop_start(m->loop) < 0) { mic_stop(m); return -1; } return 0;
}
void mic_info(Mic *m, float *o) { o[0] = m->cyc; o[1] = m->under; o[2] = m->over; o[3] = m->quant; o[4] = m->corr; o[5] = m->far.live; o[6] = m->far.lead; o[7] = m->far.avg; o[8] = m->far.intg; }
/* проверка без звуковой карты: колонки и микрофон со своими часами (ppm) и ошибкой в сообщаемой задержке, как в настоящей системе */
void mic_sim(Mic *m, const float *in, const float *L, const float *R, float *out, int n, int qs, int qm, float ppm, float skew_ms, float jit_us) {
  int o = 0, p = 0; unsigned rnd = 1; float fm[256], fs[256]; static const float nil[8192];
  while (o < n) { double tm = o / 48000.0, tp = p / (48000.0 * (1 + ppm * 1e-6));
    if (tp <= tm + qm / 48000.0 + .001) { rnd = rnd * 1103515245u + 12345; float j = ((rnd >> 16 & 1023) / 512.f - 1) * jit_us * 1e-6f; far_put(&m->far, p + qs <= n ? L + p : nil, p + qs <= n ? R + p : nil, qs, (int64_t)((tp + j + skew_ms * 1e-3 + 1) * 1e9)); p += qs; continue; }
    for (int k = 0; k < qm && o < n; k += 256) { int z = SPA_MIN(SPA_MIN(256, qm - k), n - o); rnd = rnd * 1103515245u + 12345; float j = ((rnd >> 16 & 1023) / 512.f - 1) * jit_us * 1e-6f;
      far_get(&m->far, fm, fs, z, z, (int64_t)((o / 48000.0 + j + 1) * 1e9)); mic_process(m, in + o, fm, fs, out + o, z); o += z; } }
}
int mic_state(Mic *m) { return m->cs < 0 || m->ss < 0 ? -1 : m->ss == PW_STREAM_STATE_STREAMING ? 2 : m->ss >= PW_STREAM_STATE_PAUSED ? 1 : 0; }
void mic_meters(Mic *m, float *o) { o[M_MIC_IN] = m->mi; o[M_MIC_OUT] = m->mo; o[M_MIC_VAD] = m->vad; o[M_MIC_ON] = m->ss == PW_STREAM_STATE_STREAMING; o[M_MIC_ECHO] = m->aec.quiet > 60 ? 0 : -10 * log10f(m->echo + 1e-4f); }
