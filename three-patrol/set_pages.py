"""Replace a walker scene's texture pages: blender -b <in.blend> --python three-patrol/set_pages.py -- <out.blend> <page0.png> [<page1.png> ...]

Page k is the first image of the k-th textured material of the ATAT object,
in the order blender_export_model.py assigns the Falcon pages.
"""
import sys

import bpy

args = sys.argv[sys.argv.index("--") + 1:]
out, pngs = args[0], args[1:]
obj = bpy.data.objects["ATAT"]
slots = [m for m in obj.data.materials
         if m and m.use_nodes and any(n.type == "TEX_IMAGE" and n.image for n in m.node_tree.nodes)]
assert len(slots) == len(pngs), "%d textured materials, %d pages given" % (len(slots), len(pngs))
for material, png in zip(slots, pngs):
    node = next(n for n in material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image)
    image = bpy.data.images.load(png)
    image.colorspace_settings.name = "Non-Color"
    image.pack()
    print("page %s: %s -> %s" % (material.name, node.image.name, image.name))
    node.image = image
bpy.ops.wm.save_as_mainfile(filepath=out, compress=True)
