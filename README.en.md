# brainpuppet

**Move 3D characters, games and robots with your brainwaves (EEG) and muscle signals (EMG).**
An entertainment library: you decide which body cue triggers which reaction — in a JSON file, in JavaScript, or by picking from a list in the launcher.

> brainpuppet works with EEG **and** EMG (eye blinks, jaw clenches, head tilt, fist clenches, focus/relax levels).
> It does not read thoughts, and it is **not a medical device**. It is for games, streaming, art and hobby projects.

日本語: [README.md](README.md)

## Quick start (no device needed)

```bash
pip install -e .          # in this folder (only numpy is required)
brainpuppet               # opens the launcher in your browser
```

The launcher walks you through five steps: **device → fit check → calibration → cues & reactions → play**.
Choose "機材なし (no device)" to try everything with the keyboard and a built-in dummy signal.

| Device | Signals | Notes |
|---|---|---|
| No device (keyboard) | all (simulated) | F/J fists, Space clench, B blink, E eyes closed, ←/→ tilt, Q/W focus/relax |
| Muse 2 / Muse S | EEG, accelerometer | via BrainFlow (`pip install brainflow`) |
| OpenBCI Cyton | EEG, accelerometer, EMG (if you put electrodes on the arms) | via BrainFlow |
| EMG kit (Arduino + EMG sensors) | EMG (left/right forearm) | sketch in `examples/arduino/brainpuppet_emg/` |

Cues you can't produce with the connected device are greyed out in the launcher, and configs that use them show a warning at startup.

## Binding cues to reactions

```json
{"rules": [
  {"name": "blink 3x → wave", "when": {"cue": "blink", "count": 3, "within": 1.5}, "do": [{"play": "wave"}]},
  {"name": "clench → guard", "while": {"cue": "clench"}, "start": [{"call": "guard", "args": {"on": true}}], "end": [{"call": "guard", "args": {"on": false}}]},
  {"name": "focus → punch power", "map": {"value": "focus", "to": "power", "out": [0.5, 2]}}
]}
```

```js
bind.on('blink').times(3, 1.5).do({ play: 'wave' }, { expression: 'joy', duration: 2 });
```

Edit the config while the page is open — it reloads automatically.
The same rule format drives hardware (servos/LEDs over serial or OSC): `brainpuppet robot --rules examples/robot.json --dry-run`.

## Connect other devices and future BCIs

- **Send cues only** — any program can send cues such as `jump` (with a confidence of 0–1) over OSC (`/bp/cue name [confidence]`, port 9100) or WebSocket (`{"cmd": "cue", "name": "jump", "confidence": 0.85}`).
  Rules can ignore uncertain cues with `"min_confidence": 0.7`. This is how a future thought-decoding BCI can plug in.
  → [docs/external_cues.md](docs/external_cues.md) (Japanese), example `examples/send_cues.py`

  ```python
  from brainpuppet.remote import CueSender
  CueSender().cue("jump", confidence=0.85)
  ```

- **Stream raw signals** — subclass `brainpuppet.Source`, return new samples from `read()`, and you get cue detection, calibration, fit checks and recording for free.
  `brainpuppet run --board py:my_device:MyDevice` → [docs/adding_devices.md](docs/adding_devices.md), example `examples/my_device.py`

- **LSL** — use any Lab Streaming Layer stream as input: `brainpuppet run --board lsl:type=EEG` (needs `pip install pylsl`).
  String markers become external cues with `--lsl-markers type=Markers`.
- **VRChat** — drive your VRChat avatar over OSC (jump, walk, turn, chatbox, avatar parameters such as `BP_Focus`).
  In the launcher: Play → "VRChat に送る". → [docs/vrchat.md](docs/vrchat.md) (Japanese)

## Status

- Tested end to end with the built-in dummy signal, a simulated Arduino (virtual serial port) and in a real browser (Playwright).
- Confirmed on Windows: the launcher starts, and a real LSL stream (pylsl) is read and turned into fist cues.
- Tested on real hardware: Arduino UNO R4 Minima + Grove EMG Detector (one arm; connect, fit check and grip detection). **Not yet tested** with real EEG headsets (Muse / OpenBCI), two-arm EMG, the robot arm, inside VRChat, or on macOS.

## License

[Apache License 2.0](LICENSE). Free for everyone, including commercial use. Include LICENSE and [NOTICE](NOTICE) when you redistribute.
The license does not grant permission to use the name "brainpuppet"; please rename modified versions.
Bundled three.js is MIT-licensed.
