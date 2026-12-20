# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""かんたん起動版(launcher.py): 機材のつなぎ替え・設定の保存・ロボットアーム。ブラウザなしで命令を直接送って確かめる。"""
import asyncio
import json
import os

import pytest

import brainpuppet as bp
from brainpuppet.check import missing_cues
from brainpuppet.launcher import IdleSource, Launcher, devices, make_source


def run(home, script, seconds=60):
    hub = bp.Hub(IdleSource(), port=0, open_browser=False, verbose=False, custom_file=None)
    lau = Launcher(hub, str(home))
    sent = []
    orig = hub.broadcast

    async def capture(msg):
        if msg.get("type") not in ("state",):
            sent.append(msg)
        await orig(msg)
    hub.broadcast = capture

    async def main():
        t = asyncio.ensure_future(hub.run_async(duration=seconds))
        await asyncio.sleep(0.3)
        await script(hub, lau, sent)
        hub.stop()
        await t
    asyncio.run(main())
    return hub, lau, sent


def last(sent, typ):
    return [m for m in sent if m.get("type") == typ][-1]


def test_devices_and_bad_input():
    ids = [d["id"] for d in devices()]
    assert ids == ["keyboard", "muse", "cyton", "arduino"]
    with pytest.raises(ValueError):
        make_source({"device": "arduino", "port": ""})
    with pytest.raises(ValueError):
        make_source({"device": "toaster"})


def test_keyboard_connect_save_load_and_switch(tmp_path):
    async def script(hub, lau, sent):
        await hub.handle({"cmd": "launcher"})
        assert last(sent, "launcher")["device"] == {}
        await hub.handle({"cmd": "connect", "device": "keyboard"})
        await asyncio.sleep(1.0)
        m = last(sent, "connected")
        assert m["ok"] and m["device"]["slug"] == "keyboard"
        assert hub.source.kind == "dummy" and hub.cues.describe()["fist_left"]["available"]
        cfg = {"rules": [{"when": {"cue": "blink"}, "do": [{"play": "wave"}]}], "launcher": {"boxing": {"punch_left": "blink_x2"}}}
        await hub.handle({"cmd": "save_config", "name": "boxing_keyboard", "config": cfg})
        s = last(sent, "saved")
        assert s["url"] == "/user/configs/boxing_keyboard.json"
        assert hub.server.routes[s["url"]].endswith("boxing_keyboard.json")      # ブラウザから読める
        await hub.handle({"cmd": "load_config", "name": "boxing_keyboard"})
        assert last(sent, "config")["config"] == cfg
        await hub.handle({"cmd": "save_config", "name": "../../evil", "config": {}})
        assert last(sent, "saved")["name"] == "evil"                               # フォルダの外には書かない
        await hub.handle({"cmd": "disconnect"})
        await asyncio.sleep(0.3)
        assert hub.source.kind == "idle" and hub.source.status == "idle"
    hub, lau, sent = run(tmp_path, script)
    assert (tmp_path / "configs" / "evil.json").exists()
    assert json.loads((tmp_path / "last_device.json").read_text(encoding="utf-8"))["id"] == "keyboard"
    assert any(m["type"] == "hello" and m["source"]["kind"] == "dummy" for m in sent)


def test_connect_error_is_reported(tmp_path):
    async def script(hub, lau, sent):
        await hub.handle({"cmd": "connect", "device": "arduino", "port": "/dev/does-not-exist"})
        await asyncio.sleep(1.0)
        await hub.handle({"cmd": "connect", "device": "arduino", "port": ""})
    hub, lau, sent = run(tmp_path, script)
    msgs = [m for m in sent if m["type"] == "connected"]
    assert "ポートを選んで" in msgs[-1]["error"] and not msgs[-1]["ok"]


@pytest.mark.skipif(os.name == "nt", reason="仮想シリアルポートは Linux / Mac だけ")
def test_arduino_robot_start_stop(tmp_path):
    from test_emg_serial import FakeArduino
    ard = FakeArduino("raw")

    async def script(hub, lau, sent):
        await hub.handle({"cmd": "robot_start"})
        assert "筋電セット" in last(sent, "robot")["error"]                       # つなぐ前は動かせない
        await hub.handle({"cmd": "connect", "device": "arduino", "port": ard.path})
        await asyncio.sleep(2.0)
        assert last(sent, "connected")["ok"] and hub.source.eeg_names == []
        assert not hub.cues.describe()["blink"]["available"]
        await hub.handle({"cmd": "robot_start"})
        assert last(sent, "robot")["running"] and hub.rules is not None and hub.rules.warnings == []
        ard.received.clear()
        ard.flex[0] = True
        await asyncio.sleep(0.8)
        ard.flex[0] = False
        await asyncio.sleep(0.8)
        await hub.handle({"cmd": "robot_stop"})
        assert hub.rules is None
        n = len(hub.tick_hooks)
        await asyncio.sleep(0.3)                  # ニセの Arduino が読み終わるのを待つ
        got = list(ard.received)
        assert "S0:150" in got and got[-1] == "STOP", got[-5:]
        ard.received.clear()
        await asyncio.sleep(1.2)
        assert not [g for g in ard.received if g.startswith("S") or g == "H"]    # 止めたあとは何も送らない
        assert len(hub.tick_hooks) == n == 0
        await hub.handle({"cmd": "robot_start"})
        await hub.handle({"cmd": "connect", "device": "keyboard"})               # 機材を変えるとアームも止まる
        await asyncio.sleep(0.5)
        assert hub.rules is None
    try:
        run(tmp_path, script)
    finally:
        ard.close()


def test_optional_rules_are_not_warned():
    cfg = {"rules": [{"name": "キー「←」→ 避ける", "when": {"cue": "tilt_left"}, "do": [], "optional": True},
                     {"name": "傾き", "when": {"cue": "tilt_right"}, "do": []}]}
    ws = missing_cues(cfg, {"tilt": {"available": False, "reason": "x"}})
    assert [w["rules"] for w in ws] == [["傾き"]]


def test_switching_device_tells_screen_outputs_stopped(tmp_path):
    """機材をつなぎ替えると VRChat / VTube Studio への送信は止まる。画面の「送っています」も消えること"""
    async def script(hub, lau, sent):
        await hub.handle({"cmd": "connect", "device": "keyboard"})
        await hub.handle({"cmd": "vrchat_start"})
        assert last(sent, "vrchat")["running"]
        await hub.handle({"cmd": "connect", "device": "keyboard"})
        assert hub.rules is None
        assert not last(sent, "vrchat")["running"]
        assert not last(sent, "vts")["running"]
        await hub.handle({"cmd": "vrchat_start"})
        await hub.handle({"cmd": "disconnect"})
        assert not last(sent, "vrchat")["running"]
    run(tmp_path, script)
