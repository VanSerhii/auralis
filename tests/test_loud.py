#!/usr/bin/env python3
"""«Тихо, но полно», поправка по слуху и тон проверки слуха: замеры движка без звуковой карты."""
import os, sys
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_dsp.py")).read(); exec(src[:src.index('print("Обход")')].replace("__file__", repr(os.path.abspath(__file__))))
L.au_tone.argtypes = [C.c_void_p, C.c_int, C.c_float, C.c_float]
def lev(f, p, vol=1.0, ch=0, a=.02): x = sine(f, a) * vol; y = run([x, x], p, vol)[ch]; return db(rms(y[SR:]) * 2 ** .5 / a)
F = (40, 100, 1000, 12000); on = {"loud.on": 1, "loud.amt": 1}
rel = lambda v, p=on: [round(lev(f, p, v) - lev(1000, p, v), 1) for f in F]
ok("громкость 100 %: ничего не меняется", max(map(abs, rel(1))) < .2, rel(1)); q = [rel(c ** 3) for c in (.7, .5, .3)]
ok("чем тише, тем больше баса", q[0][0] < q[1][0] < q[2][0] and 4 < q[1][0] < 9, f"70 %: {q[0]}, 50 %: {q[1]}, 30 %: {q[2]} дБ"); ok("верх прибавляется немного", 1 < q[1][3] < 4 and q[2][3] <= 4.5)
ok("выключено - звук прежний", max(map(abs, rel(.1, {}))) < .2); x = np.stack([noise[0], noise[1]]) * 6
r = [(lambda o: (db(rms(np.stack(o[:2])[:, SR:])), o[2][4]))(run(x * .125, p, .125)) for p in ({}, on)]; ok("громкая музыка: защита почти не работает", r[1][1] > -3, f"защита {r[1][1]:.1f} дБ, средняя громкость {r[1][0] - r[0][0]:+.1f} дБ")
e = {"ear.on": 1, "ear.amt": 1, "ear.r4": 8}; d = [lev(4000, e, ch=c) - lev(4000, {}, ch=c) for c in (0, 1)]; ok("поправка достаётся только своему уху", abs((d[1] - d[0]) - 8) < .4, f"левое {d[0]:+.1f}, правое {d[1]:+.1f} дБ"); d = [lev(f, e, ch=1) - lev(f, e, ch=0) for f in (250, 1000)]; ok("соседние частоты почти не тронуты", max(map(abs, d)) < .8, [round(v, 2) for v in d])
h = L.au_new(); n = SR; z = [np.ascontiguousarray(noise[i][:n], np.float32) for i in (0, 1)]; pt = (FP * 8)(*[v.ctypes.data_as(FP) for v in z]); o = [np.zeros(n, np.float32) for _ in z]
go = lambda: (L.au_offline(h, 2, 1, pt, o[0].ctypes.data_as(FP), o[1].ctypes.data_as(FP), n), [v.copy() for v in o])[1]
go(); L.au_tone(h, 1, 2000, .001); a = go(); s = slice(n // 2, n); k = np.abs(np.fft.rfft(a[1][s] * np.hanning(n // 2))); ok("тон звучит в одном ухе, музыка молчит", db(rms(a[0][s])) < -100 and abs(db(rms(a[1][s]) * 2 ** .5) + 60) < .2, f"левое {db(rms(a[0][s])):.0f}, правое {db(rms(a[1][s]) * 2 ** .5):.1f} дБ, частота {k.argmax() * 2} Гц")
L.au_tone(h, -1, 0, 0); go(); b = go(); ok("после проверки музыка вернулась", abs(db(rms(b[0]) / rms(z[0]))) < .5); L.au_free(h)
print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
