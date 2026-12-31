# Copyright 2026 ut181749ut. SPDX-License-Identifier: Apache-2.0
"""Read cues from ANOTHER program over WebSocket (the same stream Unity, Scratch and web pages use).

    pip install websockets
    brainpuppet                              # start brainpuppet first (the launcher, or any bp.App script)
    python examples/websocket_client.py

Messages are JSON. Cues: {"type": "event", "name": "fist_left", ...}.
Values, about 30 per second: {"type": "state", "values": {"focus": 0.5, "fist_left": 0.0, ...}}.
Any language with a WebSocket client can do the same.

別のプログラムから WebSocket で合図を受け取る見本(先に brainpuppet を起動しておきます)。
"""
import asyncio
import json
import sys

import websockets

URL = sys.argv[1] if len(sys.argv) > 1 else "ws://127.0.0.1:8765/ws"


async def main():
    async with websockets.connect(URL) as ws:
        print("connected to", URL)
        n = 0
        async for text in ws:
            msg = json.loads(text)
            if msg.get("type") == "event":
                print("cue:", msg["name"])
            elif msg.get("type") == "state":
                n += 1
                if n % 30 == 0:               # print the values about once a second
                    print("values:", {k: round(v, 2) for k, v in msg["values"].items()})


try:
    asyncio.run(main())
except KeyboardInterrupt:
    pass
except OSError as e:
    print(f"Could not connect to {URL}. Start brainpuppet first. ({e})")
