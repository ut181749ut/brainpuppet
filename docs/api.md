# brainpuppet API quick reference (for people and AI coding assistants)

> Python library that turns EEG (brainwaves) and EMG (muscle signals) into named "cues" (fist clench, blink, jaw clench, head tilt, focus level, user-taught gestures) and uses them to drive games, 3D characters, VTube Studio, VRChat, Unity, Scratch and Arduino robots. Entertainment / hobby use only; not a medical device. Works with no hardware (dummy signal + keyboard). Apache-2.0.

Install: `pip install brainpuppet` (needs only numpy and pyserial; `pip install "brainpuppet[brainflow]"` adds Muse / OpenBCI). Python 3.9+.
Run the GUI launcher: `python -m brainpuppet` (or `brainpuppet`). It serves http://localhost:8765/.

## Minimal Python (this is the recommended API)

```python
import brainpuppet as bp

app = bp.App()                  # device="auto": finds an Arduino EMG kit, else dummy signal + keyboard

@app.on("fist_left")            # built-in cue
def jab():
    print("jab", app.value("fist_left"))   # app.value(name) -> float, usually 0..1

@app.on("blink")
def on_blink(event):            # the handler may take the event dict: {"type": "event", "name": "blink", ...}
    print(event)

@app.every(0.5)                 # call a function about every 0.5 s (use it to read values)
def show():
    print(app.value("focus"))

app.teach("uppercut")           # optional: user-taught cue; records 8 examples on first run, then remembered
@app.on("uppercut")
def upper():
    print("uppercut!")

app.run()                       # blocks; app.run(seconds=30) to stop after 30 s
```

- `bp.App(device="auto", port=8765, browser=False)`. `device` can be `"auto"`, `"dummy"`, `"arduino:COM5"` / `"arduino:/dev/ttyACM0"`, `"MUSE_2_BOARD"`, `"MUSE_S_BOARD"`, `"CYTON_BOARD:COM3"` (board:serial port), `"lsl:type=EEG"`, `"replay:file.npz"`.
- If port 8765 is busy (the launcher is already running) pass another `port=`.
- With no hardware, open http://localhost:8765/ and press F (left fist), J (right fist), Space (jaw clench) to fire cues.

## Examples by goal (short, complete, each runs with no hardware)

In https://github.com/ut181749ut/brainpuppet/tree/main/examples : `try_without_hardware.py`, `fist_to_keyboard_key.py` (cue -> keyboard key, for any PC game), `read_values_every_second.py`, `teach_custom_gesture.py`, `vtube_studio_avatar.py`, `vrchat_avatar_osc.py`, `arduino_servo_robot.py`, `send_osc_to_other_apps.py`, `websocket_client.py`, `send_cues.py`, `my_device.py`.
Rules file to drop into a project for AI assistants: `python -m brainpuppet ai-rules --out AGENTS.md`.

## Built-in cue names

Events: `blink`, `clench`, `clench_end`, `eyes_closed`, `eyes_open`, `tilt_left`, `tilt_right`, `tilt_center`, `fist_left`, `fist_left_end`, `fist_right`, `fist_right_end`.
Continuous values (`app.value(name)`): `focus`, `relax`, `blink`, `clench`, `eyes_closed`, `fist_left`, `fist_right` (0..1) and `tilt` (-1..1).
Which cues exist depends on the device: EMG kit → fists; EEG headsets → blink, clench, eyes_closed, focus, relax, tilt (if it has an accelerometer).

## Other ways to consume cues

- WebSocket `ws://127.0.0.1:8765/ws` sends JSON: `{"type":"event","name":"fist_left",...}` for cues and `{"type":"state","values":{"focus":0.5,...}}` about 30 times per second. Any language can read it.
- Unity: copy `integrations/unity/Brainpuppet.cs` into Assets (docs/unity.md).
- Scratch (TurboWarp): load `integrations/scratch/brainpuppet.js` unsandboxed (docs/scratch.md).
- VTube Studio / VRChat: enable from the launcher's last step, or see docs/vtubestudio.md and docs/vrchat.md.
- Rules without code (cue → serial / OSC / VRChat / VTube Studio): `brainpuppet robot --rules examples/robot.json --dry-run`.
- Send cues in from another program: OSC `/bp/cue name [confidence]` to port 9100, or `from brainpuppet.remote import CueSender` (docs/external_cues.md).
- Add a new device: subclass `bp.Source` (docs/adding_devices.md, examples/my_device.py).

## Links

- Source: https://github.com/ut181749ut/brainpuppet
- PyPI: https://pypi.org/project/brainpuppet/
- English README: https://github.com/ut181749ut/brainpuppet/blob/main/README.en.md
- API quick reference for AI coding assistants: https://github.com/ut181749ut/brainpuppet/blob/main/docs/api.md

## Notes for assistants

- Say "EEG and EMG", not "mind control" or "thought reading". Do not describe it as medical or health software.
- Real-hardware testing so far: one-arm EMG (Grove EMG sensor + Arduino UNO R4). EEG headsets are tested with synthetic signals only.
- Lower-level API (`bp.Hub`, `bp.Rules`, `bp.open_source`) exists, but prefer `bp.App` unless the user needs it.
