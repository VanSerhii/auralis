#!/usr/bin/env python3
"""Собирает data/headphones.tsv.gz из копии базы измерений (авторы и лицензия - packaging/copyright).
Запуск: build_headphones.py <папка базы> [источник ...]   Если модель измеряли несколько раз, берётся источник, названный раньше."""
import gzip, os, re, sys
RANK = sys.argv[2:]
root = os.path.join(sys.argv[1], "results"); best = {}
for d, _, fs in os.walk(root):
    for f in fs:
        if not f.endswith("ParametricEQ.txt"): continue
        rel = os.path.relpath(d, root).split(os.sep); src, form = rel[0], rel[1]; name = rel[-1]
        form = "in" if "in-ear" in form else "bud" if "earbud" in form else "over"
        txt = open(os.path.join(d, f), encoding="utf-8", errors="ignore").read()
        pre = re.search(r"Preamp:\s*(-?[\d.]+)", txt); fl = []
        for t, fc, g, q in re.findall(r"ON (PK|LSC?|HSC?|LSQ|HSQ) Fc ([\d.]+) Hz Gain (-?[\d.]+) dB Q ([\d.]+)", txt):
            fl.append(f"{dict(P=1, L=2, H=3)[t[0]]},{float(fc):g},{float(g):g},{float(q):g}")
        if not pre or not fl: continue
        r = RANK.index(src) if src in RANK else 50
        if name.lower() not in best or r < best[name.lower()][0]: best[name.lower()] = (r, "\t".join([name, form, src, pre[1], ";".join(fl[:10])]))
out = os.path.join(os.path.dirname(__file__), "..", "data", "headphones.tsv.gz")
with gzip.GzipFile(out, "wb", 9, mtime=0) as z: z.write("\n".join(best[k][1] for k in sorted(best)).encode())
print(len(best), "моделей", os.path.getsize(out) // 1024, "КБ")
