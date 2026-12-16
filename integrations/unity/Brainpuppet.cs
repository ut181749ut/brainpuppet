// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// brainpuppet の合図(握った・まばたき など)と値(握る強さ・集中度 など)を、Unity で受け取る部品。
// 使い方: docs/unity.md
//   1. このファイルを Unity のプロジェクトの Assets に入れる
//   2. 空の GameObject に「Brainpuppet」を付ける
//   3. Inspector の「Cues」に合図の名前(fist_left など)と、呼びたい関数を登録する
//      コードからなら: Brainpuppet.Instance.OnCue += (name, data) => { ... };  Brainpuppet.Instance.Value("focus")
// brainpuppet(Python)を起動しておくと(機材なしでも可)、合図が届きます。
// Windows / Mac / Linux のビルドとエディタで動きます(WebGL は未対応)。
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Net.WebSockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using UnityEngine;
using UnityEngine.Events;

[Serializable]
public class BrainpuppetCueEvent : UnityEvent<float> { }   // 引数は合図の強さ(0〜1。ないときは 1)

[Serializable]
public class BrainpuppetCueBinding
{
    [Tooltip("合図の名前。fist_left / fist_right / blink / clench / eyes_closed / tilt_left / tilt_right / 自分で覚えさせた合図の名前")]
    public string cue = "fist_left";
    public BrainpuppetCueEvent onCue = new BrainpuppetCueEvent();
}

public class Brainpuppet : MonoBehaviour
{
    public static Brainpuppet Instance { get; private set; }

    [Tooltip("brainpuppet の画面のアドレス(ランチャーに出ているポート)")]
    public string url = "ws://127.0.0.1:8765/ws";
    [Tooltip("合図と、そのとき呼ぶ関数")]
    public List<BrainpuppetCueBinding> cues = new List<BrainpuppetCueBinding>();
    [Tooltip("ログを出す")]
    public bool log = false;

    /// <summary>合図が来たとき(メインスレッドで呼ばれる)。name と、届いた中身(JSON の文字列)。</summary>
    public event Action<string, string> OnCue;
    /// <summary>つながっているか。</summary>
    public bool Connected { get; private set; }
    /// <summary>最後に届いた合図の名前。</summary>
    public string LastCue { get; private set; } = "";

    readonly ConcurrentQueue<string> inbox = new ConcurrentQueue<string>();
    readonly Dictionary<string, float> values = new Dictionary<string, float>();
    CancellationTokenSource cts;

    /// <summary>今の値(0〜1)。fist_left / fist_right / focus / relax / tilt など。届いていなければ 0。</summary>
    public float Value(string name) => values.TryGetValue(name, out var v) ? v : 0f;

    void Awake() { Instance = this; }

    void OnEnable()
    {
        cts = new CancellationTokenSource();
        _ = Run(cts.Token);
    }

    void OnDisable()
    {
        cts?.Cancel();
        Connected = false;
    }

    async Task Run(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            using (var ws = new ClientWebSocket())
            {
                try
                {
                    await ws.ConnectAsync(new Uri(url), ct);
                    Connected = true;
                    if (log) Debug.Log("[brainpuppet] つながりました " + url);
                    var buf = new byte[1 << 16];
                    var sb = new StringBuilder();
                    while (ws.State == WebSocketState.Open && !ct.IsCancellationRequested)
                    {
                        var r = await ws.ReceiveAsync(new ArraySegment<byte>(buf), ct);
                        if (r.MessageType == WebSocketMessageType.Close) break;
                        sb.Append(Encoding.UTF8.GetString(buf, 0, r.Count));
                        if (r.EndOfMessage) { inbox.Enqueue(sb.ToString()); sb.Clear(); }
                    }
                }
                catch (OperationCanceledException) { }
                catch (Exception e)
                {
                    if (log) Debug.Log("[brainpuppet] つながりません(brainpuppet を起動してください): " + e.Message);
                }
                Connected = false;
            }
            try { await Task.Delay(3000, ct); } catch (OperationCanceledException) { }
        }
    }

    void Update()
    {
        while (inbox.TryDequeue(out var text))
        {
            var type = Str(text, "type");
            if (type == "event")
            {
                var name = Str(text, "name");
                if (string.IsNullOrEmpty(name)) continue;
                LastCue = name;
                var strength = Num(text, "strength", 1f);
                if (log) Debug.Log($"[brainpuppet] 合図 {name} ({strength:0.00})");
                foreach (var b in cues)
                    if (b != null && b.cue == name) b.onCue?.Invoke(strength);
                OnCue?.Invoke(name, text);
            }
            else if (type == "state")
            {
                ReadValues(text);
            }
        }
    }

    // ---- 小さな JSON の読み取り(合図のメッセージは形が決まっているので、これで足りる) ----
    static string Str(string json, string key)
    {
        var k = "\"" + key + "\"";
        int i = json.IndexOf(k, StringComparison.Ordinal);
        if (i < 0) return null;
        i = json.IndexOf(':', i + k.Length);
        if (i < 0) return null;
        i = json.IndexOf('"', i + 1);
        if (i < 0) return null;
        var sb = new StringBuilder();
        for (int j = i + 1; j < json.Length; j++)
        {
            char c = json[j];
            if (c == '\\' && j + 1 < json.Length)
            {
                char n = json[++j];
                if (n == 'u' && j + 4 < json.Length) { sb.Append((char)Convert.ToInt32(json.Substring(j + 1, 4), 16)); j += 4; }
                else sb.Append(n == 'n' ? '\n' : n == 't' ? '\t' : n);
            }
            else if (c == '"') return sb.ToString();
            else sb.Append(c);
        }
        return null;
    }

    static float Num(string json, string key, float dflt)
    {
        var k = "\"" + key + "\"";
        int i = json.IndexOf(k, StringComparison.Ordinal);
        if (i < 0) return dflt;
        i = json.IndexOf(':', i + k.Length) + 1;
        int j = i;
        while (j < json.Length && (char.IsDigit(json[j]) || "+-.eE ".IndexOf(json[j]) >= 0)) j++;
        return float.TryParse(json.Substring(i, j - i).Trim(), System.Globalization.NumberStyles.Float,
            System.Globalization.CultureInfo.InvariantCulture, out var v) ? v : dflt;
    }

    void ReadValues(string json)
    {
        int i = json.IndexOf("\"values\"", StringComparison.Ordinal);
        if (i < 0) return;
        int a = json.IndexOf('{', i), b = json.IndexOf('}', a + 1);
        if (a < 0 || b < 0) return;
        foreach (var part in json.Substring(a + 1, b - a - 1).Split(','))
        {
            var kv = part.Split(':');
            if (kv.Length != 2) continue;
            var name = kv[0].Trim().Trim('"');
            if (float.TryParse(kv[1].Trim(), System.Globalization.NumberStyles.Float,
                System.Globalization.CultureInfo.InvariantCulture, out var v))
                values[name] = v;
        }
    }
}
