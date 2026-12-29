# SPDX-License-Identifier: GPL-3.0-only
"""Связь окна со службой: состояние, команды и поток данных для живых графиков."""
import ctypes as C
import json
import time

from gi.repository import Gio, GLib, GObject

from . import BUS, IFACE, PATH
from .engine import METERS, lib
from .i18n import tr

BANDS = 96


class Client(GObject.Object):
    __gsignals__ = {"changed": (GObject.SignalFlags.RUN_FIRST, None, (object,)), "failed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
                    "online": (GObject.SignalFlags.RUN_FIRST, None, (bool,)), "quit": (GObject.SignalFlags.RUN_FIRST, None, ())}

    def __init__(self):
        super().__init__()
        self.s, self.at = {}, {}                       # состояние службы; когда пришла каждая его часть
        self.online = False
        self._q, self._qt, self._hold = {}, 0, {}
        self.raw, self.bands, self.peaks = bytes(BANDS), (C.c_float * BANDS)(), (C.c_float * BANDS)()
        self.live, self.ver, self.micview = set(), 0, False       # видимые рисунки; номер версии настроек; открыта ли страница микрофона
        self.m = dict.fromkeys(METERS, 0.0)
        self._busy, self._last, self.t, self.frames = False, 0, 0.0, 0
        self.mic = [(0.0, 0.0, 0.0)] * 160            # последние секунды микрофона: до, после, речь
        self.quiet = 0.0                              # сколько секунд подряд тишина
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.bus.signal_subscribe(BUS, IFACE, "Changed", PATH, None, Gio.DBusSignalFlags.NONE, self._changed)
        Gio.bus_watch_name_on_connection(self.bus, BUS, Gio.BusNameWatcherFlags.AUTO_START, lambda *_: self._up(), lambda *_: self._down())

    # ───────── состояние ─────────
    def _up(self):
        def done(c, res):
            try:
                self.s = json.loads(c.call_finish(res).unpack()[0])
                self.at = dict.fromkeys(self.s, self.clock())
                self.ver += 1
            except GLib.Error as e:
                self.emit("failed", e.message)
                return
            self.online = True
            self.emit("online", True)
            self.emit("changed", set(self.s))
        self.bus.call(BUS, PATH, IFACE, "GetState", None, None, 0, 8000, None, done)

    def _down(self):
        self.online = False
        self.m = dict.fromkeys(METERS, 0.0)
        self.raw = bytes(BANDS)
        self.emit("online", False)

    def _changed(self, _c, _s, _p, _i, _n, args):
        if not self.online:
            return
        d = json.loads(args.unpack()[0])
        if d.get("quit"):
            self.online = False
            self.emit("quit")
            return
        if "params" in d:
            now = time.monotonic()
            for k, (v, t) in list(self._hold.items()):
                if now - t < .35:
                    d["params"][k] = v              # пользователь ещё крутит ручку - не дёргаем её эхом
                else:
                    del self._hold[k]
        self.s.update(d)
        self.at.update(dict.fromkeys(d, self.clock()))
        self.ver += 1
        self.emit("changed", set(d))

    @staticmethod
    def clock():
        return time.clock_gettime(time.CLOCK_BOOTTIME)        # идёт и во сне компьютера, как у службы

    def title(self):
        """Что сейчас звучит: сцена, своя настройка или исходный звук."""
        s = self.s
        if self.p("power") <= .5:
            return tr("Обработка выключена")
        if s.get("compare"):
            return tr("Исходный звук")
        x = next((x for x in s["scenes"] if x["id"] == s["scene"]), None)
        return tr("Моя настройка") if not x else x["name"] if x["user"] else tr(x["name"])

    def p(self, k):
        return self.s.get("params", {}).get(k, 0.0)

    def opt(self, k):
        return self.s.get("options", {}).get(k)

    def fx(self, k="effects"):
        """Показывать ли эффекты сейчас: их выключает человек или экономия от батареи."""
        return bool(self.s.get("options", {}).get(k, True)) and not (self.s.get("save") or {}).get("on")

    # ───────── команды ─────────
    def set(self, k, v):
        self.setm({k: v})

    def setm(self, d):
        if not self.online:
            return
        now = time.monotonic()
        self.ver += 1
        for k, v in d.items():
            self.s["params"][k] = float(v)
            self._q[k] = float(v)
            self._hold[k] = (float(v), now)
        if not self._qt:
            self._qt = GLib.timeout_add(12, self._flush)

    def _flush(self):
        self._qt = 0
        q, self._q = self._q, {}
        self.bus.call(BUS, PATH, IFACE, "Set", GLib.Variant("(a{sd})", (q,)), None, 0, 3000, None, None)
        return False

    def call(self, cmd, cb=None, **a):
        def done(c, res):
            try:
                r = json.loads(c.call_finish(res).unpack()[0])
            except GLib.Error as e:
                Gio.DBusError.strip_remote_error(e)
                self.emit("failed", e.message)
                return
            if cb:
                cb(r)
        if cmd in ("scene", "eq", "space", "headphone", "import", "reset", "undo", "redo"):
            self._hold.clear()
        self.bus.call(BUS, PATH, IFACE, "Call", GLib.Variant("(ss)", (cmd, json.dumps(a))), None, 0, 8000, None, done)

    def option(self, key, value):
        self.s["options"][key] = value
        self.ver += 1
        self.call("option", key=key, value=value)

    # ───────── кадры ─────────
    def tick(self, now):
        """Вызывается на каждый кадр экрана: запрашивает свежий спектр и плавно ведёт к нему столбики."""
        dt = min(.1, max(.001, now - self.t))
        self.t = now
        if self.online and not self._busy and now - self._last > (.12 if not self.fx() else .028 if self.quiet < 3 or self.micview and self.m["mic_on"] else .2):
            self._busy, self._last = True, now
            self.bus.call(BUS, PATH, IFACE, "GetFrame", GLib.Variant("(u)", (BANDS,)), None, 0, 1000, None, self._frame)
        top = lib.au_follow(self.raw, self.bands, self.peaks, BANDS, dt)
        self.quiet = 0.0 if top > .01 else self.quiet + dt
        for w in tuple(self.live):
            w.frame(now)

    def _frame(self, c, res):
        self._busy = False
        try:
            r = c.call_finish(res)
            sp, me = r.get_child_value(0).get_data_as_bytes().get_data(), r.get_child_value(1).unpack()
        except GLib.Error:
            return
        self.frames += 1
        if len(sp) == BANDS:
            self.raw = sp
        self.m = dict(zip(METERS, me))
        self.mic = self.mic[1:] + [(self.m["mic_in"], self.m["mic_out"], self.m["mic_vad"])]
