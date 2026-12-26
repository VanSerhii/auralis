# SPDX-License-Identifier: GPL-3.0-only
"""Горячие клавиши через обычный механизм GNOME («Параметры» → «Клавиатура» → «Дополнительные»): работают и без открытого окна, видны и меняются там же."""
import os

from gi.repository import Gio, Gtk

BASE = "org.gnome.settings-daemon.plugins.media-keys"
ROOT = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
HERE = os.path.dirname(os.path.abspath(__file__))
CTL = "/usr/bin/auralis-ctl" if HERE.startswith("/usr") else os.path.abspath(os.path.join(HERE, "..", "packaging", "auralis-ctl"))
SUGGESTED = {"power": "<Super><Alt>a", "scene-next": "<Super><Alt>period", "scene-prev": "<Super><Alt>comma", "boost-up": "<Super><Alt>Page_Up", "boost-down": "<Super><Alt>Page_Down",
             "night": "<Super><Alt>n", "space": "<Super><Alt>v", "mic-mute": "<Super><Alt>m", "undo": "<Super><Alt>z"}
SCHEMAS = ["org.gnome.desktop.wm.keybindings", "org.gnome.shell.keybindings", "org.gnome.mutter.keybindings", "org.gnome.mutter.wayland.keybindings", BASE,
           "org.gnome.shell.extensions.tiling-assistant", "org.gnome.shell.extensions.dash-to-dock", "org.gnome.shell.extensions.ding"]


def available():
    src = Gio.SettingsSchemaSource.get_default()
    return bool(src and src.lookup(BASE, True) and src.lookup(BASE + ".custom-keybinding", True))


def _path(action):
    return ROOT + "auralis-" + "".join(c if c.isascii() and c.isalnum() else "-" if c in "-:" else f"_{ord(c):x}" for c in action) + "/"


def _item(path):
    return Gio.Settings.new_with_path(BASE + ".custom-keybinding", path)


def norm(accel):
    ok, key, mods = Gtk.accelerator_parse(accel)
    return (key, int(mods)) if ok and key else None


def label(accel):
    ok, key, mods = Gtk.accelerator_parse(accel)
    return Gtk.accelerator_get_label(key, mods) if ok and key else accel


def get(action):
    p = _path(action)
    return _item(p).get_string("binding") if p in Gio.Settings.new(BASE).get_strv("custom-keybindings") else ""


def put(action, accel, name):
    root, p = Gio.Settings.new(BASE), _path(action)
    paths, it = root.get_strv("custom-keybindings"), _item(p)
    if accel:
        it.set_string("name", name)
        it.set_string("command", CTL + " '" + action.replace("'", "'\\''") + "'")
        it.set_string("binding", accel)
        if p not in paths:
            root.set_strv("custom-keybindings", paths + [p])
    else:
        for k in ("name", "command", "binding"):
            it.reset(k)
        root.set_strv("custom-keybindings", [x for x in paths if x != p])
    Gio.Settings.sync()


def owner(accel, action):
    """Чем уже занято сочетание. Пустая строка - свободно."""
    want, src = norm(accel), Gio.SettingsSchemaSource.get_default()
    if not want:
        return ""
    for p in Gio.Settings.new(BASE).get_strv("custom-keybindings"):
        if p != _path(action) and norm(_item(p).get_string("binding")) == want:
            return _item(p).get_string("name") or "?"
    for sid in SCHEMAS:
        sch = src.lookup(sid, True)
        if not sch:
            continue
        st = Gio.Settings.new(sid)
        for k in sch.list_keys():
            t = sch.get_key(k).get_value_type().dup_string()
            v = st.get_strv(k) if t == "as" else [st.get_string(k)] if t == "s" else []
            if k != "custom-keybindings" and any(x and "/" not in x and norm(x) == want for x in v):
                return sch.get_key(k).get_summary() or k
    return ""
