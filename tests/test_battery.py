#!/usr/bin/env python3
"""Экономия от батареи: подставная служба питания, отключение и возврат, компьютер без батареи (в отдельном сеансе)."""
import json, os, subprocess as sp, sys, time
from gi.repository import Gio, GLib
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, ROOT); from auralis import BUS, IFACE, PATH
if sys.argv[1:] == ["power"]:
    X = '<node><interface name="org.freedesktop.UPower"><property name="OnBattery" type="b" access="read"/><method name="Put"><arg type="b" direction="in"/></method></interface><interface name="org.freedesktop.UPower.Device"><property name="Type" type="u" access="read"/><property name="IsPresent" type="b" access="read"/></interface></node>'
    n, v, c = Gio.DBusNodeInfo.new_for_xml(X), {"on": False}, Gio.bus_get_sync(Gio.BusType.SYSTEM)
    def call(c, s, p, i, m, a, inv):
        v["on"] = a.unpack()[0]; c.emit_signal(None, "/org/freedesktop/UPower", "org.freedesktop.DBus.Properties", "PropertiesChanged", GLib.Variant("(sa{sv}as)", ("org.freedesktop.UPower", {"OnBattery": GLib.Variant("b", v["on"])}, []))); inv.return_value(None)
    get = lambda c, s, p, i, k: GLib.Variant("b", v["on"]) if k == "OnBattery" else GLib.Variant("u", 2) if k == "Type" else GLib.Variant("b", True)
    c.register_object("/org/freedesktop/UPower", n.interfaces[0], call, get, None); c.register_object("/org/freedesktop/UPower/devices/DisplayDevice", n.interfaces[1], None, get, None)
    Gio.bus_own_name_on_connection(c, "org.freedesktop.UPower", 0, None, None); GLib.MainLoop().run()
os.environ["AURALIS_TEST"] = "1"; os.environ["LC_ALL"] = "C.UTF-8"; os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"]; bad = 0
bus = Gio.bus_get_sync(Gio.BusType.SESSION); m = lambda n, sig=None, *a: bus.call_sync(BUS, PATH, IFACE, n, GLib.Variant(sig, a) if sig else None, None, 0, 8000, None).unpack()
save = lambda: json.loads(m("GetState")[0])["save"]; call = lambda c, **a: m("Call", "(ss)", c, json.dumps(a))
put = lambda v: (bus.call_sync("org.freedesktop.UPower", "/org/freedesktop/UPower", "org.freedesktop.UPower", "Put", GLib.Variant("(b)", (v,)), None, 0, 3000, None), time.sleep(.5))
def ok(n, c, i=""):
    global bad; bad += not c; print(("  ✓ " if c else "  ✗ ") + n, i, flush=True)
svc = sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=open("/tmp/bt.log", "w")); time.sleep(3)
ok("без батареи экономии нет", save() == {"has": False, "on": False}, save())
pw = sp.Popen([sys.executable, __file__, "power"]); time.sleep(2); ok("батарея появилась, зарядка подключена", save() == {"has": True, "on": False}, save())
put(True); ok("отключили зарядку", save() == {"has": True, "on": True}); call("option", key="saver", value=False); ok("экономию выключили", not save()["on"]); call("option", key="saver", value=True); ok("включили обратно", save()["on"])
if os.environ.get("KEEP"): print("KEEP", flush=True); sp.run(os.environ["KEEP"], shell=True)
put(False); ok("вернули зарядку", not save()["on"]); put(True); pw.kill(); time.sleep(1); ok("служба питания пропала", save() == {"has": False, "on": False}, save())
svc.terminate(); ok("служба закрылась", svc.wait() == 0); ok("ошибок нет", "Traceback" not in open("/tmp/bt.log").read()); print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
