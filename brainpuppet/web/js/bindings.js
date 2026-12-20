// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// 合図と反応の結び付け。JSON の設定ファイルでも、JS のコードでも書けます。
//
// ── きっかけ(when / while / map)──────────────────────────────
//   {"when": {"cue": "fist_left"}}                        合図が来た
//   {"when": {"cue": "clench", "count": 2, "within": 1}}  合図を N 回(1 秒以内に 2 回)
//   {"when": {"cue": "jump", "min_confidence": 0.7}}     外から届く合図で、正確性 0.7 未満は無視
//   {"when": {"value": "focus", "above": 0.8, "for": 1}}  値がしきい値を超えた(1 秒続いたら)。"below" も可
//                                                          ("hysteresis": 0.03 だけ戻るまで次は反応しない)
//   {"when": ..., "if": {"value": "focus", "above": 0.8}} 条件付き(満たさないときは "else" を実行)
//   {"while": {"cue": "clench"}}                          合図が続いている間(毎フレーム。"start"/"end" も書ける)
//   {"while": {"value": "focus", "above": 0.7}}           条件を満たしている間
//   {"map": {"value": "focus", "to": "head.nod", "in": [0, 1], "out": [0, 0.3]}}  値に合わせて動かす
// ── 反応(do / else / start / end)───────────────────────────
//   {"play": "punch_left"}  {"switch": "walk"}  {"hold": "guard"}  {"release": "guard"}   アニメーション
//   {"bone": "head.tilt", "value": 0.3} / {"bone": "head.tilt", "from": "tilt", "out": [-0.4, 0.4]}  ボーン
//   {"expression": "joy", "weight": 1, "duration": 1}     表情
//   {"effect": "glow" | "flash" | "burst" | "shake" | "text" | "tint", ...}  色やエフェクト
//   {"call": "関数名", "args": {...}}                    自分の関数を呼ぶ(bindings.action で登録)
//   {"set": "変数", "value": 1} / {"add": "変数", "value": 0.3, "per_second": true, "max": 1}
//   {"emit": "合図名"}  {"wait": 0.2, "then": [...]}  {"if": 条件, "then": [...], "else": [...]}
// ── 条件の書き方 ──────────────────────────────────────────────
//   {"value": "focus", "above": 0.8} / "below" / "between": [a, b]
//   {"cue": "clench"}(続いている間)  {"all": [...]} {"any": [...]} {"not": {...}}  配列は all
// 値の名前: 脳の値(focus, relax, clench, tilt, fist_left …)と、自分で作った変数(vars)。

const ENDS = { clench: 'clench_end', fist_left: 'fist_left_end', fist_right: 'fist_right_end',
               eyes_closed: 'eyes_open', tilt_left: 'tilt_center', tilt_right: 'tilt_center' };
const END_OF = Object.fromEntries(Object.entries(ENDS).map(([a, b]) => [b, a]));
const AVATAR_PARTS = new Set(['head', 'spine', 'hips', 'grip']);
const now = () => performance.now() / 1000;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const remap = (v, [a, b] = [0, 1], [c, d] = [0, 1]) => c + (d - c) * clamp((v - a) / ((b - a) || 1), 0, 1);

export class Bindings {
  constructor({ link, avatar = null, avatars = null, effects = null, vars = {} } = {}) {
    this.link = link;
    this.avatars = avatars || (avatar ? { player: avatar } : {});
    this.effects = effects;
    this.vars = { ...vars };
    this.actions = {};
    this.rules = [];
    this.activeCues = new Map();     // 合図名 → 始まった時刻
    this.listeners = [];             // ルールが動いたときの通知(デバッグ画面用)
    this.timers = [];
    this._id = 0;
    this.enabled = true;
    this.warnings = [];               // いまの機材では出ない合図(checkCues)
    if (link) {
      link.on('*', ev => this.dispatch(ev.name, ev));
      link.on('hello', () => this._check());
    }
  }

  // ======== 値 ========
  /** 値を読む(自分の変数 → 脳の値の順で探す) */
  get(name) {
    if (typeof name === 'number') return name;
    const key = name.startsWith('var:') ? name.slice(4) : name;
    if (key in this.vars) return this.vars[key];
    const v = this.link?.values?.[key];
    if (v !== undefined) return v;
    if (key.startsWith('active:')) return this.activeCues.has(key.slice(7)) ? 1 : 0;
    return 0;
  }
  set(name, value) { this.vars[name.startsWith('var:') ? name.slice(4) : name] = value; }
  get values() { return new Proxy({}, { get: (_, k) => this.get(String(k)) }); }

  // ======== 読み込み ========
  /** 設定(JSON のオブジェクト)を読み込む。前に読み込んだ JSON のルールは置き換わる */
  load(config) {
    this.rules = this.rules.filter(r => r.src !== 'json');
    if (config.vars) for (const [k, v] of Object.entries(config.vars)) if (!(k in this.vars) || config.resetVars) this.vars[k] = v;
    for (const def of config.rules || []) this.rule(def, 'json');
    this.config = config;
    this._notify({ type: 'load', count: this.rules.length });
    this._check();
    return this;
  }
  /** つないだ機材では出ない合図を使っていないか調べ、あれば知らせる({type: 'warning'}) */
  _check() {
    if (!this.config || !this.link?.source) return;
    const ws = checkCues(this.config, this.link.cues, this.link.source);
    const key = ws.map(w => w.message).join('\n');
    if (key === (this._warnKey || '')) return;
    this._warnKey = key;
    this.warnings = ws;
    for (const w of ws) console.warn('[brainpuppet] ' + w.message);
    this._notify({ type: 'warning', warnings: ws });
  }
  async loadUrl(url) {
    const res = await fetch(url, { cache: 'no-store' });
    const text = await res.text();
    this._lastText = text;
    return this.load(JSON.parse(text));
  }
  /** 設定ファイルを見張り、書き換えたらすぐ読み込み直す */
  watch(url, interval = 1000) {
    clearInterval(this._watch);
    this._watch = setInterval(async () => {
      let text;
      try { const res = await fetch(url, { cache: 'no-store' }); if (!res.ok) return; text = await res.text(); }
      catch { return; }                 // サーバーが止まっている間は何もしない
      if (text === this._lastText) return;
      this._lastText = text;
      try { this.load(JSON.parse(text)); this._notify({ type: 'reload', url }); }
      catch (e) { this._notify({ type: 'error', message: `設定ファイルの書き方に誤りがあります: ${e.message}` }); }
    }, interval);
  }
  /** {"call": name} で呼べる関数を登録する。fn(args, ctx) */
  action(name, fn) { this.actions[name] = fn; return this; }
  /** ルールが動いたら呼ばれる(デバッグ用) */
  onFire(fn) { this.listeners.push(fn); }
  _notify(info) { for (const f of this.listeners) try { f(info); } catch (e) { console.error(e); } }

  // ======== ルール ========
  rule(def, src = 'js') {
    const r = { id: ++this._id, src, name: def.name || '', def, cooldown: def.cooldown || 0, last: -1e9,
                do: def.do || [], else: def.else || [], start: def.start || [], end: def.end || [],
                cond: def.if ? this._cond(def.if) : null, state: {} };
    if (def.when) {
      const w = def.when;
      if (w.cue) r.trigger = { type: 'cue', cue: w.cue, count: w.count || 1, within: w.within || 1.0, times: [],
                               minConf: w.min_confidence ?? null };
      else if (w.value) {
        // ヒステリシス: しきい値の近くで値がゆれても、何度も反応しないように
        const h = w.hysteresis ?? 0.03;
        const rearm = this._cond({ value: w.value, ...(w.above !== undefined ? { below: this._num(w.above) - h } : {}),
                                   ...(w.below !== undefined ? { above: this._num(w.below) + h } : {}) });
        r.trigger = { type: 'value', test: this._cond(w), rearm, hold: w.for || 0, since: null, armed: true };
      }
      else if (typeof w === 'function') r.trigger = { type: 'value', test: w, hold: 0, since: null, armed: true };
    } else if (def.while) r.trigger = { type: 'while', test: this._cond(def.while), on: false };
    else if (def.map) r.trigger = { type: 'map', ...def.map, cur: null };
    if (!r.trigger) { console.warn('[brainpuppet] きっかけのないルール', def); return null; }
    r.label = r.name || describeRule(def);
    this.rules.push(r);
    return r;
  }
  remove(rule) { this.rules = this.rules.filter(r => r !== rule); }

  _cond(c) {
    if (typeof c === 'function') return c;
    if (Array.isArray(c)) { const fs = c.map(x => this._cond(x)); return v => fs.every(f => f(v)); }
    if (c.all) { const fs = c.all.map(x => this._cond(x)); return v => fs.every(f => f(v)); }
    if (c.any) { const fs = c.any.map(x => this._cond(x)); return v => fs.some(f => f(v)); }
    if (c.not) { const f = this._cond(c.not); return v => !f(v); }
    if (c.cue) return () => this.activeCues.has(c.cue);
    if (c.value) {
      return () => {
        const x = this.get(c.value);
        if (c.above !== undefined && !(x > this._num(c.above))) return false;
        if (c.below !== undefined && !(x < this._num(c.below))) return false;
        if (c.between && !(x >= c.between[0] && x <= c.between[1])) return false;
        if (c.equals !== undefined && x !== c.equals) return false;
        return true;
      };
    }
    return () => true;
  }
  _num(v) { return typeof v === 'string' ? this.get(v) : v; }

  // ======== 合図が届いたとき ========
  dispatch(name, ev = {}) {
    const t = now();
    if (ENDS[name]) this.activeCues.set(name, t);
    if (END_OF[name]) {
      if (name === 'tilt_center') { this.activeCues.delete('tilt_left'); this.activeCues.delete('tilt_right'); }
      else this.activeCues.delete(END_OF[name]);
    }
    if (name === 'tilt_left') this.activeCues.delete('tilt_right');
    if (name === 'tilt_right') this.activeCues.delete('tilt_left');
    if (!this.enabled) return;
    for (const r of this.rules) {
      const tr = r.trigger;
      if (tr.type !== 'cue' || tr.cue !== name) continue;
      if (tr.minConf != null && (ev.confidence ?? 1) < tr.minConf) continue;   // 正確性が足りない合図は無視
      if (tr.count > 1) {
        tr.times = tr.times.filter(x => t - x <= tr.within);
        tr.times.push(t);
        if (tr.times.length < tr.count) continue;
        tr.times = [];
      }
      this._fire(r, { event: ev, cue: name });
    }
  }

  _fire(r, ctx = {}) {
    const t = now();
    if (t - r.last < r.cooldown) return false;
    r.last = t;
    const ok = !r.cond || r.cond(this.values, ctx);
    const list = ok ? r.do : r.else;
    if (!list.length && !ok) return false;
    this.run(list, { ...ctx, rule: r });
    this._notify({ type: 'fire', rule: r, ok, ctx });
    return true;
  }

  // ======== 毎フレーム ========
  update(dt) {
    const t = now();
    this.timers = this.timers.filter(tm => { if (t >= tm.at) { this.run(tm.list, tm.ctx); return false; } return true; });
    if (!this.enabled) return;
    for (const r of this.rules) {
      const tr = r.trigger;
      if (tr.type === 'value') {
        const yes = tr.test(this.values);
        if (!yes) { tr.since = null; if (!tr.rearm || tr.rearm(this.values)) tr.armed = true; continue; }
        tr.since ??= t;
        if (tr.armed && t - tr.since >= tr.hold) { tr.armed = false; this._fire(r, { value: true }); }
      } else if (tr.type === 'while') {
        const yes = tr.test(this.values) && (!r.cond || r.cond(this.values));
        if (yes && !tr.on) { tr.on = true; this.run(r.start, { rule: r, dt }); this._notify({ type: 'fire', rule: r, ok: true, ctx: { phase: 'start' } }); }
        if (yes) this.run(r.do, { rule: r, dt, each: true });
        if (!yes && tr.on) { tr.on = false; this.run(r.end, { rule: r, dt }); this._notify({ type: 'end', rule: r }); }
      } else if (tr.type === 'map') {
        const raw = typeof tr.value === 'function' ? tr.value(this.values) : this.get(tr.value);
        let v = remap(raw, tr.in || [0, 1], tr.out || [0, 1]);
        if (tr.curve === 'smoothstep') v = v * v * (3 - 2 * v);
        const k = tr.smooth ? Math.min(1, dt / tr.smooth) : 1;
        tr.cur = tr.cur === null ? v : tr.cur + (v - tr.cur) * k;
        this._apply(tr.to, tr.cur, tr.target);
      }
    }
  }

  // ======== 反応 ========
  avatar(name) { return this.avatars[name || 'player'] || Object.values(this.avatars)[0]; }

  _apply(to, v, target) {
    if (typeof to === 'function') return to(v, this);
    const av = this.avatar(target);
    if (to === 'glow') { av?.setGlow(v); this.effects?.aura(av, v, av?.glow.color.getStyle()); return; }
    if (to.startsWith('expression:')) return av?.expression(to.slice(11), v);
    if (AVATAR_PARTS.has(to.split('.')[0]) && to.includes('.')) return av?.set(to, v);
    this.set(to, v);
  }

  _val(r, fallback = 1) {
    if (r.from !== undefined) return remap(this.get(r.from), r.in || [0, 1], r.out || [0, 1]);
    if (r.value === undefined) return fallback;
    return typeof r.value === 'string' ? this.get(r.value) : r.value;
  }
  _text(s) { return String(s).replace(/\{([\w:.]+?)(?::(\d))?\}/g, (_, k, d) => { const v = this.get(k); return typeof v === 'number' ? v.toFixed(d ? +d : 0) : v; }); }

  run(list, ctx = {}) {
    for (const r of [].concat(list || [])) {
      try { this._run1(r, ctx); } catch (e) { console.error('[brainpuppet] 反応でエラー', r, e); this._notify({ type: 'error', message: e.message }); }
    }
  }
  _run1(r, ctx) {
    if (typeof r === 'function') return r({ ...ctx, values: this.values, vars: this.vars, bindings: this, avatar: this.avatar() });
    const av = this.avatar(r.target);
    const fx = this.effects;
    if (r.play) return ctx.each && av?.isPlaying(r.play) ? null : av?.play(r.play, r);
    if (r.switch) return av?.play(r.switch, r);
    if (r.hold) return av?.isPlaying(r.hold) ? null : av?.play(r.hold, { ...r, hold: true });
    if (r.release) return av?.stop(r.release, r.fade);
    if (r.bone) return av?.set(r.bone, this._val(r, 0));
    if (r.expression) return av?.expression(r.expression, r.weight ?? 1, r.duration ?? null);
    if (r.effect) {
      const at = av?.pointOf(r.at || 'chest');
      switch (r.effect) {
        case 'glow': av?.setGlow(this._val({ ...r, value: r.amount ?? r.value }, 1), r.color); fx?.aura(av, this._val({ ...r, value: r.amount ?? r.value }, 1), r.color || av?.glow.color.getStyle());
          if (r.duration) this.timers.push({ at: now() + r.duration, list: [{ effect: 'glow', amount: 0, target: r.target }], ctx }); return;
        case 'flash': return fx?.flash(r.color, r.duration, r.strength);
        case 'burst': return fx?.burst(at, r.color, r.count, r.size, r.speed);
        case 'shake': return fx?.shake(r.amount, r.duration);
        case 'text': return fx?.text(at.clone().add({ x: 0, y: r.dy ?? 0.25, z: 0 }), this._text(r.text), r.color, r.size, r.duration);
        case 'tint': av?.tint(r.color || '#ff4444', r.amount ?? 0.6);
          if (r.duration) this.timers.push({ at: now() + r.duration, list: [{ effect: 'tint', amount: 0, color: r.color, target: r.target }], ctx }); return;
      }
      return;
    }
    if (r.call) {
      const fn = this.actions[r.call];
      if (!fn) { console.warn('[brainpuppet] 関数がありません:', r.call); return; }
      return fn(r.args || {}, { ...ctx, values: this.values, vars: this.vars, bindings: this, avatar: av });
    }
    if (r.set) return this.set(r.set, this._val(r));
    if (r.add) {
      let d = this._val(r);
      if (r.per_second) d *= ctx.dt || 0;
      let x = this.get(r.add) + d;
      if (r.max !== undefined) x = Math.min(x, r.max);
      if (r.min !== undefined) x = Math.max(x, r.min);
      return this.set(r.add, x);
    }
    if (r.emit) { const ev = { type: 'event', name: r.emit, source: 'binding', ...(r.data || {}) }; this.link?._fire(r.emit, ev); this.link?._fire('*', ev); return; }
    if (r.wait !== undefined) { this.timers.push({ at: now() + r.wait, list: r.then || [], ctx }); return; }
    if (r.if) { const ok = this._cond(r.if)(this.values); return this.run(ok ? r.then : r.else, ctx); }
  }

  // ======== JS で書く(メソッドチェーン) ========
  /** 合図が来たら:  bind.on('fist_left').if(v => v.focus > .8).do({ play: 'special' }) */
  on(cue) { return new RuleBuilder(this, { when: { cue } }); }
  /** 値がしきい値を超えたら */
  above(value, x) { return new RuleBuilder(this, { when: { value, above: x } }); }
  below(value, x) { return new RuleBuilder(this, { when: { value, below: x } }); }
  /** 条件を満たしている間(毎フレーム)。cond は関数か条件のオブジェクト。合図名の文字列なら「その合図が続いている間」 */
  during(cond) { return new RuleBuilder(this, { while: typeof cond === 'string' ? { cue: cond } : cond }); }
  /** 値に合わせて動かす: bind.map('focus', 'head.nod', { out: [0, 0.3] }) / bind.map('focus', v => ...) */
  map(value, to, opts = {}) { return this.rule({ map: { value, to, ...opts } }); }
}

class RuleBuilder {
  constructor(b, def) { this.b = b; this.def = def; this.r = null; queueMicrotask(() => this._commit()); }
  _commit() { if (!this.r) this.r = this.b.rule(this.def); return this; }
  _set(k, v) { if (this.r) { this.b.remove(this.r); this.r = null; } this.def[k] = v; return this; }
  times(n, within = 1) { return this._set('when', { ...this.def.when, count: n, within }); }
  /** 外の BCI などからの合図で、正確性(confidence)がこれ未満なら無視する */
  minConfidence(c) { return this._set('when', { ...this.def.when, min_confidence: c }); }
  for(seconds) { return this._set('when', { ...this.def.when, for: seconds }); }
  if(cond) { return this._set('if', cond); }
  cooldown(s) { return this._set('cooldown', s); }
  name(n) { return this._set('name', n); }
  do(...r) { return this._set('do', [...(this.def.do || []), ...r]); }
  else(...r) { return this._set('else', [...(this.def.else || []), ...r]); }
  start(...r) { return this._set('start', [...(this.def.start || []), ...r]); }
  end(...r) { return this._set('end', [...(this.def.end || []), ...r]); }
}

const CUE_JP = { blink: 'まばたき', clench: '食いしばり', clench_end: '食いしばり終わり', eyes_closed: '目を閉じる', eyes_open: '目を開ける',
  tilt_left: '左に傾ける', tilt_right: '右に傾ける', tilt_center: '傾きを戻す', fist_left: '左の拳', fist_right: '右の拳',
  fist_left_end: '左の拳を離す', fist_right_end: '右の拳を離す' };
const VAL_JP = { focus: '集中度', relax: 'リラックス', clench: '食いしばり', tilt: '傾き' };
/** ルールを人が読める短い文にする(デバッグ画面用) */
export function describeRule(d) {
  const cond = c => !c ? '' : typeof c === 'function' ? '(関数)' : Array.isArray(c) ? c.map(cond).join(' かつ ')
    : c.all ? c.all.map(cond).join(' かつ ') : c.any ? c.any.map(cond).join(' または ') : c.not ? `「${cond(c.not)}」でない`
    : c.cue ? `${CUE_JP[c.cue] || c.cue}中` : c.value ? `${VAL_JP[c.value] || c.value}${c.above !== undefined ? ` > ${c.above}` : ''}${c.below !== undefined ? ` < ${c.below}` : ''}` : '';
  const react = list => [].concat(list || []).map(r => typeof r === 'function' ? '(関数)' : r.play || r.switch || r.hold ? `▶${r.play || r.switch || r.hold}`
    : r.release ? `■${r.release}` : r.expression ? `表情:${r.expression}` : r.effect ? `✨${r.effect}` : r.call ? `${r.call}()` : r.set ? `${r.set}=` : r.add ? `${r.add}+`
    : r.bone ? `🦴${r.bone}` : r.emit ? `→${r.emit}` : r.if ? 'もし…' : r.wait !== undefined ? `${r.wait}秒後…` : '?').join(' ');
  if (d.when) {
    const w = d.when;
    const head = w.cue ? `${CUE_JP[w.cue] || w.cue}${w.count > 1 ? `×${w.count}` : ''}${w.min_confidence != null ? `(正確性 ${w.min_confidence} 以上)` : ''}`
      : cond(w) + (w.for ? `(${w.for}秒)` : '');
    return `${head}${d.if ? ` [${cond(d.if)}]` : ''} → ${react(d.do)}${d.else ? ` / それ以外 → ${react(d.else)}` : ''}`;
  }
  if (d.while) return `${cond(d.while)}の間 → ${react(d.start)} ${react(d.do)}`.trim();
  if (d.map) return `${VAL_JP[d.map.value] || d.map.value} ⇒ ${typeof d.map.to === 'function' ? '(関数)' : d.map.to}`;
  return '?';
}

// ======== 点検: いまの機材では出ない合図 ========
// (Python 側の brainpuppet/check.py と同じ中身)
const CUE_DETECTOR = { blink: 'blink', clench: 'clench', clench_end: 'clench', eyes_closed: 'eyes_closed', eyes_open: 'eyes_closed',
  tilt: 'tilt', tilt_left: 'tilt', tilt_right: 'tilt', tilt_center: 'tilt',
  fist_left: 'fist_left', fist_left_end: 'fist_left', fist_right: 'fist_right', fist_right_end: 'fist_right' };
const VALUE_DETECTOR = { blink: 'blink', clench: 'clench', eyes_closed: 'eyes_closed', tilt: 'tilt',
  fist_left: 'fist_left', fist_right: 'fist_right', focus: '@eeg', relax: '@eeg' };
const CHECK_JP = { ...CUE_JP, clench_end: '食いしばりをやめる', tilt: '頭の傾き', tilt_left: '頭を左に傾ける', tilt_right: '頭を右に傾ける',
  tilt_center: '頭をまっすぐに戻す', fist_left: '左の拳を握る', fist_right: '右の拳を握る', focus: '集中度', relax: 'リラックス度' };
const EEG_REASON = '頭に付ける電極(脳波計)が必要です';

/** 設定の中で使っている合図と値の名前 */
export function usedNames(node, out = new Set()) {
  if (Array.isArray(node)) { for (const v of node) usedNames(v, out); return out; }
  if (node && typeof node === 'object') {
    if (typeof node.cue === 'string') out.add(node.cue);
    for (const k of ['value', 'from']) if (typeof node[k] === 'string' && node[k] in VALUE_DETECTOR) out.add(node[k]);
    for (const v of Object.values(node)) if (v && typeof v === 'object') usedNames(v, out);
  }
  return out;
}

/** config のルールのうち、つないだ機材(hello の cues と source)では出ない合図を使うもの */
export function checkCues(config, cues = {}, source = null) {
  if (!source || source.kind === 'browser') return [];          // ブラウザ内シミュレーターは全部まねできる
  if (source.kind === 'idle') return [];                         // 機材をまだつないでいない(ランチャーで選ぶ前)。機材のせいにしない
  const hasEeg = (source.eeg || []).length > 0;
  const found = new Map();
  (config?.rules || []).forEach((rule, i) => {
    if (typeof rule !== 'object' || rule.optional) return;      // optional: 機材になくてもよいルール(キーボードの代わりなど)
    const label = rule.name || `${i + 1} 番目のルール`;
    for (const name of [...usedNames(rule)].sort()) {
      const det = CUE_DETECTOR[name] || VALUE_DETECTOR[name];
      if (!det) continue;
      const info = det === '@eeg' ? { available: hasEeg, reason: EEG_REASON } : (cues?.[det] || {});
      if (info.available !== false) continue;
      if (!found.has(name)) found.set(name, { name, label: CHECK_JP[name] || name, reason: info.reason || '', rules: [] });
      found.get(name).rules.push(label);
    }
  });
  return [...found.values()].map(w => ({ ...w,
    message: `「${w.label}」はいまの機材では出ません(${w.reason})。使っているルール: ${w.rules.join('、')}` }));
}
