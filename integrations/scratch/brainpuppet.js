// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// brainpuppet の合図(握った・まばたき など)を、TurboWarp(Scratch の改良版エディタ)で受け取る拡張機能。
// 使い方: docs/scratch.md
//   TurboWarp → 拡張機能を追加 → カスタム拡張機能 → このファイルを選ぶ →「サンドボックスなしで実行」にチェック
// brainpuppet を起動しておくと(機材なしでも可)、合図が届きます。合図を「見るだけ」で、こちらから brainpuppet は操作しません。
(function (Scratch) {
  'use strict';
  if (!Scratch.extensions.unsandboxed) {
    throw new Error('brainpuppet の拡張機能は「サンドボックスなしで実行」にチェックして読み込んでください');
  }
  const vm = Scratch.vm;
  const CUES = ['fist_left', 'fist_right', 'blink', 'clench', 'eyes_closed', 'tilt_left', 'tilt_right', 'focus_up', 'relax_up'];
  const VALUES = ['fist_left', 'fist_right', 'focus', 'relax', 'tilt'];

  let ws = null;
  let port = 8765;
  let connected = false;
  let values = {};
  let last = '';
  let retry = null;
  // 届いた合図。次の 1 回の処理(フレーム)の間だけ覚えておき、「合図 [ ] が来たとき」がそれを見る
  let pending = new Set();
  vm.runtime.on('AFTER_EXECUTE', () => { pending = new Set(); });

  function connect(p) {
    port = p || port;
    if (ws) { try { ws.close(); } catch (e) { /* なし */ } }
    clearTimeout(retry);
    try {
      ws = new WebSocket(`ws://127.0.0.1:${port}/ws`);
    } catch (e) {
      retry = setTimeout(() => connect(), 3000);
      return;
    }
    ws.onopen = () => { connected = true; };
    ws.onclose = () => { connected = false; retry = setTimeout(() => connect(), 3000); };
    ws.onerror = () => { /* onclose でつなぎ直す */ };
    ws.onmessage = (e) => {
      let m;
      try { m = JSON.parse(e.data); } catch (err) { return; }
      if (m.type === 'state' && m.values) values = m.values;
      if (m.type === 'event' && m.name) {
        last = m.name;
        pending.add(m.name);
        vm.runtime.startHats('brainpuppet_whenCue');
      }
    };
  }

  class Brainpuppet {
    getInfo() {
      return {
        id: 'brainpuppet',
        name: 'brainpuppet',
        color1: '#e2563b',
        blocks: [
          { opcode: 'whenCue', blockType: Scratch.BlockType.HAT, isEdgeActivated: false,
            text: '合図 [CUE] が来たとき',
            arguments: { CUE: { type: Scratch.ArgumentType.STRING, menu: 'cues', defaultValue: 'fist_left' } } },
          { opcode: 'value', blockType: Scratch.BlockType.REPORTER, text: '[NAME] の値',
            arguments: { NAME: { type: Scratch.ArgumentType.STRING, menu: 'values', defaultValue: 'fist_left' } } },
          { opcode: 'lastCue', blockType: Scratch.BlockType.REPORTER, text: '最後の合図' },
          { opcode: 'isConnected', blockType: Scratch.BlockType.BOOLEAN, text: 'brainpuppet につながっている' },
          '---',
          { opcode: 'connectTo', blockType: Scratch.BlockType.COMMAND, text: 'ポート [PORT] の brainpuppet につなぐ',
            arguments: { PORT: { type: Scratch.ArgumentType.NUMBER, defaultValue: 8765 } } }
        ],
        menus: {
          cues: { acceptReporters: true, items: CUES },
          values: { acceptReporters: true, items: VALUES }
        }
      };
    }
    whenCue(args) { return pending.has(String(args.CUE)); }   // 届いた合図と同じ名前のブロックだけ動く
    value(args) { const v = values[String(args.NAME)]; return typeof v === 'number' ? Math.round(v * 1000) / 1000 : 0; }
    lastCue() { return last; }
    isConnected() { return connected; }
    connectTo(args) { connect(Math.max(1, Math.min(65535, Math.round(Number(args.PORT) || 8765)))); }
  }

  connect();
  Scratch.extensions.register(new Brainpuppet());
})(Scratch);
