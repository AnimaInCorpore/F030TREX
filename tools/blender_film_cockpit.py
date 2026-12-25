"""What the pilots of tools/make_chase_film.py have around them: a still of each ship's
cockpit, clear where the windows are.

  blender -b --python-exit-code 1 --python tools/blender_film_cockpit.py -- COCKPIT OUT [SHIP...]

COCKPIT is the local blender/swbf/cockpit with the 2015 game's xwingcockpit_mesh and
tiefightercockpit_mesh and their textures (docs/asset-conversion.md).  Writes
OUT/SHIP_cockpit.png, 1024 x 464 for a picture of 2.2 : 1 (256 x 136 pixels, each 1.17
rows wide), with an alpha channel.

The game's cockpits have 35,000 and 27,000 triangles, which a Falcon could not draw.  But
they stand still in the picture, so a still is all it takes.  Axes are the ship's: x left,
y up, z ahead.  The sun is where the films have it when the ship flies straight ahead.
"""
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

args = sys.argv[sys.argv.index("--") + 1:]
FOLDER, OUT = Path(args[0]).resolve(), Path(args[1]).resolve()
SUN = (.72, .42, .30)                       # make_chase_film.py has the same
# the eye, degrees up, field of view; textures of the mesh's groups, None: lamps
SHIPS = dict(
    xwing=dict(eye=(0, .645, -.33), pitch=-3, view=86, fill=3., panel=(.45, .75),
               parts=dict(Cockpit_Shader="T_XWingCockpit_01_CS", Screen="T_XWingCockpitScreen_01_C", M_Emissive=None,
                          lambert2="T_Fuselage_01_C", blinn8="T_XWingCockpit_01_CS")),
    tiefighter=dict(eye=(0, 0, -.25), pitch=0, view=75, fill=7., panel=(0, .6),
                    parts=dict(M_Cockpit="T_TieFighterCockpit_01_CS", Cockpit_Emissive=None)))


def read(path, parts):
    """Corner places and texels per group of the finest LOD; the glass is in none of them."""
    v, vt, faces, name = [], [], {}, None
    for line in open(path):
        w = line.split()
        if not w:
            continue
        if w[0] == "v":
            v.append([float(c) for c in w[1:4]])
        elif w[0] == "vt":
            vt.append([float(c) for c in w[1:3]])
        elif w[0] in ("g", "usemtl"):
            base, _, level = w[1].partition(":")
            base = base.split("_NSclash")[0]
            name = base if level == "lod0" and base in parts else None
        elif w[0] == "f" and name:
            faces.setdefault(name, []).append([[int(k) - 1 for k in c.split("/")[:2]] for c in w[1:4]])
    v, vt = np.array(v), np.array(vt)
    for name, f in faces.items():
        f = np.array(f)
        yield name, v[f[..., 0]].reshape(-1, 3), vt[f[..., 1]].reshape(-1, 2)


def material(name, texture):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    surface = nodes["Principled BSDF"]
    surface.inputs["Roughness"].default_value = .55
    if texture is None:
        surface.inputs["Base Color"].default_value = .3, .03, .02, 1
        surface.inputs["Emission Color"].default_value = 1, .11, .04, 1
        surface.inputs["Emission Strength"].default_value = 1.6
        return m
    image = nodes.new("ShaderNodeTexImage")
    image.image = bpy.data.images.load(str(FOLDER / (texture + ".png")))
    image.image.alpha_mode = "NONE"
    links.new(image.outputs["Color"], surface.inputs["Base Color"])
    if name == "Screen":
        links.new(image.outputs["Color"], surface.inputs["Emission Color"])
        surface.inputs["Emission Strength"].default_value = 1.5
    return m


def light(kind, at, to, energy, colour, size=.3):
    data = bpy.data.lights.new(kind, kind)
    data.energy, data.color = energy, colour
    if kind == "AREA":
        data.size = size
    lamp = bpy.data.objects.new(kind, data)
    bpy.context.scene.collection.objects.link(lamp)
    lamp.location = at
    lamp.rotation_mode = "QUATERNION"
    lamp.rotation_quaternion = (Vector(to) - Vector(at)).to_track_quat("-Z", "Y")


def picture(ship):
    s = SHIPS[ship]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    for name, corners, texels in read(FOLDER / (ship + "cockpit_mesh.obj"), s["parts"]):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(corners.tolist(), [], np.arange(len(corners)).reshape(-1, 3).tolist())
        mesh.uv_layers.new().data.foreach_set("uv", texels.ravel())
        mesh.materials.append(material(name, s["parts"][name]))
        scene.collection.objects.link(bpy.data.objects.new(name, mesh))
    eye, tilt = Vector(s["eye"]), math.radians(s["pitch"])
    ahead, right = Vector((0, math.sin(tilt), math.cos(tilt))), Vector((-1, 0, 0))
    up = right.cross(ahead)
    data = bpy.data.cameras.new("eye")
    data.angle, data.clip_start = math.radians(s["view"]), .02
    scene.camera = bpy.data.objects.new("eye", data)
    scene.collection.objects.link(scene.camera)
    scene.camera.matrix_world = Matrix([[right[k], up[k], -ahead[k], eye[k]] for k in range(3)] + [[0, 0, 0, 1]])
    light("SUN", SUN, (0, 0, 0), 5, (1, .93, .82))
    # what the lamps and the pilot's helmet throw back
    light("AREA", eye + Vector((-.15, .12, .05)), (0, *s["panel"]), s["fill"], (.72, .84, 1))
    world = scene.world = bpy.data.worlds.new("sky")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = .30, .40, .62, 1
    world.node_tree.nodes["Background"].inputs[1].default_value = .30
    r = scene.render
    r.engine, r.film_transparent, r.resolution_x, r.resolution_y = "CYCLES", True, 1024, 464
    scene.cycles.samples, scene.cycles.use_denoising, scene.cycles.seed = 128, False, 1
    scene.view_settings.view_transform = "Standard"
    r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGBA"
    r.filepath = str(OUT / (ship + "_cockpit.png"))
    bpy.ops.render.render(write_still=True)


for ship in args[2:] or SHIPS:
    picture(ship)
