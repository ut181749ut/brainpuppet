// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// ブラウザだけで動くシミュレーター。Python 側と同じ形のメッセージを出すので、
// ゲーム側は本物とシミュレーターを区別せずに作れます(本物の脳波ではありません)。
const PULSE = { blink: 0, clench: 0.6, eyes_closed: 2.6, tilt_left: 1.0, tilt_right: 1.0,
                fist_left: 0.45, fist_right: 0.45, focus_up: 1.0, relax_up: 1.0 };

export class Simulator {
  constructor(send) {
    this.send = send;
    this.t = 0;
    this.v = { focus: 0.45, relax: 0.5, clench: 0, tilt: 0, fist_left: 0, fist_right: 0, eyes_closed: 0, blink: 0 };
    this.held = {};       // name → 終了時刻 (Infinity = 押しっぱなし)
    this.active = {};     // 検出中の合図
    this.eyesSince = null;
    this.calibrated = false;
    this.custom = {};
  }
  start() {
    this.send({ type: 'hello', source: { kind: 'browser', name: 'ブラウザ内シミュレーター', fs: 0, eeg: [], emg: [], accel: true, status: 'streaming' },
                calibrated: false, cues: {} });
    let last = performance.now();
    this.timer = setInterval(() => { const now = performance.now(); this.tick((now - last) / 1000); last = now; }, 1000 / 30);
  }
  stop() { clearInterval(this.timer); }
  on(name) { const e = this.held[name]; return e !== undefined && this.t < e; }
  ev(name, data = {}) { this.send({ type: 'event', name, t: +this.t.toFixed(3), source: 'simulator', ...data }); }

  handle(msg) {
    if (msg.cmd === 'inject') {
      const { what, on } = msg;
      if (what === 'blink') { this.ev('blink'); this.v.blink = 1; return; }
      if (what.startsWith('custom:') && (on === undefined || on)) { this.ev(what); return; }
      const MIN = { clench: 0.45, fist_left: 0.35, fist_right: 0.35, tilt_left: 0.5, tilt_right: 0.5 };
      if (on === undefined) this.held[what] = this.t + (PULSE[what] ?? 0.8);
      else if (on) {
        // 前の拳がまだ「握っている」扱いのうちに押し直したら、新しいパンチとして知らせる
        if ((what === 'fist_left' || what === 'fist_right') && this.active[what]) this.ev(what);
        this.held[what] = Infinity; (this.pressed ||= {})[what] = this.t;
      }
      else {   // すぐ離しても、最低限の長さは続ける
        const end = Math.max(this.t, ((this.pressed || {})[what] ?? this.t) + (MIN[what] || 0));
        if (end > this.t) this.held[what] = end; else delete this.held[what];
      }
    } else if (msg.cmd === 'emit') {
      this.ev(msg.name, { ...(msg.data || {}), source: 'keyboard' });
    } else if (msg.cmd === 'calibrate') {
      this.fakeCalibration();
    } else if (msg.cmd === 'hello') {
      this.send({ type: 'hello', source: { kind: 'browser', name: 'ブラウザ内シミュレーター', status: 'streaming', eeg: [], emg: [], accel: true },
                  calibrated: this.calibrated, cues: {} });
    }
  }

  async fakeCalibration() {
    const steps = [['relax', '😌 リラックス', 'ブラウザ内シミュレーターなので、実際には測っていません', 3],
                   ['focus', '🧮 集中', '(シミュレーター)', 3]];
    for (const [step, text, sub, secs] of steps) {
      const t0 = performance.now();
      while ((performance.now() - t0) / 1000 < secs) {
        const p = (performance.now() - t0) / 1000 / secs;
        this.send({ type: 'prompt', step, text, sub, progress: p });
        await new Promise(r => setTimeout(r, 50));
      }
    }
    this.calibrated = true;
    this.send({ type: 'prompt', step: 'done', text: '', progress: 1 });
    this.send({ type: 'calibration', result: { simulated: true } });
  }

  edge(name, isOn, onEvent, offEvent) {
    if (isOn && !this.active[name]) { this.active[name] = true; if (onEvent) this.ev(onEvent); }
    else if (!isOn && this.active[name]) { this.active[name] = false; if (offEvent) this.ev(offEvent); }
  }

  tick(dt) {
    this.t += dt;
    const v = this.v, k = Math.min(1, dt / 1.2);
    // 集中・リラックス: ふだんはゆっくり揺れ、キーを押すと上がる
    let ft = 0.42 + 0.12 * Math.sin(this.t * 0.11), rt = 0.5 + 0.12 * Math.sin(this.t * 0.07 + 1);
    if (this.on('focus_up')) { ft = 0.95; rt = 0.2; }
    if (this.on('relax_up')) { rt = 0.95; ft = 0.2; }
    v.focus += (ft - v.focus) * k;
    v.relax += (rt - v.relax) * k;
    const approach = (key, target, tau) => { v[key] += (target - v[key]) * Math.min(1, dt / tau); };
    approach('clench', this.on('clench') ? 1 : 0, 0.08);
    approach('fist_left', this.on('fist_left') ? 1 : 0, 0.06);
    approach('fist_right', this.on('fist_right') ? 1 : 0, 0.06);
    approach('tilt', this.on('tilt_left') ? 1 : this.on('tilt_right') ? -1 : 0, 0.06);
    v.blink *= Math.pow(0.02, dt);
    // 目を閉じる: 2 秒続いたら合図
    if (this.on('eyes_closed')) { this.eyesSince ??= this.t; } else this.eyesSince = null;
    v.eyes_closed = this.eyesSince !== null ? Math.min(1, (this.t - this.eyesSince) / 2) : 0;
    this.edge('clench', v.clench > 0.5, 'clench', 'clench_end');
    this.edge('fist_left', v.fist_left > 0.5, 'fist_left', 'fist_left_end');
    this.edge('fist_right', v.fist_right > 0.5, 'fist_right', 'fist_right_end');
    this.edge('tilt_left', v.tilt > 0.5, 'tilt_left', null);
    this.edge('tilt_right', v.tilt < -0.5, 'tilt_right', null);
    this.edge('tilted', Math.abs(v.tilt) > 0.5, null, 'tilt_center');
    this.edge('eyes', v.eyes_closed >= 1, 'eyes_closed', 'eyes_open');
    for (const [k2, end] of Object.entries(this.held)) if (end !== Infinity && this.t > end) delete this.held[k2];
    this.send({ type: 'state', t: +this.t.toFixed(3), values: { ...v },
                device: { status: 'streaming', channels: [], busy: null }, calibrated: this.calibrated });
  }
}
