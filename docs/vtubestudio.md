# VTube Studio(Live2D)を脳波と筋電で動かす

VTube Studio のモデルを、brainpuppet の合図や値で動かします。
「腕に力を入れると怒り顔」「集中するとオーラが出る」「拳を握るとパンチのアニメーション」のようなことができます。

> エンタメ用です。医療機器ではありません。操作は脳波と筋電(と傾きセンサー)で行います。

## 準備(最初の 1 回)

1. VTube Studio を起動して、設定(歯車)→「VTube Studio API を起動」をオンにします(ポートは 8001 のまま)。
2. かんたん起動版で機材をつなぎ、「遊ぶ」の画面の **VTube Studio → 「VTube Studio に送る」** を押します。
   (Python からなら `brainpuppet robot --rules` で `brainpuppet/web/configs/vtubestudio.json` を指定)
3. VTube Studio の画面に「brainpuppet を許可しますか？」が出るので **「許可」** を押します。
   許可は保存されるので、次からは聞かれません(`~/.brainpuppet/vtubestudio_token.txt`)。

## 何が送られるか(最初からの設定)

| brainpuppet | VTube Studio |
|---|---|
| 左の拳の強さ(0〜1) | パラメーター `BP_FistLeft` |
| 右の拳の強さ(0〜1) | パラメーター `BP_FistRight` |
| 集中度(0〜1) | パラメーター `BP_Focus` |
| リラックス度(0〜1) | パラメーター `BP_Relax` |
| 食いしばっている間 | パラメーター `BP_Clench` が 1 |
| 左の拳を握る | ホットキー `BP_PunchLeft` |
| 右の拳を握る | ホットキー `BP_PunchRight` |
| まばたき 2 回 | ホットキー `BP_Blink2` |

いまの機材で出せない合図は、自動で使われません(筋電セットだけなら、集中度・まばたきは使われない、など)。

## モデルにつなぐ

### パラメーター(力の強さや集中度で、なめらかに動かす)

`BP_` で始まるパラメーターは、brainpuppet が最初につないだときに VTube Studio に自動で作られます。

1. VTube Studio のモデル設定 →「パラメーター」→「+」で新しい行を足す
2. 入力(INPUT)に `BP_FistLeft` などを選ぶ
3. 出力(OUTPUT)に、動かしたい Live2D のパラメーター(腕・眉・頬の赤み・エフェクトなど)を選ぶ

例: `BP_FistLeft` → 腕を上げるパラメーター、`BP_Focus` → 目の光、`BP_Clench` → 怒り顔。

### ホットキー(合図で表情やアニメーションを出す)

1. VTube Studio のモデル設定 →「ホットキー」で、表情やアニメーションのホットキーを作る
2. **名前を `BP_PunchLeft` などにする**(brainpuppet は名前でホットキーを呼びます)

## 自分で決める

`brainpuppet/web/configs/vtubestudio.json` をコピーして書き換えると、好きな合図・好きな名前にできます。

```json
{"outputs": {"vts": {"type": "vtubestudio", "port": 8001}},
 "rules": [
   {"when": {"cue": "fist_left"}, "do": [{"vts": "vts", "hotkey": "Angry"}]},
   {"map": {"value": "focus", "to": "vts:vts:param:BP_Focus"}},
   {"when": {"cue": "clench"}, "do": [{"vts": "vts", "expression": "angry.exp3.json", "active": true}]}
 ]}
```

- `{"vts": "vts", "param": "名前", "value": 0.8}` … パラメーターに値を送る(`"value": "fist_left"` のように値の名前でも可)
- `{"vts": "vts", "hotkey": "名前か ID"}` … ホットキーを押す
- `{"vts": "vts", "expression": "ファイル名.exp3.json", "active": true}` … 表情をオン / オフ
- map の行き先: `"vts:vts:param:名前"`

Python から直接:

```python
from brainpuppet.vtubestudio import VTubeStudioOutput
vts = VTubeStudioOutput(); vts.open()
vts.vts_param("BP_FistLeft", 0.8)
vts.vts_hotkey("Angry")
```

## うまくいかないとき

- **「つながりません」**:VTube Studio が起動しているか、「VTube Studio API を起動」がオンか、ポートが 8001 かを確かめてください。
- **許可を押さなかった / 取り消した**:もう一度「VTube Studio に送る」を押すと、また許可を聞きます。
- **値が戻ってしまう**:VTube Studio は、送られた値が 1 秒届かないとトラッキングの値に戻ります。brainpuppet は 0.2 秒ごとに送り直しているので、止めたとき・信号が途切れたときにだけ戻ります。
- **ホットキーが動かない**:ホットキーの名前が設定と同じか(大文字・小文字も)確かめてください。

## 確かめたこと

- ニセの VTube Studio(同じ通信の形の WebSocket サーバー)を使って、許可 → 認証 → パラメーター作成 → 値の送り直し → ホットキー → 止める、までを自動テストで確かめています(`tests/test_vtubestudio.py`)。
- 本物の VTube Studio(Windows の Steam 版)で、つなぐ → 許可 → `BP_` のパラメーターが作られる → 値が届いてモデルが動く、までを確かめました(機材なしのダミーの信号で)。ホットキーと表情は、本物ではまだ確かめていません。
