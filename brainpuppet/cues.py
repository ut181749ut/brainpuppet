# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""最初から入っている合図(まばたき・食いしばり・目を閉じる・頭の傾き・拳を握る)。

どの検出器も「その人のふだんの値」と比べて判定します。ふだんの値は
キャリブレーションで測るか、まだなら直近の値から自動で推定します。
感度 (sensitivity) は 0〜1。大きいほど小さな動きでも反応します(誤検出も増えます)。

イベント名:
    blink
    clench / clench_end
    eyes_closed(2 秒閉じたら)/ eyes_open
    tilt_left / tilt_right / tilt_center
    fist_left / fist_left_end / fist_right / fist_right_end
値(0〜1, tilt だけ -1〜1。左が +):
    blink, clench, eyes_closed, tilt, fist_left, fist_right
"""
from __future__ import annotations

import time
from collections import deque

import numpy as np

from .dsp import band_powers, highpass_rms, smooth_lowpass


def _pick(names, keys):
    idx = [i for i, n in enumerate(names) if any(n.upper().startswith(k) for k in keys)]
    return idx or list(range(len(names)))


# 合図が使えないときの説明(つないだ機材に、その信号がない)
NEEDS_TEXT = {
    "eeg": "頭に付ける電極(脳波計)が必要です",
    "emg": "腕に貼る筋電センサーが必要です",
    "accel": "傾きセンサー(Muse・Cyton などに内蔵)が必要です",
}


class Detector:
    name = ""
    label = ""
    help = ""
    needs = "eeg"

    def __init__(self, engine):
        self.e = engine
        self.sensitivity = 0.5
        self.enabled = True
        self.active = False
        self.value = 0.0
        self.base = deque(maxlen=600)    # ふだんの値の履歴(反応していない時)
        self.calib: dict = {}

    @property
    def available(self):
        return len(self.e.hub.source.eeg_names) > 0

    def describe(self):
        d = {"label": self.label, "sensitivity": self.sensitivity, "enabled": self.enabled,
             "available": self.available, "needs": self.needs, "help": self.help}
        if not d["available"]:
            d["reason"] = NEEDS_TEXT.get(self.needs, "")
        return d

    def baseline(self, default):
        if "base" in self.calib:
            return self.calib["base"]
        return float(np.median(self.base)) if len(self.base) > 20 else default

    def update(self, now) -> list:
        return []


class Blink(Detector):
    name, label = "blink", "まばたき"
    help = "おでこの電極に出る大きな山を見ます"

    def __init__(self, e):
        super().__init__(e)
        self.idx = _pick(e.hub.source.eeg_names, ("AF", "FP", "F"))
        self.last = 0.0

    def update(self, now):
        x = self.e.hub.eeg.last(4.0)
        self.value *= 0.75
        if x is None:
            return []
        fs = self.e.hub.source.fs
        lp = smooth_lowpass(x[self.idx], fs, 8)
        med = np.median(lp, axis=1, keepdims=True)
        mad = np.median(np.abs(lp - med), axis=1) * 1.4826 + 1e-6
        recent = lp[:, -int(0.12 * fs):] - med
        score = float(np.mean(np.max(recent, axis=1) / mad))   # 前頭のチャンネルで同じ向きに大きい
        thr = 12 - 8 * self.sensitivity
        out = []
        if not self.active and score > thr and now - self.last > 0.3:
            self.active, self.last, self.value = True, now, 1.0
            out.append(("blink", {"strength": round(score / thr, 2)}))
        elif self.active and score < thr * 0.5:
            self.active = False
        return out


class Clench(Detector):
    name, label = "clench", "食いしばり"
    help = "こめかみ・耳の後ろの電極に出る筋肉の信号(30Hz 以上)を見ます"

    def __init__(self, e):
        super().__init__(e)
        self.idx = _pick(e.hub.source.eeg_names, ("TP", "T", "FT"))
        self.ratio = 1.0

    def feature(self):
        x = self.e.hub.eeg.last(0.25)
        if x is None:
            return None
        return float(np.mean(highpass_rms(x[self.idx], self.e.hub.source.fs, 30, 100)))

    def update(self, now):
        v = self.feature()
        if v is None:
            return []
        base = self.baseline(v)
        self.ratio = v / (base + 1e-6)
        thr = 2 + 6 * (1 - self.sensitivity)
        self.value = float(np.clip((self.ratio - 1) / (thr * 1.5 - 1), 0, 1))
        out = []
        if not self.active and self.ratio > thr:
            self.active = True
            out.append(("clench", {"strength": round(self.ratio / thr, 2)}))
        elif self.active and self.ratio < thr * 0.6:
            self.active = False
            out.append(("clench_end", {}))
        if not self.active and self.ratio < thr * 0.5:
            self.base.append(v)
        return out


class EyesClosed(Detector):
    name, label = "eyes_closed", "目を閉じる(2秒)"
    help = "目を閉じると増える α 波(8〜13Hz)を見ます"

    def __init__(self, e):
        super().__init__(e)
        self.idx = _pick(e.hub.source.eeg_names, ("TP", "O", "P", "T"))
        self.since = None
        self.closed = False

    def feature(self):
        x = self.e.hub.eeg.last(1.0)
        if x is None:
            return None
        bp = band_powers(x[self.idx], self.e.hub.source.fs, {"a": (8, 13)})
        return float(np.mean(bp["a"]))

    def update(self, now):
        v = self.feature()
        if v is None:
            return []
        base = self.baseline(v)
        ratio = v / (base + 1e-9)
        thr = 1.4 + 1.6 * (1 - self.sensitivity)
        out = []
        blink_recent = now - self.e.detectors["blink"].last < 0.4
        if ratio > thr and not blink_recent:
            self.since = self.since or now
        elif ratio < thr * 0.75:
            self.since = None
            if self.closed:
                self.closed = False
                out.append(("eyes_open", {}))
        held = (now - self.since) if self.since else 0.0
        self.value = float(min(1.0, held / 2.0))
        if not self.closed and held >= 2.0:
            self.closed = True
            out.append(("eyes_closed", {"seconds": round(held, 1)}))
        if not self.since and ratio < thr * 0.6:
            self.base.append(v)
        return out


class Tilt(Detector):
    name, label = "tilt", "頭を左右に傾ける"
    help = "傾きセンサー(Cyton など)で重力の向きを見ます"
    needs = "accel"

    def __init__(self, e):
        super().__init__(e)
        self.side = 0
        self.angle = 0.0

    @property
    def available(self):
        return self.e.hub.acc is not None

    def update(self, now):
        a = self.e.hub.acc.last(0.1) if self.e.hub.acc is not None else None
        if a is None:
            return []
        g = a.mean(axis=1)
        g = g / (np.linalg.norm(g) + 1e-9)
        g0 = np.array(self.calib.get("g0", self._auto_g0(g)))
        left = np.array(self.calib.get("left", [1.0, 0.0, 0.0]))
        left = left - g0 * (left @ g0)
        left /= np.linalg.norm(left) + 1e-9
        self.angle = float(np.degrees(np.arctan2(g @ left, g @ g0)))
        self.value = float(np.clip(self.angle / 30, -1, 1))
        thr = 8 + 16 * (1 - self.sensitivity)
        out = []
        side = 1 if self.angle > thr else -1 if self.angle < -thr else self.side
        if self.side != 0 and abs(self.angle) < thr * 0.5:
            side = 0
        if side != self.side:
            self.side = side
            out.append(({1: "tilt_left", -1: "tilt_right", 0: "tilt_center"}[side],
                        {"angle": round(self.angle, 1)}))
        return out

    def _auto_g0(self, g):
        # キャリブレーション前: 傾いていない時のゆっくりした平均を「まっすぐ」とみなす
        if not hasattr(self, "_g0"):
            self._g0 = g.copy()
        if self.side == 0:
            self._g0 = 0.995 * self._g0 + 0.005 * g
        return self._g0 / np.linalg.norm(self._g0)


class Fist(Detector):
    needs = "emg"

    def __init__(self, e, ch, side):
        super().__init__(e)
        self.ch, self.side = ch, side
        self.name = f"fist_{side}"
        self.label = {"left": "左の拳を握る", "right": "右の拳を握る"}[side]
        self.help = "前腕の筋電(20Hz 以上)を見ます"
        self.thr_value = None

    @property
    def available(self):
        return self.e.hub.emg is not None and self.e.hub.emg.channels > self.ch

    FEAT = 2   # 拳の特徴量の版。保存した調整の値がちがう版で測ったものなら使わない

    def silent(self, sec=1.0):
        """この腕の値がずっと同じ(センサーをつないでいない。Arduino の RIGHT_ARM=false など)。"""
        y = self.e.hub.emg.last(sec) if self.available else None
        return y is not None and y.shape[1] > 10 and float(np.ptp(y[self.ch])) == 0.0

    def feature(self):
        y = self.e.hub.emg.last(0.15) if self.available else None
        if y is None:
            return None
        if getattr(self.e.hub.source, "emg_kind", "raw") == "envelope":
            # センサー側でならした値(Grove EMG、MyoWare の ENV)。力を抜いても 0 にならない。
            # 「ふだんの高さ」からのずれの大きさ(二乗平均)を見る。こうすると
            #   ・握ると高さが上がるセンサー
            #   ・握ると高さのまわりで揺れが大きくなるセンサー
            # のどちらでも、握っているあいだ値が高いままになる。
            x = y[self.ch]
            level = getattr(self, "_level", None)
            if level is None:
                level = float(np.median(x))
            return float(np.sqrt(np.mean((x - level) ** 2))) + 1e-3
        return float(highpass_rms(y[[self.ch]], self.e.hub.source.fs, 20, 120)[0])

    def _track_level(self):
        """ふだんの高さを、握っていないあいだだけ少しずつ合わせる。"""
        y = self.e.hub.emg.last(0.15)
        if y is None or self.active:
            return
        m = float(np.median(y[self.ch]))
        lv = getattr(self, "_level", None)
        self._level = m if lv is None else 0.97 * lv + 0.03 * m

    def update(self, now):
        v = self.feature()
        if v is None:
            return []
        kind = getattr(self.e.hub.source, "emg_kind", "raw")
        if kind == "envelope":
            self._track_level()
            if self.calib and self.calib.get("feat") != self.FEAT:
                self.calib = {}       # 古い版で測った調整の値(物差しがちがう)
        if kind != getattr(self, "_kind", kind):
            # 途中で信号の種類が分かった(Arduino の名乗りは数秒おき)。
            # 前の種類で覚えた「ふだんの値」は物差しが違うので捨てる。
            # (保存してある調整の値は名乗りのあとの物差しで測ったものなので残す)
            self.base.clear()
            self._level = None
            out = [(self.name + "_end", {})] if self.active else []
            self.active, self.value = False, 0.0
            self._kind = kind
            return out
        self._kind = kind
        if kind == "envelope":
            return self._update_envelope(v)
        base = self.baseline(v)
        top = self.calib.get("max")
        ratio = v / (base + 1e-6)
        thr = 2 + 5 * (1 - self.sensitivity)
        self.value = float(np.clip((v - base) / (top - base), 0, 1)) if top and top > base * 1.5 \
            else float(np.clip((ratio - 1) / (thr * 3), 0, 1))
        # 「握った」と判定される高さを、value と同じ 0〜1 の物差しで(ランチャーのメーターの線)
        self.thr_value = float(np.clip((thr - 1) * base / (top - base), 0, 1)) if top and top > base * 1.5 \
            else float((thr - 1) / (thr * 3))
        out = []
        if not self.active and ratio > thr:
            self.active = True
            out.append((self.name, {"strength": round(self.value, 2)}))
        elif self.active and ratio < thr * 0.6:
            self.active = False
            out.append((self.name + "_end", {}))
        if not self.active and ratio < thr * 0.5:
            self.base.append(v)
        return out

    def _update_envelope(self, v):
        """力の大きさにならした出力(Grove EMG、MyoWare の ENV)用。

        こうしたセンサーは力を抜いていても 0 にならない(Grove は約 1.5V = 307)ので、
        「ふだんの何倍か」ではなく「ふだんの揺れの何倍、上がったか」で見る。
        """
        base = self.baseline(v)
        hist = np.asarray(self.base) if len(self.base) > 20 else None
        spread = 1.4826 * float(np.median(np.abs(hist - np.median(hist)))) if hist is not None else 0.0
        spread = max(spread, 4.0)              # 細かすぎる揺れは見ない(Grove 実機: 力を抜いて ±8、握って +30〜90)
        score = (v - base) / spread
        thr = 3 + 8 * (1 - self.sensitivity)  # 感度 0.5 で、ふだんの揺れの 7 倍
        top = self.calib.get("max")
        self.value = float(np.clip((v - base) / (top - base), 0, 1)) if top and top > base + 3 * spread \
            else float(np.clip(score / (thr * 3), 0, 1))
        self.thr_value = float(np.clip(thr * spread / (top - base), 0, 1)) if top and top > base + 3 * spread else 1 / 3
        out = []
        if not self.active and score > thr:
            self.active = True
            out.append((self.name, {"strength": round(self.value, 2)}))
        elif self.active and score < thr * 0.6:
            self.active = False
            out.append((self.name + "_end", {}))
        if not self.active and score < thr * 0.5:
            self.base.append(v)
        return out


class CueEngine:
    def __init__(self, hub):
        self.hub = hub
        ds = [Blink(self), Clench(self), EyesClosed(self), Tilt(self)]
        for i, side in enumerate(("left", "right")):
            ds.append(Fist(self, i, side))
        self.detectors = {d.name: d for d in ds}
        self._rest: dict[str, list] = {}
        self._step_data: dict[str, list] = {}
        self.extra = []          # 自作の合図(段階 6)が入る
        self._announced: set[str] = set()

    _ENDS = {"clench_end": "clench", "fist_left_end": "fist_left", "fist_right_end": "fist_right",
             "eyes_open": "eyes_closed", "tilt_center": "tilt"}

    def _should_emit(self, name):
        """始まりを知らせていない「終わり」は送らない(キャリブレーション中に始まった場合など)。"""
        if name in self._ENDS:
            key = self._ENDS[name]
            if key not in self._announced:
                return False
            self._announced.discard(key)
            return True
        if name in ("tilt_left", "tilt_right"):
            self._announced.add("tilt")
        elif name in self.detectors and name != "blink":
            self._announced.add(name)
        return True

    # ---- 設定 ----
    def describe(self):
        d = {k: v.describe() for k, v in self.detectors.items()}
        for x in self.extra:
            d.update(x.describe())
        for name in getattr(self.hub, "external_cues", {}):     # 外から届いた合図(将来の BCI、別のアプリ)
            d.setdefault(name, {"label": name, "available": True, "external": True, "enabled": True,
                                "help": "外のアプリや機材から届いた合図"})
        return d

    def set_param(self, key, value):
        name, _, attr = key.partition(".")
        target = self.detectors.get(name)
        if target is None:
            for x in self.extra:
                if hasattr(x, "set_param") and x.set_param(key, value):
                    return
            return
        if attr == "sensitivity":
            target.sensitivity = float(np.clip(float(value), 0, 1))
        elif attr == "enabled":
            target.enabled = bool(value)

    # ---- 毎フレーム ----
    async def update(self):
        now = time.monotonic()
        busy = self.hub._busy is not None
        for d in self.detectors.values():
            if not d.available:
                continue
            events = d.update(now)
            if d.name == "tilt":
                self.hub.values["tilt"] = d.value
            else:
                self.hub.values[d.name] = d.value
            if d.enabled and not busy:
                for name, data in events:
                    if self._should_emit(name):
                        await self.hub.emit(name, **data)
        for x in self.extra:
            await x.update(now, busy)

    async def handle(self, msg):
        for x in self.extra:
            if hasattr(x, "handle"):
                await x.handle(msg)

    # ---- キャリブレーション ----
    def begin_rest(self):
        self._rest = {"blink": [], "clench": [], "eyes_closed": [], "fist_left": [], "fist_right": [], "g": []}

    def collect_rest(self):
        d = self.detectors
        for k in ("clench", "eyes_closed", "fist_left", "fist_right"):
            if d[k].available and (v := d[k].feature()) is not None:
                self._rest[k].append(v)
        if self.hub.acc is not None and (a := self.hub.acc.last(0.1)) is not None:
            self._rest["g"].append(a.mean(axis=1))

    def end_rest(self):
        d = self.detectors
        for k in ("clench", "eyes_closed", "fist_left", "fist_right"):
            vals = self._rest.get(k) or []
            if len(vals) > 10:
                d[k].calib["base"] = float(np.median(vals))
                if k.startswith("fist_"):
                    d[k].calib["feat"] = Fist.FEAT
        if len(self._rest.get("g", [])) > 5:
            g0 = np.mean(self._rest["g"], axis=0)
            d["tilt"].calib["g0"] = (g0 / np.linalg.norm(g0)).tolist()

    def calibration_steps(self):
        steps = []
        if self.detectors["tilt"].available:
            steps.append(("tilt_left", "↖ 頭を左に傾ける", "ゆっくり左に傾けて、そのまま止めてください", 4))
        for side, jp in (("left", "左"), ("right", "右")):
            f = self.detectors[f"fist_{side}"]
            if f.available and not f.silent():   # センサーをつないでいない腕は聞かない
                steps.append((f"fist_{side}", f"✊ {jp}の拳を握る", f"{jp}手をぎゅっと握って、そのまま", 3))
        return steps

    def begin_step(self, step):
        self._step_data[step] = []

    def collect_step(self, step):
        if step == "tilt_left" and (a := self.hub.acc.last(0.1)) is not None:
            self._step_data[step].append(a.mean(axis=1))
        elif step.startswith("fist_") and (v := self.detectors[step].feature()) is not None:
            self._step_data[step].append(v)

    def end_step(self, step):
        data = self._step_data.get(step) or []
        if len(data) < 5:
            return
        if step == "tilt_left":
            g = np.mean(data[len(data) // 2:], axis=0)   # 傾け終わった後半
            g = g / np.linalg.norm(g)
            t = self.detectors["tilt"]
            g0 = np.array(t.calib.get("g0", [0, 0, 1.0]))
            left = g - g0 * (g @ g0)
            if np.linalg.norm(left) > 0.05:
                t.calib["left"] = (left / np.linalg.norm(left)).tolist()
        elif step.startswith("fist_"):
            self.detectors[step].calib["max"] = float(np.percentile(data, 80))
            self.detectors[step].calib["feat"] = Fist.FEAT

    def calibration_result(self):
        return {k: d.calib for k, d in self.detectors.items() if d.calib}

    def load_calibration(self, data):
        for k, c in data.items():
            if k in self.detectors:
                self.detectors[k].calib = dict(c)
