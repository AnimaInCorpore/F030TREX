import {build} from 'esbuild';
import {readFile,writeFile} from 'node:fs/promises';
const out=new URL('../blender/swbf/patrol/',import.meta.url);
const result=await build({entryPoints:[new URL('player.js',import.meta.url).pathname.replace(/^\/(?=[A-Z]:)/,'')],bundle:true,minify:true,write:false,legalComments:'inline'});
const clip=await readFile(new URL('web.json',out),'utf8');
const html=`<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Afterglow · Hoth patrol</title>
<style>*{box-sizing:border-box}body{margin:0;background:#111a22;color:#e5e4dd;font-family:system-ui,sans-serif;min-height:100svh;display:grid;place-items:center}main{width:min(100%,1060px);padding:clamp(12px,4vw,48px)}header,footer{display:flex;align-items:baseline;gap:20px}header{justify-content:space-between;margin-bottom:16px}h1{font:normal clamp(28px,4vw,48px) Georgia,serif;letter-spacing:-.04em;margin:0}p,output{color:#b4c1ca;font-size:13px}canvas{display:block;width:100%;height:auto;aspect-ratio:8/5;background:#243341}footer{align-items:center;margin-top:16px}button{background:#21313d;color:#edf0ed;border:1px solid #51616a;border-radius:4px;padding:8px 18px;min-width:75px;cursor:pointer}input{flex:1;min-width:0;accent-color:#e0b58d}output{font-variant-numeric:tabular-nums;white-space:nowrap}@media(max-width:540px){header{display:block}p{margin:.3em 0}footer{gap:8px}}</style>
<main><header><h1>Afterglow</h1><p>Hoth glacier patrol · Battlefront, 2015</p></header><canvas width="640" height="400" aria-label="A single AT-AT walking across a glacier at sunset"></canvas><footer><button type="button">Play</button><input type="range" min="0" value="0" aria-label="Walk cycle frame"><output>Loading scene…</output></footer></main>
<script type="application/json" id="clip">${clip}</script><script>${result.outputFiles[0].text.replaceAll('</script','<\\/script')}</script></html>`;
await writeFile(new URL('afterglow.html',out),html);
