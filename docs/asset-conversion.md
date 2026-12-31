# Mesh sources and Falcon conversion

This is the Windows asset workstation inventory and the handoff to the F030TREX
Blender exporters. The tool outputs are working assets. Keep the source mesh,
material images, rig and conversion settings available until the Falcon scene
has passed its export and render checks.

## Choose a tool

| Need | Local tool and handoff | Workstation check on 2026-11-27 |
| --- | --- | --- |
| Recover a game mesh or identify its LODs | `C:\Arbeit\FrostyToolsuite\release\FrostyEditor\FrostyLods.exe`. Select the Battlefront profile and export the mesh resource and its textures. | Both EA profiles indexed and exported a fresh OBJ and four decodable PNGs after the Samsung T5 became readable again. |
| Generate a mesh from an image | ComfyUI Portable on `F:` runs **TRELLIS.2** and **Hunyuan3D 2**. Use the mesh GLB output. **LATO.2** also has an image-to-OBJ path. | TRELLIS.2 GLB, Hunyuan3D standard, multiview and Turbo GLBs, and LATO.2 OBJ. |
| Run original TRELLIS | `F030MeshLab\run.ps1 trellis`, from TriFlow's TRELLIS submodule. Import the geometry GLB, or keep the Gaussian PLY as an appearance reference. | Standalone GLB with 580,282 faces and PLY with 474,336 Gaussians. |
| Rebuild topology from a source mesh | **LATO.2** targets vertex count. **TriFlow** uses `--face_count`. **MeshAnything V2** and the legacy V1 both accept a source mesh with `--input_type mesh` and export OBJ. | All four produced fresh OBJ meshes. Check the returned counts against the converter after fitting and cleanup. |
| Create a base-color atlas for a prepared mesh | `H:\ComfyUI\run_3d_nodes.bat`, **Hunyuan3D Wrapper**. UV unwrap if needed, render normal and position views, run Paint, bake, inpaint, apply the atlas, then export GLB. Delight can preprocess the reference image. | Single-view and multiview renders, depth, Paint, baking, inpainting, textured GLB, PBR round-trip and nvdiffrast previews. |
| Create view or appearance references | **MV-Adapter** in the 3D profile on `H:` generates multiview images. **TripoSplat** in ComfyUI Portable exports an SPZ. Use these as references or generate a polygon mesh before the Falcon export. | Six MV-Adapter views and a TripoSplat SPZ. |
| Align, reduce, bake and convert the mesh | Blender 5.3 at `C:\msys64\ucrt64\bin\blender.exe`, with Pillow for the model exporter. | The production model exporter accepted a prepared 404-vertex, 800-triangle TriFlow sample. |

ComfyUI Portable starts from `F:\ComfyUI_windows_portable\run_nvidia_gpu.bat`.
It reads the Hunyuan3D checkpoints on `H:` through its model-path config. The
separate 3D profile on `H:` uses PyTorch 2.11.0+cu128 and the native CUDA
rasterizer wheels saved in `H:\ComfyUI\3d-profile\wheels`.

### Battlefront extraction

The Frosty profiles are `starwarsbattlefront` for EA's 2015 game and
`starwarsbattlefrontii` for EA's 2017 game. Their installed game roots are
`I:\Spiele\STAR WARS Battlefront` and `I:\Spiele\STAR WARS Battlefront II`.
First list resources by filter and confirm the desired LOD. The local
headless tool takes the game executable and profile before the operation.

```powershell
$frosty = 'C:\Arbeit\FrostyToolsuite\release\FrostyEditor\FrostyLods.exe'
$game = 'I:\Spiele\STAR WARS Battlefront\starwarsbattlefront.exe'
& $frosty $game starwarsbattlefront atat "$env:TEMP/battlefront-atat.tsv"
& $frosty $game starwarsbattlefront --export "$env:TEMP/battlefront-export" 'mesh/resource/path'
```

Substitute a resource name from the TSV. `--export-geo` saves
only OBJ geometry, and `--textures` searches and exports textures separately.
The project-specific Battlefront extraction entry point and local inputs
are recorded in `three-patrol/README.md`, which stays local and untracked
because its scripts work on game data.
When asset indexing fails, try reading the selected game's `Data/layout.toc`
directly and check the Windows System log. On 2026-11-27, both direct reads
returned “device is not ready,” and NTFS event 140 on the Samsung Portable
SSD T5 logged “no media” for `I:`, most recently at 09:05:49 local time.
The drive subsequently became readable without software changes. The
underlying cause of the intermittent USB storage failure remains unknown.

After recovery, both games indexed the AT-AT filter with zero failures
(74 mesh resources in 2015 and 84 in 2017). Fresh exports were parsed as
triangle OBJ files with valid position indices, and all four PNGs from each
game decoded. These are source assets for the LOD selection and reduction
steps below.

| Game | Verified mesh resource | OBJ triangles | Texture check |
| --- | --- | ---: | --- |
| Battlefront (2015) | `objects/props/_setpieces/atat_01/atatwreck_01_mesh` | 216,526 | Four RGBA PNGs from 512×512 to 4096×4096 via `--export`. |
| Battlefront II (2017) | `objects/props/landmarks/_galacticempire/at-at_01/atat_destroyed_01/atat_destroyed_01_mesh` | 172,000 | Four 1024×1024 RGBA masks via `--textures atat_destroyed_01`. The OBJ was exported with `--export-geo`. |

### Walking AT-AT conversion fixture

Use EA Battlefront (2015)'s intact walker for conversion and motion checks.
The existing Afterglow extraction reads `gameplay/vehicles/atat/at-at_mesh`
and the Arctic and Walker Assault banks, then decodes
`C_ATAT_Stand_Walk_FWD`. Follow the Afterglow rebuild in the local `three-patrol/README.md`
and use the existing LOD4 reduction with the baked LATO.2 head for the
256×224 Falcon scene. The wreck exports above verify the extractor.

The isolated 2026-11-27 rebuild used a fresh FBX and animation bank extraction.
It decoded 101 source keys into 107 walk poses and exported 214 scene samples.
The result used 1,729 vertices, 2,299 triangles, 1,759 corner normals and two
active texture pages. The fresh 68030 executable and DSP image matched the
saved LOD4 package byte for byte. Hatari 2.6.1-devel replayed the rebuilt
package for 2,700 VBLs and exited successfully. The recording shows the
walker progressing through distinct leg poses.

### Models of the films

The films of [OPTIMIZATION.md 1.6](../OPTIMIZATION.md#16-films-on-the-same-renderer-2026-12-24)
read these from the git-ignored `blender/swbf/`:

**On macOS (checked 2026-12-29, Blender 5.3.1 arm64).** Blender's Python has NumPy but no Pillow, which
`blender_film_ship.py`, `blender_export_model.py` and `falcon.py` import. Put a wheel for its Python (3.13) in a
folder of its own, say `blender/pydeps`, and run Blender with `PYTHONPATH` set to it and `--python-use-system-env`
(`make model_export BLENDER="blender --python-use-system-env --python-exit-code 1" ...`). With only the saved
`Whiteout*.blend`, the textures `falcon.py` had written beside them (`Legs*.png`, `Armour*.png`) can be written out
again from the images packed in the scene. The walker of
[OPTIMIZATION.md 6.6l](../OPTIMIZATION.md#66l-the-backdrop-trail-at-256x224-trex_lores-2026-11-26), exported this
way from its saved scene, has the documented 1,729 vertices, 2,299 triangles and 1,759 normals.

- **`whiteout-film`, `whiteout-film-hi`:** the walkers. Run
  `three-patrol/whiteout/falcon.py` in Blender on the walker scene, then
  `blender_export_model.py` and `blender_export_falcon.py` on the result, the first with
  `EXPORT_FOR_SCENE=1` (it lifts the old renderer's DSP limits). `WHITEOUT_OUT`
  names the folder and `WHITEOUT_RATE` the pictures a second: 12.5 with
  `WHITEOUT_SWAP=11.2` (from there on the finer walker plays the far one, which then
  is alone in the picture), or 8.3333333 with `WHITEOUT_HIRES=1 WHITEOUT_SOLO=1`.
  The walker scene for them is the game's LOD4 with only its larger pieces collapsed, and
  `WHITEOUT_WHOLE=1` exports all of it, back faces too: `Scene.fit` picks what the film's cameras see.

  ```sh
  AFTERGLOW_LOD=4 AFTERGLOW_FLAT=5 AFTERGLOW_LEGS=.33 AFTERGLOW_BODY=.35 AFTERGLOW_SUFFIX=_film blender -b blender/swbf/atat/atat_scene.blend --python-exit-code 1 --python three-patrol/build_scene.py
  AFTERGLOW_LOD=4 AFTERGLOW_FLAT=5 AFTERGLOW_LEGS=.6 AFTERGLOW_BODY=.5 AFTERGLOW_SUFFIX=_film_hi blender -b blender/swbf/atat/atat_scene.blend --python-exit-code 1 --python three-patrol/build_scene.py
  ```
- **`space/xwing_*`, `space/tiefighter_*`:** the ships, 256x256 texels each, exactly
  symmetric. Blender makes them from the 2015 game's own coarse meshes: `lod5` is LOD5
  (X-wing 476 triangles, its wings opened; TIE 446, with a window), `fine` the X-wing with LOD4's
  engines, guns and droid (926), which `make xwing` and `make asteroids` use, too. Sources are `xwing_mesh.obj`, `tiefighter_mesh.obj` and their
  textures in `lodbench/export/`. Collapsed versions had holes (OPTIMIZATION.md 1.6):

  ```sh
  blender -b --factory-startup --python-exit-code 1 --python tools/blender_film_ship.py -- blender/swbf/lodbench blender/swbf/space xwing lod5 fine
  blender -b --factory-startup --python-exit-code 1 --python tools/blender_film_ship.py -- blender/swbf/lodbench blender/swbf/space tiefighter lod5
  ```

- **`space/`, rocks:** `asteroid_small_01_mesh` and `asteroid_large_01_mesh` of the 2015
  game with their `T_Asteroid_*_RGBA` textures. R and G hold the relief and A the
  cavities, so the film script makes the colour, smoothed across the seams of the page.
- **`cockpit/`:** what the pilots of `chase` have around them. `xwingcockpit_mesh.obj` (34,933 triangles) and
  `tiefightercockpit_mesh.obj` (27,274) with their textures are the 2015 game's own cockpits
  (`gameplay/vehicles/xwing/xwingcockpit_mesh`, `gameplay/vehicles/tiefighter/tiefightercockpit_mesh`, exported with `FrostyLods.exe`).
  They stand still in the picture, so Blender renders one still of each, clear where the windows are
  (`xwing_cockpit.png`, `tiefighter_cockpit.png`, 1024x464, ten seconds for both). `make FILM=chase film` needs these two, with `COCKPITS=0` it does not:

  ```sh
  blender -b --python-exit-code 1 --python tools/blender_film_cockpit.py -- blender/swbf/cockpit blender/swbf/cockpit
  ```

- **`sounds/`:** the chase's sounds, WAVs of the 2015 game's `SW01_Vehicles_*` and `SW01_Weapons_*` waves. `FrostySounds.exe`
  (source: `C:\Arbeit\FrostyToolsuite\headless\FrostySounds.cs`) lists and decodes them, one file per variation; a list in a text file
  goes after an `@`. `tools/make_chase_sounds.py` names those it takes. Without the folder the chase is silent.

  ```powershell
  C:\Arbeit\FrostyToolsuite\release\FrostyEditor\FrostySounds.exe $game starwarsbattlefront --list "$env:TEMP/sounds.tsv"
  C:\Arbeit\FrostyToolsuite\release\FrostyEditor\FrostySounds.exe $game starwarsbattlefront --export blender/swbf/sounds SW01_Vehicles SW01_Weapons_Cannons_L-s1 SW01_Weapons_Projectiles_Cannon_PassBy
  ```
- **`space/`, Star Destroyer:** `stardestroyer_01_scale80_lod3_mesh` and
  `stardestroyer_01_scale_80_engine_01_mesh` of the 2015 game with the
  `T_StarDestroyer*` textures; the Death Star is the 2017 game's
  `planetfrontenddeathstarii_01_mesh` with `T_PlanetFrontendDeathStarII_01_C`.

The 2015 AT-AT's `lod2` source is sound, but automatic reductions of it can fail:
meshoptimizer's `prune` drops the ankles whole, and without it texture seams stop
the collapse at 8,291 of 15,570 triangles. `WHITEOUT_DETAIL=n` uses Blender's
collapse, with the parts moved apart so that they do not merge.

### Local command-line tools

The command-line tools run through the private F030MeshLab repository at
`C:\Arbeit\F030MeshLab`. It pins each upstream checkout (LATO.2, TriFlow
with original TRELLIS, MeshAnything V2 and V1) to a commit, and holds the
Windows stand-ins, the patches, the venv package lists, one entry point and
a smoke test per tool. Give your own files as absolute paths.

```powershell
Set-Location C:\Arbeit\F030MeshLab
.\run.ps1 list
.\run.ps1 lato scripts/e2e_inference.py --mesh_dir C:\in --out_dir C:\out --vert_num 1000 --num_workers 0
.\run.ps1 triflow inference.py -i C:\in -o C:\out --face_count 800
.\run.ps1 meshanything --input_type mesh --input_path C:\in\part.obj --out_dir C:\out
.\run.ps1 trellis C:\in\image.png C:\out --steps 12
.\run.ps1 smoke
```

For LATO.2 image-to-mesh use `scripts/image_e2e_inference.py --image_dir <dir>`
in place of the mesh script and omit `--num_workers`. That path uses the
locally cached TRELLIS sparse-structure and BiRefNet checkpoints. Setting up
another machine, the venvs, the weights and the licences are covered in
F030MeshLab's README.

## Handoff to the Falcon exporter

1. Import the source and candidate into Blender. Use OBJ for geometry and GLB
   when carrying UVs or material images. Fit the candidate to the original
   in the rest pose and verify axes, origin, scale, silhouette, winding and
   the parts that must move independently. Apply the dimensions to the mesh
   coordinates. The model exporter reads those coordinates and checks their
   signed 16-bit range at the scene's `falcon_units_per_metre`.
2. Set the triangle and vertex budgets before painting or baking. Inspect the
   evaluated triangulated counts after modifiers. Generated meshes can contain
   disconnected pieces, split vertices and UV seams. A Decimate ratio is a
   request. Confirm the resulting mesh, and use a retopology pass or further
   cleanup if the modifier leaves the asset over budget.
3. Rebuild or verify UVs on the intended topology and bake the source appearance
   onto it. Keep UVs in 0–1 and use at most six page images. The exporter uses
   the first image in each material as a 256×256 page with a 256-entry CLUT.
   Put the intended base-color atlas first and inspect the quantized result.
   Use the scene exporter to check that mesh topology and corner data stay
   fixed during animation.
4. For a paired static model and animation, run
   `make model_export BLEND=<scene.blend> MODEL_OBJECT=<name> MODEL_DIR=<scratch-dir>`.
   The model exporter checks vertex and index limits and actual DSP bank
   usage, which also depends on the deduplicated corner normals. Review the
   resulting TMD, OBJ, texture pages and scene assets before using the same
   `MODEL_DIR` for a Hatari preview. See [OPTIMIZATION.md §6.6h](../OPTIMIZATION.md#66h-any-blender-model-as-a-model-directory).
5. For a rigid replacement on an existing rig, reuse
   [blender_fit_external.py](../tools/blender_fit_external.py) and the
   `external=<bone>:<file.obj>` handoff in
   [blender_reduce_rigid.py](../tools/blender_reduce_rigid.py). Use the AT-AT
   procedure in [OPTIMIZATION.md §6.6j](../OPTIMIZATION.md#66j-two-walkers-on-a-snowfield-one-model-several-actors-2026-11-20)
   for the source-specific axis conversion, fit, symmetry and bake.

The textured smoke test took the scaled TriFlow sample through Blender GLB
export, Hunyuan3D Wrapper UV unwrap and Paint, then reimported the textured
GLB before Falcon export. The geometry-only export had 404 vertices and
800 triangles. The textured import had 1,955 vertices at the same 800
triangles. It produced one texture page and used 14,487 of 14,647 X words.
Validate the final imported mesh again after UV or format changes.

Record the source resource and LOD, tool and checkpoint, parameters,
export scale, final evaluated counts and the export check alongside the
asset. The workstation smoke tests establish tool operation. Falcon timing
and scene acceptance require their own runs.
