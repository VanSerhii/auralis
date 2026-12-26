#!/usr/bin/env python3
"""Замеры звукового движка без звуковой карты: точность эквалайзера, ограничитель, обход, объём, скорость."""
import ctypes as C, os, sys, time
import numpy as np
L = C.CDLL(os.path.join(os.path.dirname(__file__), "..", "engine", "libauralis.so"))
FP = C.POINTER(C.c_float); L.au_new.restype = C.c_void_p
for f, a in dict(au_set=[C.c_void_p, C.c_int, C.c_float], au_free=[C.c_void_p], au_meters=[C.c_void_p, FP], au_set_ir=[C.c_void_p, FP, FP, C.c_int, C.c_float],
                 au_offline=[C.c_void_p, C.c_int, C.c_float, C.POINTER(FP), FP, FP, C.c_int]).items(): getattr(L, f).argtypes = a
nm = C.create_string_buffer(32); a, b, c = C.c_float(), C.c_float(), C.c_float(); ID = {}
for i in range(L.au_param_count()): L.au_param_info(i, nm, C.byref(a), C.byref(b), C.byref(c)); ID[nm.value.decode()] = i
SR = 48000; bad = 0
def run(x, p=None, vol=1.0, ir=None):
    h = L.au_new(); x = [np.ascontiguousarray(v, np.float32) for v in x]; n = len(x[0]); l = np.zeros(n, np.float32); r = np.zeros(n, np.float32)
    for k, v in (p or {}).items(): L.au_set(h, ID[k], v)
    if ir is not None: q = ir.astype(np.float32).ctypes.data_as(FP); L.au_set_ir(h, q, q, len(ir), SR)
    pt = (FP * 8)(*[v.ctypes.data_as(FP) for v in x]); L.au_offline(h, len(x), vol, pt, l.ctypes.data_as(FP), r.ctypes.data_as(FP), n)
    m = (C.c_float * 32)(); L.au_meters(h, m); L.au_free(h); return l, r, list(m)
def ok(name, cond, info=""):
    global bad; bad += not cond; print(("  ✓ " if cond else "  ✗ ") + name, info)
db = lambda v: 20 * np.log10(np.abs(v) + 1e-12); rms = lambda v: np.sqrt(np.mean(np.square(v, dtype=np.float64)))
t = np.arange(SR * 3) / SR; sine = lambda f, a=0.1: a * np.sin(2 * np.pi * f * t); rng = np.random.default_rng(1)
noise = rng.standard_normal((8, SR * 3)) * 0.05
def imp(p, chs=2, src=0, both=True):
    x = np.zeros((chs, SR * 3)); x[src, SR * 2] = .05
    if both: x[1, SR * 2] = .05
    l, r, _ = run(x, p); return np.fft.rfft(l[SR * 2:] / .05), np.fft.rfft(r[SR * 2:] / .05), np.fft.rfftfreq(SR, 1 / SR)

print("Обход"); l, r, _ = run(noise[:2], {"power": 0}); ok("выключено = исходный сигнал", np.abs(l[192:] - noise[0][:-192])[SR:].max() < 1e-6)
l, r, _ = run(noise[:2]); ok("включено без эффектов = исходный сигнал", np.abs(l[192:] - noise[0][:-192])[SR:].max() < 1e-5, f"ошибка {np.abs(l[192:]-noise[0][:-192])[SR:].max():.1e}")
l, r, _ = run(noise[:2] * .3, vol=.3); ok("громкость системы компенсируется", np.abs(l[192:] - noise[0][:-192])[SR:].max() < 1e-5)
print("Эквалайзер")
for mode, F in ((0, [31.25, 62.5, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]), (1, [20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000, 20000])):
    g = np.round(8 * np.sin(np.arange(len(F)) * .9), 1); p = {"eq.mode": mode, "eq.auto": 0, **{f"eq.b{i}": v for i, v in enumerate(g)}}
    H, _, f = imp(p); got = np.interp(F, f, db(H)); e = np.abs(got - g).max(); ok(f"{len(F)} полос: ползунок = звук", e < .3, f"наибольшая ошибка {e:.2f} дБ")
print("Наушники"); H, _, f = imp({"hp.on": 1, "hp.0.t": 1, "hp.0.f": 1000, "hp.0.g": 6, "hp.0.q": 1, "hp.1.t": 2, "hp.1.f": 105, "hp.1.g": -4, "hp.1.q": .7}); ok("фильтры точны", abs(db(H[1000]) - 6) < .15 and abs(db(H[25]) + 4) < .25, f"{db(H[1000]):.2f} / {db(H[25]):.2f} дБ")
print("Усиление и ограничитель")
for nme, x in (("шум", noise[:2] * 4), ("тон 11 кГц", [sine(11025, .9)] * 2), ("бас 40 Гц", [sine(40, .9)] * 2)):
    l, r, m = run(x, {"boost": 12}); ok(f"+12 дБ, {nme}: пик не выше −1 дБ", db(max(np.abs(l).max(), np.abs(r).max())) <= -.99, f"{db(np.abs(l).max()):.2f} дБ")
l, _, _ = run([sine(1000, .05)] * 2, {"boost": 12}); ok("тихий звук громче ровно на 12 дБ", abs(db(rms(l[SR:]) / rms(sine(1000, .05))) - 12) < .1)
x = [sine(1000, .5)] * 2; l, _, _ = run(x, {"boost": 12}); S = np.abs(np.fft.rfft(l[SR:SR * 2] * np.hanning(SR))); full = np.sqrt((S[990:1011] ** 2).sum()); S[:20] = S[990:1011] = 0; thd = 100 * np.sqrt((S ** 2).sum()) / full; ok("искажения при полном усилении", thd < 1, f"{thd:.4f} %")
print("Объём")
for name, p, ch in (("3D", {"sp.mode": 1, "sp.amt": .7}, 2), ("5.1", {"sp.mode": 2}, 6), ("7.1", {"sp.mode": 2}, 8)):
    H, HR, f = imp({**p, "sp.room": 0}, ch); s = db(H[40:16000]); mid = db(H[1000]); ok(f"{name}: тембр центра", np.ptp(np.convolve(s, np.ones(400) / 400, "valid")) < 9, f"1 кГц {mid:.1f} дБ, разброс {np.ptp(np.convolve(s, np.ones(400)/400,'valid')):.1f} дБ")
A = {}
for i, n in enumerate(["FL", "FR", "FC", "LFE", "RL", "RR"]):
    x = np.zeros((6, SR * 3)); x[i] = noise[i]; l, r, _ = run(x, {"sp.mode": 2, "sp.room": 0}); A[n] = db(rms(l[SR:]) / rms(noise[i])), db(rms(r[SR:]) / rms(noise[i]))
print("   уровни левое/правое ухо:", {k: (round(v[0], 1), round(v[1], 1)) for k, v in A.items()})
ok("левые каналы слышны слева, правые справа", A["FL"][0] > A["FL"][1] + 1 and A["RR"][1] > A["RR"][0] + 1 and abs(A["FC"][0] - A["FC"][1]) < .2)
x = np.zeros((6, SR * 3)); x[0, SR * 2] = 1 / 8; l, r, _ = run(x, {"sp.mode": 2, "sp.room": 0}); up = lambda v: np.fft.irfft(np.fft.rfft(v[SR * 2:SR * 2 + 256]), 256 * 16)
d = (np.argmax(np.abs(up(r))) - np.argmax(np.abs(up(l)))) / 16 / SR * 1e6; ok("задержка между ушами для 30°", 180 < d < 420, f"{d:.0f} мкс (у человека ≈ 260)")
print("Эффекты: включаются без сбоев и не выходят за предел")
fx = {"bass": {"bass.amt": 1, "bass.harm": 1}, "fid": {"fid.amt": 1}, "amb": {"amb.amt": 1, "amb.size": 1}, "night": {"night.amt": 1}, "voice": {"voice.amt": 1}, "wide": {"wide.amt": 1}, "xfeed": {"xfeed.amt": 1}, "warm": {"warm.amt": 1}, "level": {}, "pitch": {"pitch.semi": 4}}
allp = {}
for k, v in fx.items():
    p = {k + ".on": 1, **v}; allp.update(p); l, r, m = run([sine(60, .15) + noise[0], sine(60, .15) + noise[1]], p); ok(k, np.isfinite(l).all() and np.abs(l).max() <= .892 and rms(l) > .005, f"{db(rms(l[SR:])/rms(sine(60,.15)+noise[0])):+.1f} дБ")
q, ld = [run([sine(1000, a)] * 2, {"night.on": 1, "night.amt": 1})[0][SR * 2:] for a in (.005, .5)]; ok("ночной режим сжимает разницу 40 дБ", db(rms(ld) / rms(q)) < 24, f"до {db(rms(ld)/rms(q)):.0f} дБ")
a1, a2 = [rms(run([sine(1000, a)] * 2, {"level.on": 1})[0][-SR // 4:]) for a in (.03, .2)]; ok("выравнивание сближает уровни", abs(db(a1 / a2)) < 13, f"16.5 → {abs(db(a1/a2)):.1f} дБ за 3 с")
l, _, _ = run([sine(1000)] * 2, {"pitch.on": 1, "pitch.semi": 12}); ok("высота тона +12 = октава", abs(np.argmax(np.abs(np.fft.rfft(l[SR:SR * 2]))) - 2000) < 25, f"{np.argmax(np.abs(np.fft.rfft(l[SR:SR*2])))} Гц")
ir = np.zeros(20000); ir[[0, 300, 5000, 19000]] = [.6, .5, .5, .374]; ir /= np.sqrt((ir ** 2).sum()); l, _, _ = run(noise[:2] * .2, {"conv.on": 1}, ir=ir); ref = np.convolve(noise[0] * .2, ir)[:SR * 3]; e = np.abs(l[192 + 256:] - ref[:-448])[SR:].max(); ok("свёртка совпадает с эталоном", e < 1e-4, f"ошибка {e:.1e}")
print("Скорость"); x = noise; t0 = time.perf_counter(); run(x, {**allp, "sp.mode": 2, "eq.mode": 1, **{f"eq.b{i}": 3 for i in range(31)}}); dt = time.perf_counter() - t0; ok("всё включено, 7.1, 31 полоса", dt < .6, f"{dt/3*100:.1f} % одного ядра"); t0 = time.perf_counter(); run(x[:2], {"sp.mode": 1, "eq.b1": 3, "bass.on": 1}); print(f"   обычный набор: {(time.perf_counter()-t0)/3*100:.1f} %")
print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
