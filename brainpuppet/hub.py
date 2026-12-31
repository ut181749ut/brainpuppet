# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""Python 側の中心: ソースを読み、状態と合図を計算し、ブラウザへ配信する。

    import brainpuppet as bp
    hub = bp.Hub(bp.open_source("dummy"))

    @hub.on("blink")                       # Python からも合図を受け取れる
    def _(ev): print("まばたき!", ev)

    hub.run()                              # ブラウザで http://localhost:8765 が開く
"""
from __future__ import annotations

import asyncio
import sys
import errno
import json
import os
import time
import webbrowser
from typing import Callable

import numpy as np

from ._net import OSCServer, WebServer
from .dsp import Ring
from .sources import Source
from .state import MindState, channel_quality, raw_indices

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


def _jsonable(o):
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, set):
        return sorted(o)
    raise TypeError(type(o))


# 外からは送れない名前(内蔵の合図・値と取り違えないため)
RESERVED_CUES = {"blink", "clench", "clench_end", "eyes_closed", "eyes_open", "tilt_left", "tilt_right", "tilt_center",
                 "fist_left", "fist_left_end", "fist_right", "fist_right_end"}
RESERVED_VALUES = {"focus", "relax", "blink", "clench", "eyes_closed", "tilt", "fist_left", "fist_right"}


def _valid_name(name) -> bool:
    """合図や値の名前として使えるか(1〜64 文字。日本語も可。空白・記号の一部は不可)。"""
    return isinstance(name, str) and 0 < len(name) <= 64 and not any(c in name for c in ' \t\n\r"\'<>&/\\')



class PortInUseError(OSError):
    """The web/WebSocket port is already in use (usually brainpuppet is already running).

    画面用のポートが、ほかのプログラム(たいていは、もう動いている brainpuppet)に使われている"""
    def __init__(self, port: int):
        self.port = port
        super().__init__(f"ポート {port} はもう使われています。brainpuppet(ランチャーやほかのプログラム)がもう動いていませんか? "
                         f"それを閉じてからやり直すか、--port {port + 1}(Python なら port={port + 1})のように別の番号を指定してください。"
                         f" / Port {port} is already in use (is brainpuppet or its launcher already running?). "
                         f"Close it, or use another port: --port {port + 1} (in Python: port={port + 1}).")


class Hub:
    """Low-level core: reads a Source, computes values and cues, serves the web page and WebSocket.

        hub = bp.Hub(bp.open_source("dummy"), open_browser=False)
        @hub.on("blink")
        def _(ev): print(ev)          # ev = {"type": "event", "name": "blink", "t": ..., "source": ...}
        hub.run()                     # blocks; hub.run(duration=10) stops after 10 s

    hub.values is a dict of current values ("focus", "relax", "fist_left", ...).
    Most programs should use bp.App instead, which wraps this.

    Python 側の中心。ふつうは bp.App を使ってください。
    """

    def __init__(self, source: Source, port: int = 8765, host: str = "127.0.0.1", rate: float = 30.0,
                 open_browser: bool = True, page: str = "", user_dir: str | None = None,
                 calibration_file: str | None = None, custom_file: str | None = "custom_cues.json",
                 verbose: bool = True, osc_in: int | tuple | None = None) -> None:
        """source: where the signal comes from (bp.open_source("dummy") etc.). port/host: web page and WebSocket.
        rate: updates per second. open_browser: open the page on start. page: which page to open.
        user_dir: a folder served at /user/. calibration_file / custom_file: where calibration and taught cues are kept.
        verbose: print status lines. osc_in: port for cues sent in over OSC (e.g. 9100).

        osc_in: 外から OSC で合図を受け取るポート(例 9100)。別の PC からも受けるなら ("0.0.0.0", 9100)。"""
        self.source = source
        self.osc_in = (("127.0.0.1", osc_in) if isinstance(osc_in, int) else tuple(osc_in)) if osc_in else None
        self._osc_transport = None
        self.external_cues: dict[str, float] = {}        # 外から届いた合図の名前 → 最後に届いた時刻
        self.rate = rate
        self.page = page
        self.open_browser = open_browser
        self.verbose = verbose
        routes = {}
        if user_dir:   # 利用者のフォルダを /user/ で公開(自作の設定・モデル用)
            user_dir = os.path.abspath(user_dir)
            for root, _, files in os.walk(user_dir):
                for f in files:
                    full = os.path.join(root, f)
                    routes["/user/" + os.path.relpath(full, user_dir).replace(os.sep, "/")] = full
        self.server = WebServer(WEB_DIR, host, port, routes=routes, on_message=self._on_message)
        self.mind = MindState(source.fs, rate)
        self.eeg = Ring(len(source.eeg_names), source.fs)   # 筋電だけの機材なら 0ch
        self.emg = Ring(len(source.emg_names), source.fs) if source.emg_names else None
        self.acc = Ring(3, source.fs) if source.has_accel else None
        self.values: dict[str, float] = {"focus": 0.5, "relax": 0.5}
        self.quality: list[dict] = []
        self.calibrated = False
        self.calibration_file = calibration_file
        self.calibration: dict = {}
        self._listeners: dict[str, list[Callable]] = {}
        self._busy: str | None = None     # キャリブレーション中など
        self._tasks: set = set()
        self._stop = False
        self._last_quality = 0.0
        self.cues = None                  # 段階 2 で CueEngine を入れる
        self.recorder = None              # 段階 4
        self.events_log: list[dict] = []
        self.custom_file = custom_file
        self.tick_hooks: list = []        # 毎フレーム呼ぶ関数(ハード用の結び付けなど)
        self.stop_hooks: list = []        # 終わるときに呼ぶ関数
        self.rules = None
        self.custom = None                # 段階 6: 自作の合図
        self.handlers: list = []          # ブラウザからの命令を受け取る関数(かんたん起動版など)
        self._setup_extensions()

    def _reset_signal_state(self):
        """いまの機材に合わせて、信号の入れ物・集中度・合図を作り直す。"""
        src = self.source
        self.mind = MindState(src.fs, self.rate)
        self.eeg = Ring(len(src.eeg_names), src.fs)
        self.emg = Ring(len(src.emg_names), src.fs) if src.emg_names else None
        self.acc = Ring(3, src.fs) if src.has_accel else None
        self.values = {"focus": 0.5, "relax": 0.5}
        self.quality = []
        self.calibrated, self.calibration = False, {}
        self._setup_extensions()

    async def switch_source(self, source: Source, calibration_file: str | None = None,
                            custom_file: str | None = None) -> bool:
        """動いている途中で機材をつなぎ替える(かんたん起動版の「機材を選ぶ」)。

        前の機材は止め、合図・集中度・録画は新しい機材に合わせて作り直します。
        つなげたら True(つなげなくても新しい機材のまま。理由は source.error)。
        """
        loop = asyncio.get_running_loop()
        if self.recorder and self.recorder.active:
            self.recorder.stop()
        old = self.source
        await loop.run_in_executor(None, old.stop)
        self.source = source
        self.calibration_file = calibration_file
        self.custom_file = custom_file
        self._reset_signal_state()
        try:
            await loop.run_in_executor(None, source.start)
        except Exception as e:                       # BrainFlow が見つからない、など
            source.status, source.error = "error", str(e)
        if calibration_file and os.path.exists(calibration_file):
            self.load_calibration(calibration_file)
        if self.verbose:
            print(f"\n[機材] {source.name} に切り替えました: {source.status} {source.error}".rstrip())
        await self.broadcast(self.hello())
        return source.status not in ("error", "stopped")

    def _setup_extensions(self):
        """合図・自作の合図・録画をつなぐ。"""
        from .cues import CueEngine
        from .custom import CustomCues
        from .recorder import Recorder
        self.cues = CueEngine(self)
        self.custom = CustomCues(self, self.custom_file)
        self.cues.extra.append(self.custom)
        self.recorder = Recorder(self)

    # ------------------------------------------------------------ 公開 API
    def on(self, name: str = "*", fn: Callable | None = None):
        """Call fn(event_dict) when the cue `name` fires ("*" = every cue). Works as a decorator too.

        合図を Python で受け取る。@hub.on("blink") のようにデコレーターでも使える。"""
        def deco(f):
            self._listeners.setdefault(name, []).append(f)
            return f
        return deco(fn) if fn else deco

    async def emit(self, name: str, source: str = "detector", **data) -> None:
        """Fire a cue (delivered to Python listeners and to every WebSocket client).

        合図を発生させる(ブラウザと Python の両方に届く)。"""
        ev = {"type": "event", "name": name, "t": round(time.monotonic(), 3), "source": source, **data}
        self.events_log.append(ev)
        self.events_log = self.events_log[-200:]
        if self.recorder:
            self.recorder.mark(ev)
        for fn in self._listeners.get(name, []) + self._listeners.get("*", []):
            try:
                fn(ev)
            except Exception as e:  # pragma: no cover
                print(f"[listener error] {e}")
        await self.broadcast(ev)

    # ------------------------------------------------------------ 外から届く合図(将来の BCI、別のアプリ)
    async def external_cue(self, name: str, confidence: float | None = None, source: str = "external", **data) -> bool:
        """Inject a cue from another program. Returns False if the name is invalid or a built-in cue name.

        外から届いた合図を、内蔵の合図と同じように流す。名前が正しくなければ無視して False。

        confidence(0〜1)は正確性(その合図がどのくらい正しいか)。ルールの "min_confidence" で足りないものを無視できる。
        """
        if not _valid_name(name) or name in RESERVED_CUES:
            return False
        if confidence is not None:
            try:
                confidence = min(1.0, max(0.0, float(confidence)))
            except (TypeError, ValueError):
                return False
            data["confidence"] = round(confidence, 3)
        new = name not in self.external_cues
        self.external_cues[name] = time.monotonic()
        if new:                                    # 画面の選択肢に「外部:名前」として出す
            await self.broadcast({"type": "cues", "cues": self.cues.describe() if self.cues else {}})
        await self.emit(name, source=str(source)[:32], **{k: v for k, v in data.items() if k not in ("type", "name", "t")})
        return True

    def external_value(self, name: str, value: float) -> bool:
        """Set a custom continuous value (shows up in hub.values). Built-in values cannot be overwritten.

        外から値を送る(hub.values に入り、ブラウザにも届く)。内蔵の値(focus など)は上書きしない。"""
        if not _valid_name(name) or name in RESERVED_VALUES:
            return False
        try:
            v = float(value)
        except (TypeError, ValueError):
            return False
        if v != v or abs(v) > 1e6:
            return False
        self.values[name] = v
        return True

    async def _start_osc_in(self):
        if not self.osc_in:
            return
        host, port = self.osc_in
        loop = asyncio.get_running_loop()

        def on_osc(addr, args):
            if addr == "/bp/cue" and args and isinstance(args[0], str):
                conf = args[1] if len(args) > 1 and isinstance(args[1], (int, float)) and not isinstance(args[1], bool) else None
                asyncio.ensure_future(self.external_cue(args[0], conf, source="osc"))
            elif addr == "/bp/value" and len(args) >= 2 and isinstance(args[0], str):
                self.external_value(args[0], args[1])
        try:
            self._osc_transport, _ = await loop.create_datagram_endpoint(lambda: OSCServer(on_osc), local_addr=(host, port))
            if self.verbose:
                print(f"[OSC] {host}:{port} で外からの合図(/bp/cue, /bp/value)を待っています")
        except OSError as e:
            print(f"[OSC] {host}:{port} を開けませんでした: {e}")

    async def broadcast(self, msg: dict):
        await self.server.broadcast(json.dumps(msg, default=_jsonable, ensure_ascii=False))

    def hello(self) -> dict:
        return {"type": "hello", "source": self.source.info(), "calibrated": self.calibrated,
                "calibration": self.calibration,
                "cues": self.cues.describe() if self.cues else {},
                "recording": bool(self.recorder and self.recorder.active)}

    # ------------------------------------------------------------ ブラウザからの命令
    def _on_message(self, text: str):
        try:
            msg = json.loads(text)
        except ValueError:
            return
        t = asyncio.ensure_future(self.handle(msg))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def handle(self, msg: dict):
        cmd = msg.get("cmd")
        if cmd == "hello":
            await self.broadcast(self.hello())
        elif cmd == "calibrate":
            if not self._busy:
                await self.calibrate(quick=bool(msg.get("quick")))
        elif cmd == "inject":                     # キーボード → ダミーの信号に注入
            self.source.inject(msg.get("what", ""), msg.get("on"))
        elif cmd == "emit":                       # キーボード → 合図を直接送る(代わりの操作)
            await self.emit(msg.get("name", ""), source="keyboard", **(msg.get("data") or {}))
        elif cmd == "cue":                        # 外のアプリ・BCI から合図を送る(docs/external_cues.md)
            await self.external_cue(msg.get("name"), msg.get("confidence"), source=msg.get("source") or "external",
                                    **(msg.get("data") if isinstance(msg.get("data"), dict) else {}))
        elif cmd == "value":                      # 外から値を送る(0〜1 など。map や if で使える)
            self.external_value(msg.get("name"), msg.get("value"))
        elif cmd == "set" and self.cues:
            self.cues.set_param(msg.get("key", ""), msg.get("value"))
            await self.broadcast({"type": "cues", "cues": self.cues.describe()})
        elif self.cues and hasattr(self.cues, "handle"):
            await self.cues.handle(msg)
        if self.rules and cmd == "hardware_status":
            await self.broadcast(self.rules.status())
        if self.recorder and hasattr(self.recorder, "handle"):
            await self.recorder.handle(msg)
        for h in list(self.handlers):
            await h(msg)

    # ------------------------------------------------------------ キャリブレーション
    async def _step(self, step: str, text: str, sub: str, seconds: float, collect=None):
        self.source.follow(step)
        t_end = time.monotonic() + seconds
        while (left := t_end - time.monotonic()) > 0:
            await self.broadcast({"type": "prompt", "step": step, "text": text, "sub": sub,
                                  "progress": 1 - left / seconds, "left": round(left, 1)})
            if collect:
                collect()
            await asyncio.sleep(1 / self.rate)
        self.source.follow(None)

    async def calibrate(self, quick: bool = False):
        """約 30 秒で、その人の基準を測る(+傾き・筋電があれば各 3〜4 秒)。"""
        self._busy = "calibrating"
        try:
            await self.emit("calibration_start", source="system")
            relax, focus = [], []
            n_rest = 7 if quick else 15
            await self._step("ready", "キャリブレーションを始めます", "楽な姿勢で、画面を見てください", 3)
            if self.cues:
                self.cues.begin_rest()

            def take(lst):
                def f():
                    x = self.eeg.last(2.0)
                    if x is not None and x.shape[0]:
                        lst.append(raw_indices(x, self.source.fs))
                return f
            take_relax = take(relax)

            def relax_collect():
                take_relax()
                if self.cues:
                    self.cues.collect_rest()
            has_eeg = bool(self.source.eeg_names)
            await self._step("relax", "😌 リラックス",
                             "目は開けたまま、力を抜いてぼんやり画面を見てください" if has_eeg
                             else "腕の力を抜いて、手を楽にしておいてください", n_rest, relax_collect)
            if self.cues:
                self.cues.end_rest()
            if has_eeg:   # 集中度は脳波があるときだけ
                await self._step("focus", "🧮 集中",
                                 "頭の中で 100 から 7 ずつ引き算してください(93、86、79…)", n_rest, take(focus))
            if self.cues:
                for step, text, sub, secs in self.cues.calibration_steps():
                    self.cues.begin_step(step)
                    await self._step(step, text, sub, secs, lambda s=step: self.cues.collect_step(s))
                    self.cues.end_step(step)
            result = self.mind.set_calibration(relax, focus) or {}
            if self.cues:
                result["cues"] = self.cues.calibration_result()
            self.calibration = result
            self.calibrated = bool(result)
            if self.calibration_file and result:
                with open(self.calibration_file, "w", encoding="utf-8") as f:
                    json.dump(result, f, ensure_ascii=False, indent=1, default=_jsonable)
            await self.broadcast({"type": "prompt", "step": "done", "text": "", "progress": 1})
            await self.broadcast({"type": "calibration", "result": result})
            await self.emit("calibration_end", source="system")
            if self.verbose:
                sep = result.get("separation")
                print(f"\n[キャリブレーション完了] 集中時の差: {sep} (z)" if sep is not None
                      else "\n[キャリブレーション] データが足りませんでした")
        finally:
            self.source.follow(None)
            self._busy = None

    def load_calibration(self, path: str) -> bool:
        try:
            with open(path, encoding="utf-8") as f:
                result = json.load(f)
        except (OSError, ValueError):
            return False
        self.mind.calib = {k: tuple(v) if isinstance(v, list) else v for k, v in result.items()
                           if k in ("focus", "relax", "separation")}
        if self.cues and result.get("cues"):
            self.cues.load_calibration(result["cues"])
        self.calibration, self.calibrated = result, True
        return True

    # ------------------------------------------------------------ メインループ
    def _ingest(self):
        while True:
            c = self.source.read()
            if c is None:
                return
            self.eeg.push(c.eeg)
            if self.emg is not None and c.emg is not None:
                self.emg.push(c.emg)
            if self.acc is not None and c.accel is not None:
                self.acc.push(c.accel)
            if self.recorder:
                self.recorder.write(c)

    def _check_quality(self):
        now = time.monotonic()
        if now - self._last_quality < 1.0:
            return
        self._last_quality = now
        q = []
        x = self.eeg.last(2.0)
        if x is not None and x.shape[0]:
            for name, r in zip(self.source.eeg_names, channel_quality(x, self.source.fs, self.source.rail_uv)):
                q.append({"name": name, "kind": "eeg", **r})
        if self.emg is not None and (y := self.emg.last(2.0)) is not None:
            for name, r in zip(self.source.emg_names, channel_quality(y, self.source.fs, self.source.rail_uv, emg=True,
                                                                      flat=getattr(self.source, 'flat_uv', 0.3))):
                q.append({"name": name, "kind": "emg", **r})
        self.quality = q

    def good_eeg(self, x):
        """電極が外れているチャンネルを除いた脳波(全部ダメならそのまま)。"""
        good = [i for i, c in enumerate(self.quality[:x.shape[0]]) if c["quality"] != "off"]
        return x[good] if good and len(good) < x.shape[0] else x

    async def tick(self):
        self._ingest()
        if hasattr(self.source, "pop_events"):          # 録画の再生: キーボードの合図を送り直す
            for ev in self.source.pop_events():
                data = {k: v for k, v in ev.items() if k not in ("sample", "name", "source")}
                await self.emit(ev["name"], source="keyboard", replay=True, **data)
        now = time.monotonic()
        if self.recorder and self.recorder.active and now - getattr(self, "_last_rec", 0) > 1.0:
            self._last_rec = now
            await self.broadcast(self.recorder.status())
        self._check_quality()
        x = self.eeg.last(2.0)
        if x is not None and x.shape[0]:
            f, r = self.mind.update(self.good_eeg(x))
            self.values["focus"], self.values["relax"] = f, r
        if self.cues:
            await self.cues.update()
        for h in self.tick_hooks:
            r = h()
            if asyncio.iscoroutine(r):
                await r
        await self.broadcast({
            "type": "state", "t": round(time.monotonic(), 3), "values": self.values,
            "device": {"status": self.source.status, "error": self.source.error,
                       "channels": self.quality, "busy": self._busy,
                       **({"playback": self.source.info()} if self.source.kind == "playback" else {})},
            "calibrated": self.calibrated,
            "thresholds": {n: round(d.thr_value, 3) for n, d in (self.cues.detectors.items() if self.cues else [])
                           if getattr(d, "thr_value", None) is not None},
        })

    async def run_async(self, duration: float | None = None, calibrate: bool = False) -> None:
        """Async version of run(). Raises PortInUseError if the port is taken. run() の async 版。"""
        try:
            await self.server.start()
        except OSError as e:
            if e.errno in (errno.EADDRINUSE, getattr(errno, "WSAEADDRINUSE", -1), 10048):
                raise PortInUseError(self.server.port) from None
            raise
        await self._start_osc_in()
        url = f"http://localhost:{self.server.port}/{self.page}"
        if self.verbose:
            print(f"[画面] {url}")
        if self.open_browser:
            webbrowser.open(url)
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self.source.start)
        if self.calibration_file and os.path.exists(self.calibration_file):
            if self.load_calibration(self.calibration_file) and self.verbose:
                print(f"[キャリブレーション] {self.calibration_file} を読み込みました")
        t_start = time.monotonic()
        last_status = None
        try:
            if calibrate:
                async def later():
                    while self.eeg.last(2.0) is None:
                        await asyncio.sleep(0.1)
                    await self.calibrate()
                self._tasks.add(asyncio.ensure_future(later()))
            while not self._stop:
                t0 = time.monotonic()
                if duration is not None and t0 - t_start > duration:
                    break
                await self.tick()
                if self.verbose and self.source.kind != "idle":
                    st = self.source.status
                    if st != last_status:
                        print(f"\n[デバイス] {self.source.name}: {st} {self.source.error}".rstrip())
                        last_status = st
                    v = self.values
                    bad = [c["name"] for c in self.quality if c["quality"] != "good"]
                    print(f"\r集中 {v['focus']:.2f}  リラックス {v['relax']:.2f}"
                          f"  電極 {'OK' if not bad else '要確認: ' + ','.join(bad)}      ", end="", flush=True)
                await asyncio.sleep(max(0.0, 1 / self.rate - (time.monotonic() - t0)))
        finally:
            for t in list(self._tasks):
                t.cancel()
            if self.recorder and self.recorder.active:
                self.recorder.stop()
            for h in self.stop_hooks:
                try:
                    h()
                except Exception as e:  # pragma: no cover
                    print(f"[終了時のエラー] {e}")
            await loop.run_in_executor(None, self.source.stop)
            if self._osc_transport:
                self._osc_transport.close()
            await self.server.stop()

    def stop(self) -> None:
        """Ask the running loop to finish. 動いているループを止める。"""
        self._stop = True

    def run(self, duration: float | None = None, calibrate: bool = False) -> None:
        """Start and block until Ctrl+C (or for `duration` seconds). calibrate=True runs calibration first.

        動かす(Ctrl+C で止める)。"""
        try:
            asyncio.run(self.run_async(duration, calibrate))
        except KeyboardInterrupt:
            print("\n[終了]")
        except PortInUseError as e:
            print(f"[エラー] {e}", file=sys.stderr)
            raise SystemExit(1) from None
