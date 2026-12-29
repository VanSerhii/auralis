# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
"""Окно Auralis."""
import os
import platform
import subprocess
import sys
import time
import urllib.parse

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from . import APP_ID, NAME, URL, VERSION  # noqa: E402
from . import draw as D  # noqa: E402
from .base import Live, Sleep, Undo  # noqa: E402
from .client import Client  # noqa: E402
from .i18n import set_lang, tr  # noqa: E402
from .mini import Mini  # noqa: E402
from .pages import PAGES, H, V, box, btn, lbl  # noqa: E402
from .palettes import resolve  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ICONS = next((p for p in (os.path.join(HERE, "..", "data", "icons"), "/usr/share/auralis/icons") if os.path.isdir(p)), "")


class Window(Live, Adw.ApplicationWindow):
    def __init__(self, app, cl, page="studio"):
        super().__init__(application=app, title=NAME, default_width=1240, default_height=860)
        self.add_css_class("au")
        self.set_size_request(640, 480)
        self.hs = [cl.connect("changed", lambda _c, k: self.sync(k)), cl.connect("failed", lambda _c, m: self.toast(m)), cl.connect("online", lambda _c, on: self.banner.set_revealed(not on))]
        self.setup(app, cl)
        self.pages, self.pending = {}, {}
        self.duos, self.wides, self.narrow = [], [], False
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=180, vexpand=True, hhomogeneous=False, vhomogeneous=False)
        self.title = lbl("", "au-h")
        self.split = Adw.OverlaySplitView(min_sidebar_width=216, max_sidebar_width=236, sidebar_width_fraction=.2)
        # боковая панель
        self.nav = Gtk.ListBox(css_classes=["au-nav"], selection_mode=Gtk.SelectionMode.SINGLE)
        for c in PAGES:
            r = Gtk.ListBoxRow(child=box(H, 12, Gtk.Image(icon_name=c.icon, pixel_size=18), lbl(tr(c.title), ellipsize=Pango.EllipsizeMode.END)))
            r.key = c.key
            self.nav.append(r)
        self.nav.connect("row-selected", lambda _l, r: r and self.show_page(r.key))
        self.devl, self.stl = lbl("", "heading", ellipsize=Pango.EllipsizeMode.END), lbl("", "au-soft", "caption", ellipsize=Pango.EllipsizeMode.END)
        self.sw = Gtk.Switch(valign=Gtk.Align.CENTER, tooltip_text=tr("Включить или выключить обработку"))
        self.sw.connect("notify::active", lambda w, _p: self._lock or cl.set("power", w.get_active()))
        self._lock = False
        brand = box(H, 10, Gtk.Image(icon_name=APP_ID, pixel_size=30), lbl(NAME, "au-h"), margin_start=8)
        sh = Adw.HeaderBar(show_title=False, show_end_title_buttons=False)
        sh.pack_start(brand)
        sv = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=box(V, 0, self.nav, margin_start=10, margin_end=10, margin_top=6), hscrollbar_policy=Gtk.PolicyType.NEVER), css_classes=["au-side"])
        sv.add_top_bar(sh)
        sv.add_bottom_bar(box(H, 10, box(V, 1, self.devl, self.stl, hexpand=True), self.sw, css=["au-dev"], margin_start=10, margin_end=10, margin_bottom=12, margin_top=6))
        self.split.set_sidebar(sv)
        # содержимое
        hb = Adw.HeaderBar(title_widget=self.title, show_start_title_buttons=False)
        self.menu = Gtk.ToggleButton(icon_name="sidebar-show-symbolic", visible=False, active=True, tooltip_text=tr("Меню"))
        self.menu.bind_property("active", self.split, "show-sidebar", 1 | 2)
        hb.pack_start(self.menu)
        hb.pack_end(btn("", lambda *_: app.show(True), "flat", "circular", icon="auralis-mini-symbolic", tip=tr("Мини-окно (Ctrl+M)"), valign=Gtk.Align.CENTER))
        hb.pack_end(Sleep(cl))
        hb.pack_end(Undo(cl))
        self.banner = Adw.Banner(title=tr("Звуковая служба не отвечает"), button_label=tr("Запустить снова"))
        self.banner.connect("button-clicked", lambda _b: app.start_service())
        tv = Adw.ToolbarView(content=self.stack)
        tv.add_top_bar(hb)
        tv.add_top_bar(self.banner)
        self.split.set_content(tv)
        self.toasts.set_child(self.split)
        bp = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 980sp"))
        bp.add_setter(self.split, "collapsed", True)
        bp.add_setter(self.menu, "visible", True)
        self.add_breakpoint(bp)
        nb = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 800sp"))
        nb.add_setter(self.split, "collapsed", True)
        nb.add_setter(self.menu, "visible", True)
        nb.connect("apply", lambda *_: self.stackup(True))
        nb.connect("unapply", lambda *_: self.stackup(False))
        self.add_breakpoint(nb)
        self.split.connect("notify::collapsed", lambda *_: self.split.set_show_sidebar(not self.split.get_collapsed()))
        for i, c in enumerate(PAGES[:9]):
            self.shortcut(f"<Control>{i + 1}", lambda *_a, k=c.key: self.go(k))
        self.go(page)
        if cl.online:
            self.sync(set(cl.s))

    def duo(self, b):
        """Две колонки, которые в узком окне становятся друг под другом."""
        self.duos.append(b)
        b.set_orientation(V if self.narrow else H)
        return b

    def wide_only(self, w):
        self.wides.append(w)
        w.set_visible(not self.narrow)
        return w

    def stackup(self, on):
        self.narrow = on
        for b in self.duos:
            b.set_orientation(V if on else H)
        for w in self.wides:
            w.set_visible(not on)

    def go(self, key):
        i = [c.key for c in PAGES].index(key)
        self.nav.select_row(self.nav.get_row_at_index(i))

    def show_page(self, key):
        c = next(c for c in PAGES if c.key == key)
        if key not in self.pages:                       # страницы строятся при первом открытии - окно появляется быстрее
            self.pages[key] = c(self)
            self.stack.add_named(self.pages[key], key)
            self.pending[key] = set(self.cl.s)
        self.stack.set_visible_child_name(key)
        self.title.set_label(tr(c.title))
        if self.split.get_collapsed():
            self.split.set_show_sidebar(False)
        self.flush()

    def flush(self):
        k = self.stack.get_visible_child_name()
        ks = self.pending.pop(k, None)
        if ks and self.cl.s:
            self.pages[k].sync(ks)

    def sync(self, keys):
        s = self.cl.s
        self.stale = self.stale or bool(keys & {"options", "colors", "save"}) and self.app.appearance(s)
        if self.stale:
            return
        for k in self.pages:
            self.pending.setdefault(k, set()).update(keys)
        self.flush()
        if keys & {"device", "params", "options"}:
            on = self.cl.p("power") > .5 and s["options"]["enabled"]
            self.devl.set_label(s["device"]["name"] or tr("Нет устройства"))
            self.stl.set_label(tr("улучшение включено") if on else tr("обработка выключена"))
            self._lock = True
            self.sw.set_active(self.cl.p("power") > .5)
            self._lock = False

    # ───────── отчёт о проблеме ─────────
    def report(self):
        d = Adw.Dialog(title=tr("Сообщить о проблеме"), content_width=680, content_height=720)
        note = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, top_margin=10, bottom_margin=10, left_margin=12, right_margin=12, css_classes=["au-card"])
        note.update_property([Gtk.AccessibleProperty.LABEL], [tr("Что случилось?")])
        prev = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, monospace=True, top_margin=10, bottom_margin=10, left_margin=12, right_margin=12)
        prev.get_buffer().set_text(tr("Собираю…"))

        def get(v):
            b = v.get_buffer()
            return b.get_text(b.get_start_iter(), b.get_end_iter(), False)

        def full():
            return f"### {tr('Что случилось?')}\n{get(note).strip() or '-'}\n\n### Auralis\n```\n{get(prev)}\n```\n"

        def copy(*_a):
            self.get_clipboard().set(full())
            self.toast(tr("Отчёт скопирован"))

        def send(*_a):
            self.get_clipboard().set(full())
            t = (get(note).strip().split("\n")[0] or "Auralis")[:80]
            Gio.AppInfo.launch_default_for_uri(URL + "/issues/new?" + urllib.parse.urlencode({"title": t, "body": full()[:5500]}), None)
            self.toast(tr("Открываю GitHub. Полный отчёт ещё и в буфере обмена"))
        c = box(V, 12, lbl(tr("Что случилось?"), "au-h"), Gtk.ScrolledWindow(child=note, min_content_height=110), lbl(tr("Что войдёт в отчёт"), "au-h"),
                lbl(tr("Версии программ, список устройств вывода и последние события. Имён файлов, музыки и адресов Bluetooth здесь нет. Любую строку можно стереть. Программа ничего не отправляет сама: публикуете отчёт вы."), "au-soft", wrap=True),
                Gtk.ScrolledWindow(child=prev, vexpand=True, css_classes=["au-dev"]), box(H, 10, btn(tr("Скопировать"), copy, "au-pill"), Gtk.Box(hexpand=True), btn(tr("Открыть GitHub"), send, "au-pill", "suggested-action")), margin_top=6, margin_bottom=20, margin_start=22, margin_end=22)
        tv = Adw.ToolbarView(content=c)
        tv.add_top_bar(Adw.HeaderBar())
        d.set_child(tv)
        d.present(self)
        osn = GLib.get_os_info("PRETTY_NAME") or "?"
        base = [f"Auralis {VERSION}", f"{osn}, Linux {platform.release()}, {platform.machine()}", f"{os.environ.get('XDG_CURRENT_DESKTOP', '?')} / {os.environ.get('XDG_SESSION_TYPE', '?')}",
                f"GTK {Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}, libadwaita {Adw.get_major_version()}.{Adw.get_minor_version()}, {self.get_native().get_renderer().__class__.__name__}", time.strftime("%Y-%m-%d %H:%M")]
        prev.get_buffer().set_text("\n".join(base))
        self.cl.call("diag", cb=lambda r: prev.get_buffer().set_text("\n".join(base + [f"{k}: {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in r.items() if k != "log"] + ["", *r["log"]])))

    def welcome(self):
        d = Adw.Dialog(content_width=560)
        ic = Gtk.Image(icon_name=APP_ID, pixel_size=96)
        c = box(V, 14, ic, lbl(tr("Добро пожаловать в Auralis"), "title-1", x=.5, wrap=True, justify=Gtk.Justification.CENTER), lbl(tr("Программа уже улучшает звук всей системы. Окно можно закрыть, улучшение продолжит работать."), x=.5, wrap=True, justify=Gtk.Justification.CENTER))
        for i, t, x in (("auralis-studio-symbolic", "Выберите сцену", "Музыка, кино, игры, ночь: всё настроится сразу."), ("auralis-headphones-symbolic", "Найдите свои наушники", "Коррекция сделана по измерениям тысяч моделей."), ("auralis-boost-symbolic", "Прибавляйте с умом", "Начните с небольшой громкости: усиление заметное, а слух один.")):
            q = Gtk.CenterBox(css_classes=["au-disc"], valign=Gtk.Align.CENTER)
            q.set_center_widget(Gtk.Image(icon_name=i, pixel_size=20))
            c.append(box(H, 14, q, box(V, 1, lbl(tr(t), "heading"), lbl(tr(x), "au-soft", wrap=True), hexpand=True), css=["au-card"]))
        c.append(btn(tr("Начать"), lambda *_: d.close(), "pill", "suggested-action", halign=Gtk.Align.CENTER))
        for k in ("top", "bottom", "start", "end"):
            c.set_property("margin-" + k, 26)
        d.set_child(c)
        d.connect("closed", lambda *_: self.cl.option("welcome", True))
        d.present(self)


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.cl, self.look, self.page, self.greeted = None, None, "studio", False
        self.win, self.mini, self.size = None, None, (1240, 860)          # mini: None - ещё не знаем, как закрыли в прошлый раз

    def do_startup(self):
        Adw.Application.do_startup(self)
        GLib.set_application_name(NAME)
        Gtk.Window.set_default_icon_name(APP_ID)
        dp = Gdk.Display.get_default()
        if ICONS:
            th = Gtk.IconTheme.get_for_display(dp)
            th.add_search_path(ICONS)
            th.add_search_path(os.path.dirname(ICONS))
        css = Gtk.CssProvider()
        css.load_from_path(os.path.join(HERE, "style.css"))
        Gtk.StyleContext.add_provider_for_display(dp, css, 600)
        self.dyn = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(dp, self.dyn, 601)
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        self.paint(resolve("aurora", None, None))
        Adw.StyleManager.get_default().connect("notify::dark", lambda *_: self.look and self.paint(self.look[1]))
        a = Gio.SimpleAction.new("quit", None)
        a.connect("activate", lambda *_: [w.close() for w in self.get_windows()])
        self.add_action(a)
        self.set_accels_for_action("app.quit", ["<Control>q", "<Control>w"])
        self.start_service()
        self.cl = Client()
        self.cl.connect("quit", lambda *_: self.quit())            # службу закрыли полностью: окну без неё делать нечего

    def start_service(self):
        """Обычно службу поднимает systemd или D-Bus. Если их нет (запуск из папки с исходниками) - запускаем сами."""
        if os.path.exists("/usr/share/dbus-1/services/" + APP_ID + ".Service.service") and HERE.startswith("/usr"):
            Gio.bus_get_sync(Gio.BusType.SESSION).call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "StartServiceByName", GLib.Variant("(su)", (APP_ID + ".Service", 0)), None, 0, 5000, None, self._started)
        else:
            subprocess.Popen([sys.executable, "-m", "auralis.service"], cwd=os.path.dirname(HERE), start_new_session=True)

    @staticmethod
    def _started(c, res):
        try:
            c.call_finish(res)
        except GLib.Error:                              # сразу после установки сеанс ещё не знает о новой службе
            subprocess.Popen(["sh", "-c", "systemctl --user daemon-reload; systemctl --user restart auralis.service"])

    def paint(self, cols):
        D.set_palette(cols)
        dark = Adw.StyleManager.get_default().get_dark()
        a = D.pal(.45) if dark else D.mix(D.pal(.25), D.rgba("#04222c"), .25)
        lum = .3 * a.red + .59 * a.green + .11 * a.blue
        self.dyn.load_from_string(f":root {{ --accent-bg-color: {a.to_string()}; --accent-fg-color: {'#04181c' if lum > .5 else '#ffffff'}; --accent-color: {(D.pal(.55) if dark else a).to_string()};" + ("--window-bg-color: #0b1218; --view-bg-color: #101a22; --headerbar-bg-color: #0b1218; --popover-bg-color: #16222b; --dialog-bg-color: #111c24; --card-bg-color: rgb(255 255 255 / 6%); --sidebar-bg-color: #0b1218; --window-fg-color: #ffffff;" if dark else "--window-bg-color: #eef3f6; --headerbar-bg-color: #eef3f6; --sidebar-bg-color: #eef3f6; --window-fg-color: #14242d; --headerbar-fg-color: #14242d; --sidebar-fg-color: #14242d; --view-fg-color: #14242d; --card-fg-color: #14242d;") + " }")

    def redraw(self, x):
        x.queue_draw()
        if isinstance(x, D.Visual):
            x.queue_resize()
        c = x.get_first_child()
        while c:
            self.redraw(c)
            c = c.get_next_sibling()

    def appearance(self, s):
        """Применить вид из настроек. True - окно пересоздано (сменился язык)."""
        o = s["options"]
        if (o.get("effects", True) and not (s.get("save") or {}).get("on")) != D.PAL["fx"]:
            D.set_effects(not D.PAL["fx"])
            st = Gtk.Settings.get_default()
            if D.PAL["fx"]:
                st.reset_property("gtk-enable-animations")
            else:
                st.set_property("gtk-enable-animations", False)
            for w in self.get_windows():
                if hasattr(w, "pulse"):
                    w.pulse(D.PAL["fx"])
                self.redraw(w)
        look = (o["theme"], tuple(s["colors"]), o["lang"])
        if look == self.look:
            return False
        old, self.look = self.look, look
        Adw.StyleManager.get_default().set_color_scheme({"dark": Adw.ColorScheme.FORCE_DARK, "light": Adw.ColorScheme.FORCE_LIGHT}.get(look[0], Adw.ColorScheme.DEFAULT))
        self.paint(look[1])
        set_lang(look[2])
        w = self.win
        if self.mini is None:
            self.mini = o["mini"]
        if old is None or old[2] != look[2]:
            GLib.idle_add(self.rebuild, priority=GLib.PRIORITY_DEFAULT)
            return True
        if w:
            GLib.timeout_add(60, lambda: self.redraw(w) or False)
        return False

    def show(self, mini):
        """Перейти в мини-окно или обратно. Выбор запоминается до следующего запуска."""
        if mini != self.mini and self.cl.online:
            self.mini = mini
            self.cl.option("mini", mini)
            self.rebuild()

    def rebuild(self):
        old = self.win
        if isinstance(old, Window):
            self.page = old.stack.get_visible_child_name() or self.page
            sz = old.get_default_size()
            self.size = tuple(sz) if sz[0] > 0 else self.size
        w = self.win = (Mini if self.mini else Window)(self, self.cl, self.page)
        if not self.mini:
            w.set_default_size(*self.size)
        w.present()
        if old:
            old.finish()
        if not self.mini and not self.cl.opt("welcome") and not self.greeted and not os.environ.get("AURALIS_SHOT"):
            self.greeted = True
            GLib.timeout_add(500, lambda: w.welcome() and False)
        return False

    def do_command_line(self, cl):
        a = cl.get_arguments()[1:]
        if "--version" in a:
            cl.print_literal(f"Auralis {VERSION}\n")
            return 0
        if "--page" in a[:-1] and a[a.index("--page") + 1] in [c.key for c in PAGES]:
            self.page = a[a.index("--page") + 1]
            self.want(False)
        elif "--mini" in a:
            self.want(True)
        self.activate()
        return 0

    def want(self, mini):
        if self.look:
            self.show(mini)
        else:
            self.mini = mini

    def do_activate(self):
        w = self.win if self.win in self.get_windows() else None
        if w:
            if isinstance(w, Window):
                w.go(self.page)
            w.present()
            return
        w = self.win = (Mini if self.mini else Window)(self, self.cl, self.page)
        if self.look:
            w.present()
        else:                                            # вид и размер окна знает служба: ждём её ответ, чтобы окно не перескакивало на глазах
            GLib.timeout_add(1200, lambda: self.look is None and self.win.present() or False)


def main():
    return App().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
