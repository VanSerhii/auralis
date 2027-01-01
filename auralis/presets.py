# SPDX-License-Identifier: GPL-3.0-only
"""Готовые кривые эквалайзера, сцены, база наушников и разбор файлов с фильтрами и WAV."""
import gzip
import math
import os
import re
import struct

from .engine import F10, F31, PARAMS

HERE = os.path.dirname(os.path.abspath(__file__))

# id: (название, группа, 10 полос 31 Гц … 16 кГц)
EQ = {
    "flat": ("Ровный", "Основные", [0] * 10),
    "music": ("Музыка", "Основные", [3, 3, 2, 0.5, -1, -0.5, 0.5, 1.5, 2.5, 3]),
    "loudness": ("Тонкомпенсация", "Основные", [6, 5, 3, 0.5, -1, -1, 0, 1.5, 4, 5]),
    "smile": ("Улыбка", "Основные", [5, 4, 2, -1, -3, -3, -1, 2, 4, 5]),
    "warm": ("Тёплый", "Основные", [2, 3, 3.5, 2.5, 1, 0, -0.5, -1.5, -2, -2.5]),
    "bright": ("Яркий", "Основные", [-1, -1, -0.5, 0, 0, 1, 2, 3.5, 4.5, 5]),
    "soft": ("Мягкий", "Основные", [1, 1.5, 1, 0.5, 0, -0.5, -2, -3, -2.5, -2]),
    "bass": ("Больше баса", "Основные", [7, 6.5, 5, 2.5, 0.5, 0, 0, 0, 0, 0]),
    "deep": ("Глубокий бас", "Основные", [9, 7, 2, -1, -1, 0, 0, 0.5, 1, 1]),
    "lessbass": ("Меньше баса", "Основные", [-7, -6, -4, -2, -0.5, 0, 0, 0, 0, 0]),
    "treble": ("Больше верха", "Основные", [0, 0, 0, 0, 0, 0.5, 2, 4, 6, 7]),
    "rock": ("Рок", "Жанры", [4.5, 3.5, 2, 0.5, -1.5, -1, 1, 3, 4, 4]),
    "metal": ("Метал", "Жанры", [4, 4, 1.5, -1, -3, -1.5, 1.5, 4, 4.5, 3.5]),
    "pop": ("Поп", "Жанры", [-1, 0.5, 2, 2.5, 2, 1, 1.5, 2, 1.5, 1]),
    "electronic": ("Электроника", "Жанры", [6, 5.5, 2.5, 0, -2, -0.5, 0.5, 2, 4, 5]),
    "house": ("Хаус и техно", "Жанры", [6.5, 6, 3.5, 0, -2, -2, 0, 2.5, 3.5, 3.5]),
    "dnb": ("Драм-н-бэйс", "Жанры", [7, 6, 2, -1.5, -2, 0, 2, 3, 4, 4.5]),
    "hiphop": ("Хип-хоп", "Жанры", [6.5, 6, 3.5, 1.5, -1, -0.5, 1, 0.5, 2, 3]),
    "rnb": ("R&B и соул", "Жанры", [4, 5, 3.5, 1, -1, -0.5, 1, 2, 2.5, 2.5]),
    "jazz": ("Джаз", "Жанры", [3, 2.5, 1.5, 1.5, -1, -1, 0, 1.5, 2.5, 3]),
    "classical": ("Классика", "Жанры", [2.5, 2, 1, 0.5, 0, 0, -0.5, 0.5, 2, 3]),
    "acoustic": ("Акустика", "Жанры", [2, 2.5, 2, 1, 1, 0.5, 1.5, 2.5, 2.5, 2]),
    "piano": ("Фортепиано", "Жанры", [1, 1.5, 0.5, 1, 0.5, 0.5, 2, 2.5, 2.5, 2]),
    "folk": ("Народная музыка", "Жанры", [1, 2, 1.5, 1, 0, 0.5, 2, 2, 1.5, 1]),
    "lofi": ("Lo-Fi", "Жанры", [2, 3.5, 3, 1.5, 0.5, 0, -1.5, -4, -6, -8]),
    "latin": ("Латино", "Жанры", [3.5, 3, 1, 0, -1, -1, -0.5, 1.5, 3.5, 4]),
    "movie": ("Кино", "Назначение", [5, 4, 2, 0, -0.5, 1, 2, 2, 1.5, 2]),
    "game": ("Игры", "Назначение", [3, 2, 0, -1.5, -1, 0.5, 2.5, 4, 3.5, 2.5]),
    "steps": ("Шаги в играх", "Назначение", [-6, -4, -2, 0, 0.5, 1.5, 4, 5.5, 4, 0]),
    "vocal": ("Голос вперёд", "Назначение", [-3, -2, -1, 0.5, 2, 3.5, 4, 3, 1, 0]),
    "podcast": ("Подкасты и лекции", "Назначение", [-8, -5, -1.5, 1, 1.5, 2.5, 3.5, 3, 0.5, -2]),
    "tv": ("Телевизор", "Назначение", [-2, 0, 1, 0, 0.5, 2, 3, 2.5, 1.5, 1]),
    "laptop": ("Динамики ноутбука", "Устройства", [-6, -2, 4, 4.5, 1.5, -0.5, -1, 0.5, 2, 3]),
    "smallspk": ("Маленькая колонка", "Устройства", [-4, 1, 4, 2.5, 0, 0, 0.5, 1.5, 2.5, 2.5]),
    "earbuds": ("Вкладыши", "Устройства", [6, 5, 3, 1, 0, 0, 0.5, -1.5, 0.5, 2]),
    "car": ("Автомобиль", "Устройства", [5, 4, 1, -1.5, -1, 0, 1.5, 2, 2.5, 3.5]),
}
EQ_GROUPS = ["Основные", "Жанры", "Назначение", "Устройства"]

# id: (название, описание, значок, режим объёма, параметры, кривая эквалайзера)
SCENES = {
    "pure": ("Чистый звук", "Без эффектов", "auralis-drop-symbolic", "off", {}, "flat"),
    "music": ("Музыка", "Живой бас и детали", "auralis-note-symbolic", "off", {"bass.on": 1, "bass.amt": .28, "bass.harm": .2, "fid.on": 1, "fid.amt": .35, "xfeed.on": 1, "xfeed.amt": .3}, "music"),
    "movie": ("Кино", "5.1 вокруг вас", "auralis-film-symbolic", "51", {"sp.amt": .65, "sp.room": .35, "bass.on": 1, "bass.amt": .35, "voice.on": 1, "voice.amt": .25, "boost": 2}, "movie"),
    "game": ("Игры", "Слышно, откуда идут", "auralis-pad-symbolic", "71", {"sp.amt": .75, "sp.room": .1, "fid.on": 1, "fid.amt": .5}, "game"),
    "concert": ("Концерт", "Большой зал", "auralis-stage-symbolic", "3d", {"sp.amt": .8, "sp.room": .4, "amb.on": 1, "amb.amt": .28, "amb.size": .6, "bass.on": 1, "bass.amt": .3}, "music"),
    "voice": ("Голос", "Подкасты, уроки, звонки", "auralis-mic-symbolic", "off", {"voice.on": 1, "voice.amt": .6, "level.on": 1, "level.target": -16}, "flat"),
    "night": ("Ночь", "Тихо, но всё слышно", "auralis-moon-symbolic", "off", {"night.on": 1, "night.amt": .7, "voice.on": 1, "voice.amt": .3}, "flat"),
    "laptop": ("Ноутбук", "Объём и громкость для динамиков", "auralis-laptop-symbolic", "3d", {"sp.amt": .55, "sp.room": .1, "bass.on": 1, "bass.amt": .3, "bass.freq": 140, "bass.harm": .8, "boost": 5, "voice.on": 1, "voice.amt": .15}, "laptop"),
}

# параметры, из которых складывается сцена (коррекция наушников относится к устройству, а не к сцене)
SCENE_KEYS = [k for k in PARAMS if not k.startswith(("hp.", "mic.", "loud.", "ear.")) and k not in ("power", "balance", "mono", "sp.mode", "sp.lay", "sp.head", "limiter.ceiling")]


def interp(src_f, src_g, dst_f):
    out = []
    for f in dst_f:
        x = math.log(f)
        if f <= src_f[0]:
            out.append(src_g[0])
        elif f >= src_f[-1]:
            out.append(src_g[-1])
        else:
            for i in range(len(src_f) - 1):
                if src_f[i] <= f <= src_f[i + 1]:
                    t = (x - math.log(src_f[i])) / (math.log(src_f[i + 1]) - math.log(src_f[i]))
                    t = t * t * (3 - 2 * t)
                    out.append(round(src_g[i] + (src_g[i + 1] - src_g[i]) * t, 1))
                    break
    return out


def fit(gains, mode):
    """Кривая из 10 или 31 точки -> нужное число полос."""
    want = F31 if mode else F10
    have = F31 if len(gains) == 31 else F10
    return list(gains) if len(gains) == len(want) else interp(have, gains, want)


# ───────── наушники ─────────
def headphones():
    """Список (название, тип, источник, предусиление, строка фильтров)."""
    for p in (os.path.join(HERE, "..", "data", "headphones.tsv.gz"), "/usr/share/auralis/headphones.tsv.gz"):
        if os.path.exists(p):
            with gzip.open(p, "rt", encoding="utf-8") as f:
                return [tuple(x.split("\t")) for x in f.read().split("\n") if x.count("\t") == 4]
    return []


def parse_filters(s):
    return [[float(v) for v in x.split(",")] for x in s.split(";") if x]


def parse_file(text):
    """Файл ParametricEQ.txt -> (предусиление, фильтры)."""
    pre = re.search(r"Preamp:\s*(-?[\d.]+)", text)
    out = []
    for t, fc, g, q in re.findall(r"ON\s+(PK|PEQ|LSC?|HSC?|LSQ|HSQ)\s+Fc\s+([\d.]+)\s*Hz\s+Gain\s+(-?[\d.]+)\s*dB(?:\s+Q\s+([\d.]+))?", text):
        out.append([{"P": 1, "L": 2, "H": 3}[t[0]], float(fc), float(g), float(q or 0.71)])
    return (float(pre[1]) if pre else 0.0), out[:10]


# ───────── импульсы ─────────
def read_wav(path, limit=48000 * 6):
    """WAV: 16/24/32 бита и float. Возвращает (левый, правый, частота)."""
    if os.path.getsize(path) > 64 << 20:
        raise ValueError("Файл слишком большой для импульса")
    data = open(path, "rb").read()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise ValueError("Это не WAV-файл")
    pos, fmt, raw = 12, None, None
    while pos + 8 <= len(data):
        cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        if cid == b"fmt ":
            fmt = struct.unpack("<HHIIHH", body[:16])
            if fmt[0] == 0xFFFE and len(body) >= 26:
                fmt = (struct.unpack("<H", body[24:26])[0],) + fmt[1:]
        elif cid == b"data":
            raw = body
        pos += 8 + size + (size & 1)
    if not fmt or raw is None or not fmt[1]:
        raise ValueError("WAV-файл повреждён")
    tag, ch, rate, _, _, bits = fmt
    step = bits // 8
    if (tag, bits) not in ((1, 16), (1, 24), (1, 32), (3, 32)):
        raise ValueError("Поддерживаются WAV 16, 24, 32 бита и float")
    n = min(len(raw) // (step * ch), limit)
    raw = raw[:n * step * ch]
    if tag == 3:
        v = struct.unpack(f"<{n * ch}f", raw)
    elif bits == 16:
        v = [x / 32768 for x in struct.unpack(f"<{n * ch}h", raw)]
    elif bits == 32:
        v = [x / 2147483648 for x in struct.unpack(f"<{n * ch}i", raw)]
    else:
        v = [int.from_bytes(raw[i:i + 3], "little", signed=True) / 8388608 for i in range(0, len(raw), 3)]
    left = list(v[0::ch])
    return left, (list(v[1::ch]) if ch > 1 else left), rate
