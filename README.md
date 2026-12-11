# Windows Setup: KONTROL S88 MK3 + Synthesia via `KompleteSynthesia.py`

> Based on my Windows setup post. Many thanks to **@ca9** for the hardware reverse-engineering work, **@pr0jectile** for `KompleteSynthesia.py`, and **Olivier Jacques (`ojacques/SynthesiaKontrol`)** for the original MK1/MK2 reference script (`SynthesiaKontrol.py`, kept in this repository).

![KONTROL S88 MK3 LEDs with Synthesia on Windows](images/s88-mk3-synthesia-leds.jpg)

## Setup tested
- **OS:** Windows
- **Keyboard:** Native Instruments **KONTROL S88 MK3** (set to MIDI 1.0)
- **Python:** **3.12.8**
- **Synthesia:** 10.9 (build of December 21, 2022)
- **Virtual MIDI:** loopMIDI (virtual port named `loopMIDI Synthesia`)

## Gotchas & Prerequisites

1. **Installing packages under Python 3.14/3.15 failed.** Running `pip install hidapi` tries to build from source and fails with `"Failed building wheel / needs C++ compiler"`. Installing Python **3.12** side by side fixed it, then installing the packages with the `py` launcher:
   ```bat
   py -3.12 -m pip install hidapi python-rtmidi
   ```
2. **loopMIDI can start with the port muted (red).** Select the port and click *"Mute selected port"* so it turns green. Nothing reaches the script otherwise.
3. **Close Komplete Kontrol / Native Access** before running the script, and power the keyboard on first.

## Synthesia settings (`Settings > Music Devices`)
- **Output:** only `loopMIDI Synthesia` has *"Send output to this device"* ticked, with **"Key Lights"** as its use.
- On the `loopMIDI Synthesia` port, **untick** *Notes*, *Background instrument*, *Percussion*, and *Metronome* (having them enabled causes Synthesia to pile up notes until the sound saturates).
- Disable output to the KONTROL ports and any leftover loopback ports from earlier tests.
- **Input:** enable the **KONTROL S88 MK3 MIDI In** only.
- If *"Finger-based channel"* is not listed, select **"All channels"** — LEDs light up fine.
- For sound, keep the **Built-in MIDI synthesizer** enabled with *Notes* (the S88 has no built-in speakers).

## Launching

Check the ports first:
```bat
py -3.12 KompleteSynthesia.py --list-ports
```

Then run:
```bat
py -3.12 KompleteSynthesia.py --mode learn --lights-port "loopMIDI Synthesia"
```

The script reports the key lights port, the keyboard MIDI port, and `HID: KONTROL S88 MK3 HID (S88 MK3, 88 keys)`, then `"Learn mode started!"`.

### Quick launcher (Windows .bat script)
To launch the script with a double-click instead of typing the command every time, create a .bat file on your Desktop named **Lancer_LEDs.bat** with the following content, replacing the path with the location of **KompleteSynthesia.py** on your PC:

```bat
@echo off
py -3.12 "C:\path\to\KompleteSynthesia.py" --mode learn --lights-port "loopMIDI Synthesia"
pause
```

> **Tip:** Avoid accented or special characters in the folder path (or use `%USERPROFILE%`), as Windows `.bat` files can misread them and fail with *"No such file"*.

## Result & Notes
- In **Learn** mode, the keyboard LEDs light up in sync with `Synthesia`, and the song waits until you play the right notes.
- Buttons and wheels are inactive while the script runs (normal for this HID mode; unplugging and replugging the keyboard restores normal controls on exit).
- A harmless `MidiIn close port` message from `python-rtmidi` may appear when stopping with `Ctrl+C` on shutdown.

## Files in this repository
- `KompleteSynthesia.py` — S49 / S61 / S88 MK3 HID + MIDI bridge script (`@pr0jectile`).
- `SynthesiaKontrol.py` — Original MK1/MK2 reference script (`ojacques/SynthesiaKontrol`).

## Future Improvements (Roadmap)
- [ ] Display sheet music on the keyboard screen
- [ ] 
