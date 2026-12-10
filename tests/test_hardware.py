# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
import asyncio
import json

import brainpuppet as bp
from brainpuppet.hardware import SerialOutput


def run_rules(cfg, script, tmp_path=None, file=False):
    cfg = {"safety": {"max_speed": None}, **cfg}
    src = bp.DummySource(seed=4)
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False, custom_file=None)
    out = bp.PrintOutput("arduino", quiet=True)
    if file:
        path = tmp_path / "robot.json"
        path.write_text(json.dumps(cfg), encoding="utf-8")
        rules = bp.Rules(hub, path=str(path), outputs={"arduino": out})
    else:
        rules = bp.Rules(hub, cfg, outputs={"arduino": out})

    async def main():
        t = asyncio.ensure_future(hub.run_async(duration=120))
        await asyncio.sleep(3)
        out.sent.clear()
        await script(src, rules, out)
        hub.stop()
        await t
    asyncio.run(main())
    return out.sent, rules


CFG = {"rules": [
    {"when": {"cue": "fist_left"}, "do": [{"servo": "arduino", "channel": 0, "angle": 160}]},
    {"when": {"cue": "fist_left_end"}, "do": [{"servo": "arduino", "channel": 0, "angle": 20}]},
    {"while": {"cue": "clench"}, "start": [{"digital": "arduino", "pin": 13, "on": True}],
     "end": [{"digital": "arduino", "pin": 13, "on": False}]},
    {"when": {"cue": "fist_right", "count": 2, "within": 1.5},
     "do": [{"send": "arduino", "line": "HELLO"}, {"wait": 0.3, "then": [{"send": "arduino", "line": "BYE"}]}]},
    {"map": {"value": "tilt", "to": "servo:arduino:1", "in": [-1, 1], "out": [150, 30]}},
    {"when": {"cue": "blink"}, "do": [{"play": "jump"}, {"expression": "joy"}]},   # ブラウザ用は無視される
]}


def test_cues_drive_hardware():
    async def script(src, rules, out):
        src.inject("fist_left", True); await asyncio.sleep(0.6); src.inject("fist_left", False); await asyncio.sleep(1.0)
        src.inject("clench", True); await asyncio.sleep(0.8); src.inject("clench", False); await asyncio.sleep(1.0)
        src.inject("fist_right"); await asyncio.sleep(0.6); src.inject("fist_right"); await asyncio.sleep(1.2)
        src.inject("tilt_left", True); await asyncio.sleep(1.0); src.inject("tilt_left", False); await asyncio.sleep(1.0)
    sent, _ = run_rules(CFG, script)
    lines = [x[1] for x in sent if x[0] == "line" and x[1] not in ("H", "STOP")]
    order = [l for l in lines if not l.startswith("S1:")]
    assert order == ["S0:160", "S0:20", "D13:1", "D13:0", "HELLO", "BYE"], order
    tilt = [int(l.split(":")[1]) for l in lines if l.startswith("S1:")]
    assert min(tilt) < 50 and max(tilt) >= 85            # 左に傾けると 30 度側へ、戻ると真ん中へ
    assert len(tilt) < 200                               # 値が変わらないときは送らない


def test_value_trigger_vars_and_reload(tmp_path):
    cfg = {"vars": {"n": 0}, "rules": [
        {"when": {"value": "focus", "above": 0.75, "for": 0.5}, "do": [{"add": "n", "value": 1}, {"servo": "arduino", "channel": 2, "angle": 170}]}]}

    async def script(src, rules, out):
        src.inject("focus_up", True); await asyncio.sleep(7); src.inject("focus_up", False)
        assert rules.get("n") == 1
        cfg["rules"][0]["do"] = [{"send": "arduino", "line": "RELOADED"}]
        (tmp_path / "robot.json").write_text(json.dumps(cfg), encoding="utf-8")
        await asyncio.sleep(1.5)
        rules.dispatch("x")
        src.inject("relax_up", True); await asyncio.sleep(6); src.inject("relax_up", False)
        src.inject("focus_up", True); await asyncio.sleep(7); src.inject("focus_up", False)
    sent, rules = run_rules(cfg, script, tmp_path, file=True)
    lines = [x[1] for x in sent if x[1] != "H"]
    assert lines[0] == "S2:170" and "RELOADED" in lines


def test_serial_output_format():
    buf = []

    class W:
        def write(self, b):
            buf.append(b)
    o = SerialOutput("COM9", writer=W())
    o.open(); o.servo(1, 90.4); o.digital(13, True); o.send_line("X")
    assert buf == [b"S1:90\n", b"D13:1\n", b"X\n"]


def test_watchdog_heartbeat_and_speed_limit():
    cfg = {"safety": {"watchdog": 0.6, "heartbeat": 0.5, "max_speed": 140}, "rules": [
        {"when": {"cue": "fist_left"}, "do": [{"servo": "arduino", "channel": 0, "angle": 160}]},
        {"when": {"cue": "fist_right"}, "do": [{"digital": "arduino", "pin": 13, "on": True}]}]}
    marks = {}

    async def script(src, rules, out):
        rules.servo("arduino", 0, 20)
        await asyncio.sleep(0.3)
        out.sent.clear()
        t0 = asyncio.get_event_loop().time()
        src.inject("fist_left", True); await asyncio.sleep(1.6); src.inject("fist_left", False)
        marks["move"] = list(out.sent)
        # 信号を止める
        real = src.read
        src.read = lambda: None
        await asyncio.sleep(1.2)
        marks["paused"] = rules.paused
        n = len(out.sent)
        src.inject("fist_right")
        await asyncio.sleep(0.8)
        marks["while_paused"] = out.sent[n:]
        src.read = real
        await asyncio.sleep(1.5)
        marks["resumed"] = rules.paused
        src.inject("fist_right"); await asyncio.sleep(0.8)
        marks["after"] = list(out.sent)
    run_rules(cfg, script)
    moves = [int(x[1][3:]) for x in marks["move"] if x[1].startswith("S0:")]
    assert moves[0] < 60 and moves[-1] == 160 and len(moves) >= 8          # 一気に跳ばず、少しずつ 160 度へ
    assert all(b - a <= 140 / 30 * 2 + 1 for a, b in zip(moves, moves[1:]))
    assert sum(1 for x in marks["move"] if x[1] == "H") >= 2                  # 生きてるよ
    assert marks["paused"] and ("line", "STOP") in marks["after"]             # 途切れたら STOP
    assert all(x[1] in ("STOP",) for x in marks["while_paused"]) and not any(x[1] == "H" for x in marks["while_paused"])
    assert marks["resumed"] == "" and ("line", "D13:1") in marks["after"]     # 戻ったら再開
