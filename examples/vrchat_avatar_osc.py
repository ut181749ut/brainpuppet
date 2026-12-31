# Copyright 2026 ut181749ut. SPDX-License-Identifier: Apache-2.0
"""Control a VRChat avatar over OSC: jump, walk, avatar parameters, chatbox.

    python examples/vrchat_avatar_osc.py

1. In VRChat: Action Menu -> Options -> OSC -> Enabled.
2. Set DRY_RUN = False below and run (VRChat listens on port 9000 of the same PC).
Avatar parameters named BP_FistL / BP_Focus (Float) receive the values. See docs/vrchat.md.

VRChat のアバターを OSC で動かす見本。DRY_RUN = True の間は、送る内容を表示するだけです。
"""
import brainpuppet as bp

DRY_RUN = True                                # True: print what would be sent. False: really send.

app = bp.App()
bp.Rules(app.hub, dry_run=DRY_RUN, config={
    "outputs": {"vrc": {"type": "vrchat", "host": "127.0.0.1", "port": 9000}},
    "safety": {"watchdog": 1.0, "heartbeat": None, "max_speed": None},
    "rules": [
        {"optional": True, "when": {"cue": "fist_left"},                       # left fist -> jump
         "do": [{"vrchat": "vrc", "input": "Jump", "pulse": 0.15}]},
        {"optional": True, "while": {"cue": "fist_right"},                     # hold right fist -> walk forward
         "start": [{"vrchat": "vrc", "input": "MoveForward", "value": 1}],
         "end": [{"vrchat": "vrc", "input": "MoveForward", "value": 0}]},
        {"optional": True, "map": {"value": "fist_left", "to": "vrchat:vrc:param:BP_FistL"}},
        {"optional": True, "map": {"value": "focus", "to": "vrchat:vrc:param:BP_Focus"}},
        {"optional": True, "when": {"cue": "blink", "count": 3, "within": 1.5},  # three blinks -> chatbox
         "do": [{"vrchat": "vrc", "chat": "focus {focus}"}]},
    ],
})
app.run()
