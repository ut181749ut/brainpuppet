// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// 色やエフェクト: 光る・フラッシュ・火花・画面のゆれ・文字
import * as THREE from 'three';

function softDot() {
  const c = document.createElement('canvas'); c.width = c.height = 64;
  const g = c.getContext('2d'), r = g.createRadialGradient(32, 32, 0, 32, 32, 32);
  r.addColorStop(0, 'rgba(255,255,255,1)'); r.addColorStop(0.4, 'rgba(255,255,255,.5)'); r.addColorStop(1, 'rgba(255,255,255,0)');
  g.fillStyle = r; g.fillRect(0, 0, 64, 64);
  return new THREE.CanvasTexture(c);
}

export class Effects {
  constructor(scene, camera, { container = document.body } = {}) {
    this.scene = scene; this.camera = camera;
    this.tex = softDot();
    this.items = [];
    this.shakeAmt = 0;
    this.flashEl = document.createElement('div');
    Object.assign(this.flashEl.style, { position: 'fixed', inset: '0', pointerEvents: 'none', opacity: '0', zIndex: 5, transition: 'none' });
    container.appendChild(this.flashEl);
    this.auras = new Map();
  }

  /** 体のまわりのオーラ(avatar.setGlow と組み合わせ) */
  aura(avatar, amount, color = '#66ccff') {
    let s = this.auras.get(avatar);
    if (!s) {
      s = new THREE.Sprite(new THREE.SpriteMaterial({ map: this.tex, color, transparent: true, opacity: 0, depthWrite: false, blending: THREE.AdditiveBlending }));
      this.scene.add(s); this.auras.set(avatar, s); s.userData.amount = 0;
    }
    s.userData.target = amount; s.material.color.set(color);
  }
  /** 画面全体を一瞬光らせる */
  flash(color = '#ffffff', duration = 0.25, strength = 0.6) {
    this.flashEl.style.background = color;
    this.flashEl.style.opacity = String(strength);
    this.items.push({ kind: 'flash', t: 0, d: duration, s: strength });
  }
  /** 火花(at の位置から飛び散る) */
  burst(at, color = '#ffcc44', count = 40, size = 0.06, speed = 1.6) {
    count = Math.max(1, Math.round(count || 40)); size = size || 0.06; speed = speed || 1.6;
    const pos = new Float32Array(count * 3), vel = [];
    for (let i = 0; i < count; i++) {
      pos.set([at.x, at.y, at.z], i * 3);
      const v = new THREE.Vector3(Math.random() - 0.5, Math.random() - 0.3, Math.random() - 0.5).normalize().multiplyScalar(speed * (0.4 + Math.random()));
      vel.push(v);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    const pts = new THREE.Points(geo, new THREE.PointsMaterial({ map: this.tex, color, size, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
    this.scene.add(pts);
    this.items.push({ kind: 'burst', obj: pts, vel, t: 0, d: 0.6 });
  }
  /** カメラをゆらす */
  shake(amount = 0.05, duration = 0.3) { this.shakeAmt = Math.max(this.shakeAmt, amount); this.shakeLeft = duration; this.shakeDur = duration; }
  /** 文字を浮かべる(「POW!」など) */
  text(at, text, color = '#ffd34d', size = 0.25, duration = 0.9) {
    const c = document.createElement('canvas'); c.width = 512; c.height = 128;
    const g = c.getContext('2d');
    g.font = 'bold 84px system-ui, "Hiragino Sans", sans-serif'; g.textAlign = 'center'; g.textBaseline = 'middle';
    g.lineWidth = 10; g.strokeStyle = 'rgba(0,0,0,.75)'; g.strokeText(text, 256, 64);
    g.fillStyle = color; g.fillText(text, 256, 64);
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthTest: false }));
    s.scale.set(size * 4, size, 1); s.position.copy(at); s.renderOrder = 10;
    this.scene.add(s);
    this.items.push({ kind: 'text', obj: s, t: 0, d: duration, y0: at.y });
  }

  update(dt, avatars = []) {
    for (const it of this.items) {
      it.t += dt;
      const p = it.t / it.d;
      if (it.kind === 'flash') this.flashEl.style.opacity = String(Math.max(0, it.s * (1 - p)));
      if (it.kind === 'burst') {
        const a = it.obj.geometry.attributes.position;
        it.vel.forEach((v, i) => { v.y -= 3 * dt; a.setXYZ(i, a.getX(i) + v.x * dt, a.getY(i) + v.y * dt, a.getZ(i) + v.z * dt); });
        a.needsUpdate = true;
        it.obj.material.opacity = Math.max(0, 1 - p);
      }
      if (it.kind === 'text') { it.obj.position.y = it.y0 + p * 0.3; it.obj.material.opacity = Math.max(0, 1 - Math.max(0, p - 0.5) * 2); }
      if (p >= 1 && it.obj) { this.scene.remove(it.obj); it.obj.geometry?.dispose(); it.obj.material.dispose(); }
    }
    this.items = this.items.filter(it => it.t < it.d);
    for (const [av, s] of this.auras) {
      s.userData.amount += (s.userData.target - s.userData.amount) * Math.min(1, dt * 6);
      const c = av.pointOf('chest');
      s.position.set(c.x, c.y, c.z - 0.05);
      s.scale.setScalar(av.height * (1.3 + s.userData.amount * 0.5));
      s.material.opacity = s.userData.amount * 0.6;
    }
    // ゆれ: 前のフレームのずれを戻してから新しいずれを足す
    if (this._shakeOff) { this.camera.position.sub(this._shakeOff); this._shakeOff = null; }
    if (this.shakeLeft > 0) {
      this.shakeLeft -= dt;
      const k = this.shakeAmt * Math.max(0, this.shakeLeft / this.shakeDur);
      this._shakeOff = new THREE.Vector3((Math.random() - 0.5) * k, (Math.random() - 0.5) * k, 0);
      this.camera.position.add(this._shakeOff);
    } else this.shakeAmt = 0;
  }
}
