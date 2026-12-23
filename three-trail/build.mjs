// Usage: node build.mjs <web.json> <out.html>
import {build} from 'esbuild';
import {readFile, writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';

const [json, out] = process.argv.slice(2);
const result = await build({entryPoints: [fileURLToPath(new URL('player.js', import.meta.url))], bundle: true,
  minify: true, write: false, format: 'esm', target: 'es2022', legalComments: 'inline'});
const clip = await readFile(json, 'utf8');
await writeFile(out, `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>F030TREX trail</title>
<style>*{box-sizing:border-box}body{margin:0;background:#14181a;color:#e3e1d8;font:14px/1.4 system-ui,sans-serif}main{max-width:1060px;margin:auto;padding:16px}h1{font-size:18px;margin:0 0 10px}canvas{display:block;width:100%;aspect-ratio:1.477;background:#222;image-rendering:pixelated;touch-action:none}.row{display:flex;flex-wrap:wrap;gap:6px 18px;margin-top:10px;align-items:center}.row div{display:flex;flex-wrap:wrap;gap:4px}button{font:inherit;color:inherit;background:#2a3236;border:1px solid #485359;border-radius:4px;padding:5px 11px;cursor:pointer}button[aria-pressed=true]{background:#8f5c25;border-color:#b98146;color:#fff}input[type=range]{flex:1;min-width:140px;accent-color:#c98a48}label{display:flex;gap:5px;align-items:center}output{font-variant-numeric:tabular-nums;white-space:nowrap}</style>
<main><h1>F030TREX trail, replayed from the exported Falcon files</h1><canvas width="640" height="400" aria-label="T-Rex walking a circle on a jungle trail"></canvas>
<div class="row"><button type="button" id="play">Play</button><input type="range" id="scrub" min="0" value="0" step="1" aria-label="Sample"><output></output></div>
<div class="row"><div id="clips"></div><div id="views"></div></div>
<div class="row"><div id="rates"></div><label><input type="checkbox" id="smooth">Interpolate between samples</label><label><input type="checkbox" id="gestures">Random head gestures</label><label><input type="checkbox" id="wire">Wireframe</label></div></main>
<script type="application/json" id="clip">${clip}</script><script type="module">${result.outputFiles[0].text.replaceAll('</script', '<\\/script')}</script></html>`);
