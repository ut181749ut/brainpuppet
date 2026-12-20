// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// デバッグ画面: 接続状態・電極・今の値のゲージ・届いた合図の履歴・感度のスライダー
import { describeRule } from './bindings.js';
import { CLIPS, CLIP_LABELS } from './clips.js';
export const LABELS = {
  focus: '集中度', relax: 'リラックス', clench: '食いしばり', tilt: '頭の傾き(左+)', fist_left: '左の拳',
  fist_right: '右の拳', eyes_closed: '目を閉じる', blink: 'まばたき',
};
const STATUS = { streaming: ['ok', '受信中'], connecting: ['warn', '接続中…'], no_data: ['bad', 'データが来ていません'],
                 error: ['bad', 'エラー'], stopped: ['bad', '停止'], ended: ['warn', '再生が終わりました'] };
const QUALITY = { good: ['ok', 'OK'], poor: ['warn', 'ノイズ多め'], off: ['bad', '外れている'] };
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html !== undefined) e.innerHTML = html; return e; };
const esc = s => String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

export class DebugPanel {
  constructor(link, { title = 'brainpuppet', collapsed = false, labels = {}, parent = document.body } = {}) {
    this.link = link;
    this.labels = { ...LABELS, ...labels };
    this.root = el('div', 'bp-debug' + (collapsed ? ' collapsed' : ''));
    this.root.innerHTML = `<header><b>🧠 ${esc(title)}</b><span class="muted">デバッグ ▾</span></header><div class="bp-body"></div>`;
    this.root.querySelector('header').onclick = () => this.root.classList.toggle('collapsed');
    this.body = this.root.querySelector('.bp-body');
    parent.appendChild(this.root);
    this.sections = {};
    this.gauges = {};
    this._section('device', '接続');
    this._section('calib', 'キャリブレーション(個人に合わせる)');
    this._section('values', '今の値');
    this._section('events', '届いた合図');
    this._section('sens', '感度');
    this._section('extra', '');
    this.sections.sens.parentElement.style.display = 'none';
    this.sections.extra.parentElement.style.display = 'none';

    // 接続
    this.status = el('div', 'bp-status', '<span class="dot"></span><span>接続中…</span>');
    this.chips = el('div', 'chips');
    this.sections.device.append(this.status, this.chips);
    // キャリブレーション
    const cb = el('div');
    cb.innerHTML = `<div class="muted" id="cal-state">まだです(しばらくは直近 60 秒と比べた値になります)</div>
      <div class="row"><button class="primary" data-a="full">キャリブレーション(約30〜45秒)</button><button data-a="quick">短く(約15〜30秒)</button></div>`;
    cb.querySelector('[data-a=full]').onclick = () => link.calibrate(false);
    cb.querySelector('[data-a=quick]').onclick = () => link.calibrate(true);
    this.calState = cb.querySelector('#cal-state');
    this.sections.calib.append(cb);
    // 合図の履歴
    this.log = el('div', 'log', '<div class="muted">まだありません</div>');
    this.sections.events.append(this.log);
    this.prompt = el('div', 'bp-prompt', '<div><div class="t"></div><div class="s"></div><div class="p"><div></div></div></div>');
    document.body.appendChild(this.prompt);

    link.on('state', m => this._state(m));
    link.on('*', ev => this.logEvent(ev));
    link.on('prompt', m => this._prompt(m));
    link.on('hello', m => { this._hello(m); });
    link.on('cues', () => this._sens());
    link.on('calibration', m => this._calibration(m.result));
    link.on('mode', () => this._mode());
    link.on('hardware', m => this._hardware(m));
    this._mode();
  }

  _section(key, title) {
    const wrap = el('div');
    if (title) wrap.appendChild(el('h3', null, esc(title)));
    const box = el('div');
    wrap.appendChild(box);
    this.body.appendChild(wrap);
    this.sections[key] = box;
    return box;
  }
  /** 結び付けを表示する(ルールが動くと光る) */
  attachBindings(bindings) {
    const box = this.addSection('結び付け(ルールが動くと光ります)');
    const list = el('div', 'log');
    const err = el('div', 'muted');
    const warn = el('div');
    box.append(warn, list, err);
    for (const w of bindings.warnings || []) { const d = el('div', 'warn'); d.textContent = '⚠ ' + w.message; warn.appendChild(d); }
    const rows = new Map();
    const render = () => {
      list.innerHTML = ''; rows.clear();
      for (const r of bindings.rules) {
        const row = el('div', null, `<span class="src">${r.src === 'json' ? '📄' : 'JS'}</span> ${esc(r.label)}`);
        row.style.whiteSpace = 'normal';
        list.appendChild(row); rows.set(r, row);
      }
      if (!bindings.rules.length) list.innerHTML = '<div class="muted">ルールがありません</div>';
    };
    render();
    setTimeout(render, 50);
    bindings.onFire(info => {
      if (info.type === 'load') { render(); return; }
      if (info.type === 'reload') { err.textContent = `設定ファイルを読み込み直しました(${new Date().toLocaleTimeString('ja-JP')})`; render(); return; }
      if (info.type === 'error') { err.textContent = '⚠ ' + info.message; return; }
      if (info.type === 'warning') {
        warn.innerHTML = '';
        for (const w of info.warnings) { const d = el('div', 'warn'); d.textContent = '⚠ ' + w.message; warn.appendChild(d); }
        return;
      }
      const row = rows.get(info.rule);
      if (!row) return;
      row.classList.remove('flash'); void row.offsetWidth; row.classList.add('flash');
      if (info.type === 'fire' && info.ctx?.phase !== 'start' && !info.ctx?.each) this.logEvent({ name: info.ok ? info.rule.label.split(' → ')[1] || info.rule.label : '(条件を満たさず)', source: 'binding' });
    });
    return box;
  }
  /** 3D モデルの情報と、アニメーションを試すボタン */
  attachAvatar(avatar, { title = 'アニメーション(押して試す)' } = {}) {
    const box = this._animBox = this.addSection(title);
    this._animAvatar = avatar;
    this.refreshClips();
    return box;
  }
  /** モーションを読み込んだあとに、ボタンを作り直す */
  refreshClips() {
    const box = this._animBox, avatar = this._animAvatar;
    if (!box) return;
    box.innerHTML = '';
    box.appendChild(el('div', 'muted', esc(avatar.describe())));
    const row = el('div', 'row');
    for (const name of Object.keys(CLIPS)) {
      const b = el('button', null, esc(CLIP_LABELS[name] || name));
      b.title = name;
      b.onclick = () => CLIPS[name].loop && ['guard', 'hand_close', 'hand_open'].includes(name)
        ? (avatar.isPlaying(name) ? avatar.stop(name) : avatar.play(name, { hold: true })) : avatar.play(name);
      if (CLIPS[name].source) b.style.borderColor = 'var(--relax)';
      row.appendChild(b);
    }
    box.appendChild(row);
    box.appendChild(el('div', 'muted', 'Mixamo の .fbx やアニメーション入りの .glb を画面にドラッグすると、ここに増えます(緑の枠)'));
  }
  /** ほかの部品(キーボード・録画など)が自分の欄を足すときに使う */
  addSection(title) { return this._section('s' + Object.keys(this.sections).length, title); }

  _mode() {
    const m = this.link.mode;
    if (m === 'standalone') this._setStatus('warn', 'ブラウザ内シミュレーター(Python なし)');
    else if (m === 'connecting') this._setStatus('warn', 'Python に接続中…');
  }
  _setStatus(cls, text) {
    this.status.innerHTML = `<span class="dot ${cls}"></span><span>${esc(text)}</span>`;
  }
  _dummyButtons() {
    if (this._dummyBox || !this.link.isDummy) return;
    this._dummyBox = this.addSection('ダミーで合図を起こす(押している間つづく)');
    const B = [['blink', 'まばたき', false], ['clench', '食いしばり', true], ['eyes_closed', '目を閉じる', true],
               ['tilt_left', '左に傾ける', true], ['tilt_right', '右に傾ける', true], ['fist_left', '左の拳', true],
               ['fist_right', '右の拳', true], ['focus_up', '集中する', true], ['relax_up', 'リラックス', true]];
    const row = el('div', 'row');
    for (const [what, label, hold] of B) {
      const b = el('button', null, esc(label));
      if (hold) {
        b.onpointerdown = () => this.link.inject(what, true);
        b.onpointerup = b.onpointerleave = () => this.link.inject(what, false);
      } else b.onclick = () => this.link.inject(what);
      row.appendChild(b);
    }
    this._dummyBox.appendChild(row);
  }
  _recording() {
    if (this._recBox || this.link.mode !== 'live') return;
    const box = this._recBox = this.addSection('録画と再生');
    box.innerHTML = `<div class="row"><button data-a="rec">● 録画を始める</button><span class="muted" data-a="st"></span></div>
      <div data-a="pb" style="display:none"><div class="muted" data-a="pbt"></div>
      <input type="range" min="0" max="1" step="0.001" value="0" data-a="seek">
      <div class="row"><button data-a="pause">一時停止</button><button data-a="restart">最初から</button>
      <select data-a="speed" style="background:#222934;color:var(--text);border:1px solid var(--line);border-radius:6px"><option>0.5</option><option selected>1</option><option>2</option><option>4</option></select><span class="muted">倍速</span></div></div>`;
    const q = k => box.querySelector(`[data-a=${k}]`);
    let rec = false;
    q('rec').onclick = () => this.link.record(!rec);
    this.link.on('recording', m => {
      rec = m.active;
      q('rec').textContent = rec ? '■ 録画を止める' : '● 録画を始める';
      q('st').textContent = rec ? `録画中 ${m.seconds ?? 0} 秒` : m.saved ? `保存しました: ${m.saved}` : '';
    });
    let paused = false;
    q('pause').onclick = () => this.link.playback(paused ? 'resume' : 'pause');
    q('restart').onclick = () => this.link.playback('restart');
    q('speed').onchange = e => this.link.playback('speed', +e.target.value);
    q('seek').onchange = e => this.link.playback('seek', +e.target.value);
    this.link.on('state', m => {
      const pb = m.device?.playback;
      q('pb').style.display = pb ? '' : 'none';
      if (!pb) return;
      paused = pb.paused;
      q('pause').textContent = paused ? '再開' : '一時停止';
      q('pbt').textContent = `${pb.name} ${pb.position} / ${pb.length} 秒${pb.status === 'ended' ? '(終わり)' : ''}`;
      if (document.activeElement !== q('seek')) q('seek').value = pb.position / (pb.length || 1);
    });
  }
  _custom() {
    if (this._cueBox) return;
    const box = this._cueBox = this.addSection('自作の合図');
    box.innerHTML = `<div class="muted">名前を付けて、その動きを 5〜10 回録ると覚えます。録ったあとは、その名前で結び付けに使えます。</div>
      <div class="row"><input data-a="name" placeholder="名前(例: uppercut)" style="flex:1;min-width:0;background:#12161c;color:var(--text);border:1px solid var(--line);border-radius:6px;padding:4px 6px">
      <select data-a="reps" style="background:#222934;color:var(--text);border:1px solid var(--line);border-radius:6px">${[5, 6, 7, 8, 9, 10].map(n => `<option ${n === 8 ? 'selected' : ''}>${n}</option>`).join('')}</select><span class="muted">回</span>
      <button class="primary" data-a="add">録る</button></div>
      <div data-a="msg" class="muted" style="margin-top:6px"></div><div data-a="list"></div>`;
    const q = k => box.querySelector(`[data-a=${k}]`);
    q('add').onclick = () => {
      const name = q('name').value.trim();
      if (!name) { q('msg').textContent = '名前を入れてください'; return; }
      q('msg').textContent = '録っています…画面の指示に合わせて動いてください';
      this.link.send({ cmd: 'cue_add', name, reps: +q('reps').value });
    };
    const render = () => {
      const list = Object.entries(this.link.cues || {}).filter(([, c]) => c.custom);
      q('list').innerHTML = list.length ? '' : '<div class="muted" style="margin-top:6px">まだありません</div>';
      list.forEach(([name, c], i) => {
        const row = el('div', null, `<div class="row" style="align-items:center;justify-content:space-between">
          <span><kbd>${i + 1}</kbd> <b>${esc(c.label || name)}</b> <span class="muted">正解率 ${c.accuracy == null ? '-' : Math.round(c.accuracy * 100) + '%'}・${c.reps ?? '?'} 回</span></span>
          <button data-del>消す</button></div>` + (c.warnings || []).map(w => `<div style="color:var(--warn);font-size:12px">⚠ ${esc(w)}</div>`).join(''));
        row.querySelector('[data-del]').onclick = () => { if (confirm(`「${name}」を消しますか?`)) this.link.send({ cmd: 'cue_delete', name }); };
        q('list').appendChild(row);
      });
    };
    this.link.on('cues', render);
    this.link.on('hello', render);
    this.link.on('cue_result', r => {
      if (!r.ok) { q('msg').textContent = '⚠ ' + r.error; return; }
      const c = r.cues[r.cue];
      q('msg').textContent = `「${r.cue}」を覚えました(正解率 ${Math.round(c.accuracy * 100)}%)。` + (c.warnings.length ? '注意があります↓' : '');
      q('name').value = '';
    });
    render();
  }
  _hardware(m) {
    if (!this._hwBox) {
      this._hwBox = this.addSection('ハード(ロボット・Arduino など)');
      this._hwBox.innerHTML = '<div class="muted" data-a="out"></div><div class="log" data-a="log" style="max-height:120px"></div>';
    }
    this._hwBox.querySelector('[data-a=out]').textContent = `出力: ${m.outputs.join(', ') || 'なし'}${m.dry_run ? '(試し: 送らずに表示だけ)' : ''}`;
    this._hwBox.querySelector('[data-a=log]').innerHTML = (m.log.length ? m.log.slice().reverse() : ['まだ送っていません']).map(x => `<div>${esc(x)}</div>`).join('');
  }
  _hello(m) {
    if (this.link.mode === 'live') this._custom();
    this._recording();
    this._dummyButtons();
    const s = m.source || {};
    this.sourceName = s.kind === 'dummy' ? '内蔵ダミー(本物の脳波ではありません)' : s.name;
    this._sens();
    if (m.calibrated) this.calState.textContent = '済み';
  }
  _state(m) {
    const d = m.device || {};
    if (this.link.mode === 'live') {
      const [cls, txt] = STATUS[d.status] || ['warn', d.status];
      this._setStatus(cls, `${this.sourceName || 'デバイス'}: ${txt}${d.error ? ' — ' + d.error : ''}${d.busy ? '(キャリブレーション中)' : ''}`);
    }
    const ch = d.channels || [];
    const sig = ch.map(c => c.name + c.quality).join();
    if (sig !== this._chipSig) {
      this._chipSig = sig;
      this.chips.innerHTML = ch.map(c => {
        const [cls, t] = QUALITY[c.quality] || ['warn', c.quality];
        return `<span class="chip" title="${t} / ゆれ ${c.std}µV / 電源ノイズ ${Math.round(c.line * 100)}%"><span class="dot ${cls}"></span>${esc(c.name)}</span>`;
      }).join('') + (ch.some(c => c.quality !== 'good')
        ? '<div class="muted" style="width:100%">黄・赤の電極を押さえ直す、髪をよける、肌をふくと良くなります</div>' : '');
    }
    for (const [k, v] of Object.entries(m.values || {})) this._gauge(k, v);
  }
  _gauge(k, v) {
    if (!this.gauges[k]) {
      const center = k === 'tilt';
      const g = el('div', 'gauge' + (center ? ' center' : ''), `<span>${esc(this.labels[k] || k)}</span><div class="track"><div class="fill"></div></div><span class="v"></span>`);
      const color = { focus: 'var(--focus)', relax: 'var(--relax)' }[k];
      if (color) g.querySelector('.fill').style.background = color;
      this.sections.values.appendChild(g);
      this.gauges[k] = { fill: g.querySelector('.fill'), v: g.querySelector('.v'), center };
    }
    const g = this.gauges[k];
    const x = Math.max(-1, Math.min(1, +v || 0));
    if (g.center) {
      g.fill.style.left = (x >= 0 ? 50 : 50 + x * 50) + '%';
      g.fill.style.width = Math.abs(x) * 50 + '%';
    } else g.fill.style.width = Math.max(0, x) * 100 + '%';
    g.v.textContent = (+v || 0).toFixed(2);
  }
  logEvent(ev) {
    if (!this._logged) { this.log.innerHTML = ''; this._logged = true; }
    const d = new Date();
    const time = d.toLocaleTimeString('ja-JP', { hour12: false }) + '.' + String(d.getMilliseconds()).padStart(3, '0').slice(0, 1);
    const src = { keyboard: '⌨', detector: '🧠', simulator: '🖥', system: '⚙', custom: '★', binding: '🔗' }[ev.source] || ev.source || '';
    const row = el('div', 'flash', `${time} <b>${esc(ev.name)}</b> <span class="src">${src}</span>`);
    this.log.prepend(row);
    while (this.log.children.length > 60) this.log.lastChild.remove();
  }
  _prompt(m) {
    const show = m.step !== 'done' && m.text;
    this.prompt.classList.toggle('show', !!show);
    if (!show) return;
    this.prompt.querySelector('.t').textContent = m.text;
    this.prompt.querySelector('.s').textContent = m.sub || '';
    this.prompt.querySelector('.p div').style.width = (m.progress * 100) + '%';
  }
  _calibration(r) {
    if (!r || !Object.keys(r).length) { this.calState.textContent = 'データが足りず失敗しました。もう一度試してください'; return; }
    if (r.simulated) { this.calState.textContent = '済み(シミュレーターなので形だけ)'; return; }
    const sep = r.separation;
    const note = sep === undefined ? '' : sep > 0.5 ? '(集中したときの変化がはっきり出ています)'
      : '(集中したときの変化が小さめです。集中度は動きにくいかもしれません)';
    this.calState.textContent = '済み' + note;
  }
  _sens() {
    const cues = this.link.cues || {};
    const box = this.sections.sens;
    box.innerHTML = '';
    const entries = Object.entries(cues).filter(([, c]) => c.sensitivity !== undefined);
    box.parentElement.style.display = entries.length ? '' : 'none';
    for (const [name, c] of entries) {
      const row = el('div', 'sens', `<span title="${esc(c.help || '')}">${esc(c.label || name)}${c.available === false ? ' <span class=muted>(なし)</span>' : ''}</span>
        <input type="range" min="0" max="1" step="0.05" value="${c.sensitivity}"><span class="v muted">${(+c.sensitivity).toFixed(2)}</span>`);
      const input = row.querySelector('input');
      input.disabled = c.available === false;
      input.oninput = () => { row.querySelector('.v').textContent = (+input.value).toFixed(2); };
      input.onchange = () => this.link.set(`${name}.sensitivity`, +input.value);
      box.appendChild(row);
    }
  }
}
