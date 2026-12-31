# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""自分の脳波で「開く/閉じる」などを判定するモデル(縮小推定つき線形判別分析)。

精度は「試行単位の交差検証(leave-one-trial-out)」で測ります。
同じ試行の窓を学習とテストに混ぜないので、精度を盛らずに正直な値が出ます。
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

import numpy as np

from .dsp import TRAIN_BANDS, band_vector


@dataclass
class CVResult:
    window_accuracy: float      # 窓(0.5 秒刻み)単位の正解率
    trial_accuracy: float       # 試行単位(窓の多数決)の正解率
    chance: float               # 当てずっぽうの正解率
    chance_upper: float         # これを超えれば「偶然ではない」目安(95%)
    n_trials: int
    confusion: list             # [正解][予測] の試行数

    @property
    def meaningful(self) -> bool:
        return self.trial_accuracy > self.chance_upper

    def summary(self, classes) -> str:
        lines = [
            f"試行単位の正解率: {self.trial_accuracy * 100:.0f}%  ({self.n_trials} 試行)",
            f"窓単位の正解率:   {self.window_accuracy * 100:.0f}%",
            f"当てずっぽう:     {self.chance * 100:.0f}%  (偶然の上限の目安 {self.chance_upper * 100:.0f}%)",
            "判定: " + ("偶然より明らかに当たっています" if self.meaningful
                       else "まだ偶然と区別できません。試行を増やすか、イメージの仕方を変えてみてください"),
            "混同行列(行=正解, 列=予測): " + ", ".join(classes),
        ]
        lines += ["  " + c.ljust(8) + " ".join(f"{v:3d}" for v in row)
                  for c, row in zip(classes, self.confusion)]
        return "\n".join(lines)


def chance_upper(n: int, chance: float, alpha: float = 0.05) -> float:
    """当てずっぽうでも出うる正解率の上限。これを「超えた」ら偶然ではない(片側 5%)。

    二項分布で正確に数える。試行が少ないとき、正規分布での近似は甘くなる
    (2 択・10 回なら近似は 76% だが、本当は 9 回当てて初めて p<0.05。Müller-Putz ら 2008)。
    返すのは (k-1)/n。k は「偶然で k 回以上当たる確率が alpha 以下」になる最小の回数。
    どうやっても alpha 以下にならない(試行が少なすぎる)ときは 1.0 を返す=「偶然ではない」とは言えない。
    """
    if n <= 0:
        return 1.0
    tail = 0.0
    for k in range(n, -1, -1):                   # P(X >= k) を上から足していく
        tail += math.comb(n, k) * chance ** k * (1 - chance) ** (n - k)
        if tail > alpha:
            return k / n                         # k 回では足りない → k 回を「超える」必要がある
    return 0.0


class BrainModel:
    def __init__(self, classes, window: float = 2.0, bands: dict = TRAIN_BANDS, shrink: float = 0.2):
        self.classes = list(classes)
        self.window = window
        self.bands = dict(bands)
        self.shrink = shrink
        self.mean = self.std = self.W = self.b = None
        self.cv: CVResult | None = None

    # ---- 学習 ----
    def fit(self, X: np.ndarray, y: np.ndarray) -> "BrainModel":
        X = np.asarray(X, float)
        y = np.asarray(y)
        self.mean = X.mean(axis=0)
        self.std = X.std(axis=0) + 1e-9
        Z = (X - self.mean) / self.std
        K, d = len(self.classes), Z.shape[1]
        empty = [str(self.classes[k]) for k in range(K) if not np.any(y == k)]
        if empty:
            # 平均が NaN になって、気づかないまま全部の判定が壊れるのを防ぐ
            raise ValueError("学習データがないクラスがあります: " + ", ".join(empty)
                             + " / These classes have no training data: " + ", ".join(empty))
        mus = np.stack([Z[y == k].mean(axis=0) for k in range(K)])
        resid = Z - mus[y]
        S = resid.T @ resid / max(1, len(Z) - K)
        S = (1 - self.shrink) * S + self.shrink * np.trace(S) / d * np.eye(d)
        Si = np.linalg.pinv(S)
        self.W = mus @ Si
        self.b = -0.5 * np.einsum("kd,kd->k", self.W, mus)
        return self

    def decision(self, X):
        Z = (np.atleast_2d(X) - self.mean) / self.std
        return Z @ self.W.T + self.b

    def proba_from_features(self, X):
        g = self.decision(X)
        g = g - g.max(axis=1, keepdims=True)
        e = np.exp(g)
        return e / e.sum(axis=1, keepdims=True)

    def predict_proba(self, x: np.ndarray, fs: float) -> np.ndarray:
        """生データ (ch, n) から各クラスの確率。"""
        return self.proba_from_features(band_vector(x, fs, self.bands))[0]

    # ---- 評価 ----
    def cross_validate(self, X, y, groups) -> CVResult:
        X, y, groups = np.asarray(X, float), np.asarray(y), np.asarray(groups)
        K = len(self.classes)
        win_ok = []
        conf = np.zeros((K, K), int)
        for g in np.unique(groups):
            test = groups == g
            if len(np.unique(y[~test])) < K:
                # この回を抜くと学習できないクラスがある(その合図が 1 回しか録れていない)→ はずれとして数える
                win_ok += [False] * int(test.sum())
                conf[y[test][0], (y[test][0] + 1) % K] += 1
                continue
            m = BrainModel(self.classes, self.window, self.bands, self.shrink).fit(X[~test], y[~test])
            pred = m.decision(X[test]).argmax(axis=1)
            win_ok += list(pred == y[test])
            vote = np.bincount(pred, minlength=K).argmax()
            conf[y[test][0], vote] += 1
        n = int(conf.sum())
        chance = 1 / K
        self.cv = CVResult(float(np.mean(win_ok)), float(np.trace(conf) / max(1, n)),
                           chance, chance_upper(n, chance), n, conf.tolist())
        return self.cv

    # ---- 保存 ----
    def save(self, path):
        data = {"classes": self.classes, "window": self.window, "bands": self.bands,
                "shrink": self.shrink, "mean": self.mean.tolist(), "std": self.std.tolist(),
                "W": self.W.tolist(), "b": self.b.tolist(),
                "cv": None if self.cv is None else self.cv.__dict__}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)

    @classmethod
    def load(cls, path) -> "BrainModel":
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        m = cls(d["classes"], d["window"], {k: tuple(v) for k, v in d["bands"].items()}, d["shrink"])
        m.mean, m.std = np.array(d["mean"]), np.array(d["std"])
        m.W, m.b = np.array(d["W"]), np.array(d["b"])
        if d.get("cv"):
            m.cv = CVResult(**d["cv"])
        return m


def windows_from_trial(x: np.ndarray, fs: float, window: float = 2.0, step: float = 0.5,
                       skip: float = 0.5, bands: dict = TRAIN_BANDS) -> np.ndarray:
    """1 試行の生データを、少しずつずらした窓に切って特徴ベクトルにする。"""
    n = int(window * fs)
    out = []
    s = int(skip * fs)
    while s + n <= x.shape[1]:
        out.append(band_vector(x[:, s:s + n], fs, bands))
        s += int(step * fs)
    return np.array(out)
