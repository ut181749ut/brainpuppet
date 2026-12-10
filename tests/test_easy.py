# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""bp.App: 機材を探す・合図を覚える・覚えた合図が届く・2 回目は覚え直さない。"""
import os
import subprocess
import sys
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = textwrap.dedent('''
    import brainpuppet as bp
    app = bp.App("dummy", port=0)
    app.teach("アッパー", reps=3)
    got = []
    @app.on("アッパー")
    def upper():
        got.append(1)
    app.run(seconds=SECONDS)
    print("GOT", len(got))
''')


def run(home, seconds):
    env = dict(os.environ, BRAINPUPPET_HOME=home, PYTHONPATH=ROOT)
    out = subprocess.run([sys.executable, "-c", SCRIPT.replace("SECONDS", str(seconds))],
                         env=env, capture_output=True, text=True, timeout=120)
    return out.stdout + out.stderr


def test_app_teach_then_reuse(tmp_path):
    home = str(tmp_path / "home")
    first = run(home, 45)
    assert "覚えました: アッパー" in first, first
    assert os.path.exists(os.path.join(home, "devices", "keyboard", "custom_cues.json"))
    second = run(home, 3)
    assert "を覚えます" not in second, second      # もう覚えているので、録り直さない
    assert "動いています" in second
