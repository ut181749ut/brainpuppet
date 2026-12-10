# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
import asyncio

import brainpuppet as bp


def run_session(script, calibrate=False, seed=4):
    src = bp.DummySource(seed=seed)
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False)
    log = []
    hub.on("*", lambda ev: log.append((src._t, ev["name"])))

    async def main():
        task = asyncio.ensure_future(hub.run_async(duration=200))
        await asyncio.sleep(4.5)
        if calibrate:
            await hub.calibrate(quick=True)
        log.clear()
        marks = []
        for what, dur in script:
            marks.append((src._t, what))
            if dur:
                src.inject(what, True)
                await asyncio.sleep(dur)
                src.inject(what, False)
            else:
                src.inject(what)
            await asyncio.sleep(1.6)
        hub.stop()
        await task
        return marks
    marks = asyncio.run(main())
    return marks, log, src


SCRIPT = [("clench", 1.0), ("fist_left", 0.6), ("fist_right", 0.6), ("tilt_left", 1.5),
          ("tilt_right", 1.5), ("eyes_closed", 3.0), ("blink", 0)]
EXPECT = {"clench": ["clench", "clench_end"], "fist_left": ["fist_left", "fist_left_end"],
          "fist_right": ["fist_right", "fist_right_end"], "tilt_left": ["tilt_left", "tilt_center"],
          "tilt_right": ["tilt_right", "tilt_center"], "eyes_closed": ["eyes_closed", "eyes_open"],
          "blink": ["blink"]}


def _check(marks, log):
    for i, (t0, what) in enumerate(marks):
        t1 = marks[i + 1][0] if i + 1 < len(marks) else t0 + 10
        got = [n for t, n in log if t0 <= t < t1 and n != "blink"] if what != "blink" else \
              [n for t, n in log if t0 <= t < t0 + 0.6]
        assert got[:len(EXPECT[what])] == EXPECT[what], (what, got)


def test_builtin_cues_without_calibration():
    marks, log, _ = run_session(SCRIPT)
    _check(marks, log)


def test_builtin_cues_after_calibration_and_no_orphan_end_events():
    marks, log, _ = run_session(SCRIPT, calibrate=True)
    _check(marks, log)


def test_spontaneous_blinks_are_detected_and_nothing_else_fires_at_rest():
    src = bp.DummySource(seed=7)
    hub = bp.Hub(src, port=0, open_browser=False, verbose=False)
    log = []
    hub.on("*", lambda ev: log.append((src._t, ev["name"])))
    hub.run(duration=30)
    names = {n for _, n in log}
    assert names <= {"blink"}, names
    true = [b for b in src.blink_times if 5 < b < src._t - 0.5]
    hits = sum(any(abs(t - b) < 0.4 for t, n in log) for b in true)
    assert hits >= len(true) - 1
