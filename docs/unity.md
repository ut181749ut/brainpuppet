# Unity で合図を受け取る

brainpuppet の合図(握った・まばたき など)と値(握る強さ・集中度 など)を、Unity のゲームで受け取ります。
C# のファイル 1 つ(`integrations/unity/Brainpuppet.cs`)を入れるだけで、追加のパッケージはいりません。

> エンタメ用です。医療機器ではありません。操作は脳波と筋電(と傾きセンサー)で行います。

## 準備

1. `integrations/unity/Brainpuppet.cs` を、Unity のプロジェクトの `Assets` フォルダに入れる
2. シーンに空の GameObject を作り、「Add Component」→ **Brainpuppet** を付ける
3. brainpuppet を起動する(かんたん起動版でも `brainpuppet` でも。機材なしでも試せます)
4. Unity で再生 ▶。Console に `[brainpuppet] つながりました` が出れば OK(Inspector の「Log」にチェック)

## 画面だけで結び付ける(コードなし)

Brainpuppet の Inspector の **Cues** に行を足して、

- **Cue**:合図の名前(`fist_left` など)
- **On Cue**:呼びたい関数(GameObject をドラッグして関数を選ぶ)。引数(float)には合図の強さ(0〜1)が入ります

## コードで受け取る

```csharp
void Start()
{
    Brainpuppet.Instance.OnCue += (name, json) =>
    {
        if (name == "fist_left") Punch();
    };
}

void Update()
{
    float grip = Brainpuppet.Instance.Value("fist_left");   // 握る強さ 0〜1
    float focus = Brainpuppet.Instance.Value("focus");      // 集中度 0〜1
    transform.localScale = Vector3.one * (1f + grip);
}
```

合図の名前: `fist_left`、`fist_right`、`blink`、`clench`、`eyes_closed`、`tilt_left`、`tilt_right`、`focus_up`、`relax_up`、自分で覚えさせた合図の名前。

## 設定

- **Url**:`ws://127.0.0.1:8765/ws`。ランチャーのアドレスが 8765 以外なら、そのポートに変える
- つながらなくても、3 秒ごとにつなぎ直します(brainpuppet をあとから起動しても大丈夫)

## 対応

Windows / Mac / Linux のエディタとビルド。WebGL は未対応です。
