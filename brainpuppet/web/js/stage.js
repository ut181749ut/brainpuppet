// Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
// three.js の舞台(カメラ・ライト・床)をまとめて用意する。
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { Effects } from './effects.js';

export function createStage({ container = document.body, background = 0x0e1116, floor = true, camera = [0, 1.35, 3.4], target = [0, 1.0, 0],
                              bloom = false, environment = 0.35, exposure = 1.0, ambient = 1.25, sunlight = 1.7 } = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setSize(innerWidth, innerHeight);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;      // 明るいところが白飛びしにくい
  renderer.toneMappingExposure = exposure;
  container.appendChild(renderer.domElement);
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(background);
  scene.fog = new THREE.Fog(background, 8, 22);
  if (environment) {                                         // まわりの映り込み(つやのある素材がそれらしく見える)
    const pm = new THREE.PMREMGenerator(renderer);
    scene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture;
    scene.userData.envIntensity = environment;   // three r160 には環境光の強さの一括設定がないので、素材ごとに使う
  }
  const cam = new THREE.PerspectiveCamera(38, innerWidth / innerHeight, 0.02, 100);
  cam.position.set(...camera);
  const controls = new OrbitControls(cam, renderer.domElement);
  controls.target.set(...target);
  controls.enableDamping = true;
  scene.add(new THREE.HemisphereLight(0xffffff, 0x253040, ambient));
  const sun = new THREE.DirectionalLight(0xffffff, sunlight);
  sun.position.set(2, 5, 3); sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  Object.assign(sun.shadow.camera, { left: -4, right: 4, top: 4, bottom: -4 });
  scene.add(sun);
  if (floor) {
    const g = new THREE.Mesh(new THREE.CircleGeometry(6, 48), new THREE.MeshStandardMaterial({ color: 0x1a2029, roughness: 0.95 }));
    g.rotation.x = -Math.PI / 2; g.receiveShadow = true; scene.add(g);
    const grid = new THREE.GridHelper(12, 24, 0x2b3440, 0x20262f); grid.position.y = 0.001; scene.add(grid);
  }
  const effects = new Effects(scene, cam);
  const frames = [];
  const clock = new THREE.Clock();
  // 光のにじみ(火花や光る演出が映える)。three の addons を後から読むので、読めなくても普通に描く
  let composer = null;
  if (bloom) {
    Promise.all([import('three/addons/postprocessing/EffectComposer.js'), import('three/addons/postprocessing/RenderPass.js'),
                 import('three/addons/postprocessing/UnrealBloomPass.js'), import('three/addons/postprocessing/OutputPass.js')])
      .then(([{ EffectComposer }, { RenderPass }, { UnrealBloomPass }, { OutputPass }]) => {
        const c = new EffectComposer(renderer);
        c.addPass(new RenderPass(scene, cam));
        const opt = typeof bloom === 'object' ? bloom : {};
        c.addPass(new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), opt.strength ?? 0.55, opt.radius ?? 0.5, opt.threshold ?? 0.82));
        c.addPass(new OutputPass());
        composer = c;
      }).catch(e => console.warn('[brainpuppet] 光のにじみを使えません', e));
  }
  addEventListener('resize', () => {
    cam.aspect = innerWidth / innerHeight; cam.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight);
    composer?.setSize(innerWidth, innerHeight);
  });
  const loop = () => {
    requestAnimationFrame(loop);
    const dt = Math.min(clock.getDelta(), 0.1);
    for (const f of frames) f(dt);
    controls.update();
    effects.update(dt, []);
    if (composer) composer.render(); else renderer.render(scene, cam);
  };
  requestAnimationFrame(loop);
  const castShadows = obj => obj.traverse(o => { if (o.isMesh) o.castShadow = true; });
  return { THREE, scene, camera: cam, renderer, controls, effects, castShadows, onFrame: f => frames.push(f) };
}
