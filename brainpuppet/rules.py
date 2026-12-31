# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""Python 版の「合図と反応の結び付け」。ロボットや Arduino など、ハードを動かすときに使います。

ブラウザ版(web/js/bindings.js)と同じ JSON の書き方で、きっかけも同じです:
    when(合図 / N 回 / しきい値)・if と else・while(start / do / end)・map
ハード用の反応:
    {"servo": "arduino", "channel": 1, "angle": 90}              サーボを動かす("from" と "out" で値に合わせても可)
    {"digital": "arduino", "pin": 13, "on": true}                 オンオフ
    {"send": "arduino", "line": "G"}                              1 行送る
    {"send": "robot", "address": "/arm/grip", "value": 1}         OSC で送る
    {"vrchat": "vrc", "param": "Punch", "value": true}            VRChat のアバターのパラメーター(docs/vrchat.md)
    {"vrchat": "vrc", "input": "Jump", "pulse": 0.15}             VRChat の操作(押して 0.15 秒で離す)
    {"vrchat": "vrc", "chat": "集中度 {focus}"}                    VRChat のチャットボックス
    {"vts": "vts", "param": "BP_FistLeft", "value": "fist_left"}   VTube Studio のパラメーター(docs/vtubestudio.md)
    {"vts": "vts", "hotkey": "Angry"}                             VTube Studio のホットキー(表情・動き)
    {"call": "関数名"} {"set"} {"add"} {"emit"} {"wait"} {"if"}    ブラウザ版と同じ
map の行き先: "servo:arduino:1" / "osc:robot:/arm/x" / "digital:arduino:13" / "vrchat:vrc:param:BP_Focus" / "vts:vts:param:BP_Focus" / 変数名
ブラウザ用の反応(play・expression・effect など)は Python では無視されるので、同じファイルで両方を動かせます。

合図が来たら、そのまま送ります。同じ行き先へ送る回数だけ "max_rate_hz"(既定 30 回/秒)でまとめます。

止まる仕組み(設定ファイルの "safety"。数字を null にするとその仕組みを使いません):
    "watchdog": 1.0    信号が途切れて 1 秒たったら全部の出力に STOP を送り、戻るまで送らない
    "heartbeat": 0.5   0.5 秒ごとに「生きてるよ」(H)を送る。Arduino 側は 1.5 秒届かないと自分で止まる
    "max_speed": 300   サーボは 1 秒に 300 度より速く動かさない(少しずつ近づける)。
                       {"servo:arduino:1": 90} のように行き先ごとにも決められる
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from collections import deque

from .check import check_hub
from .hardware import HardwareOutput, SerialOutput, make_output

BROWSER_ONLY = ("play", "switch", "hold", "release", "bone", "expression", "effect")
ENDS = {"clench": "clench_end", "fist_left": "fist_left_end", "fist_right": "fist_right_end",
        "eyes_closed": "eyes_open", "tilt_left": "tilt_center", "tilt_right": "tilt_center"}
END_OF = {v: k for k, v in ENDS.items()}


def _remap(v, a=(0, 1), b=(0, 1)):
    t = (v - a[0]) / ((a[1] - a[0]) or 1)
    t = min(1.0, max(0.0, t))
    return b[0] + (b[1] - b[0]) * t


class Rules:
    """Cue -> output rules without code (serial / OSC / VRChat / VTube Studio), with a signal-loss watchdog.

        app = bp.App()
        bp.Rules(app.hub, config={
            "outputs": {"vrc": {"type": "vrchat"}},
            "rules": [{"when": {"cue": "fist_left"}, "do": [{"vrchat": "vrc", "input": "Jump", "pulse": 0.15}]},
                      {"map": {"value": "focus", "to": "vrchat:vrc:param:BP_Focus"}}],
        }, dry_run=True)              # dry_run=True prints instead of sending
        app.run()

    Give either config (a dict) or path (a .json file, reloaded when it changes). Examples of every rule type:
    examples/robot.json, brainpuppet/web/configs/vrchat.json, vtubestudio.json.

    合図 → 出力の結び付けを、コードなしで書く仕組み。
    """

    def __init__(self, hub, config: dict | None = None, path: str | None = None,
                 outputs: dict[str, HardwareOutput] | None = None, dry_run: bool = False) -> None:
        self.hub = hub
        self.path = path
        self.dry_run = dry_run
        self.vars: dict = {}
        self.actions: dict = {}
        self.rules: list = []
        self.outputs: dict[str, HardwareOutput] = dict(outputs or {})
        self._given_outputs = set(self.outputs)
        self.active: dict[str, float] = {}
        self.timers: list = []
        self.max_rate_hz = 30
        self.safety = {"watchdog": 1.0, "heartbeat": 0.5, "max_speed": 300}
        self.paused = ""                       # 信号が途切れて止まっている理由
        self.servos: dict[str, dict] = {}      # "servo:arduino:1" → 目標と今の角度
        self._last_total = -1
        self._last_data = time.monotonic()
        self._last_beat = 0.0
        self.log = deque(maxlen=40)
        self._last_send: dict[str, tuple] = {}
        self._mtime = None
        self._last_status = 0.0
        self._t = time.monotonic()
        if path:
            self.load_file(path)
        elif config:
            self.load(config)
        hub.rules = self
        hub.on("*", self._on_event)
        hub.tick_hooks.append(self.update)
        hub.stop_hooks.append(self.shutdown)

    # ================= 読み込み =================
    def load_file(self, path):
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
        self._mtime = os.path.getmtime(path)
        self.load(cfg)

    def load(self, cfg: dict):
        self.config = cfg
        for k, v in (cfg.get("vars") or {}).items():
            self.vars.setdefault(k, v)
        self.max_rate_hz = cfg.get("max_rate_hz", self.max_rate_hz)
        self.safety.update({k: v for k, v in (cfg.get("safety") or {}).items() if k in self.safety})
        for name, spec in (cfg.get("outputs") or {}).items():
            if name in self._given_outputs:
                continue
            old = self.outputs.get(name)
            if old is not None and getattr(old, "_spec", None) == spec:
                continue
            if old is not None:
                old.close()
            if spec.get("type") == "serial" and spec.get("port") == "source" and not self.dry_run:
                # 筋電を読んでいる Arduino(arduino:ポート)に、そのまま命令も送る
                if not hasattr(self.hub.source, "write"):
                    raise ValueError('"port": "source" は、機材が Arduino の筋電セット(--board arduino:ポート)のときだけ使えます'
                                     ' / "port": "source" only works when the device is the Arduino EMG kit (arduino:PORT)')
                out = SerialOutput("source", writer=self.hub.source)
            else:
                out = make_output(spec, self.dry_run, name)
            out._spec = spec
            out.open()
            self.outputs[name] = out
        self.rules = [r for r in (self._compile(d) for d in cfg.get("rules") or []) if r]
        self.warnings = check_hub(cfg, self.hub)
        for w in self.warnings:
            self._log("⚠ " + w["message"])
            if getattr(self.hub, "verbose", True):
                print("[注意] " + w["message"])
        return self

    def action(self, name: str, fn=None):
        """Register a Python function that rules can call with {"call": name}. fn(args, ctx). Works as a decorator.

        {"call": name} で呼ぶ関数を登録する。fn(args, ctx)。デコレーターでも使える"""
        def deco(f):
            self.actions[name] = f
            return f
        return deco(fn) if fn else deco

    # ================= ルール =================
    def _compile(self, d):
        r = {"def": d, "name": d.get("name", ""), "cooldown": d.get("cooldown", 0), "last": -1e9,
             "do": d.get("do", []), "else": d.get("else", []), "start": d.get("start", []), "end": d.get("end", []),
             "if": self._cond(d["if"]) if "if" in d else None}
        if "when" in d:
            w = d["when"]
            if "cue" in w:
                r["trig"] = {"type": "cue", "cue": w["cue"], "count": w.get("count", 1), "within": w.get("within", 1.0), "times": [],
                             "min_conf": w.get("min_confidence")}
            elif "value" in w:
                h = w.get("hysteresis", 0.03)
                re = {"value": w["value"]}
                if "above" in w:
                    re["below"] = w["above"] - h
                if "below" in w:
                    re["above"] = w["below"] + h
                r["trig"] = {"type": "value", "test": self._cond(w), "rearm": self._cond(re), "hold": w.get("for", 0),
                             "since": None, "armed": True}
        elif "while" in d:
            r["trig"] = {"type": "while", "test": self._cond(d["while"]), "on": False}
        elif "map" in d:
            r["trig"] = {"type": "map", **d["map"], "cur": None}
        else:
            return None
        return r

    def get(self, name):
        if isinstance(name, (int, float)):
            return name
        key = name[4:] if name.startswith("var:") else name
        if key in self.vars:
            return self.vars[key]
        return self.hub.values.get(key, 0.0)

    def set(self, name, value):
        self.vars[name[4:] if name.startswith("var:") else name] = value

    def _num(self, v):
        return self.get(v) if isinstance(v, str) else v

    def _cond(self, c):
        if callable(c):
            return c
        if isinstance(c, list):
            fs = [self._cond(x) for x in c]
            return lambda: all(f() for f in fs)
        if "all" in c:
            fs = [self._cond(x) for x in c["all"]]
            return lambda: all(f() for f in fs)
        if "any" in c:
            fs = [self._cond(x) for x in c["any"]]
            return lambda: any(f() for f in fs)
        if "not" in c:
            f = self._cond(c["not"])
            return lambda: not f()
        if "cue" in c:
            return lambda: c["cue"] in self.active
        if "value" in c:
            def test():
                x = self.get(c["value"])
                if "above" in c and not x > self._num(c["above"]):
                    return False
                if "below" in c and not x < self._num(c["below"]):
                    return False
                if "between" in c and not (c["between"][0] <= x <= c["between"][1]):
                    return False
                return True
            return test
        return lambda: True

    # ================= 合図 =================
    def _on_event(self, ev):
        self.dispatch(ev.get("name", ""), ev)

    def dispatch(self, name, ev=None):
        t = time.monotonic()
        if name in ENDS:
            self.active[name] = t
        if name in END_OF:
            if name == "tilt_center":
                self.active.pop("tilt_left", None)
                self.active.pop("tilt_right", None)
            else:
                self.active.pop(END_OF[name], None)
        if name == "tilt_left":
            self.active.pop("tilt_right", None)
        if name == "tilt_right":
            self.active.pop("tilt_left", None)
        for r in self.rules:
            tr = r["trig"]
            if tr["type"] != "cue" or tr["cue"] != name:
                continue
            if tr.get("min_conf") is not None and float((ev or {}).get("confidence", 1.0)) < tr["min_conf"]:
                continue                                     # 正確性が足りない合図は無視(内蔵の合図は 1.0 扱い)
            if tr["count"] > 1:
                tr["times"] = [x for x in tr["times"] if t - x <= tr["within"]] + [t]
                if len(tr["times"]) < tr["count"]:
                    continue
                tr["times"] = []
            self._fire(r, {"event": ev or {}, "cue": name})

    def _fire(self, r, ctx):
        t = time.monotonic()
        if t - r["last"] < r["cooldown"]:
            return
        r["last"] = t
        ok = r["if"] is None or r["if"]()
        self.run(r["do"] if ok else r["else"], ctx)

    # ================= 毎フレーム =================
    async def update(self, dt=None):
        now = time.monotonic()
        dt = now - self._t if dt is None else dt
        self._t = now
        self._watchdog(now)
        self._reload(now)
        self.timers = [tm for tm in self.timers if not (now >= tm[0] and (self.run(tm[1], tm[2]) or True))]
        for r in self.rules:
            tr = r["trig"]
            if tr["type"] == "value":
                if not tr["test"]():
                    tr["since"] = None
                    if tr["rearm"]():
                        tr["armed"] = True
                    continue
                tr["since"] = tr["since"] or now
                if tr["armed"] and now - tr["since"] >= tr["hold"]:
                    tr["armed"] = False
                    self._fire(r, {"value": True})
            elif tr["type"] == "while":
                yes = tr["test"]() and (r["if"] is None or r["if"]())
                if yes and not tr["on"]:
                    tr["on"] = True
                    self.run(r["start"], {"dt": dt})
                if yes:
                    self.run(r["do"], {"dt": dt, "each": True})
                if not yes and tr["on"]:
                    tr["on"] = False
                    self.run(r["end"], {"dt": dt})
            elif tr["type"] == "map":
                v = _remap(self.get(tr["value"]), tr.get("in", (0, 1)), tr.get("out", (0, 1)))
                k = min(1.0, dt / tr["smooth"]) if tr.get("smooth") else 1.0
                tr["cur"] = v if tr["cur"] is None else tr["cur"] + (v - tr["cur"]) * k
                self._apply(tr["to"], tr["cur"])
        self._move_servos(now, dt)
        beat = self.safety.get("heartbeat")
        if beat and not self.paused and now - self._last_beat > beat:
            self._last_beat = now
            for o in self.outputs.values():
                self._safe(o.heartbeat)
        if now - self._last_status > 0.5:
            self._last_status = now
            await self.hub.broadcast(self.status())

    def _watchdog(self, now):
        """信号が途切れたら止める。戻ったら再開する。"""
        limit = self.safety.get("watchdog")
        total = self.hub.eeg.total
        if total != self._last_total:
            self._last_total, self._last_data = total, now
        if not limit:
            return
        lost = self.hub.source.status != "streaming" or now - self._last_data > limit
        if lost and not self.paused:
            self.paused = "信号が途切れました"
            for o in self.outputs.values():
                self._safe(o.stop)
            for sv in self.servos.values():
                sv["target"] = sv["pos"] = sv["sent"] = None
            self._log("■ 信号が途切れたので止めました")
        elif not lost and self.paused:
            self.paused = ""
            self._log("▶ 信号が戻ったので再開します")

    def _reload(self, now):
        if not self.path or now - getattr(self, "_last_check", 0) < 1.0:
            return
        self._last_check = now
        try:
            m = os.path.getmtime(self.path)
            if m != self._mtime:
                self.load_file(self.path)
                self._log("設定ファイルを読み込み直しました")
        except (OSError, ValueError) as e:
            self._log(f"設定ファイルの読み込みに失敗: {e}")

    # ================= 反応 =================
    def run(self, items, ctx=None):
        ctx = ctx or {}
        for r in items if isinstance(items, list) else [items]:
            try:
                self._run1(r, ctx)
            except Exception as e:   # 1 つの失敗でほかを止めない
                self._log(f"⚠ 反応でエラー: {e}")
        return None

    def _val(self, r, default=1.0):
        if "from" in r:
            return _remap(self.get(r["from"]), r.get("in", (0, 1)), r.get("out", (0, 1)))
        v = r.get("value", default)
        return self.get(v) if isinstance(v, str) else v

    def _run1(self, r, ctx):
        if callable(r):
            return r(ctx)
        if any(k in r for k in BROWSER_ONLY):
            return None
        if "servo" in r:
            angle = self._val({**r, "value": r.get("angle", r.get("value", 90))}, 90)
            return self.servo(r["servo"], r.get("channel", 0), angle)
        if "digital" in r:
            return self._send(f"digital:{r['digital']}:{r.get('pin', 13)}",
                              lambda o: o.digital(r.get("pin", 13), bool(r.get("on", True))), r["digital"])
        if "send" in r:
            out = r["send"]
            if "line" in r:
                text = str(r["line"]).format(**{k: round(self.get(k), 3) for k in list(self.vars) + list(self.hub.values)})
                return self._send(f"line:{out}:{text}", lambda o: o.send_line(text), out, force=True)
            v = self._val(r)
            return self._send(f"osc:{out}:{r['address']}", lambda o: o.send_osc(r["address"], v), out)
        if "vrchat" in r:
            return self._vrchat(r, ctx)
        if "vts" in r:
            return self._vts(r, ctx)
        if "call" in r:
            fn = self.actions.get(r["call"])
            if not fn:
                raise KeyError(f"関数がありません: {r['call']} / No function registered with rules.action for: {r['call']}")
            return fn(r.get("args", {}), {**ctx, "rules": self, "hub": self.hub})
        if "set" in r:
            return self.set(r["set"], self._val(r))
        if "add" in r:
            d = self._val(r) * (ctx.get("dt", 0) if r.get("per_second") else 1)
            x = self.get(r["add"]) + d
            if "max" in r:
                x = min(x, r["max"])
            if "min" in r:
                x = max(x, r["min"])
            return self.set(r["add"], x)
        if "emit" in r:
            return asyncio.ensure_future(self.hub.emit(r["emit"], source="rules", **(r.get("data") or {})))
        if "wait" in r:
            self.timers.append((time.monotonic() + r["wait"], r.get("then", []), ctx))
            return None
        if "if" in r:
            return self.run(r.get("then", []) if self._cond(r["if"])() else r.get("else", []), ctx)
        return None

    def _vrchat(self, r, ctx):
        out = r["vrchat"]
        if "param" in r:
            name, raw = r["param"], r.get("value", True)
            kind = r.get("type") or ("bool" if isinstance(raw, bool) else "float")
            v = self._val(r, 1.0) if not isinstance(raw, bool) else raw
            v = bool(v) if kind == "bool" else int(round(v)) if kind == "int" else float(v)
            return self._send(f"vrc:{out}:param:{name}", lambda o: o.vrc_param(name, v), out, changed=v)
        if "input" in r:
            name = r["input"]
            v = r.get("value", 1)
            v = self.get(v) if isinstance(v, str) else v
            v = float(v) if isinstance(v, float) else int(v)
            ok = self._send(f"vrc:{out}:input:{name}", lambda o: o.vrc_input(name, v), out, force=True)
            if r.get("pulse"):                  # 押して、少したったら離す(ジャンプなど)
                off = 0.0 if isinstance(v, float) else 0
                self.timers.append((time.monotonic() + float(r["pulse"]),
                                    [lambda c: self._send(f"vrc:{out}:input:{name}", lambda o: o.vrc_input(name, off), out, force=True)],
                                    ctx))
            return ok
        if "chat" in r:
            text = str(r["chat"]).format(**{k: round(self.get(k), 2) for k in list(self.vars) + list(self.hub.values)})[:144]
            return self._send(f"vrc:{out}:chat", lambda o: o.vrc_chat(text), out, force=True)
        return None

    def _vts(self, r, ctx):
        out = r["vts"]
        if "param" in r:
            name = r["param"]
            v = round(float(self._val(r, 1.0)), 3)
            return self._send(f"vts:{out}:param:{name}", lambda o: o.vts_param(name, v), out, changed=v)
        if "hotkey" in r:
            return self._send(f"vts:{out}:hotkey:{r['hotkey']}", lambda o: o.vts_hotkey(r["hotkey"]), out, force=True)
        if "expression" in r:
            on = bool(r.get("active", True))
            return self._send(f"vts:{out}:expr:{r['expression']}", lambda o: o.vts_expression(r["expression"], on), out, force=True)
        return None

    def _apply(self, to, v):
        if callable(to):
            return to(v)
        parts = to.split(":")
        if parts[0] == "servo" and len(parts) >= 3:
            return self.servo(parts[1], parts[2], v)
        if parts[0] == "digital" and len(parts) >= 3:
            on = v >= 0.5
            return self._send(f"digital:{parts[1]}:{parts[2]}", lambda o: o.digital(parts[2], on), parts[1], changed=on)
        if parts[0] == "osc" and len(parts) >= 3:
            addr = ":".join(parts[2:])
            return self._send(f"osc:{parts[1]}:{addr}", lambda o: o.send_osc(addr, v), parts[1], changed=round(v, 3))
        if parts[0] == "vrchat" and len(parts) >= 4:      # vrchat:出力名:param:名前 / vrchat:出力名:input:名前
            out, kind, name = parts[1], parts[2], ":".join(parts[3:])
            fv = round(float(v), 3)
            if kind == "input":
                return self._send(f"vrc:{out}:input:{name}", lambda o: o.vrc_input(name, fv), out, changed=fv)
            return self._send(f"vrc:{out}:param:{name}", lambda o: o.vrc_param(name, fv), out, changed=fv)
        if parts[0] == "vts" and len(parts) >= 4:         # vts:出力名:param:名前
            out, name = parts[1], ":".join(parts[3:])
            fv = round(float(v), 3)
            return self._send(f"vts:{out}:param:{name}", lambda o: o.vts_param(name, fv), out, changed=fv)
        if parts[0] in ("head", "spine", "hips", "grip", "glow", "expression"):
            return None                         # ブラウザ用
        self.set(to, v)

    # ================= 送る =================
    def servo(self, out, channel, angle):
        """サーボの目標を angle 度にする。実際には速さの上限を守って少しずつ送る。"""
        key = f"servo:{out}:{channel}"
        sv = self.servos.setdefault(key, {"out": out, "ch": channel, "pos": None, "target": None, "sent": None, "t": 0.0})
        sv["target"] = float(angle)

    def _max_speed(self, key):
        m = self.safety.get("max_speed")
        return m.get(key) if isinstance(m, dict) else m

    def _move_servos(self, now, dt):
        for key, sv in self.servos.items():
            if sv["target"] is None or self.paused:
                continue
            speed = self._max_speed(key)
            if sv["pos"] is None or not speed:
                sv["pos"] = sv["target"]
            else:
                step = speed * dt
                sv["pos"] += max(-step, min(step, sv["target"] - sv["pos"]))
            if sv["sent"] is not None and abs(sv["pos"] - sv["sent"]) < 0.5:
                continue
            if now - sv["t"] < 1.0 / max(1.0, self.max_rate_hz):
                continue
            if self._send(key, lambda o, sv=sv: o.servo(sv["ch"], sv["pos"]), sv["out"], force=True):
                sv["sent"], sv["t"] = sv["pos"], now

    def _send(self, key, fn, out_name, force=False, changed=None):
        """送る。force でないものは、同じ行き先へ max_rate_hz を超えて送らず、値が変わらなければ送らない。"""
        now = time.monotonic()
        if self.paused:
            return False
        if not force:
            last = self._last_send.get(key)
            if last and now - last[0] < 1.0 / max(1.0, self.max_rate_hz):
                return False
            if changed is not None and last and last[1] == changed:
                return False
        o = self.outputs.get(out_name)
        if o is None:
            self._log(f"⚠ 出力「{out_name}」がありません(outputs に書いてください)")
            return False
        if self._safe(lambda: fn(o)):
            self._last_send[key] = (now, changed)
            self._log(f"→ {key}")
            return True
        return False

    def _safe(self, fn):
        try:
            fn()
            return True
        except Exception as e:
            self._log(f"⚠ 送信エラー: {e}")
            return False

    def _log(self, text):
        self.log.append(f"{time.strftime('%H:%M:%S')} {text}")

    def shutdown(self):
        for o in self.outputs.values():
            self._safe(o.stop)
        for o in self.outputs.values():
            self._safe(o.close)

    def detach(self):
        """止めて、Hub から外す(かんたん起動版で「止める」を押したとき)。"""
        self.shutdown()
        h = self.hub
        for lst in (h.tick_hooks, h.stop_hooks, h._listeners.get("*", [])):
            for fn in (self.update, self.shutdown, self._on_event):
                while fn in lst:
                    lst.remove(fn)
        if h.rules is self:
            h.rules = None

    def status(self):
        conn = {n: {"status": o.status, "error": getattr(o, "error", "")} for n, o in self.outputs.items() if hasattr(o, "status")}
        return {"type": "hardware", "outputs": list(self.outputs), "connections": conn, "dry_run": self.dry_run, "log": list(self.log)[-12:],
                "paused": self.paused, "warnings": [w["message"] for w in getattr(self, "warnings", [])], "servos": {k: round(v["pos"], 1) for k, v in self.servos.items() if v["pos"] is not None},
                "rules": [r["name"] or json.dumps(r["def"].get("when") or r["def"].get("while") or r["def"].get("map"), ensure_ascii=False)
                          for r in self.rules]}


def add_cli(sub, add_common, make_hub):
    def cmd_robot(a):
        hub = make_hub(a)
        try:
            rules = Rules(hub, path=a.rules, dry_run=a.dry_run)
        except FileNotFoundError:
            raise SystemExit(f"[エラー] 設定ファイル {a.rules} が見つかりません / Rules file not found: {a.rules}")
        except (OSError, ImportError) as e:
            raise SystemExit(f"[エラー] ハードにつなげませんでした: {e}\n"
                             f"  Arduino がつながっているか、設定ファイルの outputs のポート名(COM5 など)が合っているかを確かめてください。"
                             f"送る内容を確かめるだけなら --dry-run を付けると、ハードなしで試せます。\n"
                             f"  Could not connect to the hardware. Check the cable and the port name in \"outputs\" "
                             f"(e.g. COM5). Add --dry-run to try without hardware.")
        print(f"[ハード] {a.rules}  出力: {', '.join(rules.outputs) or 'なし'}"
              f"{'(試し: 送らずに表示だけ)' if a.dry_run else ''}")
        hub.run(calibrate=a.calibrate)

    p = sub.add_parser("robot", help="ロボット・Arduino などのハードを動かす")
    add_common(p)
    p.add_argument("--rules", required=True, help="結び付けの設定ファイル(.json)")
    p.add_argument("--dry-run", action="store_true", help="ハードに送らず、送る内容を表示する")
    p.set_defaults(fn=cmd_robot)
