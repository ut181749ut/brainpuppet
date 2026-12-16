# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""VTube Studio 連携: ニセの VTube Studio(WebSocket サーバー)を立てて、
許可 → 認証 → パラメーター作成 → 値の送り直し → ホットキー → 止まれ、までを確かめる。"""
import base64
import hashlib
import json
import socket
import struct
import threading
import time

from brainpuppet.vtubestudio import VTubeStudioOutput
from brainpuppet.hardware import make_output


class FakeVTS:
    def __init__(self, allow=True):
        self.allow = allow
        self.srv = socket.socket()
        self.srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen(4)
        self.port = self.srv.getsockname()[1]
        self.got = []                 # (messageType, data)
        self.tokens = set()
        self.params = set()
        self.closed = False
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self.closed:
            try:
                c, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(c,), daemon=True).start()

    def _read(self, c, n):
        b = b""
        while len(b) < n:
            x = c.recv(n - len(b))
            if not x:
                raise ConnectionError
            b += x
        return b

    def _serve(self, c):
        head = b""
        while b"\r\n\r\n" not in head:
            head += c.recv(1024)
        key = [l.split(b":", 1)[1].strip() for l in head.split(b"\r\n") if l.lower().startswith(b"sec-websocket-key")][0]
        acc = base64.b64encode(hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest())
        c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: " + acc + b"\r\n\r\n")
        try:
            while True:
                b0, b1 = self._read(c, 2)
                n = b1 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", self._read(c, 2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", self._read(c, 8))[0]
                mask = self._read(c, 4)
                data = bytes(x ^ mask[i % 4] for i, x in enumerate(self._read(c, n)))
                msg = json.loads(data)
                self.got.append((msg["messageType"], msg["data"]))
                out = self._answer(msg)
                if out is not None:
                    body = json.dumps({"apiName": "VTubeStudioPublicAPI", "apiVersion": "1.0",
                                       "requestID": msg["requestID"], **out}).encode()
                    hdr = bytes([0x81]) + (bytes([len(body)]) if len(body) < 126 else bytes([126]) + struct.pack(">H", len(body)))
                    c.sendall(hdr + body)
        except (ConnectionError, OSError):
            pass

    def _answer(self, msg):
        t, d = msg["messageType"], msg["data"]
        if t == "AuthenticationTokenRequest":
            if not self.allow:
                return {"messageType": "APIError", "data": {"errorID": 50, "message": "User has denied API access"}}
            tok = "tok123"
            self.tokens.add(tok)
            return {"messageType": "AuthenticationTokenResponse", "data": {"authenticationToken": tok}}
        if t == "AuthenticationRequest":
            return {"messageType": "AuthenticationResponse", "data": {"authenticated": d.get("authenticationToken") in self.tokens}}
        if t == "ParameterCreationRequest":
            self.params.add(d["parameterName"])
            return {"messageType": "ParameterCreationResponse", "data": {"parameterName": d["parameterName"]}}
        if t == "InjectParameterDataRequest":
            for p in d["parameterValues"]:
                if p["id"] not in self.params and p["id"] != "MouthSmile":
                    return {"messageType": "APIError", "data": {"errorID": 453, "message": "param not found"}}
            return {"messageType": "InjectParameterDataResponse", "data": {}}
        if t == "HotkeyTriggerRequest":
            return {"messageType": "HotkeyTriggerResponse", "data": {"hotkeyID": d["hotkeyID"]}}
        if t == "ExpressionActivationRequest":
            return {"messageType": "ExpressionActivationResponse", "data": {}}
        return {"messageType": "APIError", "data": {"message": "unknown"}}

    def close(self):
        self.closed = True
        self.srv.close()


def wait(cond, sec=5.0):
    end = time.time() + sec
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_vts_auth_params_hotkey_and_stop(tmp_path):
    vts = FakeVTS()
    out = VTubeStudioOutput("127.0.0.1", vts.port, token_file=str(tmp_path / "tok.txt"), resend=0.1, retry=0.2)
    try:
        out.open()
        assert wait(lambda: out.status == "ready"), (out.status, out.error)
        assert (tmp_path / "tok.txt").read_text() == "tok123"          # 許可の鍵を保存した
        out.vts_param("BP_FistLeft", 0.8)
        out.vts_param("MouthSmile", 1.0)                                # 最初からあるパラメーターは作らない
        assert wait(lambda: sum(1 for t, _ in vts.got if t == "InjectParameterDataRequest") >= 3)
        assert "BP_FistLeft" in vts.params and "MouthSmile" not in vts.params
        inj = [d for t, d in vts.got if t == "InjectParameterDataRequest"][-1]
        assert {p["id"]: p["value"] for p in inj["parameterValues"]} == {"BP_FistLeft": 0.8, "MouthSmile": 1.0}
        out.vts_hotkey("Angry")
        out.vts_expression("angry.exp3.json", True)
        assert wait(lambda: any(t == "HotkeyTriggerRequest" and d["hotkeyID"] == "Angry" for t, d in vts.got))
        assert wait(lambda: any(t == "ExpressionActivationRequest" for t, d in vts.got))
        out.send_line("STOP")                                           # 止まれ → 送るのをやめる
        time.sleep(0.3)
        n = sum(1 for t, _ in vts.got if t == "InjectParameterDataRequest")
        time.sleep(0.4)
        assert sum(1 for t, _ in vts.got if t == "InjectParameterDataRequest") == n
    finally:
        out.close()
        vts.close()

    # 2 回目は保存した鍵で、許可を聞かずにつながる
    vts2 = FakeVTS()
    vts2.tokens.add("tok123")
    out2 = VTubeStudioOutput("127.0.0.1", vts2.port, token_file=str(tmp_path / "tok.txt"), resend=0.1, retry=0.2)
    try:
        out2.open()
        assert wait(lambda: out2.status == "ready"), (out2.status, out2.error)
        assert not any(t == "AuthenticationTokenRequest" for t, _ in vts2.got)
    finally:
        out2.close()
        vts2.close()


def test_vts_denied_and_not_running(tmp_path):
    vts = FakeVTS(allow=False)
    out = VTubeStudioOutput("127.0.0.1", vts.port, token_file=str(tmp_path / "t.txt"), retry=0.2)
    try:
        out.open()
        assert wait(lambda: out.status == "error" and "denied" in out.error), (out.status, out.error)
    finally:
        out.close()
        vts.close()
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    free = s.getsockname()[1]
    s.close()
    out = VTubeStudioOutput("127.0.0.1", free, token_file=str(tmp_path / "t.txt"), retry=0.2)
    try:
        out.open()
        assert wait(lambda: out.status == "error" and "VTube Studio を起動" in out.error), (out.status, out.error)
    finally:
        out.close()


def test_rules_drive_vts(tmp_path, monkeypatch):
    """設定ファイルの "vts" の反応と map が、出力に届く。"""
    monkeypatch.setenv("BRAINPUPPET_HOME", str(tmp_path))
    o = make_output({"type": "vtubestudio", "port": 1})
    assert isinstance(o, VTubeStudioOutput) and o.port == 1
    import asyncio
    import brainpuppet as bp
    from brainpuppet.sources import DummySource

    class Rec(VTubeStudioOutput):
        def __init__(self):
            super().__init__(port=1)
            self.hot = []

        def open(self):
            pass

        def vts_hotkey(self, name):
            self.hot.append(name)

        def vts_param(self, name, value):
            super().vts_param(name, value)
            self.seen = getattr(self, "seen", []) + [(name, value)]

    rec = Rec()
    cfg = {"rules": [{"when": {"cue": "fist_left"}, "do": [{"vts": "vts", "hotkey": "Punch"}]},
                     {"map": {"value": "focus", "to": "vts:vts:param:BP_Focus"}}]}
    src = DummySource()
    hub = bp.Hub(src, open_browser=False, verbose=False, port=0)
    rules = bp.Rules(hub, cfg, outputs={"vts": rec})

    async def main():
        t = asyncio.ensure_future(hub.run_async(8))
        await asyncio.sleep(3.5)
        src.inject("fist_left", True); await asyncio.sleep(0.6); src.inject("fist_left", False)
        await asyncio.sleep(1.0)
        hub.stop() if hasattr(hub, "stop") else None
        t.cancel()
        try:
            await t
        except (asyncio.CancelledError, Exception):
            pass

    asyncio.run(main())
    assert rec.hot == ["Punch"], rec.hot
    seen = [v for n, v in getattr(rec, "seen", []) if n == "BP_Focus"]
    assert seen and all(0.0 <= v <= 1.0 for v in seen), seen
    assert rec.values == {}                  # 終わるときの止まれで、送るのをやめている
