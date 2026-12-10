// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// brainpuppet: Python 側とつながる部分。
// つながらないとき(ファイルだけで開いた・Python を起動していない)は、
// ブラウザ内のシミュレーター(sim.js)に自動で切り替わるので、キーボードだけでも動きます。
import { Simulator } from './sim.js';

export class BrainLink {
  constructor({ url = null, standaloneAfter = 2, autoStandalone = true, standalone = false } = {}) {
    this.url = url || (location.protocol.startsWith('http')
      ? `ws://${location.host}/ws` : 'ws://localhost:8765/ws');
    this.values = { focus: 0.5, relax: 0.5 };
    this.raw = { ...this.values };   // 上書きする前の値
    this.overrides = {};             // キーボード・スライダーでの上書き
    this.device = { status: 'connecting', channels: [] };
    this.source = null;            // hello で届くソース情報
    this.cues = {};                // 合図の設定(感度など)
    this.calibrated = false;
    this.mode = 'connecting';      // connecting / live / standalone
    this._handlers = {};           // name → [fn]
    this._fails = 0;
    this.standaloneAfter = standaloneAfter;
    this.autoStandalone = autoStandalone;
    this.sim = null;
    if (standalone) { this.startStandalone(); return; }   // Python を使わない(ブラウザだけ)
    this._connect();
    // つながりもせず、失敗の知らせも来ない環境があるので、時間で見切る
    setTimeout(() => { if (this.mode === 'connecting' && !this.sim && this.autoStandalone) this.startStandalone(); }, 3000);
  }

  // ---- 受け取る ----
  /** 合図や状態を受け取る。name: 合図名 / '*'(全部の合図) / 'state' / 'prompt' / 'hello' / 'mode' */
  on(name, fn) { (this._handlers[name] ||= []).push(fn); return () => this.off(name, fn); }
  off(name, fn) { this._handlers[name] = (this._handlers[name] || []).filter(f => f !== fn); }
  _fire(name, data) { for (const fn of this._handlers[name] || []) { try { fn(data); } catch (e) { console.error(e); } } }

  _dispatch(msg) {
    switch (msg.type) {
      case 'state':
        Object.assign(this.raw, msg.values);
        Object.assign(this.values, msg.values, this.overrides);
        msg.values = this.values;
        if (msg.device) this.device = msg.device;
        this.calibrated = !!msg.calibrated;
        this._fire('state', msg);
        break;
      case 'event':
        this._fire(msg.name, msg);
        this._fire('*', msg);
        break;
      case 'hello':
        this.source = msg.source; this.cues = msg.cues || {}; this.calibrated = msg.calibrated;
        this._fire('hello', msg);
        break;
      case 'cues': this.cues = msg.cues; this._fire('cues', msg); break;
      default: this._fire(msg.type, msg);
    }
  }

  // ---- 送る ----
  send(obj) {
    if (this.mode === 'live' && this.ws?.readyState === 1) this.ws.send(JSON.stringify(obj));
    else if (this.sim) this.sim.handle(obj);
  }
  /** キーボードなどで信号を「注入」(ダミー/シミュレーターのとき)。on: true=押す false=離す undefined=一瞬 */
  inject(what, on) { this.send({ cmd: 'inject', what, on }); }
  /** 合図を直接発生させる(実機のときの「代わりの操作」) */
  emit(name, data = {}) { this.send({ cmd: 'emit', name, data }); }
  /** 値を上書きする(null で戻す)。キーボードやスライダーで「代わりに操作」するとき用 */
  override(name, value) {
    if (value === null || value === undefined) { delete this.overrides[name]; this.values[name] = this.raw[name] ?? this.values[name]; }
    else { this.overrides[name] = value; this.values[name] = value; }
  }
  record(on) { this.send({ cmd: on ? 'record_start' : 'record_stop' }); }
  playback(action, value) { this.send({ cmd: 'playback', action, value }); }
  calibrate(quick = false) { this.send({ cmd: 'calibrate', quick }); }
  set(key, value) { this.send({ cmd: 'set', key, value }); }

  get isDummy() { return this.mode === 'standalone' || this.source?.kind === 'dummy'; }

  // ---- 接続 ----
  _connect() {
    let ws;
    try { ws = new WebSocket(this.url); } catch { return this._failed(); }
    this.ws = ws;
    ws.onerror = () => {};
    ws.onopen = () => {
      this._fails = 0;
      if (this.sim) { this.sim.stop(); this.sim = null; }
      this.mode = 'live';
      this._fire('mode', this.mode);
      ws.send(JSON.stringify({ cmd: 'hello' }));
    };
    ws.onmessage = e => this._dispatch(JSON.parse(e.data));
    ws.onclose = () => { if (this.mode === 'live') { this.mode = 'connecting'; this._fire('mode', this.mode); } this._failed(); };
  }
  _failed() {
    this._fails++;
    if (this.autoStandalone && !this.sim && this._fails >= this.standaloneAfter) this.startStandalone();
    setTimeout(() => this._connect(), this.sim ? 4000 : 1200);
  }
  startStandalone() {
    this.mode = 'standalone';
    this.sim = new Simulator(msg => this._dispatch(msg));
    this.sim.start();
    this._fire('mode', this.mode);
  }
}
