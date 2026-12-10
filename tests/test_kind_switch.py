# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""Arduino の名乗り(env)が遅れて届いても、拳が「握りっぱなし」にならないこと。"""
import numpy as np
from types import SimpleNamespace
from brainpuppet.cues import Fist


class FakeEMG:
    channels = 2
    def __init__(self): self.level = 2.0
    def last(self, sec):
        n = int(500 * sec); r = np.random.default_rng()
        return np.vstack([self.level + r.normal(0, 1.5, n), np.zeros(n)])


def test_kind_switch_does_not_latch():
    src = SimpleNamespace(emg_kind="raw", fs=500, eeg_names=[])
    hub = SimpleNamespace(emg=FakeEMG(), source=src)
    f = Fist(SimpleNamespace(hub=hub), 0, "left")
    for _ in range(60):
        f.update(0)
    src.emg_kind, hub.emg.level = "envelope", 307.0   # 名乗りが届いた。Grove は力を抜いて 1.5V
    evs = []
    for _ in range(60):
        evs += f.update(0)
    assert not f.active and f.value < 0.3, (f.active, f.value)
    hub.emg.level = 450.0                               # 握る
    for _ in range(5):
        evs += f.update(0)
    assert f.active and any(n == "fist_left" for n, _ in evs)
    hub.emg.level = 307.0
    for _ in range(5):
        f.update(0)
    assert not f.active
