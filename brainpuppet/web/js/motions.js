// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// 外のモーション(Mixamo の .fbx、アニメーション入りの .glb / .gltf)を読み込んで、
// どのモデルでも使えるアニメーションにする。
//
// やり方: 元のモーションを 1/30 秒ごとに再生し、そのときの「腕・脚の向き」「体の傾き」「頭の向き」
// 「手の握り」「足の浮き」をキャラクターから見た向きで記録します。これを clips.js と同じ形の
// アニメーションとして登録するので、ボーンの名前や初期姿勢(T ポーズ / A ポーズ)が違うモデルにも使えます。
//
//   await addMotion('punch_left', 'motions/Jab.fbx')
//   await addMotion('punch_right', { url: 'motions/Jab.fbx', mirror: true, parts: ['arms', 'spine', 'head'] })
//   await loadMotions({ guard: { url: 'motions/Guard.fbx', loop: true } })
//
// 指定できること: url / mirror(左右反転)/ parts(使う部分: arms legs spine head grip hips)/
//                 loop / speed / start, end(秒で切り出し)/ clip(複数入っているときの番号か名前)
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { BONE_ALIASES } from './avatar.js';
import { addClip, mirror as mirrorPose, CLIPS } from './clips.js';

const cache = new Map();
const V = () => new THREE.Vector3();

async function loadSource(url, kind = url) {
  const key = url;
  if (cache.has(key)) return cache.get(key);
  let src;
  if (/\.fbx(\?|$)/i.test(kind)) {
    const { FBXLoader } = await import('three/addons/loaders/FBXLoader.js');
    const obj = await new FBXLoader().loadAsync(url);
    src = { root: obj, clips: obj.animations || [] };
  } else {
    const g = url instanceof ArrayBuffer ? await new GLTFLoader().parseAsync(url, '') : await new GLTFLoader().loadAsync(url);
    src = { root: g.scene, clips: g.animations || [] };
  }
  cache.set(key, src);
  return src;
}

function findBones(root) {
  const all = [];
  root.traverse(o => { if (o.isBone || o.type === 'Bone') all.push(o); });
  if (!all.length) root.traverse(o => all.push(o));
  const b = {};
  for (const [key, pats] of Object.entries(BONE_ALIASES))
    for (const re of pats) { const f = all.find(x => re.test(x.name)); if (f) { b[key] = f; break; } }
  if (b.chest === b.spine) delete b.chest;
  const find = re => all.find(x => re.test(x.name));
  b.headTop = find(/headtop/i) || b.head?.children.find(c => c.isBone);
  for (const s of ['left', 'right']) {
    const side = s === 'left' ? /(left|_l_|\.l$|_l$)/i : /(right|_r_|\.r$|_r$)/i;
    const idx = all.filter(x => /index/i.test(x.name) && side.test(x.name)).sort((p, q) => depth(p) - depth(q));
    b[s + 'Index'] = idx;
  }
  return b;
}
const depth = o => { let d = 0; for (let p = o.parent; p; p = p.parent) d++; return d; };

/** 元のモーションを、キャラクターから見たポーズの列にする */
function bake(src, clip, { fps = 30, start = 0, end = null } = {}) {
  const { root } = src;
  const b = findBones(root);
  const need = ['hips', 'leftUpperArm', 'leftLowerArm', 'leftHand', 'rightUpperArm', 'rightLowerArm', 'rightHand'];
  const missing = need.filter(k => !b[k]);
  if (missing.length) throw new Error(`モーションのボーンが見つかりません: ${missing.join(', ')}`);
  const mixer = new THREE.AnimationMixer(root);
  root.updateMatrixWorld(true);
  const wp = (o, v = V()) => o.getWorldPosition(v);
  // 向き: キャラの左(左腕)が +X、前が +Z になるように
  const rootQ = root.getWorldQuaternion(new THREE.Quaternion());
  const inv = rootQ.clone().invert();
  const toChar = v => v.applyQuaternion(inv);
  const probe = toChar(wp(b.leftUpperArm).sub(wp(b.rightUpperArm)));
  const flip = probe.x < 0;
  const ch = v => { toChar(v); if (flip) { v.x = -v.x; v.z = -v.z; } return v; };
  const dir = (a, c) => (a && c) ? ch(wp(c).sub(wp(a))).normalize().toArray() : null;
  const feet = [b.leftFoot, b.rightFoot, b.leftToes, b.rightToes].filter(Boolean);
  const footY = () => feet.length ? Math.min(...feet.map(f => ch(wp(f)).y)) : 0;
  const neck = b.neck || b.head;
  const upOf = () => ch(wp(neck).sub(wp(b.hips))).normalize();
  const shoulders = () => ch(wp(b.leftUpperArm).sub(wp(b.rightUpperArm)));
  const headUp = () => b.headTop && b.head ? ch(wp(b.headTop).sub(wp(b.head))).normalize() : null;
  const ang = (v, a, c) => Math.atan2(v[a], v[c]);
  const curl = list => {
    if (list.length < 3) return undefined;
    const d1 = wp(list[1]).sub(wp(list[0])).normalize(), d2 = wp(list[2]).sub(wp(list[1])).normalize();
    return Math.min(1, Math.max(0, d1.angleTo(d2) / 1.3));
  };
  const measure = () => {
    const up = upOf(), s = shoulders(), hu = headUp();
    return {
      bow: ang(up, 'z', 'y'), lean: ang(up, 'x', 'y'), twist: Math.atan2(-s.z, s.x),
      nod: hu ? ang(hu, 'z', 'y') - ang(up, 'z', 'y') : 0, tilt: hu ? ang(hu, 'x', 'y') - ang(up, 'x', 'y') : 0,
      foot: footY(),
    };
  };
  // 基準: 動かす前の姿勢(バインドポーズ)
  const rest = measure();
  const height = Math.max(1e-3, (b.head ? ch(wp(b.head)).y : ch(wp(neck)).y) - rest.foot) * 1.08;
  const action = mixer.clipAction(clip);
  action.setLoop(THREE.LoopOnce, 1); action.clampWhenFinished = true;   // 最後のコマで最初に戻らないように
  action.play();
  const t1 = end ?? clip.duration;
  const frames = [];
  for (let t = start; t <= t1 + 1e-6; t += 1 / fps) {
    mixer.setTime(Math.min(t, t1 - 1e-4));
    root.updateMatrixWorld(true);
    const m = measure();
    const rise = (m.foot - rest.foot) / height;
    frames.push({
      armL: { u: dir(b.leftUpperArm, b.leftLowerArm), l: dir(b.leftLowerArm, b.leftHand) },
      armR: { u: dir(b.rightUpperArm, b.rightLowerArm), l: dir(b.rightLowerArm, b.rightHand) },
      legL: { u: dir(b.leftUpperLeg, b.leftLowerLeg), l: dir(b.leftLowerLeg, b.leftFoot) },
      legR: { u: dir(b.rightUpperLeg, b.rightLowerLeg), l: dir(b.rightLowerLeg, b.rightFoot) },
      spine: { bow: m.bow - rest.bow, lean: m.lean - rest.lean, twist: m.twist - rest.twist },
      head: { nod: m.nod - rest.nod, tilt: m.tilt - rest.tilt },
      grip: { L: curl(b.leftIndex), R: curl(b.rightIndex) },
      hips: { air: rise > 0.015 ? rise : 0 },
    });
  }
  action.stop(); mixer.uncacheRoot(root);
  for (const f of frames) {               // 見つからなかった部分は消す(下の層のまま)
    for (const k of ['legL', 'legR']) if (!f[k].u) delete f[k];
    if (f.grip.L === undefined) delete f.grip.L;
    if (f.grip.R === undefined) delete f.grip.R;
    if (!Object.keys(f.grip).length) delete f.grip;
  }
  return { frames, duration: Math.max(1 / fps, t1 - start), bones: Object.keys(b).filter(k => b[k] && (!Array.isArray(b[k]) || b[k].length)) };
}

const PARTS = { arms: ['armL', 'armR'], legs: ['legL', 'legR'], spine: ['spine'], head: ['head'], grip: ['grip'], hips: ['hips'] };
const lerpPose = (a, b, f) => {
  const out = {};
  for (const k of Object.keys(a)) {
    const x = a[k], y = b[k] || x;
    if (k.startsWith('arm') || k.startsWith('leg')) {
      out[k] = {};
      for (const s of ['u', 'l']) {
        if (!x[s]) continue;
        const v = x[s].map((c, i) => c + ((y[s] || x[s])[i] - c) * f);
        const n = Math.hypot(...v) || 1; out[k][s] = v.map(c => c / n);
      }
    } else {
      out[k] = {};
      for (const kk of Object.keys(x)) out[k][kk] = x[kk] + ((y[kk] ?? x[kk]) - x[kk]) * f;
    }
  }
  return out;
};

/** モーションを読み込んで、name という名前のアニメーションとして登録する */
export async function addMotion(name, spec, { label } = {}) {
  if (typeof spec === 'string' || spec instanceof ArrayBuffer) spec = { url: spec };
  const src = await loadSource(spec.url, spec.kind || spec.url);
  if (!src.clips.length) throw new Error('このファイルにはアニメーションが入っていません');
  const clip = typeof spec.clip === 'string' ? src.clips.find(c => c.name === spec.clip) : src.clips[spec.clip || 0];
  if (!clip) throw new Error(`アニメーション「${spec.clip}」が見つかりません(入っているもの: ${src.clips.map(c => c.name).join(', ')})`);
  const baked = bake(src, clip, spec);
  const keep = spec.parts ? spec.parts.flatMap(p => PARTS[p] || [p]) : null;
  let frames = baked.frames.map(f => keep ? Object.fromEntries(Object.entries(f).filter(([k]) => keep.includes(k))) : f);
  if (spec.mirror) frames = frames.map(f => { const m = mirrorPose(f); for (const k of Object.keys(m)) if (m[k] === undefined) delete m[k]; return m; });
  const speed = spec.speed || 1;
  const n = frames.length;
  addClip(name, {
    loop: !!spec.loop, duration: baked.duration / speed, source: spec.url instanceof ArrayBuffer ? '(ファイル)' : spec.url,
    pose: (t, p) => {
      const x = Math.min(n - 1, Math.max(0, p * (n - 1)));
      const i = Math.floor(x);
      return i >= n - 1 ? frames[n - 1] : lerpPose(frames[i], frames[i + 1], x - i);
    },
  }, label || name);
  return { name, duration: baked.duration / speed, frames: n, bones: baked.bones, clips: src.clips.map(c => c.name) };
}

/** {名前: 指定} をまとめて読み込む。失敗したものは結果の errors に入る(ほかは続ける) */
export async function loadMotions(map = {}, base = '') {
  const done = [], errors = [];
  for (const [name, spec0] of Object.entries(map)) {
    const spec = typeof spec0 === 'string' ? { url: spec0 } : { ...spec0 };
    if (base && typeof spec.url === 'string' && !/^(https?:|blob:|data:|\/)/.test(spec.url)) spec.url = base + spec.url;
    try { done.push(await addMotion(name, spec)); }
    catch (e) { errors.push({ name, message: e.message }); console.warn('[brainpuppet] モーションの読み込みに失敗', name, e); }
  }
  return { done, errors };
}

export const hasClip = name => !!CLIPS[name];
