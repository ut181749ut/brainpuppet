# Scratch(TurboWarp)で合図を受け取る

brainpuppet の合図(握った・まばたき など)で、Scratch のスプライトを動かせます。
本家の Scratch は外部の拡張機能を読み込めないので、Scratch の改良版エディタ **TurboWarp**(https://turbowarp.org 、無料)を使います。

> エンタメ用です。医療機器ではありません。操作は脳波と筋電(と傾きセンサー)で行います。

## 準備

1. brainpuppet を起動する(かんたん起動版でも `brainpuppet` でも。機材なしでも試せます)
2. https://turbowarp.org を開く
3. 左下の「拡張機能を追加」→「カスタム拡張機能」
4. 「ファイル」で `integrations/scratch/brainpuppet.js` を選ぶ(または「テキスト」に中身を貼り付ける)。
   ファイルはここからダウンロードできます(ページを開いて右クリック→名前を付けて保存):

   ```
   https://raw.githubusercontent.com/ut181749ut/brainpuppet/main/integrations/scratch/brainpuppet.js
   ```

   ※「URL」で読み込むと、TurboWarp の決まりでサンドボックスの中で動くため、この拡張機能は使えません
5. **「サンドボックスなしで実行する」にチェック**を入れて「読み込む」
6. ブラウザが「ローカルネットワークへのアクセス」を聞いてきたら「許可」

## ブロック

| ブロック | 説明 |
|---|---|
| 合図 [fist_left] が来たとき | その合図が来たら動く。自分で覚えさせた合図の名前も入れられます |
| [fist_left] の値 | 今の値(0〜1)。握る強さ(fist_left / fist_right)、集中度(focus)、リラックス度(relax) |
| 最後の合図 | 最後に来た合図の名前 |
| brainpuppet につながっている | つながっていれば「はい」 |
| ポート [8765] の brainpuppet につなぐ | ランチャーのアドレスが 8765 以外のとき(`http://localhost:8766/...` なら 8766) |

合図の名前: `fist_left`(左の拳)、`fist_right`(右の拳)、`blink`(まばたき)、`clench`(食いしばり)、`eyes_closed`(目を閉じる)、`tilt_left` / `tilt_right`(頭の傾き)、`focus_up` / `relax_up`(集中・リラックス)。
機材なしのときは、ランチャーの画面のキーボード(F / J など)で合図を出せます。

## 例

- 「合図 [fist_left] が来たとき → 10 歩動かす」
- 「ずっと → x 座標を ([fist_right] の値 × 200) にする」

## 安全について

この拡張機能は合図を**見るだけ**です。TurboWarp から brainpuppet に命令を送っても無視されます(よそのサイトからロボットなどを動かされないため)。
受け付けるのは `https://turbowarp.org` と PenguinMod だけで、ほかのサイトからはつながりません。
