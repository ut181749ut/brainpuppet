# Copyright 2026 ut181749ut. SPDX-License-Identifier: Apache-2.0
"""Read continuous values (not just on/off cues): focus, relax, fist strength.

    python examples/read_values_every_second.py

Values are floats, usually 0..1 ("tilt" is -1..1). Which ones move depends on the device:
EEG headsets give focus / relax / blink / clench / tilt, the EMG kit gives fist_left / fist_right.

値(集中度・拳の強さなど)を 1 秒ごとに読む見本。
"""
import brainpuppet as bp

app = bp.App()


@app.every(1.0)                               # called about once a second while running
def show():
    bar = "#" * int(app.value("fist_left") * 20)
    print(f"focus {app.value('focus'):.2f}  relax {app.value('relax'):.2f}  fist_left {app.value('fist_left'):.2f} {bar}")


app.run()
