#!/usr/bin/env python3
"""Замеры обработки микрофона на синтетической речи с шумом."""
import ctypes as C, os, subprocess as sp, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")); from auralis.engine import lib, PARAMS
FP = C.POINTER(C.c_float); lib.au_mic_offline.argtypes = [C.c_void_p, FP, FP, C.c_int]; SR = 48000; bad = 0
def run(x, **p):
    h = lib.au_new(); [lib.au_set(h, PARAMS["mic." + k][0], v) for k, v in p.items()]; x = np.ascontiguousarray(x, np.float32); y = np.zeros_like(x); lib.au_mic_offline(h, x.ctypes.data_as(FP), y.ctypes.data_as(FP), len(x)); lib.au_free(h); return y.astype(float)
def ok(n, c, i=""):
    global bad; bad += not c; print(("  ✓ " if c else "  ✗ ") + n, i)
db = lambda v: 20 * np.log10(v + 1e-9); rms = lambda v: np.sqrt(np.mean(v ** 2))
w = "/tmp/speech.wav"; text = "Hello, this is a test of the microphone. The quick brown fox jumps over the lazy dog. How are you today my friend?"
sp.run(["espeak-ng", "-s", "150", "-w", w, text], check=True); raw = sp.run(["sox", w, "-r", str(SR), "-c", "1", "-t", "f32", "-", "pad", "4", "2"], capture_output=True).stdout
s = np.frombuffer(raw, np.float32).astype(float); s *= .08 / rms(s[np.abs(s) > .01]); rng = np.random.default_rng(1); n = rng.standard_normal(len(s)); n = np.convolve(n, np.ones(6) / 6, "same"); n *= .012 / rms(n); t = np.arange(len(s)) / SR; n += .006 * np.sin(2 * np.pi * 50 * t) + .004 * np.sin(2 * np.pi * 150 * t)
off = dict(nr=0, gate=0, clar=0, soft=0, level=0); D = 480 * 3 + 192; act = np.convolve(np.abs(s), np.ones(4800) / 4800, "same") > .02; q = slice(int(SR * 2.5), int(SR * 3.8))
y = run(s, **off); ref = s[:-D]; e = rms(y[D:] - ref) / rms(ref); H = np.abs(np.fft.rfft(y[D:])), np.abs(np.fft.rfft(ref)); f = np.fft.rfftfreq(len(ref), 1 / SR); band = (f > 300) & (f < 6000)
ok("без обработки голос не меняется", abs(db(np.sqrt((H[0][band] ** 2).sum() / (H[1][band] ** 2).sum()))) < .3, f"{db(np.sqrt((H[0][band]**2).sum()/(H[1][band]**2).sum())):+.2f} дБ")
b = run(s + n, **off); c = run(s + n, **{**off, "nr": 1}); d = run(s + n)
ok("шумоподавление убирает фон", db(rms(b[q]) / rms(c[q])) > 15, f"на {db(rms(b[q])/rms(c[q])):.0f} дБ"); ok("голос при этом остаётся", abs(db(rms(c[D:][act[:-D]]) / rms(y[D:][act[:-D]]))) < 2.5, f"{db(rms(c[D:][act[:-D]])/rms(y[D:][act[:-D]])):+.1f} дБ")
snr = lambda v: db(rms(v[D:][act[:-D]]) / rms(v[q])); ok("обычные настройки: голос над шумом", snr(d) > snr(b) + 20, f"было {snr(b):.0f} дБ, стало {snr(d):.0f} дБ")
lo, hi = [rms(run((s + n * .3) * k)[-4 * SR:-int(2.3 * SR)]) for k in (.25, 2)]; ok("тихий и громкий голос выравниваются", abs(db(hi / lo)) < 8, f"разница 18 → {abs(db(hi/lo)):.0f} дБ"); ok("нет перегруза", np.abs(run(s * 8, gain=24)).max() <= .801)
import time; x = np.zeros(SR * 10); t0 = time.time(); run(x + rng.standard_normal(len(x)) * .01); ok("скорость", time.time() - t0 < 1, f"{(time.time()-t0)*10:.1f} % ядра"); print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
