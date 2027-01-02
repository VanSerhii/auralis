# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
"""Фоновая служба Auralis: держит движок, настройки, устройства и приложения. Окно и виджет общаются с ней по D-Bus."""
import array
import json
import math
import os
import re
import signal
import subprocess
import sys
import time
from collections import deque

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib, GLibUnix  # noqa: E402

from . import APP_ID, BUS, IFACE, MIC, NAME, PATH, SINK, VERSION  # noqa: E402
from . import palettes  # noqa: E402
from . import presets as P  # noqa: E402
from .engine import PARAMS, Engine, pw_version  # noqa: E402
from .i18n import set_lang, tr  # noqa: E402
from .pulse import Pulse  # noqa: E402

XML = f"""<node><interface name="{IFACE}">
<method name="GetState"><arg type="s" direction="out"/></method>
<method name="GetFrame"><arg type="u" direction="in"/><arg type="ay" direction="out"/><arg type="ad" direction="out"/></method>
<method name="Set"><arg type="a{{sd}}" direction="in"/></method>
<method name="Call"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
<method name="Action"><arg type="s" direction="in"/></method>
<signal name="Changed"><arg type="s"/></signal>
</interface></node>"""

CONF = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "auralis")
OPTS = {"enabled": True, "output": "", "autoswitch": True, "autostart": True, "lang": "auto", "palette": "aurora", "theme": "dark", "visual": "wave", "effects": True, "panel_visual": "same", "panel_effects": True,
        "spout": "auto", "welcome": False, "panel_spectrum": True, "direct": [], "visual_fps": 60, "appscenes": {}, "mic_on": False, "mic_input": "",
        "colors": ["#1c9bff", "#2ee6a6", "#d9ff7a"], "mini": False, "mini_top": True, "saver": True,
        "second_on": False, "second": "", "second_vol": 100, "second_delay": 0, "duck": False, "duck_to": 35, "bt_battery": True, "bt_warn": True, "visual_fade": True}
# режим: (sp.mode, sp.lay, каналов в проверке колонок). Само устройство всегда восьмиканальное: если пересоздавать его при смене
# режима, WirePlumber ставит музыку на паузу.
SPACES = {"off": (0, 0, 2), "3d": (1, 0, 2), "51": (2, 0, 6), "71": (2, 1, 8)}
CHANNELS = 8
TESTS = {"off": (0, 1), "3d": (0, 1, 5, 4), "51": (0, 2, 1, 5, 4, 3), "71": (0, 2, 1, 7, 5, 4, 6, 3)}      # какие колонки есть в режиме и порядок обхода
TEST_MS = 1350
PLAYER = "org.mpris.MediaPlayer2"
LOG = deque(maxlen=200)


def log(*a):
    LOG.append(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a))
    print(LOG[-1], file=sys.stderr, flush=True)


ENV = {**os.environ, "LC_ALL": "C.UTF-8"}


def pactl(*args, cb=None):
    """Запуск pactl. С cb - не блокирует; результат (строка или None) приходит в cb."""
    if cb is None:
        try:
            r = subprocess.run(["pactl", *args], env=ENV, capture_output=True, text=True, timeout=4)
            if r.returncode:
                log("pactl", " ".join(args), "→", r.stderr.strip()[:120])
            return r.stdout if r.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired) as e:
            log("pactl:", e)
            return None
    la = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
    la.setenv("LC_ALL", "C.UTF-8", True)

    def done(p, res):
        try:
            _ok, out, _err = p.communicate_utf8_finish(res)
            cb(out if p.get_successful() else None)
        except GLib.Error as e:
            log("pactl:", e.message)
            cb(None)
    try:
        la.spawnv(["pactl", *args]).communicate_utf8_async(None, None, done)
    except GLib.Error as e:
        log("pactl:", e.message)
        GLib.idle_add(cb, None)
    return None


def parse(text):
    """Разбор «pactl list ...». JSON-режим pactl портит кириллицу в названиях, поэтому читаем обычный текст."""
    out, cur, sect = [], None, ""
    for ln in text.split("\n"):
        m = re.match(r"\w[\w ]* #(\d+)$", ln)
        if m:
            cur, sect = {"index": int(m[1]), "properties": {}, "ports": {}, "vol": 0.0}, ""
            out.append(cur)
        elif cur is None:
            continue
        elif m := re.match(r"\t(\w[\w ]*):\s?(.*)$", ln):
            k, v = m[1], m[2]
            sect = k
            if k == "Volume":
                cur["vol"] = max((int(x) for x in re.findall(r"(\d+) */ *\d+%", v)), default=0) / 655.36
            else:
                cur[k] = v
        elif sect == "Properties" and (m := re.match(r'\t\t([\w.\-]+) = "(.*)"$', ln)):
            cur["properties"][m[1]] = m[2]
        elif sect == "Ports" and (m := re.match(r"\t\t(\S+): (.*?) \(type: ([^,)]*)", ln)):
            cur["ports"][m[1]] = (m[2], m[3])
    return out


def boot():
    """Часы, которые идут и во сне компьютера, и не зависят от перевода времени."""
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class Service:
    def __init__(self, conn):
        self.conn = conn
        self.eng = Engine()
        self.par = {k: v[3] for k, v in PARAMS.items()}
        self.opt = dict(OPTS) | {"appscenes": {}, "direct": []}
        self.user_eq, self.user_scenes, self.bind, self.hpmap = {}, {}, {}, {}
        self.eqid, self.scene, self.space, self.ir = "flat", "pure", "off", ""
        self.sinks, self.apps, self.out, self.devkey = [], [], "", ""
        self.known, self.hist, self.moves = None, [], {}
        self.claim, self.fights, self.quiet, self.t_start = True, deque(maxlen=6), 0, 0
        self.vol, self.mute, self.hwset, self.hwt = 0, False, None, 0
        self.pulse, self.run, self.sent, self.run_t = Pulse(), {}, {}, 0      # run: {устройство: [сейчас, куда]}
        self.busy = self.again = False
        self._t = self._save_t = self._emit_t = 0
        self._dirty = set()
        self.auto, self.auto_skip, self.auto_off = None, "", 0          # сцена, включённая программой
        self.sources, self.min, self.mclaim, self.mdef, self.t_mic, self.mictest = [], "", False, "", 0, ""
        self.testch, self.test_t = -1, 0
        self.last = ""
        self.micres = {}
        self.shell = False                                              # виджет GNOME умеет показывать подсказки сам
        self.nid = 0
        self.undos, self.redos, self.utag, self.ut = deque(maxlen=60), [], None, 0          # шаги «Отменить» и «Повторить»
        self.cmp, self.cmp_t = False, 0                                 # звучит исходный звук на равной громкости
        self.sl, self.sl_t, self.sl_fade = None, 0, False               # таймер сна
        self.accent = None
        self.bat, self.ups = (False, False), []                          # есть ли батарея и работает ли компьютер от неё
        self.earmap = {}                                                 # поправка по слуху: своя у каждого устройства, на котором её измеряли
        self.sec, self.sec_err = "", 0                                   # второе устройство, на которое сейчас идёт звук
        self.ducked, self.duck_left, self.duck_t, self.duck_off, self.callers = {}, {}, 0, 0, []
        self.bt, self.bt_low = {}, set()                                 # заряд Bluetooth-устройств: адрес -> проценты
        self.try_t = self.tone_t = 0
        self.waker, self.glides = None, {}
        self.load()
        self.watch_accent()
        self.watch_bt()
        self.watch_battery()
        set_lang(self.opt["lang"])
        for k, v in self.par.items():
            self.eng.set(k, v)
        if self.ir:
            self.load_ir(self.ir, quiet=True)
        GLibUnix.fd_add_full(GLib.PRIORITY_HIGH, self.eng.fd(), GLib.IOCondition.IN, self.on_volume)
        self.subscribe()
        self.kick(0)
        if self.opt["autostart"]:
            self.autostart(True)

    # ───────── настройки ─────────
    def load(self):
        try:
            with open(os.path.join(CONF, "state.json"), encoding="utf-8") as f:
                self.restore(json.load(f))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError) as e:
            log("настройки не прочитаны, начинаю с чистых:", e)
            try:
                os.replace(os.path.join(CONF, "state.json"), os.path.join(CONF, "state.broken.json"))
            except OSError:
                pass

    def restore(self, d):
        for k, v in d.get("params", {}).items():
            if k in PARAMS and isinstance(v, (int, float)):
                self.par[k] = min(PARAMS[k][2], max(PARAMS[k][1], v))
        if d.get("version", 1) < 2:           # до 1.1.3 баланс мог сбиться прокруткой страницы, и заметить это было негде
            self.par["balance"] = self.par["mono"] = 0.0
        self.opt.update({k: v for k, v in d.get("options", {}).items() if k in OPTS and isinstance(v, type(OPTS[k])) and (k != "colors" or palettes.valid(v))})
        for k in ("visual", "panel_visual"):                  # картины из пробной сборки, которых больше нет
            self.opt[k] = {"ridge": "strings", "lights": "notes"}.get(self.opt[k], self.opt[k])
        for a in ("user_eq", "user_scenes", "bind", "hpmap", "earmap"):
            if isinstance(d.get(a), dict):
                setattr(self, a, d[a])
        self.eqid, self.scene, self.ir = str(d.get("eq", "flat")), str(d.get("scene", "")), str(d.get("ir", ""))
        self.duck_left = {k: v for k, v in (d.get("duck") or {}).items() if isinstance(v, (int, float))} if isinstance(d.get("duck"), dict) else {}
        self.space = d.get("space") if d.get("space") in SPACES else "off"
        self.par["sp.mode"], self.par["sp.lay"] = SPACES[self.space][:2]
        back = d.get("back")
        if isinstance(back, dict) and back.get("space") in SPACES:       # служба остановилась при включённой автосцене
            self.par.update({k: v for k, v in back["params"].items() if k in PARAMS})
            self.space, self.eqid, self.scene = back["space"], back["eq"], back["scene"]
            self.par["sp.mode"], self.par["sp.lay"] = SPACES[self.space][:2]

    def dump(self):
        return {"version": 2, "params": self.par, "options": self.opt, "user_eq": self.user_eq, "user_scenes": self.user_scenes, "bind": self.bind,
                "hpmap": self.hpmap, "earmap": self.earmap, "duck": {x["name"]: x["was"] for x in self.ducked.values()} | self.duck_left, "eq": self.eqid, "scene": self.scene, "ir": self.ir, "space": self.space, "back": self.auto["back"] if self.auto else None}

    def save(self):
        self._save_t = 0
        try:
            os.makedirs(CONF, exist_ok=True)
            tmp = os.path.join(CONF, "state.json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.dump(), f, ensure_ascii=False, indent=1)
            os.replace(tmp, os.path.join(CONF, "state.json"))
        except OSError as e:
            log("не удалось сохранить настройки:", e)
        return False

    def touch(self, *what):
        """Сообщить окну и виджету об изменениях (пачкой) и сохранить настройки."""
        self._dirty.update(what)
        if not self._emit_t:
            self._emit_t = GLib.timeout_add(25, self.emit)
        if not self._save_t and any(w not in ("devices", "apps", "volume", "mic", "auto", "testch", "undo", "compare", "sleep", "save", "second", "duck") for w in what):
            self._save_t = GLib.timeout_add(1200, self.save)

    def emit(self):
        self._emit_t = 0
        full, out = self.state(), {}
        for w in self._dirty:
            out[w] = full[w]
        self._dirty.clear()
        self.conn.emit_signal(None, PATH, IFACE, "Changed", GLib.Variant("(s)", (json.dumps(out, ensure_ascii=False),)))
        return False

    def eq_list(self):
        return [{"id": k, "name": v[0], "group": v[1], "gains": v[2]} for k, v in P.EQ.items()] + \
               [{"id": k, "name": k[2:], "group": "Мои", "gains": v} for k, v in sorted(self.user_eq.items())]

    def scene_list(self):
        return [{"id": k, "name": v[0], "text": v[1], "icon": v[2], "user": False} for k, v in P.SCENES.items()] + \
               [{"id": k, "name": k[2:], "text": "Моя сцена", "icon": "auralis-star-symbolic", "user": True} for k in sorted(self.user_scenes)]

    def labels(self):
        """Подписи для виджета: перевод живёт в одном месте, расширение GNOME берёт готовые строки."""
        t = {x["id"]: x["name"] if x["user"] else tr(x["name"]) for x in self.scene_list()}
        return {"scenes": t, "ui": {"on": tr("Улучшение включено"), "off": tr("Обработка выключена"), "custom": tr("Моя настройка"), "boost": tr("Усиление"), "volume": tr("Громкость"), "open": tr("Открыть Auralis"), "db": tr("дБ"),
                                    "space": {"off": tr("Стерео"), "3d": "3D", "51": "5.1", "71": "7.1"}, "fx": {"bass": "Bass", "fid": "Fidelity", "amb": "Ambience", "night": "Night", "voice": tr("Голос")}, "sleep": tr("Таймер сна"), "min": tr("мин"), "calm": tr("тише: идёт разговор"), "stop": tr("Выключить"), "undo": tr("Вернуть как было"), "quit": tr("Закрыть полностью"), "nosvc": tr("Служба не запущена"), "nodev": tr("Нет устройства"), "scenes": tr("Сцены")}}

    def state(self):
        hp = self.hpmap.get(self.devkey) or {}
        return {"params": self.par, "options": self.opt, "eq": self.eqid, "scene": self.scene, "space": self.space, "ir": os.path.basename(self.ir),
                "eqs": self.eq_list(), "scenes": self.scene_list(), "devices": self.devices(), "apps": self.apps,
                "volume": {"v": round(self.vol), "mute": self.mute}, "headphone": {"name": hp.get("name", ""), "filters": hp.get("f", []), "pre": hp.get("pre", 0)},
                "bind": self.bind, "device": {"key": self.devkey, "name": self.dev_name(), "kind": self.kind(), "bat": self.charge(self.out)}, "ear": {"has": self.devkey in self.earmap, "any": bool(self.earmap)}, "duck": self.callers if self.ducked else [],
                "second": {"on": bool(self.sec), "name": self.opt["second"], "wait": self.eng.second_info()["wait"]}, "version": VERSION, "engine": self.eng.state(), "auto": {"app": self.auto["app"], "scene": self.auto["scene"]} if self.auto else None,
                "mic": {"device": self.min, "sources": self.sources, "active": self.eng.mic_state() == 2, "test": self.mictest}, "testch": self.testch, "labels": self.labels(),
                "colors": palettes.resolve(self.opt["palette"], self.opt["colors"], self.accent.get_string("accent-color") if self.accent else "blue"),
                "undo": [len(self.undos), len(self.redos)], "compare": self.cmp, "save": {"has": self.bat[0], "on": self.bat[0] and self.bat[1] and self.opt["saver"]}, "sleep": {"left": max(0, round(self.sl["end"] - boot())), "min": self.sl["min"]} if self.sl else None}

    def watch_accent(self):
        src = Gio.SettingsSchemaSource.get_default()
        sc = src and src.lookup("org.gnome.desktop.interface", True)
        if sc and sc.has_key("accent-color"):
            self.accent = Gio.Settings.new("org.gnome.desktop.interface")
            self.accent.connect("changed::accent-color", lambda *_: self.opt["palette"] == "system" and self.touch("colors"))
            self.accent.get_string("accent-color")

    def watch_battery(self):
        """Питание компьютера. Без системной службы питания или без батареи экономии просто нет."""
        ps = [None, None]

        def look(*_):
            v = [p and p.get_cached_property(k) for p, k in zip(ps, ("OnBattery", "Type"))]
            here = ps[1] and ps[1].get_cached_property("IsPresent")
            new = (bool(v[1] and v[1].unpack() == 2 and here and here.unpack()), bool(v[0] and v[0].unpack()))
            if new != self.bat:
                self.bat = new
                self.touch("save")

        def ready(_s, res, i):
            try:
                ps[i] = Gio.DBusProxy.new_for_bus_finish(res)
            except GLib.Error:
                return
            ps[i].connect("g-properties-changed", look)
            ps[i].connect("notify::g-name-owner", look)
            self.ups.append(ps[i])
            look()
        for i, (p, n) in enumerate((("", ""), ("/devices/DisplayDevice", ".Device"))):
            Gio.DBusProxy.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusProxyFlags.NONE, None, "org.freedesktop.UPower", "/org/freedesktop/UPower" + p, "org.freedesktop.UPower" + n, None, ready, i)

    # ───────── отмена ─────────
    def moment(self, full=False):
        """Всё, что человек настраивает руками. full - ещё и вид программы: нужно перед полным сбросом."""
        return {"params": {k: v for k, v in self.par.items() if k != "power" and not k.startswith(("hp.", "ear."))}, "space": self.space, "eq": self.eqid, "scene": self.scene, "ir": self.ir,
                "hpmap": {k: dict(v) for k, v in self.hpmap.items()}, "user_eq": dict(self.user_eq), "user_scenes": dict(self.user_scenes), "bind": dict(self.bind), "opt": dict(self.opt) if full else None}

    def remember(self, before, tag):
        if {**before, "opt": 0} == {**self.moment(), "opt": 0}:
            return
        now = time.monotonic()
        if tag is None or tag != self.utag or now - self.ut > 1.5:          # одно движение ручки - один шаг, а не сотня
            self.undos.append(before)
            self.redos.clear()
            self.touch("undo")
        self.utag, self.ut = tag, now

    def step(self, back):
        src, dst = (self.undos, self.redos) if back else (self.redos, self.undos)
        if not src:
            return False
        m = src.pop()
        dst.append(self.moment(m["opt"] is not None))
        self.utag = None
        self.manual()
        self.user_eq, self.user_scenes, self.bind = dict(m["user_eq"]), dict(m["user_scenes"]), dict(m["bind"])
        self.hpmap = {k: dict(v) for k, v in m["hpmap"].items()}
        self.set({"eq.mode": m["params"]["eq.mode"]}, keep=True)
        self.set(m["params"], keep=True)
        self.set_space(m["space"])
        if m["ir"] != self.ir:
            self.ir = m["ir"]
            if self.ir:
                self.load_ir(self.ir, quiet=True)
        self.eqid, self.scene = m["eq"], m["scene"]
        self.load_hp()
        if m["opt"]:
            mic = m["opt"]["mic_on"] and not self.opt["mic_on"]
            self.opt.update({k: v for k, v in m["opt"].items() if k not in ("enabled", "autostart")})
            set_lang(self.opt["lang"])
            if mic:
                self.mic_start()
        self.touch("params", "space", "eq", "scene", "ir", "headphone", "eqs", "scenes", "bind", "labels", "undo", *(("options", "colors", "mic") if m["opt"] else ()))
        return True

    # ───────── сравнение ─────────
    def compare(self, on):
        """«Было» на той же громкости, что и «стало»: иначе обработанный звук кажется лучше только потому, что он громче."""
        if self.cmp_t:
            GLib.source_remove(self.cmp_t)
            self.cmp_t = 0
        on = bool(on) and self.par["power"] > .5
        self.eng.compare(on)
        if on:                                               # окно закрылось с зажатой кнопкой - обработка вернётся сама
            def stop():
                self.cmp_t = 0
                self.compare(False)
                return False
            self.cmp_t = GLib.timeout_add(120000, stop)
        if on != self.cmp:
            self.cmp = on
            self.touch("compare")

    # ───────── таймер сна ─────────
    def sleep(self, mins):
        if self.sl_t:
            GLib.source_remove(self.sl_t)
            self.sl_t = 0
        if self.sl_fade:
            self.eng.fade(1, .6)
            self.sl_fade = False
        self.sl = {"end": boot() + mins * 60, "min": round(mins)} if mins > 0 else None
        if self.sl:
            fade = min(60, mins * 60 * .3)

            def tick():
                left = self.sl["end"] - boot()
                if left <= 0:
                    self.sl_t = 0
                    self.sleep_now()
                    return False
                if left <= fade and not self.sl_fade:
                    self.sl_fade = True
                    self.eng.fade(0, left)
                return True
            self.sl_t = GLib.timeout_add(1000 if mins >= 1 else 200, tick)
        self.touch("sleep")

    def sleep_now(self):
        """Плееры ставим на паузу, как это сделал бы человек. Что паузы не понимает - накрывает обычное «без звука»."""
        def named(c, res):
            try:
                names = c.call_finish(res).unpack()[0]
            except GLib.Error:
                names = []
            for n in names:
                if n.startswith(PLAYER + "."):
                    self.conn.call(n, "/org/mpris/MediaPlayer2", PLAYER + ".Player", "Pause", None, None, Gio.DBusCallFlags.NO_AUTO_START, 1500, None, None)
            GLib.timeout_add(1500, lambda: pactl("list", "sink-inputs", cb=left) or False)

        def left(out):
            rest = [i for i in parse(out or "") if i.get("Corked") != "yes" and not i["properties"].get("node.name", "").startswith("auralis") and i["properties"].get("media.role") != "event"]
            if rest:
                pactl("set-sink-mute", SINK if self.opt["enabled"] else self.out, "1", cb=lambda _o: GLib.timeout_add(300, end) and None)
            else:
                end()

        def end():
            log("таймер сна сработал")
            self.eng.fade(1, .6)
            self.sl, self.sl_fade = None, False
            self.touch("sleep")
            return False
        self.conn.call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ListNames", None, None, 0, 1500, None, named)

    # ───────── параметры ─────────
    def set(self, vals, keep=False):
        ch = False
        for k, v in vals.items():
            if k not in PARAMS or not isinstance(v, (int, float)) or v != v:
                continue
            v = min(PARAMS[k][2], max(PARAMS[k][1], float(v)))
            if k == "eq.mode" and v != self.par[k]:
                g = P.fit(self.gains(), int(v))
                self.par[k] = v
                self.eng.set(k, v)
                self.set({f"eq.b{i}": x for i, x in enumerate(g)}, keep=True)
                ch = True
                continue
            if self.par[k] != v:
                self.par[k] = v
                self.eng.set(k, v)
                ch = True
                if k == "power" and self.cmp:
                    self.compare(False)
                if not keep and re.match(r"eq\.b\d", k):
                    self.eqid = ""
                    self.touch("eq")
                if not keep and k in P.SCENE_KEYS and self.scene:
                    self.scene = ""
                    self.touch("scene")
                if k in ("hp.on", "hp.amt") and self.devkey in self.hpmap:
                    self.hpmap[self.devkey]["on" if k == "hp.on" else "amt"] = v
                if k in ("ear.on", "ear.amt") and self.devkey in self.earmap:
                    self.earmap[self.devkey]["on" if k == "ear.on" else "amt"] = v
        if ch:
            self.touch("params")

    def gains(self):
        return [self.par[f"eq.b{i}"] for i in range(31 if self.par["eq.mode"] else 10)]

    def apply_eq(self, pid):
        g = P.EQ[pid][2] if pid in P.EQ else self.user_eq.get(pid)
        if g is None:
            return
        g = P.fit(g, int(self.par["eq.mode"]))
        self.set({f"eq.b{i}": x for i, x in enumerate(g)} | {"eq.on": 1})
        self.eqid = pid
        self.touch("eq", "params")

    def set_space(self, sp):
        if sp not in SPACES or sp == self.space:
            return
        self.space = sp
        self.set({"sp.mode": SPACES[sp][0], "sp.lay": SPACES[sp][1]}, keep=True)
        self.scene = ""
        self.touch("space", "scene")

    def apply_scene(self, sid):
        if sid in P.SCENES:
            _n, _t, _i, space, par, eq = P.SCENES[sid]
            vals = {k: PARAMS[k][3] for k in P.SCENE_KEYS if not k.startswith("eq.")} | par
        elif sid in self.user_scenes:
            s = self.user_scenes[sid]
            space, eq, vals = s["space"], s.get("eq", ""), dict(s["params"])
        else:
            return
        mode = vals.pop("eq.mode", None)
        if mode is not None:
            self.set({"eq.mode": mode}, keep=True)
        self.set(vals, keep=True)
        if sid in P.SCENES or eq in P.EQ or eq in self.user_eq:
            self.apply_eq(eq)
        self.eqid = eq
        self.set_space(space)
        self.scene = self.last = sid
        self.touch("scene", "eq", "params")

    # ───────── автосцены ─────────
    def snapshot(self):
        return {"space": self.space, "eq": self.eqid, "scene": self.scene, "params": {k: self.par[k] for k in P.SCENE_KEYS}}

    def put_back(self, b):
        self.set({"eq.mode": b["params"]["eq.mode"]}, keep=True)
        self.set(b["params"], keep=True)
        self.set_space(b["space"])
        self.eqid, self.scene = b["eq"], b["scene"]
        self.touch("eq", "scene", "params", "space")

    def manual(self):
        """Человек сам поменял звук: автосцена больше не вмешивается, пока эта программа играет."""
        if self.auto:
            self.auto_skip, self.auto = self.auto["app"], None
            self.touch("auto")

    def autoscene(self):
        rules = self.opt["appscenes"]
        play = [a for a in sorted(self.apps, key=lambda a: -a["id"]) if not a["paused"] and a["name"] in rules and not a["direct"]]
        names = [a["name"] for a in play]
        if self.auto_skip and self.auto_skip not in names:
            self.auto_skip = ""
        now = time.monotonic()
        if self.auto and self.auto["app"] in names and self.auto["scene"] == rules[self.auto["app"]]:
            self.auto_off = 0
            return
        want = next((n for n in names if n != self.auto_skip), None)
        if want and (rules[want] in P.SCENES or rules[want] in self.user_scenes):
            back = self.auto["back"] if self.auto else self.snapshot()
            self.auto, self.auto_off = {"app": want, "scene": rules[want], "back": back}, 0
            log("автосцена:", rules[want])
            if self.scene != rules[want]:
                self.apply_scene(rules[want])
            self.touch("auto", "scene")
        elif self.auto:
            if not self.auto_off:                    # короткая пауза между роликами - не повод дёргать звук
                self.auto_off = now + 4
                GLib.timeout_add(4200, lambda: self.kick(0) or False)
            elif now >= self.auto_off:
                b, self.auto, self.auto_off = self.auto["back"], None, 0
                log("автосцена закончилась")
                self.put_back(b)
                self.touch("auto")

    # ───────── команды горячих клавиш ─────────
    def action(self, name):
        ui = lambda k: tr(k)                                                                # noqa: E731
        if name == "power":
            on = self.par["power"] < .5
            self.set({"power": on})
            self.osd("auralis-power-symbolic", ui("Улучшение включено") if on else ui("Обработка выключена"))
        elif name in ("scene-next", "scene-prev") or name.startswith("scene:"):
            ids = [s["id"] for s in self.scene_list()]
            if name.startswith("scene:"):
                sid = name[6:]
            else:
                cur = self.scene or self.last                # после ручной правки продолжаем с последней сцены
                i = ids.index(cur) if cur in ids else -1
                sid = ids[(i + 1) % len(ids)] if name == "scene-next" else ids[(i - 1) % len(ids) if i >= 0 else -1]
            if sid in ids:
                self.manual()
                self.apply_scene(sid)
                s = next(s for s in self.scene_list() if s["id"] == sid)
                self.osd(s["icon"], s["name"] if s["user"] else tr(s["name"]))
        elif name in ("boost-up", "boost-down"):
            v = max(0, min(12, round(self.par["boost"]) + (1 if name == "boost-up" else -1)))
            self.manual()
            self.set({"boost": v})
            self.osd("auralis-boost-symbolic", f"{ui('Усиление')} +{v} {ui('дБ')}", v / 12)
        elif name == "night":
            on = self.par["night.on"] < .5
            self.manual()
            self.set({"night.on": on})
            self.osd("auralis-moon-symbolic", "Night Mode: " + (ui("включено") if on else ui("выключено")))
        elif name == "space":
            m = list(SPACES)
            sp = m[(m.index(self.space) + 1) % len(m)]
            self.manual()
            self.set_space(sp)
            self.osd("auralis-space-symbolic", {"off": ui("Стерео"), "3d": "3D Surround", "51": "5.1", "71": "7.1"}[sp])
        elif name == "undo":
            if self.step(True):
                self.osd("auralis-undo-symbolic", ui("Возвращено как было"))
        elif name == "quit":
            self.bye()
        elif name == "mic-mute":
            src = MIC if self.opt["mic_on"] else "@DEFAULT_SOURCE@"

            def done(_o):
                m = "yes" in (pactl("get-source-mute", src) or "")
                self.osd("auralis-mic-symbolic", ui("Микрофон выключен") if m else ui("Микрофон включён"))
            pactl("set-source-mute", src, "toggle", cb=done)
        else:
            raise ValueError(name)

    def osd(self, icon, label, level=None):
        if self.shell:
            self.conn.emit_signal(None, PATH, IFACE, "Changed", GLib.Variant("(s)", (json.dumps({"osd": {"icon": icon, "label": label, "level": level}}, ensure_ascii=False),)))
            return

        def done(c, res):
            try:
                self.nid = c.call_finish(res).unpack()[0]
            except GLib.Error:
                pass
        self.conn.call("org.freedesktop.Notifications", "/org/freedesktop/Notifications", "org.freedesktop.Notifications", "Notify",
                       GLib.Variant("(susssasa{sv}i)", (NAME, self.nid, APP_ID, label, "", [], {"transient": GLib.Variant("b", True)}, 1500)), None, 0, 2000, None, done)

    # ───────── микрофон ─────────
    def mic_digest(self, got):
        src, mine = [], False
        for s in got["sources"] or []:
            n = s.get("Name", "")
            if n == MIC:
                mine = True
            elif not n.endswith(".monitor") and s.get("Monitor of Sink", "n/a") == "n/a" and n != "auto_null.monitor":
                src.append({"name": n, "desc": next((x for x in (s.get("Description"), s["properties"].get("device.description")) if x and x != "(null)"), n)})
        default = (re.search(r"^Default Source: (.*)$", got["info"], re.M) or ["", ""])[1]
        names, old = [s["name"] for s in src], self.min
        if not self.opt["mic_on"]:
            self.min = default if default in names else names[0] if names else ""
        else:
            if self.min not in names:
                self.min = self.opt["mic_input"] if self.opt["mic_input"] in names else default if default in names else names[0] if names else ""
            elif default in names and self.mdef == MIC and not self.mclaim:   # выбрали другой микрофон в настройках системы
                self.min, self.mclaim = default, True
            if self.min and (self.eng.mic_state() <= 0 or old != self.min) and time.monotonic() - self.t_mic > (0 if old != self.min else 1.5):
                self.mic_start()
            elif mine and self.mclaim:
                self.mclaim = False
                pactl("set-default-source", MIC, cb=lambda _o: self.kick(120))
        self.mdef = default
        if src != self.sources or old != self.min:
            self.sources = src
            self.touch("mic")

    def mic_start(self):
        self.mclaim, self.t_mic = True, time.monotonic()
        ok = self.eng.mic_start(self.min, "Auralis Mic")
        log("микрофон:", "запущен" if ok else "не запустился")
        self.kick(300)

    def mic_stop(self):
        if self.min:
            pactl("set-default-source", self.min)
        self.eng.mic_stop()

    def check_rec(self, d):
        """Числа о пробной записи для отчёта о проблеме: пропуски и уровень. Сам звук никуда не попадает."""
        self.micres = {}
        for f, n, ch in (("a", "before", 2), ("b", "after", 1)):
            try:
                a = array.array("h", open(os.path.join(d, f), "rb").read())
            except (OSError, ValueError):
                continue
            a = a[::ch][24000:]
            pk, run, holes = max(map(abs, a), default=0), 0, 0
            for v in a:
                if v == 0:
                    run += 1
                else:
                    holes += run >= 48
                    run = 0
            self.micres[n] = {"sec": round(len(a) / 48000, 2), "peak": round(pk / 32768, 3), "holes": holes}
        self.micres["engine"] = self.eng.mic_info()

    def mic_test(self):
        """Пять секунд записи, потом звучит «до» и «после». Записи сразу удаляются."""
        if self.mictest or not self.opt["mic_on"] or not self.min:
            return
        d = os.path.join(GLib.get_user_runtime_dir(), "auralis-mic")
        rec = lambda src, f: f"timeout 5.3 parec --latency-msec=50 --property=node.name=auralis-test -d {src} --format=s16le --channels={2 if f == 'a' else 1} --rate=48000 > {d}/{f}"      # noqa: E731
        play = lambda f: f"pacat --property=node.name=auralis-test --format=s16le --channels={2 if f == 'a' else 1} --rate=48000 {d}/{f}"                                                 # noqa: E731
        steps = [("rec", f"mkdir -p -m 700 {d}; {rec(GLib.shell_quote(self.min), 'a')} & {rec(MIC, 'b')}; wait"), ("before", play("a")), ("after", play("b")), ("", f"rm -rf {d}")]

        def nxt():
            name, cmd = steps.pop(0)
            if name == "before":
                self.check_rec(d)
            self.mictest = name
            self.touch("mic")
            la = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDERR_SILENCE)
            la.spawnv(["sh", "-c", cmd]).wait_async(None, lambda p, r: (p.wait_finish(r), nxt() if steps else None))
        nxt()

    # ───────── устройства ─────────
    def sink(self, name):
        return next((s for s in self.sinks if s["name"] == name), None)

    def dev_name(self):
        s = self.sink(self.out)
        return s["desc"] if s else ""

    def kind(self):
        """headphones или speakers - от этого зависит, как строится объём."""
        if self.opt["spout"] != "auto":
            return self.opt["spout"]
        s = self.sink(self.out)
        if not s:
            return "speakers"
        t = " ".join([s["name"], s["port"], s["form"], s["ptype"], s["desc"]]).lower()
        if re.search(r"headphone|headset|earbud|hands-?free|airpods|buds|наушник|гарнитур", t):
            return "headphones"
        return "speakers" if not s["name"].startswith("bluez") or re.search(r"speaker|car|soundbar|колонк", t) else "headphones"

    def devices(self):
        return [{"name": s["name"], "desc": s["desc"], "port": s["portdesc"], "active": s["name"] == self.out, "bat": self.charge(s["name"]), "bt": s["name"].startswith("bluez"),
                 "hdmi": "hdmi" in s["name"].lower() or "hdmi" in s["port"].lower()} for s in self.sinks]

    def subscribe(self):
        """Следим за изменениями звука в системе (pactl subscribe живёт всё время работы службы)."""
        la = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE)
        la.setenv("LC_ALL", "C.UTF-8", True)
        try:
            self.sub = la.spawnv(["pactl", "subscribe"])
        except GLib.Error as e:
            log("нет pactl:", e.message)
            return False
        rd = Gio.DataInputStream.new(self.sub.get_stdout_pipe())

        def line(s, res):
            try:
                ln, _ = s.read_line_finish_utf8(res)
            except GLib.Error:
                ln = None
            if ln is None:
                log("связь со звуковым сервером потеряна, переподключаюсь")
                GLib.timeout_add(1500, self.resub)
                return
            if "client" not in ln:
                self.kick(60)
            s.read_line_async(GLib.PRIORITY_DEFAULT, None, line)
        rd.read_line_async(GLib.PRIORITY_DEFAULT, None, line)
        return False

    def resub(self):
        self.claim = self.mclaim = True
        self.eng.mic_stop()
        self.known = None
        self.eng.stop()
        self.subscribe()
        self.kick(300)
        return False

    def kick(self, ms):
        if not self._t:
            self._t = GLib.timeout_add(ms, self.refresh)

    def refresh(self):
        self._t = 0
        if self.busy:
            self.again = True
            return False
        self.busy = True
        got = {}

        def one(key):
            def cb(out):
                got[key] = out if key == "info" or out is None else parse(out)
                if len(got) == 5:
                    self.busy = False
                    try:
                        self.digest(got)
                        if got["info"]:
                            self.mic_digest(got)
                    except Exception as e:                    # noqa: BLE001 - служба не должна падать из-за странного устройства
                        log("ошибка разбора:", repr(e))
                    if self.again:
                        self.again = False
                        self.kick(60)
            return cb
        pactl("list", "sinks", cb=one("sinks"))
        pactl("list", "sink-inputs", cb=one("inputs"))
        pactl("list", "sources", cb=one("sources"))
        pactl("list", "source-outputs", cb=one("outs"))
        pactl("info", cb=one("info"))
        return False

    def digest(self, got):
        if got["sinks"] is None or got["info"] is None:
            self.kick(1000)
            return
        mine, sinks = None, []
        for s in got["sinks"]:
            pr, name = s["properties"], s.get("Name", "")
            if name == SINK:
                mine = s
                continue
            if name == "auto_null" or pr.get("application.id"):      # устройство создала не система, а другая программа обработки: в неё звук не отправляем
                continue
            port = s.get("Active Port", "")
            pd = s["ports"].get(port, ("", ""))
            sinks.append({"idx": s["index"], "name": name, "desc": next((x for x in (s.get("Description"), pr.get("device.description"), pr.get("node.nick")) if x and x != "(null)"), name),
                          "port": port, "portdesc": pd[0], "ptype": pd[1], "form": pr.get("device.form_factor", ""), "vol": s["vol"], "mute": s.get("Mute") == "yes",
                          "ch": int((re.search(r"(\d+)ch", s.get("Sample Specification", "")) or [0, 2])[1]), "own": name.startswith("bluez") and "HW_VOLUME_CTRL" in s.get("Flags", "")})
        self.sinks = sinks
        names = [s["name"] for s in sinks]
        default = (re.search(r"^Default Sink: (.*)$", got["info"], re.M) or ["", ""])[1]
        old, pick = self.out, None

        # ── куда выводить ──
        if self.known is None:
            pick = self.opt["output"] if self.opt["output"] in names else default if default in names else None
        else:
            new = [n for n in names if n not in self.known]
            if new and self.opt["autoswitch"] and "hdmi" not in new[-1].lower():
                pick = new[-1]
        self.known = set(names)
        if pick is None and self.out not in names:
            pick = next((h for h in reversed(self.hist) if h in names), None) or (names[0] if names else "")
        now = time.monotonic()
        if self.opt["enabled"] and mine and not self.claim and default != SINK and default in names and now > self.quiet:
            # человек выбрал другое устройство в настройках системы: выводим на него, но обработку сохраняем
            self.fights.append(now)
            if len(self.fights) == 6 and now - self.fights[0] < 12:
                log("другая программа всё время меняет устройство по умолчанию - уступаю на минуту")
                self.quiet = now + 60
                self.fights.clear()
            else:
                pick = default
                self.claim = True
        if pick is not None and pick != self.out:
            self.out = pick
            if pick in self.hist:
                self.hist.remove(pick)
            self.hist = (self.hist + [pick])[-12:]
            log("вывод:", pick or "нет устройств")
        cur = self.sink(self.out)

        # ── профиль устройства ──
        key = f"{self.out}|{cur['port']}" if cur else ""
        if key != self.devkey:
            self.devkey = key
            self.load_hp()
            self.load_ear()
            if key in self.bind and not self.auto:
                self.apply_scene(self.bind[key])
            self.touch("device", "headphone", "devices")
        self.eng.set("sp.out", 0 if self.kind() == "headphones" else 1)

        # ── движок ──
        if self.opt["enabled"] and cur and self.eng.state() <= 0:
            if now - self.t_start > 1.5:
                self.start()
            else:
                self.kick(200)
        elif self.opt["enabled"] and cur and mine:
            if self.claim or old != self.out:
                self.vol, self.mute = cur["vol"], cur["mute"]
                self.hwset, self.hwt = self.vol, now
                self.second_vol()
                self.touch("volume")
                self.run.pop(old, None)
                self.put_vol(SINK, self.vol)
                pactl("set-sink-mute", SINK, "1" if self.mute else "0", cb=lambda _o: None)
            if self.claim and now > self.quiet:
                self.claim = False
                pactl("set-default-sink", SINK, cb=lambda _o: self.kick(120))
            elif self.hwset is not None and now - self.hwt > (2 if cur["own"] else .5) and (abs(cur["vol"] - self.hwset) > (4.5 if cur["own"] else 2.5) or cur["mute"] != self.mute):
                # громкость изменили на самом устройстве (кнопки гарнитуры)
                self.hwset, self.hwt = cur["vol"], now
                self.put_vol(SINK, cur["vol"])
                pactl("set-sink-mute", SINK, "1" if cur["mute"] else "0", cb=lambda _o: None)
        if not mine and cur and not self.opt["enabled"]:
            self.vol, self.mute = cur["vol"], cur["mute"]
            self.touch("volume")

        self.second_sync()

        # ── приложения ──
        apps, my_idx = [], mine["index"] if mine else None
        for i in got["inputs"] or []:
            pr = i["properties"]
            if pr.get("node.name") == "auralis.output":
                if cur and int(i.get("Sink") or -1) != cur["idx"]:
                    self.move(i["index"], self.out)
                else:
                    self.moves.pop(i["index"], None)
                continue
            if pr.get("media.role") == "event" or pr.get("node.name", "").startswith("auralis"):
                continue
            name = pr.get("application.name") or pr.get("node.name") or "?"
            direct = name in self.opt["direct"]
            if mine and cur and self.opt["enabled"] and not self.claim:
                want = cur["idx"] if direct else my_idx
                if int(i.get("Sink") or -1) != want and (direct or default == SINK):
                    self.move(i["index"], self.out if direct else SINK)
                else:
                    self.moves.pop(i["index"], None)
            apps.append({"id": i["index"], "name": name, "title": pr.get("media.name", ""), "icon": pr.get("application.icon_name") or "", "bin": pr.get("application.process.binary", ""),
                         "app_id": pr.get("pipewire.access.portal.app_id") or pr.get("application.id") or "", "vol": round(i["vol"]), "mute": i.get("Mute") == "yes",
                         "paused": i.get("Corked") == "yes", "direct": direct, "ch": len(i.get("Channel Map", "").split(","))})
        apps.sort(key=lambda a: (a["name"].lower(), a["id"]))
        if apps != self.apps:
            self.apps = apps
            self.touch("apps")
        self.duck(got)
        if self.opt["enabled"] and mine:
            self.autoscene()
        d = json.dumps(self.devices())
        if d != getattr(self, "_devs", ""):
            self._devs = d
            self.touch("devices", "device")

    def move(self, idx, name):
        """Перевести поток программы. Сервер иногда теряет такую просьбу, если шлёт свои изменения в тот же миг, поэтому проверяем и повторяем."""
        n, t = self.moves.get(idx, (0, 0))
        if n < 8 and time.monotonic() - t > .25:
            self.moves[idx] = (n + 1, time.monotonic())
            pactl("move-sink-input", str(idx), name, cb=lambda _o: None)
            if n:
                log("повторный перевод потока", idx, "→", name)
        if n < 8:
            GLib.timeout_add(400, lambda: self.kick(0) or False)

    def start(self):
        self.claim = True
        self.t_start = time.monotonic()
        ok = self.eng.start(CHANNELS, self.out, NAME)
        self.sec = ""
        log("движок:", "запущен" if ok else "не запустился")
        self.kick(250 if ok else 3000)

    def release(self):
        """Вернуть звук напрямую устройству и остановить движок."""
        if self.out:
            pactl("set-default-sink", self.out)
            for _i in range(12):                     # сначала уводим программы и только потом убираем устройство - иначе плееры встанут на паузу
                mine = next((x["index"] for x in parse(pactl("list", "sinks") or "") if x.get("Name") == SINK), None)
                left = [x["index"] for x in parse(pactl("list", "sink-inputs") or "") if int(x.get("Sink") or -1) == mine] if mine is not None else []
                if not left:
                    break
                for x in left:
                    pactl("move-sink-input", str(x), self.out)
                time.sleep(.1)
            time.sleep(.15)
        self.eng.stop()
        self.sec = ""

    def put_vol(self, name, v):
        """Поставить громкость сразу. Одно соединение на всё: команды не обгоняют друг друга, как отдельные запуски pactl."""
        s = self.sink(name)
        if not self.pulse.volume(name, v, CHANNELS if name == SINK else s["ch"] if s else 2):
            pactl("set-sink-volume", name, f"{v:.1f}%", cb=lambda _o: None)

    def glide_vol(self, name, a, b):
        """Громкость устройства идёт к новой мелкими шагами: один большой шаг слышен как рывок."""
        r = self.run.get(name)
        if r:
            r[1] = b
        else:
            v, t = self.sent.get(name, (0, -9))           # список устройств обновляется не сразу: своему последнему значению веры больше
            self.run[name] = [v if time.monotonic() - t < 1.5 else a, b]
        if not self.run_t:
            self.run_t = GLib.timeout_add(12, self.step_vol, priority=GLib.PRIORITY_HIGH)

    def step_vol(self):
        now = time.monotonic()
        for name, r in list(self.run.items()):
            s, left = self.sink(name), r[1] - r[0]
            if s and s["own"]:                            # наушники сами ведут громкость и плохо переносят поток команд: шлём только итог, не чаще раза в 0,12 с
                if now - self.sent.get(name, (0, -9))[1] < .12:
                    continue
                r[0] = r[1]
            else:
                d = max(.45, abs(left) / 10)
                r[0] = r[1] if abs(left) <= d else r[0] + math.copysign(d, left)
            self.sent[name] = (r[0], now)
            self.put_vol(name, r[0])
            if name == self.out:
                self.hwt = now
            if r[0] == r[1]:
                del self.run[name]
        if self.run:
            return True
        self.run_t = 0
        s = self.sink(self.out)
        if s and s["own"]:
            GLib.timeout_add(2200, lambda: self.kick(0) or False)
        return False

    def on_volume(self, fd, *_a):
        try:
            os.read(fd, 8)
        except OSError:
            pass
        v, m = self.eng.volume()
        if self.claim or not self.out or not self.opt["enabled"]:
            return True
        if abs(v - self.vol) > .4 or m != self.mute:
            if abs(min(v, 100) - (self.hwset if self.hwset is not None else -1)) > .4:
                self.glide_vol(self.out, self.hwset if self.hwset is not None else min(self.vol, 100), min(v, 100))
            if m != self.mute:
                pactl("set-sink-mute", self.out, "1" if m else "0", cb=lambda _o: None)
            self.vol, self.mute = v, m
            self.hwset, self.hwt = min(v, 100), time.monotonic()
            self.second_vol()
            self.touch("volume")
        return True

    # ───────── наушники ─────────
    def load_hp(self):
        h = self.hpmap.get(self.devkey)
        vals = {f"hp.{i}.t": 0 for i in range(10)} | {"hp.on": 0, "hp.pre": 0, "hp.amt": 1}
        if h:
            vals |= {"hp.on": h.get("on", 1), "hp.pre": h.get("pre", 0), "hp.amt": h.get("amt", 1)}
            for i, f in enumerate(h.get("f", [])[:10]):
                vals |= {f"hp.{i}.t": f[0], f"hp.{i}.f": f[1], f"hp.{i}.g": f[2], f"hp.{i}.q": f[3]}
        self.set(vals, keep=True)

    def load_ear(self):
        h = self.earmap.get(self.devkey) or {}
        g = (h.get("l") or [0] * 6) + (h.get("r") or [0] * 6)
        self.set({"ear.on": h.get("on", 0), "ear.amt": h.get("amt", .7)} | {f"ear.{'lr'[i // 6]}{i % 6}": v for i, v in enumerate(g)}, keep=True)

    # ───────── второе устройство ─────────
    def second_sync(self):
        """Звук идёт ещё на одно устройство, пока оно подключено и не совпадает с основным."""
        want = self.opt["second"] if self.opt["second_on"] and self.opt["enabled"] and self.eng.state() > 0 and self.opt["second"] != self.out and self.sink(self.opt["second"]) else ""
        st = self.eng.second_info()["state"]
        if want == self.sec and (not want or st > 0):
            return
        if want and want == self.sec and time.monotonic() - self.sec_err < 3:
            return
        self.sec, self.sec_err = want, time.monotonic()
        ok = self.eng.second(want, NAME, -self.opt["second_delay"])
        log("второе устройство:", want or "выключено", "" if ok else "- не запустилось")
        self.second_vol()
        self.touch("second")

    def second_vol(self):
        """Громкость второго устройства идёт за основным: с той же кнопки, но со своей долей."""
        if self.opt["second_on"] and self.sink(self.opt["second"]) and self.opt["second"] != self.out:
            self.glide_vol(self.opt["second"], self.sink(self.opt["second"])["vol"], min(100, min(self.vol, 100) * self.opt["second_vol"] / 100))
            pactl("set-sink-mute", self.opt["second"], "1" if self.mute else "0", cb=lambda _o: None)

    # ───────── тише во время звонка ─────────
    def duck(self, got):
        """Кто-то слушает микрофон - остальные программы стихают. Голос самой программы звонка не трогаем."""
        real = {s["index"] for s in got["sources"] or [] if not s.get("Name", "").endswith(".monitor") and s.get("Monitor of Sink", "n/a") == "n/a"}
        who = {}
        for o in got["outs"] or []:
            pr = o["properties"]
            if o.get("Corked") == "yes" or pr.get("node.name", "").startswith("auralis") or "peak" in pr.get("media.name", "").lower() or pr.get("stream.monitor") == "true" or int(o.get("Source") or -1) not in real:
                continue
            b = pr.get("application.process.binary", "")
            who[b if b not in ("", "pacat", "pw-cat") and not b.startswith("python") else "=" + pr.get("application.name", "?")] = pr.get("application.name") or "?"      # у общих запускалок имя файла ни о чём не говорит
        names = sorted(set(who.values())) if self.opt["duck"] else []
        ids = {a["id"]: a for a in self.apps}
        self.ducked = {k: v for k, v in self.ducked.items() if k in ids}
        if self.duck_left and self.apps:                       # служба закрылась посреди звонка: громкость возвращаем сейчас
            for a in self.apps:
                if a["name"] in self.duck_left and a["id"] not in self.ducked:
                    was = self.duck_left.pop(a["name"])
                    if a["vol"] < was - 3:
                        self.glide(a["id"], a["vol"], was)
        now = time.monotonic()
        if names:
            self.duck_off = 0
            for a in self.apps:
                if a["id"] not in self.ducked and a["name"] not in names and a["bin"] not in who and a["vol"] > 3:
                    to = max(1, round(a["vol"] * self.opt["duck_to"] / 100))
                    self.ducked[a["id"]] = {"name": a["name"], "was": a["vol"], "to": to, "t": now}
                    self.glide(a["id"], a["vol"], to)
        elif self.ducked:
            if self.opt["duck"] and not self.duck_off:         # программа звонка могла просто переключить микрофон
                self.duck_off = now + 1.2
                GLib.timeout_add(1300, lambda: self.kick(0) or False)
            elif not self.opt["duck"] or now >= self.duck_off:
                for i, x in self.ducked.items():
                    v = ids[i]["vol"]
                    if abs(v - x["to"]) <= 3 or now - x["t"] < 1:     # громкость во время звонка не меняли руками
                        self.glide(i, v, x["was"])
                self.ducked, self.duck_off = {}, 0
        st = (names if self.ducked else [])
        if st != self.callers:
            self.callers = st
            self.touch("duck")
            self.save()

    def glide(self, idx, a, b):
        """Плавно перевести громкость программы: десять шагов за полсекунды."""
        n = [0]
        mine = self.glides[idx] = object()

        def step():
            if self.glides.get(idx) is not mine:
                return False
            n[0] += 1
            pactl("set-sink-input-volume", str(idx), f"{a + (b - a) * n[0] / 10:.0f}%", cb=lambda _o: None)
            return n[0] < 10
        GLib.timeout_add(50, step)

    # ───────── заряд Bluetooth ─────────
    def watch_bt(self):
        def scan(*_a):
            new = {}
            for o in self.bzm.get_objects():
                b, d = o.get_interface("org.bluez.Battery1"), o.get_interface("org.bluez.Device1")
                if b and d:
                    p, a = b.get_cached_property("Percentage"), d.get_cached_property("Address")
                    if p and a:
                        new[a.unpack().replace(":", "_").upper()] = int(p.unpack())
            if new != self.bt:
                self.bt = new
                self.touch("devices", "device")
                self.bt_check()

        def ready(_s, res):
            try:
                self.bzm = Gio.DBusObjectManagerClient.new_for_bus_finish(res)
            except GLib.Error as e:
                log("bluez:", e.message)
                return
            for sig in ("object-added", "object-removed", "interface-added", "interface-removed", "interface-proxy-properties-changed", "notify::name-owner"):
                self.bzm.connect(sig, lambda *_a: GLib.idle_add(lambda: scan() or False))
            scan()
        Gio.DBusObjectManagerClient.new_for_bus(Gio.BusType.SYSTEM, Gio.DBusObjectManagerClientFlags.DO_NOT_AUTO_START, "org.bluez", "/", None, None, None, ready)

    def charge(self, name):
        if not self.opt["bt_battery"] or not name.startswith("bluez"):
            return None
        n = name.replace(":", "_").upper()
        return next((v for k, v in self.bt.items() if k in n), None)

    def bt_check(self):
        """Одно предупреждение на разряд: снова - только после зарядки."""
        for s in self.sinks:
            v = self.charge(s["name"])
            if v is None:
                continue
            if v > 25:
                self.bt_low.discard(s["name"])
            elif v <= 15 and s["name"] not in self.bt_low:
                self.bt_low.add(s["name"])
                if self.opt["bt_warn"]:
                    self.osd("auralis-headphones-symbolic", f"{s['desc']}: {v} %", v / 100)

    # ───────── подбор звука и проверка слуха ─────────
    def try_eq(self, g):
        """Дать послушать кривую, ничего не меняя в настройках. Окно пропало - звук вернётся сам."""
        keys = ["eq.on", "eq.mode", "eq.auto", "preamp", "power"] + [k for k in PARAMS if k.startswith("eq.b")]
        if self.try_t:
            GLib.source_remove(self.try_t)
            self.try_t = 0
        if g is None:
            for k in keys:
                self.eng.set(k, self.par[k])
            return
        g = [max(-12, min(12, float(x))) for x in g[:10]]
        # обе кривые звучат одинаково громко: иначе выберут просто ту, что громче
        w = (.03, .07, .12, .14, .15, .16, .15, .11, .05, .02)
        off = 10 * math.log10(sum(a * 10 ** (x / 10) for a, x in zip(w, g)))
        for k, v in {"eq.on": 1, "eq.mode": 0, "eq.auto": 0, "power": 1, "preamp": self.par["preamp"] - 3 - off, **{f"eq.b{i}": x for i, x in enumerate(g)}}.items():
            self.eng.set(k, v)

        def end():
            self.try_t = 0
            self.try_eq(None)
            return False
        self.try_t = GLib.timeout_add(180000, end)

    def tone(self, a):
        if self.tone_t:
            GLib.source_remove(self.tone_t)
            self.tone_t = 0
        if a.get("ear") is None:
            self.eng.tone(-1, 0, 0)
            if self.waker:
                self.waker.force_exit()
                self.waker = None
            return
        if self.eng.state() < 1:
            raise ValueError("Сначала включите «Auralis управляет звуком» в «Настройках»")
        if not self.waker:                                     # устройство без музыки спит
            self.waker = self.wake(600)
        self.eng.tone(int(a["ear"]), max(100, min(12000, float(a["freq"]))), 10 ** (max(-110, min(-20, float(a["db"]))) / 20) if a.get("db") is not None else 0)

        def end():
            self.tone_t = 0
            self.tone({})
            return False
        self.tone_t = GLib.timeout_add(20000, end)

    def wake(self, sec):
        try:
            la = Gio.SubprocessLauncher.new(Gio.SubprocessFlags.STDOUT_SILENCE | Gio.SubprocessFlags.STDERR_SILENCE)
            la.setenv("LC_ALL", "C.UTF-8", True)
            return la.spawnv(["timeout", str(sec), "pacat", "-d", SINK, "--client-name=auralis-test", "--property=node.name=auralis-test", "--latency-msec=60", "--format=s16le", "--channels=2", "--rate=48000", "/dev/zero"])
        except GLib.Error as e:
            log("pacat:", e.message)
            return None

    # ───────── поделиться сценой ─────────
    def scene_out(self, sid):
        if sid in self.user_scenes:
            s = self.user_scenes[sid]
            name, space, eq, vals = sid[2:], s["space"], s.get("eq", ""), dict(s["params"])
        elif sid in P.SCENES:
            name, _t, _i, space, par, eq = P.SCENES[sid]
            vals = {k: PARAMS[k][3] for k in P.SCENE_KEYS} | par
            vals |= {f"eq.b{i}": x for i, x in enumerate(P.fit(P.EQ[eq][2], int(vals["eq.mode"])))} | {"eq.on": 1}
            name = tr(name)
        else:
            raise ValueError(sid)
        return {"auralis": "scene", "version": 1, "name": name, "space": space, "eq": eq if eq in P.EQ else "", "params": vals}

    def scene_in(self, d):
        if not isinstance(d, dict) or d.get("auralis") != "scene" or d.get("space") not in SPACES or not isinstance(d.get("params"), dict):
            raise ValueError("Это не файл сцены Auralis")
        base = re.sub(r"[\x00-\x1f]", "", str(d.get("name", ""))).strip()[:36] or "Auralis"
        n, i = "u:" + base, 2
        while n in self.user_scenes:
            n, i = f"u:{base} {i}", i + 1
        vals = {k: PARAMS[k][3] for k in P.SCENE_KEYS}
        for k, v in d["params"].items():
            if k in vals and isinstance(v, (int, float)) and v == v:
                vals[k] = min(PARAMS[k][2], max(PARAMS[k][1], float(v)))
        self.user_scenes[n] = {"space": d["space"], "eq": d.get("eq") if d.get("eq") in P.EQ else "", "params": vals}
        self.manual()
        self.apply_scene(n)
        self.touch("scenes", "scene", "labels")
        return n

    def load_ir(self, path, quiet=False):
        try:
            left, right, rate = P.read_wav(path)
            if self.eng.set_ir(left, right, rate) <= 0:
                raise ValueError("Импульс пустой")
            self.ir = path
            if not quiet:
                self.set({"conv.on": 1})
            self.touch("ir")
        except (OSError, ValueError) as e:
            if quiet:
                log("импульс не загружен:", e)
                self.ir = ""
                return
            raise

    # ───────── команды окна и виджета ─────────
    def call(self, cmd, a):
        if cmd in ("scene", "eq", "space"):
            self.manual()
        if cmd == "scene":
            self.apply_scene(a["id"])
        elif cmd == "eq":
            self.apply_eq(a["id"])
        elif cmd == "space":
            self.set_space(a["mode"])
        elif cmd == "eq_save":
            n = "u:" + a["name"].strip()[:40]
            self.user_eq[n] = self.gains()
            self.eqid = n
            self.touch("eqs", "eq")
        elif cmd == "eq_delete":
            self.user_eq.pop(a["id"], None)
            if self.eqid == a["id"]:
                self.eqid = ""
            self.touch("eqs", "eq")
        elif cmd == "scene_save":
            n = "u:" + a["name"].strip()[:40]
            self.user_scenes[n] = {"space": self.space, "eq": self.eqid, "params": {k: self.par[k] for k in P.SCENE_KEYS}}
            self.scene = n
            self.touch("scenes", "scene", "labels")
        elif cmd == "scene_delete":
            self.user_scenes.pop(a["id"], None)
            self.bind = {k: v for k, v in self.bind.items() if v != a["id"]}
            if self.scene == a["id"]:
                self.scene = ""
            self.touch("scenes", "scene", "bind")
        elif cmd == "scene_export":
            return self.scene_out(a["id"])
        elif cmd == "scene_import":
            return {"id": self.scene_in(a.get("data"))}
        elif cmd == "try":
            self.try_eq(a.get("gains"))
        elif cmd == "eq_put":
            self.try_eq(None)
            n = "u:" + a["name"].strip()[:40]
            self.user_eq[n] = [max(-12, min(12, round(float(x), 1))) for x in a["gains"][:10]]
            self.manual()
            self.apply_eq(n)
            self.touch("eqs", "eq")
        elif cmd == "tone":
            self.tone(a)
        elif cmd == "hearing":
            self.tone({})
            if a.get("l"):
                self.earmap[self.devkey] = {"l": [float(x) for x in a["l"][:6]], "r": [float(x) for x in a["r"][:6]], "on": 1, "amt": .7}
            else:
                self.earmap.pop(self.devkey, None)
            self.load_ear()
            self.touch("ear", "params")
        elif cmd == "bind":
            if a.get("scene"):
                self.bind[self.devkey] = a["scene"]
            else:
                self.bind.pop(self.devkey, None)
            self.touch("bind")
        elif cmd == "output":
            if a["name"] in (self.known or ()):
                self.opt["output"] = a["name"]
                self.out = a["name"]
                self.claim = True
                self.hist = [h for h in self.hist if h != a["name"]] + [a["name"]]
                self.touch("options", "devices")
                self.kick(0)
        elif cmd == "volume":
            v = max(0, min(150, float(a["v"])))
            self.put_vol(SINK if self.opt["enabled"] else self.out, v)
        elif cmd == "mute":
            pactl("set-sink-mute", SINK if self.opt["enabled"] else self.out, "1" if a["on"] else "0", cb=lambda _o: None)
        elif cmd == "app_volume":
            pactl("set-sink-input-volume", str(int(a["id"])), f"{max(0, min(150, float(a['v']))):.0f}%", cb=lambda _o: None)
        elif cmd == "app_mute":
            pactl("set-sink-input-mute", str(int(a["id"])), "1" if a["on"] else "0", cb=lambda _o: None)
        elif cmd == "app_direct":
            s = set(self.opt["direct"])
            (s.add if a["on"] else s.discard)(a["name"])
            self.moves.clear()
            self.opt["direct"] = sorted(s)
            self.touch("options")
            self.kick(0)
        elif cmd == "headphone":
            if a.get("filters"):
                self.hpmap[self.devkey] = {"name": a["name"], "pre": float(a["pre"]), "f": [[float(x) for x in f[:4]] for f in a["filters"][:10]], "on": 1, "amt": 1}
            else:
                self.hpmap.pop(self.devkey, None)
            self.load_hp()
            self.touch("headphone")
        elif cmd == "ir":
            if a.get("path"):
                self.load_ir(a["path"])
            else:
                self.ir = ""
                self.set({"conv.on": 0})
                self.touch("ir")
        elif cmd == "option":
            k, v = a["key"], a["value"]
            if k not in OPTS or not isinstance(v, type(OPTS[k])) or k == "colors" and not palettes.valid(v):
                raise ValueError(k)
            self.opt[k] = v
            if k == "enabled":
                if v:
                    self.start()
                else:
                    self.release()
                    self.kick(200)
            elif k == "mic_on":
                if v:
                    self.mic_start()
                else:
                    self.mic_stop()
                    self.kick(200)
                self.touch("mic")
            elif k == "appscenes":
                self.auto_skip = ""
                self.kick(0)
            elif k == "lang":
                set_lang(v)
                self.touch("labels")
            elif k == "spout":
                self.eng.set("sp.out", 0 if self.kind() == "headphones" else 1)
                self.touch("device")
            elif k == "autostart":
                self.autostart(v)
            elif k in ("second_on", "second", "second_delay"):
                self.sec, self.sec_err = self.sec if k != "second_delay" else "-", 0
                self.kick(0)
            elif k == "second_vol":
                self.second_vol()
            elif k in ("duck", "duck_to"):
                self.kick(0)
            elif k == "bt_battery":
                self.touch("devices", "device")
            elif k in ("palette", "colors"):
                self.touch("colors")
            self.touch("options")
        elif cmd in ("undo", "redo"):
            self.step(cmd == "undo")
        elif cmd == "compare":
            self.compare(a["on"])
        elif cmd == "sleep":
            self.sleep(max(0, min(720, float(a["min"]))))
        elif cmd == "mic_input":
            if a["name"] in [s["name"] for s in self.sources]:
                self.opt["mic_input"] = self.min = a["name"]
                if self.opt["mic_on"]:
                    self.mic_start()
                else:
                    pactl("set-default-source", a["name"], cb=lambda _o: self.kick(0))
                self.touch("options", "mic")
        elif cmd == "mic_test":
            self.mic_test()
        elif cmd == "shell":
            self.shell = bool(a["on"])
        elif cmd == "test":
            self.test(TESTS[self.space] if a.get("ch") == "all" else [] if a.get("ch") is None else [int(a["ch"])])
        elif cmd == "export":
            return self.dump()
        elif cmd == "import":
            if not isinstance(a.get("data"), dict) or "params" not in a["data"]:
                raise ValueError(tr("Это не файл настроек Auralis"))
            self.restore(a["data"])
            for k, v in self.par.items():
                self.eng.set(k, v)
            self.load_hp()
            self.load_ear()
            self.touch(*[k for k in self.state() if k != "version"])
        elif cmd == "reset":
            self.par = {k: v[3] for k, v in PARAMS.items()}
            for k, v in self.par.items():
                self.eng.set(k, v)
            self.user_eq, self.user_scenes, self.bind, self.hpmap, self.earmap, self.ir = {}, {}, {}, {}, {}, ""
            keep = {k: self.opt[k] for k in ("lang", "palette", "colors", "theme", "welcome", "autostart", "mini")}
            self.auto = None
            if self.opt["mic_on"]:
                self.mic_stop()
            self.opt = dict(OPTS) | {"direct": [], "appscenes": {}} | keep
            self.space = "3d"
            self.apply_scene("pure")
            self.touch(*[k for k in self.state() if k != "version"])
        elif cmd == "diag":
            return self.diag()
        elif cmd == "quit":
            self.bye()
        else:
            raise ValueError(cmd)
        return {}

    def bye(self):
        """Закрыться совсем: сначала предупреждаем окно и виджет, чтобы их запросы не подняли службу заново, потом возвращаем звук устройству."""
        self.conn.emit_signal(None, PATH, IFACE, "Changed", GLib.Variant("(s)", ('{"quit": true}',)))
        GLib.timeout_add(250, quit_service)

    def autostart(self, on):
        if os.environ.get("AURALIS_TEST"):
            return
        try:
            subprocess.Popen(["systemctl", "--user", "--quiet", "enable" if on else "disable", "auralis.service"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            log("systemctl:", e)

    def test(self, chans):
        """Проверка колонок по одной. Звук рождается в самом движке, прочая музыка на это время стихает."""
        if self.test_t:
            GLib.source_remove(self.test_t)
            self.test_t = 0
        order = [c for c in chans if c in TESTS[self.space]]
        if not order or self.eng.state() < 1:
            return self.test_end()
        # устройство без музыки спит: будим его тишиной
        try:
            subprocess.Popen(["timeout", str(len(order) * TEST_MS / 1000 + 1.2), "pacat", "-d", SINK, "--client-name=auralis-test", "--property=node.name=auralis-test",
                              "--latency-msec=60", "--format=s16le", "--channels=2", "--rate=48000", "/dev/zero"], env=ENV, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        except OSError as e:
            log("pacat:", e)
        space = self.space

        def step():
            if not order or self.space != space:
                self.test_t = 0
                self.test_end()
                return False
            self.testch = order.pop(0)
            self.eng.test(self.testch)
            self.touch("testch")
            self.test_t = GLib.timeout_add(TEST_MS, step)
            return False
        self.test_t = GLib.timeout_add(250, step)

    def test_end(self):
        self.eng.test(-1)
        if self.testch >= 0:
            self.testch = -1
            self.touch("testch")

    def diag(self):
        hide = lambda s: re.sub(r"([0-9A-Fa-f]{2}[:_]){5}[0-9A-Fa-f]{2}", "XX_XX", s)      # noqa: E731 - адреса Bluetooth в отчёт не попадают
        m = self.eng.meters()
        return {"service": VERSION, "pipewire": pw_version(), "engine": self.eng.state(), "space": self.space, "dropouts": self.eng.dropouts(), "mic": self.eng.mic_state(), "mic_engine": self.eng.mic_info(), "mic_test": self.micres, "autoscene": bool(self.auto), "cpu": round(m[8] * 100, 1), "kind": self.kind(),
                "outputs": [hide(s["name"]) + (" *" if s["name"] == self.out else "") for s in self.sinks], "volume": round(self.vol),
                "on": sorted(k for k, v in self.par.items() if k.endswith(".on") and v and k != "ear.on"), "second": self.eng.second_info(), "boost": self.par["boost"], "log": [hide(x) for x in list(LOG)[-40:]]}


LOOP = GLib.MainLoop()
RECORD = ("scene", "eq", "space", "eq_save", "eq_delete", "scene_save", "scene_delete", "scene_import", "eq_put", "bind", "headphone", "ir", "reset", "import")          # что можно отменить
SVC = None


def quit_service(*_a):
    if SVC:
        if SVC._save_t:
            SVC.save()
        for i, x in SVC.ducked.items():
            pactl("set-sink-input-volume", str(i), f"{x['was']:.0f}%")
        if SVC.ducked:
            SVC.ducked = {}
            SVC.save()
        if SVC.opt["mic_on"]:
            SVC.mic_stop()
        if SVC.opt["enabled"]:
            SVC.release()
    LOOP.quit()
    return False


def on_call(_conn, _sender, _path, _iface, method, args, inv):
    try:
        if method == "GetFrame":
            n = max(4, min(256, args.unpack()[0]))
            m = SVC.eng.meters()
            sp = SVC.eng.spectrum(n) if m[9] else bytes(n)
            inv.return_value(GLib.Variant("(ayad)", (sp, m)))
        elif method == "Set":
            v = args.unpack()[0]
            if any(k in P.SCENE_KEYS for k in v):
                SVC.manual()
            was = SVC.moment()
            SVC.set(v)
            SVC.remember(was, tuple(sorted(v)))
            inv.return_value(None)
        elif method == "Action":
            n = args.unpack()[0]
            was = SVC.moment()
            SVC.action(n)
            if n != "undo":
                SVC.remember(was, n if n.startswith("boost") else None)
            inv.return_value(None)
        elif method == "GetState":
            inv.return_value(GLib.Variant("(s)", (json.dumps(SVC.state(), ensure_ascii=False),)))
        elif method == "Call":
            c, a = args.unpack()
            was = SVC.moment(c in ("reset", "import")) if c in RECORD else None
            r = SVC.call(c, json.loads(a or "{}"))
            if was:
                SVC.remember(was, None)
            inv.return_value(GLib.Variant("(s)", (json.dumps(r, ensure_ascii=False),)))
    except Exception as e:                                                                 # noqa: BLE001
        log(method, "ошибка:", repr(e))
        inv.return_dbus_error(APP_ID + ".Error", tr(str(e)))


def main():
    def bus(conn, _name):
        global SVC
        SVC = Service(conn)
        conn.register_object_with_closures2(PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], on_call, None, None)

    def lost(_c, name):
        log("служба уже работает или нет D-Bus:", name)
        LOOP.quit()
    Gio.bus_own_name(Gio.BusType.SESSION, BUS, Gio.BusNameOwnerFlags.DO_NOT_QUEUE, bus, None, lost)
    for s in (signal.SIGTERM, signal.SIGINT):
        GLibUnix.signal_add(GLib.PRIORITY_HIGH, s, quit_service)
    LOOP.run()


if __name__ == "__main__":
    main()
