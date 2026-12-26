# SPDX-License-Identifier: GPL-3.0-only
"""Палитры: готовые, своя и по цвету системы. Служба считает цвета один раз, окно и виджет берут готовые."""
import colorsys
import re

PALETTES = {                                     # три цвета градиента: низ, середина, верх
    "aurora": ("Сияние", "#1c9bff", "#2ee6a6", "#d9ff7a"),
    "sunset": ("Закат", "#ff4f8b", "#ff7a59", "#ffd166"),
    "ice": ("Лёд", "#3d6bff", "#4cc9ff", "#dff6ff"),
    "ruby": ("Рубин", "#b3123f", "#ff3d5a", "#ffb199"),
    "mono": ("Графит", "#7d8896", "#b9c2cc", "#ffffff"),
}
EXTRA = {"system": "Цвет системы", "custom": "Своя"}
ACCENTS = {"blue": "#3584e4", "teal": "#2190a4", "green": "#3a944a", "yellow": "#c88800", "orange": "#ed5b00", "red": "#e62d42", "pink": "#d56199", "purple": "#9141ac", "slate": "#6f8396"}


def valid(cols):
    return isinstance(cols, list) and len(cols) == 3 and all(isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in cols)


def rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def hexa(c):
    return "#" + "".join(f"{round(max(0, min(1, v)) * 255):02x}" for v in c)


def lum(c):
    return .3 * c[0] + .59 * c[1] + .11 * c[2]


def lift(h):
    """Слишком тёмный цвет пропал бы на тёмном фоне - осветляем до видимого."""
    c = rgb(h)
    need = .2 - lum(c)
    return hexa([v + (1 - v) * need / (1 - lum(c)) for v in c]) if need > 0 else h.lower()


def derive(h):
    """Весь градиент из одного цвета: низ глубже, верх светлее, оттенок чуть уходит в стороны."""
    hue, li, s = colorsys.rgb_to_hls(*rgb(h))
    li = max(.42, min(.62, li))
    mk = lambda dh, l2: hexa(colorsys.hls_to_rgb((hue + dh) % 1, l2, s))                    # noqa: E731
    return [mk(.055, li * .9), mk(0, min(.68, li * 1.12)), mk(-.075, min(.86, li + .3))]


def resolve(name, own, accent):
    if name == "system":
        cols = derive(ACCENTS.get(accent, ACCENTS["blue"]))
    elif name == "custom" and valid(own):
        cols = own
    else:
        cols = list(PALETTES.get(name, PALETTES["aurora"])[1:])
    return [lift(c) for c in cols]
