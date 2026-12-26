#!/usr/bin/env python3
"""Проверка службы в живом PipeWire с двумя мнимыми устройствами (запускать в отдельном сеансе)."""
import json, os, subprocess as sp, sys, time
import numpy as np
from gi.repository import Gio, GLib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from auralis import BUS, IFACE, PATH
os.environ["AURALIS_TEST"] = "1"; os.environ["LC_ALL"] = "C.UTF-8"
sh = lambda c: sp.run(c, shell=True, capture_output=True, text=True).stdout.strip()
svc = sp.Popen([sys.executable, "-m", "auralis.service"], cwd=os.path.join(os.path.dirname(__file__), "..")); bus = Gio.bus_get_sync(Gio.BusType.SESSION); bad = 0
def m(meth, sig=None, *a): return bus.call_sync(BUS, PATH, IFACE, meth, GLib.Variant(sig, a) if sig else None, None, 0, 5000, None).unpack()
def call(c, **a): return json.loads(m("Call", "(ss)", c, json.dumps(a))[0])
st = lambda: json.loads(m("GetState")[0]); vol = lambda s: int(sh(f"pactl get-sink-volume {s}").split("/")[1].strip(" %"))
def ok(n, c, i=""):
    global bad; bad += not c; print(("  ✓ " if c else "  ✗ ") + n, i)
def where(i): x = {l.split()[0]: l.split()[1] for l in sh('pactl list short sinks').split('\n')}; return next((x.get(l.split()[1]) for l in sh('pactl list short sink-inputs').split('\n') if l.split()[0] == str(i)), None)
def rec(s, t=1.0):
    sp.run(f"timeout {t} parec --latency-msec=50 -d {s}.monitor --format=float32le --channels=2 --rate=48000 > /tmp/r.raw", shell=True); x = np.fromfile("/tmp/r.raw", np.float32); x = x[:len(x) // 2 * 2].reshape(-1, 2)[len(x) // 4:]; return float(np.abs(x).max()) if len(x) else -1
A, B = "alsa_output.speakers", "bluez_output.headset"; sh(f"pactl set-sink-volume {A} 40%; pactl set-sink-volume {B} 70%")
time.sleep(2.5); ok("Auralis стал устройством по умолчанию", sh("pactl get-default-sink") == "auralis"); ok("громкость взята у устройства", vol("auralis") == 40, f"{vol('auralis')} %")
sh("sox -n -r 48000 -c 2 /tmp/s.wav synth 90 sine 440 vol 0.25"); pl = sp.Popen(["paplay", "/tmp/s.wav"]); time.sleep(1.2); s = st()
ok("приложение видно в микшере", len(s["apps"]) == 1, s["apps"][:1]); a0 = rec(A); ok("звук идёт на устройство", abs(a0 - .25 * .4 ** 3 * (0 + 1)) < .01 or abs(a0 - .25) < .01, f"{a0:.3f}")
t = time.time(); sh("pactl set-sink-volume auralis 60%"); 
while vol(A) != 60 and time.time() - t < 2: time.sleep(.01)
ok("громкость сразу передана устройству", vol(A) == 60, f"за {(time.time()-t)*1000:.0f} мс"); sh(f"pactl set-sink-volume {A} 30%"); time.sleep(1); 
sh("pactl set-sink-volume auralis 31%"); time.sleep(.8); sh(f"pactl set-sink-volume {A} 55%"); time.sleep(1); ok("кнопки на самом устройстве тоже работают", vol("auralis") == 55, f"{vol('auralis')} %")
sh("pactl set-sink-mute auralis 1"); time.sleep(.5); ok("без звука", "yes" in sh(f"pactl get-sink-mute {A}")); sh("pactl set-sink-mute auralis 0"); time.sleep(.5); ok("звук вернулся", "no" in sh(f"pactl get-sink-mute {A}"))
sh(f"pactl set-default-sink {B}"); time.sleep(1.5); s = st(); ok("выбор в настройках системы = смена вывода", s["device"]["key"].startswith(B) and sh("pactl get-default-sink") == "auralis" and vol("auralis") == 70, f"{s['device']['name']} {vol('auralis')} %"); ok("наушники распознаны", s["device"]["kind"] == "headphones"); ok("звук идёт в наушники, а не в колонки", rec(B) > .02 and rec(A) < .001)
call("headphone", name="Тест", pre=-3, filters=[[1, 1000, 5, 1]]); ok("коррекция включена", st()["params"]["hp.on"] == 1); call("output", name=A); time.sleep(1.2); ok("на колонках коррекции нет", st()["params"]["hp.on"] == 0 and vol("auralis") == 55); call("output", name=B); time.sleep(1.2); ok("в наушниках она вернулась", st()["params"]["hp.on"] == 1)
nid = lambda: sh("pactl list short sinks | grep -w auralis | cut -f1"); node0 = nid(); call("scene", id="movie"); time.sleep(1); s = st(); ok("сцена «Кино»: устройство то же самое", node0 == nid() and "8ch" in sh("pactl list short sinks | grep auralis") and s["scene"] == "movie", sh("pactl list short sinks | grep auralis")); ok("приложение вернулось в Auralis", rec(B) > .02 and sh("pactl get-default-sink") == "auralis")
call("bind", scene="movie"); call("output", name=A); time.sleep(1); call("scene", id="pure"); time.sleep(2); call("output", name=B); time.sleep(2.5); ok("сцена, закреплённая за устройством, включилась сама", st()["scene"] == "movie")
call("eq", id="rock"); m("Set", "(a{sd})", {"eq.mode": 1.0}); s = st(); ok("10 → 31 полоса", s["eq"] == "rock" and s["params"]["eq.b30"] == 4 and s["params"]["eq.b17"] == -1.0, s["params"]["eq.b17"]); m("Set", "(a{sd})", {"eq.b3": 5.0}); call("eq_save", name="Моя"); call("scene_save", name="Дом"); s = st(); ok("свои кривые и сцены сохраняются", s["eq"] == "u:Моя" and s["scene"] == "u:Дом")
i = s["apps"][0]["id"]; call("app_volume", id=i, v=130); time.sleep(.5); ok("громкость приложения 130 %", st()["apps"][0]["vol"] == 130); call("app_direct", name="paplay", on=True); t = time.time()
while where(i) != B and time.time() - t < 4: time.sleep(.05)
ok("приложение мимо обработки", where(i) == B, f"за {time.time()-t:.1f} с"); call("app_direct", name="paplay", on=False); time.sleep(1)
call("scene", id="pure"); time.sleep(2); m("Set", "(a{sd})", {"power": 0.0}); sp_, me = m("GetFrame", "(u)", 48); ok("данные для графиков", len(sp_) == 48 and me[9] == 1 and max(sp_) > 60); t = time.time(); [m("GetFrame", "(u)", 96) for _ in range(200)]; print(f"   кадр графика: {(time.time()-t)*5:.2f} мс"); call("test", ch=1); time.sleep(.6); print("   диагностика:", {k: v for k, v in call("diag").items() if k != "log"})
call("option", key="enabled", value=False); time.sleep(1); ok("полное отключение: звук напрямую", sh("pactl get-default-sink") == B and "auralis" not in sh("pactl list short sinks") and rec(B) > .02); call("option", key="enabled", value=True); time.sleep(2.5); ok("включается обратно", sh("pactl get-default-sink") == "auralis")
exp = call("export"); call("reset"); time.sleep(.5); ok("сброс", not st()["scenes"][-1]["user"]); call("import", data=exp); time.sleep(1); ok("импорт настроек", st()["scenes"][-1]["user"])
time.sleep(1.5); svc.terminate(); svc.wait(5); time.sleep(.5); ok("после выхода система на своём устройстве", sh("pactl get-default-sink") == B and rec(B) > .02); pl.kill()
svc = sp.Popen([sys.executable, "-m", "auralis.service"], cwd=os.path.join(os.path.dirname(__file__), ".."), stderr=sp.DEVNULL); time.sleep(3); ok("настройки пережили перезапуск", any(x["user"] for x in st()["scenes"]))
svc.kill(); time.sleep(1); ok("даже после сбоя звук остаётся", sh("pactl get-default-sink") in (A, B)); print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
