# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
import asyncio
import time

import numpy as np

import brainpuppet as bp
from brainpuppet.state import channel_quality


def run_hub(coro_fn, duration=60):
    src = bp.DummySource(seed=1)
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False)

    async def main():
        task = asyncio.ensure_future(hub.run_async(duration=duration))
        await asyncio.sleep(2.5)
        try:
            return await coro_fn(hub, src)
        finally:
            hub.stop()
            await task
    return asyncio.run(main())


def test_quality_detects_loose_and_flat():
    fs = 256
    t = np.arange(fs * 2) / fs
    good = 10 * np.sin(2 * np.pi * 10 * t) + np.random.default_rng(0).normal(0, 3, t.size) + 5000  # 直流のずれは OK
    flat = np.zeros_like(t) + 3.0
    loose = 600 * np.sin(2 * np.pi * 50 * t) + np.random.default_rng(1).normal(0, 400, t.size)
    railed = np.full_like(t, 187500.0)
    q = [c["quality"] for c in channel_quality(np.vstack([good, flat, loose, railed]), fs, rail_uv=187000)]
    assert q == ["good", "off", "off", "off"]


def test_focus_relax_follow_dummy_state_and_calibration():
    async def settle(hub):
        # ダミーの状態はわざと揺れる(ときどき落ち込む)ので、1 回だけ見ずに、3.5〜7 秒の中央値で見る
        await asyncio.sleep(3.5)
        samples = []
        for _ in range(14):
            samples.append(dict(hub.values))
            await asyncio.sleep(0.25)
        return {k: float(np.median([s[k] for s in samples])) for k in samples[0]}

    async def body(hub, src):
        src.inject("focus_up", True)
        f1 = await settle(hub)
        src.inject("focus_up", False)
        src.inject("relax_up", True)
        f2 = await settle(hub)
        src.inject("relax_up", False)
        await hub.calibrate(quick=True)
        return f1, f2, hub.calibration
    f1, f2, cal = run_hub(body)
    assert f1["focus"] > 0.6 and f1["focus"] > f1["relax"]
    assert f2["relax"] > 0.6 and f2["relax"] > f2["focus"]
    assert cal["separation"] > 0.5
    assert all(0 <= v <= 1 for v in f1.values())
