#!/usr/bin/env python3
"""Громкость: устройство идёт за кнопками мелкими шагами, без рывков назад, а буфер никогда не играет с чужой громкостью."""
import json, os, subprocess as sp, sys, time
import numpy as np
from gi.repository import Gio, GLib
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, ROOT)
from auralis import BUS, IFACE, PATH
from auralis.pulse import Pulse
from auralis import service as S
os.environ["AURALIS_TEST"] = "1"; os.environ["LC_ALL"] = "C.UTF-8"; bad = 0
sh = lambda c: sp.run(c, shell=True, capture_output=True, text=True).stdout.strip()
def ok(n, good, *a):
    global bad; bad += not good; print(("  ✓ " if good else "  ✗ ") + n, *a)

# ── наушники со своей громкостью: команд мало, последняя верная, эхо от них не возвращает громкость назад ──
class Fake:
    opt = {"enabled": True}; out = "bluez_output.x"; put_vol = lambda s, n, v: s.log.append((time.monotonic(), v)); kick = lambda s, t: None
    sink = lambda s, n: {"own": s.own, "ch": 2, "vol": 50}
    glide_vol, step_vol = S.Service.glide_vol, S.Service.step_vol
def fake(own):
    f = Fake(); f.own, f.log, f.run, f.sent, f.run_t, f.hwt = own, [], {}, {}, 0, 0; L = GLib.MainLoop(); n = [0]
    def press(): n[0] += 1; f.glide_vol(f.out, 50, 50 + n[0]); return n[0] < 40
    GLib.timeout_add(15, press); GLib.timeout_add(1500, L.quit); L.run(); return f.log
a = fake(True); ok("наушники: 40 нажатий за 0,6 с", len(a) <= 8 and a[-1][1] == 90, f"команд {len(a)}, итог {a[-1][1]}")
b = fake(False); d = np.diff([v for _t, v in b]); ok("обычное устройство: шаги мелкие и в одну сторону", d.min() > 0 and d.max() <= 2.5 and b[-1][1] == 90, f"самый большой {d.max():.2f} %")

# ── вживую ──
svc = sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=sp.DEVNULL); time.sleep(3)
dbus = lambda m, sig, *a: Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(BUS, PATH, IFACE, m, GLib.Variant(sig, a), None, 0, 5000, None).unpack()
sh("sox -n -r 48000 -c 2 /tmp/v.wav synth 300 sine 1000 vol 0.2"); p = sp.Popen(["paplay", "/tmp/v.wav"]); time.sleep(2); P = Pulse(); time.sleep(.4)
get = lambda n: int(sh(f"pactl get-sink-volume {n}").split("/")[1].strip(" %"))
def rec(f, t=4):
    r = sp.Popen(f"timeout {t} parec --latency-msec=50 -d alsa_output.speakers.monitor --format=float32le --channels=2 --rate=48000 > /tmp/v.raw", shell=True); time.sleep(1); f(); r.wait()
    x = np.fromfile("/tmp/v.raw", np.float32).reshape(-1, 2)[24000:, 0]; return 20 * np.log10(np.abs(x[:len(x) // 48 * 48].reshape(-1, 48)).max(1) + 1e-6)
def hold(a, b, s, dt, slider=False):
    def f():
        for v in range(a, b, s): (dbus("Call", "(ss)", "volume", json.dumps({"v": v})) if slider else P.volume("auralis", v, 8)); time.sleep(dt)
    return f
for n, up, f in (("кнопки тише", 0, hold(95, 45, -5, .2)), ("кнопки громче", 1, hold(50, 105, 5, .2)), ("удержание тише", 0, hold(95, 35, -5, .03)), ("удержание громче", 1, hold(40, 105, 5, .03)), ("ползунок тише", 0, hold(99, 39, -1, .008, True)), ("ползунок громче", 1, hold(40, 101, 1, .008, True))):
    l = rec(f); d = np.diff(l); back = int((d < -.3).sum() if up else (d > .3).sum()); want = 100 if up else 50 if "кнопки" in n else 40
    ok(n, back <= 1 and abs(get("alsa_output.speakers") - want) <= 1 and get("auralis") == want, f"шаг до {np.abs(d).max():.1f} дБ, рывков назад {back}, итог {get('alsa_output.speakers')} %")
sh("pactl set-sink-volume alsa_output.speakers 60%"); time.sleep(2.5); ok("громкость изменили на самом устройстве", get("auralis") == 60, get("auralis"))
svc.terminate(); svc.wait(); p.kill()

# ── движок отдельно: устройство не трогаем, уровень на выходе обязан стоять ──
from auralis.engine import Engine
e = Engine(); e.start(8, "alsa_output.speakers", "Auralis"); sh("pactl set-sink-volume alsa_output.speakers 100%"); time.sleep(1.5); p = sp.Popen(["paplay", "-d", "auralis", "/tmp/v.wav"]); time.sleep(1.5); n = [0]
def storm():
    t = time.time()
    while time.time() - t < 20: P.volume("auralis", 40 + n[0] * 7 % 60, 8); n[0] += 1; time.sleep(.004)
l = rec(storm, 23); b = np.abs(l - np.median(l)) > .3; k = int((np.diff(b.astype(int)) == 1).sum()); ok("тысячи смен громкости подряд", k / n[0] < .005, f"смен {n[0]}, сбоев {k}"); p.kill()
print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.stdout.flush(); os._exit(int(bad > 0))
