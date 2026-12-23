import * as THREE from 'three';
import {OrbitControls} from 'three/examples/jsm/controls/OrbitControls.js';

// The Falcon trail, replayed from its exported files. "Falcon shot" renders at
// 640x400 with the DSP's light model and the host's 5-bit colour arithmetic;
// the other views are a free camera that follows the animal over a metre grid.
THREE.ColorManagement.enabled = false;
const $ = s => document.querySelector(s);
const data = JSON.parse($('#clip').textContent);
const arr = (s, T) => new T(Uint8Array.from(atob(s), c => c.charCodeAt(0)).buffer);
const base = arr(data.base, Int16Array), corners = arr(data.corners, Uint16Array);
const U = data.units, nv = base.length / 3;
const clips = data.clips.map(c => ({...c, matrices: arr(c.matrices, Int32Array), poses: arr(c.poses, Int16Array),
  targets: c.targets.map(t => arr(t, Int16Array))}));
const q = new URLSearchParams(location.search);
const state = {clip: -1, t: 0, play: !matchMedia('(prefers-reduced-motion: reduce)').matches,
  fps: 'falcon', view: 'falcon', track: null, smooth: false, gestures: true, wire: false};
const plateWords = arr(data.plate, Uint16Array);

const canvas = $('canvas');
const renderer = new THREE.WebGLRenderer({canvas, antialias: false, preserveDrawingBuffer: true});
renderer.outputColorSpace = THREE.LinearSRGBColorSpace;   // raw framebuffer values
const near = t => { t.magFilter = t.minFilter = THREE.NearestFilter; t.generateMipmaps = false; return t; };

// ---- backdrop plate, darkened by the sample's shadow spans (draw_ground_shadow)
const pixels = new Uint8Array(640 * 400 * 4);
const plate = near(new THREE.DataTexture(pixels, 640, 400));
const words = new Uint8Array(640 * 400 * 3);
for (let i = 0; i < plateWords.length; i++)
  words.set([plateWords[i] >> 11, (plateWords[i] >> 5) & 63, plateWords[i] & 31], i * 3);
function paint(i, r, g, b) {
  const o = ((399 - Math.floor(i / 640)) * 640 + i % 640) * 4;
  pixels[o] = Math.round(r * 255 / 31);
  pixels[o + 1] = Math.round(g * 255 / 63);
  pixels[o + 2] = Math.round(b * 255 / 31);
  pixels[o + 3] = 255;
}
for (let i = 0; i < plateWords.length; i++) paint(i, words[i * 3], words[i * 3 + 1], words[i * 3 + 2]);
plate.needsUpdate = true;
let painted = null, dark = new Map();
function shadow(rings) {
  if (painted === rings) return;
  for (const i of dark.keys()) paint(i, words[i * 3], words[i * 3 + 1], words[i * 3 + 2]);
  dark = new Map();
  rings.forEach((rows, ring) => {            // three rings per ellipse, in drawing order
    const shift = ring % 3 ? 3 : 4;
    for (const [y, x0, x1] of rows) for (let i = y * 640 + x0; i < y * 640 + x1; i++) {
      let c = dark.get(i);
      if (!c) dark.set(i, c = [words[i * 3], words[i * 3 + 1], words[i * 3 + 2]]);
      for (let k = 0; k < 3; k++) c[k] -= c[k] >> shift;
    }
  });
  for (const [i, c] of dark) paint(i, ...c);
  painted = rings;
  plate.needsUpdate = true;
}

// ---- mesh
const geometry = new THREE.BufferGeometry();
const positions = new THREE.BufferAttribute(new Float32Array(corners.length * 3), 3).setUsage(THREE.DynamicDrawUsage);
geometry.setAttribute('position', positions);
geometry.setAttribute('normal', new THREE.BufferAttribute(arr(data.normals, Float32Array), 3));
geometry.setAttribute('uv', new THREE.BufferAttribute(Float32Array.from(arr(data.uv, Uint16Array)), 2));
// The DSP picks one tint per triangle, from the mean of its corners' light.
const tints = new THREE.BufferAttribute(new Float32Array(corners.length), 1).setUsage(THREE.DynamicDrawUsage);
geometry.setAttribute('tint', tints);
const ramp = new Uint8Array(16 * 4 * 4);
const rampTexture = near(new THREE.DataTexture(ramp, 16, 4));
const vectors = () => [0, 1, 2].map(() => new THREE.Vector3());
const uniforms = {atlas: {value: null}, ramp: {value: rampTexture}, toCam: {value: new THREE.Matrix3()},
  red: {value: vectors()}, green: {value: vectors()},
};
function light(clip) {
  for (let i = 0; i < 3; i++) {
    uniforms.red.value[i].fromArray(clip.lights, i * 3);
    uniforms.green.value[i].fromArray(clip.lights, 9 + i * 3);
  }
  clip.ramp.forEach((r, i) => ramp.set([...r, 255], i * 4));
  rampTexture.needsUpdate = true;
}
const material = new THREE.ShaderMaterial({uniforms, side: THREE.FrontSide,
  vertexShader: `uniform mat3 toCam; attribute float tint; varying vec2 st; varying vec3 n; varying float vt;
    void main(){ st=uv; n=toCam*normal; vt=tint; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }`,
  fragmentShader: `uniform sampler2D atlas, ramp; uniform vec3 red[3], green[3];
    varying vec2 st; varying vec3 n; varying float vt;
    void main(){
      vec4 texel=texture2D(atlas,(floor(st)+.5)/vec2(1792.,256.));
      if(texel.a<.5) discard;
      vec3 N=normalize(n); float r=0., g=0.;
      for(int i=0;i<3;i++){ r+=max(dot(N,red[i]),0.); g+=max(dot(N,green[i]),0.); }
      r=min(r,.9999999); g=min(g,.9999999);
      float level=min(floor((.299*r+.701*g)*16.),15.);
      float tint=floor(vt+.5);
      vec3 factor=floor(texture2D(ramp,vec2((level+.5)/16.,(tint+.5)/4.)).rgb*255.+.5);
      vec3 c=floor(texel.rgb*31.+.5);
      vec3 s=max(min(floor(c*factor*3./128.+1e-4),vec3(31.)),min(c,vec3(1.)));
      gl_FragColor=vec4(s*vec3(1./31.,2./63.,1./31.),1.); }`});
const trex = new THREE.Mesh(geometry, material);
const wire = new THREE.Mesh(geometry, new THREE.MeshBasicMaterial({color: 0x102028, wireframe: true, transparent: true, opacity: .5}));
trex.frustumCulled = wire.frustumCulled = false;
const scene = new THREE.Scene();
scene.add(trex, wire);

// ---- cameras. World: X right, Y up, -Z away, metres; ground at Y = 0.
const eye = data.eye / U, pitch = data.pitch * Math.PI / 180, cp = Math.cos(pitch), sp = Math.sin(pitch);
const falcon = new THREE.PerspectiveCamera();
const {fx, fy, cy} = clips[0];
falcon.projectionMatrix.makePerspective(-32 / fx, 32 / fx, cy / fy * .1, -(400 - cy) / fy * .1, .1, 200);
falcon.projectionMatrixInverse.copy(falcon.projectionMatrix).invert();
// PS1 camera y' = y cp - z sp, z' = y sp + z cp (level axes right, down, away).
// Up is -y' = (0, cp, -sp) in world axes, back is -z' = (0, sp, cp).
falcon.matrixAutoUpdate = false;
falcon.matrix.makeBasis(new THREE.Vector3(1, 0, 0), new THREE.Vector3(0, cp, -sp), new THREE.Vector3(0, sp, cp))
  .setPosition(0, eye, 0);
falcon.updateMatrixWorld(true);
const orbit = new THREE.PerspectiveCamera(40, 1.6, .1, 300);
const controls = new OrbitControls(orbit, canvas);
controls.enabled = false;
const grid = new THREE.GridHelper(80, 80, 0x8a9aa4, 0x55636c);
const ground = new THREE.Mesh(new THREE.PlaneGeometry(80, 80), new THREE.MeshBasicMaterial({color: 0x3a464d}));
ground.rotation.x = -Math.PI / 2;
ground.position.y = -.01;
grid.position.z = ground.position.z = -25;
const trails = [0x66d9ef, 0xf9a857].map(color => {
  const l = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({color}));
  l.frustumCulled = false;
  return l;
});
scene.add(grid, ground, ...trails);

// ---- pose evaluation, the DSP's integer arithmetic at whole samples
const world = new Float32Array(nv * 3), matrix = new Float64Array(12), o = [0, 0, 0];
let weights = [];
function evaluate(clip, t) {
  const i0 = Math.floor(t), f = state.smooth ? t - i0 : 0, i1 = i0 + 1 >= clip.count ? clip.lap : i0 + 1;
  for (let k = 0; k < 12; k++)
    matrix[k] = (clip.matrices[i0 * 12 + k] * (1 - f) + clip.matrices[i1 * 12 + k] * f) / (k < 9 ? 8388607 : 1);
  const p0 = clip.offsets[i0], p1 = clip.offsets[i1];
  const active = weights.map((w, k) => [w, clip.targets[k]]).filter(g => g[0]);
  for (let v = 0; v < nv * 3; v += 3) {
    for (let c = 0; c < 3; c++) {
      let s = base[v + c] + clip.poses[p0 + v + c] * (1 - f) + (f ? clip.poses[p1 + v + c] * f : 0);
      for (const [w, d] of active) s += (d[v + c] * w) >> 12;
      o[c] = s;
    }
    const x = matrix[0] * o[0] + matrix[1] * o[1] + matrix[2] * o[2] + matrix[9];
    const y = matrix[3] * o[0] + matrix[4] * o[1] + matrix[5] * o[2] + matrix[10];
    const z = matrix[6] * o[0] + matrix[7] * o[1] + matrix[8] * o[2] + matrix[11];
    world[v] = x / U;                              // camera -> level -> world
    world[v + 1] = eye - (y * cp + z * sp) / U;
    world[v + 2] = -(-y * sp + z * cp) / U;
  }
  return i0;
}
const pick = test => [...Array(nv).keys()].filter(v => test(base[v * 3], base[v * 3 + 1], base[v * 3 + 2]));
const soles = [pick((x, y) => y > 5900 && x < 0), pick((x, y) => y > 5900 && x > 0)];
const hips = pick((x, y, z) => Math.abs(z + 6144) < 900 && y < 3000), chest = pick((x, y, z) => Math.abs(z + 2800) < 500 && y < 2500);
const mean = (set, k) => set.reduce((m, v) => m + world[v * 3 + k], 0) / set.length;
function buildTrails(clip) {
  const points = [[], []];
  weights = [];
  for (let i = clip.lap; i <= clip.count; i++) {
    evaluate(clip, i === clip.count ? clip.lap : i);
    soles.forEach((s, k) => points[k].push(new THREE.Vector3(mean(s, 0), mean(s, 1), mean(s, 2))));
  }
  points.forEach((p, k) => trails[k].geometry.setFromPoints(p));
}

// ---- run-time gestures: gesture_channel and gesture_ease of trex_m68030.s
let channels = [], seed = (Date.now() ^ 0x2545f491) | 1;   // like the 200 Hz seed: new on each load
const rnd = () => { seed ^= seed << 13; seed ^= seed >>> 17; seed ^= seed << 5; return seed >>> 0; };
let cueNext = 0;
const begin = (c, row, peak, hold) => Object.assign(c, {row, peak, weight: 0, timer: hold, stage: 'attack',
  up: Math.ceil(peak / row[3]), down: Math.ceil(peak / row[6])});
function advance(c, g, rows, cues = [], sample = 0) {
  if (c.stage === 'idle') {
    if (--c.timer > 0) return;
    const r = rnd(), row = rows[(r >>> 16) % rows.length];
    if (row[2] !== g) return;                // another group's: draw again next sample
    const fresh = row.length > 10;           // older exports: no chance, half the peak at least
    if (fresh && (rnd() & 0xffff) >= row[8]) return;
    if (cues.slice(cueNext).some(q => q[0] - sample >= 0 && q[0] - sample < 32 && rows[q[1]][2] === g)) return;
    const least = (row[1] * (fresh ? row[9] : 128)) >> 8;
    begin(c, row, Math.max(1, (((r & 255) * (row[1] - least)) >> 8) + least), ((r & 0xffff) >> 8 & row[5]) + row[4]);
  } else if (c.stage === 'attack') {
    c.weight = Math.min(c.weight + c.up, c.peak);
    if (c.weight === c.peak) c.stage = 'hold';
  } else if (c.stage === 'hold') {
    if (--c.timer <= 0) c.stage = 'release';
  } else {
    c.weight -= c.down;
    if (c.weight <= 0) Object.assign(c, {stage: 'idle', weight: 0, timer: (rnd() & 7) + 3 + c.row[7]});
  }
}
function ease(c) {
  if (!c.weight) return 0;
  const r = Math.floor(c.weight * 4096 / c.peak);
  return (((r * r) >> 12) * (12288 - 2 * r) >> 12) * c.peak >> 12;
}
function gestureStep(clip, sample) {
  weights = [];
  if (!state.gestures) return;
  const rows = clip.gestures, groups = 1 + Math.max(...rows.map(r => r[2]));
  if (channels.length !== groups)
    channels = Array.from({length: groups}, (_, k) => ({stage: 'idle', timer: 4 + 3 * k, weight: 0}));
  weights = clip.targets.map(() => 0);
  const cues = clip.cues || [];
  if (sample === 0) cueNext = 0;             // the walk starts over
  for (; cueNext < cues.length && cues[cueNext][0] === sample; cueNext++)
    begin(channels[rows[cues[cueNext][1]][2]], rows[cues[cueNext][1]], rows[cues[cueNext][1]][1], cues[cueNext][2]);
  channels.forEach((c, g) => {
    advance(c, g, rows, cues, sample);
    if (c.weight) weights[c.row[0]] += clip.eased ? ease(c) : c.weight;
  });
}

// ---- drawing
const focus = new THREE.Vector3(), sky = new THREE.Color(0x46545c);
let lastSample = -1;
const VIEWS = {side: -Math.PI / 2, left: Math.PI / 2, front: 0, back: Math.PI, quarter: .7, top: 0, still: 0};
function viewFrom(name) {   // relative to the animal, so a named view follows the turn
  if (name === 'still') {     // stands at the centre of the lap and only turns
    orbit.position.set(0, 1.7, -25);
    controls.target.set(focus.x, 1.3, focus.z);
    controls.update();
    return;
  }
  const a = Math.atan2(mean(chest, 0) - mean(hips, 0), mean(chest, 2) - mean(hips, 2)) + VIEWS[name];
  const r = name === 'top' ? .1 : 15;
  orbit.position.copy(focus).add(new THREE.Vector3(Math.sin(a) * r, name === 'top' ? 22 : .6, Math.cos(a) * r));
  controls.target.copy(focus);
  controls.update();
}
const cornerNormals = geometry.getAttribute('normal').array;
function faceTints(clip) {
  const l = clip.lights, m = matrix, c = [0, 0, 0];
  for (let k = 0; k < corners.length; k += 3) {
    let r = 0, g = 0;
    for (let j = 0; j < 3; j++) {
      const o = (k + j) * 3, x = cornerNormals[o], y = cornerNormals[o + 1], z = cornerNormals[o + 2];
      for (let i = 0; i < 3; i++) c[i] = m[i * 3] * x + m[i * 3 + 1] * y + m[i * 3 + 2] * z;
      let cr = 0, cg = 0;
      for (let i = 0; i < 9; i += 3) {
        cr += Math.max(0, l[i] * c[0] + l[i + 1] * c[1] + l[i + 2] * c[2]);
        cg += Math.max(0, l[i + 9] * c[0] + l[i + 10] * c[1] + l[i + 11] * c[2]);
      }
      r += Math.min(cr, 1) / 3;
      g += Math.min(cg, 1) / 3;
    }
    const ratio = (r + clip.ambient[0]) / (g + clip.ambient[1]);
    tints.array.fill((ratio >= 1.378) + (ratio >= 1.529) + (ratio >= 1.649), k, k + 3);
  }
  tints.needsUpdate = true;
}
function draw() {
  const clip = clips[state.clip], t = state.t, i = Math.floor(t);
  if (i !== lastSample) {
    // The gestures step once per sample, also over samples a slow frame skipped.
    let s = lastSample < 0 || !state.play ? i - 1 : lastSample, steps = 0;
    do {
      s = s + 1 >= clip.count ? clip.lap : s + 1;
      gestureStep(clip, s);
    } while (s !== i && ++steps < 16);
    lastSample = i;
  }
  evaluate(clip, t);
  for (let k = 0; k < corners.length; k++) {
    const v = corners[k] * 3;
    positions.setXYZ(k, world[v], world[v + 1], world[v + 2]);
  }
  positions.needsUpdate = true;
  uniforms.toCam.value.set(...matrix.subarray(0, 9));
  faceTints(clip);
  const shot = state.view === 'falcon', wide = Math.max(640, Math.floor(canvas.clientWidth * devicePixelRatio));
  const size = shot ? [640, 400] : [wide, Math.floor(wide / 1.477)];
  if (canvas.width !== size[0] || canvas.height !== size[1]) renderer.setSize(...size, false);
  grid.visible = ground.visible = !shot;
  trails.forEach(l => { l.visible = !shot; });
  wire.visible = state.wire;
  if (shot) {
    shadow(clip.shadow[i]);
    scene.background = plate;
    renderer.render(scene, falcon);
  } else {
    const next = new THREE.Vector3(mean(hips, 0), 2.1, mean(hips, 2)), move = next.clone().sub(focus);
    focus.copy(next);
    orbit.fov = state.track === 'still' ? 75 : 40;
    orbit.aspect = size[0] / size[1];
    orbit.updateProjectionMatrix();
    orbit.position.add(move);
    controls.target.add(move);
    if (state.track) viewFrom(state.track); else controls.update();
    scene.background = sky;
    renderer.render(scene, orbit);
  }
  $('#scrub').value = i;
  $('output').value = `${String(i).padStart(3, '0')} / ${clip.count - 1}${i >= clip.lap ? ' · lap' : ' · approach'}`;
  canvas.dataset.frame = i;
}
function setClip(k) {
  state.clip = k;
  state.t = Math.min(state.t, clips[k].count - 1);
  $('#scrub').max = clips[k].count - 1;
  lastSample = -1;
  channels = [];
  cueNext = 0;
  buildTrails(clips[k]);
  light(clips[k]);
  uniforms.atlas.value = atlases[k];
  sync();
  draw();
}
function setView(v) {
  state.view = v;
  state.track = v === 'falcon' ? null : v;
  controls.enabled = v !== 'falcon';
  sync();
  draw();
}
controls.addEventListener('start', () => { state.track = null; });
function sync() {
  $('#play').textContent = state.play ? 'Pause' : 'Play';
  for (const [key, id] of [['clip', '#clips'], ['view', '#views'], ['fps', '#rates']])
    document.querySelectorAll(id + ' button').forEach(b => b.setAttribute('aria-pressed', String(state[key]) === b.value));
  for (const k of ['smooth', 'gestures', 'wire']) $('#' + k).checked = state[k];
}
const buttons = (id, list, fn) => list.forEach(([value, text]) => {
  const b = document.createElement('button');
  b.type = 'button';
  b.value = value;
  b.textContent = text;
  b.onclick = () => fn(value);
  $(id).append(b);
});
buttons('#clips', clips.map((c, i) => [i, c.label]), setClip);
buttons('#views', [['falcon', 'Falcon shot'], ['side', 'Right'], ['left', 'Left'], ['front', 'Front'], ['back', 'Back'],
  ['quarter', 'Three-quarter'], ['top', 'Top'], ['still', 'Standing in the circle']], setView);
buttons('#rates', [['falcon', 'Falcon: real pace, about 2 frames a second'], [4, '4 fps, real walking pace'], [12, '12 fps']], v => { state.fps = v; sync(); });
$('#play').onclick = () => { state.play = !state.play; sync(); };
function seek(t) {
  state.play = false;
  state.t = Math.max(0, Math.min(clips[state.clip].count - 1, t));
  sync();
  draw();
}
$('#scrub').oninput = e => seek(+e.target.value);
for (const k of ['smooth', 'gestures', 'wire'])
  $('#' + k).onchange = e => { state[k] = e.target.checked; channels = []; lastSample = -1; draw(); };
addEventListener('keydown', e => {
  const d = {ArrowLeft: -1, ArrowRight: 1}[e.key];
  if (d && e.target.id !== 'scrub') seek(Math.floor(state.t) + d);
});

const atlases = await Promise.all(data.atlases.map(async src => {
  const a = near(await new THREE.TextureLoader().loadAsync(src));
  a.flipY = false;
  return a;
}));
if (q.has('t')) { state.t = +q.get('t'); state.play = false; }
if (q.get('gestures') === '0') state.gestures = false;
setClip(q.has('clip') ? +q.get('clip') : clips.length - 1);
setView(q.get('view') || 'falcon');
// For automated checks: draw one exact sample and return the picture.
window.trail = {seed: v => { seed = v; channels = []; }, force: w => { weights = w; lastSample = Math.floor(state.t); draw(); return canvas.toDataURL('image/png'); },
  weights: () => weights, state, clips, world: () => Array.from(world),
  show(clip, t, view, gestures = false) {
    Object.assign(state, {play: false, gestures, smooth: false, t});
    channels = [];
    lastSample = -1;
    if (clip !== state.clip) setClip(clip);
    if (view !== state.view) setView(view);
    sync();
    draw();
    return canvas.toDataURL('image/png');
  }};
const FALCON_FRAME_MS = 440;   // Hatari, paced viewing pace (OPTIMIZATION.md 6.6m)
let previous = performance.now(), shown = 0;
renderer.setAnimationLoop(now => {
  const dt = Math.min(Math.max(0, now - previous), 250) / 1000;   // the first rAF stamp can precede "previous"
  previous = now;
  if (!state.play || document.hidden) return;
  const c = clips[state.clip], before = Math.floor(state.t);
  // "Falcon": the walk follows the clock at 4 samples a second, and a new
  // picture appears as often as the Falcon renders one (trail_advance).
  const paced = state.fps === 'falcon';
  state.t += dt * (paced ? 4 : state.fps);
  if (state.t >= c.count) state.t = c.lap + (state.t - c.count) % (c.count - c.lap);
  if (paced) {
    if (now - shown < FALCON_FRAME_MS) return;
    shown = now;
    draw();
  } else if (state.smooth || before !== Math.floor(state.t)) draw();
});
document.body.dataset.ready = '1';
