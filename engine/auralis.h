/* SPDX-License-Identifier: GPL-3.0-only
 * Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
 * Auralis - звуковой движок: общие объявления. */
#pragma once
#include <stdatomic.h>
#include <stdint.h>

#define AU_MAXCH 8
#define AU_BLOCK 32          /* параметры сглаживаются шагами по 32 отсчёта */
#define AU_BANDS 31
#define AU_HPF 10
#define AU_RING 16384

typedef struct { const char *name; float min, max, def; } AuParam;

/* Список параметров - единственный источник правды: Python читает его через au_param_*(). */
#define AU_PARAMS(X) \
  X(POWER,"power",0,1,1) X(PREAMP,"preamp",-20,20,0) X(BOOST,"boost",0,12,0) X(BALANCE,"balance",-1,1,0) X(MONO,"mono",0,1,0) \
  X(EQ_ON,"eq.on",0,1,1) X(EQ_MODE,"eq.mode",0,1,0) X(EQ_AUTO,"eq.auto",0,1,1) \
  X(HP_ON,"hp.on",0,1,0) X(HP_PRE,"hp.pre",-30,10,0) X(HP_AMT,"hp.amt",0,1,1) \
  X(SP_MODE,"sp.mode",0,2,0) X(SP_LAY,"sp.lay",0,1,0) X(SP_AMT,"sp.amt",0,1,0.6f) X(SP_ROOM,"sp.room",0,1,0.25f) X(SP_HEAD,"sp.head",0.070f,0.110f,0.0875f) \
  X(SP_FAZ,"sp.f.az",10,80,30) X(SP_FD,"sp.f.dist",0.5f,3,1) X(SP_SAZ,"sp.s.az",85,170,110) X(SP_SD,"sp.s.dist",0.5f,3,1) \
  X(SP_CD,"sp.c.dist",0.5f,3,1) X(SP_LFE,"sp.lfe",0,2,1) X(SP_OUT,"sp.out",0,1,0) \
  X(BASS_ON,"bass.on",0,1,0) X(BASS_AMT,"bass.amt",0,1,0.5f) X(BASS_FREQ,"bass.freq",40,160,90) X(BASS_HARM,"bass.harm",0,1,0.3f) \
  X(FID_ON,"fid.on",0,1,0) X(FID_AMT,"fid.amt",0,1,0.4f) \
  X(AMB_ON,"amb.on",0,1,0) X(AMB_AMT,"amb.amt",0,1,0.3f) X(AMB_SIZE,"amb.size",0,1,0.5f) \
  X(NIGHT_ON,"night.on",0,1,0) X(NIGHT_AMT,"night.amt",0,1,0.5f) \
  X(VOICE_ON,"voice.on",0,1,0) X(VOICE_AMT,"voice.amt",0,1,0.5f) \
  X(WIDE_ON,"wide.on",0,1,0) X(WIDE_AMT,"wide.amt",-1,1,0.4f) \
  X(XF_ON,"xfeed.on",0,1,0) X(XF_AMT,"xfeed.amt",0,1,0.5f) \
  X(WARM_ON,"warm.on",0,1,0) X(WARM_AMT,"warm.amt",0,1,0.35f) \
  X(LEV_ON,"level.on",0,1,0) X(LEV_TGT,"level.target",-30,-8,-16) \
  X(PITCH_ON,"pitch.on",0,1,0) X(PITCH_ST,"pitch.semi",-12,12,0) \
  X(CONV_ON,"conv.on",0,1,0) X(CONV_MIX,"conv.mix",0,1,1) \
  X(LOUD_ON,"loud.on",0,1,0) X(LOUD_AMT,"loud.amt",0,1,0.7f) X(EAR_ON,"ear.on",0,1,0) X(EAR_AMT,"ear.amt",0,1,0.7f) \
  X(EAR_L0,"ear.l0",0,12,0) X(EAR_L1,"ear.l1",0,12,0) X(EAR_L2,"ear.l2",0,12,0) X(EAR_L3,"ear.l3",0,12,0) X(EAR_L4,"ear.l4",0,12,0) X(EAR_L5,"ear.l5",0,12,0) \
  X(EAR_R0,"ear.r0",0,12,0) X(EAR_R1,"ear.r1",0,12,0) X(EAR_R2,"ear.r2",0,12,0) X(EAR_R3,"ear.r3",0,12,0) X(EAR_R4,"ear.r4",0,12,0) X(EAR_R5,"ear.r5",0,12,0) \
  X(CEIL,"limiter.ceiling",-6,-0.1f,-1) \
  X(MIC_NR,"mic.nr",0,1,0.85f) X(MIC_CLAR,"mic.clar",0,1,0.4f) X(MIC_SOFT,"mic.soft",0,1,0.4f) X(MIC_LEV,"mic.level",0,1,1) X(MIC_GAIN,"mic.gain",-12,24,0) X(MIC_ECHO,"mic.echo",0,1,1)

enum {
#define X(id,n,a,b,c) P_##id,
  AU_PARAMS(X)
#undef X
  P_FIXED,
  P_EQ0 = P_FIXED,                       /* eq.b0 .. eq.b30 */
  P_HP0 = P_EQ0 + AU_BANDS,              /* hp.<n>.t/f/g/q */
  P_COUNT = P_HP0 + AU_HPF * 4
};

enum { M_IN_L, M_IN_R, M_OUT_L, M_OUT_R, M_LIMIT, M_LEVEL, M_LUFS, M_NIGHT, M_CPU, M_ACTIVE, M_CH0, M_COUNT = M_CH0 + AU_MAXCH, M_MIC_IN = M_COUNT, M_MIC_OUT, M_MIC_VAD, M_MIC_ON, M_MIC_ECHO, M_ALL };

typedef struct Dsp Dsp;
Dsp  *dsp_new(float rate);
void  dsp_free(Dsp *);
void  dsp_channels(Dsp *, int ch);
void  dsp_set(Dsp *, int id, float v);
float dsp_get(Dsp *, int id);
void  dsp_test(Dsp *, int ch);           /* проверить одну колонку; -1 - прекратить */
void  dsp_compare(Dsp *, int on);        /* звучит исходный звук, подведённый к громкости обработанного */
void  dsp_fade(Dsp *, float to, float seconds);
void  dsp_tone(Dsp *, int ear, float freq, float gain);   /* проверка слуха: тон в одно ухо (0 или 1), музыка молчит; ear < 0 - конец */
void  dsp_volume(Dsp *, float v);        /* громкость, уже применённая к входу системой */
void  dsp_cancel(Dsp *, float v);        /* какая громкость применена именно к этому буферу */
void  dsp_process(Dsp *, const float *const *in, float *L, float *R, int n);
void  dsp_meters(Dsp *, float *out);
void  dsp_cpu(Dsp *, float load);
void  dsp_spectrum(Dsp *, float *out, int bands);
int   dsp_set_ir(Dsp *, const float *l, const float *r, int n, float rate);

typedef struct Mic Mic;
Mic  *mic_new(Dsp *params);
void  mic_free(Mic *);
void  mic_dirty(Mic *);
void  mic_process(Mic *, const float *in, const float *far_mid, const float *far_side, float *out, int n);
int   mic_wants(Mic *);                                   /* нужен ли микрофону звук колонок */
void  mic_far(Mic *, const float *L, const float *R, int n, int64_t t);   /* t - когда он выйдет из колонок, нс */
void  mic_sim(Mic *, const float *in, const float *L, const float *R, float *out, int n, int qs, int qm, float ppm, float skew_ms, float jit_us);
int   mic_start(Mic *, const char *target, const char *desc);
void  mic_stop(Mic *);
int   mic_state(Mic *);
void  mic_info(Mic *, float *out);
void  mic_meters(Mic *, float *out);
