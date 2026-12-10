# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
# いちばん簡単な例。VS Code でこのファイルを開いて、右上の ▶ で実行してください。
# (ランチャーを開いているときは閉じてから。Arduino を取り合うため)
import brainpuppet as bp

app = bp.App()                 # Arduino を自動で探す(なければダミー+キーボード)
app.teach("アッパー")           # 初めてのときだけ、下に出る指示に合わせて 8 回やって覚える


@app.on("fist_left")           # 左の拳を握った
def jab():
    print("ジャブ")


@app.on("アッパー")             # 自分で覚えさせた合図
def upper():
    print("アッパー!")


app.run()
