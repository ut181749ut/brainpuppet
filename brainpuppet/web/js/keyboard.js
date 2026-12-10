// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// キーボード(とスライダー)で代わりに操作する。
//
// 2 つのやり方があります:
//   inject … ダミーの信号に「まばたき」などを混ぜる。本物と同じ検出の仕組みを通るので、検出の確認になる
//   emit   … 合図を直接送る。実機をつけているときの「代わりの操作」
// mode: 'auto' なら、ダミー/シミュレーターのときは inject、実機のときは emit を使います。

export const DEFAULT_KEYS = {
  KeyF: { cue: 'fist_left', label: '左の拳', hold: true },
  KeyJ: { cue: 'fist_right', label: '右の拳', hold: true },
  Space: { cue: 'clench', label: '食いしばり', hold: true },
  ArrowLeft: { cue: 'tilt_left', label: '頭を左に傾ける', hold: true },
  ArrowRight: { cue: 'tilt_right', label: '頭を右に傾ける', hold: true },
  KeyB: { cue: 'blink', label: 'まばたき' },
  KeyE: { cue: 'eyes_closed', label: '目を閉じる', hold: true },
  KeyQ: { value: 'focus', label: '集中する(押している間)', hold: true },
  KeyW: { value: 'relax', label: 'リラックス(押している間)', hold: true },
};
const KEY_LABEL = { Space: 'Space', ArrowLeft: '←', ArrowRight: '→' };
const END = { clench: 'clench_end', fist_left: 'fist_left_end', fist_right: 'fist_right_end', eyes_closed: 'eyes_open',
              tilt_left: 'tilt_center', tilt_right: 'tilt_center' };
const INJECT_VALUE = { focus: 'focus_up', relax: 'relax_up' };

export class Keyboard {
  constructor(link, { keys = DEFAULT_KEYS, mode = 'auto', target = window } = {}) {
    this.link = link; this.keys = keys; this.mode = mode;
    this.down = new Set();
    this.ramps = {};            // emit のとき: 値をゆっくり上げ下げする
    this._eyesTimer = null;
    target.addEventListener('keydown', e => this._key(e, true));
    target.addEventListener('keyup', e => this._key(e, false));
    target.addEventListener('blur', () => { for (const code of [...this.down]) this._release(code); });
    this._timer = setInterval(() => this._tickRamps(1 / 30), 1000 / 30);
  }
  get effectiveMode() { return this.mode === 'auto' ? (this.link.isDummy ? 'inject' : 'emit') : this.mode; }

  /** 1〜9 キー → 自作の合図(デバッグ画面の順番) */
  _customKey(code) {
    const m = /^Digit([1-9])$/.exec(code);
    if (!m) return null;
    const names = Object.entries(this.link.cues || {}).filter(([, c]) => c.custom).map(([n]) => n);
    const name = names[+m[1] - 1];
    return name ? { custom: name, hold: true } : null;
  }
  _key(e, isDown) {
    const k = this.keys[e.code] || this._customKey(e.code);
    if (!k || e.target?.closest?.('input, textarea, select')) return;
    e.preventDefault();
    if (isDown) {
      if (e.repeat) return;
      if (this.down.has(e.code)) this._release(e.code);   // 離したことが届かなかったキーは、いったん離したことにする
      this.down.add(e.code);
      this.press(k, true);
    } else this._release(e.code);
  }
  _release(code) { if (!this.down.delete(code)) return; const k = this.keys[code] || this._customKey(code); if (k) this.press(k, false); }

  /** ボタンなどからも呼べる。k: { cue } か { value } */
  press(k, isDown) {
    const mode = this.effectiveMode;
    if (k.custom) {                    // ダミーは信号のくせを出す / 実機では合図を直接送る
      if (mode === 'inject') return this.link.inject('custom:' + k.custom, isDown);
      if (isDown) this.link.emit(k.custom);
      return;
    }
    if (k.value) {
      if (mode === 'inject') return this.link.inject(INJECT_VALUE[k.value], isDown);
      this.ramps[k.value] = { up: isDown };
      return;
    }
    if (mode === 'inject') {
      if (!k.hold) { if (isDown) this.link.inject(k.cue); return; }
      return this.link.inject(k.cue, isDown);
    }
    // emit: 合図を直接送る
    if (!k.hold) { if (isDown) this.link.emit(k.cue); return; }
    if (k.cue === 'eyes_closed') {           // 目は「2 秒閉じたら」の合図なので、2 秒押したら送る
      clearTimeout(this._eyesTimer);
      if (isDown) this._eyesTimer = setTimeout(() => { this._eyes = true; this.link.emit('eyes_closed'); }, 2000);
      else if (this._eyes) { this._eyes = false; this.link.emit('eyes_open'); }
      return;
    }
    this.link.emit(isDown ? k.cue : END[k.cue]);
    const v = { clench: 'clench', fist_left: 'fist_left', fist_right: 'fist_right' }[k.cue];
    if (v) this.link.override(v, isDown ? 1 : null);
    if (k.cue.startsWith('tilt_')) this.link.override('tilt', isDown ? (k.cue === 'tilt_left' ? 1 : -1) : null);
  }

  _tickRamps(dt) {
    for (const [name, r] of Object.entries(this.ramps)) {
      const cur = this.link.overrides[name] ?? this.link.values[name] ?? 0.5;
      if (r.up) this.link.override(name, Math.min(1, cur + dt / 1.2));
      else {
        const base = this.link.raw?.[name] ?? 0.5;
        const next = cur + (base - cur) * Math.min(1, dt * 1.5);
        if (Math.abs(next - base) < 0.02) { this.link.override(name, null); delete this.ramps[name]; }
        else this.link.override(name, next);
      }
    }
  }

  /** デバッグ画面にキーの一覧と切り替えを出す */
  attach(panel) {
    const box = panel.addSection('キーボードで代わりに操作');
    const rows = Object.entries(this.keys).map(([code, k]) =>
      `<kbd>${KEY_LABEL[code] || code.replace(/^Key/, '')}</kbd><span>${k.label}</span>`).join('');
    box.innerHTML = `<div class="keys">${rows}<kbd>1〜9</kbd><span>自作の合図(「自作の合図」の番号)</span></div>
      <div class="row" style="align-items:center"><span class="muted">やり方</span>
      <select data-k="mode" style="background:#222934;color:var(--text);border:1px solid var(--line);border-radius:6px;padding:3px">
        <option value="auto">自動</option><option value="inject">信号に混ぜる(検出の確認)</option><option value="emit">合図を直接送る</option></select></div>
      <div class="muted" data-k="note"></div>
      <h3 style="margin-top:10px">スライダーで値を上書き</h3>`;
    const sel = box.querySelector('[data-k=mode]');
    const note = box.querySelector('[data-k=note]');
    sel.value = this.mode;
    const upd = () => { note.textContent = this.effectiveMode === 'inject' ? '今は「信号に混ぜる」: ダミーの信号に動きを足し、検出の仕組みを通します'
      : '今は「合図を直接送る」: 実機の検出とは関係なく合図を送ります'; };
    sel.onchange = () => { this.mode = sel.value; upd(); };
    this.link.on('hello', upd); this.link.on('mode', upd); upd();
    for (const name of ['focus', 'relax']) {
      const row = document.createElement('div');
      row.className = 'sens';
      row.innerHTML = `<label><input type="checkbox"> ${name === 'focus' ? '集中度' : 'リラックス'}</label><input type="range" min="0" max="1" step="0.01" value="0.5" disabled><span class="v muted">—</span>`;
      const [cb, rg] = row.querySelectorAll('input');
      const set = () => { this.link.override(name, cb.checked ? +rg.value : null); row.querySelector('.v').textContent = cb.checked ? (+rg.value).toFixed(2) : '—'; };
      cb.onchange = () => { rg.disabled = !cb.checked; set(); };
      rg.oninput = set;
      box.appendChild(row);
    }
    return box;
  }
}
