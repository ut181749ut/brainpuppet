# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""設定ファイルの点検: つないだ機材では出ない合図を使っていないか調べる。

    from brainpuppet.check import missing_cues
    for w in missing_cues(config, hub):
        print(w["message"])

ブラウザ側にも同じ点検があります(web/js/bindings.js の checkCues)。
"""
from __future__ import annotations

# 合図の名前 → その合図を出す検出器(終わりの合図なども、元の検出器にまとめる)
CUE_DETECTOR = {
    "blink": "blink",
    "clench": "clench", "clench_end": "clench",
    "eyes_closed": "eyes_closed", "eyes_open": "eyes_closed",
    "tilt": "tilt", "tilt_left": "tilt", "tilt_right": "tilt", "tilt_center": "tilt",
    "fist_left": "fist_left", "fist_left_end": "fist_left",
    "fist_right": "fist_right", "fist_right_end": "fist_right",
}
# 値の名前 → 必要な検出器(focus / relax は脳波そのもの)
VALUE_DETECTOR = {**{k: v for k, v in CUE_DETECTOR.items() if k == v}, "focus": "@eeg", "relax": "@eeg"}
CUE_JP = {
    "blink": "まばたき", "clench": "食いしばり", "clench_end": "食いしばりをやめる",
    "eyes_closed": "目を閉じる", "eyes_open": "目を開ける", "tilt": "頭の傾き",
    "tilt_left": "頭を左に傾ける", "tilt_right": "頭を右に傾ける", "tilt_center": "頭をまっすぐに戻す",
    "fist_left": "左の拳を握る", "fist_left_end": "左の拳を離す",
    "fist_right": "右の拳を握る", "fist_right_end": "右の拳を離す",
    "focus": "集中度", "relax": "リラックス度",
}
EEG_REASON = "頭に付ける電極(脳波計)が必要です"


def used_names(node, out: set | None = None) -> set:
    """設定の中で使っている合図と値の名前を全部拾う(入れ子の do / if / then なども見る)。"""
    out = set() if out is None else out
    if isinstance(node, dict):
        c = node.get("cue")
        if isinstance(c, str):
            out.add(c)
        for key in ("value", "from"):
            v = node.get(key)
            if isinstance(v, str) and v in VALUE_DETECTOR:
                out.add(v)
        for v in node.values():
            if isinstance(v, (dict, list)):
                used_names(v, out)
    elif isinstance(node, list):
        for v in node:
            used_names(v, out)
    return out


def missing_cues(config: dict, cues: dict, has_eeg: bool = True) -> list[dict]:
    """つないだ機材では出ない(値が変わらない)合図を使っているルールを返す。

    cues は CueEngine.describe() の結果(ブラウザに送る hello の "cues" と同じ)。
    """
    found: dict[str, dict] = {}
    for i, rule in enumerate(config.get("rules") or []):
        if not isinstance(rule, dict) or rule.get("optional"):
            continue                           # "optional": true … 機材になくてもよい(キーボードで代わりに出す、など)
        label = rule.get("name") or f"{i + 1} 番目のルール"
        for name in sorted(used_names(rule)):
            det = CUE_DETECTOR.get(name) or VALUE_DETECTOR.get(name)
            if det is None:
                continue                       # 自作の合図や、自分で emit する合図
            if det == "@eeg":
                ok, reason = has_eeg, EEG_REASON
            else:
                info = cues.get(det) or {}
                ok, reason = info.get("available", True), info.get("reason", "")
            if ok:
                continue
            w = found.setdefault(name, {"name": name, "label": CUE_JP.get(name, name), "reason": reason, "rules": []})
            w["rules"].append(label)
    out = []
    for w in found.values():
        w["message"] = (f"「{w['label']}」はいまの機材では出ません({w['reason']})。"
                        f"使っているルール: {'、'.join(w['rules'])}")
        out.append(w)
    return out


def check_hub(config: dict, hub) -> list[dict]:
    """Hub につないだ機材で点検する。"""
    if getattr(hub.source, "kind", "") == "idle":
        return []                              # 機材をまだ選んでいない。機材のせいにしない
    cues = hub.cues.describe() if hub.cues else {}
    return missing_cues(config, cues, has_eeg=bool(hub.source.eeg_names))
