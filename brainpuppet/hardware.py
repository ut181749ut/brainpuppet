# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""ハードウェアへの出力(Arduino・OSC など)と、安全の仕組み。

    out = SerialOutput("COM5")            # Arduino(pip install pyserial)
    out = OSCOutput("192.168.0.10", 9000) # OSC を受け取れるロボットやソフト
    out = PrintOutput()                   # 試し: 送る代わりに画面に出す(--dry-run)

送る内容は文字列(1 行)か、OSC のアドレスと値です。
Arduino 用には examples/arduino/brainpuppet_servo.ino を用意しています。
その形式: "S<番号>:<角度>"(サーボ)/ "D<ピン>:<0か1>"(オンオフ)/ "H"(生きてるよ)/ "STOP"(止まれ)
"""
from __future__ import annotations

import time

from ._net import OSCClient


class HardwareOutput:
    """Base class for outputs (Arduino, OSC, VRChat, VTube Studio). Subclass it and write send_line / send_osc
    to drive your own machine. Call open() before sending and close() when done.

    出力の基底クラス。自作の機械につなぐときはこれを継承して send_line / send_osc を書きます。"""

    name = "output"

    def open(self) -> None:
        """Connect. つなぐ。"""

    def close(self) -> None:
        """Disconnect. 切る。"""

    def send_line(self, text: str) -> None:
        """Send one line of text (serial outputs). 1 行送る。"""
        raise NotImplementedError(f"{type(self).__name__} は文字の送信に対応していません / does not support sending text lines")

    def send_osc(self, address: str, *values) -> None:
        """Send an OSC message (OSC outputs). OSC を送る。"""
        raise NotImplementedError(f"{type(self).__name__} は OSC に対応していません / does not support OSC")

    def servo(self, channel: int, angle: float) -> None:
        """Move servo `channel` to `angle` degrees (sends "S<channel>:<angle>"). サーボを動かす。"""
        self.send_line(f"S{channel}:{int(round(angle))}")

    def digital(self, pin: int, on: bool) -> None:
        """Turn a digital pin on or off (sends "D<pin>:<0|1>"). ピンをオンオフ。"""
        self.send_line(f"D{pin}:{1 if on else 0}")

    def heartbeat(self) -> None:
        """Keep-alive; the Arduino stops by itself when this stops arriving.

        「生きてるよ」。Arduino 側はこれが途切れると自分で止まる"""
        self.send_line("H")

    def stop(self) -> None:
        """Stop everything (servos released, pins off).

        止まれ(サーボの力を抜き、オンにしたピンをオフに)"""
        self.send_line("STOP")

    # ---- VRChat(OSC)。VRChatOutput 以外では OSC として送る(--dry-run の表示用) ----
    def vrc_param(self, name: str, value) -> None:
        """VRChat avatar parameter (/avatar/parameters/<name>). value: bool, int or float."""
        self.send_osc(f"/avatar/parameters/{name}", value)

    def vrc_input(self, name: str, value) -> None:
        """VRChat input (/input/<name>), e.g. "Jump", "MoveForward" with 1 / 0."""
        self.send_osc(f"/input/{name}", value)

    def vrc_chat(self, text: str) -> None:
        """Show text in the VRChat chatbox."""
        self.send_osc("/chatbox/input", text, True, False)

    # VTube Studio 用(VTubeStudioOutput 以外では何もしない)
    def vts_param(self, name: str, value: float) -> None:
        """VTube Studio: set a tracking parameter (only VTubeStudioOutput does something)."""

    def vts_hotkey(self, name: str) -> None:
        """VTube Studio: trigger a hotkey by name or id."""

    def vts_expression(self, file: str, active: bool = True) -> None:
        """VTube Studio: turn an expression file (.exp3.json) on or off."""



class SerialOutput(HardwareOutput):
    """Serial port output, e.g. an Arduino on "COM5" or "/dev/ttyACM0". USB でつないだ Arduino など。"""

    def __init__(self, port: str, baud: int = 115200, writer=None) -> None:
        self.port, self.baud = port, baud
        self._w = writer          # テスト用: write(bytes) を持つもの
        self._ser = None

    def open(self):
        if self._w is not None:
            return
        try:
            import serial
        except ImportError as e:
            raise ImportError("Arduino に送るには pyserial が必要です: pip install pyserial"
                              " / pyserial is required to talk to an Arduino: pip install pyserial") from e
        self._ser = serial.Serial(self.port, self.baud, timeout=0, write_timeout=0.2)
        time.sleep(1.5)           # Arduino は接続するとリセットされるので、起動を待つ
        self._w = self._ser

    def close(self):
        if self._ser:
            self._ser.close()

    def send_line(self, text: str):
        self._w.write((text.rstrip("\n") + "\n").encode())


class OSCOutput(HardwareOutput):
    """OSC で送る(ロボット・TouchDesigner・Max・Unity など)。"""

    def __init__(self, host: str = "127.0.0.1", port: int = 9000):
        self.host, self.port = host, port
        self._c = None

    def open(self):
        self._c = OSCClient(self.host, self.port)

    def close(self):
        if self._c:
            self._c.close()

    def send_osc(self, address: str, *values):
        vals = [float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v for v in values]
        self._c.send(address, *vals)

    def send_line(self, text: str):
        self._c.send("/brainpuppet/line", text)

    def servo(self, channel, angle):
        self._c.send(f"/servo/{channel}", float(angle))

    def digital(self, pin, on):
        self._c.send(f"/digital/{pin}", bool(on))

    def heartbeat(self):
        self._c.send("/brainpuppet/heartbeat", True)

    def stop(self):
        self._c.send("/brainpuppet/stop", True)



class VRChatOutput(HardwareOutput):
    """VRChat に OSC で送る(VRChat の設定で OSC をオンにしておく)。docs/vrchat.md

    - アバターのパラメーター: /avatar/parameters/名前(bool / int / float。アバター側の型に合わせる)
    - 操作: /input/Jump、/input/MoveForward など(押す = 1、離す = 0)
    - チャットボックス: /chatbox/input
    止まれ(STOP)が来たら、押しっぱなしの操作を全部離す(歩きっぱなしにならないように)。
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 9000):
        self.host, self.port = host, port
        self._c = None
        self.held: dict[str, object] = {}

    def open(self):
        self._c = OSCClient(self.host, self.port)

    def close(self):
        if self._c:
            self.stop()
            self._c.close()

    def send_osc(self, address: str, *values):
        self._c.send(address, *values)               # 型をそのまま(VRChat は型が合わないと無視する)

    def send_line(self, text: str):
        self.vrc_chat(text)

    def vrc_input(self, name: str, value):
        self._c.send(f"/input/{name}", value)
        if value:
            self.held[name] = value
        else:
            self.held.pop(name, None)

    def servo(self, channel, angle):
        pass                                          # VRChat にサーボはない

    def digital(self, pin, on):
        pass

    def heartbeat(self):
        pass                                          # VRChat には「生きてるよ」は要らない

    def stop(self):
        for name, v in list(self.held.items()):
            self._c.send(f"/input/{name}", 0.0 if isinstance(v, float) else 0)
        self.held.clear()


class PrintOutput(HardwareOutput):
    """Prints what would be sent instead of sending it (dry run / tests). Sent items are kept in .sent.

    送る代わりに記録して画面に出す(--dry-run とテスト用)。"""

    def __init__(self, name: str = "dry-run", quiet: bool = False) -> None:
        self.name, self.quiet = name, quiet
        self.sent: list = []

    def send_line(self, text):
        self.sent.append(("line", text))
        if not self.quiet and text != "H":       # 「生きてるよ」は多いので表示しない
            print(f"\n[{self.name}] {text}")

    def send_osc(self, address, *values):
        self.sent.append(("osc", address, values))
        if not self.quiet:
            print(f"\n[{self.name}] {address} {values}")

    def servo(self, channel, angle):
        self.send_line(f"S{channel}:{int(round(angle))}")

    # VTube Studio 用の命令も、試しのときは画面に出す
    def vts_param(self, name, value):
        self.sent.append(("vts_param", name, value))
        if not self.quiet:
            print(f"\n[{self.name}] param {name} = {value:.2f}" if isinstance(value, float) else f"\n[{self.name}] param {name} = {value}")

    def vts_hotkey(self, name):
        self.sent.append(("vts_hotkey", name))
        if not self.quiet:
            print(f"\n[{self.name}] hotkey {name}")

    def vts_expression(self, file, active=True):
        self.sent.append(("vts_expression", file, active))
        if not self.quiet:
            print(f"\n[{self.name}] expression {file} {'on' if active else 'off'}")


def make_output(spec: dict, dry_run: bool = False, name: str = "") -> HardwareOutput:
    """Build an output from one entry of a rules file's "outputs", e.g. {"type": "serial", "port": "COM5"}.
    type: serial / osc / vrchat / vtubestudio / print.

    設定ファイルの "outputs" の 1 つから出力を作る。"""
    kind = spec.get("type", "print")
    if dry_run or kind == "print":
        return PrintOutput(name or kind)
    if kind == "serial":
        return SerialOutput(spec["port"], int(spec.get("baud", 115200)))
    if kind == "osc":
        return OSCOutput(spec.get("host", "127.0.0.1"), int(spec.get("port", 9000)))
    if kind == "vrchat":
        return VRChatOutput(spec.get("host", "127.0.0.1"), int(spec.get("port", 9000)))
    if kind in ("vtubestudio", "vts"):
        from .vtubestudio import VTubeStudioOutput
        return VTubeStudioOutput(spec.get("host", "127.0.0.1"), int(spec.get("port", 8001)))
    raise ValueError(f"知らない出力の種類です: {kind}(serial / osc / vrchat / vtubestudio / print)"
                     f" / Unknown output type: {kind}. Use serial, osc, vrchat, vtubestudio or print.")
