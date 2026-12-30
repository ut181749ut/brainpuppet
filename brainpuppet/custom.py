# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""自作の合図。

合図に名前を付けて、その動きを 5〜10 回と「何もしない状態」を録ると、覚えて検出できるようになります。
似た合図を登録すると「間違えやすい」と警告します。最初から入っている合図とほぼ同じときも知らせます。

    画面: デバッグ画面の「自作の合図」で名前を入れて「録る」
    コマンド: brainpuppet cue add アッパー --reps 8   /  brainpuppet cue list  /  brainpuppet cue delete アッパー

検出したら、その名前のイベントが届きます(値 hub.values[名前] には 0〜1 の正確性)。
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import time

import numpy as np

from .classifier import BrainModel
from .dsp import band_powers, highpass_rms, smooth_lowpass

FEATURE_BANDS = {"theta": (4, 8), "alpha": (8, 13), "beta_low": (13, 20), "beta_high": (20, 30), "gamma": (30, 45)}
BUILTIN = {"blink": "まばたき", "clench": "食いしばり", "eyes_closed": "目を閉じる", "tilt": "頭の傾き",
           "fist_left": "左の拳", "fist_right": "右の拳"}
RESERVED = set(BUILTIN) | {"focus", "relax", "rest", "clench_end", "eyes_open", "tilt_left", "tilt_right", "tilt_center",
                           "fist_left_end", "fist_right_end", "calibration_start", "calibration_end"}
WINDOW = 1.0


def features(hub, seconds=WINDOW):
    """直近 seconds 秒の特徴ベクトル(脳波の帯域・高い周波数・ゆっくりした大きな動き・筋電・傾き)。"""
    fs = hub.source.fs
    x = hub.eeg.last(seconds)
    if x is None:
        return None
    parts = []
    if x.shape[0]:                     # 筋電だけの機材(Arduino の筋電セットなど)では脳波の分はない
        bp = band_powers(x, fs, FEATURE_BANDS, seg_seconds=0.5)   # 短い区間を重ねて平均し、ばらつきを減らす
        parts += [np.log10(np.stack([bp[b] for b in FEATURE_BANDS], axis=1) + 1e-6).ravel(),
                  np.log10(highpass_rms(x, fs, 45, 100) + 1e-6),
                  np.log10(np.ptp(smooth_lowpass(x, fs, 6), axis=1) + 1e-6)]
    if hub.emg is not None and (y := hub.emg.last(seconds)) is not None:
        if getattr(hub.source, "emg_kind", "raw") == "envelope":
            parts.append(np.log10(np.abs(y.mean(axis=1)) + 1e-3))
            parts.append(np.log10(np.ptp(y, axis=1) + 1e-3))
        else:
            parts.append(np.log10(highpass_rms(y, fs, 20, 120) + 1e-6))
    if hub.acc is not None and (a := hub.acc.last(seconds)) is not None:
        g = a.mean(axis=1)
        parts.append(g / (np.linalg.norm(g) + 1e-9) * 3)
    return np.concatenate(parts) if parts else None


class CustomCues:
    def __init__(self, hub, path: str = "custom_cues.json"):
        self.hub = hub
        self.path = path
        self.cues: dict[str, dict] = {}      # name → {label, sensitivity, accuracy, warnings, reps}
        self.data = {"X": [], "y": [], "g": []}   # y: クラス名, g: 何回目の記録か(交差検証用)
        self.model: BrainModel | None = None
        self.state: dict[str, dict] = {}
        self._next = 0.0
        self._rep_id = 0
        self.baseline = None      # ふだんの特徴(ゆっくり追いかける)。ここからの差で学習・検出する
        self._phase = None        # 記録中の段階: None / rest / wait / do
        self.last_result = None
        self.load()
        if hasattr(hub.source, "custom_signature"):      # ダミーでもキーで起こせるように
            for n in self.cues:
                hub.source.custom_signature(n)

    # ---------------- 保存 ----------------
    def load(self):
        if not self.path or not os.path.exists(self.path):
            return
        with open(self.path, encoding="utf-8") as f:
            d = json.load(f)
        self.cues = d.get("cues", {})
        self.data = d.get("data", self.data)
        self._rep_id = max(self.data["g"], default=0) + 1
        if self.cues:
            self._train(report=False)

    def save(self):
        if not self.path:
            return
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"version": 2, "cues": self.cues, "data": self.data}, f, ensure_ascii=False)

    # ---------------- 説明・設定 ----------------
    def describe(self):
        return {n: {"label": c.get("label") or n, "sensitivity": c.get("sensitivity", 0.5), "custom": True,
                    "accuracy": c.get("accuracy"), "warnings": c.get("warnings", []), "reps": c.get("reps"),
                    "available": True, "help": "自作の合図"} for n, c in self.cues.items()}

    def set_param(self, key, value):
        name, _, attr = key.partition(".")
        if name in self.cues and attr == "sensitivity":
            self.cues[name]["sensitivity"] = float(np.clip(float(value), 0, 1))
            self.save()
            return True
        return False

    # ---------------- 記録 ----------------
    async def _prompt(self, step, text, sub, seconds, collect=None, follow=None):
        hub = self.hub
        hub.source.follow(follow)
        if getattr(hub, "verbose", False) or getattr(hub, "say_prompts", False):     # 画面を開いていなくても、ターミナルで合図のタイミングがわかるように
            print(f"\n  {text}  {sub}".rstrip(), flush=True)
        t_end = time.monotonic() + seconds
        while (left := t_end - time.monotonic()) > 0:
            await hub.broadcast({"type": "prompt", "step": step, "text": text, "sub": sub,
                                 "progress": 1 - left / seconds})
            if collect:
                collect()
            await asyncio.sleep(1 / hub.rate)
        hub.source.follow(None)

    def _take(self, label, group, store, builtin_seen=None, after=0.0):
        """after 秒たってから、0.25 秒ごとに 1 窓ずつ集める(窓が前の段階にかからないように)。"""
        last = {"t": 0.0}
        t_start = time.monotonic()

        def f():
            now = time.monotonic()
            if now - t_start < after or now - last["t"] < 0.25:
                return
            last["t"] = now
            v = self._relative()
            if v is not None:
                g = group(now) if callable(group) else group
                store.append((v.tolist(), label, g))
            if builtin_seen is not None and self.hub.cues:
                for k, d in self.hub.cues.detectors.items():
                    if d.available and (d.active or abs(d.value) > 0.5 or (k == "blink" and d.value > 0.5)):
                        builtin_seen.add(k)
        return f

    async def record_rest(self, seconds=10):
        store = []
        t0, base = time.monotonic(), self._rep_id
        self._phase = "rest"
        # 2 秒ごとに別の「回」として扱う(交差検証でふだんの状態が丸ごと抜けないように)
        await self._prompt("cue_rest", "😐 何もしない", "合図と比べるための「ふだんの状態」を録ります。楽にしていてください",
                           seconds, self._take("rest", lambda now: base + int((now - t0) / 2), store), follow="rest")
        self._phase = None
        self._rep_id = base + int(seconds / 2) + 1
        self._add(store, replace="rest")

    def _add(self, store, replace=None):
        if replace:
            keep = [i for i, y in enumerate(self.data["y"]) if y != replace]
            for k in self.data:
                self.data[k] = [self.data[k][i] for i in keep]
        for v, y, g in store:
            self.data["X"].append(v)
            self.data["y"].append(y)
            self.data["g"].append(g)

    async def add(self, name: str, reps: int = 8, label: str | None = None, rest_seconds: float = 10):
        """合図を録って覚える。結果(正解率と警告)を返す。"""
        name = name.strip()
        if not re.fullmatch(r"[\w\-ぁ-んァ-ヶ一-龠ー]+", name or ""):
            return {"ok": False, "error": "名前は文字・数字・_ だけにしてください(空白は使えません)"}
        if name in RESERVED:
            return {"ok": False, "error": f"「{name}」は最初から入っている名前なので使えません"}
        reps = int(np.clip(reps, 3, 15))
        hub = self.hub
        if hub._busy:
            return {"ok": False, "error": "ほかの記録中です"}
        hub._busy = "recording_cue"
        try:
            if hasattr(hub.source, "custom_signature"):
                hub.source.custom_signature(name)        # ダミーは名前ごとに違う信号を出す
            await hub.emit("cue_recording_start", source="system", cue=name)
            await self._prompt("cue_ready", f"「{label or name}」を覚えます",
                               f"合図が出たら {reps} 回、同じ動きをしてください。最初に「何もしない状態」を録ります", 3)
            if "rest" not in self.data["y"]:
                await self.record_rest(rest_seconds)
            store, seen_per_rep = [], []
            for i in range(reps):
                self._phase = "wait"
                # 合図の合間の「何もしない」も、ふだんの状態として使う(時間のずれに強くなる)
                await self._prompt("cue_wait", "準備…", f"{i + 1} / {reps}", 1.8,
                                   self._take("rest", self._rep_id, store, after=1.15) if i > 0 else None)
                seen = set()
                self._phase = "do"
                await self._prompt("cue_do", f"今!「{label or name}」", f"{i + 1} / {reps}", 2.4,
                                   self._take(name, self._rep_id, store, seen, after=0.9), follow="custom:" + name)
                seen_per_rep.append(seen)
                self._rep_id += 1
            self._phase = None
            # 最初から入っている合図とほぼ同じか
            similar = [k for k in BUILTIN if sum(k in s for s in seen_per_rep) >= 0.6 * reps]
            # 覚えられなかったときに元へ戻せるよう、前の状態をとっておく
            before_data = {k: list(v) for k, v in self.data.items()}
            before_cue = self.cues.get(name)
            self._add(store, replace=name)
            self.cues[name] = {"label": label or name, "sensitivity": self.cues.get(name, {}).get("sensitivity", 0.5),
                               "reps": reps, "similar_builtin": similar}
            if not any(y == name for y in self.data["y"]):
                result = {"ok": False, "error": "合図のデータが録れませんでした(信号が届いていないかもしれません)"}
            else:
                result = self._train(report=True, new=name)
            if not result.get("ok"):
                # 中途半端な合図を残さない(残すと、次に起動したとき「覚えている」とみなされてしまう)
                self.data = before_data
                if before_cue is None:
                    self.cues.pop(name, None)
                else:
                    self.cues[name] = before_cue
                if self.cues:
                    self._train(report=False)
                else:
                    self.model = None
                await hub.broadcast({"type": "prompt", "step": "done", "text": "", "progress": 1})
                await hub.broadcast({"type": "cue_result", **result})
                await hub.emit("cue_recording_end", source="system", cue=name)
                return result
            self.save()
            await hub.broadcast({"type": "prompt", "step": "done", "text": "", "progress": 1})
            await hub.broadcast({"type": "cue_result", **result})
            await hub.broadcast({"type": "cues", "cues": hub.cues.describe()})
            await hub.emit("cue_recording_end", source="system", cue=name)
            return result
        finally:
            self._phase = None
            hub.source.follow(None)
            hub._busy = None

    @staticmethod
    def _change(X, y, g, k):
        """合図 k のときの、同じ回の「何もしない」からの変わり方の平均"""
        diffs = []
        for gg in np.unique(g[y == k]):
            rest = X[(y == 0) & (g == gg)]
            if len(rest):
                diffs.append(X[(y == k) & (g == gg)].mean(axis=0) - rest.mean(axis=0))
        if diffs:
            return np.mean(diffs, axis=0)
        return X[y == k].mean(axis=0) - X[y == 0].mean(axis=0)

    def delete(self, name):
        if name not in self.cues:
            return False
        del self.cues[name]
        self._add([], replace=name)
        if self.cues:
            self._train(report=False)
        else:
            self.model = None
        self.save()
        return True

    # ---------------- 学習・評価 ----------------
    def _train(self, report=True, new=None):
        names = sorted(self.cues)
        classes = ["rest"] + names
        X = np.array(self.data["X"], float)
        y_names = np.array(self.data["y"])
        g = np.array(self.data["g"])
        keep = np.isin(y_names, classes)
        X, y_names, g = X[keep], y_names[keep], g[keep]
        if len(X) == 0 or len(set(y_names)) < 2 or set(y_names) != set(classes):   # データのない合図(や「何もしない」)がある
            self.model = None
            return {"ok": False, "error": "データが足りません"}
        y = np.array([classes.index(c) for c in y_names])
        m = BrainModel(classes, WINDOW, shrink=0.3)
        cv = m.cross_validate(X, y, g) if report or any("accuracy" not in self.cues[n] for n in names) else None
        m.fit(X, y)
        self.model = m
        if cv is None:
            return {"ok": True}
        conf = np.array(cv.confusion, float)
        rates = conf / np.maximum(conf.sum(axis=1, keepdims=True), 1)
        for i, n in enumerate(names, start=1):
            c = self.cues[n]
            c["accuracy"] = round(float(rates[i, i]), 2)
            warns = []
            for j, other in enumerate(classes):
                if j == i:
                    continue
                mix = max(rates[i, j], rates[j, i])
                if other == "rest" and rates[i, j] >= 0.3:
                    warns.append(f"ふだんの状態と区別しにくいです({rates[i, j] * 100:.0f}% を見逃し)")
                elif other != "rest" and mix >= 0.2:
                    warns.append(f"「{self.cues[other].get('label', other)}」と間違えやすいです({mix * 100:.0f}%)")
            # 「ふだん」からの変わり方が似ているか(向きの近さ)。
            # 合図ごとに録った時間が違うので、同じ回の「何もしない」との差で比べる(時間がたって状態が変わっても似ていると分かる)
            mi = self._change(X, y, g, i)
            for j, other in enumerate(classes[1:], start=1):
                if j == i or any(f"「{self.cues[other].get('label', other)}」" in w for w in warns):
                    continue
                mj = self._change(X, y, g, j)
                cos = float(mi @ mj / (np.linalg.norm(mi) * np.linalg.norm(mj) + 1e-9))
                ratio = float(np.linalg.norm(mi) / (np.linalg.norm(mj) + 1e-9))
                if cos > 0.7 and 0.6 < ratio < 1.6:             # 録るたびの揺れで、同じ動きでも 0.8 前後になる
                    warns.append(f"「{self.cues[other].get('label', other)}」と動きがよく似ています(似ている度 {cos * 100:.0f}%)")
            for k in c.get("similar_builtin", []):
                warns.append(f"最初から入っている「{BUILTIN[k]}」とほぼ同じ動きです(そちらを使えば録らなくて済みます)")
            c["warnings"] = warns
        result = {"ok": True, "cue": new, "trial_accuracy": round(cv.trial_accuracy, 2), "classes": classes,
                  "confusion": cv.confusion, "cues": {n: {"accuracy": self.cues[n]["accuracy"],
                                                          "warnings": self.cues[n]["warnings"]} for n in names}}
        self.last_result = result
        return result

    # ---------------- 検出 ----------------
    def _relative(self):
        v = features(self.hub)
        if v is None:
            return None
        if self.baseline is None or self.baseline.shape != v.shape:
            self.baseline = v.copy()
        return v - self.baseline

    async def update(self, now, busy):
        if now < self._next:
            return
        self._next = now + 0.1
        v = features(self.hub)
        if v is None:
            return
        if self.baseline is None or self.baseline.shape != v.shape:
            self.baseline = v.copy()
        # ふだんの特徴をゆっくり追いかける(合図をしている最中は止める)
        doing = self._phase == "do" or any(st.get("p", 0) > 0.3 for st in self.state.values())
        if not doing:
            self.baseline += (v - self.baseline) * 0.01          # 時定数 約 10 秒
        if self.model is None or busy:
            return
        p = self.model.proba_from_features(v - self.baseline)[0]
        for i, name in enumerate(self.model.classes[1:], start=1):
            c = self.cues.get(name)
            if not c:
                continue
            st = self.state.setdefault(name, {"streak": 0, "armed": True, "last": 0.0, "p": 0.0})
            st["p"] = 0.6 * st["p"] + 0.4 * float(p[i])
            self.hub.values[name] = st["p"]
            thr = 0.9 - 0.4 * c.get("sensitivity", 0.5)
            st["streak"] = st["streak"] + 1 if p[i] > thr else 0
            if st["armed"] and st["streak"] >= 3 and now - st["last"] > 0.8:
                st["armed"], st["last"] = False, now
                await self.hub.emit(name, source="custom", probability=round(float(p[i]), 2))
            elif not st["armed"] and p[i] < thr * 0.6:
                st["armed"] = True

    async def handle(self, msg):
        cmd = msg.get("cmd")
        if cmd == "cue_add":
            r = await self.add(msg.get("name", ""), int(msg.get("reps", 8)), msg.get("label"))
            if not r.get("ok"):
                await self.hub.broadcast({"type": "cue_result", **r})
        elif cmd == "cue_delete":
            self.delete(msg.get("name", ""))
            await self.hub.broadcast({"type": "cues", "cues": self.hub.cues.describe()})
        elif cmd == "cue_rest":
            self.hub._busy = "recording_cue"
            try:
                await self.record_rest()
                self._train(report=False)
                self.save()
            finally:
                self.hub._busy = None
                await self.hub.broadcast({"type": "prompt", "step": "done", "text": "", "progress": 1})


def add_cli(sub, add_common, make_hub):
    def cmd_cue(a):
        if a.action == "list":
            path = a.cues_file
            if not os.path.exists(path):
                print("まだ自作の合図はありません")
                return
            d = json.load(open(path, encoding="utf-8"))
            for n, c in d.get("cues", {}).items():
                acc = c.get("accuracy")
                print(f"{n:16s} 録った回数 {c.get('reps')}  正解率 {'-' if acc is None else f'{acc * 100:.0f}%'}")
                for w in c.get("warnings", []):
                    print(f"    ⚠ {w}")
            return
        if a.action == "delete":
            hub = make_hub(a)
            print("消しました" if hub.custom.delete(a.name) else "その名前の合図はありません")
            return
        hub = make_hub(a)

        async def job():
            task = asyncio.ensure_future(hub.run_async())
            while hub.eeg.last(2.0) is None:
                await asyncio.sleep(0.2)
            await asyncio.sleep(2)
            r = await hub.custom.add(a.name, a.reps, a.label)
            hub.stop()
            await task
            return r
        r = asyncio.run(job())
        if not r.get("ok"):
            print("\n[エラー]", r.get("error"))
            return
        c = r["cues"][a.name]
        print(f"\n[覚えました] {a.name}  正解率 {c['accuracy'] * 100:.0f}%")
        for w in c["warnings"]:
            print("  ⚠", w)

    p = sub.add_parser("cue", help="自作の合図を録る・一覧・消す")
    p.add_argument("action", choices=["add", "list", "delete"])
    p.add_argument("name", nargs="?", default="")
    p.add_argument("--reps", type=int, default=8, help="録る回数(5〜10 がおすすめ)")
    p.add_argument("--label", default=None, help="画面に出す名前")
    add_common(p)
    p.set_defaults(fn=cmd_cue)
