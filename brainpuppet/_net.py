# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""依存ライブラリなしの小さな HTTP + WebSocket サーバーと OSC 送信。"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import mimetypes
import os
import socket
import struct
from urllib.parse import unquote, urlparse

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("model/gltf-binary", ".vrm")
mimetypes.add_type("text/javascript", ".js")


# 合図を「見るだけ」なら、よそのサイトからもつながってよいところ(送ってきた命令は無視する)。
# TurboWarp(Scratch の改良版エディタ)の拡張機能から、合図を受け取れるようにするため。
READONLY_ORIGINS = {"turbowarp.org", "www.turbowarp.org", "studio.penguinmod.com", "penguinmod.com"}


def _frame(payload: bytes, opcode: int = 0x1) -> bytes:
    n = len(payload)
    head = bytes([0x80 | opcode])
    if n < 126:
        head += bytes([n])
    elif n < 65536:
        head += bytes([126]) + struct.pack(">H", n)
    else:
        head += bytes([127]) + struct.pack(">Q", n)
    return head + payload


class WebServer:
    """静的ファイル配信と WebSocket(/ws)を 1 つのポートで行う。

    routes: {"/パス": "ローカルファイル"} で個別のファイルを公開できます。
    on_message: ブラウザから届いたテキストを受け取る関数(任意)。
    """

    def __init__(self, static_dir: str, host: str = "127.0.0.1", port: int = 8765,
                 routes: dict | None = None, on_message=None):
        self.static_dir = os.path.abspath(static_dir)
        self.host, self.port = host, port
        self.routes = dict(routes or {})
        self.on_message = on_message
        self.clients: set[asyncio.StreamWriter] = set()
        self._server = None

    async def start(self):
        self._server = await asyncio.start_server(self._handle, self.host, self.port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self):
        for w in list(self.clients):
            w.close()
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    async def broadcast(self, text: str):
        data = _frame(text.encode())
        for w in list(self.clients):
            try:
                w.write(data)
                await asyncio.wait_for(w.drain(), 1.0)
            except Exception:
                self.clients.discard(w)
                w.close()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
        except Exception:
            writer.close()
            return
        lines = head.decode("latin-1").split("\r\n")
        try:
            method, target, _ = lines[0].split(" ", 2)
        except ValueError:
            writer.close()
            return
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()
        path = unquote(urlparse(target).path)
        if not self._host_ok(headers.get("host", "")):
            # この PC の中(127.0.0.1)だけで待っているのに、よその名前(Host)で来た
            # → DNS リバインディング(よそのサイトが名前のすり替えで中をのぞく手口)を断る
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            try:
                await writer.drain()
            finally:
                writer.close()
            return
        if headers.get("upgrade", "").lower() == "websocket":
            await self._websocket(reader, writer, headers)
        else:
            await self._file(writer, method, path)

    LOOPBACK = ("127.0.0.1", "localhost", "::1")

    def _host_ok(self, host_header: str) -> bool:
        if self.host not in self.LOOPBACK:
            return True                    # LAN などに公開しているときは、名前で絞らない
        if not host_header:
            return True                    # Host なし(ブラウザ以外の古いプログラム)
        name = urlparse("//" + host_header).hostname or ""
        return name in ("localhost", "127.0.0.1", "::1") or name.endswith(".localhost")

    async def _file(self, writer, method, path):
        if path in self.routes:
            fp = self.routes[path]
        else:
            rel = "index.html" if path in ("", "/") else path.lstrip("/")
            fp = os.path.abspath(os.path.join(self.static_dir, rel))
            if not fp.startswith(self.static_dir + os.sep):
                fp = None
        if not fp or not os.path.isfile(fp):
            body = b"404 Not Found"
            writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: %d\r\n"
                         b"Connection: close\r\n\r\n" % len(body) + body)
        else:
            with open(fp, "rb") as f:
                body = f.read()
            ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
            writer.write((f"HTTP/1.1 200 OK\r\nContent-Type: {ctype}\r\n"
                          f"Content-Length: {len(body)}\r\nCache-Control: no-cache\r\n"
                          f"Connection: close\r\n\r\n").encode())
            if method != "HEAD":
                writer.write(body)
        try:
            await writer.drain()
        finally:
            writer.close()

    async def _websocket(self, reader, writer, headers):
        # ブラウザで開いた「よそのサイト」からはつながせない(勝手にロボットを動かされないように)。
        # Origin なし(ブラウザ以外のプログラム)と、この PC で開いたページ(localhost)はつながる。
        origin = headers.get("origin", "")
        host = urlparse(origin).hostname if origin else None
        readonly = bool(origin) and urlparse(origin).scheme == "https" and host in READONLY_ORIGINS
        if origin and host not in ("localhost", "127.0.0.1", "::1") and not readonly:
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await writer.drain()
            writer.close()
            return
        key = headers.get("sec-websocket-key", "")
        accept = base64.b64encode(hashlib.sha1((key + _GUID).encode()).digest()).decode()
        writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                      f"Connection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n").encode())
        await writer.drain()
        self.clients.add(writer)
        try:
            while True:
                b1, b2 = await reader.readexactly(2)
                opcode, masked, n = b1 & 0x0F, b2 & 0x80, b2 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", await reader.readexactly(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", await reader.readexactly(8))[0]
                mask = await reader.readexactly(4) if masked else b"\0\0\0\0"
                data = bytearray(await reader.readexactly(n))
                for i in range(n):
                    data[i] ^= mask[i % 4]
                if opcode == 0x8:
                    writer.write(_frame(b"", 0x8))
                    break
                if opcode == 0x9:
                    writer.write(_frame(bytes(data), 0xA))
                elif opcode == 0x1 and self.on_message and not readonly:
                    try:
                        self.on_message(data.decode("utf-8", "replace"))
                    except Exception as e:  # pragma: no cover
                        print(f"[viewer message error] {e}")
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self.clients.discard(writer)
            writer.close()


# ---------------- OSC ----------------
def _osc_str(s: str) -> bytes:
    b = s.encode() + b"\0"
    return b + b"\0" * ((-len(b)) % 4)


def osc_message(address: str, *args) -> bytes:
    """OSC メッセージを作る。対応型: float, int, bool, str"""
    tags, payload = ",", b""
    for a in args:
        if isinstance(a, bool):
            tags += "T" if a else "F"
        elif isinstance(a, int):
            tags += "i"
            payload += struct.pack(">i", a)
        elif isinstance(a, float):
            tags += "f"
            payload += struct.pack(">f", a)
        elif isinstance(a, str):
            tags += "s"
            payload += _osc_str(a)
        else:
            raise TypeError(f"OSC で送れない型です: {type(a)}")
    return _osc_str(address) + _osc_str(tags) + payload


class OSCClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 9000):
        self.addr = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(self, address: str, *args):
        self.sock.sendto(osc_message(address, *args), self.addr)

    def close(self):
        self.sock.close()


def _osc_read_str(data: bytes, i: int):
    end = data.index(b"\0", i)
    return data[i:end].decode("utf-8", "replace"), end + 1 + ((-(end + 1 - i)) % 4)


def osc_parse(data: bytes):
    """OSC メッセージを読む。(アドレス, [引数...])。対応型: f i s T F。読めなければ None。"""
    try:
        addr, i = _osc_read_str(data, 0)
        if not addr.startswith("/"):
            return None
        if i >= len(data):
            return addr, []
        tags, i = _osc_read_str(data, i)
        args = []
        for t in tags[1:]:
            if t == "f":
                args.append(struct.unpack(">f", data[i:i + 4])[0]); i += 4
            elif t == "i":
                args.append(struct.unpack(">i", data[i:i + 4])[0]); i += 4
            elif t == "s":
                v, i = _osc_read_str(data, i); args.append(v)
            elif t in "TF":
                args.append(t == "T")
            else:
                return None
        return addr, args
    except (ValueError, struct.error, IndexError):
        return None


class OSCServer(asyncio.DatagramProtocol):
    """OSC を受け取る(外のアプリや BCI からの合図)。handler(address, args) が呼ばれる。"""

    def __init__(self, handler):
        self.handler = handler

    def datagram_received(self, data, addr):
        m = osc_parse(data)
        if m:
            self.handler(*m)
