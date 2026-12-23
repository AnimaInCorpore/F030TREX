# Trail viewer

Plays the dinosaur trail in the browser from the files the Falcon reads
(`TREX/model/backdrop_*`). "Falcon shot" renders 640x400 with the DSP's lighting
and the host's colour arithmetic; the other views follow the animal over a
metre grid, with each foot's path drawn. Arrow keys step through the samples.

```powershell
npm.cmd ci --prefix three-trail
python three-trail/pack_web.py blender/trail/web.json Trail=TREX/model
npm.cmd run build --prefix three-trail
```

Open `blender/trail/index.html`; it works offline. To compare versions,
give `pack_web.py` several `label=directory` pairs, each directory an export of
`tools/blender_export_falcon.py` beside a copy of `trex.tmd`.

The viewer uses a depth buffer and perspective-correct texturing, unlike the
Falcon.
