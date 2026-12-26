#!/usr/bin/env python3
"""Микрофон без разрывов: чистый тон проходит через Auralis Mic при разных частотах, буферах и вместе с музыкой."""
import json, os, subprocess as sp, sys, time
import numpy as np
from gi.repository import Gio, GLib
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, ROOT); from auralis import BUS, IFACE, PATH
os.environ["AURALIS_TEST"] = "1"; os.environ["LC_ALL"] = "C.UTF-8"; bad = 0; sh = lambda c: sp.run(c, shell=True, capture_output=True, text=True).stdout.strip()
m = lambda n, sig, *a: Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(BUS, PATH, IFACE, n, GLib.Variant(sig, a), None, 0, 5000, None).unpack(); call = lambda c, **a: json.loads(m("Call", "(ss)", c, json.dumps(a))[0])
RATE = os.environ.get("MICRATE", "48000"); sh(f"pactl load-module module-null-sink media.class=Audio/Source/Virtual sink_name=alsa_input.mic channel_map=mono rate={RATE}"); sh("pactl set-default-source alsa_input.mic")
sh("sox -n -r 48000 -c 1 /tmp/t.wav synth 300 sine 440 vol 0.3; sox -n -r 48000 -c 2 /tmp/s.wav synth 300 sine 330 vol 0.1")
svc = sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=open("/tmp/mc.log", "w")); time.sleep(3)
m("Set", "(a{sd})", {"mic.nr": 0.0, "mic.gate": 0.0, "mic.clar": 0.0, "mic.soft": 0.0, "mic.level": 0.0}); call("option", key="mic_on", value=True); time.sleep(2)
f = sp.Popen(["pw-cat", "-p", "/tmp/t.wav"]); time.sleep(1); sh("for d in alsa_output.speakers bluez_output.headset auralis; do for c in FL FR FC LFE RL RR SL SR; do pw-link -d pw-cat:output_$c $d:playback_$c; done; done; for c in FL FC MONO; do pw-link pw-cat:output_$c alsa_input.mic:input_MONO; done")
def rec(src, t=5, lat=50):
    sp.run(f"timeout {t} parec --latency-msec={lat} -d {src} --format=float32le --channels=1 --rate=48000 > /tmp/{src}.raw", shell=True); x = np.fromfile(f"/tmp/{src}.raw", np.float32).astype(float)[36000:]
    if len(x) < 48000 or np.abs(x).max() < .01: return f"нет звука ({len(x)})", 999
    e = np.abs(x[2:] - 2 * np.cos(2 * np.pi * 440 / 48000) * x[1:-1] + x[:-2]); g = np.where(e > .004 * np.abs(x).max())[0]; n = 1 + int((np.diff(g) > 60).sum()) if len(g) else 0; return f"разрывов {n}, длина {len(x)/48000:.2f} с", n
def ok(n, **k):
    global bad; a, b = rec("alsa_input.mic", **k), rec("auralis_mic", **k); g = a[1] < 999 and b[1] <= a[1] + 1; bad += not g; print(("  ✓ " if g else "  ✗ ") + n, "| до:", a[0], "| после:", b[0], flush=True)
ok("обычно"); ok("короткий буфер программы", lat=10); ok("длинный буфер программы", lat=400)
p = sp.Popen(["paplay", "/tmp/s.wav"]); time.sleep(1); ok("одновременно играет музыка"); p.kill()
for q in (128, 256, 512, 1024, 2048, 8192): sh(f"pw-metadata -n settings 0 clock.force-quantum {q}"); time.sleep(1); ok(f"буфер {q}")
sh("pw-metadata -n settings 0 clock.force-quantum 0")
for r in (44100, 96000, 16000): sh(f"pw-metadata -n settings 0 clock.force-rate {r}"); time.sleep(1.5); ok(f"частота {r}")
sh("pw-metadata -n settings 0 clock.force-rate 0"); f.kill(); svc.terminate(); svc.wait(); print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
