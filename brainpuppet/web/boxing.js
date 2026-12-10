// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// ボクシングのデモ。操作の結び付けは全部 configs/boxing.json に書いてあり、
// このファイルは「ゲームのルール」(当たり判定・体力・相手の動き・演出)と、
// 結び付けから呼ばれる関数(punch / dodge / guard / special)だけを持ちます。
import { BrainLink } from './js/link.js';
import { DebugPanel } from './js/debug.js';
import { createStage } from './js/stage.js';
import { Avatar } from './js/avatar.js';
import { Bindings } from './js/bindings.js';
import { Keyboard } from './js/keyboard.js';
import { addMotion } from './js/motions.js';

const $ = id => document.getElementById(id);
const params = new URLSearchParams(location.search);
const rand = (a, b) => a + Math.random() * (b - a);
const pick = a => a[Math.floor(Math.random() * a.length)];

// ---------------- 舞台 ----------------
const link = new BrainLink();
const panel = new DebugPanel(link, { title: 'boxing', collapsed: true });
const CAM = { pos: [2.05, 1.7, 1.8], target: [0, 1.15, -0.1], fov: 38 };
// 視点: 'first'(一人称。自分の体は消してグローブだけ見せる)/ 'third'(三人称)。V キーで切り替え
var cameraReady = false;
let view = 'first';
try { view = localStorage.getItem('bp-boxing-view') || 'first'; } catch {}
const stage = createStage({ camera: CAM.pos, target: CAM.target, floor: false, background: 0x07080c,
                            bloom: { strength: 0.35, radius: 0.4, threshold: 1.4 }, environment: 0.5,
                            ambient: 0.55, sunlight: 0.7, exposure: 0.95 });
const { THREE, scene, camera } = stage;
scene.fog = new THREE.Fog(0x07080c, 7, 18);
const arena = buildArena(scene);
// キャラクター: 名前 → 読み込み元。自分の .vrm / .glb も選べる
const CHARACTERS = { doll: { label: '人形', src: () => 'models/body.glb' } };
const DEFAULT_CHAR = 'doll';
let player = null, enemy = null, bindRef = null;
const BASE_Z = { player: 0.5, enemy: -0.5 };
async function loadFighter(src, who, label = '') {
  const av = await Avatar.load(scene, typeof src === 'function' ? src() : src,
    { name: who, position: [0, 0.12, BASE_Z[who]], yaw: who === 'player' ? Math.PI : 0 });
  stage.castShadows(av.root);
  styleFighter(av, who, label);
  addGloves(av, who === 'player' ? 0x2f6dff : 0xe32b2b);
  av.play('stance');
  return av;
}
function styleFighter(av, who, label) {
  let recolored = false;
  av.model.traverse(o => {
    if (!o.isMesh) return;
    for (const m of [].concat(o.material)) {
      if (/joint/i.test(m.name)) { m.color.set(who === 'player' ? 0x3d7bff : 0xff3b3b); m.emissive?.set(who === 'player' ? 0x0a1a55 : 0x550a0a); m.userData.baseEmissive = m.emissive?.clone(); m.metalness = 0.3; m.roughness = 0.35; recolored = true; }
      else if (/robot|bot/i.test(label)) {   // ロボットの外装: 自分は白、相手は黒
        m.color.set(who === 'player' ? 0xe4e8f0 : 0x34383f); m.roughness = 0.3; m.metalness = 0.15;
      }
    }
  });
  if (who === 'enemy' && !recolored) av.tint('#ff4444', 0.3);
}
async function setCharacter(who, src, label) {
  const old = who === 'player' ? player : enemy;
  const av = await loadFighter(src, who, label);
  if (old) scene.remove(old.root);
  if (who === 'player') player = av; else enemy = av;
  if (who === 'player' && typeof applyViewToPlayer === 'function') applyViewToPlayer();
  if (bindRef) bindRef.avatars[who] = av;
  return av;
}
const startChar = CHARACTERS[params.get('char')] || CHARACTERS[DEFAULT_CHAR];
const enemyChar = CHARACTERS[DEFAULT_CHAR];
await Promise.all([setCharacter('player', params.get('model') || startChar.src, startChar.label),
                   setCharacter('enemy', enemyChar.src, enemyChar.label)]);

// ---------------- 結び付け(設定ファイル) ----------------
const bind = new Bindings({ link, avatars: { player, enemy }, effects: stage.effects });
bindRef = bind;
const config = params.get('config') || 'configs/boxing.json';
await bind.loadUrl(config);
bind.watch(config);
const keys = new Keyboard(link);
keys.attach(panel);
panel.attachBindings(bind);
for (const btn of document.querySelectorAll('#touch [data-k]')) {   // スマホ用のボタン
  const k = keys.keys[btn.dataset.k];
  btn.onpointerdown = e => { e.preventDefault(); btn.setPointerCapture?.(e.pointerId); keys.press(k, true); if (!G.running && !G.over && !G.intro) start(); };
  btn.onpointerup = btn.onpointercancel = () => keys.press(k, false);
}

// ---------------- モーション(Mixamo の .fbx / アニメーション入りの .glb) ----------------
// 入れなかった動きは、プログラムで作った動きのまま。左だけ入れると右は左右反転で作ります。
const UPPER = ['arms', 'spine', 'head', 'grip'];
const SLOTS = [
  ['stance', '構え', { loop: true }], ['punch_left', '左パンチ', { parts: UPPER, fit: 0.5, mirrorTo: 'punch_right' }],
  ['punch_right', '右パンチ', { parts: UPPER, fit: 0.5 }], ['guard', 'ガード', { loop: true, parts: UPPER }],
  ['dodge_left', '左によける', { fit: 0.6, mirrorTo: 'dodge_right' }], ['dodge_right', '右によける', { fit: 0.6 }],
  ['hit', '当たった', { fit: 0.45, parts: UPPER }], ['special', '必殺ブロー', { fit: 1.1 }],
  ['victory', '勝利', { loop: true }], ['down', 'ダウン', { loop: true }],
];
const motionSet = new Set();
async function setMotion(name, spec) {
  const slot = SLOTS.find(x => x[0] === name)?.[2] || {};
  const { fit, mirrorTo, ...defaults } = slot;
  let s = { ...defaults, ...(typeof spec === 'string' ? { url: spec } : spec) };
  let info = await addMotion(name, s);
  if (fit && !s.speed) { s = { ...s, speed: info.duration / fit }; info = await addMotion(name, s); }   // ゲームの間合いに長さを合わせる
  motionSet.add(name);
  if (mirrorTo && !motionSet.has(mirrorTo)) await addMotion(mirrorTo, { ...s, mirror: !s.mirror });
  return info;
}
async function motionsFromConfig() {
  for (const [name, spec] of Object.entries(bind.config?.motions || {})) {
    try { await setMotion(name, spec); } catch (e) { console.warn('[boxing] モーション', name, e); }
  }
  renderSlots();
}
function renderSlots() {
  const box = $('slots'); if (!box) return;
  box.innerHTML = '';
  for (const [name, label] of SLOTS) {
    const row = document.createElement('label');
    row.className = 'slot';
    row.innerHTML = `<span>${label}</span><span class="st">${motionSet.has(name) ? '✓ 読み込み済み' : 'いまはプログラムの動き'}</span>
      <input type="file" accept=".fbx,.glb,.gltf" id="m-${name}">`;
    row.querySelector('input').onchange = async e => {
      const f = e.target.files[0]; if (!f) return;
      row.querySelector('.st').textContent = '読み込み中…';
      try {
        const info = await setMotion(name, { url: URL.createObjectURL(f), kind: f.name });
        row.querySelector('.st').textContent = `✓ ${f.name}(${info.duration.toFixed(2)} 秒)`;
        player.play(name === 'stance' || name === 'victory' || name === 'down' ? name : name, {});
        setTimeout(renderSlots, 900);
      } catch (err) { row.querySelector('.st').textContent = '⚠ ' + err.message; }
    };
    box.appendChild(row);
  }
}
await motionsFromConfig();
bind.onFire(info => { if (info.type === 'reload') motionsFromConfig(); });

// ---------------- 強さ ----------------
// hp=相手の体力, windup=予告の長さ, gap=次の行動までの間, combo=連打の確率,
// react=こちらのパンチをよける確率, guard=ガードする確率, block=ガード中に通るダメージの割合
const LEVELS = {
  easy:   { label: 'やさしい', hp: 100, windup: [0.8, 1.05], gap: [1.0, 1.9], combo: 0,    react: 0,    guard: 0.2,  block: 0.25 },
  normal: { label: 'ふつう',   hp: 170, windup: [0.6, 0.8], gap: [0.55, 1.1], combo: 0.35, react: 0.22, guard: 0.28, block: 0.15 },
  hard:   { label: 'つよい',   hp: 240, windup: [0.45, 0.6], gap: [0.35, 0.8], combo: 0.55, react: 0.38, guard: 0.32, block: 0.08 },
};
let level = 'normal';
try { level = localStorage.getItem('bp-boxing-level') || 'normal'; } catch {}
const L = () => LEVELS[level] || LEVELS.normal;
const PUNCH = 8;   // パンチ 1 発の攻撃力(自分も相手も同じ。自分は集中度による威力がかかる)
const PUNCH_COST = 0.14;     // パンチ 1 回で減るスタミナ(満タンから 7 回くらいで息切れ)
const REGEN_DELAY = 0.7;     // 最後のパンチからこの秒数たつまで、スタミナは回復しない

// ---------------- ゲームの時計(ヒットストップ・スローモーション用) ----------------
let gt = 0, timeScale = 1, slowUntil = 0, stopUntil = 0;
const timers = [];
const later = (s, fn) => timers.push({ at: gt + s, fn });
const hitstop = (s = 0.07) => { stopUntil = Math.max(stopUntil, performance.now() / 1000 + s); };
const slowmo = (s = 0.6, k = 0.3) => { slowUntil = performance.now() / 1000 + s; timeScale = k; };

// ---------------- ゲームの状態 ----------------
const G = {
  running: false, over: false, intro: false, time: 90,
  hp: { player: 100, enemy: 100 }, guard: false, dodgeAt: -9, dodgeUntil: 0, busyUntil: 0,
  combo: 0, comboUntil: 0, kb: { player: 0, enemy: 0 },
  enemy: { state: 'idle', until: 0, hand: 'left', guardUntil: 0, dodgeUntil: 0, staggerUntil: 0, streak: 0 },
  stats: { hits: 0, specials: 0, dodged: 0, maxCombo: 0, counters: 0, just: 0 },
};
const fx = stage.effects;
const sfx = makeSound();

function announce(text, cls = '', ms = 900) {
  const a = $('announce');
  a.className = ''; void a.offsetWidth;
  a.textContent = text; a.className = 'show ' + cls;
  clearTimeout(announce.t); announce.t = setTimeout(() => { a.className = ''; }, ms);
}
function popCombo() {
  const c = $('combo');
  if (G.combo < 2) { c.className = ''; return; }
  c.innerHTML = `<b>${G.combo}</b> COMBO`; c.className = ''; void c.offsetWidth; c.className = 'show';
}

function damage(who, amount, at, color = '#ffd34d', big = false) {
  G.hp[who] = Math.max(0, G.hp[who] - amount);
  const tp = who === 'player' && view === 'first' && !orbit ? playerFxPos().add(new THREE.Vector3(0, 0.12, 0)) : at.clone().add(new THREE.Vector3(rand(-0.08, 0.08), 0.28, 0));
  fx.text(tp, `${Math.round(amount)}`, color, who === 'player' ? fxSize(0.22) : big ? 0.34 : 0.22, 0.8);
  const av = who === 'player' ? player : enemy;
  av.play('hit');
  av.expression(who === 'player' ? 'sorrow' : 'angry', 1, 0.6);
  G.kb[who] = Math.min(0.35, G.kb[who] + 0.05 + amount * 0.006);       // 後ろにのけぞる
  if (G.hp[who] <= 0) finish(who === 'enemy');
}

// ---- 結び付けから呼ばれる関数 ----
let queued = null;
bind.action('punch', ({ hand }) => {
  if (!G.running) return;
  const wait = G.busyUntil - gt;
  if (wait > 0) { queued = hand; return; }      // 前のパンチの途中なら、終わったらすぐ出す
  G.busyUntil = gt + 0.22;
  const tired = bind.get('stamina') < 0.12;
  bind.set('stamina', Math.max(0, bind.get('stamina') - PUNCH_COST));
  G.lastPunchAt = gt;                                // 打ってすぐはスタミナが回復しない
  player.play(hand === 'left' ? 'punch_left' : 'punch_right');
  sfx.whoosh();
  const power = bind.get('power') * (tired ? 0.35 : 1);
  const E = G.enemy;
  const counter = E.state === 'windup';              // 相手が打とうとしている瞬間に当てるとカウンター
  if (!counter && gt > E.guardUntil && gt > E.staggerUntil && Math.random() < L().react) {
    E.dodgeUntil = gt + 0.5; enemy.play(Math.random() < 0.5 ? 'dodge_left' : 'dodge_right');
  }
  later(0.15, () => {
    const at = enemy.pointOf('head');
    if (gt < E.dodgeUntil) { fx.text(at, 'MISS', '#9fd4ff', 0.18); G.combo = 0; popCombo(); return; }
    if (gt < E.guardUntil && !counter) {
      sfx.block(); fx.burst(at, '#9fd4ff', 12, 0.04);
      damage('enemy', PUNCH * power * L().block, at, '#9fd4ff');
      G.combo = 0; popCombo(); return;
    }
    // 当たった
    G.combo = gt < G.comboUntil ? G.combo + 1 : 1;
    G.comboUntil = gt + 1.3;
    G.stats.maxCombo = Math.max(G.stats.maxCombo, G.combo);
    let dmg = PUNCH * power * (1 + Math.min(0.5, (G.combo - 1) * 0.1));
    if (counter) {
      dmg *= 1.5; G.stats.counters++;
      E.state = 'idle'; E.until = gt + 0.9; E.staggerUntil = gt + 0.9; enemy.setGlow(0);
      announce('COUNTER!', 'counter', 700); slowmo(0.35, 0.35);
    }
    E.streak++;
    if (E.streak >= 4) { E.staggerUntil = gt + 1.0; E.streak = 0; enemy.play('dodge_' + pick(['left', 'right'])); }
    G.stats.hits++;
    hitstop(counter ? 0.12 : 0.06);
    sfx.hit(power * (counter ? 1.5 : 1));
    fx.burst(at, counter ? '#ff9a3c' : '#ffcc44', 22 + 18 * power, 0.05, 1.4 + power * 0.4);
    fx.shake(0.012 * power * (counter ? 2 : 1), 0.15);
    damage('enemy', dmg, at, counter ? '#ff9a3c' : '#ffe27a', counter || power > 1.5);
    if (tired) fx.text(playerFxPos(), 'スタミナ切れ', '#ff8a8a', fxSize(0.14));
    popCombo();
  });
});
bind.action('guard', ({ on }) => {
  G.guard = on;
  if (on) player.play('guard', { hold: true }); else player.stop('guard');
});
bind.action('dodge', ({ side }) => {
  if (!G.running) return;
  G.dodgeAt = gt; G.dodgeUntil = gt + 0.8;
  player.play(side === 'left' ? 'dodge_left' : 'dodge_right');
  sfx.whoosh(0.5);
});
bind.action('special', () => {
  if (!G.running) { bind.set('special', 0.99); return; }
  bind.set('special', 0);
  G.busyUntil = gt + 1.0;
  G.stats.specials++;
  player.play('special');
  player.expression('angry', 1, 1.2);
  announce('必殺ブロー!!', 'special', 1300);
  fx.flash('#ffd34d', 0.35, 0.5); sfx.charge();
  zoom(30, 1.2);
  later(0.56, () => {
    const at = enemy.pointOf('head');
    hitstop(0.18); slowmo(0.9, 0.25);
    fx.burst(at, '#ff7a33', 140, 0.08, 2.6); fx.burst(at, '#ffffff', 40, 0.05, 1.2);
    fx.shake(0.09, 0.5); fx.flash('#ffffff', 0.25, 0.75);
    sfx.hit(3); sfx.cheer(1.6);
    G.kb.enemy = 0.5;
    damage('enemy', 22 * bind.get('power'), at, '#ff9a4d', true);   // ガードも突き抜ける
  });
});

// ---------------- 相手の動き ----------------
function enemyThink() {
  const E = G.enemy, t = gt;
  if (!G.running || t < E.staggerUntil) return;
  if (E.state === 'idle' && t > E.until) {
    E.streak = 0;
    const r = Math.random();
    if (r < 0.92 - L().guard) {                      // パンチの予告
      E.state = 'windup'; E.hand = Math.random() < 0.5 ? 'left' : 'right'; E.until = t + rand(...L().windup);
      enemy.setGlow(0.8, '#ff2a2a');
      fx.text(enemy.pointOf('head').add(new THREE.Vector3(0, 0.3, 0)), E.hand === 'left' ? '! ←' : '→ !', '#ff5555', 0.32, E.until - t + 0.2);
      warn(E.until - t);
    } else if (r < 0.92) {                           // ガード
      E.guardUntil = t + rand(1.0, 2.0); enemy.play('guard', { hold: true }); E.state = 'guarding'; E.until = E.guardUntil;
    } else { E.dodgeUntil = t + 0.55; enemy.play(Math.random() < 0.5 ? 'dodge_left' : 'dodge_right'); E.until = t + 0.8; }
  } else if (E.state === 'guarding' && t > E.until) {
    enemy.stop('guard'); E.state = 'idle'; E.until = t + rand(0.4, 1.0);
  } else if (E.state === 'windup' && t > E.until) {
    enemy.setGlow(0);
    enemyPunch(E.hand);
    E.state = 'idle'; E.until = t + rand(...L().gap);
    if (Math.random() < L().combo) {                 // 連打: 少し後に反対の手でもう一発
      later(0.38, () => { if (G.running && gt > E.staggerUntil) enemyPunch(E.hand === 'left' ? 'right' : 'left'); });
      E.until += 0.4;
    }
  }
}

// 予告: 画面のふちを赤く光らせる
function warn(seconds) {
  const w = $('warn'); if (!w) return;
  w.style.transition = 'none'; w.style.opacity = '1';
  requestAnimationFrame(() => { w.style.transition = `opacity ${seconds}s linear`; w.style.opacity = '0.35'; });
  setTimeout(() => { w.style.transition = 'opacity .2s'; w.style.opacity = '0'; }, seconds * 1000 + 250);
  sfx.warn();
}

function enemyPunch(hand) {
  enemy.play(hand === 'left' ? 'punch_left' : 'punch_right');
  sfx.whoosh(0.8);
  later(0.16, () => {                                  // 当たり判定
    if (!G.running) return;
    const at = playerFxPos();
    // 避けた直後か、頭を傾けたままなら当たらない
    if (gt < G.dodgeUntil || Math.abs(link.values.tilt || 0) > 0.5) {
      G.stats.dodged++;
      if (gt - G.dodgeAt < 0.3) {                      // ギリギリで避けた: ジャストかわし
        G.stats.just++;
        announce('JUST!', 'just', 600); slowmo(0.45, 0.3);
        bind.set('special', Math.min(1, bind.get('special') + 0.15));
        fx.text(at, '必殺ゲージ +15%', '#d58bff', fxSize(0.16));
      } else fx.text(at, 'かわした!', '#7de8ff', fxSize(0.2));
      return;
    }
    if (G.guard) {
      sfx.block(); fx.burst(at, '#9fd4ff', 14, 0.04);
      damage('player', Math.round(PUNCH * 0.2), at, '#9fd4ff');
      bind.set('stamina', Math.max(0, bind.get('stamina') - 0.08));
      return;
    }
    hitstop(0.07); sfx.hit(1.1);
    fx.flash('#ff2a2a', 0.25, 0.35); fx.shake(0.03, 0.25);
    jolt.copy(player.pointOf('head').sub(enemy.pointOf('head')).setY(0).normalize().multiplyScalar(0.08)).add(new THREE.Vector3((Math.random() - 0.5) * 0.05, 0.02, 0));   // 殴られて視点がのけぞる
    G.combo = 0; popCombo();
    damage('player', PUNCH, at, '#ff6b6b');
  });
}

// ---------------- 進行 ----------------
function start() {
  if (G.intro) return;
  sfx.resume();
  Object.assign(G, { running: false, over: false, intro: true, time: 90, hp: { player: 100, enemy: L().hp }, guard: false,
                     busyUntil: 0, combo: 0, kb: { player: 0, enemy: 0 },
                     stats: { hits: 0, specials: 0, dodged: 0, maxCombo: 0, counters: 0, just: 0 } });
  G.enemy = { state: 'idle', until: gt + 1.2, hand: 'left', guardUntil: 0, dodgeUntil: 0, staggerUntil: 0, streak: 0 };
  bind.set('stamina', 1); bind.set('special', 0); G.lastPunchAt = -9;
  player.play('stance'); enemy.play('stance'); enemy.stop('guard'); player.stop('guard'); enemy.setGlow(0);
  $('overlay').classList.remove('show');
  orbit = null;
  setView(view);
  announce('ROUND 1', 'round', 1100); sfx.bell();
  setTimeout(() => { announce('FIGHT!', 'fight', 800); G.intro = false; G.running = true; G.enemy.until = gt + 1.0; sfx.cheer(1.0); }, 1200);
}
function finish(won) {
  if (G.over) return;
  G.running = false; G.over = true;
  enemy.setGlow(0); player.stop('guard'); enemy.stop('guard');
  const ko = G.hp.player <= 0 || G.hp.enemy <= 0;
  if (ko) { slowmo(1.6, 0.2); announce('K.O.', 'ko', 2200); sfx.bell(3); sfx.cheer(3); }
  else { announce('TIME UP', 'round', 1600); sfx.bell(2); }
  setTimeout(() => {
    (won ? player : enemy).play('victory');
    (won ? enemy : player).play('down');
    orbit = { a: 0, who: won ? player : enemy };
    applyViewToPlayer();                         // 決着は三人称で見せる
    stage.controls.enabled = true;
  }, 700);
  setTimeout(() => {
    $('ov-title').textContent = won ? 'あなたの勝ち!' : ko ? '負けました…' : '判定負け';
    const s = G.stats;
    $('ov-sub').innerHTML = `当てたパンチ ${s.hits} ・ 最大 ${s.maxCombo} コンボ ・ カウンター ${s.counters} ・ 必殺ブロー ${s.specials}<br>`
      + `かわした ${s.dodged}(ジャスト ${s.just})<br>Enter でもう一度`;
    $('ov-start').textContent = 'もう一度';
    $('overlay').classList.add('show');
  }, 2600);
}
$('ov-start').onclick = e => { e.currentTarget.blur(); window.focus(); start(); };
$('ov-calib').onclick = () => link.calibrate(false);
$('mute').onclick = () => { sfx.toggle(); $('mute').textContent = sfx.muted ? '🔇 音なし' : '🔊 音あり'; };
addEventListener('keydown', e => { if (e.code === 'Enter' && !G.running && !G.intro) start(); });
addEventListener('pointerdown', () => { window.focus(); if (document.activeElement?.tagName === 'BUTTON') document.activeElement.blur(); });
const csel = $('ov-char');
if (csel) {
  csel.innerHTML = Object.entries(CHARACTERS).map(([k, c]) => `<option value="${k}">${c.label}</option>`).join('') + '<option value="file">自分のファイル(.vrm / .glb)…</option>';
  csel.value = CHARACTERS[params.get('char')] ? params.get('char') : DEFAULT_CHAR;
  csel.onchange = async () => {
    if (csel.value === 'file') { $('ov-charfile').click(); return; }
    const c = CHARACTERS[csel.value];
    await setCharacter('player', c.src, c.label);
  };
  $('ov-charfile').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    $('ov-charnote').textContent = '読み込み中…';
    try {
      const av = await setCharacter('player', URL.createObjectURL(f), f.name);
      $('ov-charnote').textContent = `✓ ${f.name}(${av.describe()})`;
    } catch (err) { $('ov-charnote').textContent = '⚠ 読み込めませんでした: ' + err.message; }
  };
}
const vsel = $('ov-view');
if (vsel) { vsel.value = view; vsel.onchange = () => setView(vsel.value); }
const sel = $('ov-level');
if (sel) {
  sel.value = level;
  sel.onchange = () => { level = sel.value; try { localStorage.setItem('bp-boxing-level', level); } catch {} if (!G.running) G.hp.enemy = L().hp; };
}

// ---------------- カメラ ----------------
const FP_FOV = 78;
let zoomTo = view === 'first' ? FP_FOV : CAM.fov, zoomUntil = 0, orbit = null;
cameraReady = true;
function zoom(fov, s) { zoomTo = view === 'first' ? fov + (FP_FOV - CAM.fov) : fov; zoomUntil = performance.now() / 1000 + s; }
const eye = new THREE.Vector3(), look = new THREE.Vector3(), jolt = new THREE.Vector3();
function setView(v) {
  view = v;
  try { localStorage.setItem('bp-boxing-view', v); } catch {}
  applyViewToPlayer();
  stage.controls.enabled = v !== 'first';
  stage.controls.enableDamping = v !== 'first';
  zoomTo = v === 'first' ? FP_FOV : CAM.fov;
  if (v === 'third') { camera.position.set(...CAM.pos); stage.controls.target.set(...CAM.target); }
  const sv = $('ov-view'); if (sv) sv.value = v;
}
// 一人称のときは自分の体を消して、グローブ(別の部品)だけ残す
function applyViewToPlayer() {
  if (!player || !cameraReady) return;          // 読み込み中(カメラの準備前)は何もしない
  const fp = view === 'first' && !orbit;
  player.model.traverse(o => { if ((o.isMesh || o.isSkinnedMesh) && !o.userData.glove) o.visible = !fp; });
}
// 自分のまわりに出す文字や火花の位置(一人称では目の前)
// 一人称では文字が目の前に出るので小さくする
function fxSize(s) { return view === 'first' && !orbit ? s * 0.4 : s; }
function playerFxPos() {
  if (view !== 'first' || orbit) return player.pointOf('head');
  return camera.position.clone().add(camera.getWorldDirection(new THREE.Vector3()).multiplyScalar(0.8)).add(new THREE.Vector3(0, 0.1, 0));
}
function updateCamera(rdt) {
  if (view !== 'first' || orbit) return;
  // 目の位置: 頭の骨の少し前(よける・のけぞると視点も動く)
  const h = player.pointOf('head');
  const fwd = enemy.pointOf('chest').sub(h).setY(0).normalize();
  // 頭の少し後ろ・少し上から見ると、自分のグローブが画面の下に入る
  const target = h.clone().add(fwd.clone().multiplyScalar(-0.16)).add(new THREE.Vector3(0, 0.06 * player.height / 1.77, 0)).add(jolt);
  eye.lerp(target, eye.lengthSq() ? Math.min(1, rdt * 18) : 1);
  look.lerp(enemy.pointOf('head').add(new THREE.Vector3(0, -0.22, 0)), look.lengthSq() ? Math.min(1, rdt * 10) : 1);
  jolt.multiplyScalar(Math.pow(0.001, rdt));
  camera.position.copy(eye);
  stage.controls.target.copy(look);
  camera.lookAt(look);
}
addEventListener('keydown', e => { if (e.code === 'KeyV' && !e.repeat) setView(view === 'first' ? 'third' : 'first'); });

// ---------------- 毎フレーム ----------------
const bar = (id, v) => { $(id).style.width = Math.max(0, Math.min(1, v)) * 100 + '%'; };
const trail = { player: 1, enemy: 1 };
stage.onFrame(rdt => {
  const nowR = performance.now() / 1000;
  if (nowR > slowUntil) timeScale += (1 - timeScale) * Math.min(1, rdt * 8);
  const scale = nowR < stopUntil ? 0.02 : timeScale;
  const dt = rdt * scale;
  gt += dt;
  for (let i = timers.length - 1; i >= 0; i--) if (gt >= timers[i].at) { const t = timers.splice(i, 1)[0]; t.fn(); }
  if (queued && gt >= G.busyUntil) { const h = queued; queued = null; bind.actions.punch({ hand: h }); }
  if (G.running) {
    G.time -= dt;
    if (G.time <= 0) { G.time = 0; finish(G.hp.player > G.hp.enemy); }
    if (gt - (G.lastPunchAt ?? -9) > REGEN_DELAY)    // 打ち続けている間は回復しない(手を止めると回復)
      bind.set('stamina', Math.min(1, bind.get('stamina') + bind.get('stamina_regen') * dt));
    enemyThink();
    if (gt > G.comboUntil && G.combo) { G.combo = 0; popCombo(); }
  }
  bind.update(rdt);
  for (const [who, av, dir] of [['player', player, 1], ['enemy', enemy, -1]]) {
    G.kb[who] *= Math.pow(0.02, dt);
    av.pos.z = BASE_Z[who] + dir * G.kb[who];
    av.timeScale = scale;
    av.update(rdt);
  }
  arena.update(rdt, G.running ? 1 : 0.4);
  updateCamera(rdt);
  // カメラ: 必殺技で寄る / 決着で回る
  if (nowR > zoomUntil) zoomTo = CAM.fov;
  camera.fov += (zoomTo - camera.fov) * Math.min(1, rdt * 6); camera.updateProjectionMatrix();
  if (orbit) {
    orbit.a += rdt * 0.35;
    const c = orbit.who.pointOf('chest');
    camera.position.set(c.x + Math.sin(orbit.a + 0.8) * 2.4, 1.6, c.z + Math.cos(orbit.a + 0.8) * 2.4);
    stage.controls.target.lerp(c, 0.1);
  }
  // 画面の表示
  const focus = link.values.focus ?? 0.5, sp = bind.get('special');
  const hpP = G.hp.player / 100, hpE = G.hp.enemy / L().hp;
  trail.player += (hpP - trail.player) * Math.min(1, rdt * 2.5); trail.enemy += (hpE - trail.enemy) * Math.min(1, rdt * 2.5);
  bar('hp-p', hpP); bar('hp-e', hpE); bar('hp-p2', trail.player); bar('hp-e2', trail.enemy);
  bar('focus', focus); $('focus-v').textContent = focus.toFixed(2);
  bar('special', sp); $('special-v').textContent = Math.round(sp * 100) + '%';
  $('special-box').classList.toggle('charging', focus > 0.7 && G.running);
  $('special-box').classList.toggle('full', sp > 0.98);
  bar('stamina', bind.get('stamina')); $('power').textContent = '×' + bind.get('power').toFixed(1);
  const st = bind.get('stamina'), waiting = G.running && gt - (G.lastPunchAt ?? -9) <= REGEN_DELAY && st < 1;
  $('regen').textContent = st < 0.12 ? '息切れ! 手を止めて' : waiting ? '回復 止まっている'
    : bind.get('stamina_regen') > 0.2 ? '回復 速い' : bind.get('stamina_regen') > 0.1 ? '回復 ふつう' : '回復 おそい';
  $('regen').style.color = st < 0.12 ? '#ff8a8a' : '';
  $('timer').textContent = Math.ceil(G.time);
  $('guard').classList.toggle('on', G.guard);
});
if (link.mode === 'standalone') $('src').textContent = 'ブラウザだけで動作中(キーボードで遊べます)';
link.on('mode', m => { $('src').textContent = m === 'standalone' ? 'ブラウザだけで動作中(キーボードで遊べます)' : ''; });
// 操作の説明: 設定ファイルに "controls" があれば(かんたん起動版で決めた操作)、それを表示する
const showControls = () => {
  const c = bind.config?.controls || {};
  for (const el of document.querySelectorAll('[data-how]')) {
    el.dataset.orig ??= el.textContent;
    el.textContent = c[el.dataset.how] || el.dataset.orig;
  }
};
showControls();
bind.onFire(info => { if (info.type === 'reload' || info.type === 'load') showControls(); });

// つないだ機材では出ない合図(Muse だけで拳のパンチ、など)を知らせる
const showWarnings = ws => {
  const box = $('devwarn');
  box.hidden = !ws.length;
  box.innerHTML = ws.map(w => `⚠ ${w.message}`).join('<br>') +
    (ws.length ? '<br>設定ファイル(configs/boxing.json)で、その機材で出る合図に差し替えると遊べます。' : '');
};
bind.onFire(info => { if (info.type === 'warning') showWarnings(info.warnings); });
showWarnings(bind.warnings || []);
link.on('hello', m => { $('src').textContent = m.source?.kind === 'dummy' ? '内蔵ダミー + キーボード' : m.source?.name || ''; });

// ---------------- グローブ ----------------
function addGloves(av, color) {
  const mat = new THREE.MeshPhysicalMaterial({ color, roughness: 0.32, clearcoat: 0.8, clearcoatRoughness: 0.25 });
  const cuff = new THREE.MeshStandardMaterial({ color: 0xf2f2f2, roughness: 0.5 });
  const s = av.height / 1.77;
  for (const side of ['left', 'right']) {
    const hand = av.bones[side + 'Hand'];
    if (!hand) continue;
    const ws = hand.getWorldScale(new THREE.Vector3()).x || 1;   // 骨が cm 単位などで縮んでいるモデル用
    const mid = av.fingers[side === 'left' ? 'L' : 'R'].middle[0]?.bone;
    const tip = mid ? mid.position.clone().multiplyScalar(0.75) : new THREE.Vector3(0, 0.07 * s / ws, 0);
    const k = s / ws;
    const g = new THREE.Mesh(new THREE.SphereGeometry(0.068 * k, 24, 16), mat);
    g.position.copy(tip); g.scale.set(1, 1.15, 1.05); g.castShadow = true;
    const c = new THREE.Mesh(new THREE.CylinderGeometry(0.05 * k, 0.055 * k, 0.06 * k, 16), cuff);
    c.position.copy(tip).multiplyScalar(0.15); c.lookAt(tip); c.rotateX(Math.PI / 2); c.castShadow = true;
    g.userData.glove = c.userData.glove = true;
    hand.add(g, c);
  }
}

// ---------------- 会場 ----------------
function buildArena(scene) {
  const g = new THREE.Group();
  const canvas = document.createElement('canvas'); canvas.width = canvas.height = 512;
  const cx = canvas.getContext('2d');
  cx.fillStyle = '#21407a'; cx.fillRect(0, 0, 512, 512);
  cx.strokeStyle = 'rgba(255,255,255,.18)'; cx.lineWidth = 10; cx.beginPath(); cx.arc(256, 256, 120, 0, Math.PI * 2); cx.stroke();
  cx.fillStyle = 'rgba(255,255,255,.22)'; cx.font = '900 64px system-ui, sans-serif'; cx.textAlign = 'center'; cx.textBaseline = 'middle';
  cx.fillText('BRAIN', 256, 226); cx.fillText('PUPPET', 256, 290);
  const tex = new THREE.CanvasTexture(canvas); tex.colorSpace = THREE.SRGBColorSpace;
  const floor = new THREE.Mesh(new THREE.BoxGeometry(4.2, 0.12, 4.2),
    [0, 0, 1, 0, 0, 0].map(i => new THREE.MeshStandardMaterial(i ? { map: tex, roughness: 0.85 } : { color: 0x1a2f57, roughness: 0.9 })));
  floor.position.y = 0.06; floor.receiveShadow = true; g.add(floor);
  const apron = new THREE.Mesh(new THREE.BoxGeometry(4.7, 0.9, 4.7), new THREE.MeshStandardMaterial({ color: 0x10182a, roughness: 0.8 }));
  apron.position.y = -0.4; g.add(apron);
  const postMat = new THREE.MeshStandardMaterial({ color: 0xd9dde3, metalness: 0.4, roughness: 0.35 });
  const padMats = [0xd8343a, 0x2d5fd8, 0xd8343a, 0x2d5fd8].map(c => new THREE.MeshStandardMaterial({ color: c, roughness: 0.6 }));
  const ropeMats = [0xd8343a, 0xf2f2f2, 0x2d5fd8].map(c => new THREE.MeshStandardMaterial({ color: c, roughness: 0.5 }));
  const c = 2.0;
  [[-c, -c], [c, -c], [c, c], [-c, c]].forEach(([x, z], i) => {
    const p = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 1.5, 12), postMat); p.position.set(x, 0.85, z); g.add(p);
    const pad = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.85, 0.16), padMats[i]); pad.position.set(x, 0.95, z); g.add(pad);
  });
  [0.55, 0.9, 1.25].forEach((y, i) => {
    for (const [x1, z1, x2, z2] of [[-c, -c, c, -c], [c, -c, c, c], [c, c, -c, c], [-c, c, -c, -c]]) {
      const len = Math.hypot(x2 - x1, z2 - z1);
      const r = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, len, 8), ropeMats[i]);
      r.position.set((x1 + x2) / 2, y + 0.12, (z1 + z2) / 2);
      r.rotation.z = Math.PI / 2; r.rotation.y = Math.atan2(z1 - z2, x2 - x1);
      g.add(r);
    }
  });
  // 観客(箱を並べて、ゆらす)
  const N = 420, crowd = new THREE.InstancedMesh(new THREE.CapsuleGeometry(0.12, 0.3, 3, 8),
    new THREE.MeshStandardMaterial({ roughness: 1, metalness: 0 }), N);
  const seats = [], m4 = new THREE.Matrix4(), col = new THREE.Color();
  for (let i = 0; i < N; i++) {
    const side = i % 4, row = Math.floor(i / 4) % 6, k = Math.floor(i / 24);
    const along = -4.2 + (k / (N / 24)) * 8.4 + rand(-0.1, 0.1);
    const dist = 4.0 + row * 0.6, h = 0.1 + row * 0.36;
    const p = [[along, -dist], [dist, along], [-along, dist], [-dist, -along]][side];
    seats.push({ x: p[0], z: p[1], y: h + 0.4, ph: Math.random() * 6.28, sp: rand(4, 9) });
    col.setHSL(Math.random(), 0.3, rand(0.04, 0.11)); crowd.setColorAt(i, col);
  }
  g.add(crowd);
  // ライト
  const top = new THREE.SpotLight(0xfff2dd, 38, 14, 0.62, 0.45, 1.2); top.position.set(0, 6.5, 0.3); top.target.position.set(0, 0, 0);
  top.castShadow = true; top.shadow.mapSize.set(1024, 1024);
  const rim1 = new THREE.SpotLight(0x5c8dff, 12, 12, 0.5, 0.6); rim1.position.set(-4, 4, 4); rim1.target.position.set(0, 1, 0);
  const rim2 = new THREE.SpotLight(0xff4d6d, 12, 12, 0.5, 0.6); rim2.position.set(4, 4, -4); rim2.target.position.set(0, 1, 0);
  scene.add(top, top.target, rim1, rim1.target, rim2, rim2.target, g);
  const cone = new THREE.Mesh(new THREE.ConeGeometry(2.6, 6.2, 32, 1, true),
    new THREE.MeshBasicMaterial({ color: 0xfff2dd, transparent: true, opacity: 0.05, depthWrite: false, side: THREE.DoubleSide }));
  cone.position.set(0, 3.2, 0.1); scene.add(cone);
  let t = 0;
  return {
    update(dt, energy) {
      t += dt;
      for (let i = 0; i < N; i++) {
        const s = seats[i];
        const bob = Math.max(0, Math.sin(t * s.sp + s.ph)) * 0.06 * energy;
        m4.makeTranslation(s.x, s.y + bob, s.z); crowd.setMatrixAt(i, m4);
      }
      crowd.instanceMatrix.needsUpdate = true;
    },
  };
}

// ---------------- 効果音(その場で合成。音のファイルは使っていません) ----------------
function makeSound() {
  let ctx = null, master = null, muted = false;
  try { muted = localStorage.getItem('bp-boxing-mute') === '1'; } catch {}
  const ok = () => ctx && !muted;
  const noise = (dur, f1, f2, gain, q = 1) => {
    if (!ok()) return;
    const n = ctx.createBufferSource(), b = ctx.createBuffer(1, ctx.sampleRate * dur, ctx.sampleRate), d = b.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    n.buffer = b;
    const f = ctx.createBiquadFilter(); f.type = 'bandpass'; f.Q.value = q;
    f.frequency.setValueAtTime(f1, ctx.currentTime); f.frequency.exponentialRampToValueAtTime(f2, ctx.currentTime + dur);
    const g = ctx.createGain(); g.gain.setValueAtTime(gain, ctx.currentTime); g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + dur);
    n.connect(f).connect(g).connect(master); n.start();
  };
  const tone = (freq, dur, gain, type = 'sine', to = null) => {
    if (!ok()) return;
    const o = ctx.createOscillator(), g = ctx.createGain(); o.type = type;
    o.frequency.setValueAtTime(freq, ctx.currentTime); if (to) o.frequency.exponentialRampToValueAtTime(to, ctx.currentTime + dur);
    g.gain.setValueAtTime(gain, ctx.currentTime); g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + dur);
    o.connect(g).connect(master); o.start(); o.stop(ctx.currentTime + dur);
  };
  return {
    get muted() { return muted; },
    resume() {
      if (!ctx) { try { ctx = new AudioContext(); master = ctx.createGain(); master.gain.value = 0.5; master.connect(ctx.destination); } catch { ctx = null; } }
      ctx?.resume?.();
    },
    toggle() { muted = !muted; try { localStorage.setItem('bp-boxing-mute', muted ? '1' : '0'); } catch {} if (!muted) this.resume(); },
    hit(p = 1) { tone(110, 0.18, 0.7 * Math.min(1.5, p), 'sine', 45); noise(0.12, 1800, 300, 0.5 * Math.min(1.5, p), 0.8); },
    block() { tone(420, 0.08, 0.25, 'triangle', 300); noise(0.08, 3000, 1500, 0.2, 2); },
    whoosh(v = 1) { noise(0.16, 600, 2400, 0.12 * v, 1.5); },
    warn() { tone(880, 0.09, 0.08, 'square'); },
    charge() { tone(300, 0.5, 0.25, 'sawtooth', 1200); },
    bell(n = 1) { for (let i = 0; i < n; i++) setTimeout(() => { tone(1250, 1.2, 0.3); tone(2500, 0.8, 0.08); }, i * 280); },
    cheer(dur = 1.5) { noise(dur, 900, 1400, 0.18, 0.4); noise(dur, 2500, 2000, 0.06, 0.6); },
  };
}

setView(view);
Object.assign(window, { link, bind, G, stage, start, setCharacter, setView });
Object.defineProperty(window, 'player', { get: () => player });
Object.defineProperty(window, 'enemy', { get: () => enemy });
