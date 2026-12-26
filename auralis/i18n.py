# SPDX-License-Identifier: GPL-3.0-only
"""Язык интерфейса. Исходные строки - русские, английский - lang_en.py.
Остальные лежат в lang/<код>.txt: строка в строку в том же порядке, что и в lang_en.py (строки «##20» - только метки для проверки)."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NAMES = {"ru": "Русский", "uk": "Українська", "en": "English", "de": "Deutsch", "es": "Español", "fr": "Français", "it": "Italiano", "pl": "Polski", "pt": "Português", "tr": "Türkçe"}
LANG = "ru"
_T = {}


def system_lang():
    v = next((os.environ[k] for k in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(k)), "")
    pref = [] if v.split(".")[0] in ("C", "POSIX") else os.environ.get("LANGUAGE", "").split(":")
    for c in [p[:2] for p in pref if p] + [v[:2]]:
        if c in NAMES:
            return c
        if c in ("be", "kk"):
            return "ru"
    return "en"


def load(code):
    if code == "ru":
        return {}
    from .lang_en import EN
    if code == "en":
        return EN
    with open(os.path.join(HERE, "lang", code + ".txt"), encoding="utf-8") as f:
        lines = [x for x in f.read().rstrip("\n").split("\n") if not x.startswith("##")]
    return dict(zip(EN, lines)) if len(lines) == len(EN) else EN


def set_lang(code):
    global LANG, _T
    LANG = code if code in NAMES else system_lang()
    _T = load(LANG)


def tr(s, **kw):
    s = _T.get(s, s)
    return s.format(**kw) if kw else s
