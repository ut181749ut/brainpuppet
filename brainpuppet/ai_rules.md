# brainpuppet: rules for AI coding assistants

Use these rules when writing code that uses the Python package `brainpuppet`
(EEG and EMG signals -> named cues -> games, avatars, robots).

## Always

- Install with `pip install brainpuppet`. Import as `import brainpuppet as bp`.
- Start from `bp.App`. Do not use `bp.Hub` directly unless the user asks for the low-level API.
- Keep code runnable with no hardware: `bp.App()` falls back to a dummy signal + keyboard by itself,
  and `bp.App(device="dummy")` forces it. Never require a device just to try the code.
- `app.run()` blocks. Put everything in handlers registered before it: `@app.on(cue)` and `@app.every(seconds)`.
- Only use the cue and value names listed below. Do not invent names.
- Describe it as "EEG and EMG". Do not call it mind reading or thought control, and do not present it as
  medical or health software. It is for entertainment and hobby use.

## The whole API you normally need

```python
import brainpuppet as bp

app = bp.App()                     # device="auto" | "dummy" | "arduino:COM5" | "MUSE_2_BOARD" | "MUSE_S_BOARD" | "CYTON_BOARD:COM3"
                                   # port=8765 (use another if busy), browser=False

@app.on("fist_left")               # runs when the cue fires; the function may take the event dict or nothing
def jab():
    print("jab")

@app.on("*")                       # every cue
def log(event):
    print(event["name"])

@app.every(0.5)                    # runs about every 0.5 s; use it to read values
def show():
    print(app.value("focus"))      # float, usually 0..1

app.teach("uppercut")              # optional user-taught cue: records 8 examples on first run, then remembered
app.run()                          # blocks until Ctrl+C; app.run(seconds=30) stops after 30 s
```

## Names

- Cues (events): `blink`, `clench`, `clench_end`, `eyes_closed`, `eyes_open`, `tilt_left`, `tilt_right`,
  `tilt_center`, `fist_left`, `fist_left_end`, `fist_right`, `fist_right_end`, plus any name given to `app.teach`.
- Values (`app.value(name)`): `focus`, `relax`, `blink`, `clench`, `eyes_closed`, `fist_left`, `fist_right` (0..1),
  `tilt` (-1..1).
- Which exist depends on the device. EMG kit (Arduino): `fist_*` only. EEG headsets (Muse, Cyton):
  `blink`, `clench`, `eyes_closed`, `focus`, `relax`, and `tilt_*` if the headset has an accelerometer.
- With no hardware, open http://localhost:8765/ and press F (fist_left), J (fist_right), Space (clench).

## Common tasks (copy from the matching example)

| Task | File in https://github.com/ut181749ut/brainpuppet/tree/main/examples |
|---|---|
| Try with no hardware | `try_without_hardware.py` |
| Cue presses a keyboard key (any PC game) | `fist_to_keyboard_key.py` |
| Read focus / fist strength values | `read_values_every_second.py` |
| Teach a custom gesture | `teach_custom_gesture.py` |
| VTube Studio (Live2D) | `vtube_studio_avatar.py` |
| VRChat over OSC | `vrchat_avatar_osc.py` |
| Arduino servos / robot arm | `arduino_servo_robot.py` |
| OSC to TouchDesigner, Max, etc. | `send_osc_to_other_apps.py` |
| Read cues from another process or language | `websocket_client.py` (WebSocket `ws://127.0.0.1:8765/ws`, JSON) |
| Unity | copy `integrations/unity/Brainpuppet.cs` into Assets |
| Add a new sensor | `my_device.py` (subclass `bp.Source`) |

## Mistakes to avoid

- Do not call `app.value()` in a `while True` loop before `app.run()`; nothing updates until `run()`. Use `@app.every`.
- Do not start two programs on the same port. If "port already in use" appears, the launcher is probably
  running: close it or pass `port=8766`.
- Do not open the Arduino serial port yourself while brainpuppet is using it.
- Outputs to hardware (`bp.Rules`) have a `dry_run=True` mode that prints instead of sending. Use it first.
