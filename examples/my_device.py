# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""自分の機材を brainpuppet に足す見本(docs/adding_devices.md)。

ここでは、本物の機材の代わりに「2 秒ごとに左腕に力が入る」筋電の信号を作ります。
本物では read() の中で、機材から届いたデータを読んで返すだけです。

    brainpuppet run --board py:my_device:MyDevice          # このファイルがあるフォルダで
"""
import time

import numpy as np

import brainpuppet as bp


class MyDevice(bp.Source):
    name = "my-device"
    fs = 500                          # 1 秒あたりの測定回数
    eeg_names = []                    # 脳波のチャンネル名(ないなら空)
    emg_names = ["EMG_L", "EMG_R"]    # 筋電のチャンネル名(1 つ目 = 左腕、2 つ目 = 右腕)
    has_accel = False                 # 傾きセンサーがあるなら True(Chunk に accel を入れる)

    def __init__(self, arg: str = ""):
        super().__init__()
        self.arg = arg                # "py:my_device:MyDevice:COM5" の COM5 が入る
        self._t = 0.0
        self._rng = np.random.default_rng(0)

    def start(self):
        # 本物ではここで機材につなぐ。失敗したら self.status = "error"; self.error = "理由"
        self._last = time.monotonic()
        self.status = "streaming"

    def stop(self):
        self.status = "stopped"

    def read(self):
        # 前回から届いた分だけ返す。何も届いていなければ None
        now = time.monotonic()
        n = int((now - self._last) * self.fs)
        if n <= 0:
            return None
        self._last += n / self.fs
        t = self._t + np.arange(n) / self.fs
        self._t += n / self.fs
        on = (t % 2.0) < 0.6                              # 2 秒ごとに 0.6 秒、左腕に力が入る
        left = self._rng.normal(0, 5, n) + on * self._rng.normal(0, 120, n)
        right = self._rng.normal(0, 5, n)
        return bp.Chunk(eeg=np.zeros((0, n)), emg=np.vstack([left, right]))   # 単位は µV


if __name__ == "__main__":
    bp.Hub(MyDevice()).run()
