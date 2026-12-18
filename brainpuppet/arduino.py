# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""Arduino でつくる筋電セット(脳波計なしで、腕の筋電だけを使う)。

    brainpuppet run --board arduino:COM3                    # Windows
    brainpuppet run --board arduino:/dev/ttyACM0            # Linux / Mac
    brainpuppet robot --board arduino:COM3 --rules examples/emg_arm.json

Arduino には examples/arduino/brainpuppet_emg/brainpuppet_emg.ino を書き込みます。
A0 = 左腕、A1 = 右腕 の筋電センサー(MyoWare など)を読み、USB で送ってきます。
同じ Arduino でサーボも動かせます(設定ファイルの出力を "port": "source" にする)。

Arduino から届く行:
    BP EMG <チャンネル数> <1秒あたりの回数> <raw|env>     起動したとき(1 回)
    E,<A0の値>,<A1の値>                                   測った値(0〜1023)
"""
from __future__ import annotations

import os
import threading
import time

import numpy as np

from .sources import Chunk, Source


class _PosixPort:
    """pyserial がないとき用(Linux / Mac)。OS の機能でシリアルポートを開く。"""

    def __init__(self, path, baud):
        import termios
        import tty
        self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY)
        try:
            tty.setraw(self.fd, termios.TCSANOW)    # 届いていた分(起動の知らせ)を捨てない
            attrs = termios.tcgetattr(self.fd)
            speed = getattr(termios, f"B{baud}", None)
            if speed is not None:
                attrs[4] = attrs[5] = speed
            attrs[6][termios.VMIN], attrs[6][termios.VTIME] = 0, 2    # 0.2 秒で戻る
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        except termios.error:
            pass                      # 仮想ポートなど、設定できないものはそのまま使う

    def read(self, n=4096):
        try:
            return os.read(self.fd, n)
        except BlockingIOError:
            return b""

    def write(self, data: bytes):
        os.write(self.fd, data)

    def close(self):
        os.close(self.fd)


def open_port(path: str, baud: int = 115200):
    """シリアルポートを開く(pyserial があればそれを使う)。"""
    try:
        import serial
    except ImportError:
        if os.name == "nt":
            raise ImportError("Windows で Arduino を使うには pyserial が必要です: pip install pyserial") from None
        return _PosixPort(path, baud)
    return serial.Serial(path, baud, timeout=0.2, write_timeout=0.2)


class ArduinoEMGSource(Source):
    """Arduino の筋電セット。脳波はなく、筋電(と、つないだ数だけのチャンネル)だけ。

    emg_kind:
      "raw"      … センサーの生の波形(MyoWare の RAW、Grove EMG など)
      "envelope" … センサー側で力の大きさにならした値(MyoWare 2.0 の ENV 出力)
    Arduino が起動時に知らせてくれれば、そちらに合わせます。
    """

    kind = "device"

    def __init__(self, port: str, baud: int = 115200, fs: int = 500, channels: int = 2,
                 emg_kind: str = "raw", stream=None):
        super().__init__()
        self.port, self.baud = port, baud
        self.name = f"arduino:{port}"
        self.fs = fs
        self.eeg_names = []
        self.emg_names = ["EMG_L", "EMG_R"] if channels == 2 else [f"EMG_{i + 1}" for i in range(channels)]
        self.has_accel = False
        self.emg_kind = emg_kind
        self.rail_uv = 1023.0          # 0〜1023 の端に張り付いたら「振り切れ」
        self.flat_uv = 0.05            # ほぼ動かない = センサーが外れている
        self.device_info = ""          # Arduino からの起動の知らせ
        self._stream = stream          # テスト用: read(n) / write(bytes) を持つもの
        self._ser = None
        self._buf: list[list[int]] = []
        self._lock = threading.Lock()
        self._thread = None
        self._run = False
        self._last_data = 0.0

    # ---- 接続 ----
    def start(self):
        self.status = "connecting"
        self._run = True
        self._last_data = time.monotonic()    # ポートを開く前に read() が呼ばれても「何も届かない」としない
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def stop(self):
        self._run = False
        if self._thread:
            self._thread.join(timeout=1.0)
        if self._ser is not None and self._stream is None:
            try:
                self._ser.close()
            except Exception:
                pass
        if self.status != "error":        # つなげなかった理由は残す
            self.status = "stopped"

    def write(self, data: bytes):
        """Arduino に命令を送る(サーボなど。SerialOutput から使われる)。"""
        ser = self._ser
        if ser is not None:
            ser.write(data)

    def _reader(self):
        try:
            self._ser = self._stream if self._stream is not None else open_port(self.port, self.baud)
        except Exception as e:
            self.status, self.error = "error", f"{self.port} を開けませんでした: {e}"
            return
        self._last_data = time.monotonic()
        pending = b""
        while self._run:
            try:
                data = self._ser.read(4096)
            except Exception as e:
                self.status, self.error = "error", str(e)
                return
            if not data:
                time.sleep(0.005)
                continue
            pending += data
            *lines, pending = pending.split(b"\n")
            rows = []
            for raw in lines:
                line = raw.strip().decode("ascii", "ignore")
                if line.startswith("E,"):
                    try:
                        vals = [int(v) for v in line[2:].split(",")]
                    except ValueError:
                        continue                   # 途中で切れた行など
                    if len(vals) == len(self.emg_names):
                        rows.append(vals)
                elif line.startswith("BP EMG"):
                    self._hello(line)
            if rows:
                with self._lock:
                    self._buf.extend(rows)

    def _hello(self, line):
        self.device_info = line
        parts = line.split()
        try:
            ch, fs = int(parts[2]), int(parts[3])
        except (IndexError, ValueError):
            return
        kind = parts[4] if len(parts) > 4 else ""
        if kind in ("raw", "env"):
            self.emg_kind = "raw" if kind == "raw" else "envelope"
        problems = []
        if ch != len(self.emg_names):
            problems.append(f"チャンネル数が違います(Arduino: {ch}、PC: {len(self.emg_names)})")
        if fs != self.fs:
            problems.append(f"1 秒あたりの回数が違います(Arduino: {fs}、PC: {self.fs})。--emg-rate {fs} で起動してください")
        self.error = " / ".join(problems)

    def read(self) -> Chunk | None:
        if self.status in ("stopped", "error"):
            return None
        with self._lock:
            rows, self._buf = self._buf, []
        now = time.monotonic()
        if not rows:
            if self.status != "connecting" and now - self._last_data > 2.0:
                self.status = "no_data"
            elif self.status == "connecting" and now - self._last_data > 6.0:
                self.status = "no_data"
                self.error = self.error or "Arduino から何も届きません(スケッチを書き込んだか、ポート名が合っているか確認してください)"
            return None
        self._last_data = now
        self.status = "streaming"
        emg = np.asarray(rows, dtype=float).T
        return Chunk(np.zeros((0, emg.shape[1])), emg, None)

    def info(self):
        return {**super().info(), "emg_kind": self.emg_kind, "device_info": self.device_info}
