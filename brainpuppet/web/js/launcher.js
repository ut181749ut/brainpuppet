// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// かんたん起動版の画面(launcher.html)。
// 1. 機材 → 2. 装着チェック → 3. 調整 → 4. 合図と反応 → 5. 遊ぶ
// Python 側(brainpuppet/launcher.py)と WebSocket でやり取りします。
import { BrainLink } from './link.js';
import { Keyboard } from './keyboard.js';
import { startTranslating } from './i18n.js';

const link = new BrainLink({ autoStandalone: false });   // 起動版は Python がないと意味がないので、シミュレーターにしない
const keys = new Keyboard(link);
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const STEPS = ['機材', '装着チェック', '調整', '合図と反応', '遊ぶ'];
const S = {
  step: 0, info: null, sel: { device: 'keyboard', port: '', model: 'MUSE_2_BOARD', emg: '' },
  connecting: false, connected: null, connectErr: '', calib: null, tab: 'boxing',
  boxing: null, play: null, saved: {}, robot: { running: false, error: '', status: null },
  vrc: { running: false, error: '' },
  vts: { running: false, error: '' },
  emgTest: { phase: null, results: {} }, cueMsg: null, cueName: '', cueReps: 8,
  warmUntil: 0, purpose: store('bp_purpose') || 'boxing',
};
function store(k, v) {                       // 画面の好み(目的・言語)だけ、このブラウザに覚えておく
  try { if (v === undefined) return localStorage.getItem(k); localStorage.setItem(k, v); } catch (e) { return null; }
  return v;
}

// ================= 言語 =================
const LANG = store('bp_lang') || (/^ja/i.test(navigator.language || 'ja') ? 'ja' : 'en');
if (LANG === 'en') startTranslating();
{
  const b = document.getElementById('lang');
  if (b) { b.textContent = LANG === 'en' ? '日本語' : 'English';
           b.onclick = () => { store('bp_lang', LANG === 'en' ? 'ja' : 'en'); location.reload(); }; }
}

// ================= 目的 =================
const PURPOSES = [
  { id: 'boxing', label: 'ボクシング', sub: '付属のゲームで遊ぶ' },
  { id: 'vrchat', label: 'VRChat', sub: 'アバターを動かす' },
  { id: 'vtuber', label: 'VTuber', sub: 'VTube Studio・配信' },
  { id: 'dev', label: '自分で作る', sub: 'Unity・Scratch・Python' },
];

// ================= エラーを「次に何をすればいいか」に =================
function friendly(err, dev = S.sel) {
  const e = String(err || '');
  const port = dev.port || '';
  const rules = [
    [/could not open port|FileNotFoundError|指定されたファイルが見つかりません|No such file/i,
      `${port || 'ポート'}が見つかりません。USB ケーブルを挿し直して「探し直す」を押し、出てきたポートを選んでください(充電専用のケーブルだと出てきません)。`],
    [/PermissionError|Access is denied|アクセスが拒否|Resource busy|busy/i,
      `${port || 'ポート'}をほかのアプリが使っています。Arduino IDE のシリアルモニタなどを閉じてから「つなぐ」を押してください。`],
    [/pyserial/i, 'Arduino とやり取りする部品(pyserial)が入っていません。ターミナルで pip install pyserial を実行してから、brainpuppet を起動し直してください。'],
    [/BrainFlow が入っていません|brainflow/i, '脳波計とやり取りする部品(BrainFlow)が入っていません。ターミナルで pip install brainflow を実行してから、brainpuppet を起動し直してください。'],
    [/BOARD_NOT_READY|UNABLE_TO_OPEN_PORT|Timeout|timed out|BOARD_NOT_CREATED/i,
      '機材が見つかりませんでした。電源が入っているか、Bluetooth がオンか、スマホのアプリとつながっていないかを確かめて、もう一度「つなぐ」を押してください。'],
    [/データが届いて|no_data/i, 'つながりましたが、データが届いていません。Arduino に brainpuppet_emg のプログラム(GitHub の examples/arduino/brainpuppet_emg)が書き込まれているか、ケーブルがしっかり挿さっているかを確かめてください。'],
    [/ポートを選んで/, 'ポートを選んでから「つなぐ」を押してください。見つからなければ USB を挿し直して「探し直す」。'],
  ];
  const hit = rules.find(([re]) => re.test(e));
  return { text: hit ? hit[1] : (e || 'つなげませんでした'), detail: hit ? e : '' };
}
const errBox = (err, dev) => { const f = friendly(err, dev);
  return `<div class="msg err">${esc(f.text)}${f.detail ? `<div class="detail">${esc(f.detail)}</div>` : ''}</div>`; };

// ================= 合図(トリガー)と反応 =================
const TRIGGERS = [
  { id: 'fist_left', label: '左の拳を握る', cue: 'fist_left', det: 'fist_left', held: true },
  { id: 'fist_right', label: '右の拳を握る', cue: 'fist_right', det: 'fist_right', held: true },
  { id: 'fist_left_x2', label: '左の拳を 2 回', cue: 'fist_left', count: 2, within: 1.2, det: 'fist_left' },
  { id: 'fist_right_x2', label: '右の拳を 2 回', cue: 'fist_right', count: 2, within: 1.2, det: 'fist_right' },
  { id: 'clench', label: '食いしばる', cue: 'clench', det: 'clench', held: true },
  { id: 'clench_x2', label: '食いしばり 2 回', cue: 'clench', count: 2, within: 1.2, det: 'clench' },
  { id: 'blink_x2', label: 'まばたき 2 回', cue: 'blink', count: 2, within: 1.0, det: 'blink' },
  { id: 'blink_x3', label: 'まばたき 3 回', cue: 'blink', count: 3, within: 1.5, det: 'blink' },
  { id: 'eyes_closed', label: '目を 2 秒閉じる', cue: 'eyes_closed', det: 'eyes_closed', held: true },
  { id: 'tilt_left', label: '頭を左に傾ける', cue: 'tilt_left', det: 'tilt', held: true },
  { id: 'tilt_right', label: '頭を右に傾ける', cue: 'tilt_right', det: 'tilt', held: true },
];
const NEEDS_SHORT = { emg: '筋電センサーが必要', eeg: '脳波計が必要', accel: '傾きセンサーが必要' };

// 機材で出せないときは、キーボードで代わりに出せるようにしておく(F/J = 拳、←→ = 傾き、Space = 食いしばり)
const KEY_FALLBACK = { punch_left: ['fist_left', 'F'], punch_right: ['fist_right', 'J'], dodge_left: ['tilt_left', '←'],
  dodge_right: ['tilt_right', '→'], guard: ['clench', 'Space'] };
const BOX_ACTIONS = [
  { id: 'punch_left', label: '左パンチ', kind: 'when', do: [{ call: 'punch', args: { hand: 'left' } }], prefs: ['fist_left', 'blink_x2', 'clench_x2'] },
  { id: 'punch_right', label: '右パンチ', kind: 'when', do: [{ call: 'punch', args: { hand: 'right' } }], prefs: ['fist_right', 'clench', 'blink_x3'] },
  { id: 'dodge_left', label: '左に避ける', kind: 'when', do: [{ call: 'dodge', args: { side: 'left' } }], prefs: ['tilt_left'] },
  { id: 'dodge_right', label: '右に避ける', kind: 'when', do: [{ call: 'dodge', args: { side: 'right' } }], prefs: ['tilt_right'] },
  { id: 'guard', label: 'ガード(している間)', kind: 'while', start: [{ call: 'guard', args: { on: true } }],
    end: [{ call: 'guard', args: { on: false } }], prefs: ['clench'] },
];
const REACTIONS = [
  { id: 'wave', label: '手を振る', do: [{ play: 'wave' }, { expression: 'joy', duration: 2 }] },
  { id: 'jump', label: 'ジャンプ', do: [{ play: 'jump' }] },
  { id: 'punch_left', label: '左パンチ', do: [{ play: 'punch_left' }, { wait: 0.12, then: [{ effect: 'burst', at: 'leftHand', color: '#ffcc44' }] }] },
  { id: 'punch_right', label: '右パンチ', do: [{ play: 'punch_right' }, { wait: 0.12, then: [{ effect: 'burst', at: 'rightHand', color: '#ffcc44' }] }] },
  { id: 'special', label: '必殺ブロー', do: [{ play: 'special' }, { effect: 'flash', color: '#ffd34d' }] },
  { id: 'dodge_left', label: '左に避ける', do: [{ play: 'dodge_left' }] },
  { id: 'dodge_right', label: '右に避ける', do: [{ play: 'dodge_right' }] },
  { id: 'turn', label: 'くるっと回る', do: [{ play: 'turn_left' }] },
  { id: 'joy', label: '笑顔', do: [{ expression: 'joy', duration: 2 }] },
  { id: 'angry', label: '怒った顔', do: [{ expression: 'angry', duration: 2 }] },
  { id: 'surprised', label: '驚いた顔', do: [{ expression: 'surprised', duration: 1.5 }, { effect: 'text', text: '!', at: 'head' }] },
  { id: 'flash', label: '画面が光る', do: [{ effect: 'flash', color: '#ffffff' }] },
  { id: 'sparks', label: '火花が出る', do: [{ effect: 'burst', at: 'head', color: '#5cc8ff' }] },
];
const PLAY_PREFS = [['fist_left', 'punch_left'], ['fist_right', 'punch_right'], ['clench_x2', 'jump'], ['blink_x3', 'wave'],
  ['tilt_left', 'dodge_left'], ['tilt_right', 'dodge_right'], ['eyes_closed', 'surprised']];

// ================= いまの機材でできること =================
const src = () => link.source;
const live = () => link.mode === 'live';
const idle = () => !src() || src().kind === 'idle';
const hasEeg = () => (src()?.eeg || []).length > 0;
const hasEmg = () => (src()?.emg || []).length > 0;
const hasAcc = () => !!src()?.accel;
const customCues = () => Object.entries(link.cues || {}).filter(([, c]) => c.custom).map(([n, c]) => ({ name: n, ...c }));
const externalCues = () => Object.entries(link.cues || {}).filter(([, c]) => c.external).map(([n, c]) => ({ name: n, ...c }));
function availability(t) {
  if (t.custom) return { ok: true };
  const info = link.cues?.[t.det];
  if (!info) return { ok: !idle(), why: '' };
  return { ok: info.available !== false, why: NEEDS_SHORT[info.needs] || info.reason || '' };
}
const allTriggers = () => [...TRIGGERS, ...customCues().map(c => ({ id: 'custom:' + c.name, label: `自作:${c.label || c.name}`, cue: c.name, custom: true })),
  ...externalCues().map(c => ({ id: 'ext:' + c.name, label: `外部:${c.name}`, cue: c.name, custom: true }))];
const trig = id => allTriggers().find(t => t.id === id);
const slug = () => S.connected?.slug || 'keyboard';

// ================= 描画 =================
function renderSteps() {
  const nav = $('steps');
  nav.innerHTML = STEPS.map((s, i) => {
    const locked = i > 0 && !S.connected;
    return `<button class="${i === S.step ? 'on' : ''} ${i < S.step && S.connected ? 'done' : ''}" data-step="${i}" ${locked ? 'disabled' : ''}>
      <span class="n">${i < S.step && S.connected ? '✓' : i + 1}</span><span class="lbl">${s}</span></button>`;
  }).join('');
  nav.querySelectorAll('button').forEach(b => b.onclick = () => go(+b.dataset.step));
}
function go(i) {
  if (i > 0 && !S.connected) return;
  if (i === 3 && !S.tabChosen) S.tab = S.purpose === 'boxing' ? 'boxing' : 'play';
  if (S.step === 3 && i !== 3) saveConfigs();
  S.step = i;
  render();
  scrollTo({ top: 0 });
}
function render() {
  renderSteps();
  const m = $('main');
  m.innerHTML = [stepDevice, stepCheck, stepCalib, stepMap, stepPlay][S.step]();
  bind[S.step]?.(m);
}
const nav = (next = '次へ', back = true) => `<div class="actions">
  ${back ? '<button class="big" data-nav="-1">戻る</button>' : ''}<span class="grow"></span>
  ${next ? `<button class="big primary" data-nav="1">${next} →</button>` : ''}</div>`;
const bindNav = m => m.querySelectorAll('[data-nav]').forEach(b => b.onclick = () => go(S.step + +b.dataset.nav));

// ---------- 1. 機材 ----------
function stepDevice() {
  const info = S.info;
  if (!info) return `<h2>機材を選ぶ</h2><p class="lead">brainpuppet の本体とつないでいます…</p>`;
  const sigName = { eeg: '脳波', emg: '筋電', 'emg?': '筋電(腕に貼れば)', accel: '傾き' };
  const cards = info.devices.map(d => `<button class="dev ${S.sel.device === d.id ? 'sel' : ''}" data-dev="${d.id}">
      <b>${esc(d.label)}</b><span class="sub">${esc(d.sub)}</span>
      ${d.missing ? `<span class="miss">${esc(d.missing)}</span>` : ''}
      <span class="sig">${d.signals.map(s => `<span class="tag on">${sigName[s]}</span>`).join('')}</span></button>`).join('');
  const d = info.devices.find(x => x.id === S.sel.device) || info.devices[0];
  const ports = info.ports || [];
  const portSel = `<select id="port"><option value="">選んでください</option>${ports.map(p =>
    `<option value="${esc(p.port)}" ${p.port === S.sel.port ? 'selected' : ''}>${esc(p.label)}</option>`).join('')}</select>`;
  let form = '';
  if (d.id === 'muse') form = `<label for="model">機種</label><select id="model">${d.models.map(m =>
    `<option value="${m.id}" ${m.id === S.sel.model ? 'selected' : ''}>${m.label}</option>`).join('')}</select>
    <span></span><span class="note">Muse の電源を入れてから「つなぐ」を押してください。スマホの Muse アプリとは同時につなげません。</span>`;
  if (d.id === 'cyton') form = `<label for="port">ドングルのポート</label><div style="display:flex;gap:8px">${portSel}<button id="rescan">探し直す</button></div>
    <label for="emg">腕の筋電</label><select id="emg"><option value="">使わない(脳波だけ)</option>
      <option value="6,7" ${S.sel.emg === '6,7' ? 'selected' : ''}>7・8 番の電極を左右の腕に貼った</option></select>`;
  if (d.id === 'arduino') form = `<label for="port">Arduino のポート</label><div style="display:flex;gap:8px">${portSel}<button id="rescan">探し直す</button></div>
    <span></span><span class="note">${ports.length ? 'Arduino と書かれたものを選んでください。わからなければ、USB を抜き差しして増えたものです。'
      : 'ポートが見つかりません。USB ケーブルでつないで「探し直す」を押してください。'}</span>`;
  if (d.id === 'keyboard') form = `<span></span><span class="note">脳波計などがなくても、キーボードで合図を出して全部の機能を試せます。画面に出る信号はダミー(本物の脳波ではありません)です。</span>`;
  const st = S.connected ? `<div class="msg ok">「${esc(deviceLabel(S.connected))}」につながっています。</div>` : '';
  const err = S.connectErr ? errBox(S.connectErr) : '';
  const last = info.last?.id && !S.connected && !S.connecting ? info.last : null;
  const lastMissing = last && usesPort(last) && last.port && !(info.ports || []).some(p => p.port === last.port);
  const quick = last ? `<div class="quick"><button class="big primary" id="quick">前回と同じ「${esc(deviceLabel(last))}」でつなぐ</button>
    <span class="note">${lastMissing ? `${esc(last.port)} が見つかりません。USB を挿してから押してください。` : 'ほかの機材を使うときは、下から選んでください。'}</span></div>` : '';
  const purpose = `<h3>何に使いますか</h3><div class="chips">${PURPOSES.map(p => `<button class="chip ${S.purpose === p.id ? 'on' : ''}" data-purpose="${p.id}">
    <b>${p.label}</b><span>${p.sub}</span></button>`).join('')}</div>`;
  return `<h2>機材を選ぶ</h2><p class="lead">使う機材を選んで「つなぐ」を押してください。</p>${quick}
    <div class="grid">${cards}</div><div class="form">${form}</div>${purpose}${err}${st}
    <div class="actions"><span class="grow"></span>
      ${S.connected ? '<button class="big" id="disconnect">外す</button>' : ''}
      <button class="big ${S.connected ? '' : 'primary'}" id="connect" ${S.connecting || d.missing ? 'disabled' : ''}>${S.connecting ? 'つないでいます…' : S.connected ? 'つなぎ直す' : 'つなぐ'}</button>
      ${S.connected ? '<button class="big primary" data-nav="1">次へ →</button>' : ''}</div>`;
}
// ポート(COM5 など)でつなぐ機材か。そうでない機材(機材なし・Muse)に、前に選んだポートを出さない
function usesPort(dev) { return !!S.info?.devices.find(x => x.id === dev.id)?.needs_port; }
function deviceLabel(dev) {
  const d = S.info?.devices.find(x => x.id === dev.id);
  return (dev.id === 'muse' ? (dev.model === 'MUSE_S_BOARD' ? 'Muse S' : 'Muse 2') : d?.label || dev.id) + (dev.port && usesPort(dev) ? `(${dev.port})` : '');
}
const bind = [];
bind[0] = m => {
  m.querySelectorAll('[data-dev]').forEach(b => b.onclick = () => { S.sel.device = b.dataset.dev; S.connectErr = ''; render(); });
  const v = id => m.querySelector('#' + id);
  if (v('port')) v('port').onchange = e => { S.sel.port = e.target.value; };
  if (v('model')) v('model').onchange = e => { S.sel.model = e.target.value; };
  if (v('emg')) v('emg').onchange = e => { S.sel.emg = e.target.value; };
  if (v('rescan')) v('rescan').onclick = () => link.send({ cmd: 'launcher' });
  if (v('disconnect')) v('disconnect').onclick = () => link.send({ cmd: 'disconnect' });
  m.querySelectorAll('[data-purpose]').forEach(b => b.onclick = () => { S.purpose = store('bp_purpose', b.dataset.purpose); render(); });
  if (v('quick')) v('quick').onclick = () => {
    const L = S.info.last;
    Object.assign(S.sel, { device: L.id, port: L.port || '', model: L.model || S.sel.model, emg: (L.emg || []).join(',') });
    S.connecting = true; S.connectErr = ''; render();
    link.send({ cmd: 'connect', device: L.id, port: L.port || '', model: L.model, emg: L.emg || [] });
  };
  if (!v('connect')) return;
  v('connect').onclick = () => {
    S.connecting = true; S.connectErr = ''; render();
    link.send({ cmd: 'connect', device: S.sel.device, port: S.sel.port, model: S.sel.model,
                emg: S.sel.emg ? S.sel.emg.split(',').map(Number) : [] });
  };
  bindNav(m);
};

// ---------- 2. 装着チェック ----------
const HEAD_POS = { TP9: [52, 128], AF7: [92, 52], AF8: [168, 52], TP10: [208, 128], Fp1: [108, 40], Fp2: [152, 40] };
const Q_TEXT = { good: '良好', noisy: 'ノイズが多い', off: '外れています', unused: 'つないでいません(使いません)' };
// 筋電のうち、ほかの腕は信号があるのに、この腕だけずっと 0 = センサーをつないでいない(1 個で使っている)
const unusedArm = c => c.kind === 'emg' && c.quality === 'off' &&
  (link.device?.channels || []).some(o => o.kind === 'emg' && o.name !== c.name && o.quality !== 'off');
const qualityOf = c => unusedArm(c) ? 'unused' : c.quality;
const armUsed = n => !(link.device?.channels || []).some(c => c.name === (n === 'fist_left' ? 'EMG_L' : 'EMG_R') && unusedArm(c));
const Q_CLS = { good: 'ok', noisy: 'warn', off: 'bad', unused: '' };
function stepCheck() {
  const s = src() || {};
  let html = `<h2>装着を確かめる</h2><p class="lead">表示が緑になるまで、電極やセンサーの付け方を直してください。</p>`;
  if (S.connected?.id === 'keyboard') {
    html += `<div class="msg info">機材なしで試しています。キーボードで合図を出せます(下の表)。画面のどこかをクリックしてから押してください。</div>
      <div class="two" style="margin-top:14px"><div class="panel"><h3 style="margin-top:0">キー</h3><div class="keys" style="display:grid">
      <span><kbd>F</kbd> <kbd>J</kbd></span><span>左 / 右の拳を握る</span><span><kbd>Space</kbd></span><span>食いしばる</span>
      <span><kbd>B</kbd></span><span>まばたき</span><span><kbd>E</kbd></span><span>目を閉じる(2 秒以上)</span>
      <span><kbd>←</kbd> <kbd>→</kbd></span><span>頭を傾ける</span><span><kbd>Q</kbd> <kbd>W</kbd></span><span>集中 / リラックス(押している間)</span>
      </div></div><div class="panel"><h3 style="margin-top:0">反応</h3>${meters()}</div></div>`;
    return html + nav();
  }
  if ((s.eeg || []).length) {
    const known = s.eeg.every(n => HEAD_POS[n]);
    html += `<h3>脳波の電極</h3><div class="two"><div class="panel">${known ? headSvg(s.eeg) : ''}<div id="eegq"></div></div>
      <div class="panel"><div id="eegadv"></div></div></div>`;
  }
  if (performance.now() < S.warmUntil) html += `<div class="msg info" id="warm">腕の力を抜いて、そのままにしてください。ふだんの値を覚えています…</div>`;
  if ((s.emg || []).length) {
    html += `<h3>筋電センサー(腕)</h3><div class="two"><div class="panel"><div id="emgq"></div>${fistMeters()}
      <div class="note" style="margin-top:8px">握って「握った!」が出れば反応しています。白い線を超えると「握った」になります。感度を上げると線が下がり、軽く握っても反応します。</div>
      ${['fist_left', 'fist_right'].filter(n => link.cues?.[n] && armUsed(n)).map(n => `<div class="meter"><span>感度(${n === 'fist_left' ? '左' : '右'})</span>
        <input type="range" min="0" max="1" step="0.05" value="${link.cues[n].sensitivity ?? 0.5}" data-sens="${n}"><span class="v">${(+(link.cues[n].sensitivity ?? 0.5)).toFixed(2)}</span></div>`).join('')}
      </div><div class="panel">${emgTestHtml()}</div></div>`;
  }
  if (s.accel) html += `<h3>傾きセンサー</h3><div class="panel">${meterRow('tilt', '頭の傾き', true)}<div class="note">頭を左右に傾けると、バーが動きます。</div></div>`;
  if (s.status === 'error' || s.status === 'no_data') html += errBox(s.error || link.device?.error || (s.status === 'no_data' ? 'no_data' : ''), S.connected || S.sel);
  return html + nav();
}
function headSvg(names) {
  return `<svg class="head" viewBox="0 0 260 200" aria-label="頭の電極の位置"><ellipse cx="130" cy="112" rx="96" ry="82" fill="none" stroke="#3a4452" stroke-width="2"/>
    <path d="M118 31 L130 16 L142 31" fill="none" stroke="#3a4452" stroke-width="2"/>
    <text x="130" y="196" text-anchor="middle" fill="#97a0ad" font-size="11">上から見た頭(上がおでこ)</text>
    ${names.map(n => { const [x, y] = HEAD_POS[n]; return `<circle cx="${x}" cy="${y}" r="13" data-elec="${n}" fill="#3a4452"/>
      <text x="${x}" y="${y + 30}" text-anchor="middle" fill="#97a0ad" font-size="11">${n}</text>`; }).join('')}</svg>`;
}
const ELEC_JP = { TP9: '左耳の後ろ', AF7: '左のおでこ', AF8: '右のおでこ', TP10: '右耳の後ろ', EMG_L: '左腕', EMG_R: '右腕' };
function adviceFor(c) {
  const where = ELEC_JP[c.name] || c.name;
  if (c.quality === 'off') return c.kind === 'emg'
    ? `${where}: 信号がありません。電極パッドがはがれていないか、ケーブルが抜けていないか確かめてください。`
    : `${where}: 肌に触れていません。髪をよけて、電極を少し押し当ててください。`;
  if (c.quality === 'noisy') return c.line > 0.35
    ? `${where}: 電源のノイズが入っています。ノートパソコンなら電源ケーブルを抜くと良くなることがあります。`
    : `${where}: ノイズが多いです。体を動かさず、ケーブルが揺れないようにしてください。`;
  return '';
}
function meterRow(name, label, center = false, thr = false) {
  return `<div class="meter"><span>${label}</span><div class="track"><div class="fill" data-val="${name}" ${center ? 'data-center="1"' : ''}></div>
    ${thr ? `<div class="thr" data-thr="${name}"></div>` : ''}</div><span class="v" data-num="${name}">0.00</span></div>`;
}
const fistMeters = () => ['fist_left', 'fist_right'].filter(armUsed).map(n => meterRow(n, n === 'fist_left' ? '左の拳' : '右の拳', false, true)).join('') +
  `<div class="qrow"><span>判定:</span>${['fist_left', 'fist_right'].filter(armUsed).map(n => `<b data-fist="${n}">${n === 'fist_left' ? '左' : '右'} —</b>`).join('')}</div>`;
function meters() {
  return [['fist_left', '左の拳'], ['fist_right', '右の拳'], ['clench', '食いしばり'], ['blink', 'まばたき'], ['eyes_closed', '目を閉じる'],
    ['focus', '集中度'], ['relax', 'リラックス']].map(([n, l]) => meterRow(n, l)).join('') + meterRow('tilt', '頭の傾き', true);
}
// 筋電センサーの確認: 力を抜く → 左を握る → 右を握る
const EMG_TESTS = [
  { id: 'rest', title: '腕の力を抜く', run: '力を抜いて、手を楽にしておいてください(3 秒)', secs: 3 },
  { id: 'left', title: '左の拳を握る', run: '左手をぎゅっと握ってください', secs: 6 },
  { id: 'right', title: '右の拳を握る', run: '右手をぎゅっと握ってください', secs: 6 },
];
function emgTestHtml() {
  const T = S.emgTest;
  return `<h3 style="margin-top:0">動作の確認</h3>${EMG_TESTS.filter(t => !(t.id === 'left' && !armUsed('fist_left')) && !(t.id === 'right' && !armUsed('fist_right'))).map(t => {
    const r = T.results[t.id];
    const cls = T.phase === t.id ? 'run' : r ? (r.ok ? 'ok' : r.ok === null ? '' : 'ng') : '';
    const icon = T.phase === t.id ? '…' : r ? (r.ok ? '✓' : r.ok === null ? '–' : '×') : '';
    const sub = T.phase === t.id ? `<span data-test-left>${t.run}</span>` : r ? esc(r.msg) : '';
    return `<div class="test"><span class="ic ${cls}">${icon}</span><span class="t">${t.title}</span><span class="s">${sub}</span></div>`;
  }).join('')}<div class="actions" style="margin-top:10px"><button id="emgtest" class="${T.phase ? '' : 'primary'}" ${T.phase ? 'disabled' : ''}>
    ${Object.keys(T.results).length ? 'もう一度確かめる' : '確かめる'}</button></div>`;
}
// 実際に「握った」と判定されているか(しきい値は感度とセンサーの種類で変わるので、値ではなく合図で見る)
const FIST = { fist_left: false, fist_right: false };
const THR = {};                                         // 「握った」になる高さ(0〜1)。Python から毎回届く
link.on('state', m => { if (m.thresholds) Object.assign(THR, m.thresholds); });
link.on('*', ev => {
  if (ev.name in FIST) FIST[ev.name] = true;
  else if (ev.name?.endsWith('_end') && ev.name.slice(0, -4) in FIST) FIST[ev.name.slice(0, -4)] = false;
});
link.on('hello', () => { FIST.fist_left = FIST.fist_right = false; });
async function runEmgTest() {
  const T = S.emgTest; T.results = {};
  const v = n => link.values[n] ?? 0;
  // 右腕(A1)から 0 しか来ない = センサー 1 個で使っている(Arduino 側で RIGHT_ARM = false)
  S.oneArm = (link.device?.channels || []).some(c => c.name === 'EMG_R' && unusedArm(c));
  for (const t of EMG_TESTS) {
    T.phase = t.id; render();
    const t0 = performance.now();
    let maxL = 0, maxR = 0, heldMs = 0, last = t0, done = false, firedL = false, firedR = false;
    while (performance.now() - t0 < t.secs * 1000) {
      await new Promise(r => setTimeout(r, 50));
      const now = performance.now(), L = v('fist_left'), R = v('fist_right');
      maxL = Math.max(maxL, L); maxR = Math.max(maxR, R);
      firedL ||= FIST.fist_left; firedR ||= FIST.fist_right;
      const mine = t.id === 'left' ? FIST.fist_left : FIST.fist_right, other = t.id === 'left' ? FIST.fist_right : FIST.fist_left;
      if (t.id !== 'rest') { heldMs = mine && !other ? heldMs + (now - last) : 0; if (heldMs > 300) { done = true; break; } }
      last = now;
      const el = document.querySelector('[data-test-left]');
      if (el) el.textContent = `${t.run}(残り ${Math.ceil(t.secs - (now - t0) / 1000)} 秒)`;
    }
    const off = (link.device?.channels || []).filter(c => c.kind === 'emg' && c.quality === 'off').map(c => ELEC_JP[c.name] || c.name);
    let ok, msg;
    if (t.id === 'rest') {
      const usedOff = off.filter(n => !(n === '右腕' && S.oneArm));
      ok = !firedL && !firedR && !usedOff.length;
      msg = usedOff.length ? `${usedOff.join('・')}のセンサーから信号が来ていません。パッドとケーブルを確かめてください。`
        : ok ? '力を抜いたときは静かです。' : `力を抜いているのに${firedL ? '左' : '右'}が反応しています。感度を下げるか、腕を机に置いて楽にしてください。`;
    } else {
      const mine = t.id === 'left' ? maxL : maxR, jp = t.id === 'left' ? '左' : '右', ot = t.id === 'left' ? '右' : '左';
      const fMine = t.id === 'left' ? firedL : firedR, fOther = t.id === 'left' ? firedR : firedL;
      ok = done;
      msg = ok ? `${jp}の拳を見分けられました。(強さ ${mine.toFixed(2)})`
        : fMine && fOther ? `${ot}も一緒に反応しました。左右のケーブルが入れ替わっていないか、電極同士が近すぎないか確かめてください。`
        : mine > 0.1 ? `少し反応しましたが、足りません(強さ ${mine.toFixed(2)})。もっと強く握るか、${jp}の感度を上げてください。`
        : `${jp}が反応しません。パッドを、握ると盛り上がる前腕の筋肉(手首と肘の間の、手のひら側)に貼り直してください。`;
    }
    if (t.id === 'right' && S.oneArm && !ok) { ok = null; msg = 'センサーが 1 個なので飛ばしました。'; }
    T.results[t.id] = { ok, msg };
  }
  T.phase = null; render();
}
bind[1] = m => {
  m.querySelectorAll('[data-sens]').forEach(r => r.oninput = e => {
    link.set(`${r.dataset.sens}.sensitivity`, +e.target.value);
    r.nextElementSibling.textContent = (+e.target.value).toFixed(2);
  });
  const b = m.querySelector('#emgtest');
  if (b) b.onclick = runEmgTest;
  bindNav(m);
};

// ---------- 3. 調整 ----------
function stepCalib() {
  const steps = [];
  if (hasEmg() || hasEeg()) steps.push(hasEeg() ? 'リラックス(ぼんやり画面を見る)' : '腕の力を抜く');
  if (hasEeg()) steps.push('集中(頭の中で引き算)');
  if (hasAcc()) steps.push('頭を左に傾ける');
  if (hasEmg()) for (const n of ['fist_left', 'fist_right']) if (armUsed(n)) steps.push(n === 'fist_left' ? '左の拳を握る' : '右の拳を握る');
  // かかる時間(hub.calibrate と同じ数え方: 準備 3 秒 + 力を抜く + 集中 + 傾き 4 秒 + 拳 3 秒ずつ)
  const arms = hasEmg() ? ['fist_left', 'fist_right'].filter(armUsed).length : 0;
  const secs = n => 3 + n + (hasEeg() ? n : 0) + (hasAcc() ? 4 : 0) + 3 * arms;
  const round5 = x => Math.round(x / 5) * 5;
  const c = S.calib;
  const state = c?.done ? `<div class="msg ok">調整しました。${c.sep != null ? `集中したときとの差: ${(+c.sep).toFixed(2)}(大きいほど、集中度がはっきり動きます)` : ''}</div>`
    : link.calibrated ? `<div class="msg info">前回この機材で調整した結果を使っています。付け直したときや、日が変わったときはやり直すのがおすすめです。</div>` : '';
  return `<h2>調整(キャリブレーション)</h2>
    <p class="lead">あなたのふだんの状態と、合図を出したときの違いを覚えます。画面の案内どおりにしてください。</p>
    <div class="panel"><b>やること</b><ol style="margin:6px 0 0;padding-left:22px">${steps.map(s => `<li>${s}</li>`).join('')}</ol></div>
    ${state}
    <div class="actions"><button class="big primary" id="cal">${LANG === 'en' ? `Start calibration (~${round5(secs(15))} s)` : `調整を始める(約 ${round5(secs(15))} 秒)`}</button>
      <button class="big" id="calq">${LANG === 'en' ? `Quick (~${round5(secs(7))} s)` : `短く(約 ${round5(secs(7))} 秒)`}</button></div>${nav(link.calibrated || c?.done ? '次へ' : 'あとでやる')}`;
}
bind[2] = m => {
  m.querySelector('#cal').onclick = () => link.calibrate(false);
  m.querySelector('#calq').onclick = () => link.calibrate(true);
  bindNav(m);
};

// ---------- 4. 合図と反応 ----------
function trigOptions(selected, { held = false } = {}) {
  const opts = allTriggers().filter(t => !held || t.held);
  return `<option value="">使わない</option>` + opts.map(t => {
    const a = availability(t);
    return `<option value="${esc(t.id)}" ${t.id === selected ? 'selected' : ''} ${a.ok ? '' : 'disabled'}>${esc(t.label)}${a.ok ? '' : `(${a.why})`}</option>`;
  }).join('');
}
function defaultsBoxing() {
  const used = new Set(), out = {};
  for (const a of BOX_ACTIONS) {
    const pick = a.prefs.find(id => !used.has(id) && availability(trig(id)).ok) || '';
    if (pick) used.add(pick);
    out[a.id] = pick;
  }
  return out;
}
function defaultsPlay() {
  return PLAY_PREFS.filter(([t]) => availability(trig(t)).ok).slice(0, 5).map(([t, r]) => ({ trig: t, react: r }));
}
function stepMap() {
  S.boxing ??= defaultsBoxing();
  S.play ??= defaultsPlay();
  const tabs = `<div class="tabs"><button data-tab="boxing" class="${S.tab === 'boxing' ? 'on' : ''}">ボクシング</button>
    <button data-tab="play" class="${S.tab === 'play' ? 'on' : ''}">自由に試す・配信</button><button data-tab="custom" class="${S.tab === 'custom' ? 'on' : ''}">自分の合図を登録</button></div>`;
  let body = '';
  if (S.tab === 'boxing') {
    body = `<table class="map">${BOX_ACTIONS.map(a => `<tr><td>${a.label}</td><td class="arrow">←</td>
      <td><select data-box="${a.id}">${trigOptions(S.boxing[a.id], { held: a.kind === 'while' })}</select></td></tr>`).join('')}</table>
      <p class="note">${hasEeg() ? 'パンチの威力は集中度、スタミナの回復はリラックス度で決まります。'
        : '脳波計がないので、パンチの威力やスタミナは一定です(遊んでいる間、キーボードの Q / W で代わりに上げられます)。'}
        「使わない」にした動きのうち、いまの機材で出せないものは、キーボード(F / J / ← → / Space)で代わりにできます。</p>`;
    const dup = dupes(Object.values(S.boxing));
    if (dup.length) body += `<div class="msg warn">「${dup.map(id => trig(id)?.label).join('」「')}」を 2 つ以上の動きに使っています。同時に動きます。</div>`;
  } else if (S.tab === 'play') {
    body = `<p class="note" style="margin-top:0">左の合図が出たら、右の動きをします。開発画面と配信用の画面で使います。</p>
      <table class="map">${S.play.map((r, i) => `<tr><td><select data-ptrig="${i}">${trigOptions(r.trig)}</select></td><td class="arrow">→</td>
      <td><select data-preact="${i}">${REACTIONS.map(x => `<option value="${x.id}" ${x.id === r.react ? 'selected' : ''}>${x.label}</option>`).join('')}</select></td>
      <td style="width:40px"><button data-pdel="${i}" aria-label="この行を消す">×</button></td></tr>`).join('')}</table>
      <div class="actions" style="margin-top:10px"><button id="padd">＋ 追加</button></div>`;
  } else {
    const list = customCues();
    const m = S.cueMsg;
    body = `<p class="note" style="margin-top:0">最初から入っていない動き(眉を上げる、手首を曲げる など)を、お手本を見せて覚えさせます。
      覚えた合図は、ほかのタブの選択肢に「自作:」として出ます。</p>
      <div class="form" style="margin-top:6px"><label for="cname">名前</label><input type="text" id="cname" value="${esc(S.cueName)}" placeholder="眉を上げる">
      <label for="creps">お手本の回数</label><select id="creps">${[5, 8, 12].map(n => `<option ${n === S.cueReps ? 'selected' : ''}>${n}</option>`).join('')}</select></div>
      <div class="actions"><button class="primary" id="cadd">録って覚えさせる</button></div>
      ${m ? `<div class="msg ${m.ok ? (m.warn ? 'warn' : 'ok') : 'err'}">${esc(m.text)}</div>` : ''}
      <h3>登録した合図</h3>${list.length ? list.map(c => `<div class="qrow"><b>${esc(c.label || c.name)}</b>
        <span class="note">${c.accuracy != null ? `見分けの正しさ ${Math.round(c.accuracy * 100)}%` : ''}</span><span class="grow" style="flex:1"></span>
        <button data-cdel="${esc(c.name)}">消す</button></div>`).join('') : '<p class="note">まだありません。</p>'}`;
  }
  return `<h2>合図と反応を結び付ける</h2><p class="lead">どの合図で、どう動くかを決めます。いまの機材で出せない合図は選べません。</p>${tabs}${body}${nav('保存して次へ')}`;
}
const dupes = ids => ids.filter((id, i) => id && ids.indexOf(id) !== i).filter((v, i, a) => a.indexOf(v) === i);
bind[3] = m => {
  m.querySelectorAll('[data-tab]').forEach(b => b.onclick = () => { S.tab = b.dataset.tab; S.tabChosen = true; render(); });
  m.querySelectorAll('[data-box]').forEach(s => s.onchange = e => { S.boxing[s.dataset.box] = e.target.value; render(); });
  m.querySelectorAll('[data-ptrig]').forEach(s => s.onchange = e => { S.play[+s.dataset.ptrig].trig = e.target.value; });
  m.querySelectorAll('[data-preact]').forEach(s => s.onchange = e => { S.play[+s.dataset.preact].react = e.target.value; });
  m.querySelectorAll('[data-pdel]').forEach(b => b.onclick = () => { S.play.splice(+b.dataset.pdel, 1); render(); });
  const add = m.querySelector('#padd');
  if (add) add.onclick = () => { S.play.push({ trig: '', react: 'wave' }); render(); };
  const cadd = m.querySelector('#cadd');
  if (cadd) {
    m.querySelector('#cname').oninput = e => { S.cueName = e.target.value; };
    m.querySelector('#creps').onchange = e => { S.cueReps = +e.target.value; };
    cadd.onclick = () => {
      const name = S.cueName.trim();
      if (!name) { S.cueMsg = { ok: false, text: '名前を入れてください' }; render(); return; }
      S.cueMsg = null;
      link.send({ cmd: 'cue_add', name, reps: S.cueReps });
    };
  }
  m.querySelectorAll('[data-cdel]').forEach(b => b.onclick = () => link.send({ cmd: 'cue_delete', name: b.dataset.cdel }));
  bindNav(m);
};

// ---- 設定ファイルを作って保存 ----
const whenOf = t => ({ cue: t.cue, ...(t.count ? { count: t.count, within: t.within } : {}) });
const usesValue = (r, names) => JSON.stringify(r).match(new RegExp(`"(value|from)":"(${names.join('|')})"`));
const actionRule = r => /"call":"(punch|dodge|guard)"/.test(JSON.stringify(r.do || r.start || []));
let BASE = {};
async function base(name) {
  BASE[name] ??= await fetch(`configs/${name}.json`).then(r => r.json());
  return structuredClone(BASE[name]);
}
async function buildBoxing() {
  const cfg = await base('boxing');
  const rules = [], keyOnly = {};
  const make = (a, t, extra = {}) => a.kind === 'while'
    ? { name: `${t.label}(している間)→ ${a.label.replace('(している間)', '')}`, while: { cue: t.cue }, start: a.start, end: a.end, ...extra }
    : { name: `${t.label} → ${a.label}`, when: whenOf(t), do: a.do, ...extra };
  for (const a of BOX_ACTIONS) {
    const t = trig(S.boxing[a.id]);
    if (t) { rules.push(make(a, t)); continue; }
    const [cue, key] = KEY_FALLBACK[a.id] || [];
    const kt = trig(cue);
    if (kt && !availability(kt).ok) {          // 機材では出せない合図 → キーボードだけで出る
      rules.push(make(a, { ...kt, label: `キー「${key}」` }, { optional: true }));
      keyOnly[a.id] = key;
    }
  }
  const rest = cfg.rules.filter(r => !actionRule(r))
    .map(r => (!hasEeg() && usesValue(r, ['focus', 'relax'])) ? { ...r, optional: true } : r);   // Q / W キーで代わりに動かせる
  cfg.rules = [...rules, ...rest];
  const lbl = id => trig(S.boxing[id])?.label || (keyOnly[id] && `キー「${keyOnly[id]}」`);
  const pair = (a, b, none) => (lbl(a) || lbl(b)) ? `${lbl(a) || '—'} / ${lbl(b) || '—'}` : none;
  cfg.controls = {
    punch: pair('punch_left', 'punch_right', '(なし)'),
    dodge: pair('dodge_left', 'dodge_right', '(なし)'),
    guard: lbl('guard') ? `${lbl('guard')}(している間)` : '(なし)',
    ...(hasEeg() ? {} : { power: '脳波計がないので一定(キーボードの Q で代わりに)', stamina: '脳波計がないので一定(W で代わりに)',
      special: '脳波計がないので使えません(Q 長押しで代わりに)' }),
  };
  cfg.launcher = { device: slug(), boxing: S.boxing };
  return cfg;
}
async function buildPlay() {
  const cfg = await base('playground');
  const keep = cfg.rules.filter(r => {
    const s = JSON.stringify(r);
    if (/"cue":"(?!blink")/.test(s)) return false;                 // 合図のルールは画面で決めたものに置き換える
    if (/"cue":"blink"/.test(s)) return availability(trig('blink_x2')).ok;
    return true;
  }).map(r => (!hasEeg() && usesValue(r, ['focus', 'relax'])) ? { ...r, optional: true } : r);
  const rules = S.play.filter(r => trig(r.trig)).map(r => {
    const t = trig(r.trig), x = REACTIONS.find(y => y.id === r.react) || REACTIONS[0];
    return { name: `${t.label} → ${x.label}`, when: whenOf(t), do: x.do };
  });
  cfg.rules = [...rules, ...keep];
  cfg.launcher = { device: slug(), play: S.play };
  return cfg;
}
async function saveConfigs() {
  if (!S.connected) return;
  link.send({ cmd: 'save_config', name: `boxing_${slug()}`, config: await buildBoxing() });
  link.send({ cmd: 'save_config', name: `playground_${slug()}`, config: await buildPlay() });
}

// ---------- 5. 遊ぶ ----------
// 目的ごとに、上に出すカードの順番
const PLAY_ORDER = {
  boxing: ['boxing', 'free', 'obs', 'robot', 'vrchat', 'vts', 'dev'],
  vrchat: ['vrchat', 'free', 'boxing', 'obs', 'vts', 'robot', 'dev'],
  vtuber: ['vts', 'obs', 'free', 'boxing', 'vrchat', 'robot', 'dev'],
  dev: ['dev', 'free', 'boxing', 'obs', 'vts', 'vrchat', 'robot'],
};
const runDot = (on, err) => `<span class="dot ${err ? 'bad' : on ? 'ok' : ''}"></span><span class="state">${err ? '止まっています' : on ? '動いています' : '止まっています'}</span>`;
function stepPlay() {
  const u = n => S.saved[n] || '';
  const box = `boxing.html?config=${encodeURIComponent(u(`boxing_${slug()}`))}`;
  const pg = `index.html?config=${encodeURIComponent(u(`playground_${slug()}`))}`;
  const obs = `${location.origin}/index.html?obs=1&config=${encodeURIComponent(u(`playground_${slug()}`))}`;
  const ws = `ws://127.0.0.1:${location.port || 80}/ws`;
  const arduino = S.connected?.id === 'arduino';
  const R = S.robot, V = S.vrc, T = S.vts;
  const card = (id, title, body, extra = '') => `<div class="pcard" data-card="${id}"><div class="ph"><b>${title}</b>${extra}</div>${body}</div>`;
  const C = {
    boxing: `<a class="pcard link" href="${box}" target="_blank" rel="noopener" data-card="boxing"><div class="ph"><b>ボクシング</b></div>
      <span class="sub">${esc(Object.values(S.boxing || {}).filter(Boolean).length)} 個の操作を割り当て済み</span><span class="go">開く →</span></a>`,
    free: `<a class="pcard link" href="${pg}" target="_blank" rel="noopener" data-card="free"><div class="ph"><b>自由に試す</b></div>
      <span class="sub">自分の VRM・GLB モデルや、Mixamo の動きを画面にドラッグして試せます</span><span class="go">開く →</span></a>`,
    obs: card('obs', '配信用(OBS)', `<span class="sub">OBS の「ブラウザ」ソースにこのアドレスを貼り、背景の緑をクロマキーで抜いてください</span>
      <div class="copy"><input type="text" readonly value="${esc(obs)}" id="obsurl"><button data-copy="obsurl">コピー</button></div>`),
    robot: card('robot', 'ロボットアーム', arduino ? `<span class="sub">左の拳 = つかむ、右の拳の強さ = 腕の高さ、右の拳 2 回 = 根元を回す。
      PC から命令が 1.5 秒届かなくなると、Arduino が自分で止まります。</span>
      <div class="actions"><button class="${R.running ? '' : 'primary'}" id="robot">${R.running ? '止める' : '動かす'}</button>
      <span class="note" id="robotst">${R.running ? robotText() : ''}</span></div>${R.error ? errBox(R.error) : ''}`
      : '<span class="sub">筋電セット(Arduino)をつないだときに使えます。</span>', arduino ? runDot(R.running, R.error) : ''),
    vrchat: card('vrchat', 'VRChat', `<span class="sub">先に VRChat の「アクションメニュー → オプション → OSC」をオンにしてください。
      拳 → ジャンプ、食いしばり・右の拳 → 前に歩く、頭の傾き → 向きを変える。BP_Focus などのパラメーターで表情も変えられます(docs/vrchat.md)。</span>
      <div class="actions"><button class="${V.running ? '' : 'primary'}" id="vrc">${V.running ? '止める' : 'VRChat に送る'}</button>
      <span class="note" id="vrcst">${V.running ? vrcText() : ''}</span></div>${V.error ? errBox(V.error) : ''}`, runDot(V.running, V.error)),
    vts: card('vts', 'VTube Studio', `<span class="sub">先に VTube Studio の設定で「VTube Studio API を起動」をオンに(ポート 8001)。初めてのときは VTube Studio の画面で「許可」を押します。
      BP_FistLeft・BP_Focus などのパラメーターが自動で作られます。ホットキーに BP_PunchLeft などの名前を付けると、拳で表情を出せます(docs/vtubestudio.md)。</span>
      <div class="actions"><button class="${T.running ? '' : 'primary'}" id="vts">${T.running ? '止める' : 'VTube Studio に送る'}</button>
      <span class="note" id="vtsst">${T.running ? esc(vtsText()) : ''}</span></div>${T.error ? errBox(T.error) : ''}`, runDot(T.running, T.error)),
    dev: card('dev', 'Unity・Scratch・Python', `<span class="sub">brainpuppet が動いている間、合図はこのアドレスから流れています。Unity の Brainpuppet の「Url」や、Scratch の「ポート」に入れてください。</span>
      <div class="copy"><input type="text" readonly value="${esc(ws)}" id="wsurl"><button data-copy="wsurl">コピー</button></div>
      <div class="note" style="margin-top:6px">Scratch(TurboWarp)はポート ${esc(location.port || 80)}。Unity: docs/unity.md、Scratch: docs/scratch.md、Python: <code>import brainpuppet as bp</code></div>`),
  };
  const order = PLAY_ORDER[S.purpose] || PLAY_ORDER.boxing;
  return `<h2>遊ぶ</h2><p class="lead">選ぶと、新しいタブで開きます。このページは開いたままにしておいてください。</p>
    <div class="pgrid">${order.map(id => C[id]).join('')}</div>
    <div class="actions"><button class="big" data-nav="-1">戻る</button></div>`;
}
const robotText = () => {
  const st = S.robot.status;
  if (!st) return '動いています';
  if (st.paused) return `止まっています: ${st.paused}`;
  const sv = Object.entries(st.servos || {}).map(([k, v]) => `${k.split(':').pop()}番 ${Math.round(v)}°`).join('、');
  return `動いています ${sv}`;
};
const VTS_TEXT = { connecting: 'VTube Studio につないでいます…', waiting_allow: 'VTube Studio の画面に出ている「許可」を押してください',
  ready: 'つながりました。送っています', error: 'つながりません', off: '止まっています' };
const vtsText = () => {
  const c = (S.robot.status && S.robot.status.connections || {}).vts;
  if (!c) return VTS_TEXT.connecting;
  return VTS_TEXT[c.status] + (c.status === 'error' && c.error ? `: ${c.error}` : '');
};
const vrcText = () => {
  const st = S.robot.status;
  if (!st) return '送っています';
  if (st.paused) return `止まっています: ${st.paused}`;
  return '送っています';
};
bind[4] = m => {
  m.querySelectorAll('[data-copy]').forEach(b => b.onclick = async () => {
    const inp = m.querySelector('#' + b.dataset.copy);
    try { await navigator.clipboard.writeText(inp.value); b.textContent = 'コピーしました'; }
    catch { inp.select(); }
  });
  const r = m.querySelector('#robot');
  if (r) r.onclick = () => link.send({ cmd: S.robot.running ? 'robot_stop' : 'robot_start' });
  const v = m.querySelector('#vrc');
  if (v) v.onclick = () => link.send({ cmd: S.vrc.running ? 'vrchat_stop' : 'vrchat_start' });
  const t = m.querySelector('#vts');
  if (t) t.onclick = () => link.send({ cmd: S.vts.running ? 'vts_stop' : 'vts_start' });
  m.querySelectorAll('a.pcard').forEach(a => a.onclick = async e => {     // 開く前に最新の設定を保存
    e.preventDefault(); await saveConfigs(); setTimeout(() => window.open(a.href, '_blank'), 150);
  });
  bindNav(m);
};

// ================= Python からの知らせ =================
link.on('mode', mode => {
  $('offline').classList.toggle('hidden', mode === 'live');
  if (mode === 'live') link.send({ cmd: 'launcher' });
});
setTimeout(() => $('offline').classList.toggle('hidden', live()), 3500);
link.on('launcher', m => {
  const first = !S.info;
  S.info = m;
  $('ver').textContent = 'v' + m.version;
  if (first) {
    const last = m.device?.id ? m.device : m.last;
    if (last?.id) Object.assign(S.sel, { device: last.id, port: last.port || '', model: last.model || S.sel.model, emg: (last.emg || []).join(',') });
    if (m.device?.id) onConnected({ ok: true, device: m.device });
  }
  if (S.sel.port === '' && S.sel.device === 'arduino') S.sel.port = (m.ports.find(p => p.arduino) || {}).port || '';
  if (S.step === 0) render();
});
function onConnected(m) {
  S.connecting = false;
  S.connected = m.ok ? m.device : null;
  S.connectErr = m.ok ? '' : m.error || 'つなげませんでした';
  S.calib = null; S.boxing = null; S.play = null; S.emgTest = { phase: null, results: {} };
  S.robot = { running: false, error: '', status: null }; S.vrc = { running: false, error: '' };
  if (m.ok && m.device?.id !== 'keyboard') S.warmUntil = performance.now() + 6000;   // 最初の数秒は、ふだんの値を覚えている
  if (m.ok) {                                   // この機材で前に決めた割り当てがあれば読み込む
    link.send({ cmd: 'load_config', name: `boxing_${slug()}` });
    link.send({ cmd: 'load_config', name: `playground_${slug()}` });
  }
  render();
}
link.on('connected', onConnected);
link.on('config', m => {
  const L = m.config?.launcher;
  if (!L) return;
  if (L.boxing) S.boxing = L.boxing;
  if (L.play) S.play = L.play;
  if (S.step === 3) render();
});
link.on('saved', m => { S.saved[m.name] = m.url; if (S.step === 4) render(); });
link.on('hello', () => { if (S.step !== 3 || S.tab === 'custom') render(); });
link.on('cues', () => { if (S.step === 3 || S.step === 1) render(); });
link.on('robot', m => { S.robot.running = m.running; S.robot.error = m.error; S.robot.status = null; if (S.step === 4) render(); });
link.on('vts', m => { S.vts.running = m.running; S.vts.error = m.error; S.robot.status = null; if (S.step === 4) render(); });
link.on('vrchat', m => { S.vrc.running = m.running; S.vrc.error = m.error; S.robot.status = null; if (S.step === 4) render(); });
link.on('hardware', m => {
  S.robot.status = m;
  const r = $('robotst'); if (r && S.robot.running) r.textContent = robotText();
  const v = $('vrcst'); if (v && S.vrc.running) v.textContent = vrcText();
  const t = $('vtsst'); if (t && S.vts.running) t.textContent = vtsText();
});
setInterval(() => { if ((S.robot.running || S.vrc.running || S.vts.running) && S.step === 4) link.send({ cmd: 'hardware_status' }); }, 500);
link.on('calibration', m => { S.calib = { done: true, sep: m.result?.separation }; if (S.step === 2) render(); });
link.on('cue_result', m => {
  const c = m.cues?.[m.cue] || {};
  S.cueMsg = m.ok === false ? { ok: false, text: m.error || '覚えられませんでした' }
    : { ok: true, warn: (c.warnings || []).length > 0,
        text: `「${m.cue}」を覚えました。${c.accuracy != null ? `見分けの正しさ ${Math.round(c.accuracy * 100)}%。` : ''}${(c.warnings || []).join(' ')}` };
  if (m.ok !== false) S.cueName = '';
  if (S.step === 3) render();
});
link.on('prompt', m => {
  const ov = $('overlay');
  if (m.step === 'done') { ov.classList.remove('show'); return; }
  ov.classList.add('show');
  $('ov-t').textContent = m.text || ''; $('ov-s').textContent = m.sub || '';
  $('ov-p').style.width = `${Math.round((m.progress || 0) * 100)}%`;
});

// ---- 毎フレーム: メーターと接続表示 ----
const ST = { streaming: ['ok', '受信中'], connecting: ['warn', 'つないでいます…'], no_data: ['bad', 'データが届きません'],
  error: ['bad', 'エラー'], idle: ['', '未接続'], stopped: ['', '止まっています'] };
function frame() {
  const pill = $('pill');
  if (!live()) pill.innerHTML = `<span class="dot bad"></span><span>本体とつながっていません</span>`;
  else {
    const st = link.device?.status || 'idle', [cls, txt] = ST[st] || ['', st];
    const name = S.connected ? deviceLabel(S.connected) : '';
    pill.innerHTML = `<span class="dot ${cls}"></span><span>${esc(name ? `${name}: ${txt}` : txt)}</span>`;
  }
  for (const el of document.querySelectorAll('[data-val]')) {
    const v = link.values[el.dataset.val] ?? 0;
    if (el.dataset.center) { el.style.left = `${50 - Math.max(0, v) * 50}%`; el.style.width = `${Math.abs(v) * 50}%`; }
    else el.style.width = `${Math.max(0, Math.min(1, v)) * 100}%`;
  }
  for (const el of document.querySelectorAll('[data-fist]')) {
    const on = FIST[el.dataset.fist], jp = el.dataset.fist === 'fist_left' ? '左' : '右';
    el.textContent = on ? `${jp} 握った!` : `${jp} —`; el.style.color = on ? 'var(--ok)' : 'var(--muted)';
  }
  for (const el of document.querySelectorAll('[data-num]')) el.textContent = (+(link.values[el.dataset.num] ?? 0)).toFixed(2);
  for (const el of document.querySelectorAll('[data-thr]')) {
    const t = THR[el.dataset.thr];
    el.style.display = t == null ? 'none' : ''; if (t != null) el.style.left = `${Math.min(99, t * 100)}%`;
  }
  const warm = $('warm');
  if (warm) {
    const left = Math.ceil((S.warmUntil - performance.now()) / 1000);
    if (left <= 0) { warm.className = 'msg ok'; warm.textContent = 'ふだんの値を覚えました。握ってみてください。'; S.warmUntil = 0; }
    else warm.textContent = `腕の力を抜いて、そのままにしてください。ふだんの値を覚えています…あと ${left} 秒`;
  }
  const chans = link.device?.channels || [];
  for (const c of chans) {
    const e = document.querySelector(`[data-elec="${c.name}"]`);
    if (e) e.setAttribute('fill', { good: '#6be0a8', noisy: '#ffcc4d', off: '#ff6b6b' }[c.quality] || '#3a4452');
  }
  const q = (id, kind) => {
    const box = $(id);
    if (!box) return;
    const cs = chans.filter(c => c.kind === kind);
    box.innerHTML = cs.map(c => `<div class="qrow"><span class="dot ${Q_CLS[qualityOf(c)] || ''}"></span>${esc(ELEC_JP[c.name] || c.name)}
      <span class="note">${Q_TEXT[qualityOf(c)] || ''}</span></div>`).join('') || '<span class="note">信号を待っています…</span>';
  };
  q('eegq', 'eeg'); q('emgq', 'emg');
  const adv = $('eegadv');
  if (adv) {
    const tips = chans.filter(c => c.kind === 'eeg').map(adviceFor).filter(Boolean);
    adv.innerHTML = tips.length ? tips.map(t => `<div class="qrow" style="align-items:start">⚠ <span>${esc(t)}</span></div>`).join('')
      : chans.length ? '<div class="msg ok" style="margin:0">全部の電極が良好です。</div>' : '<span class="note">信号を待っています…</span>';
  }
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
render();
Object.assign(window, { link, S, buildBoxing, buildPlay });
