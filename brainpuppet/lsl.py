# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""LSL(Lab Streaming Layer)につなぐ。研究用の脳波計・筋電計の多くが、データを LSL で流せます
(OpenBCI GUI、BrainVision、g.tec、Emotiv の一部、OpenSignals など)。

    pip install pylsl
    brainpuppet run --board lsl:type=EEG                     # 種類が EEG の最初のストリーム
    brainpuppet run --board "lsl:name=OpenBCI_EEG"           # 名前で選ぶ
    brainpuppet run --board "lsl:type=EMG&scale=1000"        # 筋電(mV で届くなら 1000 倍して µV に)
    brainpuppet run --board "lsl:type=EEG&emg=6,7"           # 7・8 番目のチャンネルを左右の腕の筋電として使う
    brainpuppet run --lsl-markers type=Markers               # 文字のマーカーを、外からの合図として受け取る

書き方(& でつなぐ):
    name=… / type=… / source_id=…   どのストリームを使うか(どれか 1 つ。省略すると type=EEG)
    scale=数                         届いた値に掛ける数(µV にそろえる)
    emg=番号,番号                    筋電として使うチャンネル(0 始まり。1 つ目 = 左腕、2 つ目 = 右腕)
    timeout=秒                       ストリームを探す時間(既定 5 秒)
種類(type)が EMG のストリームは、全部のチャンネルを筋電として扱います。
"""
from __future__ import annotations

import time

import numpy as np

from .sources import Chunk, Source

_PROPS = ("name", "type", "source_id")


def _pylsl():
    try:
        import pylsl
    except ImportError as e:
        raise ImportError("LSL を使うには pylsl が必要です: pip install pylsl"
                          " / pylsl is required for LSL: pip install pylsl") from e
    return pylsl


def parse_query(q: str) -> dict:
    opts = {}
    for part in (q or "").split("&"):
        if "=" in part:
            k, v = part.split("=", 1)
            opts[k.strip().lower()] = v.strip()
        elif part.strip():
            opts["type"] = part.strip()           # "lsl:EEG" と書いてもよい
    return opts


def resolve(opts: dict):
    """LSL のストリームを探して、最初の 1 つの inlet を返す。"""
    pylsl = _pylsl()
    prop = next((p for p in _PROPS if p in opts), "type")
    value = opts.get(prop, "EEG")
    timeout = float(opts.get("timeout", 5))
    streams = pylsl.resolve_byprop(prop, value, timeout=timeout)
    if not streams:
        raise ValueError(f"LSL のストリームが見つかりません({prop}={value})。"
                         "送る側のソフトで LSL の送信をオンにしているか確かめてください"
                         f" / No LSL stream found ({prop}={value}). Is the sending app streaming over LSL?")
    return pylsl.StreamInlet(streams[0], max_buflen=10)


def _labels(info, n):
    names = []
    try:
        ch = info.desc().child("channels").child("channel")
        for _ in range(n):
            label = ch.child_value("label")
            names.append(label or "")
            ch = ch.next_sibling()
    except Exception:
        names = []
    names = (names + [""] * n)[:n]
    return [nm or f"ch{i + 1}" for i, nm in enumerate(names)]     # 名前のないチャンネルは番号で


class LSLSource(Source):
    """LSL の数値ストリーム 1 つを、脳波(と筋電)として読む。"""

    kind = "device"

    def __init__(self, query: str = "type=EEG", inlet=None):
        super().__init__()
        self.opts = parse_query(query)
        self.inlet = inlet if inlet is not None else resolve(self.opts)
        info = self.inlet.info()
        self.name = f"lsl:{info.name()}"
        fs = info.nominal_srate()
        if not fs or fs <= 0:
            raise ValueError(f"{info.name()} は一定の速さで届かないストリームです(マーカーなら --lsl-markers を使ってください)")
        self.fs = int(round(fs))
        n = info.channel_count()
        labels = _labels(info, n)
        self.scale = float(self.opts.get("scale", 1.0))
        if info.type().strip().upper() == "EMG":
            self.emg_idx, self.eeg_idx = list(range(n)), []
        else:
            emg = [int(x) for x in self.opts.get("emg", "").split(",") if x.strip()]
            bad = [i for i in emg if not 0 <= i < n]
            if bad:
                raise ValueError(f"emg= の番号 {bad} がありません(チャンネルは 0〜{n - 1})")
            self.emg_idx = emg
            self.eeg_idx = [i for i in range(n) if i not in emg]
        self.eeg_names = [labels[i] for i in self.eeg_idx]
        if len(self.emg_idx) == 2:
            self.emg_names = ["EMG_L", "EMG_R"]
        else:
            self.emg_names = [f"EMG_{labels[i]}" for i in self.emg_idx]
        self.has_accel = False
        self._last = 0.0

    def start(self):
        self.status = "connecting"
        self._last = time.monotonic()

    def stop(self):
        try:
            self.inlet.close_stream()
        except Exception:
            pass
        self.status = "stopped"

    def read(self) -> Chunk | None:
        if self.status in ("stopped", "error"):
            return None
        try:
            samples, _ = self.inlet.pull_chunk(timeout=0.0, max_samples=8192)
        except Exception as e:                     # 送る側が止まった、など
            self.status, self.error = "error", f"LSL: {e}"
            return None
        now = time.monotonic()
        if not samples:
            if now - self._last > 2.0:
                self.status = "no_data"
            return None
        self._last = now
        self.status, self.error = "streaming", ""
        x = np.asarray(samples, dtype=float).T * self.scale      # (チャンネル, サンプル)
        eeg = x[self.eeg_idx] if self.eeg_idx else np.zeros((0, x.shape[1]))
        emg = x[self.emg_idx] if self.emg_idx else None
        return Chunk(eeg, emg)


class LSLMarkers:
    """LSL の文字のマーカー(例: 他のソフトが判定した「jump」)を、外からの合図として hub に流す。"""

    def __init__(self, hub, query: str = "type=Markers", inlet=None):
        self.hub = hub
        self.inlet = inlet if inlet is not None else resolve(parse_query(query))
        hub.tick_hooks.append(self.poll)
        hub.stop_hooks.append(self.close)

    async def poll(self):
        try:
            samples, _ = self.inlet.pull_chunk(timeout=0.0, max_samples=256)
        except Exception:
            return
        for s in samples or []:
            if not s:
                continue
            text = str(s[0]).strip()
            name, _, conf = text.partition(" ")          # "jump 0.8" と書けば正確性付き
            try:
                c = float(conf) if conf else None
            except ValueError:
                continue                                  # 「名前 数」以外の形は無視
            await self.hub.external_cue(name, c, source="lsl")

    def close(self):
        try:
            self.inlet.close_stream()
        except Exception:
            pass
