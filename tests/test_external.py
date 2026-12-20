# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""外から届く合図(OSC / WebSocket)、正確性、WebSocket の接続元の制限、機材の追加。"""
import asyncio
import json
import os
import pathlib
import socket
import sys
import time

import pytest

import brainpuppet as bp
from brainpuppet._net import osc_message, osc_parse
from brainpuppet.remote import CueSender

ROOT = pathlib.Path(__file__).resolve().parents[1]


def free_udp():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run(script, seconds=20, **hub_kw):
    hub = bp.Hub(bp.open_source("dummy"), port=0, open_browser=False, verbose=False, custom_file=None, **hub_kw)
    events, sent = [], []
    hub.on("*", lambda ev: events.append(ev))
    orig = hub.broadcast

    async def capture(msg):
        sent.append(msg)
        await orig(msg)
    hub.broadcast = capture

    async def main():
        t = asyncio.ensure_future(hub.run_async(duration=seconds))
        await asyncio.sleep(0.4)
        await script(hub)
        hub.stop()
        await t
    asyncio.run(main())
    return hub, events, sent


def test_osc_roundtrip():
    msg = osc_message("/bp/cue", "ジャンプ", 0.5, 3, True)
    addr, args = osc_parse(msg)
    assert addr == "/bp/cue" and args[0] == "ジャンプ" and abs(args[1] - 0.5) < 1e-6 and args[2:] == [3, True]
    assert osc_parse(b"garbage") is None and osc_parse(b"/x\0\0,q\0\0") is None


def test_external_cue_and_value_via_websocket_message():
    async def script(hub):
        await hub.handle({"cmd": "cue", "name": "jump", "confidence": 1.7, "source": "my-bci", "data": {"t": 1, "x": 2}})
        await hub.handle({"cmd": "cue", "name": "blink"})                  # 内蔵の名前は送れない
        await hub.handle({"cmd": "cue", "name": "a b"})                    # 空白は使えない
        await hub.handle({"cmd": "cue", "name": "x" * 65})
        await hub.handle({"cmd": "cue", "name": "wave", "confidence": "high"})   # 数でない正確性
        await hub.handle({"cmd": "value", "name": "arousal", "value": "0.7"})
        await hub.handle({"cmd": "value", "name": "focus", "value": 0.99})  # 内蔵の値は上書きしない
        await hub.handle({"cmd": "value", "name": "bad", "value": float("nan")})
        await asyncio.sleep(0.2)
    hub, events, sent = run(script)
    ext = [e for e in events if e["source"] != "detector"]
    assert [(e["name"], e["source"], e.get("confidence")) for e in ext] == [("jump", "my-bci", 1.0)]
    assert ext[0]["x"] == 2 and isinstance(ext[0]["t"], float)            # 時刻は上書きされない
    assert hub.values["arousal"] == 0.7 and "bad" not in hub.values and hub.values["focus"] != 0.99
    assert hub.cues.describe()["jump"]["external"]                          # 画面の選択肢に出る
    assert any(m.get("type") == "cues" and "jump" in m["cues"] for m in sent)


def test_osc_input_and_cue_sender():
    port = free_udp()

    async def script(hub):
        s = CueSender(port=port)
        s.cue("jump", confidence=0.25)
        s.cue("dance")
        s.value("arousal", 0.4)
        s.close()
        await asyncio.sleep(0.4)
    hub, events, _ = run(script, osc_in=port)
    got = [(e["name"], e.get("confidence"), e["source"]) for e in events if e["source"] == "osc"]
    assert got == [("jump", 0.25, "osc"), ("dance", None, "osc")]
    assert abs(hub.values["arousal"] - 0.4) < 1e-6


def test_min_confidence_in_python_rules():
    async def script(hub):
        rules = bp.Rules(hub, {"outputs": {}, "rules": [
            {"name": "確かなジャンプ", "when": {"cue": "jump", "min_confidence": 0.7}, "do": []},
            {"name": "2 回", "when": {"cue": "jump", "count": 2, "within": 2, "min_confidence": 0.5}, "do": []}]})
        fired = []
        orig = rules._fire
        rules._fire = lambda r, ctx: (fired.append(r["name"]), orig(r, ctx))
        for c in (0.9, 0.3, 0.6, None):
            await hub.external_cue("jump", c)
        hub._fired = fired
    hub, _, _ = run(script)
    # 0.9 → 両方(2 回の方は 1 回目)、0.3 → どちらも無視、0.6 → 2 回の方が成立、None(=1.0)→ 確かな方
    assert hub._fired == ["確かなジャンプ", "2 回", "確かなジャンプ"]


def _ws_handshake(port, origin):
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    req = ("GET /ws HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
           "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n"
           + (f"Origin: {origin}\r\n" if origin else "") + "\r\n")
    s.sendall(req.encode())
    line = s.recv(200).split(b"\r\n")[0].decode()
    s.close()
    return line


def _readonly_check(port):
    """TurboWarp から cue を送っても、合図にならないこと。"""
    import os as _os
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    s.sendall(("GET /ws HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n"
               "Origin: https://turbowarp.org\r\n\r\n").encode())
    s.recv(200)
    body = json.dumps({"cmd": "cue", "name": "hacked"}).encode()
    mask = _os.urandom(4)
    s.sendall(bytes([0x81, 0x80 | len(body)]) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(body)))
    time.sleep(0.5)
    s.close()
    return True


def test_websocket_rejects_other_sites():
    res = {}

    async def script(hub):
        port = hub.server.port
        loop = asyncio.get_running_loop()
        for o in ("https://evil.example.com", "http://localhost:8765", "http://127.0.0.1:9999", None, "null",
                  "https://turbowarp.org", "http://turbowarp.org", "https://turbowarp.org.evil.example"):
            res[o] = await loop.run_in_executor(None, _ws_handshake, port, o)
        # TurboWarp からは「見るだけ」: 合図は届くが、送った命令は無視される
        hub._ro = await loop.run_in_executor(None, _readonly_check, port)
    hub, events, _ = run(script)
    assert not any(e["name"] == "hacked" for e in events)
    assert "403" in res["https://evil.example.com"] and "403" in res["null"]
    assert all("101" in res[o] for o in ("http://localhost:8765", "http://127.0.0.1:9999", None, "https://turbowarp.org"))
    assert "403" in res["http://turbowarp.org"] and "403" in res["https://turbowarp.org.evil.example"]
    assert hub._ro is True


def test_py_source_from_example_and_register(monkeypatch):
    monkeypatch.chdir(ROOT / "examples")
    src = bp.open_source("py:my_device:MyDevice:COM9")
    assert src.arg == "COM9" and src.emg_names == ["EMG_L", "EMG_R"]
    with pytest.raises(ValueError):
        bp.open_source("py:my_device")
    with pytest.raises(ValueError):
        bp.open_source("py:my_device:Nope")

    bp.register_source("mydev", lambda arg, **kw: sys.modules["my_device"].MyDevice(arg))
    src2 = bp.open_source("mydev:X1")
    assert src2.arg == "X1"

    hub = bp.Hub(src, port=0, open_browser=False, verbose=False, custom_file=None)
    events = []
    hub.on("*", lambda ev: events.append(ev["name"]))
    hub.run(duration=6.5)
    assert events.count("fist_left") >= 2 and "fist_right" not in events, events
    assert not hub.cues.describe()["blink"]["available"]             # 脳波のない機材なので


def _http_with_host(port, host):
    s = socket.create_connection(("127.0.0.1", port), timeout=3)
    s.sendall(f"GET /launcher.html HTTP/1.1\r\nHost: {host}\r\n\r\n".encode())
    data = s.recv(200).decode(errors="replace")
    s.close()
    return data.split("\r\n", 1)[0]


def test_rejects_dns_rebinding_hosts():
    """127.0.0.1 で待っているときは、Host が localhost 以外のアクセスを断る(DNS リバインディング対策)"""
    res = {}

    async def script(hub):
        port = hub.server.port
        loop = asyncio.get_running_loop()
        for h in ("evil.example.com", f"evil.example.com:{port}", f"localhost:{port}", f"127.0.0.1:{port}", f"[::1]:{port}"):
            res[h] = await loop.run_in_executor(None, _http_with_host, port, h)
    hub, _, _ = run(script)
    port = hub.server.port
    assert "403" in res["evil.example.com"] and "403" in res[f"evil.example.com:{port}"]
    assert all("200" in res[h] for h in (f"localhost:{port}", f"127.0.0.1:{port}", f"[::1]:{port}"))
