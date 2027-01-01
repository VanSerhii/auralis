#!/usr/bin/env python3
"""Проверка перевода: все русские строки интерфейса должны быть в auralis/lang_en.py."""
import ast, os, re, sys
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "auralis"); need = set()
SKIP = re.compile(r"наушн\||колонк\|")
for f in ("app.py", "pages.py", "draw.py", "presets.py", "service.py", "hotkeys.py", "palettes.py", "base.py", "mini.py", "client.py", "tune.py"):
    t = ast.parse(open(os.path.join(root, f), encoding="utf-8").read()); docs, logs = set(), set()
    for n in ast.walk(t):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Module)) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant): docs.add(id(n.body[0].value))
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "log": logs |= {id(x) for x in ast.walk(n)}
        if isinstance(n, ast.JoinedStr): logs |= {id(x) for x in n.values}
    for n in ast.walk(t):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.search("[а-яёА-ЯЁ]", n.value) and id(n) not in docs | logs: need.add(n.value)
need -= {"Русский", "наушн"}; need = {n for n in need if "|" not in n}
sys.path.insert(0, os.path.join(root, "..")); from auralis.lang_en import EN
miss = sorted(need - set(EN)); extra = sorted(set(EN) - need)
from auralis import i18n
keys, bad = list(EN), []; ph = lambda x: sorted(re.findall(r"{(\w+)}", x))
for c in i18n.NAMES:
    if c in ("ru", "en"): continue
    n = 0
    for x in open(os.path.join(root, "lang", c + ".txt"), encoding="utf-8").read().rstrip("\n").split("\n"):
        if x.startswith("##"):
            if int(x[2:]) != n: bad.append(f"{c}: сдвиг строк у метки {x} (на самом деле {n})"); break
        else: n += 1
    if n != len(keys): bad.append(f"{c}: строк {n}, а нужно {len(keys)}")
    t = i18n.load(c)
    bad += [f"{c}: {k!r} → {t[k]!r}" for k in keys if ph(k) != ph(t[k]) or not t[k].strip() or (k[-1] in ".…:" and t[k][-1] not in ".…:") or (c != "uk" and re.search("[а-яё]", t[k]))]
bad += ["en: " + k for k in keys if ph(k) != ph(EN[k])]
for m in miss: print("нет перевода:", repr(m))
for b in bad: print("ошибка:", b)
print(f"строк: {len(need)}, языков: {len(i18n.NAMES)}, без перевода: {len(miss)}, ошибок: {len(bad)}"); sys.exit(bool(miss or bad))
