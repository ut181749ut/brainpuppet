# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""配布用アプリの入り口(PyInstaller でこのファイルから .exe / .app を作ります)。

ダブルクリックすると、かんたん起動版がブラウザで開きます。
"""
import multiprocessing
import sys

from brainpuppet.cli import main

def already_running(port: int = 8765) -> bool:
    """brainpuppet のかんたん起動版が、もうこの PC で動いているか"""
    try:
        from urllib.request import urlopen
        with urlopen(f"http://127.0.0.1:{port}/launcher.html", timeout=1.5) as r:
            return b"brainpuppet" in r.read(4000)
    except Exception:
        return False


if __name__ == "__main__":
    multiprocessing.freeze_support()          # Windows の .exe で必要
    args = sys.argv[1:]
    if not args and already_running():
        # もう 1 回ダブルクリックした → 2 つ目は起動せず、動いているほうの画面を開く
        import time
        import webbrowser
        print("brainpuppet はもう動いています。ブラウザでその画面を開きます。")
        webbrowser.open("http://localhost:8765/launcher.html")
        time.sleep(4)
        sys.exit(0)
    try:
        main(args)
    except SystemExit as e:                   # エラーで終わるとき、黒い窓がすぐ閉じて理由が読めない、を防ぐ
        if e.code not in (0, None):
            if isinstance(e.code, str):
                print(e.code)
            input("\nEnter キーを押すと閉じます")
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"\nエラーで止まりました: {e}")
        input("Enter キーを押すと閉じます")
