# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""信号処理の小道具(numpy だけで動く)。"""
from __future__ import annotations

import numpy as np

BANDS = {"delta": (1, 4), "theta": (4, 8), "alpha": (8, 13), "beta": (13, 30), "gamma": (30, 45)}


def psd(x: np.ndarray, fs: float, seg_seconds: float = 1.0):
    """Welch 法のパワースペクトル。x: (ch, n) → (freqs, P[ch, f]) [µV²/Hz]"""
    x = np.atleast_2d(np.asarray(x, float))
    n = x.shape[1]
    seg = min(n, max(16, int(fs * seg_seconds)))
    step = max(1, seg // 2)
    win = np.hanning(seg)
    scale = 1.0 / (fs * (win ** 2).sum())
    acc, count = None, 0
    for s in range(0, n - seg + 1, step):
        part = x[:, s:s + seg]
        part = part - part.mean(axis=1, keepdims=True)
        spec = np.abs(np.fft.rfft(part * win, axis=1)) ** 2 * scale
        acc = spec if acc is None else acc + spec
        count += 1
    P = acc / count
    P[:, 1:-1] *= 2
    return np.fft.rfftfreq(seg, 1 / fs), P


def band_powers(x: np.ndarray, fs: float, bands: dict = BANDS, seg_seconds: float = 1.0) -> dict:
    """Power per frequency band and channel [µV²]: {"theta": array, "alpha": ..., ...}. 各帯域のパワー(チャンネルごと)。"""
    f, P = psd(x, fs, seg_seconds)
    df = f[1] - f[0]
    return {k: P[:, (f >= lo) & (f < hi)].sum(axis=1) * df for k, (lo, hi) in bands.items()}


def highpass_rms(x: np.ndarray, fs: float, lo: float = 30.0, hi: float | None = None) -> np.ndarray:
    """lo〜hi Hz 成分の RMS(チャンネルごと)。筋電・食いしばりの強さに使う。"""
    x = np.atleast_2d(np.asarray(x, float))
    n = x.shape[1]
    X = np.fft.rfft((x - x.mean(axis=1, keepdims=True)) * np.hanning(n), axis=1)
    f = np.fft.rfftfreq(n, 1 / fs)
    hi = hi or fs / 2
    keep = (f >= lo) & (f <= hi) & ~((f > 47) & (f < 53)) & ~((f > 57) & (f < 63))
    power = (np.abs(X[:, keep]) ** 2).sum(axis=1) * 2 / (n * (np.hanning(n) ** 2).sum())
    return np.sqrt(power)


def smooth_lowpass(x: np.ndarray, fs: float, cutoff: float = 6.0) -> np.ndarray:
    """移動平均で低い周波数だけ残す(まばたき検出用)。"""
    k = max(1, int(fs / cutoff / 2))
    ker = np.ones(k) / k
    return np.stack([np.convolve(r, ker, mode="same") for r in np.atleast_2d(x)])


class Ring:
    """直近 seconds 秒をためておくリングバッファ。"""

    def __init__(self, channels: int, fs: float, seconds: float = 12.0):
        self.fs = fs
        self.buf = np.zeros((channels, int(fs * seconds)))
        self.filled = 0
        self.total = 0

    def push(self, x: np.ndarray | None):
        if x is None or x.shape[1] == 0:
            return
        n = min(x.shape[1], self.buf.shape[1])
        self.buf = np.roll(self.buf, -n, axis=1)
        self.buf[:, -n:] = x[:, -n:]
        self.filled = min(self.filled + n, self.buf.shape[1])
        self.total += x.shape[1]

    def last(self, seconds: float) -> np.ndarray | None:
        n = int(seconds * self.fs)
        if self.filled < n or n <= 0:
            return None
        return self.buf[:, -n:]

    @property
    def channels(self):
        return self.buf.shape[0]


TRAIN_BANDS = {"theta": (4, 8), "alpha": (8, 13), "beta_low": (13, 20), "beta_high": (20, 30)}


def band_vector(x: np.ndarray, fs: float, bands: dict = TRAIN_BANDS) -> np.ndarray:
    """学習用の特徴ベクトル: 各チャンネル × 各帯域の log パワー。"""
    bp = band_powers(x, fs, bands)
    return np.log10(np.stack([bp[b] for b in bands], axis=1) + 1e-6).ravel()
