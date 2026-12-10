# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""外のプログラムから brainpuppet に合図を送る見本(docs/external_cues.md)。

1. brainpuppet を起動しておく(かんたん起動版なら、そのままで 9100 番で待っています。
   コマンドなら  brainpuppet run --osc-in 9100)
2. このファイルを動かす:  python examples/send_cues.py

将来の BCI(考えた言葉や「やりたいこと」を読み取る機材)の結果も、このように送れば使えます。
"""
import random
import time

from brainpuppet.remote import CueSender

with CueSender("127.0.0.1", 9100) as s:
    for i in range(10):
        conf = round(random.uniform(0.4, 1.0), 2)
        s.cue("jump", confidence=conf)        # 「ジャンプしたい」(正確性付き)
        s.value("arousal", random.random())   # 0〜1 の値
        print(f"jump を送りました(正確性 {conf})")
        time.sleep(1.5)
