# Afterglow

Open the local standalone player at `blender/swbf/patrol/afterglow.html`. It embeds Three.js and the Falcon scene data and works offline. Use the slider to inspect any pose. Game-derived files stay in the ignored `blender/swbf/` directory.

## Rebuild

Run these commands from the repository root. Inputs are the installed 2015 game, the existing headless FrostyLods installation, the Falcon-adapted local Battlefront mesh at `blender/swbf/atat/atat_scene.blend`, and `TREX/textures/atat_glacier.png`. Python needs NumPy, SciPy and Pillow. Blender needs NumPy and Pillow.

```powershell
./three-patrol/extract.ps1
python three-patrol/decode_walk.py
$blender = 'C:/msys64/ucrt64/bin/blender.exe'
$out = 'blender/swbf/patrol'
& $blender -b blender/swbf/atat/atat_scene.blend --python-exit-code 1 --python three-patrol/build_scene.py
& $blender -b "$out/afterglow.blend" --python-exit-code 1 --python tools/blender_export_model.py -- ATAT "$out/model"
& $blender -b "$out/afterglow.blend" --python-exit-code 1 --python tools/blender_export_falcon.py -- "$out/model" "$out/model/backdrop_640x400.bin" ATAT
python three-patrol/pack_web.py
npm.cmd ci --prefix three-patrol
npm.cmd run build --prefix three-patrol
```

The Falcon target is `make MODEL_DIR=./blender/swbf/patrol/model trex_m68030_hires_backdrop_run`. Keep its executable and TREXBGND.LOD together. The browser uses the exported geometry, poses, lens, palette, lighting, shadow spans and backdrop. WebGL uses depth testing and perspective-correct texturing.

## Motion

The Arctic level bank supplies the controller, rig and channel layouts. The Walker Assault bank supplies the matching raw clip. The original times, quaternion rotations, translations, rest channels, 113-joint hierarchy and controller metadata are in `C_ATAT_Stand_Walk_FWD.json`. The scene samples 101 keys at 107 evenly spaced times over 400 controller ticks at 30 Hz. It removes 8.5 metres of forward travel for the tracking shot. Composite part IDs come from Frosty's FBX export. Their assignments to named skeleton joints are a retarget for LOD5.

The big-endian section layout is documented in [AssetBankPlugin](https://github.com/marv7000/AssetBankPlugin). The dynamic and constant channel separation can also be compared with the [Battlefront II raw decoder](https://github.com/luckeyfaraday/swbf2-browser-reconstruction/blob/992620a7a04e293a2f7e25d4911314476c6ae2bb/tools/characters/decode-animation.py). The 2015 reader here consumes the earlier REFL/DATA format.
