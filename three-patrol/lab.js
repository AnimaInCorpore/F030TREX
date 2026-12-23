// AT-AT mesh lab: every walker variant drawn the way the Falcon draws it at
// 256x224, next to the game's LOD2 as the reference, with image metrics.
import * as THREE from 'three';

const W = 256, H = 224, SS = 4;               // reference supersampling
const $ = s => document.querySelector(s);

async function json(url) { const r = await fetch(url); if (!r.ok) throw new Error(url + ' ' + r.status); return r.json(); }

function view(blob, a) {
  const T = {int16: Int16Array, uint16: Uint16Array, uint32: Uint32Array, float32: Float32Array, uint8: Uint8Array}[a.type];
  return new T(blob, a.offset, a.count);
}

async function loadVariant(meta, loader) {
  const blob = await (await fetch(meta.bin)).arrayBuffer();
  const get = k => view(blob, meta.arrays[k]);
  const pages = await Promise.all(meta.pages.map(p => loader.loadAsync(p)));
  const reference = meta.stats.source === 'blender';
  for (const t of pages) {
    t.flipY = false;
    t.colorSpace = THREE.NoColorSpace;
    t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping;
    if (reference) { t.minFilter = THREE.LinearMipmapLinearFilter; t.magFilter = THREE.LinearFilter; t.generateMipmaps = true; t.anisotropy = 8; }
    else { t.minFilter = t.magFilter = THREE.NearestFilter; t.generateMipmaps = false; }
    t.needsUpdate = true;
  }
  const v = {meta, reference, base: get('base'), poses: get('poses'), matrix: get('matrix'),
    translation: get('translation'), pose: get('pose'), corners: get('corners'),
    normals: get('normals'), uv: get('uv'), page: get('page'), pages};
  // Corners sorted by page, one draw group per page.
  const T = meta.triangles, order = [...Array(T).keys()].sort((a, b) => v.page[a] - v.page[b]);
  const n = T * 3;
  v.corner = new Uint32Array(n); v.cornerNormal = new Float32Array(n * 3);
  const uv = new Float32Array(n * 2);
  order.forEach((f, k) => {
    for (let c = 0; c < 3; c++) {
      const i = f * 3 + c, o = k * 3 + c;
      v.corner[o] = v.corners[i];
      v.cornerNormal.set(v.normals.subarray(i * 3, i * 3 + 3), o * 3);
      uv[o * 2] = v.uv[i * 2]; uv[o * 2 + 1] = v.uv[i * 2 + 1];
    }
  });
  const g = new THREE.BufferGeometry();
  v.position = new THREE.BufferAttribute(new Float32Array(n * 3), 3);
  v.gain = new THREE.BufferAttribute(new Float32Array(n * 3), 3);
  g.setAttribute('position', v.position);
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  g.setAttribute('gain', v.gain);
  let start = 0;
  for (let p = 0; p < pages.length; p++) {
    const count = order.filter(f => v.page[f] === p).length * 3;
    g.addGroup(start, count, p); start += count;
  }
  v.materials = pages.map(atlas => new THREE.ShaderMaterial({
    uniforms: {atlas: {value: atlas}, quantise: {value: reference ? 0 : 1}},
    vertexShader: `attribute vec3 gain; varying vec2 st; varying vec3 light;
      void main(){ st=uv; light=gain; gl_Position=projectionMatrix*vec4(position,1.); }`,
    // The Falcon: 5-bit texels times the shade gain, floored, as the player does.
    fragmentShader: `uniform sampler2D atlas; uniform float quantise; varying vec2 st; varying vec3 light;
      void main(){ bool q=quantise>.5; vec3 c=texture2D(atlas,st).rgb*31.; vec3 texel=q?floor(c+.5):c;
        vec3 s=texel*light; if(q)s=floor(s); s=clamp(s,min(texel,vec3(1.)),vec3(31.));
        gl_FragColor=vec4(s*(q?vec3(1./31.,2./63.,1./31.):vec3(1./31.)),1.); }`,
  }));
  v.wire = new THREE.MeshBasicMaterial({color: 0xffd28a, wireframe: true});
  if (meta.arrays.region) {
    // One-hot region colours (red: rest, green: head, blue: body) for the per-part scores.
    const region = get('region'), rgb = new Float32Array(n * 3);
    order.forEach((f, k) => { for (let c = 0; c < 3; c++) rgb[(k * 3 + c) * 3 + [0, 1, 2][region[f * 3 + c]]] = 1; });
    g.setAttribute('color', new THREE.BufferAttribute(rgb, 3));
    v.regions = new THREE.MeshBasicMaterial({vertexColors: true});
  }
  v.mesh = new THREE.Mesh(g, v.materials);
  v.mesh.frustumCulled = false;
  return v;
}

function pose(v, scene, sample) {
  const V = v.meta.vertices, p = v.pose[sample], M = v.matrix.subarray(sample * 9, sample * 9 + 9);
  const t = v.translation.subarray(sample * 3, sample * 3 + 3), k = 1 / scene.units_per_metre;
  const pos = v.position.array, gain = v.gain.array, L = scene.red_lights, ramp = scene.ramp;
  const off = p * V * 3;
  for (let o = 0; o < v.corner.length; o++) {
    const i = v.corner[o] * 3;
    const x = v.base[i] + v.poses[off + i], y = v.base[i + 1] + v.poses[off + i + 1], z = v.base[i + 2] + v.poses[off + i + 2];
    // PS1 camera (x right, y down, z ahead) -> three (y up, looking down -z).
    pos[o * 3] = (M[0] * x + M[1] * y + M[2] * z + t[0]) * k;
    pos[o * 3 + 1] = -(M[3] * x + M[4] * y + M[5] * z + t[1]) * k;
    pos[o * 3 + 2] = -(M[6] * x + M[7] * y + M[8] * z + t[2]) * k;
    const a = v.cornerNormal[o * 3], b = v.cornerNormal[o * 3 + 1], c = v.cornerNormal[o * 3 + 2];
    const nx = M[0] * a + M[1] * b + M[2] * c, ny = M[3] * a + M[4] * b + M[5] * c, nz = M[6] * a + M[7] * b + M[8] * c;
    let s = 0;
    for (let j = 0; j < 3; j++) s += Math.max(0, nx * L[j * 3] + ny * L[j * 3 + 1] + nz * L[j * 3 + 2]);
    const row = ramp[Math.min(15, Math.floor(Math.min(1, s) * 16))];
    gain[o * 3] = row[0] / 64 * 1.5; gain[o * 3 + 1] = row[1] / 64 * 1.5; gain[o * 3 + 2] = row[2] / 64 * 1.5;
  }
  v.position.needsUpdate = v.gain.needsUpdate = true;
}

function camera(scene, zoom, centre) {
  const cam = new THREE.PerspectiveCamera();
  const fx = scene.fx, fy = scene.fy, cx = W / 2, cy = scene.cy;
  const [px, py] = centre || [cx, cy];
  const hw = cx / zoom, hh = cy / zoom, hb = (H - cy) / zoom;
  const near = 0.05;                            // the bounds are at distance 1, scaled to the near plane
  cam.projectionMatrix.makePerspective(near * (px - cx - hw) / fx, near * (px - cx + hw) / fx,
    near * (cy - py + hh) / fy, near * (cy - py - hb) / fy, near, 1000);
  cam.projectionMatrixInverse.copy(cam.projectionMatrix).invert();
  return cam;
}

// Shared renderer and targets; pixels come back for the panels and the metrics.
const renderer = new THREE.WebGLRenderer({antialias: false, preserveDrawingBuffer: true, alpha: true});
renderer.setClearColor(0x000000, 0);
const targets = {};
function target(w, h) {
  const key = w + 'x' + h;
  return targets[key] ||= new THREE.WebGLRenderTarget(w, h, {type: THREE.UnsignedByteType, depthBuffer: true});
}

// RGBA (premultiplied, 0..1 floats, top row first) of one variant at one sample.
function draw(v, scene, sample, cam, scale, wire) {
  const w = W * scale, h = H * scale, rt = target(w, h);
  pose(v, scene, sample);
  const s = new THREE.Scene();
  v.mesh.material = wire === 'regions' ? v.regions : wire ? v.wire : v.materials;
  s.add(v.mesh);
  renderer.setRenderTarget(rt);
  renderer.clear();
  renderer.render(s, cam);
  const raw = new Uint8Array(w * h * 4);
  renderer.readRenderTargetPixels(rt, 0, 0, w, h, raw);
  renderer.setRenderTarget(null);
  s.remove(v.mesh);
  const out = new Float32Array(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const i = ((h - 1 - y) * w + x) * 4, o = (y * w + x) * 4, a = raw[i + 3] / 255;
    out[o] = raw[i] / 255 * a; out[o + 1] = raw[i + 1] / 255 * a; out[o + 2] = raw[i + 2] / 255 * a; out[o + 3] = a;
  }
  return {w, h, px: out};
}

function downsample(img, f) {
  const w = img.w / f, h = img.h / f, out = new Float32Array(w * h * 4);
  for (let y = 0; y < img.h; y++) for (let x = 0; x < img.w; x++) {
    const i = (y * img.w + x) * 4, o = ((y / f | 0) * w + (x / f | 0)) * 4;
    for (let c = 0; c < 4; c++) out[o + c] += img.px[i + c] / (f * f);
  }
  return {w, h, px: out};
}

function composite(img, plate) {
  const rgb = new Float32Array(img.w * img.h * 3);
  for (let i = 0, n = img.w * img.h; i < n; i++) {
    const a = img.px[i * 4 + 3];
    for (let c = 0; c < 3; c++) rgb[i * 3 + c] = img.px[i * 4 + c] + (1 - a) * (plate ? plate[i * 3 + c] : 0.07);
  }
  return rgb;
}

function lab(r, g, b) {
  const lin = c => c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  const R = lin(r), G = lin(g), B = lin(b);
  const f = t => t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116;
  const X = f((0.4124 * R + 0.3576 * G + 0.1805 * B) / 0.9505), Y = f(0.2126 * R + 0.7152 * G + 0.0722 * B),
    Z = f((0.0193 * R + 0.1192 * G + 0.9505 * B) / 1.089);
  return [116 * Y - 16, 500 * (X - Y), 200 * (Y - Z)];
}

// The reference's part under each pixel: 0 rest, 1 head, 2 body, -1 none.
function regionMap(img) {
  const out = new Int8Array(W * H).fill(-1);
  for (let i = 0; i < W * H; i++) {
    const a = img.px[i * 4 + 3];
    if (a < 0.5) continue;
    let best = 0;
    for (let c = 1; c < 3; c++) if (img.px[i * 4 + c] > img.px[i * 4 + best]) best = c;
    out[i] = best;
  }
  return out;
}

// Silhouette IoU against the reference's half-covered pixels, and mean CIE76
// colour difference over the union of both silhouettes; per part over the
// reference's pixels of that part.
function score(ref, refRGB, img, rgb, regions) {
  let inter = 0, union = 0, de = 0;
  const worst = new Float32Array(W * H), part = [0, 0, 0], count = [0, 0, 0];
  for (let i = 0; i < W * H; i++) {
    const a = ref.px[i * 4 + 3] >= 0.5, b = img.px[i * 4 + 3] >= 0.5;
    if (a && b) inter++;
    if (a || b) {
      union++;
      const p = lab(refRGB[i * 3], refRGB[i * 3 + 1], refRGB[i * 3 + 2]), q = lab(rgb[i * 3], rgb[i * 3 + 1], rgb[i * 3 + 2]);
      const d = Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);
      de += d; worst[i] = d;
      if (regions && regions[i] >= 0) { part[regions[i]] += d; count[regions[i]]++; }
    }
  }
  return {iou: inter / union, de: de / union, map: worst, head: part[1] / count[1], body: part[2] / count[2], rest: part[0] / count[0]};
}

function paint(canvas, rgb, w, h) {
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext('2d'), im = ctx.createImageData(w, h);
  for (let i = 0; i < w * h; i++) {
    for (let c = 0; c < 3; c++) im.data[i * 4 + c] = Math.round(Math.min(1, Math.max(0, rgb[i * 3 + c])) * 255);
    im.data[i * 4 + 3] = 255;
  }
  ctx.putImageData(im, 0, 0);
}

function heat(map) {
  const rgb = new Float32Array(W * H * 3);
  for (let i = 0; i < W * H; i++) {
    const t = Math.min(1, map[i] / 40);   // 40 dE is full scale
    rgb[i * 3] = t; rgb[i * 3 + 1] = t * t * 0.8; rgb[i * 3 + 2] = 0.15 * (1 - t);
  }
  return rgb;
}

async function start() {
  const scene = await json('scene.json');
  const index = await json('variants.json');
  const loader = new THREE.TextureLoader();
  const plateTex = await loader.loadAsync(scene.plate);
  const plateCanvas = document.createElement('canvas');
  plateCanvas.width = W; plateCanvas.height = H;
  const pctx = plateCanvas.getContext('2d');
  pctx.drawImage(plateTex.image, 0, 0);
  const pd = pctx.getImageData(0, 0, W, H).data, plate = new Float32Array(W * H * 3);
  for (let i = 0; i < W * H; i++) for (let c = 0; c < 3; c++) plate[i * 3 + c] = pd[i * 4 + c] / 255;

  const metas = index.variants.filter(m => !m.name.startsWith('check_'));
  metas.sort((a, b) => (b.stats.source === 'blender') - (a.stats.source === 'blender') || (a.order ?? 50) - (b.order ?? 50));
  const variants = [];
  for (const m of metas) variants.push(await loadVariant(m, loader));
  const ref = variants.find(v => v.reference);
  // The ceiling: the reference geometry through the Falcon's own atlas page
  // (LOD2 shares LOD4's texture space), quantised and one sample per pixel.
  const falconPage = metas.find(m => m.name === 'current');
  if (falconPage) {
    const ceiling = await loadVariant({...ref.meta, name: 'ceiling', order: 1,
      label: 'Game LOD2 through the Falcon atlas page (ceiling, not deployable)',
      pages: [falconPage.pages[0]], stats: {source: 'ceiling'}}, loader);
    variants.splice(1, 0, ceiling);
  }
  const samples = ref.meta.samples;

  const grid = $('#grid');
  for (const v of variants) {
    const fig = document.createElement('figure');
    const pages = v.meta.pages.length;
    fig.innerHTML = `<figcaption><b></b><span>${v.meta.triangles.toLocaleString()} tri · ${v.meta.vertices.toLocaleString()} vert · ${pages} page${pages > 1 ? 's' : ''}</span></figcaption>
      <canvas></canvas><div class="live"></div>`;
    fig.querySelector('b').textContent = v.meta.label;
    if (v.reference) fig.classList.add('ref');
    grid.append(fig);
    v.canvas = fig.querySelector('canvas'); v.live = fig.querySelector('.live');
  }

  const state = {sample: 0, zoom: 1, focus: 'walker', mode: 'image', wire: false, backdrop: true, playing: false};
  const slider = $('#sample'), clock = $('#clock');
  slider.max = samples - 1;

  const regionOf = ref.regions ? ref.mesh.geometry.getAttribute('color').array : null;
  function walkerCentre(sample) {
    // Projected centre of the reference's box (or of one part's), in 256x224 pixels.
    pose(ref, scene, sample);
    const part = {head: 1, body: 2}[state.focus];
    const p = ref.position.array, lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
    for (let i = 0; i < p.length; i += 3) {
      if (part && regionOf && regionOf[i + part] !== 1) continue;
      for (let c = 0; c < 3; c++) { lo[c] = Math.min(lo[c], p[i + c]); hi[c] = Math.max(hi[c], p[i + c]); }
    }
    const m = lo.map((l, c) => (l + hi[c]) / 2);
    return [W / 2 + scene.fx * m[0] / -m[2], scene.cy - scene.fy * m[1] / -m[2]];
  }

  function render() {
    const s = state.sample, z = state.zoom;
    const cam = camera(scene, z, z > 1 ? walkerCentre(s) : null);
    const scale = z > 1 ? 3 : 1;                 // close-ups: inspection resolution
    const bg = state.backdrop && z === 1 ? plate : null;
    const refImg = z > 1 ? draw(ref, scene, s, cam, scale, state.wire) : downsample(draw(ref, scene, s, cam, SS, false), SS);
    const refRGB = composite(refImg, bg);
    const regions = z === 1 && ref.regions ? regionMap(downsample(draw(ref, scene, s, cam, SS, 'regions'), SS)) : null;
    for (const v of variants) {
      let img = v.reference ? refImg : draw(v, scene, s, cam, scale, state.wire), rgb = v.reference ? refRGB : composite(img, bg);
      if (!v.reference && z === 1) {
        const sc = score(refImg, refRGB, img, rgb, regions);
        v.live.textContent = `this frame: IoU ${(sc.iou * 100).toFixed(1)}% · ΔE ${sc.de.toFixed(1)} (head ${sc.head.toFixed(1)}, body ${sc.body.toFixed(1)})`;
        if (state.mode === 'diff') rgb = heat(sc.map);
      } else v.live.textContent = v.reference ? 'reference: supersampled 4×4, full atlas, unquantised' : '';
      paint(v.canvas, rgb, img.w, img.h);
    }
    slider.value = s;
    clock.value = `sample ${s + 1} / ${samples}`;
  }

  async function scoreAll() {
    const button = $('#score'), body = $('#table tbody');
    button.disabled = true;
    const cam = camera(scene, 1, null), step = Number($('#step').value);
    const sums = new Map(variants.filter(v => !v.reference).map(v => [v, {iou: 0, de: 0, worst: 0, head: 0, body: 0, rest: 0, n: 0}]));
    for (let s = 0; s < samples; s += step) {
      const refImg = downsample(draw(ref, scene, s, cam, SS, false), SS), refRGB = composite(refImg, plate);
      const regions = ref.regions ? regionMap(downsample(draw(ref, scene, s, cam, SS, 'regions'), SS)) : null;
      for (const [v, acc] of sums) {
        const img = draw(v, scene, s, cam, 1, false), sc = score(refImg, refRGB, img, composite(img, plate), regions);
        acc.iou += sc.iou; acc.de += sc.de; acc.worst = Math.max(acc.worst, sc.de); acc.n++;
        acc.head += sc.head; acc.body += sc.body; acc.rest += sc.rest;
      }
      button.textContent = `Scoring… ${Math.min(samples, s + step)} / ${samples}`;
      await new Promise(r => setTimeout(r));
    }
    const rows = [...sums].map(([v, a]) => ({v, iou: a.iou / a.n, de: a.de / a.n, worst: a.worst, n: a.n,
      head: a.head / a.n, body: a.body / a.n, rest: a.rest / a.n}));
    const deployable = rows.filter(r => r.v.meta.stats.source !== 'ceiling');
    const best = k => Math.min(...deployable.map(r => r[k])), bestIoU = Math.max(...deployable.map(r => r.iou));
    body.innerHTML = '';
    const cell = (r, k, text) => `<td${r.v.meta.stats.source !== 'ceiling' && r[k] === (k === 'iou' ? bestIoU : best(k)) ? ' class="best"' : ''}>${text}</td>`;
    for (const r of rows.sort((a, b) => a.de - b.de)) {
      const tr = document.createElement('tr');
      if (r.v.meta.stats.source === 'ceiling') tr.className = 'ceiling';
      tr.innerHTML = `<td></td><td>${r.v.meta.triangles.toLocaleString()}</td><td>${r.v.meta.pages.length}</td>
        ${cell(r, 'iou', (r.iou * 100).toFixed(2) + '%')}${cell(r, 'de', r.de.toFixed(2))}${cell(r, 'head', r.head.toFixed(2))}${cell(r, 'body', r.body.toFixed(2))}${cell(r, 'rest', r.rest.toFixed(2))}<td>${r.worst.toFixed(2)}</td>`;
      tr.querySelector('td').textContent = r.v.meta.label;
      body.append(tr);
    }
    window.labScores = rows.map(r => ({name: r.v.meta.name, triangles: r.v.meta.triangles, pages: r.v.meta.pages.length,
      iou: +(r.iou * 100).toFixed(2), de: +r.de.toFixed(2), head: +r.head.toFixed(2), body: +r.body.toFixed(2),
      rest: +r.rest.toFixed(2), worst: +r.worst.toFixed(2), frames: r.n}));
    $('#scored').textContent = `${rows[0].n} samples, every ${step}${step === 1 ? 'st' : 'th'} of ${samples}`;
    button.textContent = 'Score again'; button.disabled = false;
    render();
  }

  slider.oninput = () => { state.playing = false; sync(); state.sample = +slider.value; render(); };
  const play = $('#play');
  function sync() { play.textContent = state.playing ? 'Pause' : 'Play'; }
  play.onclick = () => { state.playing = !state.playing; sync(); };
  for (const input of document.querySelectorAll('[name=zoom]')) input.onchange = () => {
    const [zoom, focus] = input.value.split(':');
    state.zoom = +zoom; state.focus = focus || 'walker'; render();
  };
  for (const input of document.querySelectorAll('[name=mode]')) input.onchange = () => { state.mode = input.value; render(); };
  $('#wire').onchange = e => { state.wire = e.target.checked; render(); };
  $('#backdrop').onchange = e => { state.backdrop = e.target.checked; render(); };
  $('#score').onclick = scoreAll;
  let last = 0;
  (function tick(now) {
    if (state.playing && now - last > 1000 / 8) { last = now; state.sample = (state.sample + 1) % samples; render(); }
    requestAnimationFrame(tick);
  })(0);
  window.lab = {state, render, scoreAll, variants};
  render();
  document.body.dataset.ready = '1';
  scoreAll();
}
start().catch(e => { $('#clock').value = e.message; console.error(e); });
