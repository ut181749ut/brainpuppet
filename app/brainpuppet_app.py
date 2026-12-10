# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""配布用アプリの入り口(PyInstaller でこのファイルから .exe / .app を作ります)。

ダブルクリックすると、かんたん起動版がブラウザで開きます。
"""
import multiprocessing
import sys

from brainpuppet.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()          # Windows の .exe で必要
    try:
        main(sys.argv[1:])
    except Exception as e:                    # 黒い窓がすぐ閉じて理由が読めない、を防ぐ
        import traceback
        traceback.print_exc()
        print(f"\nエラーで止まりました: {e}")
        input("Enter キーを押すと閉じます")
