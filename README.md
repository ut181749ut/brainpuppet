# brainpuppet 🧠🥊

[![テスト](https://github.com/ut181749ut/brainpuppet/actions/workflows/test.yml/badge.svg)](https://github.com/ut181749ut/brainpuppet/actions/workflows/test.yml)

English: [README.en.md](https://github.com/ut181749ut/brainpuppet/blob/main/README.en.md)

**脳波と筋電で、ゲーム・3D キャラ・VRChat・ロボットを動かす Python ライブラリ**

「左腕に力を入れたらパンチ」「集中したらオーラが出る」を、数行で書けます。
信号処理は全部ライブラリがやるので、あなたは**合図と反応を結び付けるだけ**です。

```python
# pip install brainpuppet        (機材なしでも動きます:ダミーの信号+キーボード)
import brainpuppet as bp

app = bp.App()                   # つながっている筋電セットを自動で探す

@app.on("fist_left")             # 合図:左の拳を握った(機材なしなら http://localhost:8765/ で F キー)
def jab():
    print("ジャブ!")

@app.every(1.0)                  # 1 秒ごとに値(0〜1)を読む
def show():
    print("集中度", app.value("focus"))

app.run()
```

![ボクシングのデモ](https://raw.githubusercontent.com/ut181749ut/brainpuppet/main/docs/demo.gif)

*付属のボクシングのデモ。この GIF は機材なし(キーボード)で動かしたものです。筋電センサーを付けると、腕に力を入れたときにパンチが出ます。*

> ⚠️ エンタメ用です。医療機器ではありません。操作は「脳波だけ」ではなく、**脳波と筋電(と傾きセンサー)**で行います。

紹介記事(Zenn):[腕に力を入れるとパンチが出る。脳波と筋電でキャラを動かす Python ライブラリを作った](https://zenn.dev/saihu/articles/5b94f97b8c9aeb)

> **AI にコードを書かせるとき:** 使い方を短くまとめた [llms.txt](https://github.com/ut181749ut/brainpuppet/blob/main/llms.txt)(英語)を読ませると、正しい書き方になります。
> Cursor・Claude Code・Copilot などを使っているなら、自分のプロジェクトのフォルダで `python -m brainpuppet ai-rules --out AGENTS.md` を実行すると、AI 用の使い方ルール([docs/ai-rules.md](https://github.com/ut181749ut/brainpuppet/blob/main/docs/ai-rules.md))が置かれます。

## 1 分で試す(機材なしで動きます)

```bash
pip install brainpuppet   # 入るのは numpy と pyserial だけ
brainpuppet               # ブラウザが開く。「機材なし」を選べば、キーボードで全部の機能を試せます
```

`brainpuppet` が見つからないと言われたら(Windows でよくあります)、`python -m brainpuppet` で開けます。最初に `python -m brainpuppet` で起動したときに「`brainpuppet` だけで起動できるようにしますか？」と聞かれるので、Enter を押せば設定されます(あとからでも `python -m brainpuppet setup-path` でできます)。

Muse や OpenBCI を使うときは `pip install "brainpuppet[brainflow]"` で入れてください。

## やりたいこと別の見本

どれも短い完成品で、機材なしでそのまま動きます([examples/](https://github.com/ut181749ut/brainpuppet/tree/main/examples))。

| やりたいこと | 見本 |
|---|---|
| 機材なしで試す | [try_without_hardware.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/try_without_hardware.py) |
| 拳でキーボードのキーを押す(どんな PC ゲームでも) | [fist_to_keyboard_key.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/fist_to_keyboard_key.py) |
| 集中度や拳の強さを数で読む | [read_values_every_second.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/read_values_every_second.py) |
| 自分の合図を覚えさせる | [teach_custom_gesture.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/teach_custom_gesture.py) |
| VTube Studio(Live2D)のモデルを動かす | [vtube_studio_avatar.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/vtube_studio_avatar.py) |
| VRChat のアバターを動かす | [vrchat_avatar_osc.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/vrchat_avatar_osc.py) |
| Arduino のサーボ・ロボットアームを動かす | [arduino_servo_robot.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/arduino_servo_robot.py) |
| OSC でほかのアプリ(TouchDesigner など)に送る | [send_osc_to_other_apps.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/send_osc_to_other_apps.py) |
| 別のプログラム・別の言語で合図を受け取る | [websocket_client.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/websocket_client.py) |
| 別のプログラムから合図を送り込む | [send_cues.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/send_cues.py) |
| 自分のセンサーを足す | [my_device.py](https://github.com/ut181749ut/brainpuppet/blob/main/examples/my_device.py) |

自分の合図を覚えさせるのは、1 行足すだけです。

```python
app.teach("アッパー")           # 初めてのときだけ、その場で 8 回やって覚える

@app.on("アッパー")
def upper():
    print("アッパー!")
```

## つなげるもの

| 入力(合図を出す) | 出力(合図で動かす) |
|---|---|
| 機材なし(ダミー+キーボード) | ブラウザの 3D キャラ(three.js、Mixamo のモーション) |
| 筋電セット(Arduino + 筋電センサー、1 個から) | ボクシングのデモゲーム |
| Muse 2 / Muse S(脳波・まばたき・食いしばり・頭の傾き) | VRChat(OSC でアバターのパラメーター・入力・チャット) |
| OpenBCI Cyton(脳波 + 筋電) | VTube Studio(Live2D のパラメーター・ホットキー)→ [docs/vtubestudio.md](https://github.com/ut181749ut/brainpuppet/blob/main/docs/vtubestudio.md) |
| | Arduino のサーボ(ロボットアーム) |
| | Unity(C# 1 ファイル)→ [docs/unity.md](https://github.com/ut181749ut/brainpuppet/blob/main/docs/unity.md) |
| | Scratch(TurboWarp の拡張機能)→ [docs/scratch.md](https://github.com/ut181749ut/brainpuppet/blob/main/docs/scratch.md) |
| LSL で流れてくる信号(ほかの計測ソフト) | OSC・シリアルで、ほかのアプリや機器へ |
| 外のアプリや BCI からの合図(WebSocket / OSC) | あなたの Python コード(`@app.on`) |

## ほかの道具との違い

脳波でアバターを動かす道具(BrainFlowsIntoVRChat など)や、筋電でゲームを操作する作例はすでにあります。brainpuppet は次の点が違います。

- **脳波と筋電を同じやり方で扱える**:筋電で「動き」(パンチ)、脳波で「状態」(集中・リラックス)を、1 つのルールで組み合わせられます
- **出口が 1 つに決まっていない**:同じ合図で、ゲームも 3D キャラも VRChat もロボットも動かせます
- **自分の合図を覚えさせられる**:お手本を 8 回見せるだけ。プログラムからも画面からもできます
- **機材なしで全部試せて、かんたん起動版(日本語の画面)もある**

## 構成

- **Python 側**:デバイスの接続(BrainFlow・Arduino・LSL)、信号処理、合図の検出、WebSocket での配信
- **ブラウザ側**:three.js でのモデル表示、合図と反応の結び付け、反応の実行

## かんたん起動版(コマンドを覚えなくていい)

**Python を入れていない人**:[リリースのページ](https://github.com/ut181749ut/brainpuppet/releases/latest)から、自分のパソコンに合う zip(Windows / macOS / Linux)をダウンロードして、中の brainpuppet を開くだけです。

**Python を入れている人**:`pip install brainpuppet` のあと `brainpuppet`(または `python -m brainpuppet`)。何も付けずに起動すると、ブラウザに起動画面が開きます。

画面の案内どおりに進めるだけで遊べます。

1. **機材を選ぶ**:機材なし(キーボード) / Muse 2・Muse S / OpenBCI Cyton / 筋電セット(Arduino)
2. **装着チェック**:電極ごとに「良好 / ノイズが多い / 外れています」と直し方を表示。筋電セットは「力を抜く → 左を握る → 右を握る」で動作を確かめます
3. **調整**:画面の案内どおりに 20〜30 秒
4. **合図と反応**:ボクシングの操作や、3D モデルの動きをリストから選ぶ。**いまの機材で出せない合図は選べません**
   (出せない動きは、キーボードで代わりにできるように自動で設定します)。自分の合図の登録もここでできます
5. **遊ぶ**:ボクシング / 自由に試す / 配信用(OBS に貼る緑背景の画面) / ロボットアーム(筋電セットのとき)

設定と調整の結果は、機材ごとに `~/.brainpuppet/`(`BRAINPUPPET_HOME` で変えられます)に保存されます。

### 配布用アプリ(ダブルクリックで起動)を作る

Python を入れていない人向けに、Windows の .exe / Mac の .app を作れます。

- **GitHub で自動で作る**:リリースを公開すると、Windows・Mac・Linux の zip が自動で作られて、リリースのページに並びます(`.github/workflows/build-app.yml`)
- **自分の PC で作る**:`pip install . pyinstaller brainflow pyserial` → `cd app` → `pyinstaller brainpuppet.spec` → `app/dist/brainpuppet/`

※ 署名していないアプリは、最初に開くとき Windows では「PC を保護しました」、Mac では「開発元を確認できない」と出ます
(Windows は「詳細情報 → 実行」、Mac は右クリック → 開く)。消すには、コード署名の証明書(Windows)や Apple の開発者登録(Mac)が必要です。

## インストールと起動(コマンドで使う)

```bash
pip install -e .                 # このフォルダで(入るのは numpy と pyserial だけ)
pip install brainflow            # 実機を使うとき

brainpuppet run                  # 内蔵ダミーで起動(デバイス不要)。ブラウザが開きます
brainpuppet run --board SYNTHETIC_BOARD                 # BrainFlow のダミー
brainpuppet run --board MUSE_2_BOARD                    # Muse 2(Muse S は MUSE_S_BOARD)
brainpuppet run --board CYTON_BOARD --serial-port COM3 --emg-channels 6,7
brainpuppet devices              # 対応機器の一覧
```

## 進み具合

- [x] 段階 1:デバイス接続、ダミー、集中度・リラックス度、キャリブレーション
- [x] 段階 2:最初から入っている合図
- [x] 段階 3:合図と反応の結び付け、3D モデルの反応、デバッグ画面
- [x] 段階 4:録画と再生、キーボード操作
- [x] 段階 5:ボクシングのデモ
- [x] 段階 6:自作の合図

## 最初から入っている合図

| 合図(イベント名) | 見ているもの | 必要なもの |
|---|---|---|
| `blink` まばたき | おでこの電極の大きな山 | 脳波(Muse・Cyton) |
| `clench` / `clench_end` 食いしばり | こめかみの筋肉の信号(30Hz 以上) | 脳波の電極 |
| `eyes_closed` / `eyes_open` 目を2秒閉じる | 目を閉じると増える α 波 | 脳波 |
| `tilt_left` / `tilt_right` / `tilt_center` 頭を傾ける | 傾きセンサーの重力の向き | Cyton など傾きセンサー付き |
| `fist_left(_end)` / `fist_right(_end)` 拳を握る | 前腕の筋電 | Cyton の筋電チャンネル、または Arduino の筋電セット |

値(0〜1、`tilt` は -1〜1 で左が +)も毎フレーム届きます。食いしばり・まばたき・拳は**筋肉の信号**で、脳波ではありません。
感度はデバッグ画面のスライダーで変えられます。

**機材ごとに使える合図**

| 合図 | 機材なし(キーボード) | Muse | OpenBCI Cyton | Arduino の筋電セット |
|---|---|---|---|---|
| まばたき・食いしばり・目を閉じる | ○ | ○ | ○ | × |
| 頭の傾き | ○ | ○ | ○ | × |
| 集中度・リラックス度 | ○ | ○ | ○ | × |
| 拳を握る(左右) | ○ | × | ○(腕にも電極を貼る) | ○ |
| 自作の合図 | × | ○ | ○ | ○ |

設定ファイルで、つないだ機材では出ない合図を使っていると、起動したときに知らせます
(ボクシングはスタート画面、開発画面はデバッグ画面の「結び付け」、ハード用はコンソール)。
例:Muse だけでボクシングを開くと「『左の拳を握る』はいまの機材では出ません(腕に貼る筋電センサーが必要です)」。
そのときは `configs/boxing.json` の `fist_left` などを、`clench` や `blink` の回数に差し替えると遊べます。

## 合図と反応の結び付け(いちばん大事なところ)

JSON の設定ファイルでも、JS のコードでも書けます。`brainpuppet run` で開く開発画面は `web/configs/playground.json` を使っていて、**ファイルを書き換えて保存すると、ページを読み込み直さなくてもすぐ動きが変わります**。

```json
{ "vars": { "power": 1 },
  "rules": [
    { "when": { "cue": "fist_left" }, "do": [{ "play": "punch_left" }] },
    { "when": { "cue": "clench", "count": 2, "within": 1.2 }, "do": [{ "play": "jump" }] },
    { "when": { "value": "focus", "above": 0.8, "for": 1 }, "do": [{ "effect": "glow", "amount": 1 }] },
    { "when": { "cue": "fist_right" }, "if": { "value": "focus", "above": 0.8 },
      "do": [{ "play": "special" }], "else": [{ "play": "punch_right" }] },
    { "while": { "cue": "clench" }, "start": [{ "hold": "guard" }], "end": [{ "release": "guard" }] },
    { "map": { "value": "relax", "to": "head.tilt", "out": [0, 0.25] } },
    { "map": { "value": "focus", "to": "power", "out": [0.5, 2] } }
  ] }
```

**きっかけ**
| 書き方 | 意味 |
|---|---|
| `"when": {"cue": "合図"}` | 合図が来た |
| `"when": {"cue": "合図", "count": 2, "within": 1}` | 合図を N 回(1 秒以内に 2 回) |
| `"when": {"value": "focus", "above": 0.8, "for": 1}` | 値がしきい値を超えた(1 秒続いたら)。`below` も可 |
| `"if": 条件` と `"else": [...]` | 条件付き(例:集中度 0.8 以上で拳を握る) |
| `"while": 条件` と `"start"` / `"do"` / `"end"` | 続いている間(`do` は毎フレーム) |
| `"map": {"value", "to", "in", "out", "smooth"}` | 値に合わせて動かす |

条件は `{"value": "focus", "above": 0.8}`、`{"cue": "clench"}`(続いている間)、`{"all": [...]}`、`{"any": [...]}`、`{"not": {...}}` で書きます。

**反応**
| 書き方 | 意味 |
|---|---|
| `{"play": "punch_left"}` / `{"switch": "walk"}` | アニメーションの再生・切り替え |
| `{"hold": "guard"}` / `{"release": "guard"}` | 押している間のアニメーション |
| `{"bone": "head.tilt", "from": "tilt", "out": [-0.4, 0.4]}` | 値に合わせてボーンを動かす |
| `{"expression": "joy", "duration": 1}` | 表情(blink / joy / angry / sorrow / surprised / fun、VRM の表情名も可) |
| `{"effect": "glow" / "flash" / "burst" / "shake" / "text" / "tint"}` | 色やエフェクト |
| `{"call": "関数名", "args": {...}}` | 自分の関数を呼ぶ |
| `{"set": "変数", "value": 1}` / `{"add": "変数", "value": 0.3, "per_second": true, "max": 1}` | 変数を変える |
| `{"emit": "合図"}` / `{"wait": 0.2, "then": [...]}` / `{"if": 条件, "then": [...], "else": [...]}` | 合図を出す・待つ・分岐 |

**JS で書く場合**

```js
import { Bindings } from './js/bindings.js';
const bind = new Bindings({ link, avatar, effects: stage.effects });
bind.on('fist_right').if(v => v.focus > 0.8).do({ play: 'special' }).else({ play: 'punch_right' });
bind.on('clench').times(2, 1.2).do({ play: 'jump' });
bind.above('focus', 0.8).for(1).do(ctx => console.log('集中!'));
bind.during('clench').start({ hold: 'guard' }).end({ release: 'guard' });
bind.map('relax', 'head.tilt', { out: [0, 0.25] });
bind.action('hit', (args, ctx) => { /* 自分の処理 */ });
```

## ボクシングのデモ

```bash
brainpuppet boxing                         # 内蔵ダミー + キーボードで遊べる
brainpuppet boxing --board CYTON_BOARD --serial-port COM3 --emg-channels 6,7
```

| 操作 | 体で | キーボードで |
|---|---|---|
| 左右のパンチ | 左右の拳を握る(筋電) | F / J |
| 避ける | 頭を左右に傾ける | ← / → |
| ガード | 歯を食いしばる | Space |
| パンチの威力 | 集中度 | Q を押している間 |
| スタミナ回復の速さ | リラックス | W を押している間 |
| 必殺ブロー | 集中度 0.7 以上を保つとゲージが溜まり、満タンで出る | Q を長押し |

視点は一人称(自分の目線。自分の体は消えてグローブだけ見える)と三人称を、スタート画面か V キーで切り替えられます。

**操作の結び付けは全部 `web/configs/boxing.json` に書いてあります。** ゲーム側のコード(`web/boxing.js`)は当たり判定・体力・相手の動きと、結び付けから呼ばれる関数(punch / dodge / guard / special)だけです。たとえば boxing.json の `"fist_left"` を `"blink"` に変えて保存すると、遊んでいる途中でもまばたきでパンチが出るようになります。

## 録画と再生(デバイスがなくても開発できる)

```bash
brainpuppet run --record                                    # 起動と同時に録画(recordings/ に保存)
brainpuppet record --board MUSE_2_BOARD --seconds 60        # 60 秒録画
brainpuppet run --board replay:recordings/rec-xxxx.npz --loop   # 録画を再生(デバイス不要)
```

画面の「録画」ボタンでも録画できます。再生中は一時停止・最初から・倍速・位置の移動ができます。
再生すると信号から合図をもう一度検出するので、感度や結び付けを変えながら同じデータで何度も試せます。

## キーボードとスライダーで代わりに操作

| キー | 操作 |
|---|---|
| F / J | 左 / 右の拳(押している間) |
| Space | 食いしばり(押している間) |
| ← / → | 頭を左 / 右に傾ける |
| B | まばたき |
| E | 目を閉じる(2 秒押すと「目を閉じた」) |
| Q / W | 集中 / リラックス(押している間上がる) |

ダミーのときは「信号に混ぜる」(本物と同じ検出の仕組みを通る)、実機や再生のときは「合図を直接送る」に自動で切り替わります。デバッグ画面で選ぶこともできます。集中度・リラックスはスライダーで上書きもできます。
Python を起動していなくても、ブラウザ内のシミュレーターに切り替わるので、キーボードだけで全部動きます。

## 自作の合図

デバッグ画面の「自作の合図」に名前を入れて「録る」を押すと、次の流れで覚えます。

1. 「何もしない状態」を 10 秒録る(最初の 1 回だけ)
2. 合図が出たら、その動きをする × 5〜10 回(合間の「準備…」も、ふだんの状態として使います)
3. 覚えて、正解率と注意を表示する

覚えた合図は、その名前のイベントとして届きます(`{"when": {"cue": "uppercut"}}` のように使えます)。キーボードの 1〜9 でも起こせます。

- **似た合図を登録すると警告します**:「『uppercut』と動きがよく似ています」「『kick』と間違えやすいです」
- **最初から入っている合図とほぼ同じなら知らせます**:「『食いしばり』とほぼ同じ動きです(そちらを使えば録らなくて済みます)」
- 保存先は `custom_cues.json`(`--cues-file` で変更可)。次回の起動時に自動で読み込みます

```bash
brainpuppet cue add uppercut --reps 8     # コマンドからも録れる(画面が開いて指示が出ます)
brainpuppet cue list
brainpuppet cue delete uppercut
```

内蔵ダミーでは、合図の名前ごとに違う「信号のくせ」を出すので、機器なしで録る・覚える・検出するの流れを試せます。録っている間にキー(Space など)を押し続けると、その動きを合図として覚えます。

## Mixamo などのモーションを使う

プログラムで作った動きの代わりに、Mixamo(無料)のモーションを使えます。Mixamo で動きを選び、**FBX Binary / Without Skin** でダウンロードした `.fbx` か、アニメーション入りの `.glb` / `.gltf` を使います。

- **ボクシング**:スタート画面の「Mixamo のモーションを使う」で、左パンチ・ガード・勝利などにファイルを選ぶだけです。左だけ入れると、右は左右反転して作ります。相手にも同じ動きが使われます
- **開発画面**:ファイルを画面にドラッグすると、その名前のアニメーションが増えます
- **設定ファイル**に書くこともできます(`brainpuppet boxing --user-dir 自分のフォルダ` で起動すると `/user/...` で読めます)

```json
"motions": {
  "punch_left": "/user/motions/Jab.fbx",
  "guard": { "url": "/user/motions/Block.fbx", "loop": true, "parts": ["arms", "spine", "head"] },
  "special": { "url": "/user/motions/Uppercut.fbx", "mirror": true, "speed": 1.2 }
}
```

`parts`(使う部分: arms legs spine head grip hips)、`mirror`(左右反転)、`loop`、`speed`、`start` / `end`(秒で切り出し)を指定できます。

**しくみ**:モーションを 1/30 秒ごとに再生し、そのときの腕・脚の向きや体の傾きを「キャラクターから見た向き」で記録して、手元のモデルに当てはめます。そのため、ボーンの名前や初期姿勢(T ポーズ / A ポーズ)が違うモデルにも使えます。指は「どれくらい握っているか」だけを写すので、細かい指の動きは再現しません。

## ロボット・Arduino などのハードを動かす

ブラウザ版と同じ JSON の書き方で、Python からハードに送れます。ブラウザ用の反応(play・expression など)は無視されるので、同じ設定ファイルで画面とハードの両方を動かすこともできます。

```bash
pip install pyserial                                        # Arduino を使うとき
brainpuppet robot --rules examples/robot.json --dry-run     # まず送る内容を表示だけして確かめる
brainpuppet robot --rules examples/robot.json --board CYTON_BOARD --serial-port COM3 --emg-channels 6,7
```

```json
{ "outputs": { "arduino": { "type": "serial", "port": "COM5" }, "robot": { "type": "osc", "host": "192.168.0.10", "port": 9000 } },
  "rules": [
    { "when": { "cue": "fist_left" },     "do": [{ "servo": "arduino", "channel": 0, "angle": 160 }] },
    { "when": { "cue": "fist_left_end" }, "do": [{ "servo": "arduino", "channel": 0, "angle": 20 }] },
    { "map": { "value": "tilt", "to": "servo:arduino:1", "in": [-1, 1], "out": [150, 30] } },
    { "while": { "cue": "clench" }, "start": [{ "digital": "arduino", "pin": 13, "on": true }], "end": [{ "digital": "arduino", "pin": 13, "on": false }] },
    { "when": { "value": "focus", "above": 0.8 }, "do": [{ "send": "robot", "address": "/arm/raise", "value": 1 }] }
  ] }
```

| 反応 | 意味 |
|---|---|
| `{"servo": "出力", "channel": 0, "angle": 90}` | サーボの角度(`"from": "focus", "out": [0, 180]` で値に合わせても可) |
| `{"digital": "出力", "pin": 13, "on": true}` | オンオフ |
| `{"send": "出力", "line": "G"}` | 1 行送る(`{focus}` のように値を埋め込める) |
| `{"send": "出力", "address": "/arm/x", "value": 0.5}` | OSC で送る |

map の行き先は `servo:出力:番号` / `digital:出力:ピン` / `osc:出力:/アドレス`。設定ファイルは保存するとすぐ読み込み直します。

**止まる仕組み**(`"safety"` で変えられます。`null` にするとその仕組みを使いません)

| 設定 | 既定 | 内容 |
|---|---|---|
| `"watchdog"` | 1.0 | 信号が 1 秒途切れたら、全部の出力に STOP を送る。信号が戻るまで何も送らず、戻ったら自動で再開 |
| `"heartbeat"` | 0.5 | 0.5 秒ごとに「生きてるよ」(`H`)を送る。Arduino 側は 1.5 秒届かないと自分で止まる(PC やケーブルが止まったとき用) |
| `"max_speed"` | 300 | サーボは 1 秒に 300 度より速く動かさない。`{"servo:arduino:1": 90}` のように行き先ごとにも決められる |

終わるときも STOP を送ります。
Arduino 側のスケッチは `examples/arduino/brainpuppet_servo/`(`S<番号>:<角度>`・`D<ピン>:<0か1>`・`H`・`STOP` を受け取ります)。
### Arduino の筋電セット(脳波計なし)

Arduino に筋電センサー(MyoWare など)を 2 つつなぎ、腕の力で 3D モデルやロボットアームを動かします。

1. `examples/arduino/brainpuppet_emg/brainpuppet_emg.ino` を Arduino に書き込む(A0 = 左腕、A1 = 右腕)。
   センサーの出力が力の大きさにならしたもの(MyoWare 2.0 の ENV 端子)なら、スケッチの `SIGNAL` を `"env"` にする
2. 起動する

```bash
brainpuppet run --board arduino:COM3                                     # 3D モデル(Linux / Mac は arduino:/dev/ttyACM0)
brainpuppet robot --board arduino:COM3 --rules examples/emg_arm.json     # 同じ Arduino でサーボも動かす
```

同じ Arduino でサーボも動かすときは、出力を `{"type": "serial", "port": "source"}` にします(`examples/emg_arm.json`)。
サーボの命令は `brainpuppet_servo` と同じで、命令が 1.5 秒届かなければ自分で止まります。
Windows では `pip install pyserial` が必要です(Linux / Mac はなくても動きます)。
キャリブレーションでは「腕の力を抜く」「左右の拳を握る」を測ります(脳波がないので集中の段階はありません)。

### いちばん簡単な使い方(Python)

```python
import brainpuppet as bp

app = bp.App()                 # つながっている Arduino を自動で探す(なければダミー+キーボード)
app.teach("アッパー")           # 自分の合図。初めてのときだけ、その場で 8 回やって覚える

@app.on("fist_left")           # 最初から入っている合図
def jab():
    print("ジャブ")

@app.on("アッパー")             # 自分で覚えさせた合図
def upper():
    print("アッパー!")

app.run()
```

覚えた合図はランチャーと同じ場所に保存され、2 回目からは覚え直しません(`app.teach("アッパー", again=True)` でやり直し)。
ランチャーで覚えさせた合図も `app.on("名前")` でそのまま使えます。今の値は `app.value("fist_left")`(握る強さ)、`app.value("focus")`(集中度)。

Python から直接書くこともできます:

```python
import brainpuppet as bp
hub = bp.Hub(bp.open_source("dummy"))
rules = bp.Rules(hub, path="robot.json")
@rules.action("wave")                      # {"call": "wave"} で呼ばれる
def wave(args, ctx): ...
hub.run()
```

## 3D モデル

**VRM(VRoid など)**:ファイルに書かれた「人型の対応表」と「表情」を読むので、ボーンの名前に関係なく動きます。ボクシングではスタート画面の「あなたのキャラクター」から .vrm / .glb を選べます。
**見た目**:`createStage({ bloom: true })` で光のにじみ、標準で色の調整(ACES)とまわりの映り込みが入ります。

`?model=models/xxx.vrm` を付けて開くと、自分のモデルを使えます。VRM・Mixamo・body.glb のボーン名は自動で見つけます。
body.glb にはアニメーションが入っていないので、次のアニメーションをプログラムで作っています(`clips.js`。`addClip` で追加できます):
立つ・構え・歩く・走る・左右パンチ・必殺ブロー・ガード・左右に避ける・屈む・ジャンプ・左右を向く・手を握る/開く・手を振る

## ファイルの構成

```
brainpuppet/            Python 側
  launcher.py           かんたん起動版(画面で機材を選ぶ)
  remote.py             外のプログラムから合図を送る(CueSender)
  lsl.py                LSL のストリームを入力にする、マーカーを合図にする
  sources.py            デバイス(内蔵ダミー / BrainFlow)
  arduino.py            Arduino の筋電セット
  check.py              設定の点検(つないだ機材では出ない合図を探す)
  state.py              電極の状態、集中度・リラックス度
  cues.py               最初から入っている合図
  custom.py             自作の合図
  recorder.py           録画と再生
  hub.py                全体をまとめてブラウザへ配信
  web/                  ブラウザ側
    launcher.html, js/launcher.js   かんたん起動版の画面
    index.html          開発画面(?obs=1 で配信用の緑背景)
    boxing.html, boxing.js   ボクシングのデモ
    configs/            結び付けの設定ファイル(playground.json, boxing.json)
    js/link.js          Python とつなぐ(つながらなければブラウザ内シミュレーター)
    js/bindings.js      合図と反応の結び付け
    js/avatar.js        3D モデル(ボーンを自動で見つける)
    js/clips.js         プログラムで作ったアニメーション
    js/motions.js       Mixamo などのモーションを読み込んで、手元のモデルに当てはめる
    js/effects.js       エフェクト
    js/keyboard.js      キーボードとスライダー
    js/debug.js         デバッグ画面
    models/body.glb     同梱の全身モデル
tests/                  テスト(pytest と node tests/js/bindings.test.mjs)
app/                    配布用アプリを作る設定(PyInstaller)
docs/                   外から合図を送る方法、新しい機材を足す方法、VRChat
```

## できること・できないこと

- 集中度・リラックス度は、脳波の帯域の比から出す**目安**です。人によって、また日によって動き方が違います
- 食いしばり・まばたき・拳は**筋肉の信号**、頭の傾きは**傾きセンサー**で取っています。「脳波だけで操作」するものではありません
- 実機での検出のしきい値: Arduino UNO R4 Minima + Grove EMG Detector(左腕 1 本)で「左の拳」が反応することを確かめ、その値で初期値を合わせました。握り続けたときに「握った」が続くかは、まだ実機で確かめていません。Muse・Cyton は未調整です。感度スライダーで合わせてください
- Arduino の筋電セット: 本物の Arduino UNO R4 Minima + Grove EMG Detector で、つなぐ → 装着チェック → 握ると反応、まで確かめました。サーボ(ロボットアーム)・右腕(センサー 2 個)は未確認です
- エンタメ・研究・趣味のためのものです。医療目的には使わないでください

## ほかの機材・将来の BCI とつなぐ

- **合図だけ送る**:外のプログラムから OSC や WebSocket で「jump」(正確性 0.85)のような合図を送ると、内蔵の合図と同じように使えます。
  将来の BCI(考えた言葉や「やりたいこと」を読み取る機材)の結果もこれでつなげます → [docs/external_cues.md](docs/external_cues.md)、見本 `examples/send_cues.py`
- **信号を渡す**:`Source` を 1 つ書けば、合図の検出・調整・装着チェックまで全部使えます → [docs/adding_devices.md](docs/adding_devices.md)、見本 `examples/my_device.py`
- **LSL**:研究用の脳波計・筋電計の多くが使う LSL(Lab Streaming Layer)のストリームを、そのまま入力にできます。
  `brainpuppet run --board lsl:type=EEG`(`pip install pylsl` が必要)。文字のマーカーは `--lsl-markers type=Markers` で外からの合図になります
- **VRChat**:合図で VRChat のアバターを動かせます(ジャンプ、歩く、向きを変える、チャット、アバターのパラメーター)。
  かんたん起動版の「遊ぶ → VRChat に送る」→ [docs/vrchat.md](docs/vrchat.md)

English: [README.en.md](https://github.com/ut181749ut/brainpuppet/blob/main/README.en.md)

## ライセンス

[Apache License 2.0](https://github.com/ut181749ut/brainpuppet/blob/main/LICENSE) です。個人でも会社でも、ゲームや配信・商品に組み込むときも、無料で使えます。
使うときは LICENSE と [NOTICE](https://github.com/ut181749ut/brainpuppet/blob/main/NOTICE) を一緒に入れてください。

「brainpuppet」の名前を使う許可は含まれていません。改変したものを配るときは、別の名前を付けてください。
改良を送ってくれる方は [CONTRIBUTING.md](https://github.com/ut181749ut/brainpuppet/blob/main/CONTRIBUTING.md) を読んでください。

3D 表示に使う three.js(r160、MIT ライセンス)を `web/vendor/three/` に同梱しているので、インターネットにつながっていなくても動きます。
