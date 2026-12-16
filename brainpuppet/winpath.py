# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""Windows で pip install したあと「brainpuppet」コマンドが見つからない問題を直す。

pip が brainpuppet.exe を置いたフォルダ(Scripts)が PATH に入っていないと、
`brainpuppet` と打っても見つからない。そのフォルダをユーザーの PATH に足す。
"""
from __future__ import annotations

import os
import sys
import sysconfig


def scripts_dir() -> str | None:
    """brainpuppet.exe が置かれたフォルダ。見つからなければ None。"""
    cands = []
    for scheme in (f"{os.name}_user", None):
        try:
            cands.append(sysconfig.get_path("scripts", scheme) if scheme else sysconfig.get_path("scripts"))
        except KeyError:
            pass
    for d in cands:
        if d and os.path.exists(os.path.join(d, "brainpuppet.exe" if os.name == "nt" else "brainpuppet")):
            return os.path.normpath(d)
    return None


def _norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.expandvars(p.strip()))) if p.strip() else ""


def on_path(d: str) -> bool:
    return _norm(d) in {_norm(p) for p in os.environ.get("PATH", "").split(os.pathsep)}


def _home() -> str:
    return os.environ.get("BRAINPUPPET_HOME") or os.path.join(os.path.expanduser("~"), ".brainpuppet")


def hint(ask=None):
    """python -m brainpuppet で起動したとき、`brainpuppet` コマンドが使えない状態なら、
    最初の 1 回だけ「使えるようにしますか？」と聞く。端末でないとき(ダブルクリック等)は一言知らせるだけ。"""
    if os.name != "nt" or sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        return            # 仮想環境(かんたん起動の .bat など)の中では聞かない
    d = scripts_dir()
    if not d or on_path(d):
        return
    marker = os.path.join(_home(), "asked_path")
    interactive = sys.stdin is not None and sys.stdin.isatty() and sys.stdout is not None and sys.stdout.isatty()
    if os.path.exists(marker) or not interactive:
        print("[brainpuppet] ヒント: `python -m brainpuppet setup-path` を一度実行すると、"
              "次から `brainpuppet` だけで起動できます。", flush=True)
        return
    try:
        os.makedirs(_home(), exist_ok=True)
        open(marker, "w", encoding="utf-8").write("1")
    except OSError:
        pass
    try:
        ans = (ask or input)("[brainpuppet] 次から `brainpuppet` と打つだけで起動できるようにしますか？ [Y/n] ")
    except (EOFError, KeyboardInterrupt):
        print()
        return
    if ans.strip().lower() in ("", "y", "yes", "はい"):
        try:
            setup_path()
        except Exception as e:     # 設定できなくても、起動は続ける
            print(f"設定できませんでした: {e}\n`python -m brainpuppet setup-path` でもう一度試せます。")
    else:
        print("あとで `python -m brainpuppet setup-path` でも設定できます。")


def setup_path() -> int:
    if os.name != "nt":
        print("この設定は Windows 用です。")
        return 0
    d = scripts_dir()
    if not d:
        print("brainpuppet.exe の場所が見つかりませんでした。`python -m brainpuppet` で起動してください。")
        return 1
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0,
                        winreg.KEY_READ | winreg.KEY_WRITE) as k:
        try:
            cur, typ = winreg.QueryValueEx(k, "Path")
        except FileNotFoundError:
            cur, typ = "", winreg.REG_EXPAND_SZ
        parts = [p for p in cur.split(";") if p.strip()]
        if _norm(d) in {_norm(p) for p in parts}:
            print(f"もう設定されています: {d}\nターミナルを開き直すと `brainpuppet` で起動できます。")
            return 0
        winreg.SetValueEx(k, "Path", 0, typ if typ in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) else winreg.REG_EXPAND_SZ,
                          ";".join(parts + [d]))
    try:   # 開いているほかのアプリにも PATH が変わったことを知らせる
        import ctypes
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 0x0002, 3000, None)
    except Exception:
        pass
    print(f"ユーザーの PATH に追加しました: {d}\n"
          "ターミナルを一度閉じて開き直すと、`brainpuppet` だけで起動できます。")
    return 0
