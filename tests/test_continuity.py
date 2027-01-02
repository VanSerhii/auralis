#!/usr/bin/env python3
"""Звук идёт без разрывов: пишем, что реально дошло до устройства, и ищем пустые куски и щелчки."""
import json, os, subprocess as sp, sys, time
import numpy as np
from gi.repository import Gio, GLib
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, ROOT)
from auralis import BUS, IFACE, PATH
os.environ["AURALIS_TEST"] = "1"; os.environ["LC_ALL"] = "C.UTF-8"; SR = 48000; bad = 0
sh = lambda c: sp.run(c, shell=True, capture_output=True, text=True).stdout.strip()
def rec(t=4.0, during=None):
    p = sp.Popen(f"timeout {t} parec --latency-msec=100 -d alsa_output.speakers.monitor --format=float32le --channels=2 --rate={SR} > /tmp/r.raw", shell=True)
    if during: time.sleep(.8); during()
    p.wait(); x = np.fromfile("/tmp/r.raw", np.float32); return x[:len(x) // 2 * 2].reshape(-1, 2)[SR // 2:, 0].astype(float)
def gaps(x):                       # самые длинные участки полной тишины посреди звука
    q = np.r_[0, (np.abs(x) < 1e-6).astype(int), 0]; d = np.diff(q); r = np.where(d == -1)[0] - np.where(d == 1)[0]; return int((r >= 24).sum())
def clicks(x):                     # всплески выше 12 кГц: в тестовом сигнале их нет
    h = x[4:] - 4 * x[3:-1] + 6 * x[2:-2] - 4 * x[1:-3] + x[:-4]; return int((np.diff(np.where(np.abs(h) > .02 * np.abs(x).max())[0], prepend=-999) > 60).sum())
def ok(n, x, allow=0):
    global bad; g, c = gaps(x), clicks(x); good = np.abs(x).max() > .01 and not g and c <= allow; bad += not good; print(("  ✓ " if good else "  ✗ ") + n, f"пустот {g}, щелчков {c}, уровень {np.abs(x).max():.2f}", flush=True)
def dbus(m, sig, *a): return Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(BUS, PATH, IFACE, m, GLib.Variant(sig, a), None, 0, 5000, None).unpack()
call = lambda c, **a: dbus("Call", "(ss)", c, json.dumps(a)); setp = lambda **d: dbus("Set", "(a{sd})", {k.replace("_", "."): float(v) for k, v in d.items()})
sh("sox -n -r 48000 -c 2 /tmp/s.wav synth 400 sine 440 synth sine mix 97 vol 0.25"); sh("sox -n -r 48000 -c 6 /tmp/s6.wav synth 400 sine 440 vol 0.2")
svc = sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=sp.DEVNULL); time.sleep(3)
play = lambda f="/tmp/s.wav", l=100: sp.Popen(["paplay", f"--latency-msec={l}", f]); p = play(); time.sleep(1.5)
ok("сразу после запуска, ничего не настроено", rec())
for q in (128, 256, 1024, 4096, 8192): sh(f"pw-metadata -n settings 0 clock.force-quantum {q}"); time.sleep(1); ok(f"буфер {q}", rec())
sh("pw-metadata -n settings 0 clock.force-quantum 0")
for r in (44100, 96000): sh(f"pw-metadata -n settings 0 clock.force-rate {r}"); time.sleep(1.5); ok(f"частота устройства {r}", rec())
sh("pw-metadata -n settings 0 clock.force-rate 0"); time.sleep(1)
for s in ("music", "movie", "game", "concert", "voice", "night", "laptop"): call("scene", id=s); time.sleep(2.5); ok(f"сцена {s}", rec(3))
p6 = play("/tmp/s6.wav"); call("scene", id="movie"); time.sleep(2.5); ok("две программы, одна в 5.1", rec()); p6.kill(); call("scene", id="pure"); time.sleep(2)
def knobs():
    for i in range(60): setp(boost=i % 12 / 2, eq_b1=i % 10, sp_amt=i % 10 / 10); time.sleep(.03)
ok("крутим ручки на ходу", rec(4, knobs), 4); setp(boost=0, eq_b1=0)
def vol():
    for i in range(12): sh(f"pactl set-sink-volume auralis {100 - i * 5 if i < 6 else 45 + i * 5}%"); time.sleep(.15)
x = rec(4, vol); f = np.abs(x[4:] - 4 * x[3:-1] + 6 * x[2:-2] - 4 * x[1:-3] + x[:-4]).max() / np.abs(x).max(); ok(f"громкость кнопками, сила щелчка {f:.3f}", x, 99 if f < .12 else 0)   # шагов много, но мелких; одной ступенькой было 0,3
sh("pactl set-sink-volume auralis 100%"); time.sleep(.5)
def power():
    for i in range(8): setp(power=i % 2); time.sleep(.2)
ok("включение и выключение обработки", rec(4, power)); time.sleep(.3)
load = [sp.Popen(["nice", "sh", "-c", "while :; do :; done"]) for _ in range(os.cpu_count())]; time.sleep(.5); ok("процессор занят полностью", rec()); [x.kill() for x in load]
time.sleep(10); ok("через минуту работы", rec(6)); p.kill(); time.sleep(6); p = play(); time.sleep(1.5); ok("после паузы и засыпания устройства", rec()); p.kill(); svc.terminate(); svc.wait()
print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
