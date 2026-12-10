# 外から合図を送る(将来の BCI・別のアプリ・自作の機材)

brainpuppet は、内蔵の合図(まばたき、食いしばり、拳など)のほかに、**外のプログラムから届いた合図**も同じように扱えます。
脳波を読む部分を自分で作った人や、将来出てくる BCI(考えた言葉や「やりたいこと」を読み取る機材)の結果も、
合図として送れば、3D モデル・ゲーム・ロボットの動きにそのままつなげられます。

```
[ 外の BCI / アプリ ] ──「jump」(正確性 0.85)──▶ [ brainpuppet ] ──▶ 3D モデルがジャンプ / ロボットが動く
```

## 送り方は 2 つ

### 1. OSC(どの言語からでも。おすすめ)

brainpuppet を `--osc-in 9100` 付きで起動します(かんたん起動版は最初から 9100 番で待っています)。
(9100 番にしているのは、VRChat が使う 9000・9001 番とぶつからないようにするためです。)

| 送る先 | 中身 | 意味 |
|---|---|---|
| `/bp/cue` | 名前(文字列) [, 正確性(0〜1 の数)] | 合図 |
| `/bp/value` | 名前(文字列), 値(数) | 値(ずっと変わり続けるもの。0〜1 がおすすめ) |

Python なら付属の `brainpuppet.remote` で送れます。

```python
from brainpuppet.remote import CueSender
s = CueSender()                    # 同じ PC の 9100 番へ
s.cue("jump", confidence=0.85)
s.value("arousal", 0.7)
```

別の PC から送るときは、brainpuppet 側を `Hub(..., osc_in=("0.0.0.0", 9100))` で起動します(同じネットワークの誰からでも届くので注意)。

### 2. WebSocket(ブラウザや JavaScript から)

`ws://localhost:8765/ws` に JSON を送ります(8765 は画面のポート)。

```js
const ws = new WebSocket('ws://localhost:8765/ws');
ws.onopen = () => {
  ws.send(JSON.stringify({ cmd: 'cue', name: 'jump', confidence: 0.85, source: 'my-bci' }));
  ws.send(JSON.stringify({ cmd: 'value', name: 'arousal', value: 0.7 }));
};
```

## 届いた合図を使う

内蔵の合図と同じように、設定ファイルで結び付けます。

```json
{"name": "ジャンプしたい → ジャンプ", "when": {"cue": "jump", "min_confidence": 0.7}, "do": [{"play": "jump"}]}
{"name": "興奮度 → 体の光", "map": {"value": "arousal", "to": "glow", "in": [0, 1], "out": [0, 1]}}
```

- `min_confidence`:正確性がこれより低い合図は無視します。正確性が付いていない合図(内蔵の合図など)は 1.0 として扱います
- JavaScript では `bind.on('jump').minConfidence(0.7).do({ play: 'jump' })`
- かんたん起動版の「合図と反応」には、一度届いた合図が「外部:jump」として選択肢に出ます

## 決まり

- 名前は 1〜64 文字。日本語も使えます。空白と `" ' < > & / \` は使えません
- 内蔵の合図・値と同じ名前(`blink`、`fist_left`、`focus` など)は送れません(取り違えを防ぐため)
- 送れるのは同じ PC から(既定)。brainpuppet の画面と OSC は、既定では外のネットワークからは届きません
- WebSocket は、ブラウザ以外のプログラムと、この PC で開いたページ(`http://localhost...`)からだけつながります。
  インターネット上のよそのサイトからはつながりません(開いただけのページに、勝手にロボットを動かされないため)
