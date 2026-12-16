# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""setup-path: ユーザーの PATH に Scripts フォルダを 1 回だけ足す(Windows のレジストリはニセモノで試す)。"""
import sys
import types

import brainpuppet.winpath as wp


def test_setup_path_adds_once(monkeypatch, tmp_path, capsys):
    store = {"Path": (r"C:\Windows;C:\Tools", 2)}
    fake = types.SimpleNamespace(
        HKEY_CURRENT_USER=0, KEY_READ=1, KEY_WRITE=2, REG_SZ=1, REG_EXPAND_SZ=2,
        OpenKey=lambda *a: types.SimpleNamespace(__enter__=None),
    )

    class Key:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    fake.OpenKey = lambda *a: Key()
    fake.QueryValueEx = lambda k, name: store[name]
    fake.SetValueEx = lambda k, name, _r, typ, val: store.__setitem__(name, (val, typ))
    monkeypatch.setitem(sys.modules, "winreg", fake)
    monkeypatch.setattr(wp.os, "name", "nt")
    d = str(tmp_path)
    monkeypatch.setattr(wp, "scripts_dir", lambda: d)

    assert wp.setup_path() == 0
    assert store["Path"][0] == r"C:\Windows;C:\Tools;" + d and store["Path"][1] == 2
    assert wp.setup_path() == 0                     # 2 回目は足さない
    assert store["Path"][0].count(d) == 1
    assert "もう設定されています" in capsys.readouterr().out
