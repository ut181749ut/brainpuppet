# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""信号の入力元(ソース)。

どのソースも ``read()`` を呼ぶたびに「前回から増えた分」を ``Chunk`` で返します。

- ``DummySource``     : ライブラリ内蔵のダミー。脳波・筋電・傾きセンサーをまねて作り、
                        キーボードの操作(inject)や画面の指示にも反応する。機器なしで全機能を試せる
- ``BrainFlowSource`` : BrainFlow 対応機器。SYNTHETIC_BOARD / MUSE_2_BOARD / MUSE_S_BOARD / CYTON_BOARD など
- ``PlaybackSource``  : 録画したファイルを再生する(recorder.py)
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Chunk:
    """New samples from one read(): eeg (channels, n) in µV, optional emg (channels, n) in µV, optional accel (3, n) in g.

    read() 1 回分の新しいデータ。単位は µV(傾きは g)。"""
    eeg: np.ndarray                      # (EEG ch, n)
    emg: np.ndarray | None = None        # (EMG ch, n)
    accel: np.ndarray | None = None      # (3, n)
    t: float = field(default_factory=time.monotonic)

    @property
    def n(self) -> int:
        return self.eeg.shape[1]


class Source:
    """Base class for a signal source. To add a device, subclass it: set name, fs, eeg_names, emg_names,
    has_accel, and return a Chunk of the new samples from read() (None when nothing new). See docs/adding_devices.md.

    ソースの基底クラス。自作デバイスに対応させるときはこれを継承します。"""

    kind = "device"
    name = "source"
    fs: int = 256
    eeg_names: list = []
    emg_names: list = []
    has_accel: bool = False
    rail_uv: float = 1e9          # この値を超えたら「電極が外れている」とみなす

    def __init__(self):
        self.status = "stopped"   # stopped / connecting / streaming / no_data / error
        self.error = ""

    def start(self):
        self.status = "streaming"

    def stop(self):
        self.status = "stopped"

    def read(self) -> Chunk | None:
        raise NotImplementedError

    def info(self) -> dict:
        return {"kind": self.kind, "name": self.name, "fs": self.fs, "eeg": list(self.eeg_names),
                "emg": list(self.emg_names), "accel": self.has_accel,
                "status": self.status, "error": self.error}

    # ダミー以外では何もしない(キーボードの「信号を注入」用)
    def inject(self, what: str, on: bool | None = None, **kw):
        return False

    def follow(self, hint: str | None):
        """キャリブレーションなどの指示。ダミーは指示どおりに「演技」する。"""


# ---------------------------------------------------------------- ダミー
HOLDABLE = {"clench", "eyes_closed", "tilt_left", "tilt_right", "fist_left", "fist_right",
            "focus_up", "relax_up"}
MIN_SECONDS = {"clench": 0.45, "fist_left": 0.35, "fist_right": 0.35, "tilt_left": 0.5, "tilt_right": 0.5}
PULSE_SECONDS = {"blink": 0.0, "clench": 0.6, "eyes_closed": 2.6, "tilt_left": 1.0,
                 "tilt_right": 1.0, "fist_left": 0.45, "fist_right": 0.45}


class DummySource(Source):
    """Built-in synthetic signal (4 EEG + 2 EMG channels + accelerometer) so everything works with no hardware.
    inject("fist_left") etc. makes the matching signal appear. It is not real EEG.

    機器なしで全機能を試すためのダミー。

    脳波 4ch(Muse と同じ配置)+ 筋電 2ch(左右の前腕)+ 傾きセンサー を作ります。
    ``inject()`` でまばたき・食いしばり・目を閉じる・頭の傾き・拳を握る を起こせます。
    ``focus_up`` / ``relax_up`` を押している間は、集中・リラックスのときの脳波に近づきます。
    本物の脳波ではありません。
    """

    kind = "dummy"
    name = "dummy"

    def __init__(self, fs: int = 256, seed: int | None = None, emg: bool = True, accel: bool = True):
        super().__init__()
        self.fs = fs
        self.eeg_names = ["TP9", "AF7", "AF8", "TP10"]
        self.emg_names = ["EMG_L", "EMG_R"] if emg else []
        self.has_accel = accel
        self.rail_uv = 187000.0
        self.rng = np.random.default_rng(seed)
        self._t = 0.0
        self._t0 = None
        self._phase = self.rng.uniform(0, 2 * np.pi, (4, 6))
        self._next_blink = 3.0
        self.blink_times: list[float] = []
        self._held: dict[str, float] = {}        # name → 終了時刻(inf = 押しっぱなし)
        self._pressed: dict[str, float] = {}
        self._pending_blinks: list[float] = []
        self.focus = 0.4                         # 0〜1 の「頭の状態」
        self.relax = 0.5
        self.loose: set[int] = set()             # 外れている電極
        self.hint: str | None = None
        self.custom_signatures: dict[str, tuple] = {}
        self._lock = threading.Lock()

    # ---- 操作 ----
    def start(self):
        self._t0 = time.monotonic() - self._t
        self.status = "streaming"

    def inject(self, what: str, on: bool | None = None, **kw) -> bool:
        """on=None なら一瞬(既定の長さ)、True/False なら押す/離す。"""
        with self._lock:
            now = self._t
            if what == "blink":
                self._pending_blinks.append(now + 0.05)
                return True
            if what.startswith("loose_"):
                i = int(what.split("_")[1])
                (self.loose.add if (on if on is not None else i not in self.loose) else self.loose.discard)(i)
                return True
            if what not in HOLDABLE and not what.startswith("custom:"):
                return False
            if on is None:
                self._held[what] = now + PULSE_SECONDS.get(what, 0.8)
            elif on:
                self._held[what] = float("inf")
                self._pressed[what] = now
            else:
                # すぐ離しても、検出できる最低限の長さは続ける
                start = self._pressed.pop(what, now)
                end = max(now, start + MIN_SECONDS.get(what, 0.0))
                if end > now:
                    self._held[what] = end
                else:
                    self._held.pop(what, None)
            return True

    def follow(self, hint):
        self.hint = hint

    def _active(self, name, t):
        end = self._held.get(name)
        h = self.hint
        hinted = h == name or (h == "focus" and name == "focus_up") or (h == "relax" and name == "relax_up")
        return hinted or (end is not None and t < end)

    # ---- 生成 ----
    def _generate(self, n):
        fs = self.fs
        t = self._t + np.arange(n) / fs
        tm = t[-1] if n else self._t
        dt = n / fs
        # 頭の状態はゆっくりさまよい、キー/指示で上がる
        self.focus += (0.35 + 0.15 * np.sin(0.05 * tm) - self.focus) * min(1, dt / 8)
        self.relax += (0.45 + 0.15 * np.sin(0.037 * tm + 1) - self.relax) * min(1, dt / 8)
        if self._active("focus_up", tm):
            self.focus += (0.95 - self.focus) * min(1, dt / 1.2)
            self.relax += (0.15 - self.relax) * min(1, dt / 1.5)
        if self._active("relax_up", tm):
            self.relax += (0.95 - self.relax) * min(1, dt / 1.2)
            self.focus += (0.15 - self.focus) * min(1, dt / 1.5)
        f, r = self.focus, self.relax
        eyes = self._active("eyes_closed", tm)
        amp = {
            2.0: 12.0,
            6.0: 8.0 * (1.3 - 0.8 * f),
            10.0: 7.0 * (0.4 + 1.2 * r) * (2.8 if eyes else 1.0),
            20.0: 2.5 * (0.5 + 1.6 * f) * (1.2 - 0.5 * r),
            38.0: 1.2,
        }
        x = self.rng.normal(0, 2.5, (4, n))
        for k, (fr, a) in enumerate(amp.items()):
            wob = 0.03 * fr / 0.2 * np.sin(2 * np.pi * 0.2 * t) / (2 * np.pi)
            gain = np.array([1.2, 0.8, 0.8, 1.2])[:, None] if fr == 10.0 else 1.0
            x += gain * a * np.sin(2 * np.pi * (fr * t - wob) + self._phase[:, [k]])
        x += 5 * np.sin(2 * np.pi * 0.6 * t + self._phase[:, [5]])
        x += 1.0 * np.sin(2 * np.pi * 50 * t)
        # まばたき(前頭 AF7/AF8)
        blink_centers = []
        if not eyes:
            while self._next_blink < tm:
                blink_centers.append(self._next_blink)
                self._next_blink += self.rng.uniform(2.5, 7.0)
        else:
            self._next_blink = max(self._next_blink, tm + 1.0)
        while self._pending_blinks and self._pending_blinks[0] < tm:
            blink_centers.append(self._pending_blinks.pop(0))
        for c in blink_centers:
            self.blink_times.append(c)
            x[[1, 2]] += 220 * np.exp(-0.5 * ((t - c) / 0.07) ** 2)
        # 食いしばり: 側頭(TP9/TP10)に強い筋電
        if self._active("clench", tm):
            noise = self.rng.normal(0, 35, (4, n))
            k = max(1, fs // 40)                     # 低い周波数を引いて、30Hz 以上が中心の筋電らしくする
            low = (np.stack([np.convolve(r, np.ones(k) / k, mode="same") for r in noise]) if n >= k
                   else noise.mean(axis=1, keepdims=True))
            x += np.array([1.0, 0.35, 0.35, 1.0])[:, None] * (noise - low) * 1.2
        # 自作の合図(ダミー用): 名前ごとに決まった「くせ」を出す
        for name, (ch, freq, gain) in self.custom_signatures.items():
            if self._active("custom:" + name, tm):
                x[ch] += gain * np.sin(2 * np.pi * freq * t)
        for i in self.loose:
            x[i] = 600 * np.sin(2 * np.pi * 50 * t) + self.rng.normal(0, 400, n)
        emg = None
        if self.emg_names:
            emg = self.rng.normal(0, 2.5, (2, n))
            for i, side in enumerate(("left", "right")):
                if self._active("fist_" + side, tm):
                    burst = self.rng.normal(0, 70, n)
                    emg[i] += burst
                    emg[1 - i] += 0.08 * burst
        acc = None
        if self.has_accel:
            ang = 0.0
            if self._active("tilt_left", tm):
                ang = np.radians(25)
            elif self._active("tilt_right", tm):
                ang = -np.radians(25)
            self._tilt = getattr(self, "_tilt", 0.0)
            self._tilt += (ang - self._tilt) * min(1, dt / 0.15)
            g = np.array([np.sin(self._tilt), 0.02, np.cos(self._tilt)])
            acc = g[:, None] + self.rng.normal(0, 0.01, (3, n))
        self._t = t[-1] + 1 / fs if n else self._t
        return x, emg, acc

    def custom_signature(self, name: str):
        """自作の合図(ダミー)に、名前ごとに違う信号のくせを割り当てる。"""
        h = sum(ord(c) * (i + 1) for i, c in enumerate(name))
        self.custom_signatures[name] = (h % 4, 14 + h % 9, 14.0)

    def read(self) -> Chunk | None:
        with self._lock:
            if self._t0 is None:
                self.start()
            n = int((time.monotonic() - self._t0 - self._t) * self.fs)
            if n <= 0:
                return None
            n = min(n, self.fs * 5)
            eeg, emg, acc = self._generate(n)
            # 押しっぱなしでないものは時間で終わる
            self._held = {k: v for k, v in self._held.items() if v > self._t}
            return Chunk(eeg, emg, acc)


# ---------------------------------------------------------------- BrainFlow
class BrainFlowSource(Source):
    """Any BrainFlow board, e.g. "MUSE_2_BOARD", "MUSE_S_BOARD", "CYTON_BOARD" (needs ``pip install brainflow``).

    BrainFlow 対応機器(要 ``pip install brainflow``)。

    emg_channels に脳波チャンネルの番号(0 始まり)を渡すと、そのチャンネルを筋電として扱います。
    例: Cyton の 7・8 番に前腕の電極をつないだら emg_channels=[6, 7]
    """

    kind = "device"

    def __init__(self, board: str = "SYNTHETIC_BOARD", serial_port: str = "", mac_address: str = "",
                 emg_channels: list[int] | None = None, eeg_channels: list[int] | None = None,
                 timeout: int = 15, **params):
        super().__init__()
        try:
            from brainflow.board_shim import BoardIds, BoardShim, BrainFlowInputParams
        except ImportError as e:
            raise ImportError("実機を使うには BrainFlow が必要です: pip install brainflow"
                              " / BrainFlow is required for this device: pip install brainflow") from e
        self._BoardShim = BoardShim
        name = board.upper()
        if name not in BoardIds.__members__:
            raise ValueError(f"不明なボード名: {board} / Unknown board name: {board} "
                             f"(examples: MUSE_2_BOARD, MUSE_S_BOARD, CYTON_BOARD; or \"dummy\", \"arduino:COM5\")")
        self.name = name
        p = BrainFlowInputParams()
        p.serial_port = serial_port
        p.mac_address = mac_address
        p.timeout = timeout
        for k, v in params.items():
            setattr(p, k, v)
        self.board_id = BoardIds[name].value
        self.board = BoardShim(self.board_id, p)
        self.fs = BoardShim.get_sampling_rate(self.board_id)
        rows = BoardShim.get_eeg_channels(self.board_id)
        try:
            names = list(BoardShim.get_eeg_names(self.board_id))
        except Exception:
            names = []
        names = (names + [f"CH{i + 1}" for i in range(len(rows))])[:len(rows)]
        emg_idx = set(emg_channels or [])
        eeg_idx = [i for i in (eeg_channels if eeg_channels is not None else range(len(rows)))
                   if i not in emg_idx]
        self.eeg_rows = [rows[i] for i in eeg_idx]
        self.eeg_names = [names[i] for i in eeg_idx]
        self.emg_rows = [rows[i] for i in sorted(emg_idx)]
        self.emg_names = [f"EMG_{'LR'[k] if len(emg_idx) == 2 else k + 1}" for k in range(len(self.emg_rows))]
        self.rail_uv = 187000.0 if "CYTON" in name or "GANGLION" in name else 1e9
        # 傾きセンサー(Cyton / SYNTHETIC は本体、Muse は補助プリセット)
        self.accel_rows, self.accel_preset = [], None
        try:
            self.accel_rows = BoardShim.get_accel_channels(self.board_id)
        except Exception:
            try:
                from brainflow.board_shim import BrainFlowPresets
                self.accel_preset = BrainFlowPresets.AUXILIARY_PRESET
                self.accel_rows = BoardShim.get_accel_channels(self.board_id, self.accel_preset)
            except Exception:
                self.accel_rows = []
        self.has_accel = len(self.accel_rows) == 3
        self._last_acc = np.array([0.0, 0.0, 1.0])
        self._last_data = 0.0
        self._thread = None

    def _connect(self):
        try:
            self.board.prepare_session()
            if self.accel_preset is not None and "MUSE" in self.name:
                try:
                    self.board.config_board("p50")   # Muse の加速度などを有効にする
                except Exception:
                    pass
            self.board.start_stream()
            self._last_data = time.monotonic()
            self.status = "streaming"
        except Exception as e:
            self.status, self.error = "error", str(e)

    def start(self):
        self.status = "connecting"
        self._thread = threading.Thread(target=self._connect, daemon=True)
        self._thread.start()

    def stop(self):
        try:
            if self.status in ("streaming", "no_data"):
                self.board.stop_stream()
            self.board.release_session()
        except Exception:
            pass
        self.status = "stopped"

    def _accel(self, n, data):
        if not self.has_accel:
            return None
        if self.accel_preset is not None:          # Muse: 補助プリセットの最新値で埋める
            try:
                aux = self.board.get_board_data(preset=self.accel_preset)
                if aux.shape[1]:
                    self._last_acc = aux[self.accel_rows, -1]
            except Exception:
                pass
            return np.repeat(self._last_acc[:, None], n, axis=1)
        a = data[self.accel_rows].astype(float)
        # Cyton は加速度が更新されないサンプルが 0 なので、直前の値で埋める
        ok = np.any(a != 0, axis=0)
        idx = np.where(ok, np.arange(n), -1)
        idx = np.maximum.accumulate(idx)
        out = np.where(idx >= 0, a[:, np.maximum(idx, 0)], self._last_acc[:, None])
        if ok.any():
            self._last_acc = a[:, np.flatnonzero(ok)[-1]]
        return out

    def read(self) -> Chunk | None:
        if self.status not in ("streaming", "no_data"):
            return None
        try:
            data = self.board.get_board_data()
        except Exception as e:
            self.status, self.error = "error", str(e)
            return None
        now = time.monotonic()
        if data.shape[1] == 0:
            if now - self._last_data > 2.0:
                self.status = "no_data"
            return None
        self._last_data = now
        self.status = "streaming"
        n = data.shape[1]
        emg = data[self.emg_rows] if self.emg_rows else None
        return Chunk(np.ascontiguousarray(data[self.eeg_rows]), emg, self._accel(n, data))


# 自分で足した機材(register_source)。名前 → 作る関数
_REGISTRY: dict = {}


def register_source(name: str, factory) -> None:
    """Register a new device under a name: factory(arg, **kw) must return a Source.

    新しい機材を名前で使えるようにする(docs/adding_devices.md)。

        bp.register_source("mydevice", lambda arg, **kw: MySource(arg))
        bp.open_source("mydevice:COM5")          # factory("COM5", **kw) が呼ばれる
        brainpuppet run --board mydevice:COM5    # (登録するコードを先に読み込んだとき)
    """
    _REGISTRY[name.lower()] = factory


def _load_py_source(spec: str, arg: str, kw: dict) -> Source:
    """"py:モジュール:クラス[:引数]" で、自分の Python ファイルの機材を読み込む。"""
    import importlib
    import sys as _sys
    mod_name, _, cls_name = spec.partition(":")
    if not cls_name:
        raise ValueError('py: の書き方は "py:モジュール名:クラス名" です(例 py:my_device:MySource)'
                         ' / Write it as "py:module:Class", e.g. py:my_device:MySource')
    if os.getcwd() not in _sys.path:
        _sys.path.insert(0, os.getcwd())             # いまいるフォルダの .py も読めるように
    cls = getattr(importlib.import_module(mod_name), cls_name, None)
    if cls is None:
        raise ValueError(f"{mod_name} の中に {cls_name} が見つかりません / {cls_name} was not found in {mod_name}")
    src = cls(arg) if arg else cls()
    if not isinstance(src, Source):
        raise ValueError(f"{cls_name} は brainpuppet.Source を継承していません / {cls_name} must subclass brainpuppet.Source")
    return src


def open_source(name: str = "dummy", **kw) -> Source:
    """Create a Source from a name: "dummy", "arduino:COM5" (or "arduino:/dev/ttyACM0"), "MUSE_2_BOARD",
    "MUSE_S_BOARD", "CYTON_BOARD" (pass serial_port="COM3"), "lsl:type=EEG", "replay:file.npz",
    "py:module:Class", or a name added with register_source.

    名前からソースを作る。

    - "dummy"(既定): 内蔵ダミー
    - "replay:ファイル名": 録画の再生
    - "arduino:ポート名": Arduino の筋電セット(arduino.py。例: arduino:COM3, arduino:/dev/ttyACM0)
    - "lsl:type=EEG" など: LSL(Lab Streaming Layer)のストリーム(lsl.py)
    - "py:モジュール:クラス[:引数]": 自分で書いた機材のクラス(docs/adding_devices.md)
    - register_source で登録した名前("名前:引数")
    - それ以外: BrainFlow のボード名(SYNTHETIC_BOARD, MUSE_2_BOARD, MUSE_S_BOARD, CYTON_BOARD など)
    """
    low = name.lower()
    if low.startswith("lsl:"):
        from .lsl import LSLSource
        return LSLSource(name[4:])
    if low.startswith("py:"):
        rest = name[3:]
        parts = rest.split(":", 2)
        return _load_py_source(":".join(parts[:2]), parts[2] if len(parts) > 2 else "", kw)
    head, _, arg = name.partition(":")
    if head.lower() in _REGISTRY:
        src = _REGISTRY[head.lower()](arg, **kw)
        if not isinstance(src, Source):
            raise ValueError(f"register_source の {head} が Source を返しませんでした"
                             f" / the factory registered as {head} did not return a Source")
        return src
    if low in ("dummy", "demo", "synthetic"):
        return DummySource(**{k: v for k, v in kw.items() if k in ("fs", "seed", "emg", "accel")})
    if low.startswith("replay:"):
        from .recorder import PlaybackSource
        return PlaybackSource(name.split(":", 1)[1], **{k: v for k, v in kw.items() if k in ("loop", "speed")})
    if low.startswith("arduino:"):
        from .arduino import ArduinoEMGSource
        opts = {"emg_kind": kw.get("emg_kind"), "fs": kw.get("emg_rate"), "channels": kw.get("emg_count"),
                "baud": kw.get("baud")}
        return ArduinoEMGSource(name.split(":", 1)[1], **{k: v for k, v in opts.items() if v})
    allowed = ("serial_port", "mac_address", "emg_channels", "eeg_channels", "timeout")
    return BrainFlowSource(name, **{k: v for k, v in kw.items() if k in allowed and v not in (None, "")})
