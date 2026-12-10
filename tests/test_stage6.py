# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
import asyncio
import json

import brainpuppet as bp


def test_custom_cues_learn_detect_warn_and_persist(tmp_path):
    path = str(tmp_path / "cues.json")
    src = bp.DummySource(seed=11)
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False, custom_file=path)
    log = []
    hub.on("*", lambda e: log.append((src._t, e["name"], e["source"])))
    out = {}

    async def main():
        t = asyncio.ensure_future(hub.run_async(duration=400))
        await asyncio.sleep(4)
        out["bad"] = await hub.custom.add("blink", reps=5)                  # 予約された名前
        out["a"] = await hub.custom.add("uppercut", reps=5)
        out["b"] = await hub.custom.add("kick", reps=5)
        sig = src.custom_signatures["uppercut"]
        orig = src.custom_signature
        src.custom_signature = lambda n: src.custom_signatures.__setitem__(n, sig)   # uppercut と同じ動き
        out["c"] = await hub.custom.add("upper2", reps=5)
        src.custom_signature = orig
        hub.custom.delete("upper2")
        await asyncio.sleep(4)
        log.clear()
        marks = []
        for name in ["uppercut", "kick", "uppercut", "kick"]:
            marks.append((src._t, name))
            src.inject("custom:" + name, True)
            await asyncio.sleep(1.2)
            src.inject("custom:" + name, False)
            await asyncio.sleep(2.5)
        out["marks"] = marks
        hub.stop()
        await t
    asyncio.run(main())

    assert not out["bad"]["ok"]
    assert out["a"]["cues"]["uppercut"]["accuracy"] >= 0.8
    assert out["b"]["cues"]["kick"]["accuracy"] >= 0.8
    warns = " ".join(out["c"]["cues"]["upper2"]["warnings"])
    assert "uppercut" in warns                                               # 似ている合図の警告
    hits = 0
    for t0, name in out["marks"]:
        got = [n for t, n, s in log if s == "custom" and t0 <= t < t0 + 2.0]
        hits += got[:1] == [name]
    assert hits >= 3
    # 保存して読み直せる
    saved = json.load(open(path, encoding="utf-8"))
    assert set(saved["cues"]) == {"uppercut", "kick"}
    hub2 = bp.Hub(bp.DummySource(), port=0, open_browser=False, verbose=False, custom_file=path)
    assert hub2.custom.model is not None and set(hub2.custom.cues) == {"uppercut", "kick"}
    assert "uppercut" in hub2.cues.describe()


def test_custom_cue_that_is_just_clench_gets_builtin_warning(tmp_path):
    src = bp.DummySource(seed=3)
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False, custom_file=str(tmp_path / "c.json"))
    res = {}

    async def main():
        t = asyncio.ensure_future(hub.run_async(duration=200))
        await asyncio.sleep(4)
        src.custom_signature = lambda n: src.custom_signatures.__setitem__(n, (0, 20, 0.0))
        src.inject("clench", True)
        res["r"] = await hub.custom.add("bite", reps=5)
        src.inject("clench", False)
        hub.stop()
        await t
    asyncio.run(main())
    assert any("食いしばり" in w for w in res["r"]["cues"]["bite"]["warnings"])
