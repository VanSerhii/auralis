# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
"""Общее для большого окна и мини-окна: такт рисования, подсказки, клавиши, кнопки сравнения, отмены и таймера сна."""
from gi.repository import Adw, Gdk, GLib, Gtk

from . import draw as D
from .i18n import tr

V, H = Gtk.Orientation.VERTICAL, Gtk.Orientation.HORIZONTAL
SLEEP = (15, 30, 45, 60, 90)


class Live:
    """Примесь к Adw.ApplicationWindow."""

    def setup(self, app, cl):
        self.app, self.cl, self.beat = app, cl, None
        self.toasts = Adw.ToastOverlay()
        self.set_content(self.toasts)
        self.pulse(D.PAL["fx"])
        self.connect("unrealize", self.unpulse)
        self.stale = False                          # окно уже заменяется другим: обновлять его нечем и незачем
        self.connect("close-request", lambda *_: self.leave() or False)
        self.shortcut("<Control>p", lambda: cl.set("power", 0 if cl.p("power") > .5 else 1))
        self.shortcut("<Control>m", lambda: app.show(not app.mini))
        self.shortcut("<Control><Shift>q", lambda: cl.call("quit"))
        for k, c in (("<Control>z", "undo"), ("<Control><Shift>z", "redo")):
            self.shortcut(k, lambda c=c: cl.call(c), text=False)

    def leave(self):
        while self.hs:
            self.cl.disconnect(self.hs.pop())

    def finish(self):
        """Убрать окно совсем. close() не годится: окно, которое ещё не показывали, он не закрывает."""
        self.leave()
        self.unpulse()
        self.destroy()

    def pulse(self, live):
        """С эффектами окно живёт в такт кадрам экрана, без них хватает восьми раз в секунду: столько нужно индикаторам уровня."""
        if self.beat:
            self.beat()

        def slow():
            if not self.is_suspended():
                self.cl.tick(GLib.get_monotonic_time() / 1e6)
            return True

        def frame(_w, fc):
            if not self.is_suspended():
                self.cl.tick(fc.get_frame_time() / 1e6)
            return True
        if live:
            i = self.add_tick_callback(frame)
            self.beat = lambda: self.remove_tick_callback(i)
        else:
            i = GLib.timeout_add(125, slow)
            self.beat = lambda: GLib.source_remove(i)

    def unpulse(self, *_a):
        if self.beat:
            self.beat()
            self.beat = None

    def shortcut(self, key, fn, text=True):
        """text=False - не перехватывать, пока человек печатает: там у сочетания своё значение."""
        def run(*_a):
            if not text and isinstance(self.get_focus(), (Gtk.Text, Gtk.TextView)):
                return False
            fn()
            return True
        c = Gtk.ShortcutController(scope=Gtk.ShortcutScope.GLOBAL)
        c.add_shortcut(Gtk.Shortcut.new(Gtk.ShortcutTrigger.parse_string(key), Gtk.CallbackAction.new(run)))
        self.add_controller(c)

    def toast(self, t, undo=False):
        a = Adw.Toast(title=GLib.markup_escape_text(t), timeout=8 if undo else 4)
        if undo:
            a.set_button_label(tr("Отменить"))
            a.connect("button-clicked", lambda *_: self.cl.call("undo"))
        self.toasts.add_toast(a)


def watch(w, cl, fn):
    """Обновлять кнопку, пока она на экране."""
    h = []
    w.connect("map", lambda *_: (h.append(cl.connect("changed", lambda _c, k: fn(k))), cl.online and fn(set(cl.s))))
    w.connect("unmap", lambda *_: h and cl.disconnect(h.pop()))


class Undo(Gtk.Box):
    """Две кнопки: вернуть как было и повторить. Повтор появляется, только когда есть что повторять."""

    def __init__(self, cl):
        super().__init__(spacing=2)
        self.b = []
        for cmd, icon, t in (("undo", "auralis-undo-symbolic", tr("Вернуть как было (Ctrl+Z)")), ("redo", "auralis-redo-symbolic", tr("Повторить (Ctrl+Shift+Z)"))):
            b = Gtk.Button(icon_name=icon, tooltip_text=t, css_classes=["flat", "circular", "image-button"], valign=Gtk.Align.CENTER, sensitive=False)
            b.update_property([Gtk.AccessibleProperty.LABEL], [t])
            b.connect("clicked", lambda _b, c=cmd: cl.call(c))
            self.b.append(b)
            self.append(b)

        def sync(keys):
            if "undo" in keys:
                u, r = cl.s["undo"]
                self.b[0].set_sensitive(u > 0)
                self.b[1].set_visible(r > 0)
                self.b[1].set_sensitive(True)
        self.b[1].set_visible(False)
        watch(self, cl, sync)


class Sleep(Gtk.MenuButton):
    """Таймер сна: в назначенное время звук плавно стихает, плееры встают на паузу."""

    def __init__(self, cl):
        self.cl, self.end, self.tk = cl, 0, 0
        self.text = Gtk.Label(visible=False, css_classes=["au-num"])
        c = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        c.append(Gtk.Image(icon_name="auralis-timer-symbolic"))
        c.append(self.text)
        super().__init__(child=c, tooltip_text=tr("Таймер сна"), css_classes=["flat", "au-sleep"], valign=Gtk.Align.CENTER)
        for k in ("image-button", "circular"):                # та же форма, что у соседних кнопок, при любом оформлении системы
            self.get_first_child().add_css_class(k)
        self.update_property([Gtk.AccessibleProperty.LABEL], [tr("Таймер сна")])
        self.pop = Gtk.Popover()
        self.set_popover(self.pop)
        self.pop.connect("show", self.fill)
        watch(self, cl, self.sync)
        self.connect("unmap", lambda *_: self.stop())

    def fill(self, *_a):
        b = Gtk.Box(orientation=V, spacing=10, margin_top=8, margin_bottom=8, margin_start=8, margin_end=8)
        t = Gtk.Label(label=tr("Таймер сна"), xalign=0, css_classes=["au-h"])
        d = Gtk.Label(label=tr("Музыка плавно стихнет за последнюю минуту и встанет на паузу."), xalign=0, wrap=True, max_width_chars=30, css_classes=["au-soft"])
        g = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)
        cur = (self.cl.s.get("sleep") or {}).get("min")
        for i, m in enumerate(SLEEP + (120,)):
            q = Gtk.ToggleButton(label=f"{m} {tr('мин')}", active=m == cur, css_classes=["au-pill"])
            q.connect("clicked", lambda _b, m=m: self.go(m))
            g.attach(q, i % 3, i // 3, 1, 1)
        for w in (t, d, g):
            b.append(w)
        if cur:
            q = Gtk.Button(label=tr("Выключить таймер"), css_classes=["au-pill"])
            q.connect("clicked", lambda *_: self.go(0))
            b.append(q)
        self.pop.set_child(b)

    def go(self, m):
        self.pop.popdown()
        self.cl.call("sleep", min=m)

    def stop(self):
        if self.tk:
            GLib.source_remove(self.tk)
            self.tk = 0

    def sync(self, keys):
        if "sleep" not in keys:
            return
        s = self.cl.s["sleep"]
        self.end = self.cl.at["sleep"] + s["left"] if s else 0
        self.stop()
        self.tick()
        if s:
            self.tk = GLib.timeout_add_seconds(1, self.tick)

    def tick(self):
        left = self.end - self.cl.clock() if self.end else 0
        self.text.set_visible(left > 0)
        if left > 0:
            t = f"{-int(-left // 60)} {tr('мин')}" if left > 60 else f"0:{int(left):02d}"
            if t != self.text.get_label():
                self.text.set_label(t)
        (self.add_css_class if left > 0 else self.remove_css_class)("on")
        return True


def compare(cl, label):
    """Пока кнопка нажата, звучит исходный звук на той же громкости."""
    c = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
    c.append(Gtk.Image(icon_name="auralis-compare-symbolic"))
    if label:
        c.append(label)
    b = Gtk.Button(css_classes=["au-pill", "flat"], child=c, valign=Gtk.Align.CENTER, tooltip_text=tr("Пока кнопка нажата, звучит исходный звук. Громкость та же, поэтому сравнение честное"))
    b.update_property([Gtk.AccessibleProperty.LABEL], [tr("Удерживайте: было")])
    held = [False]

    def put(on):
        if on != held[0]:
            held[0] = on
            cl.call("compare", on=on)
    g = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
    g.connect("pressed", lambda *_: put(True))
    for s in ("released", "cancel", "unpaired-release"):
        g.connect(s, lambda *_: put(False))
    k = Gtk.EventControllerKey()                    # с клавиатуры: пробел или Enter, пока нажаты
    k.connect("key-pressed", lambda _c, v, *_a: v in (Gdk.KEY_space, Gdk.KEY_Return) and (put(True) or True))
    k.connect("key-released", lambda *_: put(False))
    b.add_controller(g)
    b.add_controller(k)
    b.connect("unmap", lambda *_: put(False))
    watch(b, cl, lambda keys: "params" in keys and b.set_sensitive(cl.p("power") > .5))
    return b
