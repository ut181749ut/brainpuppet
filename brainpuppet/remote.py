# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""外のプログラムから brainpuppet に合図を送る(将来の BCI、別のアプリ、自作の機材)。

brainpuppet 側を --osc-in 9100 付きで起動しておき(かんたん起動版は最初から 9100 で待っています)、

    from brainpuppet.remote import CueSender
    s = CueSender()                      # 同じ PC の 9100 番へ
    s.cue("jump")                        # 合図を送る
    s.cue("jump", confidence=0.85)       # 正確性付き(ルールの min_confidence で選べる)
    s.value("arousal", 0.7)              # 値を送る(map や if で使える)

中身は OSC(/bp/cue 名前 [正確性]、/bp/value 名前 値)なので、Python 以外からも送れます。
WebSocket なら {"cmd": "cue", "name": "jump", "confidence": 0.85} を ws://localhost:8765/ws へ。
詳しくは docs/external_cues.md。
"""
from __future__ import annotations

from ._net import OSCClient


class CueSender:
    """Send cues and values into a running brainpuppet from another program (OSC, default port 9100).

        with CueSender() as s:
            s.cue("jump", confidence=0.85)
            s.value("arousal", 0.7)

    外のプログラムから、動いている brainpuppet に合図や値を送る。
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 9100) -> None:
        self._c = OSCClient(host, port)

    def cue(self, name: str, confidence: float | None = None) -> None:
        """Send a cue. confidence (0..1) is optional. 合図を送る。"""
        if confidence is None:
            self._c.send("/bp/cue", str(name))
        else:
            self._c.send("/bp/cue", str(name), float(confidence))

    def value(self, name: str, value: float) -> None:
        """Send a continuous value. 値を送る。"""
        self._c.send("/bp/value", str(name), float(value))

    def close(self) -> None:
        self._c.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def send_cue(name: str, confidence: float | None = None, host: str = "127.0.0.1", port: int = 9100) -> None:
    """Send one cue and close. 1 回だけ送るとき用。"""
    with CueSender(host, port) as s:
        s.cue(name, confidence)
