# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""brainpuppet: drive games, 3D characters, VTube Studio, VRChat, Unity, Scratch and robots with EEG and EMG.

    import brainpuppet as bp

    app = bp.App()                  # finds an Arduino EMG kit, else dummy signal + keyboard (no hardware needed)

    @app.on("fist_left")            # cues: fist_left, fist_right, blink, clench, tilt_left, tilt_right, ...
    def jab():
        print("jab", app.value("fist_left"))

    app.run()

Start with bp.App. Lower level: bp.Hub (signal loop + web server), bp.Rules (cue -> serial / OSC / VRChat /
VTube Studio without code), bp.Source (add a device). Summary for AI assistants: llms.txt / docs/api.md.
Entertainment and hobby use only; not a medical device.

brainpuppet — 脳波と筋電で 3D モデルを動かす、エンタメ向けライブラリ。

Python 側はデバイスの接続・信号処理・合図の検出・配信を担当し、
ブラウザ側(web/js)で 3D モデルの表示と「合図 → 反応」の結び付けを行います。

    import brainpuppet as bp
    bp.Hub(bp.open_source("dummy")).run()

医療機器ではありません。エンタメ・研究・趣味用です。
Apache License 2.0(LICENSE を参照)。だれでも無料で使えます(商用も可)。
"""
import sys as _sys

# 英語版 Windows など、画面の文字コードで日本語を出せない環境でも止まらないようにする
for _s in (_sys.stdout, _sys.stderr):
    try:
        "脳".encode(_s.encoding or "ascii")
    except (UnicodeEncodeError, LookupError):
        try:
            _s.reconfigure(errors="backslashreplace")
        except Exception:
            pass
    except Exception:
        pass

from .arduino import ArduinoEMGSource
from .dsp import BANDS, band_powers, psd
from .hardware import HardwareOutput, OSCOutput, PrintOutput, SerialOutput
from .hub import Hub
from .easy import App
from .rules import Rules
from .sources import BrainFlowSource, Chunk, DummySource, Source, open_source, register_source
from .state import MindState, channel_quality

__version__ = "0.8.15"
__all__ = ["App", "Hub", "Rules", "HardwareOutput", "SerialOutput", "OSCOutput", "PrintOutput", "Source", "Chunk", "DummySource", "BrainFlowSource", "ArduinoEMGSource", "open_source", "register_source",
           "MindState", "channel_quality", "BANDS", "band_powers", "psd"]
