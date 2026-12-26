#!/usr/bin/env python3
"""Левый звучит слева, правый - справа: во всех режимах, в наушниках и колонках, в проверке и в обычной музыке."""
import json, os, subprocess as sp, sys, time
import numpy as np
from gi.repository import Gio, GLib
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from auralis import BUS, IFACE, PATH
os.environ["AURALIS_TEST"] = "1"; os.environ["LC_ALL"] = "C.UTF-8"
sh = lambda c: sp.run(c, shell=True, capture_output=True, text=True).stdout.strip()
sh("rm -rf ~/.config/auralis ~/.local/state/auralis"); cwd = os.environ.get("ROOT") or os.path.join(os.path.dirname(__file__), "..")
svc = sp.Popen([sys.executable, "-m", "auralis.service"], cwd=cwd, stderr=sp.DEVNULL); bus = Gio.bus_get_sync(Gio.BusType.SESSION); bad = 0
def call(c, **a): return json.loads(bus.call_sync(BUS, PATH, IFACE, "Call", GLib.Variant("(ss)", (c, json.dumps(a))), None, 0, 5000, None).unpack()[0])
def ok(n, c, i=""):
    global bad; bad += not c; print(("  ✓ " if c else "  ✗ ") + n, i, flush=True)
def rec(s, go, t=2.2):
    r = sp.Popen(f"timeout {t} parec --latency-msec=30 -d {s}.monitor --format=float32le --channels=2 --rate=48000 > /tmp/c.raw", shell=True); time.sleep(.5); go(); r.wait()
    x = np.fromfile("/tmp/c.raw", np.float32); x = x[:len(x) // 2 * 2].reshape(-1, 2).astype(float); e = np.sqrt((x ** 2).mean(0)) + 1e-7; return 20 * np.log10(e[0] / e[1]), 20 * np.log10(e.max())
time.sleep(2.5); call("scene", id="pure"); time.sleep(.5)
for c, n in ((1, "l"), (2, "r")): sh(f"sox -n -r 48000 -c 2 /tmp/{n}.wav synth 1 pinknoise vol 0.3 remix {'1 0' if n == 'l' else '0 1'}")
for dev, kind in (("alsa_output.speakers", "колонки"), ("bluez_output.headset", "наушники")):
    call("output", name=dev); time.sleep(1.2); sh("pactl set-sink-volume auralis 100%")
    for space, chans in (("off", 2), ("3d", 2), ("51", 6), ("71", 8)):
        call("space", mode=space); time.sleep(.8)
        need = 40 if space == "off" else 6
        for n, side in (("l", 1), ("r", -1)):
            d, v = rec(dev, lambda: sp.Popen(["paplay", "-d", "auralis", f"/tmp/{n}.wav"])); ok(f"{kind}, {space}: музыка только {'слева' if side > 0 else 'справа'}", d * side > need, f"перевес {d*side:.1f} дБ, уровень {v:.0f}")
        for ch in range(chans):
            d, v = rec(dev, lambda: call("test", ch=ch)); side = 0 if ch in (2, 3) else 1 if ch % 2 == 0 else -1
            ok(f"{kind}, {space}: проверка канала {ch}", v > -70 and (abs(d) < 1 if not side else d * side > need), f"перевес {d*(side or 1):.1f} дБ, уровень {v:.0f}")
    for sc in ("music", "movie", "game", "concert", "voice", "night", "laptop"):      # проверка обязана быть чёткой при любых эффектах
        call("scene", id=sc); time.sleep(.8); a, _v = rec(dev, lambda: call("test", ch=0)); b, _v = rec(dev, lambda: call("test", ch=1)); ok(f"{kind}, сцена {sc}: проверка слева и справа", a > (30 if sc in ('music', 'voice', 'night') else 14) and b < -(30 if sc in ('music', 'voice', 'night') else 14), f"{a:.1f} / {-b:.1f} дБ")
    call("scene", id="pure"); time.sleep(.5)
# обход по очереди при играющей музыке: сначала только левый, потом только правый
bg = sp.Popen(["sox", "-n", "-r", "48000", "-c", "2", "/tmp/bg.wav", "synth", "30", "sine", "300", "vol", "0.3"]); bg.wait(); bg = sp.Popen(["paplay", "-d", "auralis", "/tmp/bg.wav"]); time.sleep(1)
rec(dev, lambda: call("test", ch="all"), 4.6); x = np.fromfile("/tmp/c.raw", np.float32); x = x[:len(x) // 2 * 2].reshape(-1, 2).astype(float); k = 4800; e = np.array([np.sqrt((x[i:i + k] ** 2).mean(0)) for i in range(0, len(x) - k, k)])
solo = "".join("Л" if a > 50 * b and a > .02 else "П" if b > 50 * a and b > .02 else "о" if a > .05 and b > .05 else "·" for a, b in e); sq = "".join(c for i, c in enumerate(solo.replace("·", "")) if i == 0 or c != solo.replace("·", "")[i - 1])
ok("обход: музыка, левый, правый, музыка", sq == "оЛПо", solo); bg.kill()
svc.terminate(); svc.wait(5); print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
