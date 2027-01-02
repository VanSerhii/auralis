/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
 * Auralis - связь с PipeWire: виртуальное устройство «Auralis» и поток на настоящее устройство вывода. */
#include "auralis.h"
#include "far.h"
#include <pipewire/pipewire.h>
#include <spa/param/audio/format-utils.h>
#include <spa/param/props.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/eventfd.h>

typedef struct Au {
  Dsp *dsp; Mic *mic; struct pw_thread_loop *loop; struct pw_stream *cap, *play; struct spa_hook lcap, lplay;
  int ch; atomic_int cs, ps, frames; _Atomic float vol; atomic_int mute; atomic_uint xr; int efd;
  struct pw_context *ctx; struct pw_core *core; struct pw_registry *reg; struct spa_hook lreg; uint32_t set[64]; int nset;
  /* второе устройство: свой поток со своими часами. Если оно отвечает позже первого, первое ждёт его (line) */
  float seen; struct pw_stream *two; struct spa_hook ltwo; Far *far; atomic_int tws, play2, dreq, dnow; int dlast, trim; float tg, *line[2]; unsigned lw; int dcur;
} Au;
#define LINE 32768
#define DMAX 19200                 /* ждём не дольше 0,4 с */

int  au_param_count(void);
int  au_param_info(int, char *, float *, float *, float *);

/* новая громкость сразу идёт в обработку, а служба получает сигнал и выставляет её на устройстве */
static void apply_volume(Au *a) { dsp_volume(a->dsp, a->mute ? 0 : a->vol); uint64_t one = 1; if (write(a->efd, &one, 8) < 0) {} }

/* когда порция, которую мы отдаём сейчас, выйдет из устройства, нс */
static int64_t when(struct pw_stream *s) { struct pw_time t = {0}; pw_stream_get_time_n(s, &t, sizeof t); return t.now + (t.rate.denom ? (int64_t)(t.delay + (int64_t)t.buffered) * 1000000000LL * t.rate.num / t.rate.denom : 0); }
static void two_process(void *u) {
  Au *a = u; struct pw_buffer *b = pw_stream_dequeue_buffer(a->two); if (!b) return;
  struct spa_data *d = b->buffer->datas; int n = b->requested ? (int)b->requested : 1024; n = SPA_MIN(n, (int)(d[0].maxsize / 4)); float *L = d[0].data, *R = d[1].data, m[256], s[256]; Far *f = a->far;
  if (L && R) {
    int now = atomic_load(&a->dnow); if (now != a->dlast) { a->dlast = now; f->lead = a->trim; f->live = 0; }          /* первое устройство подождало: возвращаемся к точному совпадению */
    int64_t t = when(a->two);
    for (int p = 0; p < n; p += 256) { int z = SPA_MIN(256, n - p); far_get(f, m, s, z, n - p, t + (int64_t)p * 1000000000LL / 48000); if (!f->live) a->tg = 0;
      for (int i = 0; i < z; i++) { a->tg = fminf(1, a->tg + 1 / 960.f); L[p + i] = (m[i] + s[i]) * a->tg; R[p + i] = (m[i] - s[i]) * a->tg; } }
    int miss = (int)(a->trim - f->lead); if (f->live && miss > 32 && now == atomic_load(&a->dreq)) atomic_store(&a->dreq, SPA_MIN(now + miss + 64, DMAX));
  }
  for (int c = 0; c < 2; c++) { d[c].chunk->offset = 0; d[c].chunk->stride = 4; d[c].chunk->size = n * 4; } pw_stream_queue_buffer(a->two, b);
}
static void two_state(void *u, enum pw_stream_state o, enum pw_stream_state s, const char *e) { Au *a = u; a->tws = s; a->play2 = s == PW_STREAM_STATE_STREAMING; }
static void cap_process(void *u) {
  Au *a = u; a->seen = a->mute ? 0 : a->vol;          /* буфер только что получен: запоминаем громкость, с которой он пришёл */
  int r = pw_stream_trigger_process(a->play);
  if (r < 0) { struct pw_buffer *b, *t = NULL; while ((b = pw_stream_dequeue_buffer(a->cap))) { if (t) pw_stream_queue_buffer(a->cap, t); t = b; } if (t) pw_stream_queue_buffer(a->cap, t); }
}
static void play_process(void *u) {
  Au *a = u; struct pw_buffer *in = NULL, *t, *out; struct timespec t0, t1; clock_gettime(CLOCK_MONOTONIC, &t0);
  while ((t = pw_stream_dequeue_buffer(a->cap))) { if (in) pw_stream_queue_buffer(a->cap, in); in = t; }
  out = pw_stream_dequeue_buffer(a->play);
  if (in && out) {
    const float *src[AU_MAXCH] = {0}; uint32_t n = UINT32_MAX; struct spa_buffer *ib = in->buffer, *ob = out->buffer;
    for (uint32_t c = 0; c < ib->n_datas && c < AU_MAXCH; c++) { struct spa_data *d = &ib->datas[c]; if (!d->data) continue;
      uint32_t off = SPA_MIN(d->chunk->offset, d->maxsize), sz = SPA_MIN(d->chunk->size, d->maxsize - off); src[c] = SPA_PTROFF(d->data, off, float); n = SPA_MIN(n, sz / 4); }
    for (uint32_t c = 0; c < ob->n_datas; c++) n = SPA_MIN(n, ob->datas[c].maxsize / 4);
    if (n != UINT32_MAX && ob->n_datas >= 2 && ob->datas[0].data && ob->datas[1].data) dsp_cancel(a->dsp, a->seen), dsp_process(a->dsp, src, ob->datas[0].data, ob->datas[1].data, n); else n = 0;
    int both = atomic_load_explicit(&a->play2, memory_order_relaxed), ear = mic_wants(a->mic);
    if (n && (both || a->dcur || ear)) { int64_t t = when(a->play); float *o[2] = {ob->datas[0].data, ob->datas[1].data};
      if (both || a->dcur) {
        int want = both ? atomic_load(&a->dreq) : 0, d0 = a->dcur; if (both) far_put(a->far, o[0], o[1], n, t + (int64_t)want * 1000000000LL / 48000);
        for (int c = 0; c < 2; c++) for (uint32_t i = 0; i < n; i++) { unsigned w = a->lw + i; a->line[c][w & (LINE - 1)] = o[c][i]; float x = a->line[c][(w - want) & (LINE - 1)];
          if (want != d0) { float k = (float)i / n; x = a->line[c][(w - d0) & (LINE - 1)] * (1 - k) + x * k; } o[c][i] = x; }
        a->lw += n; a->dcur = want; atomic_store(&a->dnow, want); }
      if (ear) mic_far(a->mic, o[0], o[1], n, t); }
    for (uint32_t c = 0; c < ob->n_datas; c++) { ob->datas[c].chunk->offset = 0; ob->datas[c].chunk->stride = 4; ob->datas[c].chunk->size = n * 4; }
    a->frames = n; clock_gettime(CLOCK_MONOTONIC, &t1);
    if (n) dsp_cpu(a->dsp, (float)(((t1.tv_sec - t0.tv_sec) + (t1.tv_nsec - t0.tv_nsec) * 1e-9) * 48000.0 / n));
  } else a->xr++;
  if (in) pw_stream_queue_buffer(a->cap, in);
  if (out) pw_stream_queue_buffer(a->play, out);
}
static void cap_state(void *u, enum pw_stream_state o, enum pw_stream_state s, const char *e) { Au *a = u; a->cs = s; if (s == PW_STREAM_STATE_PAUSED) pw_stream_flush(a->play, false); if (a->two) pw_stream_set_active(a->two, s == PW_STREAM_STATE_STREAMING); }          /* музыки нет - второе устройство тоже спит */
static void play_state(void *u, enum pw_stream_state o, enum pw_stream_state s, const char *e) { Au *a = u; a->ps = s; }
static void cap_control(void *u, uint32_t id, const struct pw_stream_control *c) {
  Au *a = u;
  if (id == SPA_PROP_channelVolumes && c->n_values) { float m = 0; for (uint32_t i = 0; i < c->n_values; i++) m = SPA_MAX(m, c->values[i]); a->vol = m; apply_volume(a); }
  else if (id == SPA_PROP_mute && c->n_values) { a->mute = c->values[0] > .5f; apply_volume(a); }
}
/* Устройство «Auralis» восьмиканальное, и система по умолчанию раскладывает стерео ещё и на центр и тыл: левый звук попадал вправо.
 * Для потоков, подключённых к нам, это выключается: левое остаётся слева. Ушедшим на другое устройство - возвращается. */
static void upmix(Au *a, uint32_t node, bool on) {
  struct pw_proxy *px = pw_registry_bind(a->reg, node, PW_TYPE_INTERFACE_Node, PW_VERSION_NODE, 0); if (!px) return;
  uint8_t buf[256]; struct spa_pod_builder b = SPA_POD_BUILDER_INIT(buf, sizeof buf); struct spa_pod_frame f[2];
  spa_pod_builder_push_object(&b, &f[0], SPA_TYPE_OBJECT_Props, SPA_PARAM_Props); spa_pod_builder_prop(&b, SPA_PROP_params, 0);
  spa_pod_builder_push_struct(&b, &f[1]); spa_pod_builder_string(&b, "channelmix.upmix"); spa_pod_builder_bool(&b, on); spa_pod_builder_pop(&b, &f[1]);
  pw_node_set_param((struct pw_node *)px, SPA_PARAM_Props, 0, spa_pod_builder_pop(&b, &f[0])); pw_proxy_destroy(px);
}
static int find_set(Au *a, uint32_t n) { for (int i = 0; i < a->nset; i++) if (a->set[i] == n) return i; return -1; }
static void reg_global(void *u, uint32_t id, uint32_t perm, const char *type, uint32_t ver, const struct spa_dict *p) {
  Au *a = u; const char *o, *i; if (!p || strcmp(type, PW_TYPE_INTERFACE_Link) || !a->cap) return;
  if (!(o = spa_dict_lookup(p, PW_KEY_LINK_OUTPUT_NODE)) || !(i = spa_dict_lookup(p, PW_KEY_LINK_INPUT_NODE))) return;
  uint32_t src = atoi(o), k = find_set(a, src); bool ours = (uint32_t)atoi(i) == pw_stream_get_node_id(a->cap);
  if (ours && (int)k < 0 && a->nset < 64) { a->set[a->nset++] = src; upmix(a, src, false); }
  else if (!ours && (int)k >= 0) { a->set[k] = a->set[--a->nset]; upmix(a, src, true); }
}
static void reg_remove(void *u, uint32_t id) { Au *a = u; int k = find_set(a, id); if (k >= 0) a->set[k] = a->set[--a->nset]; }
static const struct pw_registry_events reg_ev = {PW_VERSION_REGISTRY_EVENTS, .global = reg_global, .global_remove = reg_remove};

static const struct pw_stream_events cap_ev = {PW_VERSION_STREAM_EVENTS, .process = cap_process, .state_changed = cap_state, .control_info = cap_control};
static const struct pw_stream_events play_ev = {PW_VERSION_STREAM_EVENTS, .process = play_process, .state_changed = play_state};
static const struct pw_stream_events two_ev = {PW_VERSION_STREAM_EVENTS, .process = two_process, .state_changed = two_state};

Au *au_new(void) { Au *a = calloc(1, sizeof *a); a->dsp = dsp_new(48000); a->mic = mic_new(a->dsp); a->vol = 1; a->efd = eventfd(0, EFD_NONBLOCK | EFD_CLOEXEC); a->cs = a->ps = PW_STREAM_STATE_UNCONNECTED; return a; }

void au_stop(Au *a) {
  if (!a->loop) return;
  pw_thread_loop_lock(a->loop);
  if (a->reg) { spa_hook_remove(&a->lreg); pw_proxy_destroy((struct pw_proxy *)a->reg); } if (a->core) pw_core_disconnect(a->core); if (a->ctx) pw_context_destroy(a->ctx);
  a->reg = NULL; a->core = NULL; a->ctx = NULL; a->nset = 0;
  if (a->two) { pw_stream_destroy(a->two); }
  a->two = NULL; a->play2 = 0; a->tws = 0;
  if (a->play) pw_stream_destroy(a->play);
  if (a->cap) pw_stream_destroy(a->cap);
  a->cap = a->play = NULL; pw_thread_loop_unlock(a->loop); pw_thread_loop_stop(a->loop); pw_thread_loop_destroy(a->loop); a->loop = NULL; a->cs = a->ps = PW_STREAM_STATE_UNCONNECTED;
}

static const struct spa_pod *fmt(struct spa_pod_builder *b, int ch) {
  static const uint32_t pos8[8] = {SPA_AUDIO_CHANNEL_FL, SPA_AUDIO_CHANNEL_FR, SPA_AUDIO_CHANNEL_FC, SPA_AUDIO_CHANNEL_LFE, SPA_AUDIO_CHANNEL_RL, SPA_AUDIO_CHANNEL_RR, SPA_AUDIO_CHANNEL_SL, SPA_AUDIO_CHANNEL_SR};
  struct spa_audio_info_raw i = SPA_AUDIO_INFO_RAW_INIT(.format = SPA_AUDIO_FORMAT_F32P, .rate = 48000, .channels = ch); memcpy(i.position, pos8, ch * 4);
  return spa_format_audio_raw_build(b, SPA_PARAM_EnumFormat, &i);
}

int au_start(Au *a, int ch, const char *target, const char *desc) {
  au_stop(a); pw_init(NULL, NULL); a->ch = ch; dsp_channels(a->dsp, ch);
  a->loop = pw_thread_loop_new("auralis", NULL); if (!a->loop) return -1;
  char group[64]; snprintf(group, sizeof group, "auralis-%d", (int)getpid());
  struct pw_properties *cp = pw_properties_new(PW_KEY_MEDIA_CLASS, "Audio/Sink", PW_KEY_NODE_NAME, "auralis", PW_KEY_NODE_DESCRIPTION, desc, PW_KEY_NODE_VIRTUAL, "true",
      PW_KEY_NODE_LINK_GROUP, group, PW_KEY_NODE_GROUP, group, PW_KEY_APP_ID, "io.github.vanserhii.Auralis", PW_KEY_DEVICE_ICON_NAME, "io.github.vanserhii.Auralis", "priority.session", "50", NULL);
  struct pw_properties *pp = pw_properties_new(PW_KEY_MEDIA_TYPE, "Audio", PW_KEY_MEDIA_CATEGORY, "Playback", PW_KEY_MEDIA_ROLE, "DSP", PW_KEY_NODE_NAME, "auralis.output", PW_KEY_NODE_DESCRIPTION, desc, PW_KEY_APP_NAME, "Auralis",
      PW_KEY_APP_ID, "io.github.vanserhii.Auralis", PW_KEY_NODE_LINK_GROUP, group, PW_KEY_NODE_GROUP, group, PW_KEY_NODE_PASSIVE, "out", "state.restore-props", "false", "state.restore-target", "false", "channelmix.upmix", "false", NULL);
  if (target && *target) pw_properties_set(pp, PW_KEY_TARGET_OBJECT, target);
  pw_thread_loop_lock(a->loop);
  a->cap = pw_stream_new_simple(pw_thread_loop_get_loop(a->loop), "Auralis", cp, &cap_ev, a);
  a->play = pw_stream_new_simple(pw_thread_loop_get_loop(a->loop), "Auralis output", pp, &play_ev, a);
  int r = -1;
  if (a->cap && a->play) {
    uint8_t buf[1024]; struct spa_pod_builder b = SPA_POD_BUILDER_INIT(buf, sizeof buf); const struct spa_pod *p = fmt(&b, ch);
    /* ASYNC обязателен: вход ждёт, пока сработает выход (trigger). Без него сервер через раз забирает пустой буфер и звук заикается. */
    r = pw_stream_connect(a->cap, PW_DIRECTION_INPUT, PW_ID_ANY, PW_STREAM_FLAG_MAP_BUFFERS | PW_STREAM_FLAG_RT_PROCESS | PW_STREAM_FLAG_ASYNC, &p, 1);
    b = SPA_POD_BUILDER_INIT(buf, sizeof buf); p = fmt(&b, 2);
    if (r >= 0) r = pw_stream_connect(a->play, PW_DIRECTION_OUTPUT, PW_ID_ANY, PW_STREAM_FLAG_AUTOCONNECT | PW_STREAM_FLAG_MAP_BUFFERS | PW_STREAM_FLAG_RT_PROCESS | PW_STREAM_FLAG_TRIGGER, &p, 1);
  }
  if (r >= 0 && (a->ctx = pw_context_new(pw_thread_loop_get_loop(a->loop), NULL, 0)) && (a->core = pw_context_connect(a->ctx, NULL, 0)) && (a->reg = pw_core_get_registry(a->core, PW_VERSION_REGISTRY, 0)))
    pw_registry_add_listener(a->reg, &a->lreg, &reg_ev, a);
  pw_thread_loop_unlock(a->loop);
  if (r < 0 || pw_thread_loop_start(a->loop) < 0) { au_stop(a); return -1; }
  return 0;
}
/* target пустой - выключить. trim: на сколько миллисекунд второе устройство должно опережать (+) или отставать (-) */
int au_second(Au *a, const char *target, const char *desc, float trim) {
  if (!a->loop) return -1;
  if (!a->far) { a->far = calloc(1, sizeof *a->far); for (int c = 0; c < 2; c++) a->line[c] = calloc(LINE, 4); }
  pw_thread_loop_lock(a->loop); int r = 0;
  if (a->two) { pw_stream_destroy(a->two); }
  a->two = NULL; a->play2 = 0; a->tws = 0;
  if (target && *target) {
    char group[64]; snprintf(group, sizeof group, "auralis-%d", (int)getpid());
    /* та же LINK_GROUP, что у «Auralis», и DONT_RECONNECT: поток никогда не попадёт в наше же устройство, даже если второе отключат */
    struct pw_properties *p = pw_properties_new(PW_KEY_MEDIA_TYPE, "Audio", PW_KEY_MEDIA_CATEGORY, "Playback", PW_KEY_MEDIA_ROLE, "DSP", PW_KEY_NODE_NAME, "auralis.second", PW_KEY_NODE_DESCRIPTION, desc, PW_KEY_APP_NAME, "Auralis",
        PW_KEY_APP_ID, "io.github.vanserhii.Auralis", PW_KEY_NODE_LINK_GROUP, group, PW_KEY_NODE_DONT_RECONNECT, "true", "node.dont-fallback", "true", "state.restore-props", "false", "state.restore-target", "false", "channelmix.upmix", "false", PW_KEY_TARGET_OBJECT, target, NULL);
    a->trim = (int)(trim * 48); atomic_store(&a->dreq, 0); atomic_store(&a->dnow, 0); a->dlast = 0; a->tg = 0; a->far->lead = a->trim; a->far->live = 0; a->far->at = 0; a->far->intg = a->far->avg = 0;
    a->two = pw_stream_new_simple(pw_thread_loop_get_loop(a->loop), "Auralis second", p, &two_ev, a); r = -1;
    if (a->two) { uint8_t buf[1024]; struct spa_pod_builder b = SPA_POD_BUILDER_INIT(buf, sizeof buf); const struct spa_pod *q = fmt(&b, 2);
      r = pw_stream_connect(a->two, PW_DIRECTION_OUTPUT, PW_ID_ANY, PW_STREAM_FLAG_AUTOCONNECT | PW_STREAM_FLAG_MAP_BUFFERS | PW_STREAM_FLAG_RT_PROCESS | (a->cs == PW_STREAM_STATE_STREAMING ? 0 : PW_STREAM_FLAG_INACTIVE), &q, 1); }
  }
  pw_thread_loop_unlock(a->loop); return r;
}
/* состояние, ожидание первого устройства (мс), расхождение часов, запас */
void  au_second_info(Au *a, float *o) { o[0] = a->two ? a->tws < 0 ? -1 : a->play2 ? 2 : 1 : 0; o[1] = a->dnow / 48.f; o[2] = a->far ? a->far->intg : 0; o[3] = a->far ? a->far->lead : 0; }
void  au_tone(Au *a, int ear, float f, float g) { dsp_tone(a->dsp, ear, f, g); }
void  au_free(Au *a) { au_stop(a); free(a->far); free(a->line[0]); free(a->line[1]); mic_free(a->mic); dsp_free(a->dsp); close(a->efd); free(a); }
int   au_fd(Au *a) { return a->efd; }
/* громкость виртуального устройства в процентах, как её показывает система */
float au_volume(Au *a, int *mute) { *mute = a->mute; return cbrtf(a->vol) * 100; }
int   au_state(Au *a) { return a->cs < 0 || a->ps < 0 ? -1 : a->cs == PW_STREAM_STATE_STREAMING ? 2 : a->cs >= PW_STREAM_STATE_PAUSED ? 1 : 0; }
void  au_set(Au *a, int id, float v) { dsp_set(a->dsp, id, v); mic_dirty(a->mic); }
void  au_test(Au *a, int ch) { dsp_test(a->dsp, ch); }
void  au_compare(Au *a, int on) { dsp_compare(a->dsp, on); }
void  au_fade(Au *a, float to, float sec) { dsp_fade(a->dsp, to, sec); }
float au_get(Au *a, int id) { return dsp_get(a->dsp, id); }
void  au_meters(Au *a, float *o) { dsp_meters(a->dsp, o); o[M_ACTIVE] = a->cs == PW_STREAM_STATE_STREAMING; mic_meters(a->mic, o); }
void  au_spectrum(Au *a, float *o, int n) { dsp_spectrum(a->dsp, o, n); }
int   au_set_ir(Au *a, const float *l, const float *r, int n, float rate) { return dsp_set_ir(a->dsp, l, r, n, rate); }
/* для проверок без звуковой карты */
void  au_offline(Au *a, int ch, float vol, const float *const *in, float *L, float *R, int n) { dsp_channels(a->dsp, ch); dsp_volume(a->dsp, vol); dsp_cancel(a->dsp, vol); for (int o = 0; o < n; o += 512) { const float *s[8] = {0}; for (int c = 0; c < ch; c++) s[c] = in[c] + o; dsp_process(a->dsp, s, L + o, R + o, n - o < 512 ? n - o : 512); } }
int   au_mic_start(Au *a, const char *target, const char *desc) { pw_init(NULL, NULL); return mic_start(a->mic, target, desc); }
void  au_mic_stop(Au *a) { mic_stop(a->mic); }
void  au_mic_info(Au *a, float *o) { mic_info(a->mic, o); }
int   au_mic_state(Au *a) { return mic_state(a->mic); }
void  au_mic_offline(Au *a, const float *in, float *out, int n) { for (int o = 0; o < n; o += 256) mic_process(a->mic, in + o, NULL, NULL, out + o, n - o < 256 ? n - o : 256); }
void  au_echo_offline(Au *a, const float *in, const float *L, const float *R, float *out, int n, int qs, int qm, float ppm, float skew, float jit) { mic_sim(a->mic, in, L, R, out, n, qs, qm, ppm, skew, jit); }
int   au_dropouts(Au *a) { return (int)a->xr; }
const char *au_pw_version(void) { return pw_get_library_version(); }
