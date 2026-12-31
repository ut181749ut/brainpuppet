# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""VTube Studio(Live2D の VTuber 用ソフト)を、合図や値で動かす。docs/vtubestudio.md

VTube Studio の「API を使えるようにする」をオンにしておくと(ポート 8001)、
brainpuppet がプラグインとしてつながります。初めてつなぐときだけ、
VTube Studio の画面に「brainpuppet を許可しますか？」が出るので「許可」を押してください。

    out = VTubeStudioOutput()                 # ws://127.0.0.1:8001
    out.open()
    out.vts_param("BP_FistLeft", 0.8)         # パラメーター(なければ自動で作る。0〜1)
    out.vts_hotkey("Angry")                   # VTube Studio に登録したホットキー(名前か ID)
    out.vts_expression("angry.exp3.json", True)

パラメーターの値は、VTube Studio 側で 1 秒届かないと元(トラッキング)に戻るので、
裏で 0.2 秒ごとに送り直しています。止まれ(STOP)が来たら送るのをやめて、元に戻します。
必要なのは標準ライブラリだけです(WebSocket は自前の小さな実装)。
"""
from __future__ import annotations

import base64
import json
import os
import socket
import struct
import threading
import time
import uuid

from .hardware import HardwareOutput

API = "VTubeStudioPublicAPI"
PLUGIN = "brainpuppet"
DEVELOPER = "brainpuppet"

# VTube Studio に最初からあるパラメーター(作らずにそのまま送れる)。ここにない名前は自作パラメーターとして作る
DEFAULT_PARAMS = {
    "FacePositionX", "FacePositionY", "FacePositionZ", "FaceAngleX", "FaceAngleY", "FaceAngleZ",
    "MouthSmile", "MouthOpen", "Brows", "TongueOut", "EyeOpenLeft", "EyeOpenRight",
    "EyeLeftX", "EyeLeftY", "EyeRightX", "EyeRightY", "CheekPuff", "FaceAngry",
    "BrowLeftY", "BrowRightY", "MouthX", "MousePositionX", "MousePositionY",
    "VoiceVolume", "VoiceFrequency", "VoiceVolumePlusMouthOpen", "VoiceFrequencyPlusMouthSmile",
    "HandLeftFound", "HandRightFound", "BothHandsFound", "HandDistance",
}


class _WS:
    """とても小さい WebSocket クライアント(テキストだけ。ブロッキング)。"""

    def __init__(self, host, port, timeout=3.0):
        self.s = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (f"GET / HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
        self.s.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.s.recv(1024)
            if not chunk:
                raise ConnectionError("VTube Studio が応答しません")
            head += chunk
        status = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status + b" ":
            raise ConnectionError(f"WebSocket に切り替えられませんでした: {status.decode(errors='replace')}")
        self.buf = head.split(b"\r\n\r\n", 1)[1]
        self.s.settimeout(None)
        self.lock = threading.Lock()

    def send(self, text: str):
        data = text.encode("utf-8")
        n = len(data)
        hdr = bytes([0x81])
        if n < 126:
            hdr += bytes([0x80 | n])
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        with self.lock:
            self.s.sendall(hdr + mask + body)

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise ConnectionError("VTube Studio との接続が切れました")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self) -> str | None:
        """テキストを 1 つ受け取る。閉じられたら None。"""
        msg = b""
        while True:
            b0, b1 = self._read(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b1 & 0x80 else None
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 0x8:
                return None
            if op == 0x9:                       # ping → pong
                with self.lock:
                    self.s.sendall(bytes([0x8A, 0x80 | len(data)]) + b"\0\0\0\0" + data)
                continue
            if op in (0x1, 0x0, 0x2):
                msg += data
                if b0 & 0x80:
                    return msg.decode("utf-8", errors="replace")

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass


class VTubeStudioOutput(HardwareOutput):
    """Sends parameters and hotkeys to VTube Studio through its public API (WebSocket, default port 8001).
    Turn on "Start API" in VTube Studio; the first time, press Allow there. Connects in the background and
    retries, so open() does not block. Parameters that do not exist yet are created automatically.

        vts = VTubeStudioOutput(); vts.open()
        vts.vts_param("BP_FistLeft", 0.8); vts.vts_hotkey("Angry")

    VTube Studio にパラメーターとホットキーを送る。
    """

    name = "vtubestudio"

    def __init__(self, host: str = "127.0.0.1", port: int = 8001, token_file: str | None = None,
                 resend: float = 0.2, retry: float = 3.0):
        self.host, self.port = host, port
        home = os.environ.get("BRAINPUPPET_HOME") or os.path.join(os.path.expanduser("~"), ".brainpuppet")
        self.token_file = token_file or os.path.join(home, "vtubestudio_token.txt")
        self.resend, self.retry = resend, retry
        self.status = "off"          # off / connecting / waiting_allow / ready / error
        self.error = ""
        self.values: dict[str, float] = {}
        self.created: set[str] = set()
        self._ws: _WS | None = None
        self._pending: dict[str, dict] = {}
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    # ---------- 開く・閉じる ----------
    def open(self):
        self._stop.clear()
        t = threading.Thread(target=self._loop, name="brainpuppet-vts", daemon=True)
        t.start()
        self._threads = [t]

    def close(self):
        self.stop()
        self._stop.set()
        if self._ws:
            self._ws.close()
        for t in self._threads:
            t.join(2)

    # ---------- 合図から呼ばれる ----------
    def vts_param(self, name: str, value):
        self.values[str(name)] = float(value)

    def vts_hotkey(self, name: str):
        self._fire("HotkeyTriggerRequest", {"hotkeyID": str(name)})

    def vts_expression(self, file: str, active: bool = True):
        self._fire("ExpressionActivationRequest", {"expressionFile": str(file), "active": bool(active)})

    def send_line(self, text: str):
        if text.strip().upper() == "STOP":
            self.stop()

    def send_osc(self, address, *values):
        pass

    def servo(self, channel, angle):
        pass

    def digital(self, pin, on):
        pass

    def heartbeat(self):
        pass

    def stop(self):
        self.values.clear()           # 送るのをやめれば、1 秒で VTube Studio 側のトラッキングに戻る

    # ---------- 中身 ----------
    def _fire(self, kind, data):
        if self.status != "ready":
            return
        threading.Thread(target=self._safe_req, args=(kind, data), daemon=True).start()

    def _safe_req(self, kind, data):
        try:
            self._req(kind, data, timeout=3)
        except Exception as e:
            self.error = str(e)

    def _req(self, kind, data=None, timeout=5.0) -> dict:
        rid = uuid.uuid4().hex[:16]
        msg = {"apiName": API, "apiVersion": "1.0", "requestID": rid, "messageType": kind, "data": data or {}}
        with self._cv:
            self._pending[rid] = None
        self._ws.send(json.dumps(msg))
        end = time.monotonic() + timeout
        with self._cv:
            while self._pending.get(rid) is None:
                left = end - time.monotonic()
                if left <= 0 or self._stop.is_set() or self._ws is None:
                    self._pending.pop(rid, None)
                    raise TimeoutError(f"VTube Studio から返事がありません({kind})")
                self._cv.wait(min(left, 0.2))
            res = self._pending.pop(rid)
        if res.get("messageType") == "APIError":
            raise RuntimeError(res.get("data", {}).get("message", "VTube Studio のエラー"))
        return res.get("data", {})

    def _reader(self, ws):
        try:
            while not self._stop.is_set():
                text = ws.recv()
                if text is None:
                    break
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                rid = msg.get("requestID")
                with self._cv:
                    if rid in self._pending:
                        self._pending[rid] = msg
                        self._cv.notify_all()
        except (OSError, ConnectionError):
            pass
        finally:
            with self._cv:
                self._cv.notify_all()

    def _load_token(self):
        try:
            return open(self.token_file, encoding="utf-8").read().strip() or None
        except OSError:
            return None

    def _save_token(self, token):
        try:
            os.makedirs(os.path.dirname(self.token_file), exist_ok=True)
            with open(self.token_file, "w", encoding="utf-8") as f:
                f.write(token)
        except OSError:
            pass

    def _auth(self):
        token = self._load_token()
        for _ in range(2):
            if not token:
                self.status = "waiting_allow"         # VTube Studio の画面で「許可」を押してもらう
                d = self._req("AuthenticationTokenRequest",
                              {"pluginName": PLUGIN, "pluginDeveloper": DEVELOPER}, timeout=120)
                token = d.get("authenticationToken")
                if not token:
                    raise PermissionError("VTube Studio で許可されませんでした")
                self._save_token(token)
            d = self._req("AuthenticationRequest",
                          {"pluginName": PLUGIN, "pluginDeveloper": DEVELOPER, "authenticationToken": token})
            if d.get("authenticated"):
                return
            token = None                              # 古い鍵(VTube Studio 側で取り消された)→ もう一度お願いする
        raise PermissionError("VTube Studio で許可されませんでした")

    def _ensure_param(self, name):
        if name in self.created or name in DEFAULT_PARAMS:
            return
        self._req("ParameterCreationRequest", {
            "parameterName": name, "explanation": "brainpuppet(脳波と筋電)から送る値",
            "min": 0, "max": 1, "defaultValue": 0})
        self.created.add(name)

    def _loop(self):
        while not self._stop.is_set():
            self.status, self.error = "connecting", ""
            try:
                self._ws = _WS(self.host, self.port)
                r = threading.Thread(target=self._reader, args=(self._ws,), daemon=True)
                r.start()
                self._auth()
                self.status = "ready"
                while not self._stop.is_set() and r.is_alive():
                    vals = dict(self.values)
                    if vals:
                        for n in vals:
                            self._ensure_param(n)
                        self._req("InjectParameterDataRequest", {
                            "faceFound": False, "mode": "set",
                            "parameterValues": [{"id": n, "value": v} for n, v in vals.items()]}, timeout=2)
                    self._stop.wait(self.resend)
                if not r.is_alive() and not self._stop.is_set():
                    raise ConnectionError("VTube Studio との接続が切れました")
            except Exception as e:
                self.status, self.error = "error", (
                    f"VTube Studio につながりません({self.host}:{self.port})。VTube Studio を起動して、"
                    f"設定の「VTube Studio API を起動」をオンにしてください" if isinstance(e, (ConnectionRefusedError, socket.timeout))
                    else str(e))
            finally:
                if self._ws:
                    self._ws.close()
                    self._ws = None
                self.created.clear()
            self._stop.wait(self.retry)
        self.status = "off"
