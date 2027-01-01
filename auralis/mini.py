# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
"""Мини-окно: живая картина, усиление, громкость и сцены - в углу экрана, поверх других окон."""
from gi.repository import Adw, Gtk, Pango

from . import MINI
from . import draw as D
from .base import H, Live, Sleep, Undo, V, compare
from .i18n import tr
from .pages import box, btn, lbl


class Mini(Live, Adw.ApplicationWindow):
    def __init__(self, app, cl, _page=None):
        super().__init__(application=app, title=MINI, default_width=372, resizable=False)
        self.add_css_class("au")                            # именно добавить: иначе пропадут скругление углов и тень окна
        self.add_css_class("au-mini")
        self.hs = [cl.connect("changed", lambda _c, k: self.sync(k)), cl.connect("failed", lambda _c, m: self.toast(m)), cl.connect("online", lambda _c, on: self.body.set_sensitive(on))]
        self.setup(app, cl)
        self._lock, self.cards = False, {}
        self.pin = Gtk.ToggleButton(icon_name="auralis-pin-symbolic", css_classes=["flat", "circular", "image-button"], valign=Gtk.Align.CENTER, tooltip_text=tr("Держать поверх других окон. Нужен включённый виджет GNOME"))
        self.pin.connect("toggled", lambda b: self._lock or cl.option("mini_top", b.get_active()))
        hb = Adw.HeaderBar(show_title=False)
        hb.pack_start(btn("", lambda *_: app.show(False), "flat", "circular", icon="auralis-expand-symbolic", tip=tr("Большое окно (Ctrl+M)"), valign=Gtk.Align.CENTER))
        hb.pack_start(self.pin)
        hb.pack_end(Sleep(cl))
        hb.pack_end(Undo(cl))

        ov = Gtk.Overlay(css_classes=["au-hero"], overflow=Gtk.Overflow.HIDDEN)
        vis = D.Visual(cl, clear=136, low=148, h=176, hexpand=True)
        ov.set_child(vis)
        D.turn(ov, vis)
        self.power = Gtk.Button(child=D.PowerOrb(cl), css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, tooltip_text=tr("Включить или выключить обработку"))
        self.power.connect("clicked", lambda _b: cl.set("power", 0 if cl.p("power") > .5 else 1))
        self.t1, self.t2 = lbl("", "au-h", ellipsize=Pango.EllipsizeMode.END, max_width_chars=13), lbl("", "au-soft", "caption", ellipsize=Pango.EllipsizeMode.END, max_width_chars=14)
        ov.add_overlay(box(H, 2, self.power, box(V, 0, self.t1, self.t2, valign=Gtk.Align.CENTER), valign=Gtk.Align.START, halign=Gtk.Align.START, margin_top=8, margin_start=6))
        self.boost = D.Dial("", 0, 12, 0, lambda v: f"+{v:.1f}" if v > .04 else "0", size=126, big=True)
        self.boost.sub = lambda _v: tr("усиление")
        self.boost.set_tooltip_text(tr("Усиление громкости. Тяните вверх, двойной щелчок сбрасывает"))
        self.boost.connect("moved", lambda _d, v: cl.set("boost", v))
        self.boost.set_halign(Gtk.Align.END)
        self.boost.set_valign(Gtk.Align.CENTER)
        self.boost.set_margin_end(12)
        ov.add_overlay(self.boost)

        self.vol = Gtk.Scale.new_with_range(H, 0, 150, 1)
        self.vol.set_hexpand(True)
        self.vol.add_css_class("au-vol")
        self.vol.connect("change-value", lambda _s, _t, v: cl.call("volume", v=v) and False)
        self.vol.update_property([Gtk.AccessibleProperty.LABEL], [tr("Громкость")])
        self.muteb = btn("", lambda _b: cl.call("mute", on=not cl.s["volume"]["mute"]), "flat", "circular", icon="auralis-speaker-symbolic", tip=tr("Выключить звук"))
        self.voll = lbl("", "au-num", "heading", width_chars=5)
        self.spaces = {}
        sp = box(H, 6, homogeneous=True)
        for k, n in (("off", tr("Стерео")), ("3d", "3D"), ("51", "5.1"), ("71", "7.1")):
            b = self.spaces[k] = Gtk.ToggleButton(label=n, css_classes=["au-chip", "flat"])
            b.connect("clicked", lambda _b, k=k: (cl.call("space", mode=k), self.marks()))
            sp.append(b)
        self.grid = Gtk.Grid(column_spacing=6, row_spacing=6, column_homogeneous=True)
        self.body = box(V, 10, ov, box(H, 4, self.muteb, self.vol, self.voll, compare(cl, None)), sp, self.grid, margin_start=12, margin_end=12, margin_bottom=14)
        tv = Adw.ToolbarView(content=self.body)
        tv.add_top_bar(hb)
        self.toasts.set_child(tv)
        if cl.online:
            self.sync(set(cl.s))

    def marks(self):
        s = self.cl.s
        for k, b in self.spaces.items():
            b.set_active(k == s["space"])
        for k, b in self.cards.items():
            b.set_active(k == s["scene"])

    def card(self, x):
        n = x["name"] if x["user"] else tr(x["name"])
        b = Gtk.ToggleButton(css_classes=["au-chip", "flat"], tooltip_text=n, child=box(V, 3, Gtk.Image(icon_name=x["icon"], pixel_size=20), lbl(n, "caption", x=.5, ellipsize=Pango.EllipsizeMode.END, max_width_chars=9)))
        b.connect("clicked", lambda *_: (self.cl.call("scene", id=x["id"]), self.marks()))
        return b

    def sync(self, keys):
        cl, s = self.cl, self.cl.s
        self.stale = self.stale or bool(keys & {"options", "colors", "save"}) and self.app.appearance(s)
        if self.stale:
            return
        if keys & {"scenes", "labels"}:
            while c := self.grid.get_first_child():
                self.grid.remove(c)
            self.cards = {}
            for i, x in enumerate(s["scenes"][:12]):
                b = self.cards[x["id"]] = self.card(x)
                self.grid.attach(b, i % 4, i // 4, 1, 1)
        if keys & {"scenes", "scene", "space"}:
            self.marks()
        if keys & {"scene", "scenes", "device", "params", "compare"}:
            self.t1.set_label(cl.title())
            self.t2.set_label(s["device"]["name"] or tr("нет устройства вывода"))
        if "params" in keys and cl.p("boost") != self.boost.v:
            self.boost.set(cl.p("boost"))
        if "volume" in keys:
            v = s["volume"]
            self.vol.set_value(v["v"])
            self.voll.set_label(f"{v['v']} %")
            self.muteb.set_icon_name("auralis-mute-symbolic" if v["mute"] else "auralis-speaker-symbolic")
        if "options" in keys:
            self._lock = True
            self.pin.set_active(s["options"]["mini_top"])
            self._lock = False
