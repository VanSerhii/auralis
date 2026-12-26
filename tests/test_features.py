#!/usr/bin/env python3
"""Автосцены, команды горячих клавиш и микрофон в живом PipeWire."""
import json, os, subprocess as sp, sys, time
import numpy as np
from gi.repository import Gio, GLib
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."); sys.path.insert(0, ROOT); from auralis import BUS, IFACE, PATH
os.environ["AURALIS_TEST"] = "1"; os.environ["LC_ALL"] = "C.UTF-8"; bad = 0; sh = lambda c: sp.run(c, shell=True, capture_output=True, text=True).stdout.strip()
bus = Gio.bus_get_sync(Gio.BusType.SESSION); m = lambda n, sig=None, *a: bus.call_sync(BUS, PATH, IFACE, n, GLib.Variant(sig, a) if sig else None, None, 0, 5000, None).unpack()
call = lambda c, **a: json.loads(m("Call", "(ss)", c, json.dumps(a))[0]); st = lambda: json.loads(m("GetState")[0]); setp = lambda **d: m("Set", "(a{sd})", {k.replace("_", "."): float(v) for k, v in d.items()})
act = lambda n: sp.run([os.path.join(ROOT, "packaging", "auralis-ctl"), n]).returncode
def ok(n, c, i=""):
    global bad; bad += not c; print(("  ✓ " if c else "  ✗ ") + n, i, flush=True)
def until(f, t=6):
    e = time.time() + t
    while time.time() < e:
        if f(): return True
        time.sleep(.1)
    return False
sh("pactl load-module module-null-sink media.class=Audio/Source/Virtual sink_name=alsa_input.mic channel_map=mono"); sh("pactl load-module module-null-sink media.class=Audio/Source/Virtual sink_name=usb_mic channel_map=mono"); sh("pactl set-default-source alsa_input.mic")
svc = sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=open("/tmp/feat.log", "w")); time.sleep(3); sh("sox -n -r 48000 -c 2 /tmp/s.wav synth 90 sine 440 vol 0.25")
play = lambda n: sp.Popen(["paplay", f"--client-name={n}", "/tmp/s.wav"])
print("Автосцены"); setp(boost=3); call("option", key="appscenes", value={"Кинозал": "movie", "Игра": "game"}); before = st(); p = play("Другая"); time.sleep(1); ok("чужая программа ничего не меняет", st()["auto"] is None)
v = play("Кинозал"); ok("Кинозал включает «Кино» и 5.1", until(lambda: st()["scene"] == "movie" and st()["space"] == "51")); g = play("Игра"); time.sleep(1.5); ok("вторая программа не перебивает первую", st()["scene"] == "movie"); v.kill(); ok("первая закрыта - включилась сцена второй", until(lambda: st()["scene"] == "game")); g.kill()
ok("после программ вернулось как было", until(lambda: st()["auto"] is None, 9) and st()["params"]["boost"] == 3 and st()["space"] == before["space"] and st()["scene"] == before["scene"], st()["params"]["boost"])
v = play("Кинозал"); until(lambda: st()["scene"] == "movie"); setp(boost=7); time.sleep(1); ok("поменяли руками - автосцена отступает", st()["auto"] is None and st()["params"]["boost"] == 7); v.kill(); time.sleep(5.5); ok("и своё не возвращает", st()["params"]["boost"] == 7)
v = play("Кинозал"); until(lambda: st()["scene"] == "movie"); time.sleep(1.5); svc.kill(); svc.wait(); v.kill(); time.sleep(.5); svc = sp.Popen([sys.executable, "-W", "ignore", "-m", "auralis.service"], cwd=ROOT, stderr=open("/tmp/feat.log", "a")); time.sleep(3); ok("сбой во время автосцены: прежняя настройка цела", st()["params"]["boost"] == 7 and st()["space"] == "51", (st()["params"]["boost"], st()["space"]))
print("Команды"); call("scene", id="pure"); time.sleep(2); t = time.time(); r = act("boost-up"); ok("усиление +", r == 0 and st()["params"]["boost"] == 1, f"за {(time.time()-t)*1000:.0f} мс"); act("boost-down"); act("scene-next"); ok("следующая сцена", st()["scene"] == "music"); act("scene-prev"); act("scene-prev"); ok("предыдущая по кругу", st()["scene"] == "laptop")
call("scene_save", name='Дом "2"'); act("scene:pure"); act('scene:u:Дом "2"'); ok("своя сцена с кавычками в имени", st()["scene"] == 'u:Дом "2"'); act("power"); ok("выключение", st()["params"]["power"] == 0); act("power"); act("night"); ok("Night Mode", st()["params"]["night.on"] == 1); s = st()["space"]; act("space"); ok("смена объёма", st()["space"] != s); ok("неизвестная команда не проходит", act("нет") != 0); p.kill()
print("Микрофон"); from auralis.engine import METERS
sh("espeak-ng -s 150 -w /tmp/sp.wav 'Hello, this is a test of the microphone. The quick brown fox jumps over the lazy dog. How are you today my friend? One two three four five six seven.'; sox /tmp/sp.wav -r 48000 -c 1 /tmp/sp2.wav pad 3 1 norm -12 repeat 5; sox -n -r 48000 -c 1 /tmp/no.wav synth 60 whitenoise vol 0.02; sox -m -v 1 /tmp/sp2.wav -v 1 /tmp/no.wav /tmp/micsig.wav trim 0 58")
idle = lambda: [l.split()[-1] for l in sh("pactl list short sources").split("\n") if "alsa_input.mic" in l][0]
call("option", key="mic_on", value=True); ok("появился Auralis Mic и стал основным", until(lambda: sh("pactl get-default-source") == "auralis_mic")); time.sleep(6); ok("пока никто не слушает, микрофон спит", idle() == "SUSPENDED" and not sh("pactl list short source-outputs"), idle())
f = sp.Popen(["pw-cat", "-p", "/tmp/micsig.wav"]); time.sleep(.5); until(lambda: "FC" in sh("pw-link -o | grep pw-cat") or "MONO" in sh("pw-link -o | grep pw-cat")); time.sleep(1.5); sh("for c in FL FC MONO; do pw-link pw-cat:output_$c alsa_input.mic:input_MONO; done"); print("   подача:", sh("pw-link -l alsa_input.mic:input_MONO").replace("\n", " "))
def rec(s, t):
    sp.run(f"timeout {t} parec --latency-msec=100 -d {s} --format=float32le --channels=1 --rate=48000 > /tmp/m_{s}.raw", shell=True); return np.fromfile(f"/tmp/m_{s}.raw", np.float32).astype(float)
import threading; o = {}; th = [threading.Thread(target=lambda s=s: o.__setitem__(s, rec(s, 12))) for s in ("alsa_input.mic", "auralis_mic")]; [x.start() for x in th]; time.sleep(6); me = dict(zip(METERS, m("GetFrame", "(u)", 8)[1])); ok("индикаторы микрофона", me["mic_on"] == 1 and me["mic_in"] > .01, {k: round(v, 2) for k, v in me.items() if k.startswith("mic")}); [x.join() for x in th]
A, B = o["alsa_input.mic"], o["auralis_mic"]; e = lambda x: 20 * np.log10(np.sqrt(np.convolve(x ** 2, np.ones(4800) / 4800, "valid")[::2400]) + 1e-7); a, b = e(A[96000:]), e(B[96000:]); fl = lambda x: np.percentile(x, 95) - np.percentile(x, 8); ok("через систему шум уходит", len(B) > 9 * 48000 and fl(b) > fl(a) + 10, f"голос над шумом: {fl(a):.0f} → {fl(b):.0f} дБ")
z = np.r_[0, (np.abs(A) < 1e-9).astype(int), 0]; z2 = np.r_[0, (B == 0).astype(int), 0]; run = lambda z: int((np.where(np.diff(z) == -1)[0] - np.where(np.diff(z) == 1)[0] >= 24).sum()); ok("запись без пропусков", run(z2[48000:]) <= run(z[48000:]), run(z2[48000:]))
call("mic_test"); ok("проба: запись", until(lambda: st()["mic"]["test"] == "rec", 1)); ok("проба: до", until(lambda: st()["mic"]["test"] == "before", 8)); ok("проба: после", until(lambda: st()["mic"]["test"] == "after", 9)); ok("проба: конец, записи удалены", until(lambda: st()["mic"]["test"] == "", 9) and not os.path.exists(os.environ["XDG_RUNTIME_DIR"] + "/auralis-mic"))
sh("pactl set-default-source usb_mic"); ok("выбор микрофона в системе", until(lambda: st()["mic"]["device"] == "usb_mic" and sh("pactl get-default-source") == "auralis_mic")); act("mic-mute"); time.sleep(.4); ok("заглушить клавишей", "yes" in sh("pactl get-source-mute auralis_mic")); act("mic-mute")
call("option", key="mic_on", value=False); time.sleep(1); ok("выключение возвращает настоящий микрофон", sh("pactl get-default-source") == "usb_mic" and "auralis_mic" not in sh("pactl list short sources")); f.kill(); svc.terminate(); svc.wait()
print("ИТОГ:", "всё в норме" if not bad else f"ошибок: {bad}"); sys.exit(int(bad > 0))
