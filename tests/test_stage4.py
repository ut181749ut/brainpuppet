# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
import asyncio

import brainpuppet as bp
from brainpuppet.recorder import PlaybackSource


def test_record_then_replay_gives_same_events(tmp_path):
    path = str(tmp_path / "rec.npz")
    src = bp.DummySource(seed=5)
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False)
    live = []
    hub.on("*", lambda e: live.append(e["name"]))

    async def main():
        t = asyncio.ensure_future(hub.run_async(duration=60))
        await asyncio.sleep(4.5)
        await hub.handle({"cmd": "record_start", "path": path})
        live.clear()
        await asyncio.sleep(0.8)
        src.inject("fist_left", True); await asyncio.sleep(0.6); src.inject("fist_left", False)
        await asyncio.sleep(0.8)
        await hub.handle({"cmd": "emit", "name": "from_keyboard"})
        await asyncio.sleep(0.8)
        src.inject("clench", True); await asyncio.sleep(0.8); src.inject("clench", False)
        await asyncio.sleep(1.2)
        await hub.handle({"cmd": "record_stop"})
        hub.stop()
        await t
    asyncio.run(main())

    pb = PlaybackSource(path)
    assert pb.eeg.shape[0] == 4 and pb.emg.shape[0] == 2 and pb.accel.shape[0] == 3
    hub2 = bp.Hub(pb, port=0, open_browser=False, verbose=False)
    replay = []
    hub2.on("*", lambda e: replay.append(e["name"]))
    hub2.run(duration=pb.seconds + 1)
    strip = lambda xs: [x for x in xs if x != "blink"]  # noqa: E731
    assert strip(replay) == strip(live) == ["fist_left", "fist_left_end", "from_keyboard", "clench", "clench_end"]


def test_quick_tap_still_detected():
    src = bp.DummySource(seed=2)
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False)
    got = []
    hub.on("*", lambda e: got.append(e["name"]))

    async def main():
        t = asyncio.ensure_future(hub.run_async(duration=30))
        await asyncio.sleep(3)
        for what in ("fist_right", "clench", "tilt_right"):
            src.inject(what, True)
            src.inject(what, False)        # 押してすぐ離す
            await asyncio.sleep(1.5)
        hub.stop()
        await t
    asyncio.run(main())
    assert {"fist_right", "clench", "tilt_right"} <= set(got)
