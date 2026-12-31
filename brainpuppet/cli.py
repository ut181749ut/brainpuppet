# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""コマンドライン。

    brainpuppet run                          # 内蔵ダミーで起動(デバイス不要)
    brainpuppet run --board MUSE_2_BOARD     # Muse 2
    brainpuppet run --board CYTON_BOARD --serial-port COM3 --emg-channels 6,7
    brainpuppet run --board arduino:COM3     # Arduino の筋電セット(脳波計なし)
    brainpuppet devices                      # 対応機器の一覧
    brainpuppet                              # かんたん起動版(画面で機材を選ぶ)
"""
from __future__ import annotations

import argparse
import sys

from . import __version__
from .hub import Hub
from .sources import open_source

PAGES = {"run": "", "console": ""}


def _ints(s):
    return [int(v) for v in s.split(",") if v.strip()] if s else None


def add_common(p):
    p.add_argument("--board", default="dummy",
                   help="dummy(内蔵ダミー・既定) / SYNTHETIC_BOARD(BrainFlow のダミー) / MUSE_2_BOARD / "
                        "MUSE_S_BOARD / CYTON_BOARD / arduino:ポート名(筋電セット) / lsl:type=EEG(LSL) / replay:録画ファイル")
    p.add_argument("--serial-port", default="", help="Cyton のドングル(COM3, /dev/ttyUSB0 など)")
    p.add_argument("--mac-address", default="", help="Muse などの Bluetooth アドレス(省略可)")
    p.add_argument("--emg-channels", default="", help="筋電として使うチャンネル番号(0 始まり, 例: 6,7 = 左,右)")
    p.add_argument("--emg-signal", choices=["raw", "envelope"], default=None,
                   help="arduino: のとき、筋電センサーの出力の種類(raw=生の波形 / envelope=力の大きさ)。"
                        "Arduino が知らせてくれるので、ふつうは省略")
    p.add_argument("--emg-rate", type=int, default=None, help="arduino: のとき、1 秒あたりの測定回数(既定 500)")
    p.add_argument("--eeg-channels", default="", help="脳波として使うチャンネル番号(省略で全部)")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="ブラウザを自動で開かない")
    p.add_argument("--calibrate", action="store_true", help="起動したらすぐキャリブレーションする")
    p.add_argument("--calibration-file", default=None,
                   help="キャリブレーション結果の保存先(次回から自動で読み込む)")
    p.add_argument("--user-dir", default=None, help="自分の設定・モデルを置いたフォルダ(/user/ で読める)")
    p.add_argument("--cues-file", default="custom_cues.json", help="自作の合図の保存先")
    p.add_argument("--loop", action="store_true", help="replay: のとき最後まで行ったら最初から")
    p.add_argument("--osc-in", type=int, default=None,
                   help="外のアプリや BCI から OSC で合図を受け取るポート(例 9100)。/bp/cue 名前 [正確性]、/bp/value 名前 値")
    p.add_argument("--lsl-markers", default=None,
                   help="LSL の文字のマーカーを外からの合図として受け取る(例 type=Markers)。pip install pylsl が必要")
    p.add_argument("--quiet", action="store_true")


def make_hub(a, page=""):
    try:
        src = open_source(a.board, serial_port=a.serial_port, mac_address=a.mac_address,
                          emg_channels=_ints(a.emg_channels), eeg_channels=_ints(a.eeg_channels),
                          loop=getattr(a, "loop", False), emg_kind=getattr(a, "emg_signal", None),
                          emg_rate=getattr(a, "emg_rate", None))
    except (ImportError, ValueError, FileNotFoundError) as e:
        sys.exit(f"[エラー] {e}")
    hub = Hub(src, port=a.port, open_browser=not a.no_browser, page=page, user_dir=a.user_dir,
              calibration_file=a.calibration_file, custom_file=a.cues_file, verbose=not a.quiet,
              osc_in=a.osc_in)
    if a.lsl_markers:
        from .lsl import LSLMarkers
        try:
            LSLMarkers(hub, a.lsl_markers)
        except (ImportError, ValueError) as e:
            sys.exit(f"[エラー] {e}")
    return hub


def cmd_run(a):
    hub = make_hub(a, a.page)
    if a.record:
        print(f"[録画] {hub.recorder.start()}")
    try:
        hub.run(calibrate=a.calibrate)
    finally:
        if a.record and (saved := hub.recorder.path):
            print(f"\n[保存] {saved}")


def cmd_devices(a):
    print("内蔵: dummy(ダミー。脳波 4ch + 筋電 2ch + 傾き。キーボードで合図を起こせる)")
    print("BrainFlow(pip install brainflow が必要):")
    rows = [("SYNTHETIC_BOARD", "BrainFlow のダミー(脳波 8ch + 傾き)"),
            ("MUSE_2_BOARD / MUSE_S_BOARD", "Muse(脳波 4ch: TP9 AF7 AF8 TP10)。拳(筋電)は使えません"),
            ("CYTON_BOARD", "OpenBCI Cyton(8ch + 傾き)。--serial-port と --emg-channels を指定")]
    for k, v in rows:
        print(f"  {k:28s} {v}")
    print("Arduino の筋電セット: --board arduino:COM3(Linux / Mac は arduino:/dev/ttyACM0 など)")
    print("  脳波計なし。腕の筋電 2ch(A0=左, A1=右)だけ。まばたき・食いしばり・集中度などは使えません")
    print("  スケッチ: https://github.com/ut181749ut/brainpuppet/tree/main/examples/arduino/brainpuppet_emg")
    print("録画の再生: --board replay:ファイル名.npz")


def cmd_ai_rules(a):
    """Print the rules file for AI coding assistants (save it as AGENTS.md, CLAUDE.md or a Cursor rule)."""
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ai_rules.md")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if a.out:
        if os.path.exists(a.out):                     # 利用者が書いたものを消さない
            sys.exit(f"[エラー] {a.out} はもうあります。別の名前にするか、中身を自分で足してください"
                     f"(brainpuppet ai-rules で表示できます)\n"
                     f"  {a.out} already exists. Choose another name, or paste the rules in yourself.")
        with open(a.out, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"{a.out} に書きました / wrote {a.out}")
        return
    sys.stdout.write(text)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="brainpuppet", description="脳波と筋電で 3D モデルを動かす")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("start", help="かんたん起動版(画面で機材を選んで遊ぶ。何も付けずに起動したときも、これ)")
    p.add_argument("--port", type=int, default=None, help="画面のポート(既定: 8765 から空いているもの)")
    p.add_argument("--no-browser", action="store_true", help="ブラウザを開かない")
    p.add_argument("--duration", type=float, default=None, help=argparse.SUPPRESS)   # 動作確認用: 指定秒で終わる
    p.add_argument("--osc-in", type=int, default=9100, help="外から OSC で合図を受け取るポート(既定 9100。0 で受け取らない)")
    p.set_defaults(fn=lambda a: __import__("brainpuppet.launcher", fromlist=["main"]).main(
        port=a.port, open_browser=not a.no_browser, duration=a.duration, osc_in=a.osc_in or None))
    p = sub.add_parser("setup-path", help="Windows: `brainpuppet` コマンドが見つからないときに、PATH に追加する")
    p.set_defaults(fn=lambda a: sys.exit(__import__("brainpuppet.winpath", fromlist=["setup_path"]).setup_path()))
    p = sub.add_parser("run", help="起動して開発用の画面を開く")
    add_common(p)
    p.add_argument("--page", default="", help="開くページ(例: boxing.html)")
    p.add_argument("--record", action="store_true", help="起動と同時に録画する(recordings/ に保存)")
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("devices", help="対応機器の一覧")
    p.set_defaults(fn=cmd_devices)
    p = sub.add_parser("ai-rules", help="AI のコーディング支援に読ませる使い方ルール(英語)を表示する。"
                                        "例: brainpuppet ai-rules --out AGENTS.md")
    p.add_argument("--out", default="", help="表示する代わりに、このファイルに書く(例: AGENTS.md、CLAUDE.md)")
    p.set_defaults(fn=cmd_ai_rules)
    _extend(sub)
    a = ap.parse_args(argv)
    if a.cmd is None:                     # ダブルクリックや、コマンドだけで起動したとき
        from .launcher import main as start
        start()
        return
    a.fn(a)


def _extend(sub):
    """後の段階で足すコマンド(録画・ボクシング・自作の合図)。"""
    for mod in ("recorder", "custom", "rules"):
        try:
            m = __import__(f"brainpuppet.{mod}", fromlist=["add_cli"])
            if hasattr(m, "add_cli"):
                m.add_cli(sub, add_common, make_hub)
        except ImportError:
            pass
    p = sub.add_parser("boxing", help="ボクシングのデモ")
    add_common(p)
    p.set_defaults(fn=lambda a: make_hub(a, "boxing.html").run(calibrate=a.calibrate))


if __name__ == "__main__":
    main()
