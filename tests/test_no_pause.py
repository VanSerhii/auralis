#!/usr/bin/env python3
"""Музыка не должна вставать на паузу при смене режимов. Мнимый плеер с MPRIS получает команду Pause от WirePlumber, если его устройство исчезает."""
import ctypes as C, json, os, subprocess as sp, sys, threading, time
from gi.repository import Gio, GLib
ROOT = os.environ.get("AU_ROOT") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); BUS = "io.github.vanserhii.Auralis.Service"; PATH = "/io/github/vanserhii/Auralis"
if sys.argv[1:] == ["player"]:
    X = '<node><interface name="org.mpris.MediaPlayer2"><property name="Identity" type="s" access="read"/><property name="CanQuit" type="b" access="read"/></interface><interface name="org.mpris.MediaPlayer2.Player"><method name="Pause"/><method name="Play"/><method name="PlayPause"/><method name="Stop"/><property name="PlaybackStatus" type="s" access="read"/><property name="CanPause" type="b" access="read"/><property name="CanControl" type="b" access="read"/><property name="CanPlay" type="b" access="read"/></interface></node>'
    def call(c, s, p, i, me, a, inv): open("/tmp/pauses", "a").write(me + "\n"); inv.return_value(None)
    def get(c, s, p, i, n): return GLib.Variant("s", "Playing" if n == "PlaybackStatus" else "Test") if n in ("Identity", "PlaybackStatus") else GLib.Variant("b", True)
    b = Gio.bus_get_sync(Gio.BusType.SESSION); [b.register_object_with_closures2("/org/mpris/MediaPlayer2", i, call, get, None) for i in Gio.DBusNodeInfo.new_for_xml(X).interfaces]; Gio.bus_own_name_on_connection(b, "org.mpris.MediaPlayer2.test", 0, None, None)
    class Sp(C.Structure): _fields_ = [("f", C.c_int), ("r", C.c_uint32), ("c", C.c_uint8)]
    L = C.CDLL("libpulse-simple.so.0"); L.pa_simple_new.restype = C.c_void_p; L.pa_simple_write.argtypes = [C.c_void_p, C.c_char_p, C.c_size_t, C.c_void_p]
    h = L.pa_simple_new(None, b"TestPlayer", 1, None, b"song", C.byref(Sp(3, 48000, 2)), None, None, None); d = open("/tmp/s.wav", "rb").read()[44:]
    threading.Thread(target=lambda: [L.pa_simple_write(h, d[i:i + 19200], 19200, None) for i in range(0, len(d) - 19200, 19200)], daemon=True).start(); GLib.MainLoop().run()
os.environ["AURALIS_TEST"] = "1"; bad = 0; bus = Gio.bus_get_sync(Gio.BusType.SESSION); sh = lambda c: sp.run(c, shell=True, capture_output=True, text=True).stdout.strip()
call = lambda c, **a: bus.call_sync(BUS, PATH, BUS, "Call", GLib.Variant("(ss)", (c, json.dumps(a))), None, 0, 6000, None)
start = lambda: sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=sp.DEVNULL)
sh("sox -n -r 48000 -c 2 /tmp/s.wav synth 200 sine 440 vol 0.2"); open("/tmp/pauses", "w"); svc = start(); time.sleep(3); p = sp.Popen([sys.executable, "-W", "ignore", __file__, "player"]); time.sleep(3)
def step(n, f, t=3.5):
    global bad; open("/tmp/pauses", "w").close(); f(); time.sleep(t); k = open("/tmp/pauses").read().split().count("Pause"); bad += k > 0; print(("  ✓ " if not k else "  ✗ ") + n, "" if not k else "плеер поставлен на паузу", flush=True)
for s in ("movie", "game", "concert", "pure", "laptop", "voice"): step("сцена " + s, lambda: call("scene", id=s))
for s in ("51", "71", "3d", "off"): step("объём " + s, lambda: call("space", mode=s))
step("вывод на другое устройство", lambda: call("output", name="bluez_output.headset")); step("Auralis выключен", lambda: call("option", key="enabled", value=False)); step("Auralis включён", lambda: call("option", key="enabled", value=True))
step("служба остановлена (обновление программы)", lambda: (svc.terminate(), svc.wait())); svc = start(); time.sleep(3); step("и запущена снова", lambda: None, 1); step("Auralis закрыт полностью", lambda: call("quit")); rc = svc.poll(); own = bus.call_sync("org.freedesktop.DBus", "/", "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (BUS,)), None, 0, 2000, None).unpack()[0]; s = sh("LC_ALL=C pactl list sink-inputs"); good = rc == 0 and not own and "auralis" not in sh("pactl list short sinks") and "Corked: no" in s; bad += not good; print(("  ✓ " if good else "  ✗ ") + "служба завершилась, музыка играет на устройстве", rc, own, sh("pactl get-default-sink")); svc = start(); time.sleep(3); p.kill(); svc.terminate(); svc.wait(); print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
