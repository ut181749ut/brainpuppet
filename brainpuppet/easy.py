# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""いちばん簡単な使い方。

    import brainpuppet as bp

    app = bp.App()                 # つながっている Arduino を自動で探す(なければダミー+キーボード)
    app.teach("アッパー")           # 自分の合図。初めてのときだけ、その場で 8 回やって覚える

    @app.on("fist_left")
    def jab():
        print("ジャブ")

    @app.on("アッパー")
    def upper():
        print("アッパー!")

    app.run()

覚えた合図・調整の値は、かんたん起動版(ランチャー)と同じ場所(~/.brainpuppet/devices/機材/)に保存されます。
ランチャーで覚えさせた合図も、そのまま app.on("名前") で使えます。
"""
from __future__ import annotations

import asyncio
import inspect
import os
import time
from typing import Any, Callable

from .hub import Hub, PortInUseError


def _find_device():
    from .launcher import serial_ports
    for p in serial_ports():
        if p.get("arduino"):
            return {"device": "arduino", "port": p["port"]}
    return {"device": "keyboard"}


class App:
    """The simplest way to use brainpuppet: EEG/EMG cues -> your Python functions.

        app = bp.App()                 # device="auto" | "dummy" | "arduino:COM5" | "MUSE_2_BOARD" | "CYTON_BOARD:COM3" ...
        @app.on("fist_left")           # built-in cues: fist_left, fist_right, blink, clench, tilt_left ...
        def jab(): ...
        app.value("focus")             # current value, usually 0..1
        @app.every(0.5)                # call a function every 0.5 s (e.g. to read values)
        def show(): print(app.value("focus"))
        app.teach("uppercut")          # user-taught cue (records examples on first run)
        app.run()                      # blocks; run(seconds=30) to stop after 30 s

    いちばん簡単な使い方。くわしくは docs/api.md。
    """

    def __init__(self, device: str = "auto", port: int = 8765, browser: bool = False) -> None:
        """Create the app. Nothing starts until run().

        device:  "auto" (find an Arduino EMG kit, else dummy signal + keyboard), "dummy",
                 "arduino:COM5", "MUSE_2_BOARD", "MUSE_S_BOARD", "CYTON_BOARD:COM3" (board:serial port),
                 "lsl:type=EEG", "replay:file.npz".
        port:    port of the local web page / WebSocket (http://localhost:8765/). Use another if it is busy.
        browser: True opens the page in the browser on start.

        device: "auto"(Arduino を探す)/ "dummy" / "arduino:COM5" / "MUSE_2_BOARD" など。"""
        from .launcher import HOME, make_source
        from .sources import open_source
        if device == "auto":
            msg = _find_device()
            src, slug = make_source(msg)
        elif device in ("dummy", "keyboard"):
            src, slug = make_source({"device": "keyboard"})
        elif device.startswith("arduino:"):
            src, slug = open_source(device), "arduino"
        else:
            board, _, arg = device.partition(":")
            if arg and board.upper().endswith("_BOARD"):          # "CYTON_BOARD:COM3" → ドングルのポート
                src = open_source(board, serial_port=arg)
            else:
                src = open_source(device)
            slug = board.lower()
        folder = os.path.join(HOME, "devices", slug)
        os.makedirs(folder, exist_ok=True)
        self.hub = Hub(src, port=port, open_browser=browser, verbose=False,
                       calibration_file=os.path.join(folder, "calibration.json"),
                       custom_file=os.path.join(folder, "custom_cues.json"))
        self._teach: list[tuple[str, int, bool]] = []
        print(f"[brainpuppet] 機材: {src.name}" + ("(機材なし。キーボードで試せます)" if slug == "keyboard" else ""))
        if slug == "keyboard" and not browser:
            print(f"[brainpuppet] キーボードで試すには、ブラウザで http://localhost:{port}/ を開いて "
                  f"F(左の拳)・J(右の拳)・Space(食いしばり)などを押してください\n"
                  f"[brainpuppet] No device: open http://localhost:{port}/ and press "
                  f"F (left fist), J (right fist) or Space (jaw clench) to fire cues")

    # ---- 合図を受け取る ----
    def on(self, name: str) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        """Decorator: call fn when the cue fires. fn may take the event dict or no argument.

        name: a built-in cue ("fist_left", "fist_right", "blink", "clench", "tilt_left", ...),
              a cue taught with teach(), a cue sent from outside, or "*" for every cue.

        @app.on("fist_left") のように使う。関数の引数はあってもなくてもよい(あれば合図の中身が届く)。"""
        def deco(fn):
            takes = len(inspect.signature(fn).parameters) > 0
            self.hub.on(name, (lambda ev: fn(ev)) if takes else (lambda ev: fn()))
            return fn
        return deco

    def value(self, name: str) -> float:
        """Current continuous value (usually 0..1), e.g. "focus", "relax", "fist_left".

        今の値(0〜1)。例: app.value("fist_left") で握る強さ、app.value("focus") で集中度。"""
        return float(self.hub.values.get(name, 0.0))

    def every(self, seconds: float) -> Callable[[Callable[[], Any]], Callable[[], Any]]:
        """Decorator: call fn() about every `seconds` while running (use it to read values).

            @app.every(0.5)
            def show():
                print(app.value("focus"))

        `seconds` 秒ごとに関数を呼ぶ(値を読むときに使う)。画面の更新(約 30 回/秒)より細かくはなりません。"""
        if not seconds > 0:
            raise ValueError("every(seconds): seconds は 0 より大きい数にしてください / seconds must be greater than 0")

        def deco(fn):
            last = [time.monotonic()]

            def hook():
                now = time.monotonic()
                if now - last[0] >= seconds:
                    last[0] = now
                    fn()
            self.hub.tick_hooks.append(hook)
            return fn
        return deco

    # ---- 自分の合図 ----
    def teach(self, name: str, reps: int = 8, again: bool = False) -> "App":
        """Teach a custom cue by example (done at the start of run(); skipped if already learned).

        自分の合図を覚えさせる。もう覚えていれば何もしない(again=True でやり直す)。run() の最初に行う。"""
        self._teach.append((name, reps, again))
        return self

    def forget(self, name: str) -> bool:
        """Delete a taught cue. Returns True if it existed. 覚えた合図を消す。"""
        return self.hub.custom.delete(name) if self.hub.custom else False

    # ---- 動かす ----
    def run(self, seconds: float | None = None) -> None:
        """Start and block until Ctrl+C (or for `seconds`). 動かす(Ctrl+C で止める)。"""
        try:
            asyncio.run(self._main(seconds))
        except KeyboardInterrupt:
            print("\n[brainpuppet] 終わりました")
        except PortInUseError as e:
            print(f"[brainpuppet] {e}")
            raise SystemExit(1) from None

    async def _main(self, seconds):
        hub = self.hub
        task = asyncio.ensure_future(hub.run_async(seconds))
        todo = [(n, r) for n, r, again in self._teach
                if again or not (hub.custom and n in hub.custom.cues)]
        if todo:
            while hub.eeg.last(2.0) is None and not task.done():
                await asyncio.sleep(0.2)
            if task.done():
                await task                  # 起動できなかった(ポートが使われている など)。理由はそこで出る
                return
            await asyncio.sleep(2)
            hub.say_prompts = True
            for name, reps in todo:
                print(f"\n[brainpuppet] 「{name}」を覚えます。下に出る指示に合わせて動いてください")
                r = await hub.custom.add(name, reps)
                if r.get("ok"):
                    c = (r.get("cues") or {}).get(name, {})
                    acc = c.get("accuracy")
                    print(f"\n[brainpuppet] 覚えました: {name}" + ("" if acc is None else f"(正解率 {acc * 100:.0f}%)"))
                    for w in c.get("warnings", []):
                        print(f"    ⚠ {w}")
                else:
                    print(f"[brainpuppet] 覚えられませんでした: {name}: {r.get('error')}")
            hub.say_prompts = False
        print("[brainpuppet] 動いています。止めるときは Ctrl+C")
        await task
