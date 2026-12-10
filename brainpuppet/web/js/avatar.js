// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// 3D モデル(VRM / Mixamo / body.glb)を読み込み、ボーンを自動で見つけて動かす。
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { CLIPS } from './clips.js';

const FINGERS = ['thumb', 'index', 'middle', 'ring', 'little'];
const FINGER_RE = { thumb: /thumb/i, index: /index|point/i, middle: /middle/i, ring: /ring/i, little: /little|pinky|pinkie/i };
const A = (...r) => r;
// ボーンの呼び名 → 名前のパターン(Mixamo / VRM / Blender Rigify / body.glb)
export const BONE_ALIASES = {
  hips: A(/^(mixamorig)?hips$/i, /J_Bip_C_Hips$/i, /^pelvis$/i),
  spine: A(/^(mixamorig)?spine$/i, /J_Bip_C_Spine$/i, /^spine0?1?$/i),
  chest: A(/^(mixamorig)?spine2$/i, /J_Bip_C_UpperChest$/i, /J_Bip_C_Chest$/i, /^(upper_?)?chest$/i, /^(mixamorig)?spine1$/i),
  neck: A(/^(mixamorig)?neck$/i, /J_Bip_C_Neck$/i),
  head: A(/^(mixamorig)?head$/i, /J_Bip_C_Head$/i),
  leftUpperArm: A(/^(mixamorig)?leftarm$/i, /J_Bip_L_UpperArm$/i, /^upper_?arm[._]?l$/i, /^leftupperarm$/i),
  rightUpperArm: A(/^(mixamorig)?rightarm$/i, /J_Bip_R_UpperArm$/i, /^upper_?arm[._]?r$/i, /^rightupperarm$/i),
  leftLowerArm: A(/^(mixamorig)?leftforearm$/i, /J_Bip_L_LowerArm$/i, /^(fore|lower)_?arm[._]?l$/i, /^leftlowerarm$/i),
  rightLowerArm: A(/^(mixamorig)?rightforearm$/i, /J_Bip_R_LowerArm$/i, /^(fore|lower)_?arm[._]?r$/i, /^rightlowerarm$/i),
  leftHand: A(/^(mixamorig)?lefthand$/i, /J_Bip_L_Hand$/i, /^hand[._]?l$/i),
  rightHand: A(/^(mixamorig)?righthand$/i, /J_Bip_R_Hand$/i, /^hand[._]?r$/i),
  leftUpperLeg: A(/^(mixamorig)?leftupleg$/i, /J_Bip_L_UpperLeg$/i, /^thigh[._]?l$/i, /^leftupperleg$/i),
  rightUpperLeg: A(/^(mixamorig)?rightupleg$/i, /J_Bip_R_UpperLeg$/i, /^thigh[._]?r$/i, /^rightupperleg$/i),
  leftLowerLeg: A(/^(mixamorig)?leftleg$/i, /J_Bip_L_LowerLeg$/i, /^shin[._]?l$/i, /^(left)?(lower_?leg|calf)[._]?l?$/i),
  rightLowerLeg: A(/^(mixamorig)?rightleg$/i, /J_Bip_R_LowerLeg$/i, /^shin[._]?r$/i, /^(right)?(lower_?leg|calf)[._]?r?$/i),
  leftFoot: A(/^(mixamorig)?leftfoot$/i, /J_Bip_L_Foot$/i, /^foot[._]?l$/i),
  rightFoot: A(/^(mixamorig)?rightfoot$/i, /J_Bip_R_Foot$/i, /^foot[._]?r$/i),
  leftToes: A(/^(mixamorig)?lefttoebase$/i, /J_Bip_L_ToeBase$/i, /^toe[._]?l$/i),
  rightToes: A(/^(mixamorig)?righttoebase$/i, /J_Bip_R_ToeBase$/i, /^toe[._]?r$/i),
};
const EXPRESSIONS = {
  blink: [/^Fcl_EYE_Close$/i, /^blink$/i, /eyes?_?close$/i, /^eyeBlink$/i],
  joy: [/Fcl_ALL_Joy/i, /^(joy|happy)$/i, /smile/i],
  angry: [/Fcl_ALL_Angry/i, /^angry$/i],
  sorrow: [/Fcl_ALL_Sorrow/i, /^(sorrow|sad)$/i],
  surprised: [/Fcl_ALL_Surprised/i, /^surprised$/i],
  fun: [/Fcl_ALL_Fun/i, /^(fun|relaxed)$/i],
};

const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
const X = V(1, 0, 0), Y = V(0, 1, 0), Z = V(0, 0, 1);
const tmpQ = new THREE.Quaternion(), tmpQ2 = new THREE.Quaternion(), tmpV = V(), tmpV2 = V();
const wpos = (o, v = V()) => o.getWorldPosition(v);
const wquat = (o, q = new THREE.Quaternion()) => o.getWorldQuaternion(q);
const depth = o => { let d = 0; for (let p = o.parent; p; p = p.parent) d++; return d; };
const childBone = o => o.children.find(c => c.isBone);
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

function sideOf(name) {
  if (/left/i.test(name)) return 'L';
  if (/right/i.test(name)) return 'R';
  if (/(^|[_\s\d.])L([_\s\d.]|$)/.test(name) || /[a-z0-9]L$/.test(name) || /(^|[_\s.])l([_\s\d.]|$)/.test(name)) return 'L';
  if (/(^|[_\s\d.])R([_\s\d.]|$)/.test(name) || /[a-z0-9]R$/.test(name) || /(^|[_\s.])r([_\s\d.]|$)/.test(name)) return 'R';
  return null;
}

// ---------------- ポーズの合成 ----------------
const LIMBS = ['armL', 'armR', 'legL', 'legR'];
function blendPose(a, b, w) {
  if (w <= 0 || !b) return a;
  const out = { ...a };
  for (const k of LIMBS) if (b[k]) {
    const pa = a[k] || {}, pb = b[k];
    out[k] = {};
    for (const s of ['u', 'l']) {
      const va = pa[s], vb = pb[s];
      out[k][s] = !vb ? va : !va ? vb : nlerp(va, vb, w);
    }
  }
  for (const k of ['spine', 'head', 'hips', 'grip']) if (b[k]) {
    out[k] = { ...(a[k] || {}) };
    for (const [kk, vb] of Object.entries(b[k])) {
      const va = (a[k] || {})[kk] ?? 0;
      out[k][kk] = va + (vb - va) * w;
    }
  }
  for (const k of ['bounce']) if (b[k] !== undefined) out[k] = (a[k] || 0) + (b[k] - (a[k] || 0)) * w;
  return out;
}
function nlerp(a, b, w) {
  const na = norm(a), nb = norm(b);
  const r = na.map((v, i) => v + (nb[i] - v) * w);
  return norm(r);
}
function norm(v) { const l = Math.hypot(...v) || 1; return v.map(x => x / l); }

// ---------------- 顔(表情モーフがないモデル用の簡易フェイス) ----------------
class SimpleFace {
  constructor(headBone, height) {
    const s = height / 1.77;
    const mat = new THREE.MeshStandardMaterial({ color: 0x2a1c18, roughness: 0.6 });
    this.g = new THREE.Group();
    headBone.add(this.g);
    // body.glb の頭: 頭ボーンから上 0.085、半径 0.095
    const mk = (geo, x, y, z) => { const m = new THREE.Mesh(geo, mat); m.position.set(x * s, y * s, z * s); this.g.add(m); return m; };
    this.brows = [mk(new THREE.BoxGeometry(0.03 * s, 0.006 * s, 0.006 * s), 0.035, 0.137, 0.087),
                  mk(new THREE.BoxGeometry(0.03 * s, 0.006 * s, 0.006 * s), -0.035, 0.137, 0.087)];
    // まぶた: 目の前にある肌色の板。上を支点に下へ伸びる
    const lidGeo = new THREE.BoxGeometry(0.036 * s, 0.034 * s, 0.004 * s);
    lidGeo.translate(0, -0.017 * s, 0);
    const skin = new THREE.MeshStandardMaterial({ roughness: 0.55 });
    skin.color.setRGB(0.93, 0.72, 0.6);   // body.glb の肌と同じ色
    this.lids = [0.035, -0.035].map(x => { const m = mk(lidGeo, x, 0.127, 0.097); m.material = skin; m.scale.y = 0.01; return m; });
    this.s = s; this.browY = 0.137 * s;
    this.smile = mk(new THREE.TorusGeometry(0.022 * s, 0.003 * s, 6, 16, Math.PI), 0, 0.068, 0.092);
    this.smile.rotation.z = Math.PI;
    this.o = mk(new THREE.TorusGeometry(0.011 * s, 0.003 * s, 6, 16), 0, 0.062, 0.092);
    this.w = {};
  }
  set(w) {
    const g = k => w[k] || 0;
    const blink = Math.max(g('blink'), g('joy') * 0.55);
    for (const l of this.lids) { l.scale.y = 0.01 + blink; l.visible = blink > 0.02; }
    const ang = g('angry'), sor = g('sorrow'), sur = g('surprised');
    this.brows[0].rotation.z = 0.5 * ang - 0.45 * sor; this.brows[1].rotation.z = -0.5 * ang + 0.45 * sor;
    for (const b of this.brows) b.position.y = this.browY + (0.012 * sur - 0.005 * ang) * this.s;
    const happy = Math.max(g('joy'), g('fun'));
    const curve = happy - sor - ang * 0.6;
    this.smile.visible = sur < 0.5;
    this.smile.rotation.z = curve >= 0 ? Math.PI : 0;
    this.smile.scale.set(1, 0.25 + Math.abs(curve) * 0.75, 1);
    this.o.visible = sur >= 0.5;
  }
}

// ---------------- VRM(VRoid など)の情報を読む ----------------
// VRM はボーンの名前が自由なので、ファイルに書かれた「人型の対応表」と「表情」を使います。
const VRM_FINGERS = { Thumb: 'thumb', Index: 'index', Middle: 'middle', Ring: 'ring', Little: 'little' };
async function readVRM(gltf) {
  const json = gltf.parser?.json, ext = json?.extensions || {};
  const v1 = ext.VRMC_vrm, v0 = ext.VRM;
  if (!v1 && !v0) return null;
  const node = i => gltf.parser.getDependency('node', i);
  const bones = {}, fingers = { L: {}, R: {} };
  const list = v1 ? Object.entries(v1.humanoid?.humanBones || {}).map(([k, b]) => [k, b.node])
                  : (v0.humanoid?.humanBones || []).map(b => [b.bone, b.node]);
  for (const [name, idx] of list) {
    const obj = await node(idx);
    const m = /^(left|right)(Thumb|Index|Middle|Ring|Little)(Metacarpal|Proximal|Intermediate|Distal)$/.exec(name);
    if (m) {
      const side = m[1] === 'left' ? 'L' : 'R', f = VRM_FINGERS[m[2]];
      (fingers[side][f] ||= []).push([['Metacarpal', 'Proximal', 'Intermediate', 'Distal'].indexOf(m[3]), obj]);
    } else bones[name.replace(/^upperChest$/, 'chest')] = obj;
  }
  if (bones.upperChest) bones.chest = bones.upperChest;
  for (const s of ['L', 'R']) for (const f of Object.keys(fingers[s])) fingers[s][f] = fingers[s][f].sort((a, b) => a[0] - b[0]).map(x => x[1]);
  // 表情: 名前 → [メッシュ, モーフ番号, 重み]
  const exprs = {}, meshesOf = o => { const out = []; o.traverse(c => { if (c.isMesh && c.morphTargetInfluences) out.push(c); }); return out; };
  const PRESET = { happy: 'joy', joy: 'joy', angry: 'angry', sad: 'sorrow', sorrow: 'sorrow', surprised: 'surprised', relaxed: 'fun', fun: 'fun', blink: 'blink' };
  if (v1) {
    for (const [name, e] of Object.entries(v1.expressions?.preset || {})) {
      const key = PRESET[name]; if (!key) continue;
      for (const b of e.morphTargetBinds || []) for (const mesh of meshesOf(await node(b.node))) (exprs[key] ||= []).push([mesh, b.index, b.weight ?? 1]);
    }
  } else {
    for (const g of v0.blendShapeMaster?.blendShapeGroups || []) {
      const key = PRESET[g.presetName]; if (!key) continue;
      for (const b of g.binds || []) {
        const mesh = await gltf.parser.getDependency('mesh', b.mesh);
        for (const m of meshesOf(mesh)) (exprs[key] ||= []).push([m, b.index, (b.weight ?? 100) / 100]);
      }
    }
  }
  return { version: v1 ? 1 : 0, bones, fingers, exprs };
}

// ---------------- アバター ----------------
export class Avatar {
  /** モデルを読み込んで scene に置く。url は .glb / .vrm */
  static async load(scene, url, opts = {}) {
    const loader = new GLTFLoader();
    const gltf = url instanceof ArrayBuffer ? await loader.parseAsync(url, '') : await loader.loadAsync(url);
    const vrm = await readVRM(gltf);
    return new Avatar(scene, gltf, { ...opts, vrm });
  }

  constructor(scene, gltf, { name = 'avatar', position = [0, 0, 0], yaw = 0, color = null, vrm = null } = {}) {
    this.name = name;
    this.vrm = vrm;
    this.root = new THREE.Group();
    this.model = gltf.scene || gltf;
    this.root.add(this.model);
    this.root.position.set(...position);
    scene.add(this.root);
    this.generator = gltf.parser?.json?.asset?.generator || '';
    this.model.traverse(o => { if (o.isMesh) { o.frustumCulled = false; } });
    if (color) this.tint(color);
    this._buildRig();
    this.yaw = yaw; this.yawTarget = yaw;
    this.pos = V(...position);
    this.base = { name: null, t: 0 };       // ふだんの状態(ループ)
    this.prevBase = null;
    this.baseFade = 1;
    this.layers = [];                        // 一度だけのアニメーション・押している間のアニメーション
    this.controls = {};                      // 値で直接動かす(head.nod など)
    this.expr = {}; this.exprTarget = {}; this.exprUntil = {};
    this.timeScale = 1;
    this.play('idle');
  }

  // ---- リグ ----
  _buildRig() {
    const bones = [];
    this.model.traverse(o => { if (o.isBone) bones.push(o); });
    const b = {};
    for (const [key, pats] of Object.entries(BONE_ALIASES))
      for (const re of pats) { const f = bones.find(x => re.test(x.name)); if (f) { b[key] = f; break; } }
    if (this.vrm) Object.assign(b, this.vrm.bones);       // VRM はファイルの対応表を優先
    if (b.chest === b.spine) delete b.chest;
    this.bones = b;
    this.model.updateMatrixWorld(true);
    // 正面が -Z のモデル(VRM 0.x など)はこちらに向ける
    const l = b.leftUpperArm || b.leftHand, r = b.rightUpperArm || b.rightHand;
    if (l && r && wpos(l).x < wpos(r).x) { this.model.rotation.y += Math.PI; this.model.updateMatrixWorld(true); }
    const box = new THREE.Box3().setFromObject(this.model);
    this.height = box.getSize(V()).y || 1.7;
    this.init = new Map(bones.map(x => [x, x.quaternion.clone()]));
    const rel = (a, c) => (a && c) ? wpos(c).sub(wpos(a)).normalize().toArray() : null;
    this.restPose = {
      armL: { u: rel(b.leftUpperArm, b.leftLowerArm), l: rel(b.leftLowerArm, b.leftHand) },
      armR: { u: rel(b.rightUpperArm, b.rightLowerArm), l: rel(b.rightLowerArm, b.rightHand) },
      legL: { u: rel(b.leftUpperLeg, b.leftLowerLeg), l: rel(b.leftLowerLeg, b.leftFoot) },
      legR: { u: rel(b.rightUpperLeg, b.rightLowerLeg), l: rel(b.rightLowerLeg, b.rightFoot) },
    };
    this.feet = [b.leftFoot, b.rightFoot, b.leftToes, b.rightToes].filter(Boolean);
    this.restFootY = this.feet.length ? Math.min(...this.feet.map(f => wpos(f).y)) : 0;
    this._buildFingers(bones);
    // 表情
    this.morphMeshes = [];
    this.model.traverse(o => { if (o.isMesh && o.morphTargetDictionary) this.morphMeshes.push(o); });
    this.exprMap = {};
    for (const [name, pats] of Object.entries(EXPRESSIONS))
      for (const m of this.morphMeshes) for (const k of Object.keys(m.morphTargetDictionary))
        if (pats.some(re => re.test(k))) (this.exprMap[name] ||= []).push([m, m.morphTargetDictionary[k]]);
    if (this.vrm) for (const [k, list] of Object.entries(this.vrm.exprs)) this.exprMap[k] = list;
    this.face = (!this.morphMeshes.length && /make_body/.test(this.generator) && b.head) ? new SimpleFace(b.head, this.height) : null;
    // 光る演出用の素材
    this.mats = [];
    this.model.traverse(o => {
      if (!o.isMesh) return;
      o.material = Array.isArray(o.material) ? o.material.map(m => m.clone()) : o.material.clone();
      for (const m of [].concat(o.material)) {
        if ('envMapIntensity' in m) m.envMapIntensity = 0.45;
        if (m.emissive) { m.userData.baseEmissive = m.emissive.clone(); this.mats.push(m); }
      }
    });
    this.glow = { color: new THREE.Color(0x66ccff), amount: 0, target: 0 };
    this.tintState = { color: new THREE.Color(0xffffff), amount: 0, target: 0 };
  }

  _buildFingers(bones) {
    const F = { L: {}, R: {} };
    for (const s of ['L', 'R']) for (const f of FINGERS) F[s][f] = [];
    if (this.vrm && Object.keys(this.vrm.fingers.L).length) {
      for (const s of ['L', 'R']) for (const f of FINGERS) F[s][f] = [...(this.vrm.fingers[s][f] || [])];
    } else for (const x of bones) {
      if (/end|tip|nub|meta/i.test(x.name)) continue;
      const side = sideOf(x.name);
      const f = side && FINGERS.find(k => FINGER_RE[k].test(x.name));
      if (f) F[side][f].push(x);
    }
    this.fingers = { L: {}, R: {} };
    this.fingerCount = 0;
    for (const s of ['L', 'R']) {
      for (const f of FINGERS) F[s][f].sort((a, c) => depth(a) - depth(c));
      const G = F[s], ref = G.middle.length ? G.middle : G.index, outer = G.little.length ? G.little : G.ring;
      let n = null;
      if (ref.length && G.index.length && outer.length) {
        const tip = ref[1] || childBone(ref[0]);
        if (tip) {
          const d = wpos(tip).sub(wpos(ref[0])).normalize();
          const a = wpos(outer[0]).sub(wpos(G.index[0])).normalize();
          n = (s === 'R' ? d.clone().cross(a) : a.clone().cross(d)).normalize();
        }
      }
      for (const f of FINGERS) {
        this.fingers[s][f] = [];
        if (!n) continue;
        let target = n;
        if (f === 'thumb' && G.thumb.length) target = n.clone().add(wpos(outer[0]).sub(wpos(G.thumb[0])).normalize().multiplyScalar(0.8)).normalize();
        let lastD = null;
        G[f].forEach((x, k) => {
          const next = G[f][k + 1] || childBone(x);
          const d = next ? wpos(next).sub(wpos(x)).normalize() : lastD;
          if (!d) return;
          lastD = d;
          const ax = d.clone().cross(target);
          if (ax.length() < 1e-3) return;
          const local = ax.normalize().applyQuaternion(wquat(x).invert()).normalize();
          this.fingers[s][f].push({ bone: x, axis: local, k });
          this.fingerCount++;
        });
      }
    }
  }

  /** 見つかったボーンの一覧(デバッグ用) */
  describe() {
    const has = k => this.bones[k] ? '✓' : '–';
    return `首 ${has('head')} 体 ${has('chest') === '✓' || has('spine') === '✓' ? '✓' : '–'} 腕 ${has('leftUpperArm')}${has('rightUpperArm')} ` +
      `脚 ${has('leftUpperLeg')}${has('rightUpperLeg')} 指 ${this.fingerCount} 関節 表情 ${Object.keys(this.exprMap).length || (this.face ? '簡易' : '–')}`;
  }

  // ---- アニメーション ----
  /** clip を再生する。ループするもの(歩く・構えなど)は「ふだんの状態」が切り替わる */
  play(name, { fade = 0.18, speed = 1, hold = false } = {}) {
    const clip = CLIPS[name];
    if (!clip) { console.warn('[brainpuppet] アニメーションがありません:', name); return false; }
    if (clip.loop && !hold) {
      if (this.base.name === name) return true;
      this.prevBase = this.base; this.base = { name, t: 0, speed }; this.baseFade = 0; this.baseFadeTime = fade;
      return true;
    }
    if (clip.turn) this.yawTarget += clip.turn;
    // 同じものが再生中なら最初から
    this.layers = this.layers.filter(l => !(l.name === name && !l.hold));
    this.layers.push({ name, t: 0, w: 0, fade, speed, hold, stopping: false });
    return true;
  }
  /** 押している間だけのアニメーション(ガードなど)を止める */
  stop(name, fade = 0.18) { for (const l of this.layers) if (l.name === name) { l.stopping = true; l.fade = fade; } }
  isPlaying(name) { return this.base.name === name || this.layers.some(l => l.name === name && !l.stopping); }
  /** 値で直接動かす: head.nod / head.turn / head.tilt / spine.bow / spine.lean / spine.twist / grip.L / grip.R / hips.x / hips.air */
  set(control, value) { this.controls[control] = value; }
  /** 表情: blink / joy / angry / sorrow / surprised / fun、またはモーフ名 */
  expression(name, weight = 1, duration = null) {
    this.exprTarget[name] = weight;
    if (duration) this.exprUntil[name] = performance.now() / 1000 + duration;
    else delete this.exprUntil[name];
  }
  tint(color, amount = 0.6) { if (this.tintState) { this.tintState.color.set(color); this.tintState.target = amount; } else this._initialTint = [color, amount]; }
  setGlow(amount, color) { this.glow.target = clamp(amount, 0, 1); if (color) this.glow.color.set(color); }

  /** ボーンや部位の場所(エフェクト用): head / chest / leftHand / rightHand / leftFoot … */
  pointOf(where = 'chest') {
    const b = this.bones[where] || this.bones[where + 'Hand'] || (where === 'chest' && (this.bones.chest || this.bones.spine));
    if (b) return wpos(b);
    return this.root.position.clone().add(V(0, this.height * 0.6, 0));
  }

  _samplePose(dt) {
    const clipPose = (st) => {
      const c = CLIPS[st.name];
      if (!c) return {};
      const d = c.duration || 1;
      const t = c.loop ? st.t % d : Math.min(st.t, d);
      return c.pose(t, t / d) || {};
    };
    let pose = { ...this.restPose };
    if (this.base.name) {
      this.base.t += dt * (this.base.speed || 1);
      const cur = blendPose(this.restPose, clipPose(this.base), 1);
      if (this.prevBase?.name && this.baseFade < 1) {
        this.prevBase.t += dt;
        this.baseFade = Math.min(1, this.baseFade + dt / (this.baseFadeTime || 0.2));
        pose = blendPose(blendPose(this.restPose, clipPose(this.prevBase), 1), cur, this.baseFade);
      } else pose = cur;
    }
    for (const l of this.layers) {
      const c = CLIPS[l.name];
      l.t += dt * l.speed;
      const done = !c.loop && !l.hold && l.t >= c.duration;
      if (l.stopping || done) l.w = Math.max(0, l.w - dt / Math.max(0.01, l.fade));
      else l.w = Math.min(1, l.w + dt / Math.max(0.01, l.fade));
      // 一度だけのものはクリップ自身が戻るので、重みは最初から 1 に近くてよい
      const w = (!c.loop && !l.hold) ? (l.t < c.duration ? 1 : l.w) : l.w;
      pose = blendPose(pose, clipPose(l), w);
    }
    this.layers = this.layers.filter(l => !((l.stopping || (!CLIPS[l.name].loop && !l.hold && l.t >= CLIPS[l.name].duration)) && l.w <= 0));
    // 値での直接操作(足し算)
    for (const [k, v] of Object.entries(this.controls)) {
      const [part, key] = k.split('.');
      if (!key) continue;
      if (part === 'grip') { pose.grip = { ...(pose.grip || {}), [key]: v }; continue; }
      pose[part] = { ...(pose[part] || {}) };
      pose[part][key] = (pose[part][key] || 0) + v;
    }
    return pose;
  }

  // ---- 毎フレーム ----
  update(dt) {
    dt = Math.min(dt, 0.1) * this.timeScale;   // timeScale: スローモーション・一時停止(デバッグ用)
    const pose = this._samplePose(dt);
    const b = this.bones;
    // 向き(方向転換)と位置
    this.yaw += (this.yawTarget - this.yaw) * Math.min(1, dt * 10);
    this.root.rotation.y = this.yaw;
    const h = this.height;
    const off = V((pose.hips?.x || 0) * h, 0, (pose.hips?.z || 0) * h).applyAxisAngle(Y, this.yaw);
    this.root.position.set(this.pos.x + off.x, this.pos.y, this.pos.z + off.z);
    // いったん初期姿勢に戻す
    for (const [bone, q] of this.init) bone.quaternion.copy(q);
    this.root.updateMatrixWorld(true);
    const Qr = wquat(this.root);
    const rotWorld = (bone, axisChar, ang) => {
      if (!bone || !ang) return;
      const axW = tmpV.copy(axisChar).applyQuaternion(Qr);
      const local = axW.applyQuaternion(wquat(bone, tmpQ2).invert());
      bone.quaternion.multiply(tmpQ.setFromAxisAngle(local.normalize(), ang));
      bone.updateMatrixWorld(true);
    };
    const sp = pose.spine || {}, hd = pose.head || {};
    const torso = [[b.spine, b.chest ? 0.45 : 1], [b.chest, 0.55]];
    for (const [bone, w] of torso) {
      rotWorld(bone, X, (sp.bow || 0) * w);
      rotWorld(bone, Z, -(sp.lean || 0) * w);
      rotWorld(bone, Y, (sp.twist || 0) * w);
    }
    const neckW = b.neck && b.head ? 0.35 : b.neck ? 1 : 0;
    for (const [bone, w] of [[b.neck, neckW], [b.head, 1 - neckW]]) {
      rotWorld(bone, X, (hd.nod || 0) * w);
      rotWorld(bone, Y, (hd.turn || 0) * w);
      rotWorld(bone, Z, -(hd.tilt || 0) * w);
    }
    const aim = (bone, child, d) => {
      if (!bone || !child || !d) return;
      const cur = wpos(child, tmpV2).sub(wpos(bone, tmpV)).normalize();
      const target = V(...d).normalize().applyQuaternion(Qr);
      const R = tmpQ.setFromUnitVectors(cur, target);
      const newW = R.multiply(wquat(bone, tmpQ2));
      const parentW = wquat(bone.parent, new THREE.Quaternion());
      bone.quaternion.copy(parentW.invert().multiply(newW));
      bone.updateMatrixWorld(true);
    };
    for (const [side, up, lo, end] of [['armL', b.leftUpperArm, b.leftLowerArm, b.leftHand], ['armR', b.rightUpperArm, b.rightLowerArm, b.rightHand],
                                       ['legL', b.leftUpperLeg, b.leftLowerLeg, b.leftFoot], ['legR', b.rightUpperLeg, b.rightLowerLeg, b.rightFoot]]) {
      const p = pose[side];
      if (!p) continue;
      aim(up, lo, p.u);
      aim(lo, end, p.l);
    }
    // 指
    const g = pose.grip || {};
    for (const s of ['L', 'R']) {
      const v = clamp(g[s] ?? 0, 0, 1);
      for (const f of FINGERS) for (const seg of this.fingers[s][f]) {
        const max = (f === 'thumb' ? [0.55, 0.75, 0.9, 0.3] : [1.25, 1.45, 1.1, 0.4])[Math.min(seg.k, 3)];
        seg.bone.quaternion.multiply(tmpQ.setFromAxisAngle(seg.axis, v * max));
      }
    }
    // 足を床に(しゃがむと腰が下がる)+ ジャンプ
    this.root.updateMatrixWorld(true);
    if (this.feet.length) {
      const footY = Math.min(...this.feet.map(f => wpos(f, tmpV).y)) - this.root.position.y + this.pos.y;
      this.root.position.y = this.pos.y + (this.restFootY - footY);
    }
    this.root.position.y += ((pose.hips?.air || 0) + (pose.bounce || 0)) * h;
    // 表情
    const now = performance.now() / 1000;
    for (const [k, until] of Object.entries(this.exprUntil)) if (now > until) { this.exprTarget[k] = 0; delete this.exprUntil[k]; }
    for (const k of new Set([...Object.keys(this.exprTarget), ...Object.keys(this.expr)])) {
      const t = this.exprTarget[k] || 0;
      this.expr[k] = (this.expr[k] || 0) + (t - (this.expr[k] || 0)) * Math.min(1, dt * (k === 'blink' ? 30 : 10));
    }
    for (const [k, w] of Object.entries(this.expr)) {
      const targets = this.exprMap[k] || [];
      if (!targets.length) for (const m of this.morphMeshes) { const i = m.morphTargetDictionary[k]; if (i !== undefined) targets.push([m, i]); }
      for (const [m, i, k = 1] of targets) m.morphTargetInfluences[i] = w * k;
    }
    if (this.face) this.face.set(this.expr);
    // 光・色
    this.glow.amount += (this.glow.target - this.glow.amount) * Math.min(1, dt * 8);
    this.tintState.amount += (this.tintState.target - this.tintState.amount) * Math.min(1, dt * 8);
    if (this._initialTint) { const [c, a] = this._initialTint; this._initialTint = null; this.tint(c, a); this.tintState.amount = a; }
    for (const m of this.mats) {
      m.emissive.copy(m.userData.baseEmissive).lerp(this.glow.color, this.glow.amount * 0.3);
      if (this.tintState.amount > 0.001) m.emissive.lerp(this.tintState.color, this.tintState.amount * 0.35);
    }
  }
}
