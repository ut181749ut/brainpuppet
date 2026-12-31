# Copyright 2026 ut181749ut. SPDX-License-Identifier: Apache-2.0
"""Play any PC game with your muscles: a cue presses a keyboard key.

    pip install pynput
    python examples/fist_to_keyboard_key.py

Left fist -> taps Space (jump). Right fist -> holds W while you keep clenching (walk).
Change KEYS below for your game. Without pynput it only prints what it would press.

合図でキーボードのキーを押す見本(どんな PC ゲームにも使えます)。
"""
import brainpuppet as bp

try:
    from pynput.keyboard import Controller, Key
    keyboard = Controller()
    SPACE = Key.space
except Exception as e:                        # not installed, or no desktop to type into
    print("pynput is not available, so keys are only printed:", e)
    keyboard, SPACE = None, "space"


def press(key):
    print("press", key)
    if keyboard:
        keyboard.press(key)


def release(key):
    print("release", key)
    if keyboard:
        keyboard.release(key)


app = bp.App()                                # Arduino EMG kit if connected, else dummy + keyboard


@app.on("fist_left")                          # one tap per clench
def jump():
    press(SPACE)
    release(SPACE)


@app.on("fist_right")                         # hold the key while the fist is clenched ...
def walk_start():
    press("w")


@app.on("fist_right_end")                     # ... and let go when the fist opens
def walk_stop():
    release("w")


app.run()
