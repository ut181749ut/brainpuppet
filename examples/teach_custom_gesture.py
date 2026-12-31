# Copyright 2026 ut181749ut. SPDX-License-Identifier: Apache-2.0
"""Teach your own cue by example, then use it like a built-in one.

    python examples/teach_custom_gesture.py

The first run asks you to perform the gesture 8 times (follow the prompts in the terminal).
It is remembered per device (~/.brainpuppet/devices/<device>/), so later runs start at once.
With no hardware the dummy signal acts the gesture out by itself, so you can see the flow.

自分の合図を覚えさせる見本。初めてのときだけ、指示に合わせて 8 回やります。
"""
import brainpuppet as bp

app = bp.App()
app.teach("uppercut")                         # app.teach("uppercut", again=True) records it again


@app.on("uppercut")
def upper(event):
    print("uppercut!", event.get("confidence"))


app.run()
