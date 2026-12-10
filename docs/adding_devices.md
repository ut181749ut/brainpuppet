# 新しい機材を足す

brainpuppet に機材をつなぐ方法は 2 つあります。

| 方法 | 向いているとき | 書く量 |
|---|---|---|
| **A. 合図だけ送る**([external_cues.md](external_cues.md)) | 機材の側(またはそのアプリ)が、もう「何をしたか」を判定してくれる。将来の BCI など | 数行 |
| **B. 信号を渡す**(このページ) | 生の脳波・筋電を brainpuppet に渡して、合図の検出や調整、装着チェックを brainpuppet にやってほしい | 30 行くらい |

迷ったら A から始めるのがおすすめです。

## B. 信号を渡す: Source を 1 つ書く

`brainpuppet.Source` を継承したクラスを作り、`read()` で新しく届いたデータを返すだけです。
見本: [examples/my_device.py](../examples/my_device.py)(本物の機材の代わりに、ニセの筋電を作ります)。

```python
import numpy as np
import brainpuppet as bp

class MyDevice(bp.Source):
    name = "my-device"
    fs = 500                          # 1 秒あたりの測定回数
    eeg_names = ["Fp1", "Fp2"]        # 脳波のチャンネル名(ないなら [])
    emg_names = ["EMG_L", "EMG_R"]    # 筋電(1 つ目 = 左腕、2 つ目 = 右腕。ないなら [])
    has_accel = False                 # 傾きセンサーがあるなら True

    def start(self):                  # 機材につなぐ
        self.status = "streaming"     # 失敗したら "error" にして self.error に理由

    def stop(self):
        self.status = "stopped"

    def read(self):                   # 前回から届いた分だけ。なければ None
        eeg = ...                     # 形は (脳波のチャンネル数, サンプル数)、単位 µV
        emg = ...                     # 形は (筋電のチャンネル数, サンプル数)
        return bp.Chunk(eeg=eeg, emg=emg)          # 傾きは accel=(3, サンプル数)、単位 g
```

### 決まり

- `read()` は brainpuppet から 1 秒に約 30 回呼ばれます。待たずにすぐ返してください(機材の読み取りは別スレッドで)
- 脳波がない機材でも `eeg` は `np.zeros((0, n))` のように **0 行**で渡します(`n` は筋電のサンプル数)
- `status` は `connecting` / `streaming` / `no_data` / `error` / `stopped` のどれか。画面の表示に使われます
- 電極が振り切れる値がわかっているなら `rail_uv` に入れておくと、「外れています」の判定に使われます

### 使う

```bash
brainpuppet run --board py:my_device:MyDevice          # my_device.py があるフォルダで
brainpuppet run --board py:my_device:MyDevice:COM5     # 4 つ目は __init__ に渡る(ポート名など)
```

Python から名前で登録することもできます。

```python
bp.register_source("mydevice", lambda arg, **kw: MyDevice(arg))
hub = bp.Hub(bp.open_source("mydevice:COM5"))
```

これだけで、合図の検出・キャリブレーション・装着チェック・録画・ボクシング・ロボットアームが全部使えます。
対応できたら、ぜひ改良として送ってください([CONTRIBUTING.md](../CONTRIBUTING.md))。
