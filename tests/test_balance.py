#!/usr/bin/env python3
"""Стороны равны: во всех режимах и сценах, в наушниках и на колонках, по громкости и по времени прихода."""
import ctypes as C, os, sys
import numpy as np
sys.path.insert(0, os.environ.get("ROOT") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from auralis import presets as P
from auralis.engine import Engine, lib
FP = C.POINTER(C.c_float); lib.au_offline.argtypes = [C.c_void_p, C.c_int, C.c_float, C.POINTER(FP), FP, FP, C.c_int]
SP, bad, n, W = {"off": (0, 0), "3d": (1, 0), "51": (2, 0), "71": (2, 1)}, 0, 48000 * 3, 48000
def run(par, sig):
    e = Engine(); [e.set(k, v) for k, v in par.items()]; sig = np.ascontiguousarray(sig, np.float32); a = (FP * 8)(*[c.ctypes.data_as(FP) for c in sig]); L, R = np.zeros(n, np.float32), np.zeros(n, np.float32)
    lib.au_offline(e.h, 8, 1.0, a, L.ctypes.data_as(FP), R.ctypes.data_as(FP), n); return L.astype(float), R.astype(float)
db = lambda a, b: 10 * np.log10(((a ** 2).sum() + 1e-15) / ((b ** 2).sum() + 1e-15))
g = np.random.default_rng(1); X = np.fft.rfft(g.normal(0, 1, (3, n))); X /= np.sqrt(np.maximum(1, np.arange(X.shape[1]))); c, a, b = (y / y.std() * .08 for y in np.fft.irfft(X))
def check(name, par):
    global bad; s = np.zeros((8, n)); s[0], s[1] = .7 * (c + a), .7 * (c + b); m = s.copy(); m[[0, 1]] = m[[1, 0]]
    L, R = run(par, s); L2, R2 = run(par, m); lvl = db(L[W:], R2[W:])                     # зеркальная запись: левый обязан быть равен бывшему правому
    q = np.zeros((8, n)); q[0, W] = q[1, W] = .3; l, r = run(par, q); early = [db(l[W:W + k], r[W:W + k]) for k in (1200, 2400, 4800, 12000)]    # щелчок в оба канала: кто раньше
    t = np.arange(n - W) / 48; w = lambda v: (t * v[W:] ** 2).sum() / (v[W:] ** 2).sum(); dt = w(l) - w(r); good = abs(lvl) < .15 and max(map(abs, early)) < .6 and abs(dt) < .35; bad += not good
    print(f"  {'✓' if good else '✗'} {name:20} громкость {lvl:+.2f} дБ, первые 25/50/100/250 мс " + " ".join(f"{x:+.2f}" for x in early) + f" дБ, время {dt:+.2f} мс")
for out, dev in enumerate(("наушники", "колонки")):
    for k, (m, l) in SP.items(): check(f"{dev} {k}", {"sp.mode": m, "sp.lay": l, "sp.out": out}); check(f"{dev} {k} макс", {"sp.mode": m, "sp.lay": l, "sp.out": out, "sp.amt": 1, "sp.room": 1})
    for k, v in P.SCENES.items(): check(f"{dev} {k}", {"sp.mode": SP[v[3]][0], "sp.lay": SP[v[3]][1], "sp.out": out, **v[4]})
print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
