# Copyright 2026 ut181749ut. SPDX-License-Identifier: Apache-2.0
"""examples/ の見本が、機材なしでそのまま動くこと(AI や人がコピーして使うので、壊れていないことを確かめる)。"""
import os
import subprocess
import sys
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 見本を書き換えずに試す: 機材なし・空いているポート・数秒で終わる、にして、途中で合図を起こす
RUNNER = textwrap.dedent('''
    import runpy, sys, time
    import brainpuppet as bp
    from brainpuppet import easy
    seconds, path = float(sys.argv[1]), sys.argv[2]
    init, run = easy.App.__init__, easy.App.run
    def new_init(self, device="auto", port=8765, browser=False):
        init(self, "dummy", 0, False)
        t0, done = time.monotonic(), set()
        def hook():
            t = time.monotonic() - t0
            for at, cue in ((1.5, "fist_left"), (2.5, "fist_right"), (3.5, "blink")):
                if t > at and cue not in done:
                    done.add(cue)
                    self.hub.source.inject(cue)
        self.hub.tick_hooks.append(hook)
    easy.App.__init__ = new_init
    easy.App.run = lambda self, s=None: run(self, seconds)
    sys.argv = [path]
    runpy.run_path(path, run_name="__main__")
''')


def run_example(name, tmp_path, seconds=6):
    env = dict(os.environ, BRAINPUPPET_HOME=str(tmp_path / "home"), PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8")
    out = subprocess.run([sys.executable, "-c", RUNNER, str(seconds), os.path.join(ROOT, "examples", name)],
                         env=env, capture_output=True, text=True, timeout=180, encoding="utf-8")
    text = out.stdout + out.stderr
    assert out.returncode == 0 and "Traceback" not in text, text
    return text


def test_try_without_hardware(tmp_path):
    text = run_example("try_without_hardware.py", tmp_path)
    assert "cue: fist_left" in text and "cue: fist_right" in text, text


def test_read_values(tmp_path):
    text = run_example("read_values_every_second.py", tmp_path)
    assert text.count("focus ") >= 3, text


def test_fist_to_keyboard_key(tmp_path):
    text = run_example("fist_to_keyboard_key.py", tmp_path)
    assert "press" in text and "press w" in text and "release w" in text, text


def test_teach_custom_gesture(tmp_path):
    text = run_example("teach_custom_gesture.py", tmp_path, seconds=100)
    assert "覚えました: uppercut" in text, text
    assert "uppercut!" in text, text


def test_vtube_studio(tmp_path):
    text = run_example("vtube_studio_avatar.py", tmp_path)
    assert "BP_FistLeft" in text and "BP_PunchLeft" in text, text


def test_vrchat(tmp_path):
    text = run_example("vrchat_avatar_osc.py", tmp_path)
    assert "/input/Jump" in text and "/avatar/parameters/BP_FistL" in text, text


def test_arduino_servo(tmp_path):
    text = run_example("arduino_servo_robot.py", tmp_path)
    assert "S0:160" in text, text


def test_send_osc(tmp_path):
    import socket
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.bind(("127.0.0.1", 9000))
    except OSError:
        pytest.skip("9000 番が使われている")
    sock.settimeout(0.2)
    proc_out = {}
    import threading
    t = threading.Thread(target=lambda: proc_out.setdefault("text", run_example("send_osc_to_other_apps.py", tmp_path)))
    t.start()
    got = b""
    while t.is_alive():
        try:
            got += sock.recv(4096)
        except socket.timeout:
            pass
    sock.close()
    assert "text" in proc_out
    assert b"/brainpuppet/focus" in got and b"/brainpuppet/cue" in got and b"fist_left" in got


def test_websocket_client(tmp_path):
    pytest.importorskip("websockets")
    env = dict(os.environ, BRAINPUPPET_HOME=str(tmp_path / "home"), PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8")
    server = textwrap.dedent('''
        import time
        import brainpuppet as bp
        app = bp.App("dummy", port=8791)
        t0, done = time.monotonic(), []
        @app.every(0.2)
        def fire():
            if time.monotonic() - t0 > 3 and not done:
                done.append(1); app.hub.source.inject("fist_left")
        app.run(seconds=8)
    ''')
    srv = subprocess.Popen([sys.executable, "-c", server], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        import time
        time.sleep(1.5)
        try:
            out = subprocess.run([sys.executable, "-u", os.path.join(ROOT, "examples", "websocket_client.py"),
                                  "ws://127.0.0.1:8791/ws"], env=env, capture_output=True, text=True, timeout=5,
                                 encoding="utf-8")
            text = out.stdout + out.stderr
        except subprocess.TimeoutExpired as e:
            text = (e.stdout or b"").decode("utf-8", "replace") + (e.stderr or b"").decode("utf-8", "replace")
        assert "connected to" in text and "cue: fist_left" in text and "values:" in text, text
    finally:
        srv.wait(timeout=30)


def _first_python_block(path):
    text = open(os.path.join(ROOT, path), encoding="utf-8").read()
    return text.split("```python\n", 1)[1].split("```", 1)[0]


@pytest.mark.parametrize("readme", ["README.md", "README.en.md"])
def test_readme_first_example_runs(readme, tmp_path):
    """README のいちばん上のコードが、機材なしでそのまま動く。"""
    code = _first_python_block(readme)
    f = tmp_path / "top.py"
    f.write_text(code, encoding="utf-8")
    env = dict(os.environ, BRAINPUPPET_HOME=str(tmp_path / "home"), PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8")
    out = subprocess.run([sys.executable, "-c", RUNNER, "6", str(f)], env=env, capture_output=True, text=True,
                         timeout=120, encoding="utf-8")
    text = out.stdout + out.stderr
    assert out.returncode == 0 and "Traceback" not in text, text
    assert ("jab!" in text or "ジャブ!" in text) and ("focus 0." in text or "集中度 0." in text), text


def test_ai_rules_command(tmp_path):
    """brainpuppet ai-rules --out: 書ける。もうあるファイルは上書きしない。docs の写しと同じ中身。"""
    env = dict(os.environ, PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8")
    target = tmp_path / "AGENTS.md"
    cmd = [sys.executable, "-m", "brainpuppet", "ai-rules", "--out", str(target)]
    assert subprocess.run(cmd, env=env, capture_output=True).returncode == 0
    text = target.read_text(encoding="utf-8")
    assert "bp.App" in text and "@app.every" in text
    assert text == open(os.path.join(ROOT, "docs", "ai-rules.md"), encoding="utf-8").read()
    target.write_text("mine", encoding="utf-8")
    assert subprocess.run(cmd, env=env, capture_output=True).returncode != 0
    assert target.read_text(encoding="utf-8") == "mine"


def test_app_board_with_port(monkeypatch, tmp_path):
    """bp.App("CYTON_BOARD:COM3") は、ボード名とポートに分けて開く。"""
    import brainpuppet.launcher as launcher
    monkeypatch.setattr(launcher, "HOME", str(tmp_path))
    import brainpuppet.sources as sources
    seen = {}
    real = sources.open_source

    def fake(name="dummy", **kw):
        seen["name"], seen["kw"] = name, kw
        return real("dummy")
    monkeypatch.setattr(sources, "open_source", fake)
    import brainpuppet as bp
    bp.App("CYTON_BOARD:COM3", port=0)
    assert seen == {"name": "CYTON_BOARD", "kw": {"serial_port": "COM3"}}
    bp.App("MUSE_2_BOARD", port=0)
    assert seen == {"name": "MUSE_2_BOARD", "kw": {}}
