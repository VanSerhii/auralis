<div align="center">

<img src="docs/hero-en.webp" alt="Auralis: main window, GNOME widget and mini window">

Processes the sound of every app at once: surround, equalizer, boost, effects, headphone correction and a clean microphone.

[Download](https://github.com/VanSerhii/auralis/releases/latest) · [Русский](README.md) · [Changelog](CHANGELOG.md) · [YouTube](https://www.youtube.com/@VanSerhii)

<a href="https://youtu.be/2twYD01OXoA"><img src="docs/youtube-en.webp" alt="Video: Auralis in 2 minutes" width="560"></a>

</div>

## Installation

You need Ubuntu 26.04 or newer on a 64-bit Intel or AMD computer. Download the `.deb` file from the [release page](https://github.com/VanSerhii/auralis/releases/latest) and run this in its folder:

```bash
sudo apt install ./auralis_*_amd64.deb
```

The top bar widget is turned on in the app's Settings and appears after you log out and back in.

To remove it: `sudo apt remove auralis`. Your settings stay in `~/.config/auralis`.

> If another sound processing app is already running, turn one of the two off. Otherwise the sound is processed twice.

## How it works

![Sound path: apps, surround, headphones, equalizer, effects, boost, device](docs/path-en.webp)

Auralis adds its own output device to the system. Apps play into it, it processes the sound and passes it on to your speakers or headphones. A background service does the work, so you can close the window. Plug in headphones and the sound moves to them.

## Contents

[Studio](#studio) · [Scenes](#scenes) · [Surround sound](#surround-sound) · [Equalizer](#equalizer) · [Made for you](#sound-made-for-you) · [Effects](#effects) · [Headphones](#headphones) · [Mixer](#mixer) · [Microphone](#microphone) · [Widget](#gnome-widget) · [Mini window](#mini-window-undo-and-sleep-timer) · [Appearance](#appearance) · [Keys](#keys-and-commands) · [Settings](#settings)

## Studio

The main page: processing on and off, volume, boost, scenes, the sound path and levels.

- **Boost** up to +12 dB, a bit more than twice as loud to the ear.
- **System volume** up to 150 %.
- **Overload protection.** The limiter sees a peak 4 milliseconds ahead and lowers only that peak. The “Limiter” bar shows how much it removes. If it stays above 6 dB, turn the boost down.
- **Balance** between left and right, **mono** and pre-amp. If the balance is off or mono is on, the app says so and offers to fix it.
- **Levels** of input and output.

### Before and after

![Loudness: processed −18.9 dB, “before” −19.2 dB, processing simply off −25.3 dB](docs/compare-en.webp)

While you hold “Hold: before”, you hear the original sound at the same loudness as the processed one. The picture shows a measurement on pink noise with +6 dB of boost.

## Scenes

Ready sets of settings. One click in the window, widget or mini window, or a keyboard shortcut.

| Scene | Surround | What it turns on |
| --- | --- | --- |
| Pure sound | none | Nothing: flat sound with no effects |
| Music | none | Bass Boost, Fidelity, soft stereo, the Music curve |
| Movies | 5.1 | Bass Boost, clear voice, +2 dB of boost, the Movies curve |
| Games | 7.1 | Fidelity, the Games curve |
| Concert | 3D | Ambience, Bass Boost, the Music curve |
| Voice | none | Clear voice, even loudness |
| Night | none | Night Mode, clear voice |
| Laptop | 3D | +5 dB of boost, bass with harmonics, clear voice, the laptop speakers curve |

- **Share a scene.** One scene is saved to a small file you can open on another computer. The file holds only sound.
- **Your own scenes.** Set up the sound and press “Save as scene”.
- **A scene for a device.** Tie a scene to speakers or headphones and it turns on with them.
- **Auto scenes.** Tie a scene to an app, see [Mixer](#mixer).

Music keeps playing when you switch scenes.

## Surround sound

![Surround sound page: virtual speakers around the listener](docs/space-en.webp)

| Mode | What it is for |
| --- | --- |
| Stereo | As recorded |
| 3D Surround | Space out of plain stereo: music, browser video |
| 5.1 Spatial | Films with six channels |
| 7.1 Spatial | Games with eight channels |

- In 5.1 and 7.1 players and games see a multichannel device and send it separate channels. Each one sounds from its own place.
- Drag the speakers with the mouse to change direction and distance.
- Dials: amount, room, head size, subwoofer. Head size tunes the delay between your ears.
- Headphones and speakers are calculated differently. The mode is picked automatically or by hand.
- Click a speaker to hear a test sound, or press “Check speakers one by one”.

## Equalizer

![Equalizer page: curve, spectrum and presets](docs/eq-en.webp)

- 10 or 31 bands. Draw the curve on the graph with the mouse and fine-tune it with the arrow keys. The live spectrum is behind the curve.
- The graph shows what you hear: the influence of neighbouring bands is taken into account, deviation at the bands is up to 0.1 dB.
- Pre-Amp and Headroom: the input is lowered slightly when bands are raised.
- Your own curves are saved to a separate group.

36 ready curves:

- **Basic:** flat, music, loudness, smile, warm, bright, soft, more bass, deep bass, less bass, more treble.
- **Genres:** rock, metal, pop, electronic, house and techno, drum and bass, hip-hop, R&B and soul, jazz, classical, acoustic, piano, folk, lo-fi, latin.
- **Purpose:** movies, games, footsteps in games, voice forward, podcasts and lectures, TV.
- **Devices:** laptop speakers, small speaker, earbuds, car.

## Sound made for you

![Sound finder, hearing check and the finished correction](docs/foryou-en.webp)

Everything is in Settings, under “Sound made for you”.

- **Quiet but full.** At low volume the ear hears bass and treble less, and Auralis brings them back. At full volume nothing changes.
- **Sound finder.** Ten comparisons of two versions of your own music give you your own equalizer curve.
- **Hearing check.** A quiet beep in each ear, and you answer whether you hear it. About three minutes with headphones. Then the frequencies you hear less are raised a little: up to 8 dB, separately for each ear and device. This is not a medical test, and the result stays on your computer.

## Effects

![Effects page: cards with live pictures](docs/effects-en.webp)

| Effect | What it does | Dials |
| --- | --- | --- |
| Bass Boost | Deep bass. Harmonics make it audible on small speakers | Amount, frequency 40–160 Hz, harmonics |
| Fidelity | Brings clarity back to compressed music | Amount |
| Ambience | Adds space, from a room to a hall | Amount, hall size |
| Night Mode | Brings quiet and loud closer: whispers are audible, explosions softer | Amount |
| Clear voice | Brings speech forward in films and lectures | Amount |
| Even loudness | Brings different songs and clips to one level | Target from −30 to −8 LUFS |
| Stereo width | Spreads the stage or gathers it to the centre | Width |
| Soft stereo | Each ear hears a little of the other channel, headphones tire you less | Amount |
| Tube warmth | Gentle saturation like a tube amplifier | Amount |
| Pitch | Higher or lower without changing speed | ±12 semitones |
| Convolution | The sound of a hall or an amplifier from a WAV impulse file | File, amount |

## Headphones

![Headphones page: model list and correction graph](docs/headphones-en.webp)

- Correction for 6028 models: the app evens out how the headphones themselves sound. Find your model with the search.
- The graph shows how the headphones sound and what Auralis corrects. You can reduce the strength.
- Model not in the list? Load a `ParametricEQ.txt` file.
- The setting is remembered per device. Go back to speakers and the correction turns off.

## Mixer

![Mixer page: devices, apps and auto scenes](docs/mixer-en.webp)

- Choice of output device.
- Volume of each app up to 150 %, and mute.
- **Auto scenes.** Pick a scene in the app's row. The app plays and the scene turns on. A few seconds after it goes quiet, your previous settings return. Change the sound by hand and the auto scene steps back.
- **Bypass.** The app's sound goes straight to the device.
- **Sound on two devices at once.** Turn it on in Settings. The devices line up in time; the second one has its own volume and shift. With Bluetooth the main device waits for the second, so in videos the sound may lag slightly.
- **Quieter during a call.** While an app listens to the microphone, the others play quieter. Tabs of one browser cannot be told apart.
- Battery level of Bluetooth headphones, if they report it to the computer.

## Microphone

![Microphone page: sound before and after processing](docs/mic-en.webp)

Turn processing on and a microphone called “Auralis Mic” appears in the system. It works in the browser and in calling and recording apps.

- Noise suppression: fans, hiss, keyboard, street. Nobody hears the room while you are quiet. One knob controls all of it.
- Echo cancellation: the other person does not hear themselves when you talk over speakers. It covers sound that goes through Auralis.
- Voice clarity, softer “s” and “sh”, gain, even voice level.
- Test: a 5-second recording, then playback before and after processing.

The real microphone is on only while some app is listening to it. The only thing recorded is the test, when you press its button.

## GNOME widget

![Top bar widget: wave, bars and orbit](docs/widget-en.webp)

- Live spectrum in the top bar, or a plain icon.
- Volume, boost, surround mode, scenes and the main effects.
- Volume of separate apps: up to four, or two on a low screen. Click an icon to mute the app.
- Undo and sleep timer.
- “Quit completely” button.
- Battery level of Bluetooth headphones next to the device name.
- Eight pictures: wave, bars, orbit, piano, strings, vinyl record, notes, sparks. Click the picture to change it.

## Mini window, undo and sleep timer

![Mini window in dark and light themes](docs/mini-en.webp)

- **The mini window** opens with a button at the top, with Ctrl+M or from the app icon menu. With the GNOME widget on, it stays above other windows.
- **Undo and redo** cover everything that changes the sound: dials, scenes, curves, headphones, deletion and even a full reset. Steps are kept while the app is running.
- **Sleep timer** from 15 minutes to 2 hours. The sound fades out over the last minute and players are paused. If an app cannot pause, the system sound is muted.

## Appearance

![Palettes: aurora, sunset, ice, ruby, graphite and your own colours](docs/looks-en.webp)

- Five ready palettes, the system colour or three colours of your own. The app can pick the ends of the gradient for you.
- Dark theme, light theme or the same as the system.
- Live picture in the Studio: wave, bars, orbit, piano, strings, vinyl record, notes or sparks. One flows smoothly into the next. Click the picture to change it, in the main window and in the mini window.

![Eight live pictures: wave, bars, orbit, piano, strings, vinyl record, notes, sparks](docs/visuals-en.webp)

- Visual effects can be turned off separately in the app and in the widget. Without them there is no motion or glow, and they use almost no processor time.
- Battery saving: without the charger visual effects turn off by themselves and come back when it is plugged in. Shown only on computers with a battery.
- 10 languages: English, German, Spanish, French, Italian, Polish, Portuguese, Russian, Turkish, Ukrainian.

## Keys and commands

Global shortcuts are set in Settings and work without an open window. Take the suggested set or choose your own. Each scene can have its own shortcut.

| Action | Suggested shortcut | Command |
| --- | --- | --- |
| Processing on or off | Super+Alt+A | `auralis-ctl power` |
| Next scene | Super+Alt+. | `auralis-ctl scene-next` |
| Previous scene | Super+Alt+, | `auralis-ctl scene-prev` |
| A certain scene | none | `auralis-ctl scene:movie` |
| More boost | Super+Alt+Page Up | `auralis-ctl boost-up` |
| Less boost | Super+Alt+Page Down | `auralis-ctl boost-down` |
| Night Mode | Super+Alt+N | `auralis-ctl night` |
| Surround mode | Super+Alt+V | `auralis-ctl space` |
| Mute the microphone | Super+Alt+M | `auralis-ctl mic-mute` |
| Undo | Super+Alt+Z | `auralis-ctl undo` |
| Quit completely | none | `auralis-ctl quit` |

Names of the ready scenes for the command: `pure`, `music`, `movie`, `game`, `concert`, `voice`, `night`, `laptop`.

In the app window:

| Keys | Action |
| --- | --- |
| Ctrl+P | Processing on or off |
| Ctrl+Z, Ctrl+Shift+Z | Undo, redo |
| Ctrl+M | Mini window and back |
| Ctrl+1 … Ctrl+9 | Pages in order |
| ↑ ↓ | Change the selected dial or band |
| Backspace | Default value |
| Ctrl+Q | Close the window, processing goes on |
| Ctrl+Shift+Q | Quit completely |

## Settings

- Autostart on or off, at the very top of Settings.
- Quit completely. Music keeps playing and goes straight to the device.
- Switch to a new device when it is connected.
- Turn Auralis off completely: sound goes straight to the device.
- Save all scenes, curves, headphones and parameters to a file, and load them back.
- Reset to the initial state.
- Built-in illustrated help.
- “Report a problem” collects a report and shows it before you send it.

The app never sends anything to the internet by itself. A problem report opens in your browser and you send it.

## If something is wrong

- **No sound.** Check on the Mixer page that the right device is selected.
- **Sound is strange.** Turn on the Pure sound scene. If it is fine now, turn effects on one by one.
- **The voice in the microphone is unnatural.** Lower noise suppression to 50–60 %. If your calling app has its own noise suppression or echo cancellation, turn one of the two off.
- **You need untouched sound**, for mixing for example. Turn Auralis off in Settings.

Did not help? [Report the problem](https://github.com/VanSerhii/auralis/issues), preferably with “Report a problem” in the app.

Long loud listening harms your hearing. If people have to shout next to you, turn it down.

## Building

```bash
sudo apt install gcc make pkgconf libpipewire-0.3-dev dpkg-dev
packaging/build_deb.sh          # the package appears in build/
make test                       # engine measurements, needs python3-numpy
```

| Folder | Contents |
| --- | --- |
| `engine/` | Sound processing and live picture drawing in C |
| `auralis/` | GTK 4 and libadwaita window, background service, translations |
| `extension/` | GNOME widget |
| `packaging/` | Package build |
| `tests/` | Sound checks: distortion, clicks, dropouts, channel separation, balance |

Translations: `auralis/lang_en.py` and `auralis/lang/*.txt`, checked with `python3 tools/strings.py`.

If you find the program useful, star the repository or [tell me what is missing](https://github.com/VanSerhii/auralis/issues).

## Licence

[GPL-3.0](LICENSE), author [VanSerhii](https://github.com/VanSerhii), [YouTube channel](https://www.youtube.com/@VanSerhii). Licences of all parts: [packaging/copyright](packaging/copyright).
