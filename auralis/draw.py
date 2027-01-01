# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
"""Собственные виджеты Auralis. Всё рисуется через GtkSnapshot и GskPath, то есть на видеокарте."""
import ctypes as C
import math
import weakref

from gi.repository import Adw, Gdk, GLib, GObject, Graphene, Gsk, Gtk, Pango

from .engine import F10, F31, Pic, curve_eq, curve_hp, lib
from .i18n import tr

PAL = {"c": [], "n": 0, "fx": True}                         # n растёт при смене цветов: по нему забываются запомненные рисунки


def rgba(s, a=None):
    c = Gdk.RGBA()
    c.parse(s)
    if a is not None:
        c.alpha = a
    return c


def fade(c, a):
    return Gdk.RGBA(red=c.red, green=c.green, blue=c.blue, alpha=c.alpha * a)


def mix(a, b, t):
    return Gdk.RGBA(red=a.red + (b.red - a.red) * t, green=a.green + (b.green - a.green) * t, blue=a.blue + (b.blue - a.blue) * t, alpha=a.alpha + (b.alpha - a.alpha) * t)


def set_palette(cols):
    PAL["c"], PAL["n"] = [rgba(x) for x in cols], PAL["n"] + 1
    if not Adw.StyleManager.get_default().get_dark():        # на светлом фоне верхний цвет слишком бледный
        PAL["c"] = [mix(c, rgba("#0b2233"), .12 + .16 * i) for i, c in enumerate(PAL["c"])]


def set_effects(on):
    """Свечение, размытие и движение. Выключены - всё рисуется плоско и только когда что-то изменилось."""
    PAL["fx"], PAL["n"] = on, PAL["n"] + 1


def pal(t):
    c = PAL["c"]
    t = max(0, min(1, t)) * 2
    return mix(c[0], c[1], t) if t < 1 else mix(c[1], c[2], t - 1)


def P(x, y):
    p = Graphene.Point()
    p.x, p.y = x, y
    return p


def R(x, y, w, h):
    r = Graphene.Rect()
    r.init(x, y, max(0, w), max(0, h))
    return r


def stop(o, c):
    s = Gsk.ColorStop()
    s.offset, s.color = o, c
    return s


def grad(snap, rect, a, b, cols):
    n = len(cols) - 1
    snap.append_linear_gradient(rect, a, b, [stop(i / n, c) for i, c in enumerate(cols)])


def smooth(pts, close=None):
    """Плавная линия через точки. close=y - замкнуть вниз до этой высоты (для заливки)."""
    # наклон в точке - по соседям, без выбросов за них: ни ступенек, ни петель
    d = [(q[1] - p[1]) / ((q[0] - p[0]) or 1e-6) for p, q in zip(pts, pts[1:])]
    m = [d[0]] + [2 * u * v / (u + v) if u * v > 0 else 0.0 for u, v in zip(d, d[1:])] + [d[-1]] if d else []
    x, y = pts[0]
    o = [f"M{x:.1f} {y:.2f}"] if close is None else [f"M{x:.1f} {close:.2f}L{x:.1f} {y:.2f}"]
    for (x0, y0), (x1, y1), u, v in zip(pts, pts[1:], m, m[1:]):
        k = (x1 - x0) / 3
        o.append(f"C{x0 + k:.2f} {y0 + u * k:.2f} {x1 - k:.2f} {y1 - v * k:.2f} {x1:.2f} {y1:.2f}")
    if close is not None:
        o.append(f"L{pts[-1][0]:.1f} {close:.2f}Z")
    return Gsk.Path.parse("".join(o))                    # одной строкой: вдесятеро дешевле, чем по отрезку


def line(pts):
    b = Gsk.PathBuilder.new()
    b.move_to(*pts[0])
    for p in pts[1:]:
        b.line_to(*p)
    return b.to_path()


def arc(cx, cy, r, a0, a1, ry=None):
    n = max(3, int(abs(a1 - a0) / 5))
    return line([(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + (ry or r) * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)])


def circle(cx, cy, r):
    b = Gsk.PathBuilder.new()
    b.add_circle(P(cx, cy), r)
    return b.to_path()


def rrect(x, y, w, h, r):
    rr = Gsk.RoundedRect()
    rr.init_from_rect(R(x, y, w, h), min(r, w / 2, h / 2))
    return rr


def rpath(x, y, w, h, r):
    b = Gsk.PathBuilder.new()
    b.add_rounded_rect(rrect(x, y, w, h, r))
    return b.to_path()


def disc(s, cx, cy, r, c):
    """Круг без построения контура: видеокарта рисует его сама."""
    rr = Gsk.RoundedRect()
    rr.init_from_rect(R(cx - r, cy - r, 2 * r, 2 * r), r)
    s.push_rounded_clip(rr)
    s.append_color(c, rr.bounds)
    s.pop()


def fill(s, path, c):
    s.append_fill(path, Gsk.FillRule.WINDING, c)


def stroke(s, path, c, w=2, dash=None):
    st = Gsk.Stroke.new(w)
    st.set_line_cap(Gsk.LineCap.ROUND)
    st.set_line_join(Gsk.LineJoin.ROUND)
    if dash:
        st.set_dash(dash)
    s.append_stroke(path, st, c)


def gstroke(s, path, w, rect, a, b, cols):
    st = Gsk.Stroke.new(w)
    st.set_line_cap(Gsk.LineCap.ROUND)
    st.set_line_join(Gsk.LineJoin.ROUND)
    s.push_stroke(path, st)
    grad(s, rect, a, b, cols)
    s.pop()


def gfill(s, path, rect, a, b, cols):
    s.push_fill(path, Gsk.FillRule.WINDING)
    grad(s, rect, a, b, cols)
    s.pop()


def glow(s, cx, cy, r, c, a=.5):
    if not PAL["fx"]:
        return
    s.append_radial_gradient(R(cx - r, cy - r, 2 * r, 2 * r), P(cx, cy), r, r, 0, 1, [stop(0, fade(c, a)), stop(.45, fade(c, a * .35)), stop(1, fade(c, 0))])


def text(w, s, x, y, txt, size=11, c=None, bold=False, align=0.0, width=None, tab=False):
    """Текст; x - левый край, центр или правый край в зависимости от align (0, .5, 1)."""
    cache = w.__dict__.setdefault("_txt", {})
    key = (txt, size, bold, width, tab)
    hit = cache.get(key)
    if hit:
        la, tw, th = hit
        s.save()
        s.translate(P(x - tw * align, y - th / 2))
        s.append_layout(la, c or w.get_color())
        s.restore()
        return tw
    if len(cache) > 160:
        cache.clear()
    la = w.create_pango_layout(txt)
    f = w.get_pango_context().get_font_description().copy()
    f.set_absolute_size(size * Pango.SCALE)
    f.set_weight(Pango.Weight.BOLD if bold else Pango.Weight.NORMAL)
    la.set_font_description(f)
    if tab:
        at = Pango.AttrList()
        at.insert(Pango.attr_font_features_new("tnum=1"))
        la.set_attributes(at)
    if width:
        la.set_width(int(width * Pango.SCALE))
        la.set_ellipsize(Pango.EllipsizeMode.END)
    tw, th = la.get_pixel_size()
    cache[key] = (la, tw, th)
    s.save()
    s.translate(P(x - tw * align, y - th / 2))
    s.append_layout(la, c or w.get_color())
    s.restore()
    return tw


class Canvas(Gtk.Widget):
    """Основа: перерисовка по кадрам только пока виджет виден. Кадры раздаёт окно (Client.tick), неподвижное запоминает keep()."""
    __gtype_name__ = "AuCanvas"

    def __init__(self, cl=None, live=False, h=0, w=0, **kw):
        super().__init__(**kw)
        self.cl = cl
        self.live = live
        self._mh, self._mw = h, w
        self._nodes = {}
        if live:
            self.connect("map", lambda _w: cl.live.add(self))
            self.connect("unmap", lambda _w: cl.live.discard(self))

    fps, _t0 = 62, 0

    def frame(self, t):
        if t - self._t0 > 1 / self.fps - .003 and self.animate():
            self._t0 = t
            self.queue_draw()

    def animate(self):
        return PAL["fx"] and self.cl.quiet < 1.5

    def keep(self, s, name, key, draw):
        """Неподвижная часть рисунка: строится один раз и повторяется, пока не изменится key. GTK узнаёт её и не перерисовывает."""
        key = (key, PAL["n"], self._look)
        hit = self._nodes.get(name)
        if not hit or hit[0] != key:
            sn = Gtk.Snapshot()
            draw(sn)
            hit = self._nodes[name] = (key, sn.to_node())
        if hit[1]:
            s.append_node(hit[1])

    def do_measure(self, o, _for):
        v = self._mh if o == Gtk.Orientation.VERTICAL else self._mw
        return v, v, -1, -1

    def do_snapshot(self, s):
        w, h = self.get_width(), self.get_height()
        if w > 4 and h > 4:
            fg = self.get_color()
            self._look = (w, h, fg.red, fg.green, fg.blue, fg.alpha)
            self.paint(s, w, h, fg)

    def paint(self, s, w, h, fg):
        pass


# ───────── главный экран ─────────
PICS = ("wave", "bars", "orbit", "keys", "strings", "vinyl", "notes", "sparks")


def turn(ov, vis):
    """Щелчок по картине (или пробел, когда она выбрана с клавиатуры) меняет её на следующую, как в виджете. Кнопки и ручки поверх неё живут своей жизнью."""
    cl = vis.cl

    def go():
        if PAL["fx"]:
            k = cl.opt("visual")
            cl.option("visual", PICS[(PICS.index(k) + 1) % len(PICS) if k in PICS else 1])

    def up(g, _n, x, y):
        w = ov.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w and w != ov:
            if isinstance(w, (Gtk.Button, Gtk.Scale)) or isinstance(w, Canvas) and w is not vis:
                return
            w = w.get_parent()
        if w:
            g.set_state(Gtk.EventSequenceState.CLAIMED)
            go()
    c = Gtk.GestureClick()
    c.connect("released", up)
    ov.add_controller(c)
    k = Gtk.EventControllerKey()
    k.connect("key-pressed", lambda _k, v, *_: v in (Gdk.KEY_space, Gdk.KEY_Return, Gdk.KEY_KP_Enter) and (go() or True))
    vis.add_controller(k)
    vis.set_focusable(True)
    vis.add_css_class("au-pic")
    vis.set_cursor_from_name("pointer")
    vis.update_property([Gtk.AccessibleProperty.LABEL], [tr("Живая картина. Щелчок меняет её")])


class Visual(Canvas):
    """Живая картина звука: волна, столбики или орбита."""
    __gtype_name__ = "AuVisual"

    def __init__(self, cl, clear=0, low=0, **kw):
        super().__init__(cl, live=True, **kw)
        self.low = low                           # высота, когда эффекты выключены
        self.clear, self.t, self.still = clear, cl.t, Gtk.Settings.get_default()
        self.vis, self.pic, self.size, self.buf, self.top = lib.au_vis_new(), Pic(), None, None, C.c_int()
        self.kind, self.old, self.since = None, -1, 0          # картина, та, что сейчас уходит, и когда началась смена
        weakref.finalize(self, lib.au_vis_free, self.vis)

    @property
    def fps(self):
        return 31 if self.cl.quiet >= 3 else 42 if self.kind and self.kind > 2 else 62          # в тишине волна плывёт медленно: вдвое реже - на глаз то же самое

    def animate(self):
        return PAL["fx"] and (self.cl.quiet < 1.5 or self.old >= 0 or self.still.get_property("gtk-enable-animations"))

    def do_measure(self, o, _for):
        v = (self._mh if PAL["fx"] else self.low) if o == Gtk.Orientation.VERTICAL else self._mw
        return v, v, -1, -1

    def paint(self, s, w, h, fg):
        """Вся картина считается в engine/paint.c и приходит одной готовой картинкой."""
        if not PAL["fx"]:
            return
        cl, p, kind = self.cl, self.pic, self.cl.opt("visual") or "wave"
        native = self.get_native()
        sc = native.get_surface().get_scale() if native else 1
        p.w, p.h, p.clear, p.scale, p.t = w, h, self.clear, sc, cl.t % 6283.18531
        p.pw, p.ph, p.dark = math.ceil(w * sc), math.ceil(h * sc), fg.red > .5
        p.c[:] = [v for c in PAL["c"] for v in (c.red, c.green, c.blue)]
        p.fg[:] = (fg.red, fg.green, fg.blue)
        row = p.pw * 4
        if self.size != (p.pw, p.ph):
            self.size, self.buf = (p.pw, p.ph), C.create_string_buffer(row * p.ph)
        dt, self.t = min(.1, max(0, cl.t - self.t)), cl.t
        lib.au_vis_flow(self.vis, cl.bands, p.t, dt, cl.quiet > .6)
        new = PICS.index(kind) if kind in PICS else 0
        if new != self.kind:
            fade = self.kind is not None and cl.opt("visual_fade")
            self.old, self.since, self.kind = self.kind if fade else -1, cl.t, new
        k = (cl.t - self.since) / .5
        if k >= 1 or k < 0:
            self.old = -1
        k = min(1, max(0, k))
        y1 = lib.au_draw(self.vis, p, new, self.old, k * k * (3 - 2 * k), cl.bands, cl.peaks, self.buf, row, self.top)
        y0 = self.top.value
        if y1 > y0:
            data = GLib.Bytes.new(C.string_at(self.buf, row * (y1 - y0)))
            s.append_texture(Gdk.MemoryTexture.new(p.pw, y1 - y0, Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED, data, row), R(0, y0 / sc, p.pw / sc, (y1 - y0) / sc))


class Dial(Canvas):
    """Круговой регулятор: тянуть, крутить колесом, стрелки, двойной щелчок - вернуть исходное."""
    __gtype_name__ = "AuDial"
    __gsignals__ = {"moved": (GObject.SignalFlags.RUN_FIRST, None, (float,))}

    def __init__(self, label, lo, hi, default, fmt, size=92, big=False, zero=None):
        super().__init__(h=size + (0 if big else 20), w=size, focusable=True, accessible_role=Gtk.AccessibleRole.SLIDER)
        self.label, self.lo, self.hi, self.default, self.fmt, self.size, self.big = label, lo, hi, default, fmt, size, big
        self.zero = lo if zero is None else zero
        self.v, self._shown = default, default
        self.sub = None
        self.set_cursor(Gdk.Cursor.new_from_name("ns-resize"))
        self.set_halign(Gtk.Align.CENTER)
        self.set_valign(Gtk.Align.CENTER)
        self.update_property([Gtk.AccessibleProperty.LABEL, Gtk.AccessibleProperty.VALUE_MIN, Gtk.AccessibleProperty.VALUE_MAX], [label or tr("Усиление"), float(lo), float(hi)])
        d = Gtk.GestureDrag()
        d.connect("drag-begin", self._begin)
        d.connect("drag-update", lambda g, dx, dy: self._user(self._v0 + (dx - dy) / 190 * (hi - lo)))
        self.add_controller(d)
        c = Gtk.GestureClick()
        c.connect("pressed", lambda g, n, *_: n == 2 and self._user(self.default))
        self.add_controller(c)
        sc = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        sc.connect("scroll", self._scroll)
        self.add_controller(sc)
        k = Gtk.EventControllerKey()
        k.connect("key-pressed", self._key)
        self.add_controller(k)
        m = Gtk.EventControllerMotion()
        m.connect("leave", lambda *_: setattr(self, "_armed", False))
        self.add_controller(m)
        self._armed = False
        for sig in ("notify::has-focus", "state-flags-changed"):
            self.connect(sig, lambda *_: self.queue_draw())

    def _begin(self, *_a):
        self._v0, self._armed = self.v, True
        self.grab_focus()

    def _scroll(self, _c, _dx, dy):
        if not self._armed:                    # колесо крутит ручку, только пока мышь не ушла после щелчка: иначе её сбивает прокрутка страницы
            return False
        self._user(self.v - dy * (self.hi - self.lo) / 40)
        return True

    def _key(self, _c, key, *_a):
        st = (self.hi - self.lo) / 40
        d = {Gdk.KEY_Up: st, Gdk.KEY_Right: st, Gdk.KEY_Down: -st, Gdk.KEY_Left: -st, Gdk.KEY_Page_Up: st * 5, Gdk.KEY_Page_Down: -st * 5}.get(key)
        if d is None:
            if key in (Gdk.KEY_Home, Gdk.KEY_BackSpace):
                self._user(self.default)
                return True
            return False
        self._user(self.v + d)
        return True

    def _user(self, v):
        v = max(self.lo, min(self.hi, v))
        if v != self.v:
            self.set(v)
            self.emit("moved", v)

    def set(self, v):
        self.v = v
        self.update_property([Gtk.AccessibleProperty.VALUE_NOW, Gtk.AccessibleProperty.VALUE_TEXT], [float(v), self.fmt(v)])
        self.queue_draw()

    def paint(self, s, w, h, fg):
        z, on = self.size, self.is_sensitive()
        cx, cy, r = w / 2, z / 2 + (2 if self.big else 0), z / 2 - (11 if self.big else 8)
        lw = 10 if self.big else 6
        A0, A1 = 135, 405
        if self.big:
            r -= 3
        ang = lambda v: A0 + (A1 - A0) * (v - self.lo) / (self.hi - self.lo)        # noqa: E731
        a, z0 = ang(self.v), ang(self.zero)
        if self.big:
            self.keep(s, "face", on, lambda q: self.face(q, cx, cy, z / 2 - 1, r, lw, fg, A0, A1))
        else:
            stroke(s, arc(cx, cy, r, A0, A1), fade(fg, .11), lw)
        if abs(a - z0) > .8:
            lo, hi = min(a, z0), max(a, z0)
            cols = [pal(0), pal(.5), pal(1)] if on else [fade(fg, .3), fade(fg, .3)]
            if on and self.big and PAL["fx"]:
                s.push_blur(14)
                gstroke(s, arc(cx, cy, r, lo, hi), lw, R(0, 0, w, h), P(cx - r, 0), P(cx + r, 0), [fade(c, .8) for c in cols])
                s.pop()
            gstroke(s, arc(cx, cy, r, lo, hi), lw, R(0, 0, w, h), P(cx - r, 0), P(cx + r, 0), cols)
        t = math.radians(a)
        px, py = cx + r * math.cos(t), cy + r * math.sin(t)
        if self.big:                             # бегунок белый в любой теме, а обод - цвета дуги: виден и на светлом, и на тёмном
            disc(s, px, py, lw * .92, pal(max(0, min(1, (a - A0) / (A1 - A0)))) if on else fade(fg, .4))
            disc(s, px, py, lw * .58, rgba("#ffffff"))
        else:
            fill(s, circle(px, py, lw * .72), fg if on else fade(fg, .4))
        if self.has_focus():
            stroke(s, circle(px, py, lw * 1.25), fade(pal(.5), .8), 1.5)
        text(self, s, cx, cy - (4 if self.big and self.sub else 0), self.fmt(self.v), z * (.19 if self.big else .185), fg if on else fade(fg, .5), True, .5, tab=True)
        if self.big and self.sub:
            text(self, s, cx, cy + z * .15, self.sub(self.v), 12 if z > 150 else 10.5, fade(fg, .65), False, .5)
        if self.label:
            text(self, s, cx, z - 6 if self.big else z + 6, self.label, 12.5, fade(fg, .75 if on else .45), False, .5, width=None)


    def face(self, s, cx, cy, rr, r, lw, fg, a0, a1):
        """Непрозрачная поверхность ручки: ничто не просвечивает сквозь цифру, и в каждой теме она своего цвета."""
        dk = fg.red > .5
        box = Gsk.RoundedRect()
        box.init_from_rect(R(cx - rr + 3, cy - rr + 3, 2 * rr - 6, 2 * rr - 6), rr)
        if PAL["fx"]:
            s.append_outset_shadow(box, rgba("#000000", .45) if dk else rgba("#1b3a4a", .20), 0, 3, 0, 12)
        top, low = (mix(pal(.3), rgba("#141a1f"), .84), mix(pal(.3), rgba("#080c10"), .93)) if dk else (rgba("#ffffff"), rgba("#e3ebef"))
        s.push_rounded_clip(box)
        grad(s, box.bounds, P(0, cy - rr), P(0, cy + rr), [top, low])
        s.pop()
        rim = [fade(rgba("#ffffff"), .16) if dk else rgba("#ffffff"), fade(rgba("#ffffff"), .03) if dk else rgba("#1b3a4a", .16)]
        gstroke(s, circle(cx, cy, rr - 3.5), 1, R(cx - rr, cy - rr, 2 * rr, 2 * rr), P(0, cy - rr), P(0, cy + rr), rim)
        stroke(s, arc(cx, cy, r, a0, a1), rgba("#ffffff", .11) if dk else rgba("#1b3a4a", .13), lw)


class PowerOrb(Canvas):
    """Большая кнопка включения со светящимся ореолом, который дышит вместе с басом."""
    __gtype_name__ = "AuOrb"

    def __init__(self, cl, size=84):
        super().__init__(cl, live=True, h=size, w=size)
        self.k = 1.0
        self.icon = Gtk.IconTheme.get_for_display(Gdk.Display.get_default()).lookup_icon("auralis-power-symbolic", None, 64, 2, Gtk.TextDirection.NONE, 0)

    def animate(self):
        on = 1.0 if self.cl.p("power") > .5 else 0.0
        if not PAL["fx"]:
            was, self.k = self.k, on
            return was != on
        if abs(on - self.k) > .004:
            self.k += (on - self.k) * .18
            return True
        self.k = on
        return on and self.cl.quiet < 1.5

    def paint(self, s, w, h, fg):
        glow(s, w / 2, h / 2, h * .5, pal(.5), self.k * (.45 + .5 * sum(self.cl.bands[4:24]) / 20))
        self.keep(s, "face", self.k, lambda q: self.face(q, w, h, fg))

    def face(self, s, w, h, fg):
        cx, cy, r = w / 2, h / 2, h * .33
        fill(s, circle(cx, cy, r), fade(fg, .10))
        s.push_opacity(max(.001, self.k))
        gfill(s, circle(cx, cy, r), R(0, 0, w, h), P(cx, cy + r), P(cx, cy - r), [pal(.15), pal(.62)])
        s.pop()
        stroke(s, circle(cx, cy, r - .75), fade(fg, .18), 1.5)
        z = r * .95
        s.save()
        s.translate(P(cx - z / 2, cy - z / 2))
        c = mix(fade(fg, .75), rgba("#06222b"), self.k)
        self.icon.snapshot_symbolic(s, z, z, [c, c, c, c])
        s.restore()


class Chain(Canvas):
    """Инфографика: путь звука через Auralis. Узел светится, если этап что-то делает; щелчок открывает страницу."""
    __gtype_name__ = "AuChain"
    __gsignals__ = {"go": (GObject.SignalFlags.RUN_FIRST, None, (str,))}
    fps = 31
    NODES = [("note", "Программы", "mixer"), ("space", "Объём", "space"), ("headphones", "Наушники", "headphones"), ("eq", "Эквалайзер", "eq"), ("effects", "Эффекты", "effects"), ("boost", "Усиление", "studio"), ("speaker", "Устройство", "mixer")]

    def __init__(self, cl, h=112):
        super().__init__(cl, live=True, h=h, hexpand=True)
        th = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        self.ic = [th.lookup_icon(f"auralis-{n[0]}-symbolic", None, 24, 2, Gtk.TextDirection.NONE, 0) for n in self.NODES]
        self.hover = -1
        g = Gtk.GestureClick()
        g.connect("released", lambda _g, _n, x, _y: self.emit("go", self.NODES[self._at(x)][2]))
        self.add_controller(g)
        m = Gtk.EventControllerMotion()
        m.connect("motion", lambda _c, x, _y: self._hov(self._at(x)))
        m.connect("leave", lambda _c: self._hov(-1))
        self.add_controller(m)
        self.set_cursor(Gdk.Cursor.new_from_name("pointer"))

    def animate(self):
        now = self.cl.m["active"] > 0
        was, self._act = getattr(self, "_act", None), now
        return was != now or super().animate()

    def _at(self, x):
        return max(0, min(6, int(x / max(1, self.get_width()) * 7)))

    def _hov(self, i):
        if i != self.hover:
            self.hover = i
            self.queue_draw()

    def info(self):
        c, p = self.cl, self.cl.p
        fx = sum(p(k + ".on") > .5 for k in ("bass", "fid", "amb", "night", "voice", "wide", "xfeed", "warm", "level", "pitch", "conv"))
        sp = c.s.get("space", "off")
        hp = c.s.get("headphone", {}).get("name", "")
        eq = p("eq.on") > .5 and any(abs(p(f"eq.b{i}")) > .1 for i in range(31 if p("eq.mode") else 10))
        n = len([a for a in c.s.get("apps", []) if not a["paused"]])
        return [(c.m["active"] > 0, tr("играет: {n}", n=n) if n else tr("тихо")), (sp != "off", {"off": tr("стерео"), "3d": "3D Surround", "51": "5.1", "71": "7.1"}[sp]), (p("hp.on") > .5, hp if p("hp.on") > .5 else tr("без коррекции")),
                (eq, tr("{n} полос", n=31 if p("eq.mode") else 10) if eq else tr("ровно")), (fx > 0, tr("включено: {n}", n=fx) if fx else tr("выключены")), (p("boost") > .05, f"+{p('boost'):.1f} " + tr("дБ") if p("boost") > .05 else "0 " + tr("дБ")),
                (c.m["active"] > 0, c.s.get("device", {}).get("name", "") or "-")]

    def paint(self, s, w, h, fg):
        st, r, y, active = w / 7, 23, 32, self.cl.m["active"] > 0
        self.keep(s, "nodes", (self.cl.ver, self.hover, active), lambda q: self.nodes(q, w, fg, st, r, y))
        if active and self.cl.quiet < 1 and PAL["fx"]:
            for i in range(6):
                x0, x1 = st * (i + .5) + r + 5, st * (i + 1.5) - r - 5
                for k in range(2):
                    t = (self.cl.t * .7 + k * .5 + i * .13) % 1
                    disc(s, x0 + (x1 - x0) * t, y, 2.6, fade(pal((i + t) / 6), math.sin(math.pi * t)))

    def nodes(self, s, w, fg, st, r, y):
        inf, on = self.info(), self.cl.p("power") > .5
        for i in range(6):
            x0, x1 = st * (i + .5) + r + 5, st * (i + 1.5) - r - 5
            s.append_color(fade(fg, .13), R(x0, y - 1, x1 - x0, 2))
        for i, (_ic, name, _pg) in enumerate(self.NODES):
            act, sub = inf[i]
            act = act and (on or i in (0, 6))
            x, c = st * (i + .5), pal(i / 6)
            if act:
                glow(s, x, y, r * 1.55, c, .45)
                fill(s, circle(x, y, r), fade(c, .22))
            else:
                fill(s, circle(x, y, r), fade(fg, .06))
            stroke(s, circle(x, y, r), fade(c, .95) if act else fade(fg, .3 if self.hover == i else .16), 1.6)
            s.save()
            s.translate(P(x - 9, y - 9))
            k = fg if act else fade(fg, .5)
            self.ic[i].snapshot_symbolic(s, 18, 18, [k, k, k, k])
            s.restore()
            text(self, s, x, y + r + 16, tr(name), 12.5, fg if act else fade(fg, .7), True, .5, width=st - 8)
            text(self, s, x, y + r + 34, sub, 11.5, fade(fg, .6), False, .5, width=st - 10)


class Levels(Canvas):
    """Уровни до и после обработки, работа ограничителя и громкость в LUFS."""
    __gtype_name__ = "AuLevels"
    fps = 31

    def __init__(self, cl):
        super().__init__(cl, live=True, h=128, hexpand=True)
        self.lim = 0.0

    def animate(self):
        return self.cl.quiet < 2.5

    def paint(self, s, w, h, fg):
        m, db = self.cl.m, lambda v: max(-48, 20 * math.log10(v + 1e-6))       # noqa: E731
        lab = 92
        bw = w - lab - 58
        self.lim += (max(0, -m["limit"]) - self.lim) * .2
        self.keep(s, "back", 0, lambda q: self.back(q, w, fg, lab, bw))
        for i, (n, keys) in enumerate(((tr("До"), ("in_l", "in_r")), (tr("После"), ("out_l", "out_r")))):
            y = 14 + i * 32
            for k, key in enumerate(keys):
                v = db(m[key] if self.cl.quiet < 2 else 0)
                f = (v + 48) / 48
                yy = y - 7 + k * 8
                if f > .01:
                    s.push_clip(R(lab, yy, round(bw * f), 5))
                    self.keep(s, yy, 0, lambda q, yy=yy: grad(q, R(lab, yy, bw, 5), P(lab, 0), P(lab + bw, 0), [pal(0), pal(.5), pal(1)]))
                    s.pop()
            pk = max(db(m[keys[0]]), db(m[keys[1]]))
            text(self, s, w, y, f"{pk:.0f} " + tr("дБ") if pk > -47 and self.cl.quiet < 2 else "-", 12, fade(fg, .75), False, 1, tab=True)
        y = 82
        f = min(1, self.lim / 12)
        if f > .002:
            s.append_color(rgba("#ff8a4c"), R(lab, y - 3, bw * f, 6))
        text(self, s, w, y, f"-{self.lim:.0f} " + tr("дБ") if self.lim > .5 else tr("спит"), 12, fade(fg, .75), False, 1, tab=True)
        y = 112
        lu = max(-40, min(-5, m["lufs"] if self.cl.quiet < 2 else -40))
        f = (lu + 40) / 35
        n = 28
        if f > 0:                                # деления нарисованы заранее, здесь только сколько из них горит
            s.push_clip(R(lab, y - 5, math.ceil(f * n - 1e-9) * bw / n, 10))
            self.keep(s, "lit", 0, lambda q: [q.append_color(pal(i / n), R(lab + i * bw / n, y - 5, bw / n - 3, 10)) for i in range(n)])
            s.pop()
        text(self, s, w, y, f"{lu:.0f} LUFS" if lu > -39 else "-", 12, fade(fg, .75), False, 1, tab=True)

    def back(self, s, w, fg, lab, bw):
        for y, n in ((14, "До"), (46, "После"), (82, "Защита"), (112, "Громкость")):
            text(self, s, 0, y, tr(n), 12.5, fade(fg, .75))
        for y, q in ((7, 5), (15, 5), (39, 5), (47, 5), (79, 6)):
            s.append_color(fade(fg, .09), R(lab, y, bw, q))
        for i in range(28):
            s.append_color(fade(fg, .09), R(lab + i * bw / 28, 107, bw / 28 - 3, 10))


# ───────── эквалайзер ─────────
class EqGraph(Canvas):
    """Эквалайзер, который рисуют мышью: провести по графику - поднять или опустить полосы."""
    __gtype_name__ = "AuEq"
    PADL, PADR, PADT, PADB, MAX = 44, 18, 18, 30, 15

    def __init__(self, cl):
        super().__init__(cl, live=True, h=330, hexpand=True, vexpand=True, focusable=True, accessible_role=Gtk.AccessibleRole.GROUP)
        self.update_property([Gtk.AccessibleProperty.LABEL], [tr("График эквалайзера: стрелки влево и вправо выбирают полосу, вверх и вниз меняют её")])
        self.sel, self._key, self._pts, self._drag = -1, None, None, None
        self.fr = [20 * 1000 ** (i / 159) for i in range(160)]
        d = Gtk.GestureDrag()
        d.connect("drag-begin", self._begin)
        d.connect("drag-update", self._move)
        d.connect("drag-end", lambda *_: setattr(self, "_drag", None))
        self.add_controller(d)
        c = Gtk.GestureClick()
        c.connect("pressed", lambda g, n, x, y: n == 2 and self._reset(x))
        self.add_controller(c)
        m = Gtk.EventControllerMotion()
        m.connect("motion", lambda _c, x, _y: self._hover(x))
        m.connect("leave", lambda _c: self._hover(None))
        self.add_controller(m)
        sc = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)
        sc.connect("scroll", self._scroll)
        self.add_controller(sc)
        k = Gtk.EventControllerKey()
        k.connect("key-pressed", self._keys)
        self.add_controller(k)

    def freqs(self):
        return F31 if self.cl.p("eq.mode") > .5 else F10

    def X(self, f):
        return self.PADL + (self.get_width() - self.PADL - self.PADR) * math.log(f / 20) / math.log(1000)

    def Y(self, g):
        h = self.get_height() - self.PADT - self.PADB
        return self.PADT + h * (.5 - g / (2 * self.MAX))

    def band(self, x):
        F = self.freqs()
        return min(range(len(F)), key=lambda i: abs(self.X(F[i]) - x))

    def gain(self, y):
        h = self.get_height() - self.PADT - self.PADB
        g = (.5 - (y - self.PADT) / h) * 2 * self.MAX
        return 0.0 if abs(g) < .35 else round(max(-self.MAX, min(self.MAX, g)), 1)

    def _begin(self, _g, x, y):
        self._drag = (x, y)
        self.grab_focus()
        self._paint_to(x, y, x, y)

    def _move(self, g, dx, dy):
        _ok, x0, y0 = g.get_start_point()
        x, y = x0 + dx, y0 + dy
        self._paint_to(*self._drag, x, y)
        self._drag = (x, y)

    def _paint_to(self, x0, y0, x1, y1):
        a, b = self.band(x0), self.band(x1)
        F, out = self.freqs(), {}
        for i in range(min(a, b), max(a, b) + 1):
            t = 1 if a == b else max(0, min(1, (self.X(F[i]) - x0) / ((x1 - x0) or 1)))
            out[f"eq.b{i}"] = self.gain(y0 + (y1 - y0) * t)
        self.sel = b
        self.cl.setm(out)
        self.queue_draw()

    def _reset(self, x):
        self.cl.set(f"eq.b{self.band(x)}", 0)
        self.queue_draw()

    def _hover(self, x):
        n = self.band(x) if x is not None else (self.sel if self.has_focus() else -1)
        if n != self.sel and not self._drag:
            self.sel = n
            self.queue_draw()

    def _scroll(self, _c, _dx, dy):
        if self.sel < 0:
            return False
        k = f"eq.b{self.sel}"
        self.cl.set(k, max(-self.MAX, min(self.MAX, round(self.cl.p(k) - dy * .5, 1))))
        self.queue_draw()
        return True

    def _keys(self, _c, key, *_a):
        n = len(self.freqs())
        if key in (Gdk.KEY_Left, Gdk.KEY_Right):
            self.sel = max(0, min(n - 1, self.sel + (1 if key == Gdk.KEY_Right else -1)))
        elif key in (Gdk.KEY_Up, Gdk.KEY_Down) and self.sel >= 0:
            k = f"eq.b{self.sel}"
            self.cl.set(k, max(-self.MAX, min(self.MAX, round(self.cl.p(k) + (.5 if key == Gdk.KEY_Up else -.5), 1))))
        elif key == Gdk.KEY_BackSpace and self.sel >= 0:
            self.cl.set(f"eq.b{self.sel}", 0)
        else:
            return False
        self.queue_draw()
        return True

    def paint(self, s, w, h, fg):
        yb, x0, x1 = h - self.PADB, self.PADL, w - self.PADR
        self.keep(s, "grid", 0, lambda q: self.grid(q, fg, x0, x1))
        b = self.cl.bands
        if self.cl.quiet < 1.5 and PAL["fx"]:
            xs = [x0 + (x1 - x0) * i / 47 for i in range(48)]
            gfill(s, smooth([(x, yb - (yb - self.PADT) * .8 * b[i * 2] ** 1.2) for i, x in enumerate(xs)], yb), R(0, 0, w, h), P(0, yb), P(0, self.PADT), [fade(pal(0), .10), fade(pal(.5), .34), fade(pal(1), .5)])
        self.keep(s, "curve", (self.cl.ver, self.sel), lambda q: self.curve(q, w, h, fg))

    def grid(self, s, fg, x0, x1):
        for db in (-12, -6, 0, 6, 12):
            y = self.Y(db)
            s.append_color(fade(fg, .22 if db == 0 else .08), R(x0, y - .5, x1 - x0, 1))
            text(self, s, x0 - 10, y, f"{db:+d}" if db else "0", 11, fade(fg, .55), False, 1, tab=True)

    def curve(self, s, w, h, fg):
        F, on = self.freqs(), self.cl.p("eq.on") > .5
        g = [self.cl.p(f"eq.b{i}") for i in range(len(F))]
        y0, yb, x0, x1 = self.Y(0), h - self.PADB, self.PADL, w - self.PADR
        key = (tuple(g), w, h)
        if key != self._key:
            self._key = key
            self._pts = [(self.X(f), self.Y(max(-16, min(16, d)))) for f, d in zip(self.fr, curve_eq(len(F) == 31, g, self.fr))]
        for i, f in enumerate(F):
            x, y, hot = self.X(f), self.Y(g[i]), i == self.sel
            s.append_color(fade(fg, .16 if hot else .055), R(x - .75, self.PADT, 1.5, yb - self.PADT))
            t = f"{f / 1000:g}k" if f >= 1000 else f"{f:g}" if f not in (31.25, 62.5, 31.5) else str(int(f))
            if len(F) == 10 or i % 3 == 0 or hot:
                text(self, s, x, h - 12, t, 11, fg if hot else fade(fg, .6), hot, .5)
        cols = [pal(0), pal(.5), pal(1)] if on else [fade(fg, .4)] * 2
        path = line(self._pts)
        bb = Gsk.PathBuilder.new()
        bb.move_to(self._pts[0][0], y0)
        for p in self._pts:
            bb.line_to(*p)
        bb.line_to(self._pts[-1][0], y0)
        bb.close()
        gfill(s, bb.to_path(), R(0, 0, w, h), P(x0, 0), P(x1, 0), [fade(c, .20 if on else .1) for c in cols])
        if on and PAL["fx"]:
            s.push_blur(12)
            gstroke(s, path, 5, R(0, 0, w, h), P(x0, 0), P(x1, 0), [fade(c, .65) for c in cols])
            s.pop()
        gstroke(s, path, 2.6, R(0, 0, w, h), P(x0, 0), P(x1, 0), cols)
        for i, f in enumerate(F):
            x, y, hot = self.X(f), self.Y(g[i]), i == self.sel
            r = (8 if hot else 6) if len(F) == 10 else (6 if hot else 3.8)
            fill(s, circle(x, y, r), pal((x - x0) / (x1 - x0)) if on else fade(fg, .6))
            fill(s, circle(x, y, r * .45), fg if hot else fade(rgba("#08131b"), .75))
        if 0 <= self.sel < len(F):
            f, y = F[self.sel], self.Y(g[self.sel])
            t = (f"{f / 1000:g} " + tr("кГц") if f >= 1000 else f"{f:g} " + tr("Гц")) + f"   {g[self.sel]:+.1f} " + tr("дБ")
            tw = 124
            bx = max(x0, min(x1 - tw, self.X(f) - tw / 2))
            by = y - 42 if y > 70 else y + 16
            fill(s, rpath(bx, by, tw, 26, 13), fade(mix(rgba("#0b1a24"), fg, .08), .97))
            text(self, s, bx + tw / 2, by + 13, t, 12, rgba("#ffffff") if fg.red > .5 else fg, True, .5, tab=True)


class MiniCurve(Canvas):
    """Маленькая кривая на кнопке пресета."""
    __gtype_name__ = "AuMini"

    def __init__(self, gains, w=64, h=26):
        super().__init__(h=h, w=w)
        self.g = gains if len(gains) == 10 else gains[::3]
        self.on = False

    def paint(self, s, w, h, fg):
        m = max(6, max(abs(x) for x in self.g))
        pts = [(3 + (w - 6) * i / (len(self.g) - 1), h / 2 - (h / 2 - 3) * v / m) for i, v in enumerate(self.g)]
        s.append_color(fade(fg, .12), R(0, h / 2, w, 1))
        gstroke(s, smooth(pts), 2, R(0, 0, w, h), P(0, 0), P(w, 0), [pal(0), pal(.5), pal(1)] if self.on else [fade(fg, .55)] * 2)


class HpGraph(Canvas):
    """Коррекция наушников: что исправляется."""
    __gtype_name__ = "AuHp"

    def __init__(self, cl):
        super().__init__(cl, live=True, h=230, hexpand=True)
        self.fr = [20 * 1000 ** (i / 119) for i in range(120)]
        self.f, self.k, self.tgt, self.cur = [], None, [0.0] * 120, [0.0] * 120

    def show(self, filters, pre):
        self.tgt = curve_hp(filters, self.fr) if filters else [0.0] * 120
        self.k = 1

    def animate(self):
        if self.k:
            d = 0
            for i in range(120):
                e = self.tgt[i] - self.cur[i]
                self.cur[i] += e * (.16 if PAL["fx"] else 1)
                d += abs(e)
            if d < .05:
                self.k = None
            return True
        return False

    def paint(self, s, w, h, fg):
        L, Rr, T, B, M = 40, 12, 12, 26, 14
        X = lambda f: L + (w - L - Rr) * math.log(f / 20) / math.log(1000)                 # noqa: E731
        Y = lambda g: T + (h - T - B) * (.5 - max(-M, min(M, g)) / (2 * M))                 # noqa: E731
        for a, b, n in ((20, 250, "Бас"), (250, 2000, "Голос"), (2000, 6000, "Чёткость"), (6000, 20000, "Воздух")):
            text(self, s, (X(a) + X(b)) / 2, T + 6, tr(n), 11, fade(fg, .38), False, .5)
            s.append_color(fade(fg, .06), R(X(b), T, 1, h - T - B))
        for d in (-10, 0, 10):
            s.append_color(fade(fg, .2 if d == 0 else .07), R(L, Y(d), w - L - Rr, 1))
            text(self, s, L - 8, Y(d), f"{d:+d}" if d else "0", 11, fade(fg, .5), False, 1)
        for f in (50, 100, 500, 1000, 5000, 10000):
            text(self, s, X(f), h - 10, f"{f // 1000}k" if f >= 1000 else str(f), 11, fade(fg, .5), False, .5)
        pts = [(X(f), Y(g)) for f, g in zip(self.fr, self.cur)]
        inv = [(X(f), Y(-g)) for f, g in zip(self.fr, self.cur)]
        stroke(s, line(inv), fade(fg, .4), 1.6, [4, 5])
        cols = [pal(0), pal(.5), pal(1)]
        bb = Gsk.PathBuilder.new()
        bb.move_to(pts[0][0], Y(0))
        for p in pts:
            bb.line_to(*p)
        bb.line_to(pts[-1][0], Y(0))
        bb.close()
        gfill(s, bb.to_path(), R(0, 0, w, h), P(L, 0), P(w, 0), [fade(c, .22) for c in cols])
        gstroke(s, line(pts), 2.6, R(0, 0, w, h), P(L, 0), P(w, 0), cols)


# ───────── объём ─────────
class Room(Canvas):
    """Комната сверху под углом: колонки можно двигать мышью, они светятся в такт своему каналу."""
    __gtype_name__ = "AuRoom"
    __gsignals__ = {"test": (GObject.SignalFlags.RUN_FIRST, None, (int,))}

    def __init__(self, cl, h=430, still=False):
        super().__init__(cl, live=not still, h=h, hexpand=True, vexpand=not still, overflow=Gtk.Overflow.HIDDEN)
        self.still, self.hot, self._d, self.k = still, None, None, {}
        self.mode_override = None
        if still:
            return
        d = Gtk.GestureDrag()
        d.connect("drag-begin", self._begin)
        d.connect("drag-update", self._drag)
        d.connect("drag-end", self._end)
        self.add_controller(d)
        m = Gtk.EventControllerMotion()
        m.connect("motion", lambda _c, x, y: self._hov(self._hit(x, y)))
        m.connect("leave", lambda _c: self._hov(None))
        self.add_controller(m)

    TEST = {"L": 0, "R": 1, "C": 2, "W": 3, "Ls": 4, "Rs": 5, "Lb": 4, "Rb": 5, ("71", "Ls"): 6, ("71", "Rs"): 7}

    def animate(self):
        return PAL["fx"] and (self.cl.quiet < 1.7 or self.cl.s.get("testch", -1) >= 0)

    def geo(self):
        w, h = self.get_width(), self.get_height()
        r = min(w * .29, h * .52)
        return w / 2, h * .53, r, .60

    def speakers(self):
        """(ключ, азимут, дистанция, подпись, номера каналов, чем управляет)"""
        p, sp = self.cl.p, self.mode_override or self.cl.s.get("space", "off")
        if sp == "off":
            return [("L", -90, .32, "L", (0,), None), ("R", 90, .32, "R", (1,), None)]
        o = [("L", -p("sp.f.az"), p("sp.f.dist"), "L", (0,), "f"), ("R", p("sp.f.az"), p("sp.f.dist"), "R", (1,), "f")]
        a, d = p("sp.s.az"), p("sp.s.dist")
        if sp == "3d":
            return o + [("Ls", -a, d, "Ls", (0,), "s"), ("Rs", a, d, "Rs", (1,), "s")]
        o += [("C", 0, p("sp.c.dist"), "C", (2,), "c")]
        if sp == "51":
            return o + [("Ls", -a, d, "Ls", (4, 6, 0), "s"), ("Rs", a, d, "Rs", (5, 7, 1), "s"), ("W", 158, .62, "LFE", (3,), None)]
        s2, b = min(a, 110), min(a + 35, 165)
        return o + [("Ls", -s2, d, "Ls", (6, 0), "s"), ("Rs", s2, d, "Rs", (7, 1), "s"), ("Lb", -b, d, "Lb", (4,), None), ("Rb", b, d, "Rb", (5,), None), ("W", 180, .55, "LFE", (3,), None)]

    def pos(self, az, dist):
        cx, cy, r, e = self.geo()
        d = r * (.38 + .62 * dist ** .8) if dist > .33 else r * .62
        t = math.radians(az)
        return cx + d * math.sin(t), cy - d * math.cos(t) * e

    def _hit(self, x, y):
        best = None
        for k, _z in self.k.items():
            if math.hypot(x - _z[0], y - _z[1] + 16) < 34 and (best is None or math.hypot(x - _z[0], y - _z[1]) < best[1]):
                best = (k, math.hypot(x - _z[0], y - _z[1]))
        return best[0] if best else None

    def _hov(self, k):
        if k != self.hot and not self._d:
            self.hot = k
            self.set_cursor(Gdk.Cursor.new_from_name("grab") if k else None)
            self.queue_draw()

    def _begin(self, _g, x, y):
        k = self._hit(x, y)
        self._d, self._mv = (k, *self.k[k]) if k else None, False

    def _drag(self, _g, dx, dy):
        if not self._d or abs(dx) + abs(dy) < 5:
            return
        self._mv = True
        k, x, y, ctl = self._d
        if not ctl:
            return
        cx, cy, r, e = self.geo()
        vx, vy = x + dx - cx, (y + dy - cy) / e
        az, d = math.degrees(math.atan2(vx, -vy)), math.hypot(vx, vy)
        dist = max(.5, min(3, (max(0, d / r - .38) / .62) ** 1.25))
        if ctl == "c":
            self.cl.set("sp.c.dist", dist)
        else:
            az = abs(az)
            self.cl.setm({f"sp.{ctl}.az": max(10, min(80, az)) if ctl == "f" else max(85, min(170, az)), f"sp.{ctl}.dist": dist})
        self.queue_draw()

    def _end(self, *_a):
        if self._d and not self._mv:
            for sp in self.speakers():
                if sp[0] == self._d[0]:
                    self.emit("test", self.TEST.get((self.cl.s.get("space"), sp[0]), self.TEST[sp[0]]))
        self._d = None

    def paint(self, s, w, h, fg):
        cx, cy, r, e = self.geo()
        sp, m, t = self.mode_override or self.cl.s.get("space", "off"), self.cl.m, self.cl.t
        amt = self.cl.p("sp.amt")
        live = self.cl.quiet < 1.5 and not self.still and PAL["fx"]
        test = self.cl.s.get("testch", -1) if not self.still else -1
        self.keep(s, "floor", (sp, amt), lambda q: self.floor(q, fg, cx, cy, r, e, sp, amt))
        s.save()
        s.translate(P(cx, cy))
        s.scale(1, e)
        if live and sp != "off":
            for i in range(3):                       # волны вокруг слушателя
                q = (t * .35 + i / 3) % 1
                stroke(s, circle(0, 0, r * (.25 + 1.45 * (1 - q))), fade(pal(.5), .35 * math.sin(math.pi * q)), 2)
        s.restore()
        self.k = {}
        items = [(self.pos(a, d) + (k, lab, ch, ctl)) for k, a, d, lab, ch, ctl in self.speakers()]
        items.append((cx, cy, "HEAD", "", (), None))
        for x, y, k, lab, ch, ctl in sorted(items, key=lambda q: q[1]):
            if k == "HEAD":
                self.keep(s, "head", 0, lambda q, x=x, y=y: self.head(q, x, y, r, fg))
                continue
            self.k[k] = (x, y, ctl)
            lv = min(1, max(m.get(f"ch{c}", 0) for c in ch) * 1.4) if live else .0
            if test >= 0:                            # проверка: горит только та колонка, что звучит
                lv = (.75 + .25 * math.sin(t * 14) if PAL["fx"] else 1) if test == self.TEST.get((sp, k), self.TEST[k]) else 0
            z = r * .15 * (.82 + .36 * (y - (cy - r * e)) / (2 * r * e)) if sp != "off" else r * .135
            hot = k == self.hot
            c = pal(.15 + .7 * (y - cy + r) / (2 * r))
            if sp != "off":                          # луч к голове
                s.push_opacity(.18 + .6 * lv)
                gstroke(s, line([(x, y - z), (cx, cy - r * .1)]), 2 + 5 * lv, R(0, 0, w, h), P(x, y), P(cx, cy), [c, fade(c, .05)])
                s.pop()
            glow(s, x, y - z, z * (2.0 + 1.5 * lv), c, .28 + .6 * lv)
            hh, ww = z * 2.1, z * 1.45
            if k == "W":
                hh = ww = z * 1.7
            self.keep(s, "box" + k, (x, y, hh, ww, hot, lab), lambda q, a=(x, y, hh, ww, z, c, hot): self.cabinet(q, fg, *a))
            for yy, rr in ((y - hh * .70, z * .24), (y - hh * .32, z * .42)) if k != "W" else ((y - hh * .5, z * .56),):
                disc(s, x, yy, rr * (1 + .10 * lv), fade(c, .25 + .75 * lv))
                stroke(s, circle(x, yy, rr), fade(c, .9), 1.2)
            if not self.still or self.mode_override:
                text(self, s, x, y + 13, lab, 12, fade(fg, .85), True, .5)

    def cabinet(self, s, fg, x, y, hh, ww, z, c, hot):
        s.save()
        s.translate(P(x, y))
        s.scale(1, .4)
        fill(s, circle(0, 0, ww * .75), rgba("#000000", .28))
        s.restore()
        body = rpath(x - ww / 2, y - hh, ww, hh, z * .34)
        dk = fg.red > .5
        gfill(s, body, R(x - ww, y - hh, ww * 2, hh), P(0, y - hh), P(0, y), [rgba("#2c4150") if dk else rgba("#ffffff"), rgba("#101d27") if dk else rgba("#c9d4dc")])
        stroke(s, body, fade(c, 1 if hot else .75), 2 if hot else 1.3)

    def floor(self, s, fg, cx, cy, r, e, sp, amt):
        room = 1.75
        for i in range(7):
            f = i / 6 * 2 - 1
            for a, b in (((f, -1), (f, 1)), ((-1, f), (1, f))):
                q = [(cx + u * r * room * (1 + .16 * v), cy + v * r * room * e) for u, v in (a, b)]
                stroke(s, line(q), fade(fg, .055), 1)
        s.save()
        s.translate(P(cx, cy))
        s.scale(1, e)
        glow(s, 0, 0, r * 1.7, pal(.4), .16 if sp == "off" else .20 + .16 * amt)
        for i in range(3):
            stroke(s, circle(0, 0, r * (.62 + .5 * i)), fade(fg, .10), 1.2, [3, 7])
        s.restore()

    def head(self, s, x, y, r, fg):
        z = r * .20
        dk = fg.red > .5
        glow(s, x, y - z * .6, z * 2.4, pal(.5), .35)
        a, b = (rgba("#3c5566"), rgba("#152633")) if dk else (rgba("#ffffff"), rgba("#b9c7d1"))
        bb = Gsk.PathBuilder.new()                 # плечи
        bb.move_to(x - z * 1.75, y + z * 1.05)
        bb.cubic_to(x - z * 1.6, y + z * .1, x - z * .6, y + z * .25, x, y + z * .2)
        bb.cubic_to(x + z * .6, y + z * .25, x + z * 1.6, y + z * .1, x + z * 1.75, y + z * 1.05)
        bb.close()
        gfill(s, bb.to_path(), R(x - 2 * z, y - z, 4 * z, 3 * z), P(0, y), P(0, y + z), [a, b])
        el = rpath(x - z * .74, y - z * 1.75, z * 1.48, z * 1.95, z * .74)
        gfill(s, el, R(x - z, y - 2 * z, 2 * z, 3 * z), P(0, y - 2 * z), P(0, y + z * .2), [a, b])
        stroke(s, el, fade(pal(.6), .8), 1.4)
        stroke(s, arc(x, y - z * .95, z * .92, 190, 350), pal(.6), z * .16)        # наушники
        for q in (-1, 1):
            fill(s, rpath(x + q * z * .88 - z * .17, y - z * 1.1, z * .34, z * .74, z * .15), pal(.6))


# ───────── маленькие картинки, показывающие смысл эффекта ─────────
class FxArt(Canvas):
    __gtype_name__ = "AuFx"

    def __init__(self, kind, cl=None, h=74, amt=.6):
        super().__init__(cl, h=h, hexpand=True)
        self.kind, self.v, self.on = kind, amt, True

    def set(self, v, on):
        if (v, on) != (self.v, self.on):
            self.v, self.on = v, on
            self.queue_draw()

    def paint(self, s, w, h, fg):
        v, on = self.v, self.on
        a, c = (pal(.55), pal(.15)) if on else (fade(fg, .5), fade(fg, .35))
        g, m, box = fade(fg, .22), h / 2, R(0, 0, w, h)
        X = lambda i, n=60: 6 + (w - 12) * i / n                                          # noqa: E731
        k = self.kind
        if k == "bass":
            f = lambda i: h * .72 - h * .55 * (.15 + .85 * v) / (1 + math.exp((i - 20) / 4))   # noqa: E731
            pts = [(X(i), f(i)) for i in range(61)]
            gfill(s, smooth(pts, h), box, P(0, 0), P(w, 0), [fade(c, .6), fade(a, .05)])
            stroke(s, line([(6, h * .72), (w - 6, h * .72)]), g, 1.2, [3, 5])
            stroke(s, line(pts), a, 2.4)
        elif k == "fid":
            n = 26
            for i in range(n):
                q = i / n
                hh = h * (.16 + .20 * abs(math.sin(i * 1.7))) * (1 + 2.0 * v * q ** 2.2)
                fill(s, rpath(X(i, n), m - hh / 2, (w - 12) / n * .5, hh, 2), mix(fade(fg, .4), a, q ** 1.2 if on else 0))
        elif k == "amb":
            for i in range(6):
                rr = h * .10 + i * h * .13 * (.6 + .9 * v)
                for q in (0, 180):
                    stroke(s, arc(w / 2, m, rr * 1.9, q - 38, q + 38, rr), fade(a, (1 - i / 6) * (1 if on else .7)), 2)
            fill(s, circle(w / 2, m, 5), a)
        elif k == "night":
            n = 24
            for i in range(n):
                q = .12 + .85 * abs(math.sin(i * .62) * math.sin(i * .23 + .4))
                z = q + (.46 - q) * v * .9
                fill(s, rpath(X(i, n), m - h * .46 * q, (w - 12) / n * .55, h * .92 * q, 2), fade(fg, .12))
                fill(s, rpath(X(i, n), m - h * .46 * z, (w - 12) / n * .55, h * .92 * z, 2), mix(c, a, i / n))
        elif k == "voice":
            for i in range(60):
                q = math.exp(-((i - 30) / 9) ** 2)
                y = math.sin(i * 1.1) * h * .42 * (.16 + (.35 + .5 * v) * q)
                stroke(s, line([(X(i), m - y), (X(i), m + y)]), mix(fade(fg, .28), a, q if on else 0), 2)
        elif k == "wide":
            z = (v + 1) / 2
            for q in (-1, 1):
                for i in range(3):
                    stroke(s, arc(w / 2 + q * w * (.05 + .20 * z), m, h * (.14 + .13 * i), 0 if q > 0 else 180, (0 if q > 0 else 180) + 46), fade(a, 1 - i * .28), 2.4)
                    stroke(s, arc(w / 2 + q * w * (.05 + .20 * z), m, h * (.14 + .13 * i), 0 if q > 0 else 180, (0 if q > 0 else 180) - 46), fade(a, 1 - i * .28), 2.4)
            fill(s, circle(w / 2, m, 5), g)
        elif k == "xfeed":
            for q, col in ((-1, a), (1, c)):
                x0, x1 = w / 2 + q * w * .26, w / 2 - q * w * .26
                stroke(s, line([(x0, h * .18), (x0, h * .84)]), col, 2.6)
                bb = Gsk.PathBuilder.new()
                bb.move_to(x0, h * .18)
                bb.cubic_to(x0, h * .55, x1 + q * 12, h * .45, x1 + q * 9, h * .84)
                stroke(s, bb.to_path(), fade(col, .25 + .6 * v), 1 + 2 * v)
        elif k == "warm":
            pts = [(X(i, 90), m - h * .40 * math.sin(i / 90 * 4 * math.pi)) for i in range(91)]
            z = [(x, m - h * .36 * math.tanh((m - y) / (h * .40) * (1 + 3 * v)) / math.tanh(1 + 3 * v)) for x, y in pts]
            stroke(s, line(pts), g, 1.4, [3, 4])
            stroke(s, line(z), a, 2.4)
        elif k == "level":
            for i in range(9):
                q = (.25, .9, .4, 1, .3, .75, .2, .95, .5)[i]
                x = X(i, 9)
                fill(s, rpath(x, h * .92 - h * .8 * q, (w - 12) / 9 * .7, h * .8 * q, 3), fade(fg, .10))
                fill(s, rpath(x, h * .92 - h * .46, (w - 12) / 9 * .7, h * .46, 3), mix(c, a, i / 9))
            stroke(s, line([(4, h * .46), (w - 4, h * .46)]), a, 1.6, [5, 5])
        elif k == "pitch":
            z = 2 ** (v / 12)
            stroke(s, line([(X(i, 120), m - h * .3 * math.sin(i / 120 * 6 * math.pi)) for i in range(121)]), g, 1.4)
            stroke(s, line([(X(i, 200), m - h * .38 * math.sin(i / 200 * 6 * math.pi * z)) for i in range(201)]), a, 2.2)
        elif k == "conv":
            for i in range(56):
                q = math.exp(-i / 13) * (.35 + .65 * abs(math.sin(i * 2.3)))
                stroke(s, line([(X(i, 56), m - h * .44 * q), (X(i, 56), m + h * .44 * q)]), mix(a, c, i / 56), 2)
        elif k == "boost":
            for i in range(12):
                q = (i + 1) / 12
                fill(s, rpath(X(i, 12), h * .95 - h * .85 * q, (w - 12) / 12 * .6, h * .85 * q, 3), pal(q) if q <= .35 + .65 * v and on else fade(fg, .12))
        elif k == "limit":
            y = h * .28
            pts = [(X(i, 140), m - h * .44 * math.sin(i / 140 * 9 * math.pi) * (.4 + .75 * math.sin(i / 140 * math.pi))) for i in range(141)]
            stroke(s, line(pts), rgba("#ff8a4c", .55), 1.4, [3, 4])
            stroke(s, line([(x, max(y, min(h - y, q))) for x, q in pts]), a, 2.4)
            for q in (y, h - y):
                stroke(s, line([(4, q), (w - 4, q)]), g, 1.2)


class MicScope(Canvas):
    """Инфографика микрофона: сверху то, что слышит микрофон, снизу то, что услышит собеседник."""
    __gtype_name__ = "AuMic"

    def __init__(self, cl):
        super().__init__(cl, live=True, h=230, hexpand=True)
        self.seen = -1
        self.connect("map", lambda _w: setattr(cl, "micview", True))
        self.connect("unmap", lambda _w: setattr(cl, "micview", False))

    def animate(self):
        if self.seen == self.cl.frames:          # новых данных нет - и рисовать нечего
            return False
        self.seen = self.cl.frames
        return self.cl.m["mic_on"] > 0 or any(a for a, _b, _c in self.cl.mic)

    def paint(self, s, w, h, fg):
        d, m, n = self.cl.mic, h / 2, len(self.cl.mic)
        bw, top = (w - 8) / n, h * .5 - 26
        lev = lambda v: max(0, min(1, (20 * math.log10(v + 1e-6) + 62) / 60))                # noqa: E731
        a, b, sp, q = [], [], [], bw * .31           # столбик - отрезок с круглыми концами: сотни их стоят как одна строка
        for i, (x, y, v) in enumerate(d):
            px = 4 + i * bw + q
            u, r = max(1.5, top * lev(x)), max(1.5, top * lev(y))
            a.append(f"M{px:.1f} {m - 4 - min(q, u / 2):.1f}V{m - 4 - u + min(q, u / 2):.1f}")
            b.append(f"M{px:.1f} {m + 4 + min(q, r / 2):.1f}V{m + 4 + r - min(q, r / 2):.1f}")
            if v > .5:
                sp.append(f"M{px - q:.1f} {m - 1.5:.1f}h{bw + .5:.1f}v3h{-bw - .5:.1f}Z")
        stroke(s, Gsk.Path.parse("".join(a)), fade(fg, .28), 2 * q)
        gstroke(s, Gsk.Path.parse("".join(b)), 2 * q, R(0, 0, w, h), P(0, m), P(0, h), [pal(.1), pal(.5), pal(.9)])
        s.append_color(fade(fg, .12), R(4, m - .5, w - 8, 1))
        if sp:
            fill(s, Gsk.Path.parse("".join(sp)), pal(.6))
        text(self, s, 6, 10, tr("Слышит микрофон"), 12, fade(fg, .7), True)
        text(self, s, 6, h - 10, tr("Слышит собеседник"), 12, pal(.55), True)
        t = tr("говорите") if self.cl.m["mic_on"] and d[-1][2] < .5 else tr("голос") if self.cl.m["mic_on"] else tr("микрофон спит")
        text(self, s, w - 6, 10, t, 12, pal(.6) if d[-1][2] > .5 else fade(fg, .55), d[-1][2] > .5, 1)


class Ears(Canvas):
    """Наушники спереди: светится то ухо, которое сейчас проверяется."""
    __gtype_name__ = "AuEars"

    def __init__(self, cl):
        super().__init__(cl, h=150, hexpand=True)
        self.ear = None

    def side(self, ear):
        self.ear = ear
        self.queue_draw()

    def paint(self, s, w, h, fg):
        cx, cy, r = w / 2, h * .62, h * .40
        stroke(s, arc(cx, cy, r, 180, 360), fade(fg, .30), 7)
        for e, k in ((0, -1), (1, 1)):
            on, x = self.ear == e, cx + k * r
            c = pal(.15 if e == 0 else .6)
            if on:
                glow(s, x, cy + 10, 62, c, .45)
                for i in range(3):
                    a = (148, 212) if e == 0 else (-32, 32)
                    stroke(s, arc(x + k * 16, cy + 12, 20 + 15 * i, *a), fade(c, .75 - .22 * i), 3)
            fill(s, rpath(x - 13, cy - 16, 26, 56, 12), c if on else fade(fg, .28))


class HearChart(Canvas):
    """Поправка для каждого уха по частотам."""
    __gtype_name__ = "AuHear"

    def __init__(self, cl, g, freqs):
        super().__init__(cl, h=170, hexpand=True)
        self.g, self.f = g, freqs

    def paint(self, s, w, h, fg):
        n, base, top, st = len(self.f), h - 40, 14, w / len(self.f)
        for v in (0, 4, 8):
            y = base - (base - top) * v / 8
            s.append_color(fade(fg, .12), R(26, y, w - 30, 1))
            text(self, s, 2, y, f"+{v}" if v else "0", 10, fade(fg, .55))
        st = (w - 34) / n
        for i, f in enumerate(self.f):
            x = 30 + (i + .5) * st
            for e, k in ((0, -1), (1, 1)):
                bh = max(4, (base - top) * self.g[e][i] / 8)
                fill(s, rpath(x + (k - 1) * 7.5 + k, base - bh, 14, bh, min(5, bh / 2)), pal(.15 if e == 0 else .6))
            text(self, s, x, base + 11, f"{f}" if f < 1000 else f"{f // 1000}k", 10, fade(fg, .6), align=.5)
        for e, (t, x) in enumerate(((tr("Левое ухо"), w * .28), (tr("Правое ухо"), w * .60))):
            disc(s, x, h - 9, 4, pal(.15 if e == 0 else .6))
            text(self, s, x + 9, h - 9, t, 11, fade(fg, .75))
