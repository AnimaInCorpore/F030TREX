import {build} from 'esbuild';
import {readFile, writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';

const out = new URL('../../blender/swbf/whiteout/', import.meta.url);
const bundle = await build({
  entryPoints:[fileURLToPath(new URL('scene.js', import.meta.url))],
  bundle:true, write:false, minify:true, legalComments:'inline'
});
const base64 = async path => (await readFile(new URL(path, out))).toString('base64');
const html = `<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Whiteout | Hoth</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#060a0e;color:#eef6fa;font:14px system-ui;overflow:hidden}
main{width:min(100vw,177.7778vh);aspect-ratio:16/9;position:absolute;inset:0;margin:auto}
canvas{display:block;width:100%;height:100%;touch-action:none}
nav{display:flex;align-items:center;gap:14px;padding:48px 3% 3%;background:linear-gradient(transparent,#040910ca);position:absolute;inset:auto 0 0;transition:opacity .4s}
.hide nav:not(:focus-within){opacity:0;pointer-events:none}
button{color:inherit;background:transparent;border:none;cursor:pointer;font:inherit;padding:5px}
input{flex:1;min-width:0;accent-color:#f5ece0;cursor:pointer}
output{font-variant-numeric:tabular-nums}
b{letter-spacing:.24em;font-size:12px}
#status{position:absolute;inset:46% 0 auto;text-align:center}
@media(max-width:600px){b{display:none}nav{gap:4px}}
</style>
<main><canvas aria-label="Two Imperial walkers crossing a glacier on Hoth"></canvas>
<div id="status">Loading the glacier…</div>
<nav aria-label="Playback"><b>WHITEOUT</b><button id="play">Pause</button>
<input aria-label="Time" type="range" min="0" max="1" step=".0001" value="0">
<output></output><button id="full">Fullscreen</button></nav></main>
<script type="application/octet-stream" id="model">${await base64('walker.glb')}</script>
<script type="application/octet-stream" id="sky">${await base64('../../../TREX/textures/atat_glacier.png')}</script>
<script>${bundle.outputFiles[0].text.replaceAll('</script','<\\/script')}</script></html>`;
await writeFile(new URL('Whiteout.html', out), html);
