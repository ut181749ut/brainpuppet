# Copyright 2026 ut181749ut. SPDX-License-Identifier: Apache-2.0
"""Try brainpuppet with NO hardware: a dummy signal + your keyboard.

    python examples/try_without_hardware.py

A browser page opens. Click it once, then press F (left fist), J (right fist),
Space (jaw clench), B (blink). Each key fires the same cue a real sensor would.

機材なしで試す見本。開いたページをクリックしてから F / J / Space / B を押してください。
"""
import brainpuppet as bp

app = bp.App(device="dummy", browser=True)   # "dummy" never looks for hardware


@app.on("*")                                  # "*" = every cue
def show(event):
    print("cue:", event["name"])


app.run()                                     # Ctrl+C to stop
