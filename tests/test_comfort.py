#!/usr/bin/env python3
"""Отмена, сравнение на равной громкости, таймер сна и палитры в живом PipeWire (запускать в отдельном сеансе)."""
import json, os, subprocess as sp, sys, time
import numpy as np
from gi.repository import Gio, GLib
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, ROOT); from auralis import BUS, IFACE, PATH
os.environ["AURALIS_TEST"] = "1"; os.environ["LC_ALL"] = "C.UTF-8"; bad = 0; sh = lambda c: sp.run(c, shell=True, capture_output=True, text=True).stdout.strip()
bus = Gio.bus_get_sync(Gio.BusType.SESSION); m = lambda n, sig=None, *a: bus.call_sync(BUS, PATH, IFACE, n, GLib.Variant(sig, a) if sig else None, None, 0, 5000, None).unpack()
call = lambda c, **a: json.loads(m("Call", "(ss)", c, json.dumps(a))[0]); st = lambda: json.loads(m("GetState")[0]); setp = lambda **d: m("Set", "(a{sd})", {k.replace("_", "."): float(v) for k, v in d.items()}); P = lambda k: st()["params"][k]
def ok(n, c, i=""):
    global bad; bad += not c; print(("  ✓ " if c else "  ✗ ") + n, i, flush=True)
def rec(t, d="alsa_output.speakers.monitor"):
    sp.run(f"timeout {t} parec --latency-msec=100 -d {d} --format=float32le --channels=2 --rate=48000 > /tmp/r.raw", shell=True); x = np.fromfile("/tmp/r.raw", np.float32); return x[:len(x) // 2 * 2].reshape(-1, 2)[4800:].astype(float)
rms = lambda x: 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-9)
svc = sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=open("/tmp/comf.log", "w")); time.sleep(3)
print("Отмена"); ok("в начале отменять нечего", st()["undo"] == [0, 0])
for i in range(40): setp(boost=i / 8); time.sleep(.01)
ok("движение ручки - один шаг", st()["undo"] == [1, 0], st()["undo"]); call("undo"); ok("ручка вернулась", P("boost") == 0 and st()["undo"] == [0, 1]); call("redo"); ok("повтор", abs(P("boost") - 39 / 8) < .01)
call("scene", id="movie"); call("scene", id="night"); a = st(); setp(bass_amt=.9); setp(eq_b3=7); call("undo"); ok("полоса эквалайзера", P("eq.b3") == a["params"]["eq.b3"] and st()["eq"] == a["eq"]); call("undo"); b = st(); ok("после правки снова сцена «Ночь»", b["scene"] == "night" and b["params"] == a["params"]); call("undo"); ok("предыдущая сцена и её объём", st()["scene"] == "movie" and st()["space"] == "51")
setp(power=0); n = st()["undo"]; setp(power=1); ok("включение и выключение шагом не считается", st()["undo"] == n); call("scene", id="movie"); ok("та же сцена шагом не считается", st()["undo"] == n, (n, st()["undo"]))
call("scene_save", name="Моя"); call("eq_save", name="Кривая"); call("headphone", name="Тест", pre=-3, filters=[[1, 1000, 5, 1]]); call("option", key="palette", value="ruby"); w = st(); call("scene_delete", id="u:Моя"); call("undo"); ok("удалённая сцена вернулась", any(x["id"] == "u:Моя" for x in st()["scenes"]) and st()["scene"] == "u:Моя")
call("option", key="panel_spectrum", value=False); w = st(); call("reset"); ok("сброс", not any(x["user"] for x in st()["scenes"]) and st()["options"]["panel_spectrum"]); call("undo"); r = st(); ok("сброс отменён целиком", r["scenes"] == w["scenes"] and r["params"] == w["params"] and r["options"] == w["options"] and r["headphone"] == w["headphone"] and r["eqs"] == w["eqs"], [k for k in ("scenes", "params", "options", "headphone", "eqs") if r[k] != w[k]]); call("headphone")
print("Палитры"); call("option", key="palette", value="custom"); call("option", key="colors", value=["#000000", "#ff8800", "#ffffff"]); c = st()["colors"]; ok("своя, чёрный осветлён", c[1:] == ["#ff8800", "#ffffff"] and c[0] != "#000000", c); 
try: call("option", key="colors", value=["красный"]); ok("неверный цвет не проходит", False)
except GLib.Error: ok("неверный цвет не проходит", True)
call("option", key="palette", value="system"); a = st()["colors"]; sh("gsettings set org.gnome.desktop.interface accent-color purple"); time.sleep(.5); ok("цвет системы", st()["colors"] != a, st()["colors"])
print("Сравнение"); call("scene", id="pure"); setp(boost=6); sh("sox -n -r 48000 -c 2 /tmp/pn.wav synth 120 pinknoise vol 0.25"); pl = sp.Popen(["paplay", "/tmp/pn.wav"]); time.sleep(6); w = rec(2.5); call("compare", on=True); time.sleep(.4); d = rec(2.5); s = st(); call("compare", on=False); setp(power=0); time.sleep(.4); o = rec(2.5); setp(power=1)
ok("громкость одинаковая", abs(rms(w) - rms(d)) < .7 and s["compare"], f"стало {rms(w):.1f}, было {rms(d):.1f}, без выравнивания {rms(o):.1f} дБ"); call("compare", on=True); setp(power=0); ok("выключение прерывает сравнение", not st()["compare"]); setp(power=1)
print("Таймер сна"); call("sleep", min=30); ok("запущен", 1795 < st()["sleep"]["left"] <= 1800); call("sleep", min=0); ok("выключен", st()["sleep"] is None)
ref = rms(rec(4)); call("sleep", min=.2); x = rec(11); q = [rms(x[int(k * 48000):int(k * 48000) + 12000]) for k in (1, 10.3)]; ok("звук стихает", q[1] < q[0] - 3); call("sleep", min=0); time.sleep(1.2); now = rms(rec(4)); ok("передумали во время затихания: звук вернулся", abs(now - ref) < 1, f"было {ref:.1f}, стало {now:.1f} дБ")
MP = '''import subprocess as s,os,signal
from gi.repository import Gio,GLib
X="<node><interface name='org.mpris.MediaPlayer2.Player'><method name='Pause'/></interface></node>"
b=Gio.bus_get_sync(2); l=GLib.MainLoop()
def f(c,se,p,i,m,a,v): open("/tmp/paused","w").write(m); s.run(["pkill","-x","paplay"]); v.return_value(None); GLib.timeout_add(200,l.quit)
b.register_object("/org/mpris/MediaPlayer2",Gio.DBusNodeInfo.new_for_xml(X).interfaces[0],f,None,None); Gio.bus_own_name_on_connection(b,"org.mpris.MediaPlayer2.test",0,None,None); l.run()'''
sh("rm -f /tmp/paused"); mp = sp.Popen([sys.executable, "-W", "ignore", "-c", MP]); call("sleep", min=.15); time.sleep(12); ok("плеер получил паузу, звук не выключен", os.path.exists("/tmp/paused") and st()["sleep"] is None and "no" in sh("pactl get-sink-mute auralis")); mp.kill()
pl = sp.Popen(["paplay", "/tmp/pn.wav"]); time.sleep(1.5); ok("новая музыка звучит в полную силу", abs(rms(rec(2)) - q[0]) < 1.5); call("sleep", min=.15); time.sleep(12.5); ok("программа без паузы: включено «без звука»", "yes" in sh("pactl get-sink-mute auralis") and st()["sleep"] is None); sh("pactl set-sink-mute auralis 0"); time.sleep(1); ok("звук включили - он прежней силы", abs(rms(rec(2)) - q[0]) < 1.5); pl.kill(); svc.terminate(); svc.wait()
print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
