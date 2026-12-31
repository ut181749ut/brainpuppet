# Copyright 2026 ut181749ut. SPDX-License-Identifier: Apache-2.0
"""Drive a VTube Studio (Live2D) model: values -> parameters, cues -> hotkeys.

    python examples/vtube_studio_avatar.py

1. In VTube Studio: Settings -> turn on "Start API" (port 8001).
2. Set DRY_RUN = False below and run. Press "Allow" in VTube Studio the first time.
3. In the model settings, pick BP_FistLeft / BP_Focus ... as the INPUT of a parameter,
   and name a hotkey "BP_PunchLeft" to trigger it with your left fist. See docs/vtubestudio.md.

VTube Studio のモデルを動かす見本。DRY_RUN = True の間は、送る内容を表示するだけです。
"""
import brainpuppet as bp

DRY_RUN = True                                # True: print what would be sent. False: really send.

app = bp.App()
bp.Rules(app.hub, dry_run=DRY_RUN, config={
    "outputs": {"vts": {"type": "vtubestudio", "port": 8001}},
    "safety": {"watchdog": 1.0, "heartbeat": None, "max_speed": None},
    "rules": [
        # "optional": skip the rule quietly when the current device cannot produce that cue
        {"optional": True, "map": {"value": "fist_left", "to": "vts:vts:param:BP_FistLeft"}},
        {"optional": True, "map": {"value": "focus", "to": "vts:vts:param:BP_Focus"}},
        {"optional": True, "when": {"cue": "fist_left"}, "do": [{"vts": "vts", "hotkey": "BP_PunchLeft"}]},
    ],
})
app.run()
