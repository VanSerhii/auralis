#!/usr/bin/env python3
"""Подавление эха на модели комнаты: колонки играют, микрофон их слышит, человек говорит. Часы и задержки - как в настоящей системе."""
import ctypes as C, os, subprocess as sp, sys, time
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")); from auralis.engine import lib, PARAMS
FP = C.POINTER(C.c_float); lib.au_echo_offline.argtypes = [C.c_void_p, FP, FP, FP, FP, C.c_int, C.c_int, C.c_int, C.c_float, C.c_float, C.c_float]; SR = 48000; bad = 0; rng = np.random.default_rng(5)
def ok(n, c, i=""):
    global bad; bad += not c; print(("  ✓ " if c else "  ✗ ") + n, i, flush=True)
db = lambda v: 20 * np.log10(v + 1e-9); rms = lambda v: np.sqrt(np.mean(np.square(v)))
def say(voice, text, pitch=50):
    sp.run(["espeak-ng", "-v", voice, "-p", str(pitch), "-s", "150", "-w", "/tmp/e.wav", text], check=True); x = np.frombuffer(sp.run(["sox", "/tmp/e.wav", "-r", str(SR), "-c", "1", "-t", "f32", "-"], capture_output=True).stdout, np.float32).astype(float); return x * .1 / rms(x[np.abs(x) > .01])
def fit(x, n): return np.tile(x, n // len(x) + 1)[:n]
farv = say("en+f3", "Good morning everyone, thank you for joining this meeting today. Let us look at the schedule for the next week and decide who does what. I think we should start with the first item on the list.", 60)
near = say("en+m3", "Yes, I agree with that plan. We can finish the first part on Friday, and then I will send you the report.", 35)
def room(seed, t60=.35, d=.004):        # короткая комната ноутбука: прямой звук и затухающие отражения
    r = np.random.default_rng(seed); n = int(t60 * SR); h = r.standard_normal(n) * np.exp(-6.9 * np.arange(n) / n) * .011; h[:int(d * SR)] = 0; h[int(d * SR)] = .6; h[int((d + .0011) * SR)] = -.25; return h
conv = lambda x, h: np.convolve(x, h)[:len(x)] if len(x) < 2000 else np.fft.irfft(np.fft.rfft(x, 2 * len(x)) * np.fft.rfft(h, 2 * len(x)), 2 * len(x))[:len(x)]
def echo(L, R, gain=.5, dist=0, ppm=0, skew=0, seed=1, base=.02):   # что слышит микрофон; skew - настоящая задержка больше сообщённой, мс
    q = [np.tanh(v * dist * 3) / (dist * 3) if dist else v for v in (L, R)]; e = conv(q[0], room(seed)) + conv(q[1], room(seed + 1)); n = np.arange(len(e)); pos = (n - skew * 48) * (1 + ppm * 1e-6); return np.interp(pos, n, e, left=0) * gain
def run(mic, L, R, qs=1024, qm=1024, ppm=0, skew=0, jit=30, **p):
    h = lib.au_new(); [lib.au_set(h, PARAMS["mic." + k][0], v) for k, v in {**dict(nr=0, clar=0, soft=0, level=0), **p}.items()]; a = [np.ascontiguousarray(v, np.float32) for v in (mic, L, R)]; o = np.zeros(len(mic), np.float32)
    lib.au_echo_offline(h, *[v.ctypes.data_as(FP) for v in a], o.ctypes.data_as(FP), len(mic), qs, qm, ppm, 0, jit); lib.au_free(h); return o.astype(float)
D = 480 * 3 + 192; N = SR * 20; F = fit(farv, N); act = np.convolve(np.abs(F), np.ones(4800) / 4800, "same") > .02
def erle(m, y, a, b): s = slice(a * SR, b * SR - D); k = act[s]; return db(rms(m[s][k]) / rms(y[D:][s][k]))
q = "-q" in sys.argv; T = lambda n, m, L, R, lim, a=8, b=20, **k: (lambda y: ok(n, erle(m, y, a, b) > lim, f"эхо тише на {erle(m, y, a, b):.0f} дБ, за первые 1-3 с на {erle(m, y, 1, 3):.0f} дБ"))(run(m, L, R, **k))
noise = rng.standard_normal(N) * 2e-4
E = echo(F, F) + noise; T("голос собеседника из колонок", E, F, F, 30); T("динамики искажают звук", echo(F, F, dist=1.2) + noise, F, F, 20)
T("громкие колонки, эхо сильнее голоса", echo(F, F, gain=2) + noise, F, F, 30); W = np.stack([F, np.roll(F, 240) * .7]); T("стерео", echo(*W) + noise, *W, 25)
T("маленькие порции звука (256)", E, F, F, 28, qs=256, qm=256); T("большие порции (2048 и 1024)", E, F, F, 28, qs=2048, qm=1024)
T("задержка на 60 мс больше, чем сообщает система", echo(F, F, skew=60) + noise, F, F, 28); T("на 150 мс больше (Bluetooth-колонка)", echo(F, F, skew=150) + noise, F, F, 25)
T("часы расходятся на 60 миллионных", echo(F, F, ppm=60) + noise, F, F, 15, ppm=60); T("часы шумят на 200 мкс", E, F, F, 20, jit=200)
nn = np.zeros(N); v = near[:SR * 6]; nn[SR * 10:SR * 10 + len(v)] = v; S = slice(SR * 10, SR * 10 + len(v)); av = np.convolve(np.abs(nn), np.ones(2400) / 2400, "same") > .02
clean = run(nn + noise, np.zeros(N), np.zeros(N)); both = run(E + nn, F, F); g = av[S]
def sim(a, b): X, Y = [np.abs(np.lib.stride_tricks.sliding_window_view(v, 1024)[::512] @ np.exp(-2j * np.pi * np.outer(np.arange(1024), np.arange(6, 90)) / 1024)) for v in (a, b)]; X, Y = np.log(X + 1e-3).ravel(), np.log(Y + 1e-3).ravel(); return np.corrcoef(X, Y)[0, 1]
c, b, r = clean[D:][S], both[D:][S], (E + nn)[S]; ok("говорят оба: голос человека на месте", abs(db(rms(b[g]) / rms(c[g]))) < 3 and sim(b, c) > .8, f"громкость {db(rms(b[g]) / rms(c[g])):+.1f} дБ, похожесть на чистый голос {sim(b, c):.2f}, без подавления было {sim(r, c):.2f}")
ok("после разговора эхо не вернулось", erle(E + nn, both, 17, 20) > 25, f"{erle(E + nn, both, 17, 20):.0f} дБ")
z = np.zeros(N); a, b = run(nn + noise, z, z), run(nn + noise, z, z, echo=0); ok("колонки молчат: голос не меняется", np.abs(a - b).max() < 1e-6)
a, b = run(nn + noise, F, F), run(nn + noise, z, z); ok("наушники: звук играет, но в микрофон не попадает", abs(db(rms(a[D:][S]) / rms(b[D:][S]))) < .5 and sim(a[D:][S], b[D:][S]) > .97, f"громкость {db(rms(a[D:][S])/rms(b[D:][S])):+.2f} дБ, похожесть {sim(a[D:][S], b[D:][S]):.3f}")
m = np.concatenate([E[:SR * 10], echo(F, F, seed=9, gain=.8)[SR * 10:] + noise[SR * 10:]]); y = run(m, F, F); ok("ноутбук передвинули: подстроился", erle(m, y, 13, 20) > 18, f"{erle(m, y, 13, 20):.0f} дБ")
def order():                            # система поменяла порядок потоков: звук колонок приходит позже, комната та же
    h = lib.au_new(); [lib.au_set(h, PARAMS["mic." + k][0], 0) for k in ("nr", "clar", "soft", "level")]; out = []; H = SR * 10
    for s, (qs, qm) in ((slice(0, H), (256, 256)), (slice(H, N), (256, 2048))):
        a = [np.ascontiguousarray(v[s], np.float32) for v in (E, F, F)]; o = np.zeros(H, np.float32); lib.au_echo_offline(h, *[v.ctypes.data_as(FP) for v in a], o.ctypes.data_as(FP), H, qs, qm, 0, 0, 30); out.append(o)
    lib.au_free(h); return np.concatenate(out).astype(float)
y = order(); ok("порядок потоков поменялся: эхо не возвращается", erle(E, y, 11, 13) > 25, f"до {erle(E, y, 7, 10):.0f} дБ, сразу после {erle(E, y, 10, 11):.0f}, через секунду {erle(E, y, 11, 13):.0f}")
y = run(E, F, F, nr=.85, clar=.4, soft=.4, level=1); ok("обычные настройки: собеседник себя не слышит", erle(E, y, 6, 20) > 22, f"на {erle(E, y, 6, 20):.0f} дБ"); full = run(E + nn, F, F, nr=.85, clar=.4, soft=.4, level=1); cl = run(nn + noise, z, z, nr=.85, clar=.4, soft=.4, level=1); print("    голос при обычных настройках:", f"{db(rms(full[D:][S][g]) / rms(cl[D:][S][g])):+.1f} дБ, похожесть {sim(full[D:][S], cl[D:][S]):.2f}")
t0 = time.time(); run(E, F, F); t1 = time.time() - t0; t0 = time.time(); run(E, F, F, echo=0); t2 = time.time() - t0; ok("нагрузка", (t1 - t2) / 20 < .06, f"{(t1 - t2) * 5:.1f} % ядра")
if "-w" in sys.argv:
    for n, x in (("e_in", E + nn), ("e_out", both), ("e_full", full)): sp.run(["sox", "-t", "f32", "-r", "48000", "-c", "1", "-", f"/tmp/{n}.wav"], input=np.float32(x).tobytes())
print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
