#!/usr/bin/env python3
"""Рисует все значки программы (нужен пакет shapely). Символьные значки - только заливка, чтобы GTK и GNOME красили их сами."""
import math, os
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union as U
from shapely import affinity as A
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "icons"); os.makedirs(OUT, exist_ok=True)
W = 1.5
def L(*p, w=W): return LineString(p).buffer(w / 2, quad_segs=8)
def arc(cx, cy, r, a0, a1, w=W, ry=None): return L(*[(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / 28)), cy + (ry or r) * math.sin(math.radians(a0 + (a1 - a0) * i / 28))) for i in range(29)], w=w)
def C(x, y, r): return Point(x, y).buffer(r, quad_segs=16)
def ring(x, y, r, w=W): return C(x, y, r + w / 2) - C(x, y, r - w / 2)
def rr(x0, y0, x1, y1, r): return box(x0 + r, y0 + r, x1 - r, y1 - r).buffer(r, quad_segs=8)
def frame(x0, y0, x1, y1, r, w=W): return rr(x0, y0, x1, y1, r) - rr(x0 + w, y0 + w, x1 - w, y1 - w, max(.1, r - w))
def curve(f, x0, x1, w=W): return L(*[(x0 + (x1 - x0) * i / 50, f(x0 + (x1 - x0) * i / 50)) for i in range(51)], w=w)
def poly(*p): return Polygon(p)
star = lambda x, y, r, r2=.28, n=4: Polygon([(x + (r if i % 2 == 0 else r * r2) * math.sin(math.pi * i / n), y - (r if i % 2 == 0 else r * r2) * math.cos(math.pi * i / n)) for i in range(2 * n)])
I = {
 "auralis": U([L((2, 6.7), (2, 9.3)), L((5, 4.5), (5, 11.5)), L((8, 2), (8, 14)), L((11, 4.5), (11, 11.5)), L((14, 6.7), (14, 9.3))]),
 "studio": U([arc(8, 9, 6.2, 150, 390), L((8, 9), (11, 5.6)), C(8, 9, 1.4)]),
 "space": U([C(8, 8, 2.2), arc(8, 8, 6.4, -55, 55), arc(8, 8, 6.4, 125, 235), arc(8, 8, 4.2, -40, 40), arc(8, 8, 4.2, 140, 220)]),
 "eq": U([L((3, 2), (3, 14)), L((8, 2), (8, 14)), L((13, 2), (13, 14)), C(3, 10, 2), C(8, 5, 2), C(13, 8.5, 2)]),
 "effects": U([star(6.3, 9, 5.4), star(12.6, 4, 3.1), C(12.8, 12.6, 1)]),
 "headphones": U([arc(8, 8.6, 6, 180, 360), rr(1.2, 8.2, 4.7, 14, 1.4), rr(11.3, 8.2, 14.8, 14, 1.4)]),
 "mixer": U([L((2, 4), (14, 4)), L((2, 8), (14, 8)), L((2, 12), (14, 12)), C(11, 4, 2), C(5, 8, 2), C(9, 12, 2)]),
 "settings": U([ring(8, 8, 3.2, 1.6)] + [A.rotate(rr(7, .9, 9, 4, .7), 45 * i, origin=(8, 8)) for i in range(8)]),
 "help": U([ring(8, 8, 6.3), arc(8, 6.2, 1.9, 180, 380), L((9.7, 7), (8, 8.4), (8, 9.3)), C(8, 11.6, 1)]),
 "power": U([arc(8, 8.6, 5.6, -55, 235, 1.7), L((8, 1.5), (8, 7.4), w=1.7)]),
 "drop": frame(0, 0, .1, .1, .01) if 0 else (U([C(8, 9.6, 4.9), poly((8, 1), (12.6, 8), (3.4, 8))]) - C(8, 9.6, 3.2).intersection(box(8, 9.6, 12, 14))),
 "note": U([L((6, 12), (6, 3), (13, 1.8), (13, 10.6)), C(4.4, 12, 2.2), C(11.4, 10.8, 2.2), poly((6, 3), (13, 1.8), (13, 4.6), (6, 5.8))]),
 "film": U([frame(1.2, 2.6, 14.8, 13.4, 2)] + [poly((6.4, 5.4), (6.4, 10.6), (10.8, 8))]),
 "pad": U([frame(1, 4.2, 15, 12.4, 4), L((3.8, 8.3), (7, 8.3), w=1.3), L((5.4, 6.7), (5.4, 9.9), w=1.3), C(10.4, 9.2, 1), C(12.2, 7.3, 1)]),
 "stage": U([arc(8, 14, 6.6, 180, 360), arc(8, 14, 3.4, 180, 360), L((1, 14.2), (15, 14.2)), L((8, 1.5), (8, 4.6)), L((2.6, 3.4), (4, 6)), L((13.4, 3.4), (12, 6))]),
 "mic": U([rr(5.5, 1, 10.5, 9.4, 2.5), arc(8, 7, 5, 0, 180), L((8, 12), (8, 14.6)), L((5.4, 14.6), (10.6, 14.6))]),
 "moon": C(7.4, 8.4, 6.2) - C(10.6, 5.6, 5.4),
 "laptop": U([frame(2.4, 2.8, 13.6, 11, 1.6), L((1.2, 13), (14.8, 13))]),
 "star": star(8, 8.4, 7.2, .45, 5).buffer(.3),
 "speaker": U([poly((1.6, 5.6), (4.6, 5.6), (8.6, 2), (8.6, 14), (4.6, 10.4), (1.6, 10.4)).buffer(.3), arc(8.6, 8, 3, -45, 45), arc(8.6, 8, 5.8, -45, 45)]),
 "mute": U([poly((1.6, 5.6), (4.6, 5.6), (8.6, 2), (8.6, 14), (4.6, 10.4), (1.6, 10.4)).buffer(.3), L((11, 6), (15, 10)), L((15, 6), (11, 10))]),
 "bass": U([ring(8, 8, 6.4), C(8, 8, 2.6), arc(8, 8, 4.4, 200, 340, 1)]),
 "boost": U([L((3, 14), (3, 11)), L((6.4, 14), (6.4, 8.6)), L((9.8, 14), (9.8, 5.6)), L((13.2, 14), (13.2, 2))]),
 "bolt": poly((9.6, .8), (3, 9.2), (7.2, 9.2), (6, 15.2), (13, 6.4), (8.6, 6.4)),
 "compare": U([L((8, 1.4), (8, 14.6)), poly((6, 4), (6, 12), (1.4, 12)), Polygon([(10, 4), (10, 12), (14.6, 12)]) - Polygon([(11.3, 8.4), (11.3, 10.7), (12.4, 10.7)])]),
 "check": L((2.6, 8.6), (6.4, 12.4), (13.6, 4), w=2),
 "bluetooth": L((4, 4.8), (11.4, 11), (8, 14), (8, 2), (11.4, 5), (4, 11.2), w=1.4),
 "screen": U([frame(1.2, 2.4, 14.8, 11.4, 1.6), L((5, 14), (11, 14))]),
}
def d(g):
    o = []
    for p in (g.geoms if hasattr(g, "geoms") else [g]):
        for r in [p.exterior, *p.interiors]: o.append("M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in list(r.simplify(.012).coords)[:-1]) + "Z")
    return "".join(o)
for k, g in I.items():
    n = "auralis" if k == "auralis" else "auralis-" + k
    open(f"{OUT}/{n}-symbolic.svg", "w").write(f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16"><path fill="#2e3436" fill-rule="evenodd" d="{d(g)}"/></svg>\n')
bars = [(28, 60, 72), (43, 44, 84), (58, 27, 92), (73, 44, 84), (88, 60, 72)]
open(os.path.join(OUT, "..", "io.github.vanserhii.Auralis.svg"), "w").write('''<svg xmlns="http://www.w3.org/2000/svg" width="128" height="128" viewBox="0 0 128 128">
<defs><linearGradient id="b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#123a4a"/><stop offset="1" stop-color="#07131d"/></linearGradient>
<linearGradient id="g" gradientUnits="userSpaceOnUse" x1="0" y1="24" x2="0" y2="100"><stop offset="0" stop-color="#d9ff7a"/><stop offset=".45" stop-color="#2ee6a6"/><stop offset="1" stop-color="#1c9bff"/></linearGradient>
<radialGradient id="h" cx=".5" cy=".55" r=".55"><stop offset="0" stop-color="#2ee6a6" stop-opacity=".42"/><stop offset="1" stop-color="#2ee6a6" stop-opacity="0"/></radialGradient></defs>
<rect x="8" y="10" width="112" height="112" rx="27" fill="#03080d" opacity=".35"/><rect x="8" y="6" width="112" height="112" rx="27" fill="url(#b)"/><rect x="8" y="6" width="112" height="112" rx="27" fill="url(#h)"/>
<rect x="9" y="7" width="110" height="110" rx="26" fill="none" stroke="#fff" stroke-opacity=".14" stroke-width="2"/>
<g fill="none" stroke="url(#g)" stroke-linecap="round" stroke-width="5"><path d="M23 78a46 46 0 0 1 0-32" opacity=".55"/><path d="M105 78a46 46 0 0 0 0-32" opacity=".55"/></g>
<g fill="url(#g)">''' + "".join(f'<rect x="{x - 0:.0f}" y="{y}" width="11" height="{(62 - y) * 2 + 0}" rx="5.5"/>' for x, y in ((29.5, 50), (44, 39), (58.5, 27), (73, 39), (87.5, 50))) + "</g></svg>\n")
print(len(I) + 1, "значков")
