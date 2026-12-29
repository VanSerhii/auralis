#!/usr/bin/env python3
"""Эхо в живом PipeWire: музыка и голос идут через Auralis в «колонки», оттуда по проводу в «микрофон» (в отдельном сеансе)."""
import json, os, subprocess as sp, sys, time
import numpy as np
from gi.repository import Gio, GLib
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, ROOT); from auralis import BUS, IFACE, PATH
os.environ["AURALIS_TEST"] = "1"; os.environ["LC_ALL"] = "C.UTF-8"; bad = 0; sh = lambda c: sp.run(c, shell=True, capture_output=True, text=True).stdout.strip()
bus = Gio.bus_get_sync(Gio.BusType.SESSION); m = lambda n, sig=None, *a: bus.call_sync(BUS, PATH, IFACE, n, GLib.Variant(sig, a) if sig else None, None, 0, 8000, None).unpack()
call = lambda c, **a: json.loads(m("Call", "(ss)", c, json.dumps(a))[0]); setp = lambda **d: m("Set", "(a{sd})", {k.replace("_", "."): float(v) for k, v in d.items()})
def ok(n, c, i=""):
    global bad; bad += not c; print(("  ✓ " if c else "  ✗ ") + n, i, flush=True)
def rec(t, d):
    sp.run(f"timeout {t} parec --latency-msec=60 -d {d} --format=float32le --channels=1 --rate=48000 > /tmp/er.raw", shell=True); return np.fromfile("/tmp/er.raw", np.float32).astype(float)
rms = lambda x: 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-9)
sh('pactl load-module module-null-sink media.class=Audio/Source/Virtual sink_name=alsa_input.mic channel_map=mono sink_properties=device.description=Mic; pactl set-default-source alsa_input.mic')
sh('espeak-ng -v en+f3 -s 150 -w /tmp/fa.wav "Good morning everyone, thank you for joining. Let us look at the schedule for the next week and decide who does what." ; sox /tmp/fa.wav -r 48000 -c 2 /tmp/far.wav gain -n -12 repeat 30')
svc = sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=open("/tmp/el.log", "w")); time.sleep(3); call("option", key="mic_on", value=True); setp(mic_nr=0, mic_mic_level=0, mic_clar=0, mic_soft=0); time.sleep(1.5)
pl = sp.Popen(["paplay", "/tmp/far.wav"]); time.sleep(1); lb = sp.Popen("exec pw-loopback -n air -c 1 -m '[MONO]' -d 0.06 --capture-props 'target.object=alsa_output.speakers stream.capture.sink=true' --playback-props 'target.object=alsa_input.mic node.autoconnect=false'", shell=True); time.sleep(1.5); print(sh("pw-link -o | grep air; pw-link -i | grep 'mic:'; for p in $(pw-link -o | grep 'output.air'); do pw-link $p alsa_input.mic:input_MONO; done; pw-link -l | grep -A2 'mic:input'"))
bg = sp.Popen("exec parec -d auralis_mic > /dev/null", shell=True); time.sleep(8); info = lambda: {k: v for k, v in call("diag")["mic_engine"].items()} if isinstance(call("diag").get("mic_engine"), dict) else call("diag").get("mic_engine")
a, b = rec(6, "alsa_input.mic"), rec(6, "auralis_mic"); print("   ", info()); ok("собеседник не слышит себя", rms(a) - rms(b) > 25, f"в микрофоне {rms(a):.0f} дБ, отправлено {rms(b):.0f} дБ")
setp(mic_echo=0); time.sleep(1); c = rec(5, "auralis_mic"); ok("без подавления эхо есть", rms(c) > rms(a) - 8, f"{rms(c):.0f} дБ"); setp(mic_echo=1); time.sleep(4)
pl.kill(); time.sleep(7); pl = sp.Popen(["paplay", "/tmp/far.wav"]); time.sleep(2.5); b = rec(3, "auralis_mic"); ok("после паузы в разговоре слышно слабее", rms(a) - rms(b) > 8, f"{rms(b):.0f} дБ"); time.sleep(6); b = rec(5, "auralis_mic"); ok("и через десять секунд почти пропадает", rms(a) - rms(b) > 20, f"{rms(b):.0f} дБ"); d0 = call("diag"); time.sleep(20); b = rec(6, "auralis_mic"); d1 = call("diag"); ok("через полминуты держится", rms(a) - rms(b) > 25, f"{rms(b):.0f} дБ"); ok("воспроизведение без пропусков", d1["dropouts"] == d0["dropouts"], d1["dropouts"]); print("   ", info())
bg.kill(); pl.kill(); lb.kill(); svc.terminate(); svc.wait(); print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
