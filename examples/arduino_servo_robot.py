# Copyright 2026 ut181749ut. SPDX-License-Identifier: Apache-2.0
"""Move Arduino servos (a gripper, a robot arm) with your fist.

    python examples/arduino_servo_robot.py

1. Upload examples/arduino/brainpuppet_servo to the Arduino that drives the servos.
2. Set PORT to its serial port and DRY_RUN = False.
Safety is built in: if the signal is lost for 1 s the outputs stop, and the Arduino stops
by itself when the PC goes quiet. "max_speed" limits servo speed (degrees per second).

Arduino のサーボを動かす見本。DRY_RUN = True の間は、送る内容を表示するだけです。
"""
import brainpuppet as bp

PORT = "COM5"                                 # e.g. "COM5" on Windows, "/dev/ttyACM0" on Linux
DRY_RUN = True                                # True: print what would be sent. False: really send.

app = bp.App()
bp.Rules(app.hub, dry_run=DRY_RUN, config={
    "outputs": {"arduino": {"type": "serial", "port": PORT, "baud": 115200}},
    "safety": {"watchdog": 1.0, "heartbeat": 0.5, "max_speed": 300},
    "rules": [
        {"when": {"cue": "fist_left"}, "do": [{"servo": "arduino", "channel": 0, "angle": 160}]},      # close gripper
        {"when": {"cue": "fist_left_end"}, "do": [{"servo": "arduino", "channel": 0, "angle": 20}]},   # open gripper
        # fist strength 0..1 -> servo 1 angle 30..150, smoothed
        {"map": {"value": "fist_right", "to": "servo:arduino:1", "in": [0, 1], "out": [30, 150], "smooth": 0.15}},
    ],
})
app.run()
