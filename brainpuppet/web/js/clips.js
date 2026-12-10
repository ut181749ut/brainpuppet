// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// プログラムで作るアニメーション(body.glb にはアニメーションが入っていないため)。
//
// ポーズは「キャラクターから見た向き」で書きます: x = キャラの左, y = 上, z = 前。
//   armL / armR: { u: 上腕の向き, l: 前腕の向き }   legL / legR: { u: 太もも, l: すね }
//   spine: { bow: おじぎ, lean: 左に傾く, twist: 左を向く }(ラジアン)
//   head:  { nod: うつむく, turn: 左を向く, tilt: 左にかしげる }
//   hips:  { x, z, air }(身長に対する割合。air はジャンプの高さ)
//   grip:  { L, R }(0=開く 1=握る)
// どの項目も省略でき、省略した部分は下の層(ふだんの状態)のままになります。
// 自分のアニメーションは addClip('名前', { duration, loop, pose: (t, p) => ポーズ }) で足せます。

const { sin, cos, PI, max, min } = Math;
const TAU = PI * 2;
export const ease = p => p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
const dir = (ang, side = 0) => [side, -cos(ang), sin(ang)];       // 前後に ang だけ振った下向き
const bend = (v, k) => {                                          // v を前(上)方向に k ラジアン曲げる
  const [x, y, z] = v, len = Math.hypot(y, z) || 1, a = Math.atan2(z, -y) + k;
  return [x, -cos(a) * len, sin(a) * len];
};
const env = (p, a = 0.25, b = 0.75) => p < a ? ease(p / a) : p > b ? 1 - ease((p - b) / (1 - b)) : 1;
const lerp = (a, b, t) => a + (b - a) * t;
const lerpV = (a, b, t) => a.map((v, i) => lerp(v, b[i], t));

/** 左右を入れ替えたポーズ(左パンチ → 右パンチ など) */
export function mirror(pose) {
  if (!pose) return pose;
  const m = v => v && [-v[0], v[1], v[2]];
  const limb = o => o && { u: m(o.u), l: m(o.l) };
  const out = { ...pose };
  out.armL = limb(pose.armR); out.armR = limb(pose.armL);
  out.legL = limb(pose.legR); out.legR = limb(pose.legL);
  if (!pose.armR) delete out.armL; if (!pose.armL) delete out.armR;
  if (!pose.legR) delete out.legL; if (!pose.legL) delete out.legR;
  if (pose.spine) out.spine = { ...pose.spine, lean: -(pose.spine.lean || 0), twist: -(pose.spine.twist || 0) };
  if (pose.head) out.head = { ...pose.head, turn: -(pose.head.turn || 0), tilt: -(pose.head.tilt || 0) };
  if (pose.hips) out.hips = { ...pose.hips, x: -(pose.hips.x || 0) };
  if (pose.grip) out.grip = { L: pose.grip.R, R: pose.grip.L };
  if (pose.yaw) out.yaw = -pose.yaw;
  return out;
}

// ---- 基本の姿勢 ----
const GUARD_L = { u: [0.32, -0.72, 0.5], l: [-0.3, 0.72, 0.62] };      // 拳をあごの前に
const STANCE_LEGS = { legL: { u: [0.1, -1, 0.14], l: [0.02, -1, -0.12] }, legR: { u: [-0.1, -1, -0.14], l: [-0.02, -1, -0.02] } };
const stance = t => ({
  armL: GUARD_L, armR: mirror({ armL: GUARD_L }).armR,
  ...STANCE_LEGS,
  spine: { bow: 0.08, twist: 0.05 }, head: { nod: 0.12 },
  hips: { x: 0, z: 0 }, grip: { L: 1, R: 1 },
  bounce: 0.008 * sin(t * TAU * 1.6),
});

export const CLIPS = {
  idle: { loop: true, duration: 4, pose: t => ({
    armL: { u: [0.22, -1, 0.02], l: [0.12, -1, 0.14] }, armR: { u: [-0.22, -1, 0.02], l: [-0.12, -1, 0.14] },
    legL: { u: [0.04, -1, 0], l: [0.02, -1, 0] }, legR: { u: [-0.04, -1, 0], l: [-0.02, -1, 0] },
    spine: { bow: 0.02 * sin(t * TAU / 4), lean: 0, twist: 0 }, head: { nod: 0.02 * sin(t * TAU / 4 + 1), turn: 0, tilt: 0 },
    grip: { L: 0.25, R: 0.25 },
  }) },
  stance: { loop: true, duration: 1 / 1.6, pose: t => stance(t) },
  walk: { loop: true, duration: 1.0, pose: (t, p) => {
    const th = 0.42 * sin(p * TAU), th2 = 0.42 * sin(p * TAU + PI);
    const knee = q => 0.9 * max(0, sin(q * TAU - 0.4));
    const arm = (s, ph) => { const a = -0.32 * sin(p * TAU + ph); return { u: [0.2 * s, -cos(a), sin(a)], l: bend([0.15 * s, -cos(a), sin(a)], 0.35) }; };
    return {
      legL: { u: dir(th, 0.04), l: bend(dir(th, 0.02), -knee(p)) }, legR: { u: dir(th2, -0.04), l: bend(dir(th2, -0.02), -knee(p + 0.5)) },
      armL: arm(1, 0), armR: arm(-1, PI),
      spine: { bow: 0.04, twist: 0.08 * sin(p * TAU), lean: 0 }, head: { nod: 0.02, turn: -0.04 * sin(p * TAU) },
      bounce: 0.012 * cos(p * TAU * 2), grip: { L: 0.3, R: 0.3 },
    };
  } },
  run: { loop: true, duration: 0.62, pose: (t, p) => {
    const th = 0.72 * sin(p * TAU), th2 = 0.72 * sin(p * TAU + PI);
    const knee = q => 0.25 + 1.5 * max(0, sin(q * TAU - 0.6));
    const arm = (s, ph) => { const a = -0.6 * sin(p * TAU + ph); return { u: [0.18 * s, -cos(a), sin(a)], l: bend([0.12 * s, -cos(a), sin(a)], 1.5) }; };
    return {
      legL: { u: dir(th, 0.04), l: bend(dir(th, 0.02), -knee(p)) }, legR: { u: dir(th2, -0.04), l: bend(dir(th2, -0.02), -knee(p + 0.5)) },
      armL: arm(1, 0), armR: arm(-1, PI),
      spine: { bow: 0.22, twist: 0.12 * sin(p * TAU) }, head: { nod: -0.12 },
      bounce: 0.03 * Math.abs(sin(p * TAU)), grip: { L: 0.8, R: 0.8 },
    };
  } },
  punch_left: { duration: 0.42, pose: (t, p) => {
    const k = env(p, 0.25, 0.6);
    return {
      armL: { u: lerpV(GUARD_L.u, [0.06, 0.06, 1], k), l: lerpV(GUARD_L.l, [0.0, 0.08, 1], k) },
      spine: { bow: 0.08, twist: -0.42 * k, lean: 0 }, head: { turn: -0.15 * k },
      legL: { u: [0.1, -1, 0.14 + 0.25 * k], l: [0.02, -1, -0.12 + 0.1 * k] },
      grip: { L: 1 },
    };
  } },
  special: { duration: 1.1, pose: (t, p) => {
    // 必殺ブロー: しゃがんでためて、右のアッパー
    const down = p < 0.35 ? ease(p / 0.35) : 1 - ease(min(1, (p - 0.35) / 0.2));
    const up = p < 0.35 ? 0 : p < 0.55 ? ease((p - 0.35) / 0.2) : 1 - ease(max(0, (p - 0.75) / 0.25));
    return {
      armR: { u: lerpV(lerpV([-0.32, -0.72, 0.5], [-0.25, -0.9, 0.2], down), [-0.05, 0.55, 0.83], up),
              l: lerpV(lerpV([0.3, 0.72, 0.62], [0.1, 0.4, 0.9], down), [0.0, 0.95, 0.3], up) },
      legL: { u: lerpV([0.12, -0.6, 0.8], [0.1, -1, 0.1], up), l: lerpV([0.02, -0.8, -0.6], [0.02, -1, -0.05], up) },
      legR: { u: lerpV([-0.12, -0.75, 0.6], [-0.1, -1, -0.1], up), l: lerpV([-0.02, -0.7, -0.7], [-0.02, -1, 0], up) },
      spine: { bow: 0.35 * down - 0.2 * up, twist: 0.3 * down - 0.5 * up }, head: { nod: 0.2 * down - 0.3 * up },
      hips: { air: 0.08 * up * (1 - max(0, (p - 0.6) / 0.4)) }, grip: { L: 1, R: 1 },
    };
  } },
  guard: { loop: true, duration: 1, pose: () => ({
    armL: { u: [0.28, -0.3, 0.91], l: [-0.18, 0.97, 0.14] }, armR: { u: [-0.28, -0.3, 0.91], l: [0.18, 0.97, 0.14] },
    spine: { bow: 0.2 }, head: { nod: 0.3 }, grip: { L: 1, R: 1 },
  }) },
  dodge_left: { duration: 0.6, pose: (t, p) => {
    const k = env(p, 0.25, 0.65);
    return { spine: { lean: 0.42 * k, bow: 0.12 * k }, head: { tilt: 0.25 * k }, hips: { x: 0.06 * k },
             legL: { u: [0.15, -0.9, 0.2 * k], l: [0.02, -1, -0.25 * k] } };
  } },
  crouch: { loop: true, duration: 1, pose: () => ({
    legL: { u: [0.14, -0.55, 0.83], l: [0.02, -0.86, -0.5] }, legR: { u: [-0.14, -0.55, 0.83], l: [-0.02, -0.86, -0.5] },
    spine: { bow: 0.35 }, head: { nod: -0.2 },
    armL: { u: [0.3, -0.6, 0.75], l: [-0.1, 0.4, 0.9] }, armR: { u: [-0.3, -0.6, 0.75], l: [0.1, 0.4, 0.9] },
  }) },
  jump: { duration: 0.95, pose: (t, p) => {
    const prep = p < 0.18 ? ease(p / 0.18) : p < 0.28 ? 1 - ease((p - 0.18) / 0.1) : p > 0.8 ? 1 - ease((p - 0.8) / 0.2) * 1 : 0;
    const land = p > 0.72 && p < 0.9 ? sin((p - 0.72) / 0.18 * PI) : 0;
    const air = p > 0.25 && p < 0.75 ? sin((p - 0.25) / 0.5 * PI) : 0;
    const c = max(prep * (p < 0.3 ? 1 : 0), land);
    return {
      legL: { u: lerpV([0.06, -1, 0.05], [0.14, -0.55, 0.83], c + air * 0.4), l: lerpV([0.02, -1, -0.02], [0.02, -0.86, -0.5], c + air * 0.5) },
      legR: { u: lerpV([-0.06, -1, 0.05], [-0.14, -0.55, 0.83], c + air * 0.4), l: lerpV([-0.02, -1, -0.02], [-0.02, -0.86, -0.5], c + air * 0.5) },
      armL: { u: lerpV([0.3, -0.8, -0.3], [0.5, 0.75, 0.2], air), l: lerpV([0.25, -0.9, 0.1], [0.4, 0.9, 0.1], air) },
      armR: { u: lerpV([-0.3, -0.8, -0.3], [-0.5, 0.75, 0.2], air), l: lerpV([-0.25, -0.9, 0.1], [-0.4, 0.9, 0.1], air) },
      spine: { bow: 0.25 * c - 0.1 * air }, hips: { air: 0.22 * air },
    };
  } },
  turn_left: { duration: 0.45, turn: PI / 2, pose: (t, p) => ({
    legL: { u: [0.06, -1, 0.3 * sin(p * PI)], l: bend([0.02, -1, 0.3 * sin(p * PI)], -0.6 * sin(p * PI)) },
    spine: { twist: 0.15 * sin(p * PI) },
  }) },
  hand_close: { loop: true, duration: 1, pose: () => ({ grip: { L: 1, R: 1 } }) },
  hand_open: { loop: true, duration: 1, pose: () => ({ grip: { L: 0, R: 0 } }) },
  hit: { duration: 0.45, pose: (t, p) => {
    const k = p < 0.15 ? ease(p / 0.15) : 1 - ease((p - 0.15) / 0.85);
    return { spine: { bow: -0.3 * k, twist: 0.15 * k }, head: { nod: -0.45 * k, tilt: 0.15 * k }, hips: { z: -0.03 * k } };
  } },
  down: { loop: true, duration: 2, pose: (t) => ({
    legL: { u: [0.12, -0.2, 0.98], l: [0.02, -0.98, -0.2] }, legR: { u: [-0.12, -0.75, -0.2], l: [-0.02, -0.2, -0.98] },
    spine: { bow: 0.55 }, head: { nod: 0.5 + 0.03 * sin(t * 2) },
    armL: { u: [0.2, -0.95, 0.25], l: [0.1, -0.9, 0.4] }, armR: { u: [-0.2, -0.95, 0.25], l: [-0.1, -0.9, 0.4] }, grip: { L: 0.2, R: 0.2 },
  }) },
  victory: { loop: true, duration: 0.9, pose: (t, p) => ({
    armL: { u: [0.35, 0.93, 0.1], l: [0.1, 0.99, 0.05] }, armR: { u: [-0.35, 0.93, 0.1], l: [-0.1, 0.99, 0.05] },
    head: { nod: -0.2 }, bounce: 0.02 * Math.abs(sin(p * TAU)), grip: { L: 1, R: 1 },
  }) },
  wave: { duration: 2.0, pose: (t, p) => ({
    armR: { u: [-0.75, 0.55, 0.3], l: [-0.35 + 0.35 * sin(p * TAU * 3), 0.93, 0.15] }, grip: { R: 0 }, head: { tilt: -0.1 },
  }) },
};
// 左右反転して作るもの
CLIPS.punch_right = { duration: CLIPS.punch_left.duration, pose: (t, p) => mirror(CLIPS.punch_left.pose(t, p)) };
CLIPS.dodge_right = { duration: CLIPS.dodge_left.duration, pose: (t, p) => mirror(CLIPS.dodge_left.pose(t, p)) };
CLIPS.turn_right = { duration: CLIPS.turn_left.duration, turn: -PI / 2, pose: (t, p) => mirror(CLIPS.turn_left.pose(t, p)) };

export const CLIP_LABELS = {
  idle: '立つ', stance: '構え', walk: '歩く', run: '走る', punch_left: '左パンチ', punch_right: '右パンチ',
  special: '必殺ブロー', guard: 'ガード', dodge_left: '左に避ける', dodge_right: '右に避ける', crouch: '屈む',
  jump: 'ジャンプ', turn_left: '左を向く', turn_right: '右を向く', hand_close: '手を握る', hand_open: '手を開く', wave: '手を振る',
  hit: '当たった', down: 'ダウン', victory: '勝利',
};

export function addClip(name, def, label) {
  CLIPS[name] = def;
  if (label) CLIP_LABELS[name] = label;
}
