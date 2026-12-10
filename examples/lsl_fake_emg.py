# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""LSL でニセの筋電(左右の腕 2ch、1 秒に 500 回)を流す。brainpuppet の LSL 対応を、機材なしで試すためのもの。

    pip install pylsl
    python lsl_fake_emg.py                              # これを動かしたまま、別の窓で
    brainpuppet run --board lsl:type=EMG                # brainpuppet をつなぐ

3 秒ごとに 0.7 秒、左腕に力が入ったふりをします(画面で「左の拳」が反応するはず)。
Ctrl+C か、窓を閉じると止まります。
"""
import time

import numpy as np

try:
    from pylsl import StreamInfo, StreamOutlet
except ImportError:
    raise SystemExit("pylsl が入っていません。 pip install pylsl を実行してください")

FS = 500
info = StreamInfo("brainpuppet-fake-emg", "EMG", 2, FS, "float32", "bp-fake-emg-1")
chans = info.desc().append_child("channels")
for label in ("EMG_L", "EMG_R"):
    ch = chans.append_child("channel")
    ch.append_child_value("label", label)
    ch.append_child_value("unit", "microvolts")
    ch.append_child_value("type", "EMG")
outlet = StreamOutlet(info, chunk_size=25)

rng = np.random.default_rng()
print("LSL でニセの筋電を流しています(名前: brainpuppet-fake-emg、種類: EMG)。止めるときは Ctrl+C")
t0, sent, was_on = time.perf_counter(), 0, False
try:
    while True:
        due = int((time.perf_counter() - t0) * FS)
        n = due - sent
        if n > 0:
            t = (sent + np.arange(n)) / FS
            on = (t % 3.0) > 2.3                       # 3 秒ごとに 0.7 秒、左腕に力
            left = rng.normal(0, 5, n) + on * rng.normal(0, 120, n)
            right = rng.normal(0, 5, n)
            outlet.push_chunk(np.column_stack([left, right]).tolist())
            sent = due
            if on[-1] and not was_on:
                print(f"{time.strftime('%H:%M:%S')}  左腕に力(ニセ)")
            was_on = bool(on[-1])
        time.sleep(0.01)
except KeyboardInterrupt:
    print("止めました")
