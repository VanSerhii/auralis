#!/usr/bin/env python3
"""Второе устройство, тише во время звонка, обмен сценами, подбор звука, проверка слуха, заряд Bluetooth - в живом PipeWire."""
import json, os, subprocess as sp, sys, time
import numpy as np
from gi.repository import Gio, GLib
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, ROOT); from auralis import BUS, IFACE, PATH
MAC = "AA_BB_CC_DD_EE_FF"
if sys.argv[1:] == ["bluez"]:                 # подставная служба Bluetooth с наушниками
    c, v = Gio.bus_get_sync(Gio.BusType.SYSTEM), {"p": 80}; dev = "/org/bluez/hci0/dev_" + MAC; V = GLib.Variant
    X = Gio.DBusNodeInfo.new_for_xml('<node><interface name="org.freedesktop.DBus.ObjectManager"><method name="GetManagedObjects"><arg type="a{oa{sa{sv}}}" direction="out"/></method></interface><interface name="t.Put"><method name="Put"><arg type="y" direction="in"/></method></interface></node>')
    def call(c, s, p, i, m, a, inv):
        if m == "Put": v["p"] = a.unpack()[0]; c.emit_signal(None, dev, "org.freedesktop.DBus.Properties", "PropertiesChanged", V("(sa{sv}as)", ("org.bluez.Battery1", {"Percentage": V("y", v["p"])}, []))); inv.return_value(None)
        else: inv.return_value(V("(a{oa{sa{sv}}})", ({dev: {"org.bluez.Battery1": {"Percentage": V("y", v["p"])}, "org.bluez.Device1": {"Address": V("s", MAC.replace("_", ":"))}}},)))
    for i in X.interfaces: c.register_object("/", i, call, None, None)
    Gio.bus_own_name_on_connection(c, "org.bluez", 0, None, None); GLib.MainLoop().run()
os.environ["AURALIS_TEST"] = "1"; os.environ["LC_ALL"] = "C.UTF-8"; os.environ["DBUS_SYSTEM_BUS_ADDRESS"] = os.environ["DBUS_SESSION_BUS_ADDRESS"]; bad = 0; sh = lambda c: sp.run(c, shell=True, capture_output=True, text=True).stdout.strip()
bus = Gio.bus_get_sync(Gio.BusType.SESSION); m = lambda n, sig=None, *a: bus.call_sync(BUS, PATH, IFACE, n, GLib.Variant(sig, a) if sig else None, None, 0, 8000, None).unpack()
call = lambda c, **a: json.loads(m("Call", "(ss)", c, json.dumps(a))[0]); st = lambda: json.loads(m("GetState")[0]); setp = lambda **d: m("Set", "(a{sd})", {k.replace("_", "."): float(v) for k, v in d.items()}); opt = lambda k, v: call("option", key=k, value=v)
def ok(n, c, i=""):
    global bad; bad += not c; print(("  ✓ " if c else "  ✗ ") + n, i, flush=True)
def until(f, t=6):
    e = time.time() + t
    while time.time() < e:
        if f(): return True
        time.sleep(.1)
    return False
def rec(sec, *ds):
    ps = [sp.Popen(f"timeout {sec} parec --latency-msec=40 -d {d} --format=float32le --channels=2 --rate=48000 > /tmp/x{i}.raw", shell=True) for i, d in enumerate(x + ".monitor" for x in ds)]; [p.wait() for p in ps]; return [np.fromfile(f"/tmp/x{i}.raw", np.float32).astype(float).reshape(-1, 2) for i in range(len(ds))]
rms = lambda x: 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-9); S, H = "alsa_output.speakers", "bluez_output.headset"
def lag(a, b):                              # на сколько мс b отстаёт от a: оба записаны в один стереопоток
    n = 1 << 18; q = np.fft.irfft(np.fft.rfft(b[:n // 2], n) * np.conj(np.fft.rfft(a[:n // 2], n)), n); i = int(np.abs(q).argmax()); return (i if i < n // 2 else i - n) / 48, abs(q[i]) / (np.linalg.norm(a[:n // 2]) * np.linalg.norm(b[:n // 2]) + 1e-12)
def both(sec=5):                            # один записывающий поток слушает оба устройства: левый канал - первое, правый - второе
    p = sp.Popen(f"timeout {sec} pw-record --target 0 -P '{{ node.name=ear node.autoconnect=false }}' --channels 2 --rate 48000 --format f32 /tmp/both.wav", shell=True); time.sleep(.5); sh(f"pw-link {S}:monitor_FL ear:input_FL; pw-link {H}:monitor_FL ear:input_FR"); p.wait(); x = np.frombuffer(sp.run("sox /tmp/both.wav -t f32 -", shell=True, capture_output=True).stdout, np.float32).reshape(-1, 2).astype(float); return x[48000:]
sh("pactl load-module module-null-sink media.class=Audio/Source/Virtual sink_name=alsa_input.mic channel_map=mono; pactl set-default-source alsa_input.mic; sox -n -r 48000 -c 2 /tmp/n.wav synth 120 pinknoise vol 0.3")
svc = sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=open("/tmp/ex.log", "w")); time.sleep(3)
pl = sp.Popen(["paplay", "--client-name=Музыка", "/tmp/n.wav"]); time.sleep(2); d0 = call("diag")["dropouts"]
print("второе устройство"); a = rec(3, S, H); ok("выключено: второе молчит", rms(a[1]) < -100 and rms(a[0]) > -40)
opt("second", H); opt("second_on", True); ok("включилось", until(lambda: st()["second"]["on"])); time.sleep(3); x = both(); l, c = lag(x[:, 0], x[:, 1]); ok("оба играют одно и то же", rms(x[:, 1]) > -45 and c > .9, f"{rms(x[:, 0]):.0f} и {rms(x[:, 1]):.0f} дБ, сходство {c:.3f}"); ok("одновременно", abs(l) < 12, f"разница {l:+.1f} мс, {call('diag')['second']}")
g = x[:, 1]; z = np.abs(g[9600:-9600]) < 1e-7; run = max((len(r) for r in "".join("1" if q else "0" for q in z).split("0")), default=0); ok("без пропусков", run < 40, f"самый длинный {run} отсчётов")
opt("second_delay", 80); time.sleep(3); x = both(); l2, c = lag(x[:, 0], x[:, 1]); ok("задержка 80 мс", abs(l2 - l - 80) < 4, f"{l2:+.1f} мс"); opt("second_delay", -60); time.sleep(3); x = both(); l3, c = lag(x[:, 0], x[:, 1]); ok("опережение 60 мс", abs(l3 - l + 60) < 4 and rms(x[:, 0]) > -40, f"{l3:+.1f} мс, {call('diag')['second']}"); opt("second_delay", 0)
vol = lambda n: round(next(float(v.split("/")[1].strip(" %")) for v in [sh(f"pactl get-sink-volume {n}")])); opt("second_vol", 50); call("volume", v=80); ok("громкость второго идёт за первым", until(lambda: vol(S) == 80 and vol(H) == 40), (vol(S), vol(H))); call("volume", v=100); opt("second_vol", 100)
pl.send_signal(19); sh("sleep .1"); pl.send_signal(18); time.sleep(1); ok("основное устройство без пропусков", call("diag")["dropouts"] == d0, call("diag")["dropouts"])
mod = sh("pactl list short modules | grep bluez_output.headset | cut -f1"); sh(f"pactl unload-module {mod}"); ok("второе отключили: звук на первом идёт", until(lambda: not st()["second"]["on"]) and rms(rec(2, S)[0]) > -40); loop = sh("pw-link -l | grep -A2 'auralis.second'"); ok("петли нет", "auralis:" not in loop, loop)
sh(f"pactl load-module module-null-sink sink_name=bluez_output.{MAC}.1 'sink_properties=device.description=Sony'"); time.sleep(1.5); call("output", name=S)
print("тише во время звонка"); opt("duck", True); opt("duck_to", 40); app = lambda n="Музыка": next((a["vol"] for a in st()["apps"] if a["name"] == n), None); v0 = app(); time.sleep(.5); ok("микрофон никто не слушает - громкость прежняя", app() == v0)
mic = sp.Popen("exec parec --client-name=Звонок -d alsa_input.mic > /dev/null", shell=True); vc = sp.Popen(["paplay", "--client-name=Звонок", "/tmp/n.wav"]); ok("музыка стихла", until(lambda: app() == round(v0 * .4)), app()); ok("голос собеседника не тронут", app("Звонок") == 100 and st()["duck"] == ["Звонок"], st()["duck"])
mic.kill(); mic = sp.Popen("exec parec --client-name=Звонок -d alsa_input.mic > /dev/null", shell=True); time.sleep(2); ok("микрофон перезапустился - музыка тихая", app() == round(v0 * .4), app()); mic.kill(); vc.kill(); ok("звонок окончен - громкость вернулась", until(lambda: app() == v0), app())
mic = sp.Popen("exec parec --client-name=Звонок -d alsa_input.mic > /dev/null", shell=True); until(lambda: app() == round(v0 * .4)); time.sleep(1.2); i = next(a["id"] for a in st()["apps"] if a["name"] == "Музыка"); call("app_volume", id=i, v=70); time.sleep(.5); mic.kill(); time.sleep(2.5); ok("громкость, изменённую во время звонка, не трогаем", app() == 70, app()); call("app_volume", id=i, v=100); time.sleep(.3)
mon = sp.Popen(f"exec parec --client-name=Запись -d {S}.monitor > /dev/null", shell=True); time.sleep(1.5); ok("запись звука экрана - не звонок", app() == 100); mon.kill()
mic = sp.Popen("exec parec --client-name=Звонок -d alsa_input.mic > /dev/null", shell=True); until(lambda: app() == 40); time.sleep(.5); svc.kill(); svc.wait(); mic.kill(); svc = sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=open("/tmp/ex2.log", "w")); time.sleep(3.5); ok("служба упала посреди звонка - громкость вернулась", until(lambda: app() == 100), app()); opt("duck", False)
print("сцены"); call("scene", id="cinema" if any(s["id"] == "cinema" for s in st()["scenes"]) else st()["scenes"][2]["id"]); want = {k: v for k, v in st()["params"].items() if not k.startswith(("mic.", "hp.", "ear.", "loud."))}; sid = st()["scene"]; f = call("scene_export", id=sid); call("scene", id="pure"); n = call("scene_import", data=f)["id"]; s = st()
got = {k: s["params"][k] for k in want}; ok("сцена из файла звучит так же", got == want and s["scene"] == n and n.startswith("u:"), [k for k in want if got[k] != want[k]]); ok("второй раз - под другим именем", call("scene_import", data=f)["id"] == n + " 2")
def err(**a):
    try: call("scene_import", **a); return False
    except GLib.Error: return True
ok("чужие файлы не принимаются", err(data={}) and err(data={"auralis": "scene", "space": "x", "params": {}}) and err(data=[1])); call("scene_import", data={**f, "name": "Х" * 200, "params": {**f["params"], "boost": 1e9, "zzz": 1, "eq.b0": "x"}}); ok("странные числа приводятся к разумным", st()["params"]["boost"] == 12 and "zzz" not in st()["params"]); call("scene", id="pure")
print("подбор и проверка слуха"); was = st()["params"]; call("try", gains=[6, 4, 2, 0, 0, 0, 0, 0, 0, 0]); ok("пробная кривая не меняет настройки", st()["params"] == was); call("try"); call("eq_put", name="Мой звук", gains=[3, 2, 1, 0, 0, 0, 0, 1, 2, 3]); ok("кривая сохранена и включена", st()["eq"] == "u:Мой звук" and st()["params"]["eq.b0"] == 3)
pl.kill(); time.sleep(1); call("tone", ear=0, freq=1000, db=-50); time.sleep(1.5); q = rec(2, S)[0]; ok("тон в левом ухе", abs(rms(q[24000:, 0]) + 53) < 1 and rms(q[24000:, 1]) < -90, f"{rms(q[24000:, 0]):.1f} / {rms(q[24000:, 1]):.0f} дБ"); call("hearing", l=[0, 0, 0, 2, 4, 6], r=[0] * 6); s = st(); ok("поправка включена и помнится для этого устройства", s["params"]["ear.on"] == 1 and s["params"]["ear.l5"] == 6 and s["ear"]["has"])
call("output", name=f"bluez_output.{MAC}.1"); ok("на другом устройстве поправки нет", until(lambda: st()["device"]["key"].startswith("bluez") and st()["params"]["ear.on"] == 0)); ok("в отчёт о проблеме слух не попадает", "ear" not in json.dumps(call("diag")["on"]))
print("заряд"); ok("без сведений о заряде ничего не показываем", st()["device"]["bat"] is None); bz = sp.Popen([sys.executable, __file__, "bluez"]); ok("заряд наушников", until(lambda: st()["device"]["bat"] == 80), st()["device"]["bat"]); bus.call_sync("org.bluez", "/", "t.Put", "Put", GLib.Variant("(y)", (12,)), None, 0, 2000, None); ok("стал 12 %", until(lambda: st()["device"]["bat"] == 12)); opt("bt_battery", False); ok("выключается", st()["device"]["bat"] is None); opt("bt_battery", True); bz.kill(); ok("Bluetooth выключили", until(lambda: st()["device"]["bat"] is None))
call("output", name=S); ok("поправка вернулась со своим устройством", until(lambda: st()["params"]["ear.on"] == 1)); time.sleep(.5); svc.terminate(); ok("служба закрылась", svc.wait() == 0); lg = open("/tmp/ex.log").read() + open("/tmp/ex2.log").read(); ok("ошибок нет", "Traceback" not in lg and "ошибка разбора" not in lg, [x for x in lg.split("\n") if "шибка" in x][:5])
print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
