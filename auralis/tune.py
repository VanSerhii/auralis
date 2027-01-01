# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
"""Подбор звука на слух и проверка слуха."""
import random

from gi.repository import Adw, Gdk, GLib, Gtk

from . import draw as D
from .i18n import tr
from .pages import box, btn, lbl

V, H = Gtk.Orientation.VERTICAL, Gtk.Orientation.HORIZONTAL


class Wizard(Adw.Dialog):
    """Окно с одним шагом на экране: рисунок или полоса хода, текст, кнопки."""

    def __init__(self, win, title):
        super().__init__(title=title, content_width=560, follows_content_size=True)
        self.win, self.cl = win, win.cl
        self.bar = Gtk.ProgressBar(margin_start=24, margin_end=24, css_classes=["au-prog"], visible=False)
        self.bar.update_property([Gtk.AccessibleProperty.LABEL], [title])
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=180, vhomogeneous=False, interpolate_size=True)
        self.stack.set_size_request(470, -1)
        tv = Adw.ToolbarView(content=box(V, 6, self.bar, self.stack))
        tv.add_top_bar(Adw.HeaderBar())
        self.set_child(tv)
        self.connect("closed", lambda *_: self.stop())

    def stop(self):
        pass

    def page(self, *kids):
        b = box(V, 16, *kids, margin_start=28, margin_end=28, margin_top=10, margin_bottom=26)
        old = self.stack.get_visible_child()
        self.stack.add_child(b)
        self.stack.set_visible_child(b)
        if old:
            GLib.timeout_add(260, lambda: self.stack.remove(old) or False)
        return b

    def progress(self, v):
        self.bar.set_visible(v is not None)
        self.bar.set_fraction(v or 0)

    def playing(self):
        return any(not a["paused"] for a in self.cl.s["apps"])


def text(t, *css):
    return lbl(t, *css, wrap=True, x=.5, justify=Gtk.Justification.CENTER, max_width_chars=60)


def curve(g, w, h):
    m = D.MiniCurve(g, w=w, h=h)
    m.on = True
    m.set_halign(Gtk.Align.CENTER)
    return m


def rows(*items):
    b = box(V, 10)
    for i, t in enumerate(items):
        n = Gtk.CenterBox(css_classes=["au-step"], valign=Gtk.Align.START)
        n.set_center_widget(Gtk.Label(label=str(i + 1)))
        b.append(box(H, 12, n, lbl(t, wrap=True, hexpand=True, max_width_chars=58)))
    return b


# ───────── подбор звука ─────────
SHAPES = [(1, 1, .8, .25, 0, 0, 0, 0, 0, 0), (0, 0, 0, 0, 0, .1, .3, .7, 1, 1), (0, 0, 0, .1, .5, 1, 1, .5, .1, 0), (0, .1, .6, 1, .6, .1, 0, 0, 0, 0), (0, 0, 0, 0, 0, .2, 1, .8, .1, 0)]    # бас, верх, голоса, тело звука, ясность


class Tuner(Wizard):
    """Десять сравнений: первые пять находят характер, вторые пять уточняют его."""

    def __init__(self, win):
        super().__init__(win, tr("Подбор звука под вас"))
        self.page(curve([5, 4, 2, 0, -1, 0, 1, 3, 4, 4], 200, 64), text(tr("Найдём звук, который нравится именно вам"), "au-h"),
                  rows(tr("Включите песню, которую хорошо знаете, и пусть она играет всё время."), tr("Вы услышите два варианта, А и Б. Переключайте их сколько хотите и выберите тот, что приятнее."), tr("Через десять сравнений получится ваша кривая эквалайзера. Громкость вариантов одинаковая.")),
                  btn(tr("Начать"), self.begin, "au-pill", "suggested-action", halign=Gtk.Align.CENTER))

    def begin(self, *_a):
        self.cur, self.i = [0.0] * 5, 0
        self.step()

    def curve(self, c):
        return [max(-9, min(9, round(sum(k * s[b] for k, s in zip(c, SHAPES)), 1))) for b in range(10)]

    def step(self):
        if self.i >= 10:
            self.finish()
            return
        k, d = self.i % 5, 4.0 if self.i < 5 else 2.0
        self.opts = []
        for s in random.sample((1, -1), 2):
            c = list(self.cur)
            c[k] += s * d
            self.opts.append(c)
        self.progress(self.i / 10)
        self.warn = text("", "warning", "caption")
        self.warn.set_visible(False)
        self.cards = []
        g = box(H, 14, homogeneous=True)
        for n, name in enumerate((tr("А"), tr("Б"))):
            b = Gtk.ToggleButton(css_classes=["au-scene", "flat", "au-ab"], child=box(V, 4, lbl(name, "au-title", x=.5), lbl(tr("слушать"), "au-soft", "caption", x=.5), valign=Gtk.Align.CENTER))
            b.connect("clicked", lambda _b, n=n: self.hear(n))
            self.cards.append(b)
            g.append(b)
        self.page(text(tr("Сравнение {a} из {b}").format(a=self.i + 1, b=10), "au-soft"), g, self.warn,
                  box(H, 10, btn(tr("Не слышу разницы"), lambda *_: self.pick(None), "au-pill", "flat"), btn(tr("Этот лучше"), lambda *_: self.pick(self.now), "au-pill", "suggested-action"), halign=Gtk.Align.CENTER))
        self.hear(0)

    def hear(self, n):
        self.now = n
        for i, b in enumerate(self.cards):
            b.set_active(i == n)
            b.get_child().get_last_child().set_label(tr("звучит") if i == n else tr("слушать"))
        self.warn.set_label(tr("Сейчас ничего не играет. Включите музыку."))
        self.warn.set_visible(not self.playing())
        self.cl.call("try", gains=self.curve(self.opts[n]))

    def pick(self, n):
        if n is not None:
            k = self.i % 5
            self.cur[k] += (self.opts[n][k] - self.cur[k]) * .75
        self.i += 1
        self.step()

    def finish(self):
        self.progress(None)
        g = self.curve(self.cur)
        sw = Adw.ToggleGroup(halign=Gtk.Align.CENTER)
        sw.add(Adw.Toggle(name="new", label=tr("Ваш звук")))
        sw.add(Adw.Toggle(name="old", label=tr("Как было")))
        sw.connect("notify::active-name", lambda t, _p: self.cl.call("try", gains=g if t.get_active_name() == "new" else [0] * 10))

        def save(*_a):
            self.done = True
            self.cl.call("eq_put", name=tr("Мой звук"), gains=g, cb=lambda _r: self.win.toast(tr("Кривая «Мой звук» включена"), undo=True))
            self.close()
        self.page(curve(g, 300, 96), text(tr("Готово. Это ваш звук"), "au-h"), sw, text(tr("Кривая появится на странице «Эквалайзер» в группе «Мои». Подобранная раньше заменится."), "au-soft"),
                  box(H, 10, btn(tr("Заново"), self.begin, "au-pill", "flat"), btn(tr("Сохранить и включить"), save, "au-pill", "suggested-action"), halign=Gtk.Align.CENTER))
        self.cl.call("try", gains=g)

    def stop(self):
        if not getattr(self, "done", False):
            self.cl.call("try", gains=None)


# ───────── проверка слуха ─────────
FREQS, ORDER = (250, 500, 1000, 2000, 4000, 8000), (2, 3, 4, 5, 1, 0)
NORM = (11, 4, 2, -1.5, -5, 13)          # порог здорового слуха на этих частотах, дБ
LOW, TOP = -96, -26


def correct(th):
    """Пороги двух ушей → сколько прибавить. За точку отсчёта берём то, что человек слышит лучше всего."""
    rel = [[t - n for t, n in zip(e, NORM)] for e in th]
    base = sum(sorted(rel[0] + rel[1])[:4]) / 4
    return [[round(max(0, min(8, .35 * (x - base - 5))), 1) for x in e] for e in rel]


class Hearing(Wizard):
    """Тон медленно нарастает, человек нажимает, когда услышал. Каждая частота - дважды."""

    def __init__(self, win):
        super().__init__(win, tr("Проверка слуха"))
        self.t = 0
        self.page(text(tr("Проверим, какие частоты вы слышите хуже"), "au-h"),
                  rows(tr("Наденьте наушники и найдите тихое место. Через колонки проверка не получится."), tr("Поставьте музыку на паузу, громкость сделайте средней и не меняйте до конца."), tr("Появится тихий звук. Нажмите «Слышу» или пробел сразу, как заметите его. Это займёт около трёх минут.")),
                  text(tr("Это не медицинский тест. Если слух беспокоит, обратитесь к врачу. Результат хранится только на этом компьютере."), "au-soft", "caption"),
                  btn(tr("Начать"), self.begin, "au-pill", "suggested-action", halign=Gtk.Align.CENTER))
        k = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        k.connect("key-pressed", self.key)
        self.add_controller(k)
        self.ear, self.run = None, False

    def key(self, _c, val, _code, _m):
        if val == Gdk.KEY_space and self.run:
            self.heard()
            return True
        return False

    def begin(self, *_a):
        if not self.cl.opt("enabled"):
            self.win.toast(tr("Сначала включите «Auralis управляет звуком» в «Настройках»"))
            return
        if self.playing():
            self.warn_pause()
            return
        self.todo = [(e, f) for e in random.sample((0, 1), 2) for f in ORDER]
        self.th = [[0.0] * 6, [0.0] * 6]
        self.total, self.n, self.miss = len(self.todo), 0, 0
        self.side = text("", "au-title")
        self.hint = text("", "au-soft")
        self.ears = D.Ears(self.cl)
        self.b = btn(tr("Слышу"), self.heard, "au-pill", "suggested-action", "au-big", halign=Gtk.Align.CENTER)
        self.page(self.ears, self.side, self.hint, self.b)
        self.b.grab_focus()
        self.run = True
        self.next()

    def warn_pause(self):
        p = self.stack.get_visible_child()
        if not getattr(self, "w", None):
            self.w = text(tr("Сейчас играет музыка. Поставьте её на паузу и нажмите «Начать»."), "warning")
            p.insert_child_after(self.w, p.get_first_child())

    def next(self):
        if not self.todo:
            self.finish()
            return
        self.progress(self.n / self.total)
        self.e, self.f = self.todo[0]
        self.got = []
        self.side.set_label(tr("Левое ухо") if self.e == 0 else tr("Правое ухо"))
        self.hint.set_label(tr("Нажмите, как только услышите звук"))
        self.ears.side(self.e)
        self.arm(LOW)

    def arm(self, db):
        """Тишина случайной длины, затем тон растёт: привычка нажимать в такт не поможет."""
        self.db, self.on, self.tick = db, False, 0
        self.cancel()
        self.cl.call("tone", ear=self.e, freq=FREQS[self.f], db=-110)
        self.t = GLib.timeout_add(random.randint(700, 1800), self.rise)

    def rise(self):
        self.t = 0
        if not self.on:
            self.on = True
            self.t0 = GLib.get_monotonic_time()
        self.tick += 1
        # звук прерывистый: так его легче отличить от шума в ушах
        self.cl.call("tone", ear=self.e, freq=FREQS[self.f], db=self.db if self.tick % 2 else -110)
        if self.tick % 2:
            self.db += 4 if not self.got else 2
        if self.db > TOP:
            self.t = GLib.timeout_add(700, lambda: self.take(TOP) or False)
        else:
            self.t = GLib.timeout_add(330 if self.tick % 2 else 170, self.rise)
        return False

    def heard(self, *_a):
        if not self.run:
            return
        if not self.on or (GLib.get_monotonic_time() - self.t0) < 180000:      # нажали в тишине
            self.miss += 1
            self.hint.set_label(tr("Рано: звука ещё не было. Ждите, пока услышите"))
            self.arm(LOW if not self.got else self.got[0] - 14)
            return
        self.take(self.db - (4 if not self.got else 2))

    def take(self, v):
        self.cancel()
        self.got.append(v)
        if len(self.got) == 1 and v < TOP:
            self.arm(max(-108, v - 14))
            return
        self.th[self.e][self.f] = sum(self.got) / len(self.got)
        self.todo.pop(0)
        self.n += 1
        self.next()

    def cancel(self):
        if self.t:
            GLib.source_remove(self.t)
            self.t = 0

    def finish(self):
        self.run = False
        self.progress(None)
        self.cl.call("tone")
        g = correct(self.th)
        most = max(map(max, g))
        t = tr("Вы слышите все частоты ровно, поправка почти не нужна") if most < 1 else tr("Поправка готова: до +{n} дБ там, где вы слышите хуже").format(n=f"{most:.0f}")

        def save(*_a):
            self.cl.call("hearing", l=g[0], r=g[1], cb=lambda _r: self.win.toast(tr("Поправка включена для этого устройства")))
            self.close()
        self.page(D.HearChart(self.cl, g, FREQS), text(t, "au-h"), text(tr("Она действует только на этом устройстве. Силу можно изменить, а поправку выключить или удалить в «Настройках»."), "au-soft"),
                  box(H, 10, btn(tr("Проверить заново"), self.begin, "au-pill", "flat"), btn(tr("Сохранить и включить"), save, "au-pill", "suggested-action"), halign=Gtk.Align.CENTER))

    def stop(self):
        self.run = False
        self.cancel()
        self.cl.call("tone")
