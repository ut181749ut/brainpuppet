# brainpuppet 🧠🥊

[![tests](https://github.com/ut181749ut/brainpuppet/actions/workflows/test.yml/badge.svg)](https://github.com/ut181749ut/brainpuppet/actions/workflows/test.yml)

日本語: [README.md](https://github.com/ut181749ut/brainpuppet/blob/main/README.md)

**A Python library that moves games, 3D characters, VRChat avatars and robots with brainwaves (EEG) and muscle signals (EMG).**

Write "tense your left arm → punch" or "focus → glowing aura" in a few lines.
The library does all the signal processing; you just **bind cues to reactions**.

![Boxing demo](https://raw.githubusercontent.com/ut181749ut/brainpuppet/main/docs/demo.gif)

*The bundled boxing demo. This GIF was recorded with no device (keyboard input). With an EMG sensor on your arm, tensing it throws the punch.*

> brainpuppet works with EEG **and** EMG (eye blinks, jaw clenches, head tilt, fist clenches, focus/relax levels).
> It does not read thoughts, and it is **not a medical device**. It is for games, streaming, art and hobby projects.

> **AI coding assistants:** a compact, verified API summary is in [llms.txt](https://github.com/ut181749ut/brainpuppet/blob/main/llms.txt) / [docs/api.md](https://github.com/ut181749ut/brainpuppet/blob/main/docs/api.md).

## Try it in one minute (no device needed)

```bash
pip install brainpuppet   # pulls in only numpy and pyserial
brainpuppet               # opens the launcher; pick "機材なし (no device)" to try everything with the keyboard
```

If the `brainpuppet` command is not found (common on Windows), run `python -m brainpuppet` instead. Running `python -m brainpuppet setup-path` once adds it to your PATH (reopen the terminal afterwards).

For Muse / OpenBCI use `pip install "brainpuppet[brainflow]"`.

## Ten lines of Python

```python
import brainpuppet as bp

app = bp.App()                 # finds a connected device (falls back to dummy signal + keyboard)
app.teach("uppercut")          # your own cue: the first time only, perform it 8 times to teach it

@app.on("fist_left")           # built-in cue (left fist clench)
def jab():
    print("jab")

@app.on("uppercut")            # the cue you taught
def upper():
    print("uppercut!")

app.run()
```

## What it connects

| Input (gives cues) | Output (reacts to cues) |
|---|---|
| No device (dummy signal + keyboard) | 3D character in the browser (three.js, Mixamo motions) |
| EMG kit (Arduino + EMG sensors, from one sensor) | Boxing demo game |
| Muse 2 / Muse S (EEG, blinks, jaw clench, head tilt) | VRChat (avatar parameters, input and chatbox over OSC) |
| OpenBCI Cyton (EEG + EMG) | VTube Studio (Live2D parameters and hotkeys) |
| | Arduino servos (robot arm) |
| | Unity (one C# file) |
| | Scratch (TurboWarp extension) |
| Any LSL stream (other recording software) | Other apps and devices over OSC / serial |
| Cues from other apps or BCIs (WebSocket / OSC) | Your own Python code (`@app.on`) |

## How it differs from similar tools

Tools that drive avatars with EEG (e.g. BrainFlowsIntoVRChat) and EMG game-controller projects already exist. brainpuppet differs in that:

- **EEG and EMG are handled the same way**: use EMG for actions (punches) and EEG for states (focus, relax) in one set of rules
- **Not tied to one output**: the same cues drive games, 3D characters, VRChat and robots
- **Teach your own cues**: show an example 8 times, from code or from the launcher
- **Everything works without a device**, and there is a launcher UI (Japanese) for non-programmers

## Launcher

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
  → [docs/external_cues.md]((https://github.com/ut181749ut/brainpuppet/blob/main/docs/external_cues.md) (Japanese), example `examples/send_cues.py`

  ```python
  from brainpuppet.remote import CueSender
  CueSender().cue("jump", confidence=0.85)
  ```

- **Stream raw signals** — subclass `brainpuppet.Source`, return new samples from `read()`, and you get cue detection, calibration, fit checks and recording for free.
  `brainpuppet run --board py:my_device:MyDevice` → [docs/adding_devices.md]((https://github.com/ut181749ut/brainpuppet/blob/main/docs/adding_devices.md), example `examples/my_device.py`

- **LSL** — use any Lab Streaming Layer stream as input: `brainpuppet run --board lsl:type=EEG` (needs `pip install pylsl`).
  String markers become external cues with `--lsl-markers type=Markers`.
- **VRChat** — drive your VRChat avatar over OSC (jump, walk, turn, chatbox, avatar parameters such as `BP_Focus`).
  In the launcher: Play → "VRChat に送る". → [docs/vrchat.md]((https://github.com/ut181749ut/brainpuppet/blob/main/docs/vrchat.md) (Japanese)

## Status

- Tested end to end with the built-in dummy signal, a simulated Arduino (virtual serial port) and in a real browser (Playwright).
- Confirmed on Windows: the launcher starts, and a real LSL stream (pylsl) is read and turned into fist cues.
- Tested on real hardware: Arduino UNO R4 Minima + Grove EMG Detector (one arm; connect, fit check and grip detection). **Not yet tested** with real EEG headsets (Muse / OpenBCI), two-arm EMG, the robot arm, inside VRChat, or on macOS.

## License

[Apache License 2.0](https://github.com/ut181749ut/brainpuppet/blob/main/LICENSE). Free for everyone, including commercial use. Include LICENSE and [NOTICE](https://github.com/ut181749ut/brainpuppet/blob/main/NOTICE) when you redistribute.
The license does not grant permission to use the name "brainpuppet"; please rename modified versions.
Bundled three.js is MIT-licensed.
