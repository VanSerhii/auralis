# SPDX-License-Identifier: GPL-3.0-only
"""Мост к звуковому движку (libauralis.so). Весь звук считает движок в своём потоке, Python только меняет настройки."""
import ctypes as C
import os

HERE = os.path.dirname(os.path.abspath(__file__))
FP, DP = C.POINTER(C.c_float), C.POINTER(C.c_double)
METERS = ["in_l", "in_r", "out_l", "out_r", "limit", "level", "lufs", "night", "cpu", "active"] + [f"ch{i}" for i in range(8)] + ["mic_in", "mic_out", "mic_vad", "mic_on", "mic_echo"]
F10 = [31.25, 62.5, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
F31 = [20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000, 2500, 3150, 4000, 5000,
       6300, 8000, 10000, 12500, 16000, 20000]


def _load():
    for p in (os.environ.get("AURALIS_LIB"), os.path.join(HERE, "..", "engine", "libauralis.so"), "/usr/lib/auralis/libauralis.so",
              os.path.join(HERE, "libauralis.so")):
        if p and os.path.exists(p):
            return C.CDLL(p)
    raise OSError("libauralis.so")


lib = _load()
lib.au_new.restype = C.c_void_p
lib.au_volume.restype = C.c_float
lib.au_get.restype = C.c_float
lib.au_pw_version.restype = C.c_char_p
for _f, _a in {
    "au_free": [C.c_void_p], "au_start": [C.c_void_p, C.c_int, C.c_char_p, C.c_char_p], "au_stop": [C.c_void_p], "au_state": [C.c_void_p],
    "au_set": [C.c_void_p, C.c_int, C.c_float], "au_get": [C.c_void_p, C.c_int], "au_meters": [C.c_void_p, FP], "au_spectrum": [C.c_void_p, FP, C.c_int],
    "au_set_ir": [C.c_void_p, FP, FP, C.c_int, C.c_float], "au_test": [C.c_void_p, C.c_int], "au_compare": [C.c_void_p, C.c_int], "au_fade": [C.c_void_p, C.c_float, C.c_float], "au_fd": [C.c_void_p], "au_dropouts": [C.c_void_p], "au_mic_start": [C.c_void_p, C.c_char_p, C.c_char_p], "au_mic_stop": [C.c_void_p], "au_mic_state": [C.c_void_p], "au_mic_info": [C.c_void_p, FP], "au_volume": [C.c_void_p, C.POINTER(C.c_int)],
    "au_second": [C.c_void_p, C.c_char_p, C.c_char_p, C.c_float], "au_second_info": [C.c_void_p, FP], "au_tone": [C.c_void_p, C.c_int, C.c_float, C.c_float],
    "au_eq_curve": [C.c_int, FP, DP, DP, C.c_int], "au_hp_curve": [FP, C.c_int, DP, DP, C.c_int],
}.items():
    getattr(lib, _f).argtypes = _a



class Pic(C.Structure):
    """Что рисовать: размер, цвета и время (engine/paint.c)."""
    _fields_ = [(k, C.c_float) for k in ("w", "h", "clear", "scale", "t", "bass")] + [(k, C.c_int) for k in ("pw", "ph", "dark")] + [("c", C.c_float * 9), ("fg", C.c_float * 3)]


lib.au_vis_new.restype = C.c_void_p
lib.au_follow.restype = C.c_float
for _f, _a in {
    "au_vis_free": [C.c_void_p], "au_follow": [C.c_char_p, FP, FP, C.c_int, C.c_float], "au_vis_flow": [C.c_void_p, FP, C.c_float, C.c_float, C.c_int],
    "au_wave": [C.c_void_p, C.POINTER(Pic), C.c_void_p, C.c_int, C.POINTER(C.c_int)], "au_bars": [C.c_void_p, C.POINTER(Pic), FP, FP, C.c_void_p, C.c_int], "au_orbit": [C.c_void_p, C.POINTER(Pic), FP, C.c_void_p, C.c_int],
    "au_draw": [C.c_void_p, C.POINTER(Pic), C.c_int, C.c_int, C.c_float, FP, FP, C.c_void_p, C.c_int, C.POINTER(C.c_int)],
}.items():
    getattr(lib, _f).argtypes = _a

PARAMS = {}          # имя -> (номер, мин, макс, по умолчанию)
_n, _a, _b, _d = C.create_string_buffer(32), C.c_float(), C.c_float(), C.c_float()
for _i in range(lib.au_param_count()):
    lib.au_param_info(_i, _n, C.byref(_a), C.byref(_b), C.byref(_d))
    PARAMS[_n.value.decode()] = (_i, round(_a.value, 4), round(_b.value, 4), round(_d.value, 4))


def curve_eq(mode, gains, freqs):
    g = (C.c_float * 31)(*[float(x) for x in (list(gains) + [0] * 31)[:31]])
    f, o = (C.c_double * len(freqs))(*freqs), (C.c_double * len(freqs))()
    lib.au_eq_curve(int(mode), g, f, o, len(freqs))
    return list(o)


def curve_hp(filters, freqs):
    flat = [float(v) for flt in filters for v in flt]
    f, o = (C.c_double * len(freqs))(*freqs), (C.c_double * len(freqs))()
    lib.au_hp_curve((C.c_float * max(1, len(flat)))(*flat), len(filters), f, o, len(freqs))
    return list(o)


class Engine:
    def __init__(self):
        self.h = lib.au_new()
        self._m = (C.c_float * 32)()
        self._s = (C.c_float * 256)()

    def start(self, channels, target, desc):
        return lib.au_start(self.h, channels, (target or "").encode(), desc.encode()) == 0

    def stop(self):
        lib.au_stop(self.h)

    def mic_start(self, target, desc):
        return lib.au_mic_start(self.h, (target or "").encode(), desc.encode()) == 0

    def mic_stop(self):
        lib.au_mic_stop(self.h)

    def mic_info(self):
        a = (C.c_float * 9)()
        lib.au_mic_info(self.h, a)
        return {"cycles": int(a[0]), "under": int(a[1]), "over": int(a[2]), "quantum": int(a[3]), "lr": round(a[4], 2), "echo_live": int(a[5]), "echo_lead": int(a[6]), "echo_drift": round(a[8], 2)}

    def mic_state(self):
        return lib.au_mic_state(self.h)

    def state(self):
        return lib.au_state(self.h)

    def set(self, name, value):
        lib.au_set(self.h, PARAMS[name][0], float(value))

    def test(self, ch):
        lib.au_test(self.h, ch)

    def compare(self, on):
        lib.au_compare(self.h, int(on))

    def second(self, target, desc, trim=0):
        """Звук ещё и на второе устройство. Пустое имя - выключить. trim, мс: опережать (+) или отставать (-)."""
        return lib.au_second(self.h, (target or "").encode(), desc.encode(), float(trim)) == 0

    def second_info(self):
        a = (C.c_float * 4)()
        lib.au_second_info(self.h, a)
        return {"state": int(a[0]), "wait": round(a[1]), "drift": round(a[2], 2), "lead": int(a[3])}

    def tone(self, ear, freq, gain):
        lib.au_tone(self.h, int(ear), float(freq), float(gain))

    def fade(self, to, seconds):
        lib.au_fade(self.h, float(to), float(seconds))

    def meters(self):
        lib.au_meters(self.h, self._m)
        return list(self._m[:len(METERS)])

    def spectrum(self, n):
        n = max(4, min(256, n))
        lib.au_spectrum(self.h, self._s, n)
        return bytes(int(v * 255) for v in self._s[:n])

    def volume(self):
        m = C.c_int()
        v = lib.au_volume(self.h, C.byref(m))
        return v, bool(m.value)

    def dropouts(self):
        return lib.au_dropouts(self.h)

    def fd(self):
        return lib.au_fd(self.h)

    def set_ir(self, left, right, rate):
        n = len(left)
        return lib.au_set_ir(self.h, (C.c_float * max(1, n))(*left), (C.c_float * max(1, n))(*right), n, rate)


def pw_version():
    return lib.au_pw_version().decode()
