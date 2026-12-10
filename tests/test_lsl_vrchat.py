# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""LSL(本物の pylsl の代わりに、同じ形のニセもの)と、VRChat に送る中身(本物の UDP で受け取って確かめる)。"""
import asyncio
import socket
import sys
import threading
import time
import types

import numpy as np
import pytest

import brainpuppet as bp
from brainpuppet._net import osc_parse


# ------------------------------------------------------------------ ニセの pylsl
class _Ch:
    def __init__(self, labels, i=0):
        self.labels, self.i = labels, i

    def child(self, name):
        return self

    def child_value(self, name):
        return self.labels[self.i] if self.i < len(self.labels) else ""

    def next_sibling(self):
        return _Ch(self.labels, self.i + 1)


class FakeInfo:
    def __init__(self, name, type_, fs, n, labels=None, gen=None):
        self._name, self._type, self._fs, self._n = name, type_, fs, n
        self._labels = labels or []
        self.gen = gen                       # gen(t_array) -> (n, len) の値

    def name(self): return self._name
    def type(self): return self._type
    def nominal_srate(self): return self._fs
    def channel_count(self): return self._n
    def desc(self): return _Ch(self._labels)


class FakeInlet:
    def __init__(self, info, max_buflen=10):
        self._info, self.t0, self.sent, self.markers = info, time.monotonic(), 0, []

    def info(self): return self._info

    def pull_chunk(self, timeout=0.0, max_samples=1024):
        if self._info._fs == 0:                         # マーカー
            out, self.markers = [[m] for m in self.markers], []
            return out, [0.0] * len(out)
        due = int((time.monotonic() - self.t0) * self._info._fs)
        n = min(due - self.sent, max_samples)
        if n <= 0:
            return [], []
        t = (self.sent + np.arange(n)) / self._info._fs
        self.sent += n
        x = self._info.gen(t)
        return x.T.tolist(), t.tolist()

    def close_stream(self): pass


@pytest.fixture
def fake_pylsl(monkeypatch):
    mod = types.ModuleType("pylsl")
    mod.streams = []
    mod.resolve_byprop = lambda prop, value, timeout=1.0: [
        s for s in mod.streams if {"name": s.name(), "type": s.type(), "source_id": ""}.get(prop) == value]
    mod.StreamInlet = FakeInlet
    monkeypatch.setitem(sys.modules, "pylsl", mod)
    return mod


def _emg_gen(rng):
    def gen(t):
        on = ((t % 3.0) > 1.5) & ((t % 3.0) < 2.2)       # 3 秒ごとに 0.7 秒、左腕に力
        left = rng.normal(0, 0.004, t.size) + on * rng.normal(0, 0.12, t.size)   # mV で届く
        right = rng.normal(0, 0.004, t.size)
        return np.vstack([left, right])
    return gen


def run(hub, script, seconds=30):
    async def main():
        task = asyncio.ensure_future(hub.run_async(duration=seconds))
        await asyncio.sleep(0.3)
        await script(hub)
        hub.stop()
        await task
    asyncio.run(main())


def test_lsl_emg_stream_detects_fist(fake_pylsl):
    fake_pylsl.streams.append(FakeInfo("MyEMG", "EMG", 500, 2, ["L", "R"], _emg_gen(np.random.default_rng(0))))
    src = bp.open_source("lsl:type=EMG&scale=1000")          # mV → µV
    assert src.name == "lsl:MyEMG" and src.fs == 500 and src.eeg_names == [] and src.emg_names == ["EMG_L", "EMG_R"]
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False, custom_file=None)
    ev = []
    hub.on("*", lambda e: ev.append(e["name"]))

    async def script(h):
        await asyncio.sleep(7.0)
        assert h.source.status == "streaming"
    run(hub, script)
    assert ev.count("fist_left") >= 2 and "fist_right" not in ev, ev


def test_lsl_eeg_with_emg_channels_and_errors(fake_pylsl):
    gen = lambda t: np.vstack([np.sin(2 * np.pi * 10 * t) * 10] * 6)
    fake_pylsl.streams.append(FakeInfo("OpenBCI_EEG", "EEG", 250, 6, ["Fp1", "Fp2", "C3", "C4", "", ""], gen))
    src = bp.open_source("lsl:name=OpenBCI_EEG&emg=4,5")
    assert src.eeg_names == ["Fp1", "Fp2", "C3", "C4"] and src.emg_names == ["EMG_L", "EMG_R"]
    src2 = bp.open_source("lsl:EEG")
    assert src2.eeg_names == ["Fp1", "Fp2", "C3", "C4", "ch5", "ch6"]       # 名前が欠けていたら番号
    with pytest.raises(ValueError, match="見つかりません"):
        bp.open_source("lsl:type=NIRS&timeout=0.1")
    with pytest.raises(ValueError, match="emg="):
        bp.open_source("lsl:type=EEG&emg=9")
    fake_pylsl.streams.append(FakeInfo("M", "Markers", 0, 1))
    with pytest.raises(ValueError, match="マーカー"):
        bp.open_source("lsl:type=Markers")


def test_lsl_markers_become_external_cues(fake_pylsl):
    from brainpuppet.lsl import LSLMarkers
    fake_pylsl.streams.append(FakeInfo("BCI", "Markers", 0, 1))
    hub = bp.Hub(bp.open_source("dummy"), port=0, open_browser=False, verbose=False, custom_file=None)
    m = LSLMarkers(hub, "type=Markers")
    ev = []
    hub.on("*", lambda e: ev.append((e["name"], e.get("confidence"), e["source"])) if e["source"] == "lsl" else None)

    async def script(h):
        m.inlet.markers += ["jump 0.8", "wave", "blink", "bad name"]       # blink は内蔵の名前なので無視
        await asyncio.sleep(0.4)
    run(hub, script)
    assert ev == [("jump", 0.8, "lsl"), ("wave", None, "lsl")]


def test_lsl_without_pylsl(monkeypatch):
    monkeypatch.setitem(sys.modules, "pylsl", None)
    with pytest.raises(ImportError, match="pip install pylsl"):
        bp.open_source("lsl:type=EEG")


# ------------------------------------------------------------------ VRChat
def test_vrchat_messages_over_udp():
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(0.2)
    port = rx.getsockname()[1]
    got = []

    def listen():
        while not stop.is_set():
            try:
                data, _ = rx.recvfrom(4096)
            except socket.timeout:
                continue
            got.append((time.monotonic(), osc_parse(data)))
    stop = threading.Event()
    th = threading.Thread(target=listen, daemon=True)
    th.start()

    src = bp.open_source("dummy")
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False, custom_file=None)
    import json
    from brainpuppet.hub import WEB_DIR
    cfg = json.load(open(f"{WEB_DIR}/configs/vrchat.json", encoding="utf-8"))
    cfg["outputs"]["vrc"]["port"] = port
    rules = bp.Rules(hub, cfg)
    assert rules.warnings == []                               # 全部 optional なので警告は出ない

    async def script(h):
        await asyncio.sleep(3.5)                                          # まばたきの検出は数秒なじんでから
        src.inject("fist_left", True); await asyncio.sleep(0.5); src.inject("fist_left", False)
        await asyncio.sleep(0.6)
        src.inject("clench", True); await asyncio.sleep(1.2)            # 食いしばったまま終わる
        for _ in range(3):
            src.inject("blink"); await asyncio.sleep(0.45)
        await asyncio.sleep(0.5)
    try:
        run(hub, script)
        time.sleep(0.3)
    finally:
        stop.set(); th.join(1); rx.close()
    msgs = [m for _, m in got if m]
    jump = [a for addr, a in msgs if addr == "/input/Jump"]
    assert jump[:2] == [[1], [0]], jump                                    # 押して離す(int)
    fwd = [a for addr, a in msgs if addr == "/input/MoveForward"]
    assert fwd[0] == [1] and fwd[-1] == [0], fwd                            # 終わるとき離す
    clench = [a for addr, a in msgs if addr == "/avatar/parameters/BP_Clench"]
    assert clench and clench[0] == [True]
    focus = [a for addr, a in msgs if addr == "/avatar/parameters/BP_Focus"]
    assert focus and all(isinstance(a[0], float) and 0 <= a[0] <= 1 for a in focus)
    fist = [a for addr, a in msgs if addr == "/avatar/parameters/BP_FistL"]
    assert fist and max(a[0] for a in fist) > 0.3
    chat = [a for addr, a in msgs if addr == "/chatbox/input"]
    assert chat and chat[0][0].startswith("brainpuppet: 集中度 0.") and chat[0][1:] == [True, False], chat
