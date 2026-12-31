# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""電極の付き具合と、集中度・リラックス度。"""
from __future__ import annotations

from collections import deque

import numpy as np

from .dsp import band_powers, psd


# ---------------------------------------------------------------- 電極チェック
def channel_quality(x: np.ndarray, fs: float, rail_uv: float = 1e9, emg: bool = False,
                    flat: float = 0.3) -> list[dict]:
    """Rate each channel of the last ~2 s of signal x (channels, n): "good", "poor" or "off" (electrode not touching).
    Returns one dict per channel: {"quality", "std", "line"}.

    直近 2 秒から各チャンネルの状態を判定する。

    - "off":   平ら(信号がない)か、振り切れている → 電極が外れている
    - "poor":  電源ノイズや揺れが大きい → 押さえ直す・肌をふく
    - "good":  OK
    """
    out = []
    f, P = psd(x, fs)
    total = P.sum(axis=1) + 1e-12
    line = P[:, ((f > 47) & (f < 53)) | ((f > 57) & (f < 63))].sum(axis=1)
    df = f[1] - f[0]
    band = np.sqrt(P[:, (f >= 1) & (f <= 45)].sum(axis=1) * df)   # 1〜45Hz のゆれ(直流のずれは無視)
    for i in range(x.shape[0]):
        r = x[i]
        is_flat = float(np.std(r)) < flat
        std = float(band[i]) if not emg else float(np.std(r - r.mean()))
        peak = float(np.max(np.abs(r)))
        ratio = float(line[i] / total[i])
        if is_flat or peak > rail_uv * 0.95 or (not emg and (std > 250 or ratio > 0.6)):
            q = "off"
        elif not emg and (std > 100 or ratio > 0.35):
            q = "poor"
        elif emg and ratio > 0.6:
            q = "poor"
        else:
            q = "good"
        out.append({"quality": q, "std": round(std, 1), "line": round(ratio, 2)})
    return out


# ---------------------------------------------------------------- 集中度・リラックス度
def raw_indices(x: np.ndarray, fs: float) -> tuple[float, float]:
    """集中の指標 log(β/(α+θ)) と、リラックスの指標 log(α/β)。"""
    bp = band_powers(x, fs)
    th, al, be = (float(np.mean(bp[k])) for k in ("theta", "alpha", "beta"))
    return np.log10(be / (al + th + 1e-9) + 1e-9), np.log10(al / (be + 1e-9) + 1e-9)


class MindState:
    """Turns EEG into focus and relax levels (0..1): update(x) -> (focus, relax). Entertainment use, not a diagnosis.

    集中度・リラックス度を 0〜1 で出す。

    キャリブレーション前は直近 60 秒の自分自身と比べ、キャリブレーション後は
    その人の「リラックス時」と「集中時」の幅を基準にします。値は時定数 tau 秒でなめらかにします。
    """

    def __init__(self, fs: float, rate: float, tau: float = 1.2):
        self.fs = fs
        self.alpha = 1 - np.exp(-1 / (rate * tau))
        self.hist = deque(maxlen=int(60 * rate))
        self.calib: dict | None = None
        self.focus = 0.5
        self.relax = 0.5
        self.raw = (0.0, 0.0)

    def _scale(self, v, key):
        if self.calib:
            m, s = self.calib[key]
        elif len(self.hist) >= 20:
            arr = np.array(self.hist)[:, 0 if key == "focus" else 1]
            m, s = float(np.mean(arr)), float(np.std(arr))
        else:
            return 0.5
        z = (v - m) / (s + 1e-6)
        return float(1 / (1 + np.exp(-1.7 * z)))

    def update(self, x: np.ndarray) -> tuple[float, float]:
        fi, ri = raw_indices(x, self.fs)
        self.raw = (fi, ri)
        self.hist.append((fi, ri))
        self.focus += self.alpha * (self._scale(fi, "focus") - self.focus)
        self.relax += self.alpha * (self._scale(ri, "relax") - self.relax)
        return self.focus, self.relax

    def set_calibration(self, relax_samples: list, focus_samples: list):
        """リラックス時と集中時の生指標から基準を作る。"""
        a = np.array(relax_samples + focus_samples)
        if len(a) < 10:
            return None
        self.calib = {"focus": (float(np.mean(a[:, 0])), float(np.std(a[:, 0]) + 1e-3)),
                      "relax": (float(np.mean(a[:, 1])), float(np.std(a[:, 1]) + 1e-3))}
        r, f = np.array(relax_samples), np.array(focus_samples)
        # 集中した時に集中指標がどれだけ上がったか(z で表す)
        sep = float((f[:, 0].mean() - r[:, 0].mean()) / (self.calib["focus"][1]))
        self.calib["separation"] = round(sep, 2)
        return self.calib
