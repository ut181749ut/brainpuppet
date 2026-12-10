# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""ならした筋電(Grove など): 握っているあいだ「握った」が続くこと、つないでいない腕は調整で聞かないこと。"""
import numpy as np
from types import SimpleNamespace
from brainpuppet.cues import Fist, CueEngine

FS = 500


class Stream:
    """0.05 秒ずつ進む、2ch の筋電。shape(t) が左腕の 0.15 秒ぶんの波形を返す。"""
    def __init__(self, shape, right_zero=True):
        self.shape, self.t, self.channels, self.rz = shape, 0.0, 2, right_zero
        self.rng = np.random.default_rng(1)
    def last(self, sec):
        n = int(FS * sec)
        tt = self.t - sec + np.arange(n) / FS
        left = self.shape(tt) + self.rng.normal(0, 3, n)
        right = np.zeros(n) if self.rz else self.rng.normal(300, 3, n)
        return np.vstack([np.round(left), right])


def run(shape, grip_from, grip_to, total=12.0):
    s = Stream(shape)
    hub = SimpleNamespace(emg=s, source=SimpleNamespace(emg_kind="envelope", fs=FS, eeg_names=[]))
    f = Fist(SimpleNamespace(hub=hub), 0, "left")
    on = []
    while s.t < total:
        s.t += 0.05
        f.update(s.t)
        on.append((s.t, f.active))
    inside = [a for t, a in on if grip_from + 0.3 < t < grip_to - 0.1]
    before = [a for t, a in on if 3 < t < grip_from - 0.2]
    after = [a for t, a in on if t > grip_to + 0.6]
    return inside, before, after


def test_rise_type_holds():          # 握ると高さが上がる(Grove の説明書どおり)
    g0, g1 = 8.0, 10.0
    shape = lambda t: 190 + 60 * ((t > g0) & (t < g1))
    inside, before, after = run(shape, g0, g1)
    assert all(inside) and not any(before) and not any(after)


def test_wobble_type_holds():        # 握ると高さのまわりで大きく揺れる
    g0, g1 = 8.0, 10.0
    shape = lambda t: 190 + 60 * np.sin(2 * np.pi * 70 * t) * ((t > g0) & (t < g1))
    inside, before, after = run(shape, g0, g1)
    assert sum(inside) >= 0.9 * len(inside) and not any(before) and not any(after)


def test_unplugged_arm_skipped_in_calibration():
    s = Stream(lambda t: 190 + 0 * t)
    s.t = 3.0
    hub = SimpleNamespace(emg=s, acc=None, source=SimpleNamespace(emg_kind="envelope", fs=FS, eeg_names=[]))
    e = CueEngine.__new__(CueEngine)
    e.hub = hub
    e.detectors = {"tilt": SimpleNamespace(available=False),
                   "fist_left": Fist(e, 0, "left"), "fist_right": Fist(e, 1, "right")}
    names = [st[0] for st in e.calibration_steps()]
    assert names == ["fist_left"]
