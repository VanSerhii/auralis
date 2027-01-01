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
LOW, TOP = -100, -26


def correct(th):
    """Пороги двух ушей → сколько прибавить. За точку отсчёта берём то, что человек слышит лучше всего."""
    rel = [[t - n for t, n in zip(e, NORM)] for e in th]
    base = sum(sorted(rel[0] + rel[1])[:4]) / 4
    return [[round(max(0, min(8, .35 * (x - base - 5))), 1) for x in e] for e in rel]


class Hearing(Wizard):
    """Писк одной громкости повторяется, пока человек не ответит: слышно или нет. Потом он тише или громче, и порог зажимается с двух сторон.
    Скорость ответа ни на что не влияет, поэтому нажать «слишком рано» нельзя."""

    def __init__(self, win):
        super().__init__(win, tr("Проверка слуха"))
        self.t, self.run, self.w = 0, False, None
        self.intro()
        k = Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        k.connect("key-pressed", self.key)
        k.connect("key-released", lambda *_: setattr(self, "down", False))
        self.add_controller(k)
        self.down = False

    def intro(self, note=None):
        self.progress(None)
        self.page(text(tr("Проверим, какие частоты вы слышите хуже"), "au-h"), *([text(note, "warning")] if note else []),
                  rows(tr("Наденьте наушники и найдите тихое место. Через колонки проверка не получится."), tr("Поставьте музыку на паузу, громкость убавьте примерно до трети и не меняйте до конца."), tr("Будет повторяться тихий писк. Отвечайте «Слышу» или «Не слышу», спешить не нужно. Шипение самих наушников не считается.")),
                  text(tr("Это не медицинский тест. Если слух беспокоит, обратитесь к врачу. Результат хранится только на этом компьютере."), "au-soft", "caption"),
                  btn(tr("Начать"), self.begin, "au-pill", "suggested-action", halign=Gtk.Align.CENTER))

    def key(self, _c, val, _code, _m):
        yes, no = val in (Gdk.KEY_space, Gdk.KEY_Right), val in (Gdk.KEY_Left, Gdk.KEY_BackSpace)
        if not self.run or not (yes or no):
            return False
        if not self.down:                                  # удержание клавиши - один ответ
            self.down = True
            self.answer(yes)
        return True

    def begin(self, *_a):
        if not self.cl.opt("enabled"):
            self.win.toast(tr("Сначала включите «Auralis управляет звуком» в «Настройках»"))
            return
        if self.playing():
            self.intro(tr("Сейчас играет музыка. Поставьте её на паузу и нажмите «Начать»."))
            return
        self.todo = [(e, f) for e in random.sample((0, 1), 2) for f in ORDER]
        self.th = [[None] * 6, [None] * 6]
        self.total, self.n, self.at = len(self.todo), 0, 0
        self.side = text("", "au-title")
        self.ears = D.Ears(self.cl)
        yes = btn(tr("Слышу"), lambda *_: self.answer(True), "au-pill", "suggested-action", "au-big")
        no = btn(tr("Не слышу"), lambda *_: self.answer(False), "au-pill", "au-big")
        self.page(self.ears, self.side, text(tr("Слышен ли прерывистый писк?"), "au-soft"), box(H, 12, no, yes, halign=Gtk.Align.CENTER),
                  text(tr("С клавиатуры: пробел - слышу, стрелка влево - не слышу"), "au-soft", "caption"))
        yes.grab_focus()
        self.run = True
        self.next()

    def next(self):
        if not self.todo:
            self.finish()
            return
        self.e, self.f = self.todo[0]
        self.side.set_label(tr("Левое ухо") if self.e == 0 else tr("Правое ухо"))
        self.ears.side(self.e)
        self.lo, self.hi = None, None                       # самый громкий неслышный и самый тихий слышный
        near = [t - NORM[i] for i, t in enumerate(self.th[self.e]) if t is not None] or [t - NORM[i] for i, t in enumerate(self.th[1 - self.e]) if t is not None]
        self.step = 10 if near else 16
        self.say(sum(near) / len(near) + NORM[self.f] + 6 if near else -56)

    def say(self, db):
        self.db, self.tick = max(LOW, min(TOP, db)), 0
        self.progress((self.n + min(.9, .25 * ((self.lo is not None) + (self.hi is not None)))) / self.total)
        self.cancel()
        self.cl.call("tone", ear=self.e, freq=FREQS[self.f], db=-110)
        self.t = GLib.timeout_add(450, self.beep)

    def beep(self):
        """Три коротких писка и пауза, по кругу: ритм легче отличить от шума в ушах."""
        k, self.tick = self.tick % 6, self.tick + 1
        self.cl.call("tone", ear=self.e, freq=FREQS[self.f], db=self.db if k % 2 == 0 else -110)
        self.t = GLib.timeout_add(280 if k % 2 == 0 else 180 if k < 5 else 800, self.beep)
        return False

    def answer(self, yes):
        now = GLib.get_monotonic_time()
        if not self.run or now - self.at < 300000:          # двойной щелчок - один ответ
            return
        self.at = now
        if yes:
            self.hi = self.db
            if self.lo is not None and self.lo >= self.hi:
                self.lo = None
        else:
            self.lo = self.db
            if self.hi is not None and self.hi <= self.lo:
                self.hi = None
        if self.hi is not None and (self.hi <= LOW or self.lo is not None and self.hi - self.lo <= 4):
            self.take(self.hi if self.lo is None else (self.hi + self.lo) / 2)
        elif self.lo is not None and self.lo >= TOP:
            self.take(TOP)
        elif self.hi is not None and self.lo is not None:
            self.say((self.hi + self.lo) / 2)
        else:
            self.say(self.hi - self.step if yes else self.lo + self.step)

    def take(self, v):
        self.cancel()
        self.th[self.e][self.f] = v
        if self.n == 0 and (v <= -94 or v >= TOP):           # громкость не подходит: дальше все ответы упрутся в край
            self.run = False
            self.cl.call("tone")
            self.intro(tr("Слишком громко: вы слышите даже самый тихий писк. Убавьте громкость и начните снова.") if v < -60 else tr("Слишком тихо: прибавьте громкость, проверьте наушники и начните снова."))
            return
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
