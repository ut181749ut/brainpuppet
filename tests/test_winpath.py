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


def test_first_run_asks_once(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(wp.os, "name", "nt")
    monkeypatch.setenv("BRAINPUPPET_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(wp.sys, "base_prefix", wp.sys.prefix)
    monkeypatch.setattr(wp, "scripts_dir", lambda: str(tmp_path / "Scripts"))
    monkeypatch.setattr(wp, "on_path", lambda d: False)
    monkeypatch.setattr(wp.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(wp.sys.stdout, "isatty", lambda: True, raising=False)
    done = []
    monkeypatch.setattr(wp, "setup_path", lambda: done.append(1) or 0)
    asked = []
    wp.hint(ask=lambda q: asked.append(q) or "")      # Enter だけ = はい
    assert len(asked) == 1 and done == [1]
    wp.hint(ask=lambda q: asked.append(q) or "")      # 2 回目は聞かない(ヒントだけ)
    assert len(asked) == 1 and done == [1]
    assert "setup-path" in capsys.readouterr().out


def test_first_run_no(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(wp.os, "name", "nt")
    monkeypatch.setenv("BRAINPUPPET_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(wp.sys, "base_prefix", wp.sys.prefix)
    monkeypatch.setattr(wp, "scripts_dir", lambda: str(tmp_path / "Scripts"))
    monkeypatch.setattr(wp, "on_path", lambda d: False)
    monkeypatch.setattr(wp.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(wp.sys.stdout, "isatty", lambda: True, raising=False)
    done = []
    monkeypatch.setattr(wp, "setup_path", lambda: done.append(1) or 0)
    wp.hint(ask=lambda q: "n")
    assert done == [] and "あとで" in capsys.readouterr().out
