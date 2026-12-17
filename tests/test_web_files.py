"""画面が読み込むファイルが、パッケージ(と git)に全部入っているか"""
import os
import re

WEB = os.path.join(os.path.dirname(__file__), "..", "brainpuppet", "web")


def _imports():
    pat = re.compile(r"""(?:from\s+|import\s*\(\s*|import\s+|src=)['"]([^'"]+\.js)['"]""")
    imap = re.compile(r'"(?:three|three/addons/)"\s*:\s*"([^"]+)"')
    for root, _, files in os.walk(WEB):
        for f in files:
            if not f.endswith((".html", ".js")) or "vendor" in root:
                continue
            path = os.path.join(root, f)
            text = open(path, encoding="utf-8").read()
            for m in list(pat.findall(text)) + list(imap.findall(text)):
                if m.startswith(("http", "three")):
                    continue
                yield path, m


def test_three_is_bundled():
    assert os.path.exists(os.path.join(WEB, "vendor", "three", "build", "three.module.js"))


def test_every_local_import_exists():
    missing = []
    for path, ref in _imports():
        base = WEB if ref.startswith("/") else os.path.dirname(path)
        target = os.path.normpath(os.path.join(base, ref.lstrip("/")))
        if ref.endswith("/"):
            continue
        if not os.path.exists(target):
            missing.append(f"{os.path.relpath(path, WEB)} → {ref}")
    assert not missing, missing
