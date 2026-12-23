// Bundle the mesh lab into the ignored blender/swbf/patrol/lab/ (game-derived data).
import {build} from 'esbuild';
import {writeFile} from 'node:fs/promises';
const out = new URL('../blender/swbf/patrol/lab/', import.meta.url);
const path = url => url.pathname.replace(/^\/(?=[A-Z]:)/, '');
await build({entryPoints: [path(new URL('lab.js', import.meta.url))], bundle: true, minify: true,
  outfile: path(new URL('lab.js', out)), legalComments: 'inline'});
const html = `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AT-AT Mesh Lab</title>
<style>
:root{--bg:#0f151b;--panel:#17212a;--line:#2b3a46;--text:#e6e4dc;--muted:#9fb0bb;--accent:#e0b58d;--good:#9fd6a8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 system-ui,sans-serif}
main{max-width:1500px;margin:0 auto;padding:20px 16px 40px}
header{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px 24px;margin-bottom:14px}
h1{font:600 22px system-ui,sans-serif;margin:0}header p{margin:0;color:var(--muted)}
.bar{display:flex;flex-wrap:wrap;align-items:center;gap:10px 18px;padding:10px 12px;background:var(--panel);border:1px solid var(--line);border-radius:6px;margin-bottom:16px}
.bar input[type=range]{flex:1 1 240px;accent-color:var(--accent)}
button{background:#22323f;color:var(--text);border:1px solid #4b5d69;border-radius:4px;padding:6px 14px;cursor:pointer;font:inherit}
button:disabled{opacity:.6;cursor:progress}
label{color:var(--muted);white-space:nowrap}output{font-variant-numeric:tabular-nums;color:var(--muted)}
fieldset{border:0;margin:0;padding:0;display:flex;gap:10px}
#grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,380px),1fr));gap:14px}
figure{margin:0;background:var(--panel);border:1px solid var(--line);border-radius:6px;padding:10px}
figure.ref{border-color:var(--accent)}
figcaption{display:flex;flex-wrap:wrap;justify-content:space-between;gap:2px 12px;margin-bottom:8px}
figcaption span,.live{color:var(--muted);font-size:12px;font-variant-numeric:tabular-nums}
canvas{display:block;width:100%;height:auto;image-rendering:pixelated;background:#000}
.live{margin-top:6px;min-height:1.4em}
section{margin-top:22px}h2{font:600 16px system-ui,sans-serif;margin:0 0 8px}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;min-width:640px;font-variant-numeric:tabular-nums}
th,td{padding:6px 10px;border-bottom:1px solid var(--line);text-align:right}th:first-child,td:first-child{text-align:left}
th{color:var(--muted);font-weight:500}td.best{color:var(--good);font-weight:600}tr.ceiling td{color:var(--muted);font-style:italic}
.note{color:var(--muted);font-size:12px;max-width:900px}
</style>
<main>
<header><h1>AT-AT mesh lab</h1><p>Every walker variant as the Falcon draws it at 256×224, against the game's LOD2.</p></header>
<div class="bar">
<button id="play" type="button">Play</button>
<input id="sample" type="range" min="0" value="0" aria-label="Walk sample">
<output id="clock">Loading…</output>
<fieldset><label><input type="radio" name="zoom" value="1" checked> Falcon camera</label><label><input type="radio" name="zoom" value="2"> Walker ×2</label><label><input type="radio" name="zoom" value="2.5:body"> Body ×2.5</label><label><input type="radio" name="zoom" value="5:head"> Head ×5</label></fieldset>
<fieldset><label><input type="radio" name="mode" value="image" checked> Image</label><label><input type="radio" name="mode" value="diff"> Difference</label></fieldset>
<label><input type="checkbox" id="wire"> Wireframe</label>
<label><input type="checkbox" id="backdrop" checked> Backdrop</label>
</div>
<div id="grid"></div>
<section><h2>Scores against the reference</h2>
<div class="bar"><button id="score" type="button">Score</button><label>every <select id="step"><option>1</option><option>3</option><option selected>6</option><option>18</option></select>th sample</label><output id="scored"></output></div>
<div class="scroll"><table id="table"><thead><tr><th>Variant</th><th>Triangles</th><th>Pages</th><th>Silhouette IoU</th><th>Mean ΔE</th><th>Head ΔE</th><th>Body ΔE</th><th>Legs etc. ΔE</th><th>Worst frame ΔE</th></tr></thead><tbody></tbody></table></div>
<p class="note">Same camera, lights and shade ramp for all. Candidates: nearest-texel CLUT pages, 5-bit texels, one 256×224 sample per pixel, as the Falcon export. Reference: the game's LOD2 (cleaned and rigged like the candidates), its 512×512 atlas, 4×4 supersampled. IoU counts the reference's half-covered pixels; ΔE is CIE76 over the union of both silhouettes, backdrop included; the part columns average over the reference's own pixels of that part. Green: best deployable value.</p>
</section>
</main>
<script src="lab.js"></script></html>`;
await writeFile(new URL('index.html', out), html);
