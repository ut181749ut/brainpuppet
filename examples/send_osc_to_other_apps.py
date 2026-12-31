# Copyright 2026 ut181749ut. SPDX-License-Identifier: Apache-2.0
"""Send cues and values as OSC to any app that listens (TouchDesigner, Max, Resolume, Unreal, your own).

    python examples/send_osc_to_other_apps.py

Sends /brainpuppet/cue <name> on every cue and /brainpuppet/focus <0..1> ten times a second
to 127.0.0.1:9000. Change HOST / PORT / the addresses to what your app expects.

合図と値を OSC でほかのアプリに送る見本。
"""
import brainpuppet as bp

HOST, PORT = "127.0.0.1", 9000

osc = bp.OSCOutput(HOST, PORT)
osc.open()
app = bp.App()


@app.on("*")
def on_cue(event):
    osc.send_osc("/brainpuppet/cue", event["name"])


@app.every(0.1)
def send_values():
    osc.send_osc("/brainpuppet/focus", app.value("focus"))
    osc.send_osc("/brainpuppet/fist_left", app.value("fist_left"))


try:
    app.run()
finally:
    osc.close()
