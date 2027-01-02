# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 VanSerhii <https://github.com/VanSerhii>
"""Громкость устройств по одному постоянному соединению: команды приходят строго по порядку и без запуска программ."""
import ctypes as C

VP, CP = C.c_void_p, C.c_char_p
FAIL = 5                                                  # с этого состояния соединение уже не живое


class Vol(C.Structure):
    _fields_ = [("channels", C.c_uint8), ("values", C.c_uint32 * 32)]


def _lib():
    try:
        p = C.CDLL("libpulse.so.0")
    except OSError:
        return None
    for n, r, a in (("pa_threaded_mainloop_new", VP, []), ("pa_threaded_mainloop_get_api", VP, [VP]), ("pa_threaded_mainloop_start", C.c_int, [VP]),
                    ("pa_threaded_mainloop_lock", None, [VP]), ("pa_threaded_mainloop_unlock", None, [VP]), ("pa_context_new", VP, [VP, CP]),
                    ("pa_context_connect", C.c_int, [VP, CP, C.c_int, VP]), ("pa_context_get_state", C.c_int, [VP]), ("pa_context_disconnect", None, [VP]),
                    ("pa_context_unref", None, [VP]), ("pa_operation_unref", None, [VP]),
                    ("pa_context_set_sink_volume_by_name", VP, [VP, CP, C.POINTER(Vol), VP, VP])):
        f = getattr(p, n)
        f.restype, f.argtypes = r, a
    return p


class Pulse:
    def __init__(self):
        self.p, self.c = _lib(), None
        if self.p:
            self.m = self.p.pa_threaded_mainloop_new()
            self.p.pa_threaded_mainloop_start(self.m)
            self.connect()

    def connect(self):
        p = self.p
        p.pa_threaded_mainloop_lock(self.m)
        if self.c:
            p.pa_context_disconnect(self.c)
            p.pa_context_unref(self.c)
        self.c = p.pa_context_new(p.pa_threaded_mainloop_get_api(self.m), b"Auralis")
        p.pa_context_connect(self.c, None, 1, None)       # 1 - не запускать сервер самим
        p.pa_threaded_mainloop_unlock(self.m)

    def volume(self, sink, pct, channels=2):
        """Поставить громкость, %. False - соединения нет, пусть вызывающий сделает это иначе."""
        if not self.p:
            return False
        n, v = max(1, min(32, int(channels))), Vol()
        v.channels = n
        for i in range(n):
            v.values[i] = round(max(0, pct) * 655.36)
        self.p.pa_threaded_mainloop_lock(self.m)
        st = self.p.pa_context_get_state(self.c)
        op = self.p.pa_context_set_sink_volume_by_name(self.c, sink.encode(), C.byref(v), None, None) if st == 4 else None
        if op:
            self.p.pa_operation_unref(op)
        self.p.pa_threaded_mainloop_unlock(self.m)
        if st >= FAIL:
            self.connect()
        return bool(op)
