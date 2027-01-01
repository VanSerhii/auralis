# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
"""Страницы окна Auralis."""
import json
import os

from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango

from . import AUTHOR_URL, EXT_UUID, NAME, URL, VERSION
from . import draw as D
from . import hotkeys as K
from . import palettes
from . import presets as P
from .base import compare
from .i18n import NAMES, tr

V, H = Gtk.Orientation.VERTICAL, Gtk.Orientation.HORIZONTAL


def lbl(t="", *css, wrap=False, x=0.0, **kw):
    la = Gtk.Label(label=t, xalign=x, css_classes=list(css), wrap=wrap, **kw)
    if wrap:
        la.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    return la


def box(o=V, sp=0, *kids, css=(), **kw):
    b = Gtk.Box(orientation=o, spacing=sp, css_classes=list(css), **kw)
    for k in kids:
        b.append(k)
    return b


def btn(t, cb, *css, icon=None, tip=None, **kw):
    b = Gtk.Button(css_classes=list(css), **kw)
    if icon and t:
        b.set_child(box(H, 8, Gtk.Image(icon_name=icon), Gtk.Label(label=t), halign=Gtk.Align.CENTER))
    elif icon:
        b.set_icon_name(icon)
    else:
        b.set_label(t)
    if tip or (icon and not t):
        b.set_tooltip_text(tip)
        b.update_property([Gtk.AccessibleProperty.LABEL], [tip or t])
    b.connect("clicked", cb)
    return b


def clear(b):
    while (c := b.get_first_child()) is not None:
        b.remove(c)


def head(t, sub=None):
    b = box(V, 3, lbl(t, "au-h"), valign=Gtk.Align.CENTER)
    if sub:
        b.append(lbl(sub, "au-soft", wrap=True))
    return b


def ask_name(parent, title, text, cb):
    d = Adw.AlertDialog(heading=title, body=text)
    e = Gtk.Entry(placeholder_text=tr("Название"), activates_default=True, max_length=40)
    d.set_extra_child(e)
    d.add_response("no", tr("Отмена"))
    d.add_response("ok", tr("Сохранить"))
    d.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
    d.set_default_response("ok")
    d.set_response_enabled("ok", False)
    e.connect("changed", lambda _e: d.set_response_enabled("ok", bool(e.get_text().strip())))
    d.connect("response", lambda _d, r: r == "ok" and cb(e.get_text().strip()))
    d.present(parent)
    e.grab_focus()


class Page(Gtk.ScrolledWindow):
    title = icon = key = ""
    wide = 1180

    def __init__(self, win):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        self.win, self.cl = win, win.cl
        self.box = box(V, 18, margin_top=6, margin_bottom=28, margin_start=26, margin_end=26)
        self.set_child(Adw.Clamp(child=self.box, maximum_size=self.wide, tightening_threshold=900))
        self._lock = False
        self.build()

    def build(self):
        pass

    def sync(self, keys):
        pass

    def locked(self, fn):
        """Обновить элементы, не отправляя изменения обратно в службу."""
        self._lock = True
        fn()
        self._lock = False


class Skew(Gtk.Box):
    """Предупреждение: звук смещён балансом или сведён в моно. Это действует во всех режимах, поэтому видно не только у ручки."""

    def __init__(self, cl):
        super().__init__(spacing=12, css_classes=["au-card", "au-skew"], visible=False)
        self.cl = cl
        self.append(Gtk.Image(icon_name="dialog-warning-symbolic"))
        self.text = lbl("", wrap=True, hexpand=True)
        self.append(self.text)
        self.append(btn(tr("Выровнять"), lambda *_: cl.setm({"balance": 0, "mono": 0}) or cl.emit("changed", {"params"}), "au-pill", "suggested-action", valign=Gtk.Align.CENTER))

    def sync(self):
        b, mono, t = self.cl.p("balance"), self.cl.p("mono") > .5, []
        if abs(b) >= .03:
            t.append((tr("Звук смещён влево на {n} %") if b < 0 else tr("Звук смещён вправо на {n} %")).format(n=round(abs(b) * 100)) + ".")
        if mono:
            t.append(tr("Включено моно: левый и правый звучат одинаково."))
        self.text.set_label(" ".join(t))
        self.set_visible(bool(t))


def bat(v):
    """Заряд наушников для подписи."""
    return "" if v is None else tr("заряд {n} %").format(n=v)


def scene_save(win, sid, name):
    def got(data):
        def done(d, res):
            try:
                with open(d.save_finish(res).get_path(), "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=1)
                win.toast(tr("Сцена «{n}» сохранена в файл", n=name))
            except GLib.Error:
                pass
            except OSError as e:
                win.toast(str(e))
        Gtk.FileDialog(initial_name="".join(c if c.isalnum() or c in " -_" else "-" for c in name).strip() + ".auralis.json").save(win, None, done)
    win.cl.call("scene_export", cb=got, id=sid)


def scene_open(win):
    def done(d, res):
        try:
            p = d.open_finish(res).get_path()
            if os.path.getsize(p) > 200000:
                raise ValueError
            with open(p, encoding="utf-8") as f:
                win.cl.call("scene_import", cb=lambda r: win.toast(tr("Сцена «{n}» добавлена и включена", n=r["id"][2:]), undo=True), data=json.load(f))
        except GLib.Error:
            pass
        except (OSError, ValueError):
            win.toast(tr("Это не файл сцены Auralis"))
    Gtk.FileDialog().open(win, None, done)


class SceneCard(Gtk.ToggleButton):
    def __init__(self, page, s):
        super().__init__(css_classes=["au-scene", "flat"])
        self.sid = s["id"]
        ic = Gtk.CenterBox(css_classes=["au-disc"], valign=Gtk.Align.CENTER)
        ic.set_center_widget(Gtk.Image(icon_name=s["icon"], pixel_size=20))
        t = box(V, 1, lbl(tr(s["name"]) if not s["user"] else s["name"], "heading", ellipsize=Pango.EllipsizeMode.END), lbl(tr(s["text"]), "au-soft", "caption", ellipsize=Pango.EllipsizeMode.END, max_width_chars=20), valign=Gtk.Align.CENTER, hexpand=True)
        self.set_child(box(H, 12, ic, t))
        self.set_tooltip_text(tr(s["text"]))
        self.connect("clicked", lambda _b: page.cl.call("scene", id=self.sid))
        if s["user"]:
            self.set_tooltip_text(tr("Правая кнопка мыши - сохранить в файл или удалить"))
        g = Gtk.GestureClick(button=3)
        g.connect("pressed", lambda *_: self.menu(page, s))
        self.add_controller(g)

    def menu(self, page, s):
        b = box(V, 2)
        po = Gtk.Popover(child=b)
        for t, f in [(tr("Сохранить в файл…"), lambda: scene_save(page.win, s["id"], s["name"] if s["user"] else tr(s["name"])))] + ([(tr("Удалить"), lambda: page.del_scene(s))] if s["user"] else []):
            x = Gtk.Button(child=lbl(t), css_classes=["flat"])
            x.connect("clicked", lambda _b, f=f: (po.popdown(), f()))
            b.append(x)
        po.set_parent(self)
        po.connect("closed", lambda *_: GLib.idle_add(po.unparent))
        po.popup()


class Studio(Page):
    title, icon, key = "Студия", "auralis-studio-symbolic", "studio"

    def build(self):
        cl = self.cl
        ov = Gtk.Overlay(css_classes=["au-hero"], overflow=Gtk.Overflow.HIDDEN)
        self.vis = D.Visual(cl, clear=190, low=268, h=300, hexpand=True)
        ov.set_child(self.vis)
        D.turn(ov, self.vis)
        self.t1, self.t2 = lbl("", "au-title", ellipsize=Pango.EllipsizeMode.END), lbl("", "au-soft", ellipsize=Pango.EllipsizeMode.END)
        self.power = Gtk.Button(child=D.PowerOrb(cl), css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, tooltip_text=tr("Включить или выключить обработку"))
        self.power.connect("clicked", lambda _b: cl.set("power", 0 if cl.p("power") > .5 else 1))
        txt = box(V, 2, self.t1, self.t2, valign=Gtk.Align.CENTER, hexpand=True)
        left = box(H, 8, self.power, txt, valign=Gtk.Align.START, halign=Gtk.Align.START, margin_top=16, margin_start=16)
        ov.add_overlay(left)
        self.boost = D.Dial("", 0, 12, 0, lambda v: f"+{v:.1f}" if v > .04 else "0", size=178, big=True)
        self.boost.sub = lambda v: tr("громче в {x} раза", x=f"{2 ** (v / 10):.1f}".replace(".", tr(","))) if v > .04 else tr("усиление")
        self.boost.set_tooltip_text(tr("Усиление громкости. Тяните вверх, двойной щелчок сбрасывает"))
        self.boost.connect("moved", lambda _d, v: cl.set("boost", v))
        self.boost.set_valign(Gtk.Align.CENTER)
        self.boost.set_halign(Gtk.Align.END)
        self.boost.set_margin_end(26)
        ov.add_overlay(self.boost)
        self.vol = Gtk.Scale.new_with_range(H, 0, 150, 1)
        self.vol.set_size_request(230, -1)
        self.vol.add_css_class("au-vol")
        self.vol.connect("change-value", lambda _s, _t, v: cl.call("volume", v=v) and False)
        self.vol.update_property([Gtk.AccessibleProperty.LABEL], [tr("Громкость")])
        self.muteb = btn("", lambda _b: cl.call("mute", on=not cl.s["volume"]["mute"]), "flat", "circular", icon="auralis-speaker-symbolic", tip=tr("Выключить звук"))
        self.voll = lbl("", "au-num", "heading", width_chars=5)
        cmp_ = compare(cl, self.win.wide_only(Gtk.Label(label=tr("Удерживайте: было"))))
        low = box(H, 6, self.muteb, self.vol, self.voll, Gtk.Box(hexpand=True), cmp_, valign=Gtk.Align.END, margin_start=18, margin_end=18, margin_bottom=12)
        ov.add_overlay(low)
        self.box.append(ov)
        self.skew = Skew(cl)
        self.box.append(self.skew)

        add = btn(tr("Сохранить как сцену"), self.save_scene, "flat", "au-pill", icon="auralis-star-symbolic")
        self.box.append(box(H, 0, head(tr("Сцены")), Gtk.Box(hexpand=True), add))
        self.flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=10, row_spacing=10, min_children_per_line=2, max_children_per_line=4, homogeneous=True)
        self.box.append(self.flow)

        ch = D.Chain(cl)
        ch.connect("go", lambda _c, k: self.win.go(k))
        self.box.append(box(V, 14, head(tr("Путь звука")), ch, css=["au-card"]))
        lv = box(V, 12, head(tr("Уровни")), D.Levels(cl), css=["au-card"], hexpand=True)
        self.bal = D.Dial(tr("Баланс Л / П"), -1, 1, 0, lambda v: tr("центр") if abs(v) < .02 else (tr("Л") if v < 0 else tr("П")) + f" {abs(v) * 100:.0f}", zero=0)
        self.bal.connect("moved", lambda _d, v: cl.set("balance", 0 if abs(v) < .06 else v))
        self.pre = D.Dial("Pre-Amp", -20, 20, 0, lambda v: f"{v:+.1f}" if abs(v) > .04 else "0", zero=0)
        self.pre.connect("moved", lambda _d, v: cl.set("preamp", v))
        self.mono = Gtk.ToggleButton(label=tr("Моно"), css_classes=["au-pill"], halign=Gtk.Align.CENTER, tooltip_text=tr("Одинаковый звук в обоих ушах"))
        self.mono.connect("toggled", lambda b: self._lock or cl.set("mono", b.get_active()))
        bl = box(V, 14, head(tr("Баланс и предусиление")), box(H, 18, self.bal, self.pre, halign=Gtk.Align.CENTER), self.mono, css=["au-card"])
        self.box.append(self.win.duo(box(H, 16, lv, bl)))

    def save_scene(self, *_a):
        ask_name(self.win, tr("Новая сцена"), tr("Запомнит объём, эквалайзер, эффекты и усиление."), lambda n: self.cl.call("scene_save", name=n))

    def del_scene(self, s):
        d = Adw.AlertDialog(heading=tr("Удалить сцену «{n}»?", n=s["name"]))
        d.add_response("no", tr("Отмена"))
        d.add_response("ok", tr("Удалить"))
        d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda _d, r: r == "ok" and self.cl.call("scene_delete", id=s["id"], cb=lambda _r: self.win.toast(tr("Сцена удалена"), undo=True)))
        d.present(self.win)

    def sync(self, keys):
        s = self.cl.s
        if "scenes" in keys:
            self.flow.remove_all()
            self.cards = [SceneCard(self, x) for x in s["scenes"]]
            for c in self.cards:
                self.flow.append(c)
        if keys & {"scenes", "scene"}:
            for c in self.cards:
                c.set_active(c.sid == s["scene"])
        if keys & {"scene", "device", "params", "scenes", "auto", "compare", "duck"}:
            self.t1.set_label(self.cl.title())
            au = s.get("auto")
            self.t2.set_label(tr("та же громкость, без обработки") if s.get("compare") else " · ".join(x for x in (s["device"]["name"] or tr("нет устройства вывода"), bat(s["device"].get("bat"))) if x) + (" · " + tr("тише: идёт разговор") if s.get("duck") else "") + (" · " + tr("включила программа {a}", a=au["app"]) if au else ""))
        if "params" in keys:
            if self.cl.p("boost") != self.boost.v:
                self.boost.set(self.cl.p("boost"))
            self.bal.set(self.cl.p("balance"))
            self.skew.sync()
            self.pre.set(self.cl.p("preamp"))
            self.locked(lambda: self.mono.set_active(self.cl.p("mono") > .5))
        if "volume" in keys:
            v = s["volume"]
            self.vol.set_value(v["v"])
            self.voll.set_label(f"{v['v']} %")
            self.muteb.set_icon_name("auralis-mute-symbolic" if v["mute"] else "auralis-speaker-symbolic")


class Space(Page):
    title, icon, key = "Объёмный звук", "auralis-space-symbolic", "space"
    MODES = [("off", "Стерео", "Как записано"), ("3d", "3D Surround", "Объём из любой музыки"), ("51", "5.1 Spatial", "Кино: шесть каналов"), ("71", "7.1 Spatial", "Игры: восемь каналов")]

    def build(self):
        cl = self.cl
        self.mode = {}
        row = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=10, row_spacing=10, min_children_per_line=2, max_children_per_line=4, homogeneous=True)
        first = None
        for k, n, t in self.MODES:
            b = Gtk.ToggleButton(css_classes=["au-scene", "flat"], child=box(V, 2, lbl(tr(n), "heading", x=.5), lbl(tr(t), "au-soft", "caption", x=.5, ellipsize=Pango.EllipsizeMode.END)))
            if first:
                b.set_group(first)
            first = first or b
            b.connect("clicked", lambda _b, k=k: cl.call("space", mode=k))
            self.mode[k] = b
            row.append(b)
        self.box.append(row)
        self.skew = Skew(cl)
        self.box.append(self.skew)
        self.room = D.Room(cl)
        self.room.connect("test", lambda _r, ch: cl.call("test", ch=ch))
        self.hint = lbl("", "au-soft", "caption", x=.5, wrap=True, justify=Gtk.Justification.CENTER)
        self.check = btn(tr("Проверить колонки по очереди"), lambda *_: cl.call("test", ch=None if cl.s.get("testch", -1) >= 0 else "all"), "au-pill", icon="auralis-speaker-symbolic")
        self.check.set_halign(Gtk.Align.CENTER)
        left = box(V, 8, self.room, self.hint, self.check, css=["au-card"], hexpand=True)
        self.d = {}

        def dial(k, n, lo, hi, df, f, **kw):
            w = D.Dial(tr(n), lo, hi, df, f, **kw)
            w.connect("moved", lambda _d, v: cl.set(k, v))
            self.d[k] = w
            return w
        pc = lambda v: f"{v * 100:.0f} %"                                                    # noqa: E731
        g = Gtk.Grid(column_spacing=16, row_spacing=16, halign=Gtk.Align.CENTER)
        for i, w in enumerate((dial("sp.amt", "Сила объёма", 0, 1, .6, pc), dial("sp.room", "Комната", 0, 1, .25, pc), dial("sp.head", "Размер головы", .07, .11, .0875, lambda v: f"{v * 200:.1f} " + tr("см")), dial("sp.lfe", "Сабвуфер", 0, 2, 1, pc))):
            g.attach(w, i % 2, i // 2, 1, 1)
        self.out = Adw.ToggleGroup(homogeneous=True)
        for k, n in (("auto", "Авто"), ("headphones", "Наушники"), ("speakers", "Колонки")):
            self.out.add(Adw.Toggle(name=k, label=tr(n)))
        self.out.connect("notify::active-name", lambda t, _p: self._lock or cl.option("spout", t.get_active_name()))
        self.outl = lbl("", "au-soft", "caption", wrap=True, max_width_chars=34, width_chars=30)
        right = box(V, 16, head(tr("Настройка")), g, head(tr("Слушаю через")), self.out, self.outl, btn(tr("Вернуть расстановку"), self.reset, "au-pill"), css=["au-card"])
        right.set_size_request(290, -1)
        right.set_hexpand(False)
        self.box.append(self.win.duo(box(H, 16, left, right)))
        self.box.append(lbl(tr("«Размер головы» подгоняет задержку между ушами: крутите, пока звук спереди не станет чётким и не «выйдет» из головы."), "au-soft", wrap=True))

    def reset(self, *_a):
        self.cl.setm({"sp.f.az": 30, "sp.f.dist": 1, "sp.s.az": 110, "sp.s.dist": 1, "sp.c.dist": 1, "sp.amt": .6, "sp.room": .25, "sp.head": .0875, "sp.lfe": 1})
        self.sync({"params"})

    def sync(self, keys):
        s = self.cl.s
        if "space" in keys:
            self.mode[s["space"]].set_active(True)
        if keys & {"space", "testch"}:
            now = s.get("testch", -1)
            self.room.queue_draw()
            self.check.get_child().get_last_child().set_label(tr("Остановить проверку") if now >= 0 else tr("Проверить колонки по очереди"))
            side = s["space"] == "71"
            self.hint.set_label(tr("Звучит: {name}").format(name=tr({0: "левая", 1: "правая", 2: "центр", 3: "сабвуфер", 4: "левая задняя" if side else "левая боковая", 5: "правая задняя" if side else "правая боковая",
                                                                     6: "левая боковая", 7: "правая боковая"}[now])) if now >= 0 else {"off": tr("Щелчок по колонке - проверка звука. Выберите режим, и колонки встанут вокруг вас."), "3d": tr("Колонки можно двигать мышью. Щелчок по колонке - проверка звука."),
                                 "51": tr("Двигайте колонки мышью, щелчок - проверка звука. Фильмы и плееры видят многоканальное устройство."), "71": tr("Двигайте колонки мышью, щелчок - проверка звука. В игре выберите вывод 7.1.")}[s["space"]])
        if keys & {"params", "space"}:
            self.skew.sync()
            for k, w in self.d.items():
                w.set(self.cl.p(k))
                w.set_sensitive(s["space"] != "off" and (k != "sp.lfe" or s["space"] in ("51", "71")))
            self.room.queue_draw()
        if keys & {"options", "device"}:
            self.locked(lambda: self.out.set_active_name(s["options"]["spout"]))
            self.outl.set_label(tr("Сейчас: наушники. Каждое ухо получает свой сигнал с задержкой, как от настоящих колонок.") if s["device"]["kind"] == "headphones" else tr("Сейчас: колонки. Звук левой колонки гасится у правого уха и наоборот. Сядьте ровно посередине."))


class Eq(Page):
    title, icon, key = "Эквалайзер", "auralis-eq-symbolic", "eq"

    def build(self):
        cl = self.cl
        self.on = Gtk.Switch(valign=Gtk.Align.CENTER, tooltip_text=tr("Включить эквалайзер"))
        self.on.connect("notify::active", lambda w, _p: self._lock or cl.set("eq.on", w.get_active()))
        self.mode = Adw.ToggleGroup()
        self.mode.add(Adw.Toggle(name="0", label=tr("10 полос")))
        self.mode.add(Adw.Toggle(name="1", label=tr("31 полоса")))
        self.mode.connect("notify::active-name", lambda t, _p: self._lock or cl.set("eq.mode", int(t.get_active_name())))
        self.name = lbl("", "au-h", ellipsize=Pango.EllipsizeMode.END, hexpand=True)
        self.save = btn(tr("Сохранить"), lambda *_: ask_name(self.win, tr("Сохранить кривую"), tr("Она появится в группе «Мои»."), lambda n: cl.call("eq_save", name=n)), "au-pill", icon="auralis-star-symbolic")
        zero = btn(tr("Сбросить"), lambda *_: cl.call("eq", id="flat"), "au-pill", "flat")
        top = Adw.WrapBox(child_spacing=12, line_spacing=8, justify=Adw.JustifyMode.SPREAD)
        for w in (box(H, 12, self.on, self.name, hexpand=True), box(H, 8, zero, self.save), self.mode):
            top.append(w)
        self.graph = D.EqGraph(cl)
        self.pre = Gtk.Scale.new_with_range(H, -20, 20, .5)
        self.pre.set_hexpand(True)
        self.pre.add_mark(0, Gtk.PositionType.BOTTOM, None)
        self.pre.set_draw_value(True)
        self.pre.set_value_pos(Gtk.PositionType.RIGHT)
        self.pre.set_format_value_func(lambda _s, v: f"{v:+.1f} " + tr("дБ"))
        self.pre.connect("value-changed", lambda w: self._lock or cl.set("preamp", w.get_value()))
        self.auto = Gtk.CheckButton(label=tr("Запас от перегруза"), tooltip_text=tr("Немного убавляет вход, когда полосы подняты, чтобы звук оставался чистым"))
        self.auto.connect("toggled", lambda w: self._lock or cl.set("eq.auto", w.get_active()))
        self.box.append(box(V, 12, top, self.graph, box(H, 12, lbl("Pre-Amp", "heading"), self.pre, self.auto), css=["au-card"]))
        self.box.append(lbl(tr("Рисуйте кривую прямо на графике. Двойной щелчок обнуляет полосу, стрелки на клавиатуре меняют точно."), "au-soft", wrap=True))
        self.groups = box(V, 14)
        self.box.append(self.groups)
        self.chips = []

    def sync(self, keys):
        s, cl = self.cl.s, self.cl
        if "eqs" in keys:
            clear(self.groups)
            self.chips = []
            for g in ["Мои"] + P.EQ_GROUPS:
                items = [e for e in s["eqs"] if e["group"] == g]
                if not items:
                    continue
                f = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8, row_spacing=8, max_children_per_line=8, min_children_per_line=2, homogeneous=True)
                for e in items:
                    m = D.MiniCurve(e["gains"], w=110, h=28)
                    b = Gtk.ToggleButton(css_classes=["au-chip", "flat"], child=box(V, 3, m, lbl(tr(e["name"]) if g != "Мои" else e["name"], "caption-heading", x=.5, ellipsize=Pango.EllipsizeMode.END)))
                    b.eid, b.mini = e["id"], m
                    b.connect("clicked", lambda _b, i=e["id"]: cl.call("eq", id=i))
                    if g == "Мои":
                        q = Gtk.GestureClick(button=3)
                        q.connect("pressed", lambda *_a, i=e["id"]: cl.call("eq_delete", id=i))
                        b.add_controller(q)
                        b.set_tooltip_text(tr("Правая кнопка мыши - удалить"))
                    self.chips.append(b)
                    f.append(b)
                self.groups.append(box(V, 8, lbl(tr(g), "heading", "au-soft"), f))
        if keys & {"eq", "eqs"}:
            for b in self.chips:
                a = b.eid == s["eq"]
                b.set_active(a)
                b.mini.on = a
                b.mini.queue_draw()
            e = next((x for x in s["eqs"] if x["id"] == s["eq"]), None)
            self.name.set_label((e["name"] if e["group"] == "Мои" else tr(e["name"])) if e else tr("Своя кривая"))
        if "params" in keys:
            def f():
                self.on.set_active(cl.p("eq.on") > .5)
                self.mode.set_active_name(str(int(cl.p("eq.mode"))))
                self.pre.set_value(cl.p("preamp"))
                self.auto.set_active(cl.p("eq.auto") > .5)
            self.locked(f)
            self.graph.queue_draw()


pc = lambda v: f"{v * 100:.0f} %"                                                            # noqa: E731
FX = [  # ключ, картинка, название, описание, ручки (параметр, название, мин, макс, исходное, вид)
    ("bass", "bass", "Bass Boost", "Глубокий бас. «Гармоники» дают услышать его даже на маленьких динамиках.", [("bass.amt", "Сила", 0, 1, .5, pc), ("bass.freq", "Частота", 40, 160, 90, lambda v: f"{v:.0f} " + tr("Гц")), ("bass.harm", "Гармоники", 0, 1, .3, pc)]),
    ("fid", "fid", "Fidelity", "Возвращает блеск и чёткость, которых не хватает сжатой музыке.", [("fid.amt", "Сила", 0, 1, .4, pc)]),
    ("amb", "amb", "Ambience", "Добавляет воздух: от уютной комнаты до концертного зала.", [("amb.amt", "Сила", 0, 1, .3, pc), ("amb.size", "Размер зала", 0, 1, .5, pc)]),
    ("night", "night", "Night Mode", "Шёпот слышно, взрывы не будят соседей.", [("night.amt", "Сила", 0, 1, .5, pc)]),
    ("voice", "voice", "Чёткий голос", "Выдвигает речь вперёд в фильмах, лекциях и звонках.", [("voice.amt", "Сила", 0, 1, .5, pc)]),
    ("level", "level", "Ровная громкость", "Реклама, ролики и песни звучат одинаково громко.", [("level.target", "Цель", -30, -8, -16, lambda v: f"{v:.0f} LUFS")]),
    ("wide", "wide", "Ширина стерео", "Раздвигает сцену или собирает её к центру.", [("wide.amt", "Ширина", -1, 1, .4, lambda v: f"{v * 100:+.0f} %")]),
    ("xfeed", "xfeed", "Мягкое стерео", "Снимает усталость от наушников: каждое ухо чуть слышит второй канал. Работает, когда объём выключен.", [("xfeed.amt", "Сила", 0, 1, .5, pc)]),
    ("warm", "warm", "Ламповое тепло", "Мягкое насыщение, как у лампового усилителя.", [("warm.amt", "Сила", 0, 1, .35, pc)]),
    ("pitch", "pitch", "Высота тона", "Выше или ниже без изменения скорости. Удобно для пения под музыку.", [("pitch.semi", "Полутоны", -12, 12, 0, lambda v: f"{v:+.1f}" if abs(v) > .04 else "0")]),
    ("conv", "conv", "Свёртка", "Звучание настоящего зала или усилителя из WAV-файла с импульсом.", [("conv.mix", "Сила", 0, 1, 1, pc)]),
]


class Effects(Page):
    title, icon, key = "Эффекты", "auralis-effects-symbolic", "effects"

    def build(self):
        self.cards = {}
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=14, row_spacing=14, min_children_per_line=1, max_children_per_line=3, homogeneous=True)
        for k, art, name, desc, knobs in FX:
            flow.append(self.card(k, art, name, desc, knobs))
        self.box.append(lbl(tr("Каждая картинка показывает, что эффект делает со звуком прямо сейчас."), "au-soft"))
        self.box.append(flow)

    def card(self, k, art, name, desc, knobs):
        cl = self.cl
        sw = Gtk.Switch(valign=Gtk.Align.CENTER)
        sw.update_property([Gtk.AccessibleProperty.LABEL], [tr(name)])
        sw.connect("notify::active", lambda w, _p: self._lock or self.toggle(k, w.get_active(), sw))
        a = D.FxArt(art)
        ds, row = [], box(H, 14, halign=Gtk.Align.CENTER)
        for key, n, lo, hi, df, fmt in knobs:
            d = D.Dial(tr(n), lo, hi, df, fmt, size=78, zero=0 if lo < 0 < hi else None)
            d.connect("moved", lambda _d, v, key=key: cl.set(key, v))
            ds.append((key, d))
            row.append(d)
        if k == "conv":
            self.irl = lbl("", "au-soft", "caption", ellipsize=Pango.EllipsizeMode.MIDDLE, max_width_chars=16, x=.5)
            row.append(box(V, 6, btn(tr("Выбрать WAV…"), self.pick_ir, "au-pill"), self.irl, valign=Gtk.Align.CENTER))
        c = box(V, 10, box(H, 10, lbl(tr(name), "au-h", hexpand=True), sw), a, lbl(tr(desc), "au-soft", "caption", wrap=True, yalign=0, vexpand=True, width_chars=28, max_width_chars=30), row, css=["au-card", "au-fx"])
        self.cards[k] = (c, sw, a, ds)
        return c

    def toggle(self, k, on, sw):
        if k == "conv" and on and not self.cl.s.get("ir"):
            self.locked(lambda: sw.set_active(False))
            self.pick_ir()
            return
        self.cl.set(k + ".on", on)
        self.sync({"params"})

    def pick_ir(self, *_a):
        f = Gtk.FileFilter(name="WAV")
        f.add_suffix("wav")
        fs = Gio.ListStore.new(Gtk.FileFilter)
        fs.append(f)

        def done(d, res):
            try:
                self.cl.call("ir", path=d.open_finish(res).get_path())
            except GLib.Error:
                pass
        Gtk.FileDialog(title=tr("Файл импульса"), filters=fs).open(self.win, None, done)

    def sync(self, keys):
        if "params" in keys:
            for k, (c, sw, a, ds) in self.cards.items():
                on = self.cl.p(k + ".on") > .5
                self.locked(lambda sw=sw, on=on: sw.set_active(on))
                (c.add_css_class if on else c.remove_css_class)("on")
                a.set(self.cl.p(ds[0][0]) if k != "level" else .5, on)
                for key, d in ds:
                    if d.v != self.cl.p(key):
                        d.set(self.cl.p(key))
        if "ir" in keys:
            self.irl.set_label(self.cl.s["ir"] or tr("файл не выбран"))


class HpItem(GObject.Object):
    def __init__(self, t):
        super().__init__()
        self.t = t
        self.low = t[0].lower().replace("-", " ")


class Headphones(Page):
    title, icon, key = "Наушники", "auralis-headphones-symbolic", "headphones"

    def build(self):
        cl = self.cl
        self.store = Gio.ListStore.new(HpItem)
        self.q = []
        self.flt = Gtk.CustomFilter.new(lambda it: all(w in it.low for w in self.q))
        sel = Gtk.SingleSelection(model=Gtk.FilterListModel(model=self.store, filter=self.flt, incremental=False), autoselect=False, can_unselect=True)
        fac = Gtk.SignalListItemFactory()
        fac.connect("setup", lambda _f, li: li.set_child(box(H, 10, Gtk.Image(icon_name="auralis-headphones-symbolic", css_classes=["au-soft"]), box(V, 0, lbl("", ellipsize=Pango.EllipsizeMode.END), lbl("", "caption", "au-soft")), margin_top=5, margin_bottom=5)))

        def bind(_f, li):
            t, b = li.get_item().t, li.get_child().get_last_child()
            b.get_first_child().set_label(t[0])
            b.get_last_child().set_label({"over": tr("накладные"), "in": tr("внутриканальные"), "bud": tr("вкладыши")}[t[1]])
        fac.connect("bind", bind)
        self.lv = Gtk.ListView(model=sel, factory=fac, single_click_activate=True, css_classes=["au-list"])
        self.lv.connect("activate", lambda _l, i: self.choose(sel.get_item(i).t))
        self.count = lbl("", "au-soft", "caption")
        e = Gtk.SearchEntry(placeholder_text=tr("Модель, например Sony WH-1000XM4"))
        e.connect("search-changed", self.search)
        self.entry = e
        left = box(V, 10, e, Gtk.ScrolledWindow(child=self.lv, min_content_height=430, vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER), self.count, css=["au-card"])
        left.set_size_request(330, -1)
        self.on = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.on.connect("notify::active", lambda w, _p: self._lock or cl.set("hp.on", w.get_active()))
        self.name, self.dev = lbl("", "au-title", ellipsize=Pango.EllipsizeMode.END), lbl("", "au-soft", wrap=True)
        self.graph = D.HpGraph(cl)
        self.graph.set_vexpand(True)
        self.amt = D.Dial(tr("Сила коррекции"), 0, 1, 1, pc, size=92)
        self.amt.connect("moved", lambda _d, v: (cl.set("hp.amt", v), self.curve()))
        self.rm = btn(tr("Убрать"), lambda *_: cl.call("headphone", name=""), "au-pill", "flat")
        info = box(V, 8, lbl(tr("Сплошная линия - что исправляет Auralis, пунктир - как звучат сами наушники относительно ровной цели."), "au-soft", wrap=True),
                   box(H, 8, btn(tr("Загрузить файл…"), self.imp, "au-pill"), self.rm), hexpand=True, valign=Gtk.Align.CENTER)
        right = box(V, 14, box(H, 12, box(V, 2, self.name, self.dev, hexpand=True), self.on), self.graph, box(H, 18, self.amt, info), css=["au-card"], hexpand=True)
        self.box.append(self.win.duo(box(H, 16, left, right)))
        self.box.append(lbl(tr("Коррекция запоминается для каждого устройства отдельно: подключили другие наушники - включилась их настройка, вернулись к колонкам - выключилась."), "au-soft", wrap=True))
        GLib.idle_add(self.fill, priority=GLib.PRIORITY_DEFAULT)

    def fill(self):
        self.store.splice(0, 0, [HpItem(t) for t in P.headphones()])
        self.search(self.entry)
        return False

    def search(self, e):
        self.q = e.get_text().lower().replace("-", " ").split()
        self.flt.changed(Gtk.FilterChange.DIFFERENT)
        self.count.set_label(tr("Моделей: {n}", n=self.lv.get_model().get_n_items()))

    def choose(self, t):
        self.cl.call("headphone", name=t[0], pre=float(t[3]), filters=P.parse_filters(t[4]))

    def imp(self, *_a):
        def done(d, res):
            try:
                f = d.open_finish(res)
                pre, fl = P.parse_file(open(f.get_path(), encoding="utf-8", errors="ignore").read(200000))
            except (GLib.Error, OSError):
                return
            if not fl:
                self.win.toast(tr("В файле нет фильтров. Нужен текстовый файл ParametricEQ.txt"))
                return
            self.cl.call("headphone", name=os.path.splitext(f.get_basename())[0].replace(" ParametricEQ", ""), pre=pre, filters=fl)
        Gtk.FileDialog(title=tr("Файл ParametricEQ.txt")).open(self.win, None, done)

    def curve(self):
        h, a = self.cl.s["headphone"], self.cl.p("hp.amt")
        self.graph.show([[f[0], f[1], f[2] * a, f[3]] for f in h["filters"]] if self.cl.p("hp.on") > .5 else [], 0)

    def sync(self, keys):
        s = self.cl.s
        if keys & {"headphone", "device"}:
            h = s["headphone"]
            self.name.set_label(h["name"] or tr("Выберите модель"))
            self.dev.set_label(tr("Для устройства: {n}", n=s["device"]["name"] or "-"))
            for w in (self.on, self.amt, self.rm):
                w.set_sensitive(bool(h["name"]))
        if keys & {"headphone", "params", "device"}:
            self.locked(lambda: self.on.set_active(self.cl.p("hp.on") > .5))
            self.amt.set(self.cl.p("hp.amt"))
            self.curve()


class Mixer(Page):
    title, icon, key = "Микшер", "auralis-mixer-symbolic", "mixer"
    wide = 900

    def build(self):
        self.devs, self.apps = box(V, 8), box(V, 10)
        self.box.append(head(tr("Куда выводить"), tr("Новые наушники подхватываются сами. Можно выбирать и в обычных настройках Ubuntu.")))
        self.box.append(self.devs)
        self.box.append(head(tr("Программы"), tr("До 150 % для каждой. «Без обработки» пускает звук программы мимо Auralis.")))
        self.box.append(self.apps)
        self.rules = box(V, 8)
        self.rulebox = box(V, 14, head(tr("Автосцены"), tr("Программа заиграла - включилась её сцена. Замолчала - вернулась прежняя настройка.")), self.rules)
        self.box.append(self.rulebox)
        self.rows, self.drag = {}, 0

    def scene_name(self, sid):
        x = next((x for x in self.cl.s["scenes"] if x["id"] == sid), None)
        return (x["name"] if x["user"] else tr(x["name"])) if x else ""

    def rule(self, app, sid):
        d = dict(self.cl.opt("appscenes") or {})
        d.pop(app, None)
        if sid:
            d[app] = sid
        self.cl.option("appscenes", d)
        self.sync({"apps", "options"})

    def scene_menu(self, app):
        """Кнопка со списком сцен для программы."""
        mb = Gtk.MenuButton(css_classes=["au-pill-menu"], valign=Gtk.Align.CENTER, tooltip_text=tr("Сцена, которая включается вместе с программой"))
        pop = Gtk.Popover()
        mb.set_popover(pop)

        def fill(*_a):
            cur = (self.cl.opt("appscenes") or {}).get(app, "")
            b = box(V, 2)
            for sid, icon, n in [("", "auralis-mute-symbolic", tr("Не менять"))] + [(x["id"], x["icon"], self.scene_name(x["id"])) for x in self.cl.s["scenes"]]:
                q = Gtk.Button(css_classes=["flat"], child=box(H, 10, Gtk.Image(icon_name=icon if sid else "auralis-drop-symbolic", opacity=1 if sid else 0), lbl(n, hexpand=True), Gtk.Image(icon_name="auralis-check-symbolic", opacity=1 if sid == cur else 0)))
                q.connect("clicked", lambda _b, sid=sid: (pop.popdown(), self.rule(app, sid)))
                b.append(q)
            pop.set_child(Gtk.ScrolledWindow(child=b, propagate_natural_height=True, propagate_natural_width=True, max_content_height=380, hscrollbar_policy=Gtk.PolicyType.NEVER))
        pop.connect("show", fill)
        return mb

    def icon_for(self, a):
        th = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        for n in (a["icon"], a["app_id"], a["bin"], a["name"].lower().replace(" ", "-"), a["name"].lower()):
            if n and th.has_icon(n):
                return Gio.ThemedIcon.new(n)
        for k in (a["app_id"], a["bin"], a["name"]):
            if k:
                for grp in Gio.DesktopAppInfo.search(k)[:1]:
                    i = Gio.DesktopAppInfo.new(grp[0])
                    if i and i.get_icon():
                        return i.get_icon()
        return Gio.ThemedIcon.new("auralis-note-symbolic")

    def row(self, a):
        cl, i = self.cl, a["id"]
        r = box(H, 14, css=["au-card"])
        r.append(Gtk.Image(gicon=self.icon_for(a), pixel_size=40))
        r.title = lbl("", "au-soft", "caption", ellipsize=Pango.EllipsizeMode.END)
        n = box(V, 1, lbl(a["name"], "heading", ellipsize=Pango.EllipsizeMode.END), r.title, valign=Gtk.Align.CENTER)
        n.set_size_request(120, -1)
        r.append(n)
        r.mute = btn("", lambda _b: cl.call("app_mute", id=i, on=not r.a["mute"]), "flat", "circular", icon="auralis-speaker-symbolic", tip=tr("Выключить звук"), valign=Gtk.Align.CENTER)
        r.append(r.mute)
        r.sc = Gtk.Scale.new_with_range(H, 0, 150, 1)
        r.sc.set_hexpand(True)
        r.sc.add_css_class("au-vol")
        r.sc.update_property([Gtk.AccessibleProperty.LABEL], [a["name"]])

        def ch(_s, _t, v):
            r.t = GLib.get_monotonic_time()
            r.pc.set_label(f"{max(0, min(150, v)):.0f} %")
            cl.call("app_volume", id=i, v=v)
            return False
        r.t = 0
        r.sc.connect("change-value", ch)
        r.append(r.sc)
        r.pc = lbl("", "au-num", "heading", width_chars=5, x=1)
        r.append(r.pc)
        r.dir = Gtk.ToggleButton(child=box(H, 8, Gtk.Image(icon_name="auralis-compare-symbolic"), self.win.wide_only(Gtk.Label(label=tr("Без обработки")))), css_classes=["au-pill"], valign=Gtk.Align.CENTER, tooltip_text=tr("Без обработки"))
        r.dir.connect("clicked", lambda b: cl.call("app_direct", name=a["name"], on=b.get_active()))
        r.menu = self.scene_menu(a["name"])
        r.append(r.menu)
        r.append(r.dir)
        return r

    def sync(self, keys):
        s = self.cl.s
        if keys & {"options", "scenes"}:
            rl = s["options"]["appscenes"]
            clear(self.rules)
            for app, sid in sorted(rl.items()):
                if self.scene_name(sid):
                    ic = next((x["icon"] for x in s["scenes"] if x["id"] == sid), "auralis-star-symbolic")
                    self.rules.append(box(H, 12, Gtk.Image(gicon=self.icon_for({"icon": "", "app_id": "", "bin": "", "name": app}), pixel_size=28), lbl(app, "heading", ellipsize=Pango.EllipsizeMode.END), Gtk.Image(icon_name="go-next-symbolic", css_classes=["au-soft"]),
                                          Gtk.Image(icon_name=ic), lbl(self.scene_name(sid), hexpand=True), btn("", lambda _b, a=app: self.rule(a, ""), "flat", "circular", icon="window-close-symbolic", tip=tr("Убрать")), css=["au-dev"]))
            if not rl:
                self.rules.append(lbl(tr("Пока правил нет. Включите музыку в нужной программе и выберите сцену кнопкой в её строке."), "au-soft", wrap=True))
        if "devices" in keys:
            clear(self.devs)
            for d in s["devices"]:
                b = Gtk.ToggleButton(css_classes=["au-scene", "flat"], active=d["active"])
                ic = Gtk.CenterBox(css_classes=["au-disc"])
                ic.set_center_widget(Gtk.Image(icon_name="auralis-bluetooth-symbolic" if d["bt"] else "auralis-screen-symbolic" if d["hdmi"] else "auralis-headphones-symbolic" if "head" in d["port"].lower() or "наушн" in d["port"].lower() else "auralis-speaker-symbolic", pixel_size=20))
                b.set_child(box(H, 12, ic, box(V, 1, lbl(d["desc"], "heading", ellipsize=Pango.EllipsizeMode.END), lbl(" · ".join(x for x in (d["port"], bat(d.get("bat"))) if x), "au-soft", "caption", visible=bool(d["port"] or d.get("bat") is not None)), valign=Gtk.Align.CENTER, hexpand=True)))
                b.connect("clicked", lambda _b, n=d["name"]: (_b.set_active(True), self.cl.call("output", name=n)))
                self.devs.append(b)
            if not s["devices"]:
                self.devs.append(lbl(tr("Устройств вывода не найдено. Подключите наушники или колонки."), "au-soft"))
        if keys & {"apps", "options", "scenes"}:
            ids = {a["id"] for a in s["apps"]}
            for i in [i for i in self.rows if i not in ids]:
                self.apps.remove(self.rows.pop(i))
            if getattr(self, "empty", None):
                self.apps.remove(self.empty)
                self.empty = None
            for a in s["apps"]:
                r = self.rows.get(a["id"])
                if not r:
                    r = self.rows[a["id"]] = self.row(a)
                    self.apps.append(r)
                r.a = a
                r.title.set_label(tr("на паузе") if a["paused"] else a["title"] or "-")
                r.mute.set_icon_name("auralis-mute-symbolic" if a["mute"] else "auralis-speaker-symbolic")
                if GLib.get_monotonic_time() - r.t > 600000:
                    r.sc.set_value(a["vol"])
                    r.pc.set_label(f"{a['vol']} %")
                r.dir.set_active(a["direct"])
                r.menu.set_label(self.scene_name(s["options"]["appscenes"].get(a["name"], "")) or tr("Сцена"))
                r.menu.set_sensitive(not a["direct"])
            if not s["apps"]:
                self.empty = box(V, 8, Gtk.Image(icon_name="auralis-note-symbolic", pixel_size=44, css_classes=["au-soft"]), lbl(tr("Сейчас ничего не играет"), "heading", x=.5), lbl(tr("Включите музыку или видео, и программа появится здесь."), "au-soft", x=.5), css=["au-card"])
                self.apps.append(self.empty)


class Mic(Page):
    title, icon, key = "Микрофон", "auralis-mic-symbolic", "mic"
    wide = 980

    def build(self):
        cl = self.cl
        self.on = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.on.update_property([Gtk.AccessibleProperty.LABEL], [tr("Обработка микрофона")])
        self.on.connect("notify::active", lambda w, _p: self._lock or cl.option("mic_on", w.get_active()))
        self.scope = D.MicScope(cl)
        self.sub = lbl("", "au-soft", wrap=True)
        self.tb = btn(tr("Проверить: записать 5 секунд"), lambda *_: cl.call("mic_test"), "au-pill", "suggested-action", icon="auralis-mic-symbolic")
        self.tl = lbl("", "au-soft", wrap=True, hexpand=True)
        self.box.append(box(V, 14, box(H, 12, box(V, 2, lbl(tr("Чистый голос для звонков и записи"), "au-h"), self.sub, hexpand=True), self.on), self.scope, self.win.duo(box(H, 14, self.tb, self.tl)), css=["au-card"]))
        self.d = {}
        self.offl = lbl(tr("Пока обработка выключена, всё ниже не работает. Ваши настройки сохранены."), "au-soft", wrap=True)
        self.box.append(self.offl)
        self.cards = []

        def text(n, t, *mid):
            return box(V, 5, lbl(tr(n), "heading", wrap=True), *mid, lbl(tr(t), "au-soft", "caption", wrap=True, width_chars=18, max_width_chars=40), hexpand=True, valign=Gtk.Align.CENTER)

        def dial(k, art, n, t, lo, hi, df, f):
            a = D.FxArt(art, h=56)
            d = D.Dial("", lo, hi, df, f, size=84, zero=0 if lo < 0 else None)
            d.update_property([Gtk.AccessibleProperty.LABEL], [tr(n)])
            d.connect("moved", lambda _d, v: cl.set(k, v))
            self.d[k] = (d, a)
            return box(H, 14, d, text(n, t, a), css=["au-card"])

        def flip(k, n, t, *mid):
            w = Gtk.Switch(valign=Gtk.Align.CENTER)
            w.update_property([Gtk.AccessibleProperty.LABEL], [tr(n)])
            w.connect("notify::active", lambda w, _p: self._lock or cl.set(k, w.get_active()))
            return w, box(H, 14, text(n, t, *mid), w, css=["au-card"])

        def group(t, *cards):
            g = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=14, row_spacing=14, min_children_per_line=1, max_children_per_line=2, homogeneous=True)
            for c in cards:
                g.append(c)
                self.cards.append(c)
            self.box.append(head(tr(t)))
            self.box.append(g)
        self.ecl = lbl("", "accent", "caption-heading", "numeric", visible=False)
        self.ec, ec = flip("mic.echo", "Подавление эха", "Собеседник не слышит сам себя, когда вы говорите через динамики.", self.ecl)
        self.lev, lev = flip("mic.level", "Ровная громкость голоса", "Сама подстраивается, если вы ближе к микрофону или дальше.")
        group("Что убрать", dial("mic.nr", "night", "Шумоподавление", "Убирает вентилятор, шипение и клавиатуру. Когда вы молчите, собеседник не слышит комнату.", 0, 1, .85, pc), ec)
        group("Ваш голос", dial("mic.clar", "voice", "Чёткость голоса", "Меньше гула, больше разборчивости.", 0, 1, .4, pc), dial("mic.soft", "warm", "Мягкие «с» и «ш»", "Убирает свист и резкое шипение.", 0, 1, .4, pc))
        group("Громкость голоса", lev, dial("mic.gain", "boost", "Усиление микрофона", "Прибавляет или убавляет всегда одинаково.", -12, 24, 0, lambda v: f"{v:+.0f} " + tr("дБ") if abs(v) > .4 else "0"))
        self.edb, self.ect = 0, 0
        self.connect("map", lambda *_: self.ect or setattr(self, "ect", GLib.timeout_add(500, self.echo_now)))
        self.connect("unmap", lambda *_: self.ect and (GLib.source_remove(self.ect), setattr(self, "ect", 0)))
        self.devs = box(V, 8)
        self.box.append(head(tr("Настоящий микрофон")))
        self.box.append(self.devs)
        self.box.append(lbl(tr("Микрофон включается, только когда его слушает какая-то программа. Auralis ничего не записывает, кроме пяти секунд проверки, и сразу удаляет их."), "au-soft", wrap=True))

    def echo_now(self):
        """Насколько тише стало эхо: видно, только пока микрофон слушают и из колонок идёт звук."""
        cl = self.cl
        v = cl.m["mic_echo"] if cl.opt("mic_on") and cl.p("mic.echo") > .5 and cl.m["mic_on"] else 0
        self.edb = max(v, self.edb * .8)
        self.ecl.set_visible(self.edb > 5)
        if self.edb > 5:
            self.ecl.set_label(tr("Эхо тише на {n} дБ").format(n=round(self.edb)))
        return True

    def sync(self, keys):
        s, on = self.cl.s, self.cl.opt("mic_on")
        if keys & {"params", "options"}:
            def f():
                self.on.set_active(on)
                self.lev.set_active(on and self.cl.p("mic.level") > .5)
                self.ec.set_active(on and self.cl.p("mic.echo") > .5)
            self.locked(f)
            for k, (d, a) in self.d.items():
                if d.v != self.cl.p(k):
                    d.set(self.cl.p(k))
                d.set_sensitive(on)
                a.set((self.cl.p(k) + 12) / 36 if k == "mic.gain" else self.cl.p(k), on and (k == "mic.gain" or self.cl.p(k) > .01))
            self.lev.set_sensitive(on)
            self.ec.set_sensitive(on)
            self.offl.set_visible(not on)
            for c in self.cards:
                c.set_opacity(1 if on else .6)
            self.sub.set_label(tr("Программы видят устройство «Auralis Mic». Оно уже выбрано в системе; в программе для звонков проверьте, что микрофон стоит «по умолчанию».") if on else tr("Включите, и собеседники будут слышать голос, а не комнату. Работает в браузере, в программах для звонков и везде, где есть микрофон."))
        if keys & {"mic", "options"}:
            t = s["mic"]["test"]
            self.tb.set_sensitive(on and not t)
            self.tl.set_label({"rec": tr("Говорите, идёт запись…"), "before": tr("Звучит: до обработки"), "after": tr("Звучит: после обработки")}.get(t, tr("Скажите пару фраз и сравните: сначала прозвучит исходная запись, потом обработанная.")))
        if "mic" in keys:
            clear(self.devs)
            for x in s["mic"]["sources"]:
                b = Gtk.ToggleButton(css_classes=["au-scene", "flat"], active=x["name"] == s["mic"]["device"], child=box(H, 12, Gtk.Image(icon_name="auralis-bluetooth-symbolic" if x["name"].startswith("bluez") else "auralis-mic-symbolic", pixel_size=20), lbl(x["desc"], "heading", ellipsize=Pango.EllipsizeMode.END, hexpand=True)))
                b.connect("clicked", lambda _b, n=x["name"]: (_b.set_active(True), self.cl.call("mic_input", name=n)))
                self.devs.append(b)
            if not s["mic"]["sources"]:
                self.devs.append(lbl(tr("Микрофон не найден."), "au-soft"))


ACTIONS = [("power", "Включить или выключить обработку"), ("scene-next", "Следующая сцена"), ("scene-prev", "Предыдущая сцена"), ("boost-up", "Усиление больше"), ("boost-down", "Усиление меньше"),
           ("space", "Сменить режим объёма"), ("undo", "Вернуть как было"), ("night", "Night Mode"), ("mic-mute", "Заглушить микрофон")]


class Settings(Page):
    title, icon, key = "Настройки", "auralis-settings-symbolic", "settings"
    wide = 760

    def build(self):
        cl = self.cl
        self.sw, self.combo = {}, {}

        def group(t, d=None):
            g = Adw.PreferencesGroup(title=t, description=d or "")
            self.box.append(g)
            return g

        def sw(g, k, t, d):
            r = Adw.SwitchRow(title=t, subtitle=d)
            r.connect("notify::active", lambda w, _p: self._lock or cl.option(k, w.get_active()))
            self.sw[k] = r
            g.add(r)

        def combo(g, k, t, items, cb=None, d=""):
            r = Adw.ComboRow(title=t, subtitle=d, model=Gtk.StringList.new([n for _i, n in items]))
            r.ids = [i for i, _n in items]
            r.connect("notify::selected", lambda w, _p: self._lock or (cb or (lambda v: cl.option(k, v)))(r.ids[w.get_selected()]))
            self.combo[k] = r
            g.add(r)
        def slide(g, k, t, d, lo, hi, step, f, put=None):
            r = Adw.ActionRow(title=t, subtitle=d)
            w = Gtk.Scale.new_with_range(H, lo, hi, step)
            w.set_size_request(190, -1)
            w.set_valign(Gtk.Align.CENTER)
            w.update_property([Gtk.AccessibleProperty.LABEL], [t])
            n = lbl(f(lo), "au-num", width_chars=7, x=1)
            if lo < 0:
                w.add_mark(0, Gtk.PositionType.BOTTOM, None)
            w.connect("value-changed", lambda w: (n.set_label(f(w.get_value())), self._lock or (put or cl.set)(k, w.get_value())))
            r.add_suffix(w)
            r.add_suffix(n)
            g.add(r)
            self.sl[k] = (r, w)
            return r

        def psw(g, k, t, d):
            """Переключатель параметра звука, а не настройки программы."""
            r = Adw.SwitchRow(title=t, subtitle=d)
            r.connect("notify::active", lambda w, _p: self._lock or cl.set(k, w.get_active()))
            self.par[k] = r
            g.add(r)

        def act(g, t, d, *bs):
            r = Adw.ActionRow(title=t, subtitle=d)
            for b in bs:
                r.add_suffix(b)
            g.add(r)
            return r

        def late(k, v):
            """Ползунок настройки: службе сообщаем, когда рука остановилась."""
            cl.s["options"][k] = v
            if self.lt.get(k):
                GLib.source_remove(self.lt[k])
            self.lt[k] = GLib.timeout_add(150, lambda: (self.lt.pop(k, None), cl.option(k, round(v))) and False)
        self.sl, self.par, self.lt = {}, {}, {}
        proc = lambda v: f"{v * 100:.0f} %"                                              # noqa: E731
        g = group(tr("Запуск и закрытие"))
        sw(g, "autostart", tr("Автозапуск"), tr("Auralis включается при входе в систему и работает без открытого окна"))
        r = Adw.ActionRow(title=tr("Закрыть Auralis полностью"), subtitle=tr("Исчезнут окно и значок в панели, звук пойдёт на устройство напрямую. Музыка не остановится"))
        r.add_suffix(btn(tr("Закрыть"), lambda *_: cl.call("quit"), "au-pill", valign=Gtk.Align.CENTER))
        g.add(r)
        g = group(tr("Вид"))
        combo(g, "palette", tr("Палитра"), [(k, tr(v[0])) for k, v in palettes.PALETTES.items()] + [(k, tr(v)) for k, v in palettes.EXTRA.items()], self.pick_palette)
        self.own = Adw.ActionRow(title=tr("Свои цвета"), subtitle=tr("Низ, середина и верх. Кнопка справа подберёт края к середине"), visible=False)
        self.cols = []
        for n in (tr("Низ"), tr("Середина"), tr("Верх")):
            b = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False, title=n), valign=Gtk.Align.CENTER, tooltip_text=n)
            b.connect("notify::rgba", lambda *_: self._lock or self.put_colors([palettes.hexa((c.red, c.green, c.blue)) for c in (x.get_rgba() for x in self.cols)]))
            self.cols.append(b)
            self.own.add_suffix(b)
        self.own.add_suffix(btn("", lambda *_: self.put_colors(palettes.derive(cl.opt("colors")[1])), "flat", "circular", icon="auralis-effects-symbolic", tip=tr("Подобрать края к середине"), valign=Gtk.Align.CENTER))
        g.add(self.own)
        combo(g, "theme", tr("Тема"), [("dark", tr("Тёмная")), ("light", tr("Светлая")), ("system", tr("Как в системе"))])
        pics = [("wave", tr("Волна")), ("bars", tr("Столбики")), ("orbit", tr("Орбита")), ("keys", tr("Пианино")), ("strings", tr("Струны")), ("vinyl", tr("Пластинка")), ("notes", tr("Ноты")), ("sparks", tr("Искры"))]
        combo(g, "visual", tr("Живая картина"), pics, d=tr("Меняется и щелчком по самой картине"))
        sw(g, "visual_fade", tr("Плавная смена картины"), tr("Одна картина перетекает в другую, а не сменяется рывком"))
        sw(g, "effects", tr("Визуальные эффекты"), tr("Живая картина, свечение и плавные движения. Без них окно почти не нагружает компьютер"))
        sw(g, "saver", tr("Экономия от батареи"), "")
        combo(g, "lang", tr("Язык"), [("auto", tr("Как в системе"))] + list(NAMES.items()))
        g = group(tr("Работа"))
        sw(g, "enabled", tr("Auralis управляет звуком"), tr("Если выключить, звук идёт на устройство напрямую"))
        sw(g, "autoswitch", tr("Переходить на новое устройство"), tr("Подключили наушники - звук сразу в них"))
        combo(g, "bind", tr("Сцена для этого устройства"), [("", tr("Не менять"))], lambda v: cl.call("bind", scene=v))
        g = group(tr("Звук под вас"))
        psw(g, "loud.on", tr("Тихо, но полно"), tr("На малой громкости ухо хуже слышит бас и верх. Auralis добавляет их ровно настолько, насколько тихо играет. На полной громкости ничего не меняется"))
        slide(g, "loud.amt", tr("Сила"), "", 0, 1, .05, proc)
        act(g, tr("Подбор звука под вас"), tr("Десять сравнений на вашей музыке, и получится своя кривая эквалайзера"), btn(tr("Подобрать…"), lambda *_: self.dialog("Tuner"), "au-pill", valign=Gtk.Align.CENTER))
        act(g, tr("Проверка слуха"), tr("Тихие звуки в каждое ухо, около трёх минут в наушниках. Не заменяет врача"), btn(tr("Проверить…"), lambda *_: self.dialog("Hearing"), "au-pill", valign=Gtk.Align.CENTER))
        psw(g, "ear.on", tr("Поправка по проверке слуха"), "")
        slide(g, "ear.amt", tr("Сила поправки"), "", 0, 1, .05, proc)
        self.eard = act(g, tr("Удалить результат проверки"), "", btn(tr("Удалить"), lambda *_: cl.call("hearing", cb=lambda _r: self.win.toast(tr("Результат проверки удалён"))), "au-pill", valign=Gtk.Align.CENTER))
        g = group(tr("Звонки"))
        sw(g, "duck", tr("Тише во время звонка"), tr("Пока программа слушает микрофон, музыка и видео в остальных играют тише. Потом громкость вернётся"))
        slide(g, "duck_to", tr("Громкость во время звонка"), "", 0, 100, 5, lambda v: f"{v:.0f} %", late)
        psw(g, "mic.echo", tr("Подавление эха"), "")
        g = group(tr("Звук на два устройства сразу"), tr("Например, в наушники и в колонки. Auralis сам выравнивает их по времени."))
        sw(g, "second_on", tr("Второе устройство"), "")
        combo(g, "second", tr("Куда ещё"), [("", tr("Не выбрано"))])
        slide(g, "second_vol", tr("Громкость второго"), tr("Доля от основной громкости"), 0, 100, 5, lambda v: f"{v:.0f} %", late)
        slide(g, "second_delay", tr("Сдвиг второго"), tr("Если одно устройство слышно раньше другого"), -200, 200, 5, lambda v: f"{v:+.0f} " + tr("мс") if v else "0 " + tr("мс"), late)
        g = group(tr("Bluetooth-наушники"), tr("Заряд виден, если наушники сами сообщают его компьютеру."))
        sw(g, "bt_battery", tr("Показывать заряд"), tr("В «Студии», в списке устройств и в виджете"))
        sw(g, "bt_warn", tr("Предупреждать о разряде"), tr("Сообщение на экране, когда осталось 15 %"))
        g = group(tr("Виджет в верхней панели"), tr("Спектр, сцены, объём и усиление - не открывая окно."))
        self.ext = Adw.ActionRow(title=tr("Виджет GNOME"))
        self.extb = Gtk.Button(valign=Gtk.Align.CENTER, css_classes=["au-pill", "suggested-action"])
        self.extb.connect("clicked", self.ext_toggle)
        self.ext.add_suffix(self.extb)
        g.add(self.ext)
        combo(g, "panel_visual", tr("Картина в виджете"), [("same", tr("Как в программе"))] + pics, d=tr("Щелчок по картине в самом виджете тоже её меняет"))
        sw(g, "panel_spectrum", tr("Живой спектр в панели"), tr("Выключите, чтобы показывать только значок"))
        sw(g, "panel_effects", tr("Визуальные эффекты виджета"), tr("Без них виджет не двигается и не тратит процессор"))
        self.keys_group(group)
        g = group(tr("Поделиться сценой"), tr("Одна сцена в маленьком файле. Его можно отправить другу или перенести на другой компьютер."))
        self.shb = btn(tr("Сохранить…"), lambda *_: scene_save(self.win, cl.s["scene"], cl.title()), "au-pill", valign=Gtk.Align.CENTER)
        self.shr = act(g, tr("Сохранить сцену в файл"), "", self.shb)
        act(g, tr("Добавить сцену из файла"), tr("Появится среди сцен и сразу включится. Остальные настройки не изменятся"), btn(tr("Открыть…"), lambda *_: scene_open(self.win), "au-pill", valign=Gtk.Align.CENTER))
        g = group(tr("Настройки и копии"))
        for t, d, b, f in ((tr("Сохранить в файл"), tr("Все сцены, кривые, наушники и параметры"), tr("Сохранить…"), self.export), (tr("Загрузить из файла"), tr("Заменит текущие настройки"), tr("Открыть…"), self.imp), (tr("Начать с чистого листа"), tr("Удалит свои сцены и кривые"), tr("Сбросить…"), self.reset)):
            r = Adw.ActionRow(title=t, subtitle=d)
            r.add_suffix(btn(b, f, "au-pill", valign=Gtk.Align.CENTER))
            g.add(r)
        self.shell = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.connect("map", lambda *_: self.ext_state())

    def dialog(self, name):
        from . import tune
        getattr(tune, name)(self.win).present(self.win)

    # ───────── палитра ─────────
    def pick_palette(self, v):
        if v == "custom":                                # начинаем с того, что было на экране, а не с чужих цветов
            self.put_colors(self.cl.s["colors"])
        self.cl.option("palette", v)
        self.own.set_visible(v == "custom")

    def put_colors(self, c):
        self.cl.option("colors", c)
        self.show_colors()

    def show_colors(self):
        self.own.set_visible(self.cl.opt("palette") == "custom")

        def f():
            for b, c in zip(self.cols, self.cl.opt("colors")):
                if palettes.hexa((b.get_rgba().red, b.get_rgba().green, b.get_rgba().blue)) != c:
                    b.set_rgba(D.rgba(c))
        self.locked(f)

    # ───────── горячие клавиши ─────────
    def keys_group(self, group):
        g = group(tr("Горячие клавиши"), tr("Работают в любой программе, окно Auralis открывать не нужно. Те же клавиши видны в настройках клавиатуры Ubuntu."))
        self.kr = {}
        if not K.available():
            g.add(Adw.ActionRow(title=tr("Нужен рабочий стол GNOME")))
            return
        g.set_header_suffix(btn(tr("Предложенный набор"), self.key_suggest, "au-pill", "flat", valign=Gtk.Align.CENTER))
        for a, n in ACTIONS:
            g.add(self.key_row(a, tr(n)))
        self.kx = Adw.ExpanderRow(title=tr("Клавиши для сцен"), subtitle=tr("Своё сочетание для каждой сцены"))
        self.kxr = []
        g.add(self.kx)

    def key_row(self, a, n):
        r = Adw.ActionRow(title=GLib.markup_escape_text(n))
        r.b = Gtk.Button(valign=Gtk.Align.CENTER, css_classes=["au-pill"])
        r.b.connect("clicked", lambda *_: self.key_ask(a, n))
        r.x = btn("", lambda *_: (K.put(a, "", n), self.key_show()), "flat", "circular", icon="window-close-symbolic", tip=tr("Убрать"), valign=Gtk.Align.CENTER)
        r.add_suffix(r.b)
        r.add_suffix(r.x)
        self.kr[a] = r
        return r

    def key_show(self):
        for a, r in self.kr.items():
            k = K.get(a)
            r.b.set_label(K.label(k) if k else tr("Назначить"))
            r.x.set_visible(bool(k))

    def key_suggest(self, *_a):
        busy = 0
        for a, n in ACTIONS:
            if not K.get(a):
                if K.owner(K.SUGGESTED[a], a):
                    busy += 1
                else:
                    K.put(a, K.SUGGESTED[a], "Auralis: " + tr(n))
        self.key_show()
        self.win.toast(tr("Часть сочетаний уже занята, их назначьте сами") if busy else tr("Готово, клавиши уже работают"))

    def key_ask(self, a, n):
        d = Adw.AlertDialog(heading=n, body=tr("Нажмите сочетание клавиш. Backspace - убрать, Esc - отмена."))
        la = lbl("…", "au-title", x=.5)
        d.set_extra_child(la)
        d.add_response("no", tr("Отмена"))
        d.add_response("ok", tr("Назначить"))
        d.set_response_enabled("ok", False)
        d.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        got = [""]
        c = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)

        def key(_c, val, _code, mods):
            mods &= Gtk.accelerator_get_default_mod_mask()
            if val == Gdk.KEY_Escape and not mods:
                d.close()
                return True
            if val == Gdk.KEY_BackSpace and not mods:
                K.put(a, "", n)
                self.key_show()
                d.close()
                return True
            val = Gdk.keyval_to_lower(val)
            fn = Gdk.KEY_F1 <= val <= Gdk.KEY_F35 or val >= 0x1008FF00
            if not Gtk.accelerator_valid(val, mods) or not (fn or mods & ~Gdk.ModifierType.SHIFT_MASK):
                return True                          # одна буква без Ctrl, Alt или Super мешала бы печатать
            got[0] = Gtk.accelerator_name(val, mods)
            la.set_label(Gtk.accelerator_get_label(val, mods))
            who = K.owner(got[0], a)
            d.set_body(tr("Уже занято: {w}. Выберите другое сочетание.", w=who) if who else tr("Свободно."))
            d.set_response_enabled("ok", not who)
            return True
        c.connect("key-pressed", key)
        d.add_controller(c)
        top = self.win.get_surface()
        if hasattr(top, "inhibit_system_shortcuts"):
            top.inhibit_system_shortcuts(None)

        def done(_d, r):
            if hasattr(top, "restore_system_shortcuts"):
                top.restore_system_shortcuts()
            if r == "ok" and got[0]:
                K.put(a, got[0], "Auralis: " + n)
                self.key_show()
        d.connect("response", done)
        d.present(self.win)

    # ───────── виджет ─────────
    def _shell(self, m, args=None, cb=None):
        def done(c, res):
            try:
                r = c.call_finish(res)
            except GLib.Error:
                r = None
            if cb:
                cb(r.unpack() if r else None)
        self.shell.call("org.gnome.Shell.Extensions", "/org/gnome/Shell/Extensions", "org.gnome.Shell.Extensions", m, args, None, 0, 3000, None, done)

    def ext_state(self):
        def cb(r):
            i = (r or [None])[0]
            self.known, on = bool(i), bool(i) and i.get("enabled", i.get("state") == 1)
            self.ext_on = on
            self.extb.set_label(tr("Выключить") if on else tr("Включить"))
            self.extb.set_sensitive(r is not None)
            self.ext.set_subtitle(tr("Нужен рабочий стол GNOME") if r is None else tr("Работает") if on and i.get("state") == 1 else tr("Появится после выхода из системы и нового входа") if on or not i else tr("Выключен"))
        self._shell("GetExtensionInfo", GLib.Variant("(s)", (EXT_UUID,)), cb)

    def ext_toggle(self, *_a):
        if self.known:
            self._shell("DisableExtension" if self.ext_on else "EnableExtension", GLib.Variant("(s)", (EXT_UUID,)), lambda _r: GLib.timeout_add(400, lambda: self.ext_state() or False))
        else:                                            # GNOME увидит новое расширение только при следующем входе - включаем заранее
            st = Gio.Settings.new("org.gnome.shell")
            st.set_strv("enabled-extensions", sorted(set(st.get_strv("enabled-extensions")) | {EXT_UUID}))
            self.win.toast(tr("Готово. Выйдите из системы и войдите снова, виджет появится в панели"))

    # ───────── файлы ─────────
    def export(self, *_a):
        def got(data):
            def done(d, res):
                try:
                    p = d.save_finish(res).get_path()
                    with open(p, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=1)
                    self.win.toast(tr("Сохранено"))
                except GLib.Error:
                    pass
                except OSError as e:
                    self.win.toast(str(e))
            Gtk.FileDialog(initial_name="auralis-settings.json").save(self.win, None, done)
        self.cl.call("export", cb=got)

    def imp(self, *_a):
        def done(d, res):
            try:
                with open(d.open_finish(res).get_path(), encoding="utf-8") as f:
                    self.cl.call("import", cb=lambda _r: self.win.toast(tr("Настройки загружены")), data=json.load(f))
            except GLib.Error:
                pass
            except (OSError, ValueError):
                self.win.toast(tr("Это не файл настроек Auralis"))
        Gtk.FileDialog().open(self.win, None, done)

    def reset(self, *_a):
        d = Adw.AlertDialog(heading=tr("Сбросить всё?"), body=tr("Свои сцены, кривые и настройки наушников будут удалены. Передумаете - сразу после сброса будет кнопка «Отменить»."))
        d.add_response("no", tr("Отмена"))
        d.add_response("ok", tr("Сбросить"))
        d.set_response_appearance("ok", Adw.ResponseAppearance.DESTRUCTIVE)
        d.connect("response", lambda _d, r: r == "ok" and self.cl.call("reset", cb=lambda _r: self.win.toast(tr("Настройки сброшены"), undo=True)))
        d.present(self.win)

    def sync(self, keys):
        s = self.cl.s

        def f():
            if keys & {"scenes", "bind", "device"}:
                r = self.combo["bind"]
                it = [("", tr("Не менять"))] + [(x["id"], x["name"] if x["user"] else tr(x["name"])) for x in s["scenes"]]
                r.ids = [i for i, _n in it]
                r.set_model(Gtk.StringList.new([n for _i, n in it]))
                cur = s["bind"].get(s["device"]["key"], "")
                r.set_selected(r.ids.index(cur) if cur in r.ids else 0)
                r.set_subtitle(s["device"]["name"])
            if keys & {"save", "options"}:
                sv = s.get("save") or {}
                self.sw["saver"].set_visible(sv.get("has", False))
                self.sw["saver"].set_subtitle(tr("Сейчас ноутбук работает от батареи: живая картина, свечение и движение отключены, в окне и в виджете") if sv.get("on") else tr("Без зарядки живая картина, свечение и движение отключаются сами, в окне и в виджете. На звук это не влияет"))
            if keys & {"devices", "options"}:
                r, cur = self.combo["second"], s["options"]["second"]
                it = [("", tr("Не выбрано"))] + [(d["name"], d["desc"]) for d in s["devices"] if not d["active"] or d["name"] == cur]
                if cur and cur not in [i for i, _n in it]:
                    it.append((cur, tr("Сейчас не подключено")))
                if it != getattr(r, "was", None):
                    r.was, r.ids = it, [i for i, _n in it]
                    r.set_model(Gtk.StringList.new([n for _i, n in it]))
                r.set_selected(r.ids.index(cur) if cur in r.ids else 0)
            if keys & {"second", "devices", "options"}:
                o, on = s["options"], (s.get("second") or {}).get("on")
                self.sw["second_on"].set_subtitle(tr("Звук идёт на оба устройства") if on else tr("Выключено") if not o["second_on"] else tr("Выберите устройство ниже") if not o["second"] else tr("Это устройство сейчас основное, выберите другое") if o["second"] == next((d["name"] for d in s["devices"] if d["active"]), "") else tr("Включится, когда устройство подключат"))
                for w in (self.combo["second"], self.sl["second_vol"][0], self.sl["second_delay"][0]):
                    w.set_sensitive(o["second_on"])
            if keys & {"scene", "scenes", "params", "compare"}:
                own = any(x["id"] == s["scene"] for x in s["scenes"])
                self.shb.set_sensitive(own)
                self.shr.set_subtitle(tr("Сейчас выбрана: {n}").format(n=next(x["name"] if x["user"] else tr(x["name"]) for x in s["scenes"] if x["id"] == s["scene"])) if own else tr("Сначала сохраните свою настройку как сцену в «Студии»"))
            if keys & {"params", "options", "ear", "device"}:
                has, o = (s.get("ear") or {}).get("has", False), s["options"]
                for k, w in self.par.items():
                    w.set_active(self.cl.p(k) > .5 and (k != "mic.echo" or o["mic_on"]) and (k != "ear.on" or has))
                self.par["ear.on"].set_sensitive(has)
                self.par["ear.on"].set_subtitle(tr("Для устройства «{n}»").format(n=s["device"]["name"]) if has else tr("Для этого устройства проверки ещё не было"))
                self.par["mic.echo"].set_sensitive(o["mic_on"])
                self.par["mic.echo"].set_subtitle(tr("Помнит комнату: после паузы в музыке не подстраивается заново") if o["mic_on"] else tr("Сначала включите обработку на странице «Микрофон»"))
                self.eard.set_visible(has)
                self.sl["ear.amt"][0].set_visible(has)
                self.sl["loud.amt"][0].set_sensitive(self.cl.p("loud.on") > .5)
                self.sl["ear.amt"][0].set_sensitive(self.cl.p("ear.on") > .5)
                self.sl["duck_to"][0].set_sensitive(o["duck"])
                self.sw["bt_warn"].set_sensitive(o["bt_battery"])
                self.combo["visual"].set_sensitive(o["effects"])
                self.sw["visual_fade"].set_sensitive(o["effects"] or o["panel_effects"])
                for k, (_r, w) in self.sl.items():
                    v = o[k] if k in o else self.cl.p(k)
                    if k not in self.lt and abs(w.get_value() - v) > 1e-3:
                        w.set_value(v)
            if "options" in keys:
                for k, w in self.sw.items():
                    w.set_active(bool(s["options"][k]))
                for k, w in self.combo.items():
                    if k != "bind" and s["options"][k] in w.ids:
                        w.set_selected(w.ids.index(s["options"][k]))
                self.show_colors()
                self.combo["visual"].set_sensitive(s["options"]["effects"])
                for w in (self.combo["panel_visual"], self.sw["panel_spectrum"]):
                    w.set_sensitive(s["options"]["panel_effects"])
        self.locked(f)
        if "scenes" in keys and self.kr:
            for r in self.kxr:
                self.kx.remove(r)
                self.kr.pop(r.act, None)
            self.kxr = []
            for x in s["scenes"]:
                r = self.key_row("scene:" + x["id"], x["name"] if x["user"] else tr(x["name"]))
                r.act = "scene:" + x["id"]
                r.add_prefix(Gtk.Image(icon_name=x["icon"]))
                self.kxr.append(r)
                self.kx.add_row(r)
            self.key_show()


HELP = [
    ("С чего начать", None, None, ["Включите музыку. Auralis уже стоит между программами и вашим устройством.", "На странице «Студия» выберите сцену: «Музыка», «Кино», «Игры» или другую.", "Нажмите и удерживайте «Было», чтобы услышать разницу.", "Если наушники есть в списке на странице «Наушники», выберите модель. Это даёт самый заметный прирост качества."]),
    ("Громкость без хрипа", "boost", .8, ["Большая ручка в «Студии» добавляет до 12 дБ: на слух это чуть больше чем вдвое громче.", "Громкость системы можно поднять до 150 %: всё, что выше 100 %, тоже проходит через защиту.", "Долгий громкий звук вредит слуху. Если рядом приходится кричать, убавьте."]),
    ("Защита от перегруза", "limit", .5, ["Перед устройством стоит ограничитель. Он видит пик за 4 миллисекунды до него и мягко убавляет только его.", "Полоса «Защита» показывает, сколько он убирает. До 3 дБ не слышно; если постоянно больше 6 дБ, уменьшите усиление."]),
    ("Объёмный звук", "room", "51", ["3D Surround строит объём из обычного стерео: голос остаётся по центру, а пространство расходится вокруг.", "5.1 и 7.1 создают в системе настоящее многоканальное устройство. Плееры и игры отправляют в него отдельные каналы, и каждый звучит со своего места.", "В браузере большинство видео идёт в стерео, для него лучше 3D Surround. Для 5.1 нужен фильм или игра с многоканальным звуком.", "Слушаете через колонки ноутбука? Сядьте ровно напротив, эффект рассчитан на эту точку."]),
    ("Эквалайзер", "bass", .7, ["Кривая показывает именно то, что звучит: соседние полосы рассчитываются вместе и не искажают друг друга.", "10 полос хватает почти всегда. 31 полоса нужна для точной подгонки.", "Лучше убавлять лишнее, чем поднимать всё остальное."]),
    ("Ночной режим и ровная громкость", "night", .8, ["Night Mode сближает тихое и громкое внутри фильма.", "«Ровная громкость» медленно подводит к одному уровню разные ролики и песни."]),
    ("Сцены, которые включаются сами", None, None, ["Откройте «Микшер», найдите играющую программу и выберите для неё сцену.", "Когда программа заиграет, сцена включится. Через несколько секунд после тишины вернётся прежняя настройка.", "Если поменять звук руками, автосцена уступит и не будет мешать, пока эта программа играет.", "Быстрее всего менять сцены клавишами: назначьте их в «Настройках»."]),
    ("Удобные мелочи", None, None, ["Сбили настройку? Стрелка назад вверху окна или Ctrl+Z вернёт как было, шаг за шагом. Отменяется даже полный сброс.", "Кнопка «Было» уравнивает громкость: слышно, что меняет обработка, а не насколько стало громче.", "Таймер сна (часы вверху) плавно убавит музыку и поставит её на паузу.", "Мини-окно остаётся в углу поверх других окон. Оно же открывается из меню значка программы."]),
    ("Автозапуск и полное закрытие", None, None, ["Крестик закрывает только окно: звук продолжает улучшаться, значок остаётся в панели.", "Чтобы закрыть всё, нажмите «Закрыть полностью» в виджете или кнопку вверху «Настроек». Музыка не остановится, звук пойдёт на устройство напрямую.", "Снова запустить Auralis можно значком программы. Сцены и настройки сохранятся.", "Автозапуск включается и выключается вверху «Настроек». Если он выключен, программа работает только после того, как вы её откроете."]),
    ("Микрофон для звонков", "conv", .7, ["На странице «Микрофон» включите обработку. В системе появится «Auralis Mic».", "Нажмите «Проверить», скажите пару фраз и сравните запись до и после.", "Если голос звучит неестественно, убавьте шумоподавление до 50-60 %.", "Для разговора через динамики включите «Подавление эха», в наушниках оно не нужно.", "В программах со своим шумоподавлением выключите одно из двух."]),
    ("Подавление эха", None, None, ["Нужно, когда вы говорите через динамики. Включено сразу, вместе с обработкой микрофона.", "Первые несколько секунд программа изучает комнату, потом эхо пропадает. Пауза в разговоре или в музыке этого не сбрасывает. Если передвинуть ноутбук, она подстроится заново.", "Включается на странице «Микрофон» или в «Настройках», раздел «Звонки».", "Убирается звук, который идёт через Auralis. Звук программ с пометкой «Без обработки» остаётся в микрофоне.", "Если в программе для звонков есть своё подавление эха и голос пропадает, выключите одно из двух."]),
    ("Живая картина", None, None, ["Щёлкните по ней в «Студии», в мини-окне или в виджете, и она сменится: волна, столбики, орбита, пианино, струны, пластинка, ноты, искры.", "Виджет повторяет картину окна, пока вы не сменили её в самом виджете. Вернуть это можно в «Настройках»: «Картина в виджете», «Как в программе».", "Одна картина перетекает в другую. Если это не нужно, выключите «Плавная смена картины».", "Когда визуальные эффекты выключены, картины нет, и щелчок ничего не меняет."]),
    ("Тихо, но полно", "bass", .5, ["Чем тише играет музыка, тем хуже ухо слышит бас и верх. Auralis возвращает их, глядя на громкость устройства.", "На полной громкости функция ничего не меняет, поэтому её можно держать включённой всегда.", "Включается в «Настройках», раздел «Звук под вас». Там же сила."]),
    ("Подбор звука и проверка слуха", "voice", .6, ["«Подбор звука» играет вашу музыку в двух вариантах, а вы выбираете лучший. Через десять сравнений получается кривая «Мой звук» на странице «Эквалайзер».", "«Проверка слуха» подаёт тихий писк по очереди в каждое ухо, а вы отвечаете «Слышу» или «Не слышу». Спешить не нужно. Нужны наушники, тишина и музыка на паузе.", "После проверки Auralis немного поднимает частоты, которые вы слышите хуже: не больше чем на 8 дБ и отдельно для каждого уха.", "Результат хранится только на вашем компьютере и действует для того устройства, на котором проверяли. Это не медицинский тест."]),
    ("Тише во время звонка", None, None, ["Включите в «Настройках», раздел «Звонки». Пока какая-нибудь программа слушает микрофон, остальные играют тише, а после разговора громкость вернётся.", "Голос собеседника тише не станет: программа, которая слушает микрофон, не меняется.", "Если звонок и музыка открыты в одном браузере, разделить их нельзя, и громкость останется прежней.", "Запись голоса тоже считается разговором."]),
    ("Звук на два устройства", None, None, ["В «Настройках» включите «Второе устройство» и выберите, куда ещё отправить звук.", "Устройства выравниваются по времени сами. Если одно всё же слышно раньше, подвиньте «Сдвиг второго».", "Bluetooth звучит с задержкой, и второе устройство ждёт его. Поэтому в видео звук может немного отставать от картинки.", "Кнопки громкости меняют оба устройства вместе."]),
    ("Поделиться сценой", None, None, ["В «Настройках» нажмите «Сохранить сцену в файл» или щёлкните по сцене в «Студии» правой кнопкой.", "Другой человек откроет файл через «Добавить сцену из файла», и сцена появится у него.", "В файле только звук: объём, эквалайзер и эффекты. Ваших данных и названий устройств в нём нет."]),
    ("Заряд наушников", None, None, ["Заряд Bluetooth-наушников виден в «Студии», в списке устройств и в виджете. Когда останется 15 %, появится сообщение.", "Если заряда нет, наушники не передают его компьютеру.", "Выключить можно в «Настройках», раздел «Bluetooth-наушники»."]),
    ("Экономия от батареи", None, None, ["Без зарядки живая картина, свечение и движение отключаются сами, в окне и в виджете. Подключите зарядку, и они вернутся.", "На звук это не влияет.", "Выключить можно в «Настройках», раздел «Вид». На компьютере без батареи этого пункта нет."]),
    ("Если что-то не так", "voice", .6, ["Нет звука: на странице «Микшер» проверьте, выбрано ли нужное устройство.", "Звук странный: выберите сцену «Чистый звук». Если стало хорошо, включайте эффекты по одному.", "Вместе с другой программой улучшения звука он обрабатывается дважды. Оставьте одну.", "Работаете со звуком профессионально? Для сведения выключайте Auralis в настройках."]),
]


class Help(Page):
    title, icon, key = "Справка", "auralis-help-symbolic", "help"
    wide = 860

    def build(self):
        ch = D.Chain(self.cl)
        ch.connect("go", lambda _c, k: self.win.go(k))
        self.box.append(box(V, 14, head(tr("Как звук проходит через Auralis"), tr("Светятся этапы, которые сейчас работают. Щёлкните по любому, чтобы открыть его.")), ch, css=["au-card"]))
        for t, art, v, steps in HELP:
            st = box(V, 10, hexpand=True, valign=Gtk.Align.CENTER)
            for i, x in enumerate(steps):
                n = Gtk.CenterBox(css_classes=["au-step"], valign=Gtk.Align.START)
                n.set_center_widget(Gtk.Label(label=str(i + 1)))
                st.append(box(H, 12, n, lbl(tr(x), wrap=True, hexpand=True)))
            row = self.win.duo(box(H, 22, st))
            if art:
                if art == "room":
                    a = D.Room(self.cl, h=210, still=True)
                    a.mode_override = v
                    a.set_hexpand(False)
                    a.set_vexpand(False)
                else:
                    a = D.FxArt(art, h=100, amt=v)
                    a.set_hexpand(False)
                a.set_valign(Gtk.Align.CENTER)
                a.set_size_request(250, -1)
                row.append(a)
            self.box.append(box(V, 14, head(tr(t)), row, css=["au-card"]))
        k = Gtk.Grid(column_spacing=24, row_spacing=8)
        for i, (a, b) in enumerate((("Ctrl+P", "Включить или выключить обработку"), ("Ctrl+Z", "Вернуть как было"), ("Ctrl+Shift+Z", "Повторить отменённое"), ("Ctrl+M", "Мини-окно и обратно"), ("Ctrl+1 … Ctrl+9", "Страницы по порядку"), ("↑ ↓", "Выбранная ручка или полоса"), ("Backspace", "Вернуть исходное значение"), ("Ctrl+Q", "Закрыть окно (звук продолжит улучшаться)"), ("Ctrl+Shift+Q", "Закрыть Auralis полностью"))):
            k.attach(lbl(a, "heading", "au-num"), 0, i, 1, 1)
            k.attach(lbl(tr(b), wrap=True), 1, i, 1, 1)
        self.box.append(box(V, 14, head(tr("Клавиши")), k, css=["au-card"]))
        self.box.append(box(H, 14, box(V, 2, lbl(tr("Не нашли ответ?"), "au-h"), lbl(tr("Отчёт соберётся сам, вы увидите его целиком перед отправкой."), "au-soft", wrap=True), hexpand=True), btn(tr("Сообщить о проблеме"), lambda *_: self.win.report(), "au-pill", "suggested-action", valign=Gtk.Align.CENTER), css=["au-card"]))


class About(Page):
    title, icon, key = "О программе", "auralis-symbolic", "about"
    wide = 860

    def build(self):
        def go(u):
            return lambda *_: Gio.AppInfo.launch_default_for_uri(u, None)
        ov = Gtk.Overlay(css_classes=["au-hero"], overflow=Gtk.Overflow.HIDDEN)
        vis = D.Visual(self.cl, low=52, h=190, margin_top=80)
        ov.set_child(vis)
        D.turn(ov, vis)
        t = box(V, 4, box(H, 12, lbl(NAME, "au-title"), lbl(tr("версия {v}", v=VERSION), "au-ver", valign=Gtk.Align.CENTER)), lbl(tr("Системное улучшение звука для Ubuntu 26 и новее"), "au-soft"), lbl(tr("Автор: VanSerhii. Свободная программа, лицензия GPL-3.0"), "au-soft"), valign=Gtk.Align.CENTER)
        ov.add_overlay(box(H, 18, Gtk.Image(icon_name="io.github.vanserhii.Auralis", pixel_size=88), t, valign=Gtk.Align.START, halign=Gtk.Align.START, margin_start=26, margin_top=20))
        self.box.append(ov)
        g = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=12, row_spacing=12, min_children_per_line=2, max_children_per_line=4, homogeneous=True)
        for a, b in ((str(len(P.EQ)), tr("готовых кривых")), (f"{len(P.headphones())}", tr("моделей наушников")), (str(len(FX)), tr("эффектов")), ("7.1", tr("виртуальных каналов"))):
            g.append(box(V, 2, lbl(a, "au-title", x=.5), lbl(b, "au-soft", x=.5), css=["au-card"]))
        self.box.append(g)
        w = Adw.WrapBox(child_spacing=10, line_spacing=10)
        self.box.append(w)
        for b in (btn("GitHub", go(URL), "au-pill", "suggested-action"), btn(tr("Новые версии"), go(URL + "/releases"), "au-pill"), btn(tr("Другие программы автора"), go(AUTHOR_URL), "au-pill"), btn(tr("Сообщить о проблеме"), lambda *_: self.win.report(), "au-pill")):
            w.append(b)
        self.box.append(box(V, 10, head(tr("На чём построено")), lbl(tr("Звук обрабатывает собственный движок на C, подключённый к PipeWire. Объём рассчитывается по модели сферической головы, без чужих записей. Окно рисуется средствами GTK 4 и libadwaita."), wrap=True),
                            lbl(tr("Тексты лицензий всех частей программы лежат в файле /usr/share/doc/auralis/copyright."), "au-soft", wrap=True), css=["au-card"]))


PAGES = [Studio, Space, Eq, Effects, Headphones, Mixer, Mic, Settings, Help, About]
