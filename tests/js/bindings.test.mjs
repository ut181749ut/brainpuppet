// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// node tests/js/bindings.test.mjs  — 結び付けの仕組みを three.js なしで確かめる
import assert from 'node:assert/strict';
import { Bindings, describeRule } from '../../brainpuppet/web/js/bindings.js';

globalThis.performance ??= { now: () => Date.now() };
let clock = 0;
performance.now = () => clock * 1000;
const tick = (b, s, step = 1 / 30) => { for (let t = 0; t < s; t += step) { clock += step; b.update(step); } };

function fakeLink() {
  const h = {};
  return { values: { focus: 0.5, relax: 0.5 }, on(n, f) { (h[n] ||= []).push(f); },
    _fire(n, d) { for (const f of h[n] || []) f(d); }, ev(n) { this._fire(n, { name: n }); this._fire('*', { name: n }); } };
}
function fakeAvatar() {
  const calls = [];
  const playing = new Set();
  return { calls, glow: { color: { getStyle: () => '#fff' } },
    play(n, o = {}) { calls.push(['play', n, !!o.hold]); if (o.hold) playing.add(n); }, stop(n) { calls.push(['stop', n]); playing.delete(n); },
    isPlaying: n => playing.has(n), set(k, v) { calls.push(['set', k, +v.toFixed(3)]); }, expression(n, w) { calls.push(['expr', n, w]); },
    setGlow(v) { calls.push(['glow', v]); }, tint() {}, pointOf: () => ({ clone() { return this; }, add() { return this; } }) };
}
const setup = cfg => { const link = fakeLink(), av = fakeAvatar(), b = new Bindings({ link, avatar: av }); if (cfg) b.load(cfg); return { link, av, b }; };

// 1. 合図が来た
{ const { link, av } = setup({ rules: [{ when: { cue: 'fist_left' }, do: [{ play: 'punch_left' }] }] });
  link.ev('fist_left'); link.ev('blink');
  assert.deepEqual(av.calls, [['play', 'punch_left', false]]); }
// 2. N 回
{ const { link, av, b } = setup({ rules: [{ when: { cue: 'clench', count: 2, within: 1 }, do: [{ play: 'jump' }] }] });
  link.ev('clench'); tick(b, 1.5); link.ev('clench');            // 間が空きすぎ
  assert.equal(av.calls.length, 0);
  tick(b, 0.3); link.ev('clench');
  assert.deepEqual(av.calls, [['play', 'jump', false]]);
  link.ev('clench'); assert.equal(av.calls.length, 1); }          // 数え直し
// 3. しきい値(続いたら一度だけ、下がったら再び有効)
{ const { link, av, b } = setup({ rules: [{ when: { value: 'focus', above: 0.8, for: 0.5 }, do: [{ play: 'x' }] }] });
  link.values.focus = 0.9; tick(b, 0.3); assert.equal(av.calls.length, 0);
  tick(b, 0.4); assert.equal(av.calls.length, 1);
  tick(b, 2); assert.equal(av.calls.length, 1);
  link.values.focus = 0.5; tick(b, 0.1); link.values.focus = 0.9; tick(b, 0.6); assert.equal(av.calls.length, 2); }
// 4. 条件付き + else
{ const { link, av } = setup({ rules: [{ when: { cue: 'fist_right' }, if: { value: 'focus', above: 0.8 }, do: [{ play: 'special' }], else: [{ play: 'punch_right' }] }] });
  link.values.focus = 0.5; link.ev('fist_right'); link.values.focus = 0.9; link.ev('fist_right');
  assert.deepEqual(av.calls.map(c => c[1]), ['punch_right', 'special']); }
// 5. 合図が続いている間(start / end)
{ const { link, av, b } = setup({ rules: [{ while: { cue: 'clench' }, start: [{ hold: 'guard' }], end: [{ release: 'guard' }] }] });
  link.ev('clench'); tick(b, 0.5); assert.deepEqual(av.calls, [['play', 'guard', true]]);
  link.ev('clench_end'); tick(b, 0.1); assert.deepEqual(av.calls.at(-1), ['stop', 'guard']); }
// 6. 値に合わせて動かす / 変数 / add per_second / 変数のしきい値
{ const { link, av, b } = setup({ vars: { special: 0 }, rules: [
    { map: { value: 'relax', to: 'head.tilt', out: [0, 0.4] } },
    { map: { value: 'focus', to: 'power', out: [0.5, 2] } },
    { while: { value: 'focus', above: 0.7 }, do: [{ add: 'special', value: 0.5, per_second: true, max: 1 }] },
    { when: { value: 'special', above: 0.999 }, do: [{ play: 'special' }, { set: 'special', value: 0 }] }] });
  link.values.relax = 0.5; link.values.focus = 1; tick(b, 1);
  assert.deepEqual(av.calls.find(c => c[0] === 'set'), ['set', 'head.tilt', 0.2]);
  assert.equal(b.get('power'), 2);
  assert.ok(Math.abs(b.get('special') - 0.5) < 0.05, b.get('special'));
  tick(b, 1.2);
  assert.ok(av.calls.some(c => c[1] === 'special'));
  assert.ok(b.get('special') < 0.2); }
// 7. 自分の関数 / emit / wait / 入れ子の if
{ const { link, av, b } = setup();
  const got = [];
  b.action('hit', (args, ctx) => got.push([args.hand, ctx.values.focus]));
  b.load({ rules: [
    { when: { cue: 'fist_left' }, do: [{ call: 'hit', args: { hand: 'left' } }, { emit: 'combo' }] },
    { when: { cue: 'combo' }, do: [{ wait: 0.2, then: [{ if: { value: 'focus', below: 0.6 }, then: [{ play: 'slow' }], else: [{ play: 'fast' }] }] }] }] });
  link.ev('fist_left');
  assert.deepEqual(got, [['left', 0.5]]);
  assert.equal(av.calls.length, 0); tick(b, 0.3);
  assert.deepEqual(av.calls, [['play', 'slow', false]]); }
// 8. JS で書く(メソッドチェーン)
{ const { link, av, b } = setup();
  const seen = [];
  b.on('blink').times(3, 1.5).if(v => v.focus > 0.4).do({ play: 'wave' }, ctx => seen.push(ctx.cue));
  b.during('clench').start({ hold: 'guard' }).end({ release: 'guard' });
  b.map('focus', 'spine.bow', { out: [0, 0.2] });
  await Promise.resolve();
  link.ev('blink'); link.ev('blink'); link.ev('blink');
  assert.deepEqual(seen, ['blink']);
  assert.ok(av.calls.some(c => c[1] === 'wave'));
  link.ev('clench'); tick(b, 0.1); assert.ok(av.isPlaying('guard'));
  link.ev('clench_end'); tick(b, 0.1); assert.ok(!av.isPlaying('guard'));
  assert.ok(av.calls.some(c => c[0] === 'set' && c[1] === 'spine.bow')); }
// 9. 読み込み直しで JSON のルールだけ入れ替わる / クールダウン
{ const { link, av, b } = setup({ rules: [{ when: { cue: 'blink' }, cooldown: 1, do: [{ play: 'a' }] }] });
  b.on('blink').do({ play: 'js' }); await Promise.resolve();
  link.ev('blink'); link.ev('blink');
  assert.deepEqual(av.calls.map(c => c[1]), ['a', 'js', 'js']);
  b.load({ rules: [{ when: { cue: 'blink' }, do: [{ play: 'b' }] }] });
  link.ev('blink');
  assert.deepEqual(av.calls.map(c => c[1]).slice(3).sort(), ['b', 'js']); }
// 10. 傾きは左右で入れ替わる
{ const { link, b } = setup();
  link.ev('tilt_left'); assert.ok(b.activeCues.has('tilt_left'));
  link.ev('tilt_right'); assert.ok(!b.activeCues.has('tilt_left') && b.activeCues.has('tilt_right'));
  link.ev('tilt_center'); assert.equal(b.activeCues.size, 0); }
assert.match(describeRule({ when: { cue: 'clench', count: 2 }, do: [{ play: 'jump' }] }), /食いしばり×2 → ▶jump/);
console.log('bindings: all tests passed');

// 機材にない合図の点検(Python の check.py と同じ結果になること)
{
  const { checkCues, usedNames } = await import('../../brainpuppet/web/js/bindings.js');
  const fs = await import('node:fs');
  const boxing = JSON.parse(fs.readFileSync(new URL('../../brainpuppet/web/configs/boxing.json', import.meta.url), 'utf8'));
  const museCues = { fist_left: { available: false, reason: '腕に貼る筋電センサーが必要です' },
                     fist_right: { available: false, reason: '腕に貼る筋電センサーが必要です' }, blink: { available: true } };
  const muse = { kind: 'device', eeg: ['TP9', 'AF7', 'AF8', 'TP10'], emg: [] };
  const ws = checkCues(boxing, museCues, muse);
  assert.ok(ws.some(w => w.name === 'fist_left') && ws.some(w => w.name === 'fist_right'), JSON.stringify(ws));
  assert.ok(ws.every(w => w.message.includes('筋電センサー')));
  assert.deepEqual(checkCues(boxing, {}, { kind: 'dummy', eeg: ['TP9'], emg: ['EMG_L', 'EMG_R'] }), []);
  assert.deepEqual(checkCues(boxing, {}, { kind: 'browser', eeg: [], emg: [] }), []);    // シミュレーターは全部まねできる
  assert.deepEqual(checkCues(boxing, museCues, { kind: 'idle', eeg: [], emg: [] }), []);  // ランチャーで機材を選ぶ前は、機材のせいにしない
  const arduino = { kind: 'device', eeg: [], emg: ['EMG_L', 'EMG_R'] };
  const w2 = checkCues({ rules: [{ name: '集中', when: { value: 'focus', above: 0.8 }, do: [] }] }, {}, arduino);
  assert.equal(w2.length, 1); assert.ok(w2[0].message.includes('脳波計'));
  assert.deepEqual([...usedNames({ if: { all: [{ cue: 'clench' }, { value: 'x' }] }, do: [{ bone: 'a', from: 'tilt' }] })].sort(), ['clench', 'tilt']);
  // Bindings: hello が届いたら warning で知らせる
  const link = fakeLink(); const b = new Bindings({ link });
  const got = []; b.onFire(i => { if (i.type === 'warning') got.push(i.warnings.length); });
  b.load(boxing);
  link.source = muse; link.cues = museCues; link._fire('hello', {});
  assert.equal(got.at(-1), ws.length); assert.equal(b.warnings.length, ws.length);
  link._fire('hello', {});                       // 同じ内容なら何度も知らせない
  assert.equal(got.length, 1);
}
console.log('check: ok');

// 外から届く合図の正確性(min_confidence)
{
  const b = new Bindings({});
  const fired = [];
  b.rule({ name: 'sure', when: { cue: 'jump', min_confidence: 0.7 }, do: [{ call: 'mark', args: { n: 'sure' } }] });
  b.rule({ name: 'any', when: { cue: 'jump' }, do: [{ call: 'mark', args: { n: 'any' } }] });
  b.on('jump').minConfidence(0.5).name('js').do({ call: 'mark', args: { n: 'js' } });
  await new Promise(r => queueMicrotask(r));
  b.action('mark', ({ n }) => fired.push(n));
  for (const c of [0.9, 0.3, 0.6, undefined]) b.dispatch('jump', c === undefined ? {} : { confidence: c });
  await new Promise(r => setTimeout(r, 20));
  assert.deepEqual(fired.filter(x => x === 'sure').length, 2, JSON.stringify(fired));   // 0.9 と(正確性なし = 1)
  assert.deepEqual(fired.filter(x => x === 'any').length, 4);
  assert.deepEqual(fired.filter(x => x === 'js').length, 3);                            // 0.9, 0.6, なし
  const { describeRule } = await import('../../brainpuppet/web/js/bindings.js');
  assert.ok(describeRule({ when: { cue: 'jump', min_confidence: 0.7 }, do: [] }).includes('正確性 0.7 以上'));
}
console.log('min_confidence: ok');
