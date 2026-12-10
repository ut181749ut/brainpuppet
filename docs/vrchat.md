# VRChat を脳波と筋電で動かす

brainpuppet の合図で、VRChat のアバターを動かします(ジャンプする、歩く、向きを変える、表情を変える、チャットに出す)。
VRChat の「OSC」という仕組みを使うので、改造やツールの導入は要りません。

## 始め方

1. VRChat で、アクションメニュー(R キー長押し / コントローラーのメニュー)→ オプション → **OSC → 有効**
2. brainpuppet のかんたん起動版で機材をつなぎ、「遊ぶ」の **VRChat に送る** を押す
   (コマンドなら `brainpuppet robot --board MUSE_2_BOARD --rules brainpuppet/web/configs/vrchat.json`)

最初から入っている結び付け(`brainpuppet/web/configs/vrchat.json`)。いまの機材で出せる合図だけが使われます。

| 合図 | VRChat で |
|---|---|
| 左の拳を握る / まばたき 2 回 | ジャンプ |
| 食いしばっている間 / 右の拳を握っている間 | 前に歩く |
| 頭を左右に傾ける | 左右を向く |
| まばたき 3 回 | チャットボックスに集中度とリラックス度を出す |

信号が 1 秒途切れると、押しっぱなしの操作(歩くなど)を全部離します。

## アバターの表情などを動かす(アバターを作る人向け)

アバターに次の名前のパラメーター(Expression Parameters)を作ると、brainpuppet の値が届きます。
アニメーターでこれを使えば、「集中すると目が光る」「拳を握ると手が光る」などができます。

| パラメーター名 | 型 | 中身 |
|---|---|---|
| `BP_Focus` | Float | 集中度(0〜1。脳波計のとき) |
| `BP_Relax` | Float | リラックス度(0〜1。脳波計のとき) |
| `BP_FistL` / `BP_FistR` | Float | 左右の拳の強さ(0〜1。筋電のとき) |
| `BP_Clench` | Bool | 食いしばっている間 true |

パラメーターがないアバターでは、何も起きないだけです(エラーにはなりません)。

## 自分で書く

設定ファイルに書ける VRChat 用の反応:

```json
{"vrchat": "vrc", "input": "Jump", "pulse": 0.15}           // 操作を押して、0.15 秒で離す
{"vrchat": "vrc", "input": "MoveForward", "value": 1}       // 押しっぱなし(0 で離す)
{"vrchat": "vrc", "param": "Wave", "value": true}           // パラメーター(true/false、数。"type": "int" で整数)
{"vrchat": "vrc", "chat": "集中度 {focus}"}                  // チャットボックス({値の名前} が数に変わる)
```

map の行き先: `"vrchat:vrc:param:名前"`(パラメーターに 0〜1 を送り続ける)、`"vrchat:vrc:input:Vertical"`(前後の移動 -1〜1)。

使える操作の名前(VRChat の OSC の決まり):`Jump`、`MoveForward`、`MoveBackward`、`MoveLeft`、`MoveRight`、`LookLeft`、`LookRight`、`Run`、`Voice`、
数で送るもの `Vertical`、`Horizontal`、`LookHorizontal`。

## 注意

- VRChat は 9000 番で受け取り、9001 番に送り出します。brainpuppet が外からの合図を受け取るのは 9100 番なので、ぶつかりません
- VRChat 本体での動作は、まだ確かめていません(送る中身が VRChat の決まりどおりかは確かめています)
