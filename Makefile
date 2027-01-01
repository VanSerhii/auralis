# Auralis - сборка и установка.  make && sudo make install
PREFIX ?= /usr
LIBDIR ?= $(PREFIX)/lib/auralis
CFLAGS ?= -O3 -g0
ALL_CFLAGS = $(CFLAGS) $(CPPFLAGS) -std=gnu11 -ffast-math -fno-finite-math-only -Wall -Wextra -Wno-unused-parameter -Wno-missing-field-initializers -fPIC $(shell pkg-config --cflags libpipewire-0.3)
RN = $(patsubst %.c,%.o,$(wildcard engine/denoise/*.c))
engine/denoise/%.o: engine/denoise/%.c
	$(CC) $(CFLAGS) $(CPPFLAGS) -w -fPIC -fvisibility=hidden -DNSR_BUILD -Iengine/denoise -c $< -o $@
engine/libauralis.so: engine/dsp.c engine/mic.c engine/stream.c engine/paint.c engine/auralis.h engine/blocks.h engine/echo.h engine/far.h $(RN)
	$(CC) $(ALL_CFLAGS) $(LDFLAGS) -shared engine/dsp.c engine/mic.c engine/stream.c engine/paint.c $(RN) -o $@ $(shell pkg-config --libs libpipewire-0.3) -lm
.PHONY: clean test install
clean:
	rm -f engine/*.so engine/denoise/*.o
test: engine/libauralis.so
	python3 tests/test_dsp.py
# tests/test_service.py и tests/test_continuity.py запускаются в отдельном сеансе PipeWire с устройством alsa_output.speakers
