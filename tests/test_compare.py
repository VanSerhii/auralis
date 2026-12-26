#!/usr/bin/env python3
"""Сравнение «было / стало»: одинаковая громкость, исходный звук без искажений, переход без щелчков; затихание для таймера сна."""
import ctypes as C, os, sys
import numpy as np
L = C.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "engine", "libauralis.so")); FP = C.POINTER(C.c_float); L.au_new.restype = C.c_void_p
for f, a in dict(au_set=[C.c_void_p, C.c_int, C.c_float], au_free=[C.c_void_p], au_compare=[C.c_void_p, C.c_int], au_fade=[C.c_void_p, C.c_float, C.c_float], au_offline=[C.c_void_p, C.c_int, C.c_float, C.POINTER(FP), FP, FP, C.c_int]).items(): getattr(L, f).argtypes = a
nm = C.create_string_buffer(32); a, b, c = C.c_float(), C.c_float(), C.c_float(); ID = {}; SR = 48000; bad = 0
for i in range(L.au_param_count()): L.au_param_info(i, nm, C.byref(a), C.byref(b), C.byref(c)); ID[nm.value.decode()] = i
def ok(n, c, i=""):
    global bad; bad += not c; print(("  ✓ " if c else "  ✗ ") + n, i)
def run(x, p, plan):                    # plan: [(секунд, действие перед куском)]
    h = L.au_new(); [L.au_set(h, ID[k], v) for k, v in p.items()]; out, o = [], 0
    for sec, act in plan:
        if act: act(h)
        n = int(sec * SR); s = [np.ascontiguousarray(v[o:o + n], np.float32) for v in x]; l, r = np.zeros(n, np.float32), np.zeros(n, np.float32); pt = (FP * 8)(*[v.ctypes.data_as(FP) for v in s]); L.au_offline(h, len(x), 1.0, pt, l.ctypes.data_as(FP), r.ctypes.data_as(FP), n); out.append(np.stack([l, r])); o += n
    L.au_free(h); return out
def lufs(x):                            # K-взвешивание через спектр
    f = np.fft.rfftfreq(x.shape[1], 1 / SR); w = 1 / np.sqrt(1 + (38 / np.maximum(f, 1)) ** 4) * np.sqrt((1 + 10 ** .4 * (f / 1500) ** 4) / (1 + (f / 1500) ** 4)); return 10 * np.log10(sum((np.abs(np.fft.rfft(c) * w) ** 2).mean() for c in x) / x.shape[1] + 1e-20)
db = lambda v: 20 * np.log10(v + 1e-12); rng = np.random.default_rng(3); t = np.arange(SR * 20) / SR
pink = np.fft.irfft(np.fft.rfft(rng.standard_normal((2, len(t)))) / np.sqrt(np.maximum(np.fft.rfftfreq(len(t), 1 / SR), 20)), len(t)); pink /= np.abs(pink).max()
beat = pink * (.35 + .65 * np.exp(-((t * 2) % 1) * 5)); on, off = (lambda h: L.au_compare(h, 1)), (lambda h: L.au_compare(h, 0))
for name, p in (("усиление 6 дБ", {"boost": 6}), ("усиление 12 дБ", {"boost": 12}), ("бас, чёткость, усиление", {"boost": 4, "bass.on": 1, "bass.amt": .8, "fid.on": 1}), ("ночной режим", {"night.on": 1}), ("тише исходного", {"preamp": -9}), ("3D", {"sp.mode": 1, "boost": 3})):
    wet, dry, back = run(beat * .5, p, [(8, None), (4, on), (4, off)]); d = lufs(dry[:, SR:]) - lufs(wet[:, SR * 4:]); ok(f"{name}: разница громкости", abs(d) < 1, f"{d:+.2f} дБ, пик {db(np.abs(dry).max()):.1f} дБ"); bad += np.abs(dry).max() > .892
x = np.stack([.2 * np.sin(2 * np.pi * 440 * t)] * 2); hf = lambda x: np.abs(np.diff(x, 4)).max()
w, d, k = run(x, {"boost": 6}, [(4, None), (2, on), (2, off)]); y = np.concatenate([w, d, k], 1)[0]; ok("переход туда и обратно без щелчков", hf(y[SR:]) < 1e-4, f"{hf(y[SR:]):.1e} против {hf(y[SR*2:SR*3]):.1e}")
s = np.abs(np.fft.rfft(d[0, SR:] * np.hanning(SR))); m = s[430:451].max(); s[425:456] = 0; ok("исходный звук чистый", s.max() / m < 1e-3, f"{db(s.max()/m):.0f} дБ")
w, d, k = run(x, {"boost": 6}, [(4, None), (2, on), (2, lambda h: (L.au_set(h, ID["power"], 0), off(h)))]); y = np.concatenate([w, d, k], 1)[0]; ok("выключили во время сравнения: без щелчка, исходный уровень", hf(y[SR:]) < 2e-3 and abs(np.abs(k[0, SR:]).max() - .2) < .001, f"{hf(y[SR:]):.1e}, уровень {np.abs(k[0, SR:]).max():.3f}")
a, f, u = run(x, {}, [(2, None), (6, lambda h: L.au_fade(h, 0, 5)), (2, lambda h: L.au_fade(h, 1, .4))]); e = [np.abs(f[0, int(q * SR):int(q * SR) + 480]).max() / .2 for q in (0, 1.25, 2.5, 3.75, 5.2)]; ok("затихание ровное и до нуля", all(p > q for p, q in zip(e, e[1:])) and e[-1] == 0, [round(v, 2) for v in e]); ok("звук вернулся", abs(np.abs(u[0, SR:]).max() - .2) < .001); y = np.concatenate([a, f, u], 1)[0]; ok("затихание без щелчков", hf(y[SR:]) < 1e-4, f"{hf(y[SR:]):.1e}")
print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
