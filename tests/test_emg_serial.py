# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""Arduino の筋電セット(arduino:ポート)と、機材にない合図の点検。

本物の Arduino の代わりに、仮想のシリアルポート(pty)の向こうで「ニセの Arduino」を動かします。
ニセの Arduino は brainpuppet_emg.ino と同じ形式で筋電を送り、届いた命令を記録します。
"""
import asyncio
import json
import os
import pathlib
import threading
import time

import numpy as np
import pytest

import brainpuppet as bp
from brainpuppet.arduino import ArduinoEMGSource
from brainpuppet.check import check_hub, missing_cues, used_names

ROOT = pathlib.Path(__file__).resolve().parents[1]
BOXING = json.loads((ROOT / "brainpuppet/web/configs/boxing.json").read_text(encoding="utf-8"))
ROBOT = json.loads((ROOT / "examples/robot.json").read_text(encoding="utf-8"))
ARM = json.loads((ROOT / "examples/emg_arm.json").read_text(encoding="utf-8"))

pytestmark = pytest.mark.skipif(os.name == "nt", reason="仮想シリアルポート(pty)は Linux / Mac だけ")


class FakeArduino:
    """pty の向こう側で brainpuppet_emg.ino のふりをする。"""

    def __init__(self, kind="raw", fs=500, hello=True):
        import tty
        self.master, slave = os.openpty()
        tty.setraw(slave)
        self.path = os.ttyname(slave)
        self._slave = slave
        self.kind, self.fs, self.hello = kind, fs, hello
        self.flex = {0: False, 1: False}     # 力を入れている腕
        self.received: list[str] = []
        self._run = True
        self.rng = np.random.default_rng(1)
        threading.Thread(target=self._send, daemon=True).start()
        threading.Thread(target=self._recv, daemon=True).start()

    def _sample(self, ch):
        on = self.flex[ch]
        if self.kind == "raw":           # 512 を中心に揺れる生の波形。力を入れると大きく揺れる
            v = 512 + self.rng.normal(0, 160 if on else 4)
        else:                            # 力の大きさ(ふだん 30、握ると 400 くらい)
            v = (400 if on else 30) + self.rng.normal(0, 3)
        return int(np.clip(v, 0, 1023))

    def _send(self):
        # 本物の Arduino はポートを開くと再起動してから話し始める。
        # pyserial は開くときに受信済みの分を捨てるので、開かれるまで少し待つ
        time.sleep(0.5)
        if self.hello:
            os.write(self.master, f"BP EMG 2 {self.fs} {'raw' if self.kind == 'raw' else 'env'}\r\n".encode())
        t0, n = time.monotonic(), 0
        while self._run:
            due = int((time.monotonic() - t0) * self.fs)
            if due > n:
                lines = "".join(f"E,{self._sample(0)},{self._sample(1)}\r\n" for _ in range(due - n))
                n = due
                try:
                    os.write(self.master, lines.encode())
                except OSError:
                    return
            time.sleep(0.004)

    def _recv(self):
        buf = b""
        while self._run:
            try:
                data = os.read(self.master, 1024)
            except OSError:
                return
            buf += data
            *lines, buf = buf.split(b"\n")
            self.received += [l.decode().strip() for l in lines]

    def close(self):
        self._run = False
        time.sleep(0.05)
        for fd in (self.master, self._slave):
            try:
                os.close(fd)
            except OSError:
                pass


def run(src, script, rules_cfg=None, seconds=120):
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False, custom_file=None)
    events = []
    hub.on("*", lambda ev: events.append(ev["name"]))
    rules = bp.Rules(hub, {"safety": {"max_speed": None}, **rules_cfg}) if rules_cfg else None

    async def main():
        t = asyncio.ensure_future(hub.run_async(duration=seconds))
        await script(hub)
        hub.stop()
        await t
    asyncio.run(main())
    return hub, events, rules


# ------------------------------------------------------------ 点検(機材にない合図)
def test_used_names_finds_nested():
    rule = {"when": {"cue": "fist_left"}, "if": {"all": [{"value": "focus", "above": 0.5}, {"cue": "clench"}]},
            "do": [{"bone": "head.tilt", "from": "tilt"}, {"if": {"value": "myvar", "above": 1}, "then": []}]}
    assert used_names(rule) == {"fist_left", "focus", "clench", "tilt"}


def test_missing_cues_muse_like():
    # Muse のように筋電がない機材: 拳の合図を使うルールが警告される
    hub = bp.Hub(bp.DummySource(emg=False), port=0, open_browser=False, verbose=False, custom_file=None)
    ws = check_hub(BOXING, hub)
    names = {w["name"] for w in ws}
    assert {"fist_left", "fist_right"} <= names, names
    assert all("筋電センサー" in w["reason"] for w in ws if w["name"].startswith("fist"))
    assert "blink" not in names and "clench" not in names
    # 全部そろったダミーなら警告なし
    full = bp.Hub(bp.DummySource(), port=0, open_browser=False, verbose=False, custom_file=None)
    assert check_hub(BOXING, full) == []


def test_missing_cues_eeg_only_values():
    cues = {"tilt": {"available": False, "reason": "傾きセンサーが必要です"}}
    cfg = {"rules": [{"name": "集中で光る", "when": {"value": "focus", "above": 0.8}, "do": []},
                     {"name": "傾き", "map": {"value": "tilt", "to": "head.tilt"}},
                     {"name": "自作", "when": {"cue": "まゆを上げる"}, "do": []}]}
    ws = missing_cues(cfg, cues, has_eeg=False)
    assert [w["name"] for w in ws] == ["focus", "tilt"]
    assert "集中で光る" in ws[0]["message"] and "脳波計" in ws[0]["message"]


# ------------------------------------------------------------ Arduino の筋電セット
def test_arduino_raw_fist_drives_arm_on_same_port():
    ard = FakeArduino("raw")
    src = bp.open_source("arduino:" + ard.path)
    assert isinstance(src, ArduinoEMGSource)

    async def script(hub):
        await asyncio.sleep(2.5)
        assert hub.source.status == "streaming", (hub.source.status, hub.source.error)
        ard.received.clear()
        ard.flex[0] = True; await asyncio.sleep(0.8); ard.flex[0] = False; await asyncio.sleep(1.2)
        ard.flex[1] = True; await asyncio.sleep(1.0); ard.flex[1] = False; await asyncio.sleep(1.5)
    try:
        hub, events, rules = run(src, script, ARM)
    finally:
        got = list(ard.received)
        ard.close()
    assert src.device_info.startswith("BP EMG 2 500")
    assert src.error == ""
    assert events.count("fist_left") == 1 and events.count("fist_left_end") == 1, events
    assert "fist_right" in events
    assert not any(e in events for e in ("blink", "clench", "eyes_closed", "tilt_left"))   # 脳波の合図は出ない
    assert rules.warnings == []
    # 同じポートに、グリッパー(S0)と腕(S1)の命令と、生きてるよ(H)が届いた
    s0 = [int(l[3:]) for l in got if l.startswith("S0:")]
    s1 = [int(l[3:]) for l in got if l.startswith("S1:")]
    assert s0[0] == 150 and s0[-1] == 30, s0                  # 閉じて、離すと開く
    # 戻りは速さの上限どおり少しずつ(上限は時間あたりなので、PC が重いと 1 回の幅は大きくなる)
    assert all(b <= a for a, b in zip(s0[1:], s0[2:])) and len(s0) >= 5, s0
    assert all(abs(a - b) <= 30 for a, b in zip(s0[1:], s0[2:])), s0
    assert max(s1) > 100, s1
    assert "H" in got
    assert got[-1] == "STOP"          # 終わるときは止まれ
    q = {c["name"]: c["quality"] for c in hub.quality}
    assert set(q) == {"EMG_L", "EMG_R"} and all(v == "good" for v in q.values()), hub.quality


def test_arduino_envelope_and_warnings():
    ard = FakeArduino("env")
    src = bp.open_source("arduino:" + ard.path)

    async def script(hub):
        await asyncio.sleep(2.0)
        ard.flex[1] = True; await asyncio.sleep(0.8); ard.flex[1] = False; await asyncio.sleep(1.2)
    try:
        hub, events, rules = run(src, script, ROBOT | {"outputs": {}})
    finally:
        ard.close()
    assert src.emg_kind == "envelope"                       # Arduino の知らせで切り替わった
    assert events.count("fist_right") == 1 and events.count("fist_right_end") == 1, events
    names = {w["name"] for w in rules.warnings}
    assert {"clench", "tilt", "focus"} <= names, names       # robot.json の脳波・傾きのルールは警告される
    assert "fist_left" not in names
    assert hub.values["focus"] == 0.5                        # 脳波がないので集中度は動かない


def test_arduino_rate_mismatch_is_reported():
    ard = FakeArduino("raw", fs=250)
    src = bp.open_source("arduino:" + ard.path)

    async def script(hub):
        await asyncio.sleep(1.0)
    try:
        run(src, script)
    finally:
        ard.close()
    assert "--emg-rate 250" in src.error


def test_arduino_missing_port():
    src = bp.open_source("arduino:/dev/does-not-exist")

    async def script(hub):
        await asyncio.sleep(0.5)
    run(src, script)
    assert src.status == "error" and "開けませんでした" in src.error


def test_arduino_record_and_replay(tmp_path):
    ard = FakeArduino("env")
    src = bp.open_source("arduino:" + ard.path)
    path = {}

    async def script(hub):
        await asyncio.sleep(1.5)
        hub.recorder.start(str(tmp_path / "emg.npz"))
        await asyncio.sleep(2.0)
        ard.flex[0] = True; await asyncio.sleep(0.8); ard.flex[0] = False; await asyncio.sleep(1.5)
        path["p"] = hub.recorder.stop()
    try:
        run(src, script)
    finally:
        ard.close()
    play = bp.open_source("replay:" + path["p"])
    assert play.eeg_names == [] and play.emg_kind == "envelope"

    async def script2(hub):
        await asyncio.sleep(5.0)
    _, events, _ = run(play, script2)
    assert events.count("fist_left") == 1, events


class GroveLike(FakeArduino):
    """Grove EMG Detector のまね: 力を抜いていても約 1.5V(307)、握ると上がる。右腕は 0(センサー 1 個)。"""

    def __init__(self):
        self.level, self.grip = 0.0, 0.0
        super().__init__("env")

    def _sample(self, ch):
        if ch == 1:
            return 0
        self.level += (self.grip - self.level) * 0.02
        return int(np.clip(307 + self.level * 368 + self.rng.normal(0, 3), 0, 1023))


def test_grove_offset_envelope_detects_light_and_strong_grip():
    # 以前は「ふだんの何倍か」で見ていたため、1.5V の下駄がある Grove では強く握っても反応しなかった
    ard = GroveLike()
    src = bp.open_source("arduino:" + ard.path)
    marks = {}

    async def script(hub):
        await asyncio.sleep(3.0)
        for name, g in (("strong", 1.0), ("light", 0.25), ("twitch", 0.04)):
            marks[name] = len(events)
            ard.grip = g
            await asyncio.sleep(1.2)
            ard.grip = 0
            await asyncio.sleep(1.5)
        marks["end"] = len(events)

    events = []
    orig_run = run

    def run_capture(src, script):
        hub = bp.Hub(src, port=0, open_browser=False, verbose=False, custom_file=None)
        hub.on("*", lambda ev: events.append(ev["name"]))

        async def main():
            t = asyncio.ensure_future(hub.run_async(duration=60))
            await script(hub)
            hub.stop()
            await t
        asyncio.run(main())
        return hub
    try:
        hub = run_capture(src, script)
    finally:
        ard.close()
    seg = lambda a, b: events[marks[a]:marks[b]]
    assert seg("strong", "light") == ["fist_left", "fist_left_end"], events
    assert seg("light", "twitch") == ["fist_left", "fist_left_end"], events
    assert seg("twitch", "end") == [], events                        # ほんの少しの力みでは出ない
    assert "fist_right" not in events
    q = {c["name"]: c["quality"] for c in hub.quality}
    assert q == {"EMG_L": "good", "EMG_R": "off"}
