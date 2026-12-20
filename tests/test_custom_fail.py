"""覚えられなかった合図を、中途半端に残さない"""
import asyncio
import json
import os

import brainpuppet as bp


def test_failed_teach_leaves_nothing(tmp_path):
    path = str(tmp_path / "c.json")
    # 機材を動かしていない(信号が届かない)ので、合図のデータは録れない
    hub = bp.Hub(bp.DummySource(), port=0, open_browser=False, verbose=False, custom_file=path)

    async def go():
        return await hub.custom.add("upper", reps=3, rest_seconds=1)
    r = asyncio.run(go())
    assert not r["ok"]
    assert "upper" not in hub.custom.cues
    assert "upper" not in hub.custom.data["y"]
    # ファイルにも残っていない(次に起動したとき「もう覚えている」とみなされない)
    if os.path.exists(path):
        assert "upper" not in json.load(open(path, encoding="utf-8")).get("cues", {})
