# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""脳波の録画と再生(デバイスがなくても開発できるように)。

録画:  画面の「録画」ボタン、または  brainpuppet run --record   /  brainpuppet record --seconds 60
再生:  brainpuppet run --board replay:recordings/rec-xxxx.npz --loop

ファイルは numpy の .npz で、生の信号(脳波・筋電・傾き)と、そのとき届いた合図の記録が入っています。
再生すると信号から合図をもう一度検出します。キーボードで直接送った合図は記録どおりの時刻に送り直します。
"""
from __future__ import annotations

import json
import os
import time

import numpy as np

from .sources import Chunk, Source


class Recorder:
    def __init__(self, hub):
        self.hub = hub
        self.active = False
        self.path = None
        self._parts = {"eeg": [], "emg": [], "accel": []}
        self._events = []
        self._n = 0
        self._t0 = 0.0

    @property
    def seconds(self):
        return self._n / self.hub.source.fs

    def start(self, path: str | None = None):
        if self.active:
            return self.path
        if not path:
            os.makedirs("recordings", exist_ok=True)
            path = os.path.join("recordings", time.strftime("rec-%Y%m%d-%H%M%S.npz"))
        self.path = path
        self._parts = {"eeg": [], "emg": [], "accel": []}
        self._events, self._n, self._t0 = [], 0, time.monotonic()
        self.active = True
        return path

    def write(self, c: Chunk):
        if not self.active:
            return
        self._parts["eeg"].append(c.eeg.astype(np.float32))
        if c.emg is not None:
            self._parts["emg"].append(c.emg.astype(np.float32))
        if c.accel is not None:
            self._parts["accel"].append(c.accel.astype(np.float32))
        self._n += c.n

    def mark(self, ev: dict):
        if self.active:
            self._events.append({"sample": self._n, "name": ev.get("name"), "source": ev.get("source"),
                                 **{k: v for k, v in ev.items() if k not in ("type", "t", "name", "source")}})

    def stop(self) -> str | None:
        if not self.active:
            return None
        self.active = False
        src = self.hub.source
        cat = lambda k: np.concatenate(self._parts[k], axis=1) if self._parts[k] else np.zeros((0, 0), np.float32)  # noqa: E731
        np.savez_compressed(
            self.path, eeg=cat("eeg"), emg=cat("emg"), accel=cat("accel"), fs=src.fs,
            eeg_names=np.array(src.eeg_names), emg_names=np.array(src.emg_names),
            rail_uv=src.rail_uv, events=json.dumps(self._events, ensure_ascii=False),
            info=json.dumps({"source": src.name, "kind": src.kind, "emg_kind": getattr(src, "emg_kind", "raw"),
                             "flat_uv": getattr(src, "flat_uv", 0.3), "recorded": time.strftime("%Y-%m-%d %H:%M:%S")},
                            ensure_ascii=False))
        return self.path

    def status(self):
        return {"type": "recording", "active": self.active, "path": self.path,
                "seconds": round(self.seconds, 1) if self.active else None}

    async def handle(self, msg):
        cmd = msg.get("cmd")
        if cmd == "record_start":
            self.start(msg.get("path"))
            await self.hub.broadcast(self.status())
        elif cmd == "record_stop":
            path = self.stop()
            await self.hub.broadcast({**self.status(), "saved": path})
        elif cmd in ("playback", "record_status"):
            src = self.hub.source
            if cmd == "playback" and isinstance(src, PlaybackSource):
                src.control(msg.get("action"), msg.get("value"))
            await self.hub.broadcast(self.status())


class PlaybackSource(Source):
    """録画ファイルを実時間で流すソース。"""

    kind = "playback"

    def __init__(self, path: str, loop: bool = False, speed: float = 1.0):
        super().__init__()
        if not os.path.exists(path):
            raise FileNotFoundError(f"録画ファイルがありません: {path} / Recording file not found: {path}")
        d = np.load(path, allow_pickle=False)
        self.path = path
        self.name = "再生: " + os.path.basename(path)
        self.fs = int(d["fs"])
        self.eeg = d["eeg"].astype(float)
        self.emg = d["emg"].astype(float) if d["emg"].size else None
        self.accel = d["accel"].astype(float) if d["accel"].size else None
        self.eeg_names = [str(x) for x in d["eeg_names"]]
        self.emg_names = [str(x) for x in d["emg_names"]] if self.emg is not None else []
        self.has_accel = self.accel is not None
        self.rail_uv = float(d["rail_uv"])
        self.events = json.loads(str(d["events"]))
        self.info_meta = json.loads(str(d["info"]))
        self.emg_kind = self.info_meta.get("emg_kind", "raw")      # Arduino の筋電セットの録画でも同じに動く
        self.flat_uv = self.info_meta.get("flat_uv", 0.3)
        self.total = self.eeg.shape[1]
        self.loop, self.speed = loop, speed
        self.pos = 0
        self.paused = False
        self._clock = None
        self._pending: list = []

    @property
    def seconds(self):
        return self.total / self.fs

    def start(self):
        self._clock = time.monotonic()
        self.status = "streaming"

    def control(self, action, value=None):
        if action == "pause":
            self.paused = True
        elif action == "resume":
            self.paused, self._clock = False, time.monotonic()
        elif action == "restart":
            self.pos, self._clock, self.status = 0, time.monotonic(), "streaming"
        elif action == "speed" and value:
            self.speed = float(value)
        elif action == "seek" and value is not None:
            self.pos = int(np.clip(float(value), 0, 1) * self.total)

    def info(self):
        return {**super().info(), "position": round(self.pos / self.fs, 1), "length": round(self.seconds, 1),
                "paused": self.paused, "loop": self.loop, "speed": self.speed}

    def pop_events(self):
        out, self._pending = self._pending, []
        return out

    def read(self) -> Chunk | None:
        if self._clock is None:
            self.start()
        now = time.monotonic()
        if self.paused or self.status == "ended":
            self._clock = now
            return None
        n = int((now - self._clock) * self.fs * self.speed)
        if n <= 0:
            return None
        self._clock += n / (self.fs * self.speed)
        a, b = self.pos, min(self.total, self.pos + n)
        # キーボードで直接送った合図は記録どおりに送り直す(信号から検出できないため)
        for ev in self.events:
            if a <= ev["sample"] < b and ev.get("source") == "keyboard":
                self._pending.append(ev)
        self.pos = b
        if self.pos >= self.total:
            if self.loop:
                self.pos = 0
            else:
                self.status = "ended"
        sl = slice(a, b)
        return Chunk(self.eeg[:, sl], None if self.emg is None else self.emg[:, sl],
                     None if self.accel is None else self.accel[:, sl])


def add_cli(sub, add_common, make_hub):
    def cmd_record(a):
        hub = make_hub(a)
        path = hub.recorder.start(a.out)
        print(f"[録画] {path}  ({'%d 秒' % a.seconds if a.seconds else 'Ctrl+C で止める'})")
        try:
            hub.run(duration=a.seconds or None, calibrate=a.calibrate)
        finally:
            saved = hub.recorder.stop() or path
            print(f"\n[保存] {saved}  →  brainpuppet run --board replay:{saved}")

    p = sub.add_parser("record", help="信号を録画する(画面も開く)")
    add_common(p)
    p.add_argument("--out", default=None, help="保存先(.npz)")
    p.add_argument("--seconds", type=float, default=0, help="この秒数で止める(0 なら Ctrl+C まで)")
    p.set_defaults(fn=cmd_record)
