import bmesh, bpy, numpy as np
from PIL import Image
import os
from pathlib import Path
from collections import defaultdict, Counter

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "blender/swbf/patrol"
# AFTERGLOW_LOD=4 builds the walker from the game's LOD4 instead of the
# Falcon-adapted LOD5 in atat_scene.blend, collapsed with X symmetry to
# AFTERGLOW_TRIANGLES (2,300), with LATO.2's head on a baked page of its own
# (game_lod_mesh step 5b); its scenes are afterglow_lod4.blend and
# afterglow_lod4_lo.blend.
LOD = int(os.environ.get("AFTERGLOW_LOD", "5"))
LOD_TRIANGLES = int(os.environ.get("AFTERGLOW_TRIANGLES", "2300"))
# AFTERGLOW_FLAT=<degrees>: the LOD as the game has it, not collapsed and with its
# own head: only neighbours within that angle, on one texture island, are joined.
# A collapse opens the many small pieces (OPTIMIZATION.md 1.6).  For the films,
# which drop what their camera never sees.
LOD_FLAT = float(os.environ.get("AFTERGLOW_FLAT", "0"))
# AFTERGLOW_LEGS=<ratio>, AFTERGLOW_BODY=<ratio>: with that, a collapse of only the
# legs' or the hull's pieces of more than SMALL_PIECE triangles; the head stays whole.
LOD_LEGS = float(os.environ.get("AFTERGLOW_LEGS", "1"))
LOD_BODY = float(os.environ.get("AFTERGLOW_BODY", "1"))
TAG = "" if LOD == 5 else "_lod%d" % LOD
FBX_OFFSET = np.array([0, -1.34, 0.16])   # FBX world minus the scene mesh / 0.4
scene = bpy.context.scene
actor = bpy.data.objects["ATAT"]
original = set(bpy.data.objects)
bpy.ops.import_scene.fbx(filepath=str(OUT / "motion/at-at_mesh.fbx"))
parts = defaultdict(list)


def mirror_gap(co):
    """Largest distance from a vertex's X mirror image to the nearest vertex."""
    from mathutils.kdtree import KDTree
    tree = KDTree(len(co))
    for i, c in enumerate(co):
        tree.insert(c, i)
    tree.balance()
    gaps = np.array([tree.find(m)[2] for m in co * [-1, 1, 1]])
    return gaps.max(), int((gaps > 1e-3).sum())


# Part ids: 2-11 left back leg, 12-23 left front leg, 25-34 and 35-46 the
# right ones (+23); 0 head, 1 body, 24 neck and 47 the weak point are central.
PARTNER = {g: g + 23 for g in range(2, 24)}
PARTNER.update({g + 23: g for g in range(2, 24)})
ROOT_JOINTS = {"Reference", "AITrajectory", "Trajectory", "TrajectoryEnd", "Connect", "ConnectEnd"}
AXES = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])   # scene mesh / 0.4 -> rig rest space
WALK = np.load(OUT / "walk.npz")
NAMES = list(WALK["names"])
BIND = WALK["bind"]
LIMBS = ("LeftBack", "LeftFront", "RightBack", "RightFront")


def mirror_joint(name):
    """The joint on the other side: Left <-> Right, and ToeLeft <-> ToeRight."""
    swap = {"Left": "Right", "Right": "Left"}
    for side in swap:
        if name.startswith(side):
            name = swap[side] + name[len(side):]
            break
    for side in ("ToeLeft", "ToeRight"):
        if name.endswith(side):
            return name[: -len(side)] + ("ToeRight" if side == "ToeLeft" else "ToeLeft")
    return name


def part_joints():
    """The joint each part id follows: LOD5's retarget, plus LOD4's extra parts.

    The extra parts (hydraulics, hinges, the inner back toes) each sit on
    their own joint in the bind pose; the left one is listed and the right
    partner takes the mirrored joint.
    """
    table = {0: "Head", 1: "Spine", 24: "Neck1", 47: "Hips"}
    for first, limb in ((2, "LeftBack"), (12, "LeftFront"), (25, "RightBack"), (35, "RightFront")):
        for offset, joint in ((0, "Foot"), (1, "Foot2"), (2, "FootDamp"), (6, "Leg"),
                              (7, "LowLeg"), (8, "UpLeg")):
            table[first + offset] = limb + joint
    for gid, joint in {5: "LeftBackFootHyd1", 6: "LeftBackFootHyd2", 11: "LeftBackUpLegHinge",
                       15: "LeftFrontFootHyd1", 16: "LeftFrontFootHyd2",
                       21: "LeftFrontUpLegHinge", 22: "LeftBackToeRight"}.items():
        table[gid] = joint
        table[PARTNER[gid]] = mirror_joint(joint)
    return table


# A game part can hold loose pieces that the rig moves separately: each foot
# pad (FootDamp) carries its four toe plates, each thigh (Leg) its two
# pistons and its guide. Such a piece follows the listed joint of its limb
# when that joint's pivot lies within ISLAND_REACH of it (rig units).
ISLAND_JOINTS = {"FootDamp": ("ToeLeft", "ToeRight", "ToeFront", "ToeBack"),
                 "Leg": ("LegPiston1", "LegPiston2", "LegGuide")}
ISLAND_REACH = 0.25
# A piece on a body joint (or none) lying wholly below this height (rig
# units; the belly is at 13) is ground geometry, see game_lod_mesh.
GROUND = 1.5
# Loose pieces of up to this many triangles skip the collapse (game_lod_mesh).
SMALL_PIECE = 12
# The shells LATO.2 may remesh (step 5b of game_lod_mesh) and their budgets.
SHELL_JOINTS = tuple(os.environ.get("AFTERGLOW_SHELL_JOINTS", "Head").split(","))
# AFTERGLOW_SHELL_BAKE=<joints>: those shells get new texture coordinates and
# their own texture page, baked from the source shell, instead of copying the
# nearest game face's coordinates (which cannot follow a new topology).
SHELL_BAKE = tuple(filter(None, os.environ.get("AFTERGLOW_SHELL_BAKE", "Head").split(",")))
# For these joints every piece over SMALL_PIECE goes to LATO.2 as one shell
# (the body is many panels); for the others only the largest piece (the head
# shell, without its chin guns).
SHELL_FUSE = ("Spine",)
# AFTERGLOW_SHELL_LOD=<n>: LATO.2 remeshes the shells of the game's LOD <n>
# (same texture atlas, more detail) and the texture coordinates come from it;
# they still replace the LOD's own shell pieces.
SHELL_LOD = int(os.environ.get("AFTERGLOW_SHELL_LOD", "2"))
SHELL_PART = {"Spine": 1, "Head": 0}


def bake_shell(shell, src, joint):
    """Unwrap <shell> and bake <src>'s atlas colours onto a page of its own."""
    atlas_node = next(n for n in actor.data.materials[0].node_tree.nodes
                      if n.type == "TEX_IMAGE" and n.image)
    atlas = atlas_node.image
    space = atlas.colorspace_settings.name
    atlas.colorspace_settings.name = "Non-Color"      # bake the stored values, not linear light
    source_material = bpy.data.materials.new("shell source")
    source_material.use_nodes = True
    tree = source_material.node_tree
    tree.nodes.clear()
    texel = tree.nodes.new("ShaderNodeTexImage")
    texel.image = atlas
    emission = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(texel.outputs["Color"], emission.inputs["Color"])
    tree.links.new(emission.outputs[0], tree.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    src.data.materials.append(source_material)

    shell.data.uv_layers.new(name="PS1 UV")
    bpy.ops.object.select_all(action="DESELECT")
    shell.select_set(True)
    bpy.context.view_layer.objects.active = shell
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.02, area_weight=0.0,
                             correct_aspect=True, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(margin=0.02, rotate=True)
    bpy.ops.object.mode_set(mode="OBJECT")

    size = 512
    image = bpy.data.images.new("bake " + joint, size, size, alpha=False)
    image.colorspace_settings.name = "Non-Color"
    material = bpy.data.materials.new("ATAT %s page" % joint)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    tree.nodes.active = texture
    emission = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(emission.outputs[0], tree.nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    shell.data.materials.append(material)

    engine = scene.render.engine
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 16
    scene.cycles.use_denoising = False
    extent = max(shell.dimensions)
    bake = scene.render.bake
    bake.use_selected_to_active = True
    bake.cage_extrusion = 0.02 * extent
    bake.max_ray_distance = 0.08 * extent
    bake.margin = 8
    bake.use_clear = True
    bpy.ops.object.select_all(action="DESELECT")
    src.select_set(True)
    shell.select_set(True)
    bpy.context.view_layer.objects.active = shell
    bpy.ops.object.bake(type="EMIT")
    scene.render.engine = engine
    atlas.colorspace_settings.name = space

    # Rays that found no surface leave black texels: grow the colours into them.
    pixels = np.array(image.pixels[:], np.float32).reshape(size, size, 4)[::-1, :, :3].copy()
    valid = pixels.max(axis=2) > 1 / 255
    print("SHELL %s: bake hit %.0f%% of the page" % (joint, 100 * valid.mean()))
    for _ in range(size // 8):
        if valid.all():
            break
        total = np.zeros_like(pixels)
        count = np.zeros(valid.shape, np.float32)
        for axis, shift in ((0, 1), (0, -1), (1, 1), (1, -1)):
            near = np.roll(valid, shift, axis)
            total += np.roll(pixels, shift, axis) * near[..., None]
            count += near
        grow = ~valid & (count > 0)
        pixels[grow] = total[grow] / count[grow, None]
        valid |= grow
    # AFTERGLOW_SUFFIX keeps a variant's page apart from the default build's.
    path = OUT / ("afterglow%s_%s_page.png" % (os.environ.get("AFTERGLOW_SUFFIX", ""), joint.lower()))
    Image.fromarray(np.clip(np.rint(pixels * 255), 0, 255).astype(np.uint8), "RGB").resize(
        (256, 256), Image.LANCZOS).save(path)
    bpy.data.images.remove(image)
    final = bpy.data.images.load(str(path))
    final.name = "ATAT %s page" % joint
    final.colorspace_settings.name = "Non-Color"
    final.pack()
    texture.image = final
    texture.interpolation = "Closest"
    tree.links.new(texture.outputs["Color"], emission.inputs["Color"])


def shell_source(level, joint):
    """A shell of the game's LOD <level>: vertices (scene mesh space), faces, corner UVs."""
    obj = bpy.data.objects["ATAT_LOD:lod%d" % level]
    me = obj.data
    uv = me.uv_layers.active.data
    part = [int(obj.vertex_groups[max(v.groups, key=lambda g: g.weight).group].name.split("_")[-1])
            for v in me.vertices]
    co = np.array([(np.array(obj.matrix_world @ v.co) - FBX_OFFSET) * 0.4 for v in me.vertices])
    polys = [q for q in me.polygons if all(part[i] == SHELL_PART[joint] for i in q.vertices)]
    if joint not in SHELL_FUSE:
        # the largest piece, pieces joined where they share a position
        root = {}

        def find(k):
            while root[k] != k:
                root[k] = root[root[k]]
                k = root[k]
            return k
        keys = {}
        for q in polys:
            ks = [tuple(np.round(co[i], 4)) for i in q.vertices]
            for k in ks:
                root.setdefault(k, k)
            for k in ks[1:]:
                root[find(k)] = find(ks[0])
            keys[q.index] = ks[0]
        sizes = Counter(find(keys[q.index]) for q in polys)
        biggest = sizes.most_common(1)[0][0]
        polys = [q for q in polys if find(keys[q.index]) == biggest]
    used = sorted({i for q in polys for i in q.vertices})
    remap = {v: k for k, v in enumerate(used)}
    faces = [[remap[i] for i in q.vertices] for q in polys]
    uvs = [[uv[l].uv[:] for l in q.loop_indices] for q in polys]
    return co[used], faces, uvs
SHELL_TRIANGLES = {"Spine": int(os.environ.get("AFTERGLOW_SPINE_TRIANGLES", "300")),
                   "Head": int(os.environ.get("AFTERGLOW_HEAD_TRIANGLES", "160"))}


def mirror_gap(co):
    """Largest distance from a vertex's X mirror image to the nearest vertex."""
    from mathutils.kdtree import KDTree
    tree = KDTree(len(co))
    for i, c in enumerate(co):
        tree.insert(c, i)
    tree.balance()
    gaps = np.array([tree.find(m)[2] for m in co * [-1, 1, 1]])
    return gaps.max(), int((gaps > 1e-3).sum())


def posed(rest, joint_of, frame):
    """Rest-space points moved by their joints to the walk's <frame>."""
    out = rest.copy()
    delta = WALK["poses"][frame] @ np.linalg.inv(BIND)
    for joint in set(joint_of):
        m = delta[NAMES.index(joint)]
        mask = joint_of == joint
        out[mask] = rest[mask] @ m[:3, :3].T + m[:3, 3]
    return out


def seen_faces(points_per_pose, faces, views=42, grid=128):
    """Faces a ray from outside meets first, on either side, in any pose."""
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    seen = set()
    golden = np.pi * (3 - np.sqrt(5))
    for points in points_per_pose:
        tree = BVHTree.FromPolygons([Vector(p) for p in points], faces)
        lo, hi = points.min(0), points.max(0)
        centre, radius = (lo + hi) / 2, 0.6 * float(np.linalg.norm(hi - lo))
        steps = np.linspace(-radius, radius, grid)
        for k in range(views):
            z = 1 - 2 * (k + 0.5) / views
            r = np.sqrt(1 - z * z)
            d = Vector((r * np.cos(golden * k), r * np.sin(golden * k), z))
            u = d.orthogonal().normalized()
            w = d.cross(u)
            base = Vector(centre) - d * (2 * radius)
            for s in steps:
                for t in steps:
                    hit, _, index, _ = tree.ray_cast(base + u * s + w * t, d, 4 * radius)
                    if hit is not None:
                        seen.add(index)
    return seen


def collapse_part(obj, joints, ratio):
    """The object with the larger pieces on these joints collapsed to that share of their
    triangles."""
    limb = {g.index for g in obj.vertex_groups if g.name.startswith(joints)}
    rest = obj.copy()
    rest.data = obj.data.copy()
    scene.collection.objects.link(rest)
    for target, wanted in ((obj, True), (rest, False)):
        bm = bmesh.new()
        bm.from_mesh(target.data)
        deform, visited, drop = bm.verts.layers.deform.active, set(), []
        for f0 in bm.faces:
            if f0 in visited:
                continue
            piece, stack = [], [f0]
            visited.add(f0)
            while stack:
                f = stack.pop()
                piece.append(f)
                for e in f.edges:
                    for g in e.link_faces:
                        if g not in visited:
                            visited.add(g)
                            stack.append(g)
            mine = len(piece) > SMALL_PIECE and all(set(v[deform].keys()) <= limb for f in piece for v in f.verts)
            if mine != wanted:
                drop += piece
        bmesh.ops.delete(bm, geom=drop, context="FACES_ONLY")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        bm.to_mesh(target.data)
        bm.free()
    before = len(obj.data.polygons)
    mod = obj.modifiers.new("decimate", "DECIMATE")
    mod.ratio, mod.use_collapse_triangulate, mod.use_symmetry, mod.symmetry_axis = ratio, True, True, "X"
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)
    print("LOD4 %s: %d -> %d triangles, %d others stay" % (joints[0], before, len(obj.data.polygons), len(rest.data.polygons)))
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    rest.select_set(True)
    bpy.ops.object.join()
    return obj


def game_lod_mesh(level, triangles):
    """The game's LOD <level> as the scene mesh, rigged, cleaned and collapsed.

    1. Each FBX vertex has one skin group, PART_<id>; vertices are welded
       only within their part.
    2. The game mesh is not quite symmetric (the body shell by up to 1.08
       units), so the +X (left) half is kept and mirrored; the copies take
       the partner part ids and are turned the right way out.
    3. Every loose piece gets its joint: its part's, or a toe, piston or
       guide joint whose pivot it holds (ISLAND_JOINTS).
    4. Pieces that lie on the ground in the bind pose and follow a body
       joint are dropped: no joint of the walk lifts them, so they would
       stay on the snow under the walker (the weak point, a neck piece and
       parts 23 and 46 of LOD4: ground helpers of the game, not armour).
    5. Faces no ray from outside meets in any of six walk poses are dropped
       (layers under panels, insides of joints); a face is kept when it or
       its mirror image is seen, so the mesh stays symmetric.
    6. Decimate collapses the rest to <triangles> with X symmetry.
    Returns the mesh and each vertex's joint name.
    """
    table = part_joints()
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("PS1 UV")
    part_layer = bm.verts.layers.int.new("part")
    for name in ("ATAT_LOD:lod%d" % level, "ATAT_LOD_Vulnerable:lod%d" % level):
        obj = bpy.data.objects[name]
        uv = obj.data.uv_layers.active.data
        verts = []
        for v in obj.data.vertices:
            group = max(v.groups, key=lambda g: g.weight).group
            new = bm.verts.new((np.array(obj.matrix_world @ v.co) - FBX_OFFSET) * 0.4)
            new[part_layer] = int(obj.vertex_groups[group].name.split("_")[-1])
            verts.append(new)
        for poly in obj.data.polygons:
            try:
                face = bm.faces.new([verts[i] for i in poly.vertices])
            except ValueError:
                continue
            for loop, index in zip(face.loops, poly.loop_indices):
                loop[uv_layer].uv = uv[index].uv
    by_part = defaultdict(list)
    for v in bm.verts:
        by_part[v[part_layer]].append(v)
    for verts in by_part.values():
        bmesh.ops.remove_doubles(bm, verts=verts, dist=1e-5)
    print("LOD%d source: %d faces; worst mirror gap %.4f, %d vertices off"
          % ((level, len(bm.faces)) + mirror_gap(np.array([v.co[:] for v in bm.verts]))))
    bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=1e-6,
                           plane_co=(0, 0, 0), plane_no=(1, 0, 0), clear_inner=True)
    for v in bm.verts:
        if abs(v.co.x) < 1e-5:
            v.co.x = 0.0
    kept = set(bm.verts)
    kept_faces = set(bm.faces)
    bmesh.ops.mirror(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], axis="X", merge_dist=1e-5)
    # The mirror copies keep their corner order, which a reflection turns
    # inside out: reverse them (recalculating normals is no use on LOD4's
    # open, overlapping parts).
    bmesh.ops.reverse_faces(bm, faces=[f for f in bm.faces if f not in kept_faces])
    for v in bm.verts:
        if v not in kept:
            v[part_layer] = PARTNER.get(v[part_layer], v[part_layer])
    bmesh.ops.triangulate(bm, faces=bm.faces[:])

    # 3 and 4: loose pieces (connected vertices of one part) and their joints.
    bm.verts.index_update()
    rest = np.array([v.co[:] for v in bm.verts]) / 0.4 @ AXES
    joint_of = np.array([table.get(v[part_layer], "") for v in bm.verts], dtype=object)
    visited, drop, moved = set(), set(), Counter()
    known_tree = None
    for start in bm.verts:
        if start.index in visited:
            continue
        piece, stack = [], [start]
        visited.add(start.index)
        while stack:
            v = stack.pop()
            piece.append(v.index)
            for e in v.link_edges:
                o = e.other_vert(v)
                if o.index not in visited and o[part_layer] == v[part_layer]:
                    visited.add(o.index)
                    stack.append(o)
        points = rest[piece]
        own = joint_of[piece[0]]
        if not own:
            # A part id the table does not know (LOD2-3 have more than LOD4):
            # the joint of the nearest vertex that has one, i.e. of the
            # geometry the piece sits on. LOD4 has none.
            if known_tree is None:
                from mathutils.kdtree import KDTree
                known = np.flatnonzero(joint_of != "")
                known_tree = KDTree(len(known))
                for k in known:
                    known_tree.insert(rest[k], int(k))
                known_tree.balance()
            own = Counter(joint_of[known_tree.find(p)[1]] for p in points).most_common(1)[0][0]
            joint_of[piece] = own
            moved["unmapped -> " + own] += 1
        for limb in LIMBS:
            for suffix, extras in ISLAND_JOINTS.items():
                if own != limb + suffix:
                    continue
                reach, best = min((np.linalg.norm(points - BIND[NAMES.index(limb + x)][:3, 3], axis=1).min(),
                                   limb + x) for x in extras)
                if reach < ISLAND_REACH:
                    joint_of[piece] = best
                    moved[best[len(limb):]] += 1
        if points[:, 1].max() < GROUND and not str(joint_of[piece[0]]).startswith(LIMBS):
            drop.update(piece)
    print("LOD%d pieces moved to their own joints: %s; %d ground vertices dropped"
          % (level, dict(moved), len(drop)))
    survivors = np.array([v.index not in drop for v in bm.verts])
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.index in drop], context="VERTS")
    rest, joint_of = rest[survivors], joint_of[survivors]
    bm.verts.index_update()
    bm.faces.index_update()
    assert all(joint_of), "a vertex without a joint"

    # 5: faces seen from outside in six poses, or whose mirror image is.
    faces = [[v.index for v in f.verts] for f in bm.faces]
    seen = seen_faces([posed(rest, joint_of, f) for f in range(0, len(WALK["poses"]), 18)], faces)
    from mathutils.kdtree import KDTree
    centres = np.array([rest[f].mean(0) for f in faces])
    tree = KDTree(len(centres))
    for i, c in enumerate(centres):
        tree.insert(c, i)
    tree.balance()
    keep = {i for i in range(len(faces)) if i in seen or tree.find(centres[i] * [-1, 1, 1])[1] in seen}
    if os.environ.get("AFTERGLOW_KEEP_HIDDEN"):          # for comparison only
        keep = set(range(len(faces)))
    print("LOD%d: %d of %d faces never seen, dropped" % (level, len(faces) - len(keep), len(faces)))
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in keep], context="FACES_ONLY")
    used = np.array([len(v.link_faces) > 0 for v in bm.verts])
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    joint_of = joint_of[used]

    # 5b: the body and head shells through LATO.2. AFTERGLOW_SHELLS_DUMP=<dir>
    # writes the largest piece of each SHELL_JOINTS joint there as <joint>.obj
    # (Y up, for LATO.2's mesh-to-mesh mode); AFTERGLOW_SHELLS=<dir> reads
    # LATO.2's <joint>_pred.obj back in its place: fitted to the piece's box,
    # its -X half mirrored, collapsed with X symmetry to SHELL_TRIANGLES, the
    # texture coordinates taken from the nearest point of the game piece.
    shells = []
    # Default: the head from LATO.2 (LOD2 head, 60 vertices) kept in
    # blender/swbf/patrol/lato/, baked onto its own page (OPTIMIZATION.md
    # 6.6l); AFTERGLOW_SHELLS= (empty) builds the plain collapse instead.
    dump_dir = os.environ.get("AFTERGLOW_SHELLS_DUMP")
    shell_dir = None if LOD_FLAT else os.environ.get("AFTERGLOW_SHELLS", str(OUT / "lato")) or None
    if shell_dir and not dump_dir and not all(
            os.path.exists(os.path.join(shell_dir, j + "_pred.obj")) for j in SHELL_JOINTS):
        raise SystemExit("no LATO.2 shells in %s: run LATO.2 on AFTERGLOW_SHELLS_DUMP's output "
                         "(OPTIMIZATION.md 6.6l) or set AFTERGLOW_SHELLS= for the plain collapse" % shell_dir)
    if dump_dir or shell_dir:
        bm.verts.index_update()
        bm.faces.index_update()
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        for joint in SHELL_JOINTS:
            own = {f.index for f in bm.faces if all(joint_of[v.index] == joint for v in f.verts)}
            best, visited = [], set()
            for start in own:
                if start in visited:
                    continue
                piece, stack = [], [bm.faces[start]]
                visited.add(start)
                while stack:
                    f = stack.pop()
                    piece.append(f.index)
                    for e in f.edges:
                        for g in e.link_faces:
                            if g.index in own and g.index not in visited:
                                visited.add(g.index)
                                stack.append(g)
                if joint in SHELL_FUSE:
                    if len(piece) > SMALL_PIECE:
                        best = best + piece
                else:
                    best = max(best, piece, key=len)
            if SHELL_LOD:
                co, src_faces, src_uvs = shell_source(SHELL_LOD, joint)
            else:
                vids = sorted({v.index for i in best for v in bm.faces[i].verts})
                co = np.array([bm.verts[i].co[:] for i in vids])
                remap = {v: k for k, v in enumerate(vids)}
                src_faces = [[remap[v.index] for v in bm.faces[i].verts] for i in best]
                src_uvs = [[l[uv_layer].uv[:] for l in bm.faces[i].loops] for i in best]
            if dump_dir:
                os.makedirs(dump_dir, exist_ok=True)
                with open(os.path.join(dump_dir, joint + ".obj"), "w") as f:
                    for x, y, z in co:
                        f.write("v %.6f %.6f %.6f\n" % (x, z, -y))
                    for face in src_faces:
                        f.write("f " + " ".join(str(i + 1) for i in face) + "\n")
                print("SHELL %s: %d vertices, %d faces dumped from LOD%s"
                      % (joint, len(co), len(src_faces), SHELL_LOD or level))
                continue
            # The game piece, with its texture coordinates, as the transfer source.
            src_bm = bmesh.new()
            src_uv = src_bm.loops.layers.uv.new("PS1 UV")
            nv = [src_bm.verts.new(c) for c in co]
            for face_v, face_uv in zip(src_faces, src_uvs):
                try:
                    face = src_bm.faces.new([nv[i] for i in face_v])
                except ValueError:
                    continue
                for loop, uv in zip(face.loops, face_uv):
                    loop[src_uv].uv = uv
            src_mesh = bpy.data.meshes.new("shell source")
            src_bm.to_mesh(src_mesh)
            src_bm.free()
            src = bpy.data.objects.new("shell source", src_mesh)
            scene.collection.objects.link(src)
            # LATO.2's result, Y up and normalised, back onto the piece's box.
            lines = open(os.path.join(shell_dir, joint + "_pred.obj")).read().splitlines()
            V = np.array([[float(c) for c in l.split()[1:4]] for l in lines if l.startswith("v ")])
            V = V[:, [0, 2, 1]] * [1, -1, 1]
            F = [[int(c.split("/")[0]) - 1 for c in l.split()[1:]] for l in lines if l.startswith("f ")]
            lo, hi = co.min(0), co.max(0)
            vlo, vhi = V.min(0), V.max(0)
            V = (V - (vlo + vhi) / 2) * ((hi - lo).max() / (vhi - vlo).max()) + (lo + hi) / 2
            V[:, 0] -= (lo[0] + hi[0]) / 2          # the mirror plane is x = 0
            new_bm = bmesh.new()
            nverts = [new_bm.verts.new(p) for p in V]
            for f in F:
                try:
                    new_bm.faces.new([nverts[i] for i in f])
                except ValueError:
                    pass
            size = float((hi - lo).max())
            # A source with split vertices (a game shell's UV seams) collapses
            # badly; LATO.2's output has none, so this leaves it unchanged.
            bmesh.ops.remove_doubles(new_bm, verts=new_bm.verts[:], dist=1e-5 * size)
            bmesh.ops.bisect_plane(new_bm, geom=new_bm.verts[:] + new_bm.edges[:] + new_bm.faces[:],
                                   dist=1e-6 * size, plane_co=(0, 0, 0), plane_no=(1, 0, 0),
                                   clear_outer=True)
            for v in new_bm.verts:
                if abs(v.co.x) < 1e-5 * size:
                    v.co.x = 0.0
            bmesh.ops.mirror(new_bm, geom=new_bm.verts[:] + new_bm.edges[:] + new_bm.faces[:],
                             axis="X", merge_dist=1e-5 * size)
            bmesh.ops.recalc_face_normals(new_bm, faces=new_bm.faces[:])
            bmesh.ops.triangulate(new_bm, faces=new_bm.faces[:])
            shell_mesh = bpy.data.meshes.new("shell " + joint)
            new_bm.to_mesh(shell_mesh)
            new_bm.free()
            shell = bpy.data.objects.new("shell " + joint, shell_mesh)
            scene.collection.objects.link(shell)
            bpy.context.view_layer.objects.active = shell
            target = SHELL_TRIANGLES[joint]
            if len(shell_mesh.polygons) > target:
                mod = shell.modifiers.new("decimate", "DECIMATE")
                mod.ratio = target / len(shell_mesh.polygons)
                mod.use_collapse_triangulate = True
                mod.use_symmetry = True
                mod.symmetry_axis = "X"
                bpy.ops.object.modifier_apply(modifier=mod.name)
            if joint in SHELL_BAKE:
                bake_shell(shell, src, joint)
            else:
                shell_mesh.uv_layers.new(name="PS1 UV")
                mod = shell.modifiers.new("uv", "DATA_TRANSFER")
                mod.object = src
                mod.use_loop_data = True
                mod.data_types_loops = {"UV"}
                mod.loop_mapping = "POLYINTERP_NEAREST"
                bpy.ops.object.modifier_apply(modifier=mod.name)
            bpy.data.objects.remove(src, do_unlink=True)
            group = shell.vertex_groups.new(name=joint)
            group.add(list(range(len(shell_mesh.vertices))), 1.0, "REPLACE")
            shells.append(shell)
            print("SHELL %s: game piece %d triangles -> remesh %d -> %d triangles"
                  % (joint, len(best), len(F), len(shell_mesh.polygons)))
            bmesh.ops.delete(bm, geom=[bm.faces[i] for i in best], context="FACES_ONLY")
            bm.faces.ensure_lookup_table()
        used = np.array([len(v.link_faces) > 0 for v in bm.verts])
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        joint_of = joint_of[used]
    shell_triangles = sum(len(s.data.polygons) for s in shells)

    # 6: collapse with X symmetry, the joints carried as vertex groups.
    mesh = bpy.data.meshes.new("ATAT LOD%d" % level)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(actor.data.materials[0])
    obj = bpy.data.objects.new("lod", mesh)
    scene.collection.objects.link(obj)
    for joint in sorted(set(joint_of)):
        group = obj.vertex_groups.new(name=joint)
        group.add([i for i, j in enumerate(joint_of) if j == joint], 1.0, "REPLACE")
    cleaned = (len(mesh.vertices), len(mesh.polygons))
    if LOD_FLAT:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        def shell(face):
            # whiteout/falcon.py draws these from a picture of the whole hull or head,
            # by their place: their seams on the game's page do not matter
            c = face.calc_center_median() / 0.4
            return 0 if c.z <= (14.4 if c.y < -9 else 14.55) + .02 else 1 if c.y < -9.02 else 2 if c.y > -8.98 else 0

        kind = {f: shell(f) for f in bm.faces}
        free = [e for e in bm.edges if len({kind[f] for f in e.link_faces}) == 1 and kind[e.link_faces[0]]]
        bmesh.ops.dissolve_limit(bm, angle_limit=np.radians(LOD_FLAT), use_dissolve_boundaries=False,
                                 verts=[v for v in bm.verts if v.link_edges and set(v.link_edges) <= set(free)], edges=free)
        bmesh.ops.dissolve_limit(bm, angle_limit=np.radians(LOD_FLAT), use_dissolve_boundaries=False,
                                 verts=bm.verts[:], edges=bm.edges[:], delimit={"UV"})
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.to_mesh(mesh)
        bm.free()
        for what, ratio in ((LIMBS, LOD_LEGS), (("Spine", "Hips"), LOD_BODY)):
            if ratio < 1:
                obj = collapse_part(obj, what, ratio)
        mesh = obj.data
        triangles = len(mesh.polygons)
    if len(mesh.polygons) + shell_triangles > triangles:
        # Small loose pieces (hatches, plates, piston rods: up to SMALL_PIECE
        # triangles) go through whole: a collapse turns a two-triangle hatch
        # into one triangle. The big pieces share the rest of the budget.
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.faces.ensure_lookup_table()
        small, visited = set(), set()
        for f0 in bm.faces:
            if f0.index in visited:
                continue
            piece, stack = [], [f0]
            visited.add(f0.index)
            while stack:
                f = stack.pop()
                piece.append(f.index)
                for e in f.edges:
                    for g in e.link_faces:
                        if g.index not in visited:
                            visited.add(g.index)
                            stack.append(g)
            if len(piece) <= SMALL_PIECE:
                small.update(piece)
        bm.free()
        whole = obj.copy()
        whole.data = mesh.copy()
        scene.collection.objects.link(whole)
        for target, drop_small in ((obj, True), (whole, False)):
            bm = bmesh.new()
            bm.from_mesh(target.data)
            bm.faces.ensure_lookup_table()
            bmesh.ops.delete(bm, geom=[f for f in bm.faces if (f.index in small) == drop_small],
                             context="FACES_ONLY")
            bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
            bm.to_mesh(target.data)
            bm.free()
        mod = obj.modifiers.new("decimate", "DECIMATE")
        mod.ratio = (triangles - len(small) - shell_triangles) / len(mesh.polygons)
        mod.use_collapse_triangulate = True
        mod.use_symmetry = True
        mod.symmetry_axis = "X"
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=mod.name)
        bpy.ops.object.select_all(action="DESELECT")
        obj.select_set(True)
        whole.select_set(True)
        for shell in shells:
            shell.select_set(True)
        bpy.ops.object.join()
        mesh = obj.data
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.to_mesh(mesh)
        bm.free()
        print("LOD%d: %d triangles of small pieces kept whole" % (level, len(small)))
    joints = np.array([obj.vertex_groups[max(v.groups, key=lambda g: g.weight).group].name
                       for v in mesh.vertices], dtype=object)
    gap, off = mirror_gap(np.array([v.co[:] for v in mesh.vertices]))
    print("LOD%d: cleaned %d vertices, %d triangles -> %d vertices, %d triangles; "
          "worst mirror gap %.4f, %d vertices off"
          % ((level,) + cleaned + (len(mesh.vertices), len(mesh.polygons), gap, off)))
    bpy.data.objects.remove(obj, do_unlink=True)
    return mesh, joints


def uvkey(mesh, poly):
    uv = mesh.uv_layers.active.data
    return tuple(
        sorted((round(uv[i].uv.x, 4), round(uv[i].uv.y, 4)) for i in poly.loop_indices)
    )


for name in ("ATAT_LOD:lod5", "ATAT_LOD_Vulnerable:lod5") if LOD == 5 else ():
    obj = bpy.data.objects[name]
    for poly in obj.data.polygons:
        groups = [
            obj.vertex_groups[
                max(obj.data.vertices[i].groups, key=lambda x: x.weight).group
            ].name
            for i in poly.vertices
        ]
        gid = int(Counter(groups).most_common(1)[0][0].split("_")[-1])
        p = np.mean(
            [
                np.array(obj.matrix_world @ obj.data.vertices[i].co)
                for i in poly.vertices
            ],
            axis=0,
        )
        parts[uvkey(obj.data, poly)].append((gid, p))
if LOD != 5:
    lod_mesh, lod_joints = game_lod_mesh(LOD, LOD_TRIANGLES)
    if actor.data.materials[0] not in list(lod_mesh.materials):
        lod_mesh.materials.append(actor.data.materials[0])
    old = actor.data
    actor.data = lod_mesh
    bpy.data.meshes.remove(old)
coords = np.array([v.co[:] for v in actor.data.vertices]) / 0.4
assignments = defaultdict(list)
miss = 0
for poly in actor.data.polygons if LOD == 5 else ():
    key = uvkey(actor.data, poly)
    choices = parts.get(key, [])
    if not choices:
        miss += 1
        continue
    center = coords[list(poly.vertices)].mean(0)
    gid, p = min(
        choices, key=lambda row: np.linalg.norm(row[1] - center - [0, -1.34, 0.16])
    )
    for i in poly.vertices:
        assignments[i].append(gid)
print("MATCH", miss, "of", len(actor.data.polygons), len(assignments), len(coords))
groups = np.array(
    [
        Counter(assignments[i]).most_common(1)[0][0] if assignments[i] else -1
        for i in range(len(coords))
    ]
) if LOD == 5 else np.zeros(len(coords), int)
print(
    [
        (int(g), np.mean(coords[groups == g], 0).round(1).tolist())
        for g in np.unique(groups)
    ]
)
assert (LOD != 5 or len(assignments) == len(coords)) and min(groups) >= 0
for item in set(bpy.data.objects) - original:
    bpy.data.objects.remove(item, do_unlink=True)
from mathutils import Vector
from PIL import Image
import sys

sys.path.insert(0, str(ROOT / "tools"))
from make_snow_backdrop import paint, rgb565

# Rig degrees of freedom are local to the game's Y-up skeleton.
walk = np.load(OUT / "walk.npz")
names = list(walk["names"])
if LOD == 5:
    bindings = part_joints()
    bindings = {int(g): bindings[int(g)] for g in np.unique(groups)}
else:
    # The LOD mesh carries a joint per vertex; number them.
    joint_names = sorted(set(lod_joints))
    groups = np.array([joint_names.index(j) for j in lod_joints])
    bindings = dict(enumerate(joint_names))
assert all(int(g) in bindings for g in np.unique(groups))
# Kept on the mesh for inspection: each vertex's rig part.
actor.data.attributes.new("rig_part", "INT", "POINT").data.foreach_set("value", groups.astype(int))
actor["rig_joints"] = __import__("json").dumps({int(g): j for g, j in bindings.items()})
axes = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
model_scale = 0.53
rest = coords @ axes
actor.animation_data_clear()
if actor.data.shape_keys:
    actor.shape_key_clear()
actor.parent = None
actor.location = (0, 0, 0)
actor.rotation_euler = (0, 0, 0)
actor.scale = (1, 1, 1)
actor.data.vertices.foreach_set("co", (coords * model_scale).astype("f").ravel())
basis = actor.shape_key_add(name="Rest")
actor.data.shape_keys.use_relative = False
basis.interpolation = "KEY_LINEAR"
inverse = np.linalg.inv(walk["bind"])
poses = walk["poses"]
keys = []
for frame, pose in enumerate(poses):
    delta = pose @ inverse
    xyz = rest.copy()
    for gid, joint in bindings.items():
        m = delta[names.index(joint)]
        mask = groups == gid
        xyz[mask] = rest[mask] @ m[:3, :3].T + m[:3, 3]
    # The controller's forward travel (8.5 game units a stride) leaves the
    # pose: it goes back in as the object's own motion below, so the stride
    # poses repeat exactly and the Falcon pose bank keeps one copy of each.
    xyz[:, 2] -= 8.5 * frame / len(poses)
    key = actor.shape_key_add(name="Walk %03d" % frame)
    key.interpolation = "KEY_LINEAR"
    key.data.foreach_set("co", (xyz @ axes.T * model_scale).astype("f").ravel())
    keys.append(key)
# The walker crosses the glacier: STRIDES walk cycles along its heading
# (Blender -Y), centred on the old standing spot, which keeps it in frame
# from the right of the picture to the left. The sequence then loops.
STRIDES = 2
stride = 8.5 * model_scale
total = STRIDES * len(poses)
shadow = bpy.data.objects["Ground shadow"]
shadow.animation_data_clear()
shadow.parent = None
shadow.rotation_euler = (0, 0, 0)
shadow.scale = (2.4, 5.8, 1)
for frame in range(total):
    actor.data.shape_keys.eval_time = keys[frame % len(poses)].frame
    actor.data.shape_keys.keyframe_insert("eval_time", frame=frame + 1)
    y = stride * STRIDES / 2 - stride * frame / len(poses)
    actor.location = (0, y, 0)
    actor.keyframe_insert("location", frame=frame + 1)
    shadow.location = (0.42, 0.45 + y, 0)
    shadow.keyframe_insert("location", frame=frame + 1)
scene.frame_start, scene.frame_end = 1, total
scene.render.fps, scene.render.fps_base = round(len(poses) * 3), 40
scene.timeline_markers.clear()
scene.timeline_markers.new("lap", frame=1)
camera = scene.camera
camera.animation_data_clear()
camera.location = (17, -28, 1.70)
direction = Vector((-0.85, -0.3, 5.75)) - camera.location
camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
fx, fy = 892, 842
camera.data.lens = fx / 640 * camera.data.sensor_width
scene.render.pixel_aspect_x = 1
scene.render.pixel_aspect_y = fx / fy
horizon = 200 + round(fy * direction.z / np.linalg.norm(direction[:2]))
# Grade the existing glacier matte: amber cloud light and cobalt ice shadows.
PALETTE = np.array(
    [
        [0.12, 0.18, 0.30],
        [0.27, 0.39, 0.52],
        [0.53, 0.61, 0.69],
        [0.81, 0.78, 0.72],
        [0.99, 0.91, 0.78],
    ]
)


def graded_matte(horizon, width=640, height=400, sx=1.0, sy=1.0, centre=200):
    """The graded matte at width x height; sx, sy scale 640x400 pixels to it."""
    base = paint(horizon, travelling=True, size=(width, height), row_scale=sy) / 255.0
    y, x = np.mgrid[:height, :width]
    luma = base @ np.array([0.213, 0.715, 0.072])
    tone = np.clip((luma - 0.25) / 0.75, 0, 1)
    graded = np.stack(
        [np.interp(tone, np.linspace(0, 1, 5), channel) for channel in PALETTE.T], axis=-1
    )
    gx, gy = 42 * sx, height / 2 + (40 - centre) * sy
    glow = np.exp(-(((x - gx) / (199 * sx)) ** 2) - ((y - gy) / (137 * sy)) ** 2)
    graded += glow[..., None] * np.array([0.17, 0.09, 0.012])
    return rgb565(graded)


back = OUT / "afterglow.png"
Image.fromarray(graded_matte(horizon)).save(back)


def replace_image(name, path):
    image = bpy.data.images[name]
    if image.packed_file:
        image.unpack(method="REMOVE")
    image.filepath = str(path)
    image.reload()
    image.pack()


replace_image("backdrop", back)
ramp = np.linspace([0.42, 0.50, 0.62], [1.43, 1.28, 1.09], 16)
entries = np.minimum(63, np.round(ramp * 64 / 1.5)) * 4
ramp_file = OUT / "afterglow-ramp.png"
Image.fromarray(np.tile(entries.astype("B")[None, :, :], (4, 1, 1))).save(ramp_file)
replace_image("shade ramp", ramp_file)
nodes = bpy.data.node_groups["Falcon DSP shade"].nodes
for channel in ("red", "green"):
    nodes["ambient " + channel].inputs[1].default_value = 0.23
    for i, (vec, power) in enumerate(
        [((-0.7, -0.55, 0.60), 0.66), ((0.7, -0.4, 0.35), 0.28), ((0, 0, -1), 0.13)]
    ):
        nodes[channel + " light " + str(i)].inputs[1].default_value = (
            Vector(vec).normalized() * power
        )
scene.frame_set(1)
scene["falcon_units_per_metre"] = 1650
scene.render.resolution_percentage = 100
bpy.ops.outliner.orphans_purge(do_recursive=True)
bpy.ops.file.pack_all()
bpy.context.preferences.filepaths.save_version = 0
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / ("afterglow%s.blend" % (TAG + os.environ.get("AFTERGLOW_SUFFIX", "")))), compress=True)

# Lo-res variant for the Falcon's 256x224 mode (TREX_LORES): the same frame
# at 0.4 of the columns and half the lines of 640x400 interlaced, so a pixel
# is 1.18 times as wide as tall; the 224 lines show 12 more rows of sky and
# snow above and below. The focal lengths stay whole pixels.
lo_fx, lo_fy = 357, 421
scene.render.resolution_x, scene.render.resolution_y = 256, 224
camera.data.lens = lo_fx / 256 * camera.data.sensor_width
scene.render.pixel_aspect_x = lo_fy / lo_fx
scene.render.pixel_aspect_y = 1
lo_horizon = 112 + round(lo_fy * direction.z / np.linalg.norm(direction[:2]))
lo_back = OUT / "afterglow_lo.png"
Image.fromarray(graded_matte(lo_horizon, 256, 224, 0.4, 0.5)).save(lo_back)
replace_image("backdrop", lo_back)
bpy.ops.wm.save_as_mainfile(filepath=str(OUT / ("afterglow%s_lo.blend" % (TAG + os.environ.get("AFTERGLOW_SUFFIX", "")))), compress=True)
