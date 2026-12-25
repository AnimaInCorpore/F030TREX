"""Run in the existing Afterglow LOD4 scene. Produce a separate Falcon scene."""
from pathlib import Path
import json
import math
import os
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "blender/swbf"
SHELLS = BASE / "whiteout"
# Variants (defaults give the two-walker release, 4 walk samples a second):
# WHITEOUT_SOLO=1 the near walker alone, WHITEOUT_RATE samples a second (the
# host must pace to match: MODEL_PACE_TICKS = 200/rate; may be fractional), WHITEOUT_OUT the folder.
OUT = Path(os.getenv("WHITEOUT_OUT", str(SHELLS)))
OUT.mkdir(parents=True, exist_ok=True)
solo = os.getenv("WHITEOUT_SOLO") == "1"
# WHITEOUT_DETAIL=n: the opened walker is finer than LOD4; collapse it to n triangles.
detail = int(os.getenv("WHITEOUT_DETAIL", "0"))
rate = float(os.getenv("WHITEOUT_RATE", "4"))
# The walk has 10.7 poses a second.  Slower scenes show the nearest one, faster
# ones a blend of two; their bolts fly on instead of flashing up once.
smooth = rate > 5
# WHITEOUT_WHOLE=1: with every triangle, back faces and toe plates too, for a film whose
# tools pick what its own cameras see (tools/make_scene_demo.py, Scene.fit).
whole = os.getenv("WHITEOUT_WHOLE") == "1"
scene = bpy.context.scene
lead = bpy.data.objects["ATAT"]
with bpy.data.libraries.load(str(BASE / "patrol/afterglow_lo.blend")) as (src, dst):
    dst.objects = ["ATAT"]
rear = dst.objects[0]
walk = np.load(BASE / "patrol/walk.npz")
names = list(walk["names"])
poses, bind = walk["poses"], walk["bind"]
frames = round(16 * rate)
seconds = np.arange(frames) / rate
# WHITEOUT_SWAP=s: from second s on the near walker, whose mesh is the finer one,
# walks in the far one's place, in armour drawn from there, and the coarse one is
# gone: for a film that cuts to the far walker alone (tools/make_hoth_film.py).
swapped = seconds >= float(os.getenv("WHITEOUT_SWAP", "inf"))
eye = np.array([0, 0, 2.65])
offset = np.array([0, 82, 0])
angle = .137
hires = os.getenv("WHITEOUT_HIRES") == "1"
width,height,fx,fy = (640,400,745,704) if hires else (256,224,298,352)
scene.render.resolution_x,scene.render.resolution_y=width,height
scene.camera.animation_data_clear()
scene.camera.location = eye
scene.camera.rotation_euler = (math.pi/2 + angle, 0, 0)
scene.camera.data.lens = scene.camera.data.sensor_width * fx / width
scene.render.pixel_aspect_x, scene.render.pixel_aspect_y = max(1,fy/fx), max(1,fx/fy)
scene.frame_start, scene.frame_end = 1, frames
scene.render.fps, scene.render.fps_base = (int(rate), 1) if rate.is_integer() else (round(rate*100), 100)
scene["falcon_units_per_metre"] = 220
scene.timeline_markers.clear()
scene.timeline_markers.new("lap", frame=1)

def image(name, pixels):
    file = OUT / (name + ".png")
    Image.fromarray(np.uint8(np.clip(pixels, 0, 255))).save(file)
    im = bpy.data.images.load(str(file))
    im.name = name
    im.colorspace_settings.name = "Non-Color"
    im.pack()
    return im

def page(name, pixels):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image(name, pixels)
    mat.node_tree.links.new(tex.outputs[0], nodes.get("Principled BSDF").inputs[0])
    materials.append(mat)
    return len(materials)-1

# Reframe the existing matte to the camera horizon and grade the snow.
horizon = round(height/2 + fy * math.tan(angle))
plate = Image.open(ROOT / "TREX/textures/atat_glacier.png").convert("RGB")
sky = plate.crop((0,0,plate.width,748)).resize((width,horizon),Image.Resampling.LANCZOS)
ice = plate.crop((0,748,plate.width,plate.height)).resize((width,height-horizon),Image.Resampling.LANCZOS)
rgb = np.vstack([np.asarray(sky),np.asarray(ice)]).astype(float)
luma = rgb @ [.21,.72,.07]
rgb = .59*rgb + .41*luma[...,None]
y,x = np.mgrid[:height,:width]
x = x*256/width
rgb += np.exp(-((x-55)**2 + (y*224/height-47)**2)/5000)[...,None]*[25,14,2]
rgb[horizon:] *= np.interp(y[horizon:],[horizon,horizon+height*.09,height],[1,.78,.70])[...,None]
rgb[horizon:] += [-9,0,5]
rgb[:horizon] += [-5,-4,-1]
rgb += np.random.default_rng(42).normal(0,1.8,(height,width,1))
bpy.data.images["backdrop"].name="Previous plate"
image("backdrop",rgb).use_fake_user=True
bpy.data.node_groups["Falcon DSP shade"].use_fake_user=True
nodes = bpy.data.node_groups["Falcon DSP shade"].nodes
ramp = np.linspace([.45,.56,.67],[1.44,1.42,1.38],16)
nodes["shade ramp"].image = image("Whiteout light",np.tile(np.minimum(63,np.rint(ramp*64/1.5))*4,(4,1,1)))
for channel in ("red","green"):
    nodes["ambient "+channel].inputs[1].default_value = .25
    for i,(direction,power) in enumerate([((-.9,.24,.63),.75),((.6,-.65,.55),.28),((0,0,-1),.115)]):
        nodes[channel+" light "+str(i)].inputs[1].default_value = Vector(direction).normalized()*power

materials, tracks, faces, uvs, slots = [], [], [], [], []
def add(track, tris, uv, mat):
    faces.extend(np.asarray(tris)+sum(t.shape[1] for t in tracks))
    tracks.append(track)
    uvs.extend(uv)
    slots.extend(np.broadcast_to(mat,len(tris)))

# Where a triangle is tried: near its corners, on its edges and inside, as one
# that only peeks out behind another leaves a hole if it is missing.
PLACES=np.array([(i+.12,j+.12,6-i-j+.12) for i in range(7) for j in range(7-i)])/6.36

def visible(track, tris):
    # This fixed shot only. Admit a triangle if any sample exposes it.
    if whole:
        return np.arange(len(tris))
    seen = set()
    for points in track:
        a,b,c = points[tris].transpose(1,0,2)
        front = np.einsum("ij,ij->i",np.cross(b-a,c-a),eye-a)>0
        ids = np.flatnonzero(front)
        tree = BVHTree.FromPolygons(points.tolist(),tris[ids].tolist(),all_triangles=True)
        for k in ids:
            if k in seen:
                continue
            for sample in PLACES@points[tris[k]]:
                hit = tree.ray_cast(eye, sample-eye)[2]
                if hit is not None and ids[hit]==k:
                    seen.add(k)
                    break
    return np.array(sorted(seen))

def rot(theta):
    co,si = np.cos(theta),np.sin(theta)
    return np.array([[co,-si,0],[si,co,0],[0,0,1]])

def reduced(points, tris, uv, part, track, target):
    """A finer walker collapsed to about target triangles: its new points,
    triangles, texels, parts and track.  Parts touch but move apart, so they are
    collapsed at a distance from each other; one error rules all of them."""
    apart=points+np.outer(part,[60,0,0])
    used=np.unique(tris)
    _,first,index=np.unique(np.rint(apart*2000),axis=0,return_index=True,return_inverse=True)
    faces_=index.ravel()[tris]
    ok=(faces_[:,0]!=faces_[:,1])&(faces_[:,1]!=faces_[:,2])&(faces_[:,2]!=faces_[:,0])
    mesh=bpy.data.meshes.new("fine")
    mesh.from_pydata(apart[first].tolist(),[],faces_[ok].tolist())
    mesh.uv_layers.new().data.foreach_set("uv",uv[ok].astype("f").ravel())
    o=bpy.data.objects.new("fine",mesh)
    scene.collection.objects.link(o)
    mod=o.modifiers.new("collapse","DECIMATE")
    mod.ratio=target/ok.sum()
    mod.use_collapse_triangulate=True
    new=o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    place=np.empty(3*len(new.vertices)); new.vertices.foreach_get("co",place)
    place=place.reshape(-1,3)
    corners=np.array([p.vertices[:] for p in new.polygons])
    texels=np.array([d.uv[:] for d in new.uv_layers[0].data]).reshape(-1,3,2)
    bpy.data.objects.remove(o)
    owner=np.rint(place[:,0]/60).astype(int)
    place-=np.outer(owner,[60,0,0])
    moved=np.empty((len(track),len(place),3))
    worst=0
    for k in np.unique(owner):
        old=np.intersect1d(np.flatnonzero(part==k),used)
        rest=np.concatenate([points[old],np.ones((len(old),1))],axis=1)
        fit=np.linalg.lstsq(rest,track[:,old].transpose(1,0,2).reshape(len(old),-1),rcond=1e-9)[0]
        worst=max(worst,np.abs(rest@fit-track[:,old].transpose(1,0,2).reshape(len(old),-1)).max())
        mine=np.flatnonzero(owner==k)
        moved[:,mine]=(np.concatenate([place[mine],np.ones((len(mine),1))],axis=1)@fit).reshape(len(mine),-1,3).transpose(1,0,2)
    print("Reduced",len(tris),"to",len(corners),"triangles; parts rigid to",worst)
    return place,corners,texels,owner,moved

def hidden(track, when):
    """The track, but behind the camera at these samples."""
    track=track.copy()
    track[when,:,1]-=track[when,:,1].mean(axis=1,keepdims=True)+25
    return track

def attached(p, j, step):
    m=poses[step,j] @ np.linalg.inv(bind[j])
    v=p @ m[:,:3,:3].transpose(0,2,1) + m[:,None,:3,3]
    v[:,:,2]-=8.5*step[:,None]/len(poses)
    return v

def attachment(p, joint):
    j=names.index(joint)
    p=np.asarray(p)
    v=attached(p,j,step)
    if smooth:
        v=v+(attached(p,j,(step+1)%len(poses))-v)*part[:,None,None]
    return (v[:,:,[0,2,1]]*[1,-1,1]) @ rotation + centre[:,None,:]

def tube(a,b,r,mat,sides=6):
    ring=np.linspace(0,math.tau,sides,endpoint=False)
    cross=np.stack([r*np.cos(ring),r*np.sin(ring),np.zeros(sides)],axis=1)
    tris=[]
    for i in range(sides):
        j=(i+1)%sides
        tris.extend([[i,j,i+sides],[j,j+sides,i+sides]])
    add(attachment(np.vstack([a+cross,b+cross]),"Head"),tris,np.zeros((2*sides,3,2)),mat)

def plain(name,colour):
    mat=bpy.data.materials.new(name)
    mat.diffuse_color=(*colour,1)
    if mat.node_tree:
        mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(*colour,1)
    materials.append(mat)
    return len(materials)-1

steel=plain("Collar",(.36,.40,.45))
black=plain("Iron",(.24,.29,.34))
beam_faces=set()
shadow=bpy.data.objects["Ground shadow"]
shadow.animation_data_clear()
shadow.parent=None
for index,actor in enumerate((lead,) if solo else (lead,rear)):
    far=index==1
    mesh=actor.data
    basis=np.array([v.co[:] for v in mesh.vertices])/.53
    tris=np.array([p.vertices[:] for p in mesh.polygons])
    uv=np.array([d.uv[:] for d in mesh.uv_layers.active.data]).reshape(-1,3,2)
    slot=np.array([p.material_index for p in mesh.polygons])
    heading=.47 if far else .51
    rotation=rot(heading)
    place=((seconds/10+(.57 if far else .13))%1)*len(poses)
    if swapped.any() and not far:
        rotation=np.where(swapped[:,None,None],rot(.47),rotation)
        place=np.where(swapped,((seconds/10+.57)%1)*len(poses),place)
    step=np.rint(place).astype(int)%len(poses)
    if smooth:
        step=np.floor(place).astype(int)%len(poses)
        part=place-np.floor(place)
    centre=np.array([-17,112,-.09] if far else [12,54,-.09]) + ((seconds-8)*.85)[:,None]*rotation[...,1,:]*-1
    if not far:
        centre[swapped]+=np.array([-17-12,112-54,0])
    keys=mesh.shape_keys.key_blocks
    if smooth:
        shape=np.empty((len(poses),3*len(mesh.vertices)))
        for i in range(len(poses)):
            keys[1+i].data.foreach_get("co",shape[i])
        shape=shape.reshape(len(poses),-1,3)
        track=shape[step]+(shape[(step+1)%len(poses)]-shape[step])*part[:,None,None]
        track=track/.53
    else:
        track=np.array([[p.co[:] for p in keys[1+i].data] for i in step])/.53
    track=track@rotation+centre[:,None,:]
    # The old symmetry cut welded opposing toe/hydraulic pieces together.
    # Reject faces which span different legs. Check animated edge extension too.
    if not far:
        rig=np.array([v.value for v in mesh.attributes["rig_part"].data])
        limb=np.where((rig>=1)&(rig<=64),(rig-1)//16,-1)
        mixed=np.ptp(limb[tris],axis=1)>0
        print("Cross-limb faces",mixed.sum())
        tris,uv,slot=tris[~mixed],uv[~mixed],slot[~mixed]
    if detail and not far:
        basis,tris,uv,rig,track=reduced(basis,tris,uv,rig,track,detail)
        slot=np.zeros(len(tris),int)
    # Omit the thin separate toe plates at this resolution. The cylindrical
    # pad and its lower rim stay intact, including in the lift poses.
    pad = basis[tris,2].max(axis=1) < .4
    if whole and not far:
        # by their joints, so that the pads keep all of their rims
        joints=json.loads(actor["rig_joints"])
        toes=[int(k) for k,name in joints.items() if "Toe" in name]
        pad=np.isin(rig[tris],toes).any(axis=1)
    print("Loose toe faces",pad.sum())
    tris,uv,slot=tris[~pad],uv[~pad],slot[~pad]
    edges=np.stack((tris,np.roll(tris,1,axis=1)),axis=2)
    lengths=np.linalg.norm(track[:,edges[:,:,0]]-track[:,edges[:,:,1]],axis=-1)
    print("Maximum animated edge variation",np.ptp(lengths,axis=0).max())
    assert np.ptp(lengths,axis=0).max()<(.03 if smooth else .001)
    keep=visible(track[~swapped],tris)
    there=visible(track[swapped],tris) if swapped.any() and not far else None
    mat=mesh.materials[0]
    tex=next(n.image for n in mat.node_tree.nodes if n.type=="TEX_IMAGE" and n.image)
    pixels=np.array(tex.pixels[:]).reshape(tex.size[1],tex.size[0],4)[::-1,:,:3]*255
    pixels=(pixels-120)*1.1+127
    if far:
        pixels=pixels*.58+[70,78,87]
    else:
        # The near armour's cool grade, a step darker, as in the browser shot.
        pixels=pixels*[.64,.73,.86]
    slot[:]=page(f"Legs{index}",pixels)
    # Map the high-resolution shells onto their individual rigid proxies.
    # Work in the same bind space and camera basis as scene.js bake().
    centre_face=basis[tris].mean(axis=1)
    plates=centre_face[:,2]>np.where(centre_face[:,1]<-9,14.4,14.55)  # the chin's lowest faces sit just under the hull line
    def armour(view,name):
        """Texels and pages with the shells of one of the two directions."""
        global beam_page
        coat,page_of=uv.copy(),slot.copy()
        yaw,pitch=(.62,.13) if view else (.30,.26)
        right=np.array([math.cos(yaw),0,-math.sin(yaw)])
        up=np.array([math.sin(yaw)*math.sin(pitch),math.cos(pitch),math.cos(yaw)*math.sin(pitch)])
        for head in (0,1):
            centre3=[0,16.3,12.4] if head else [0,16.9,0]
            side=10 if head else 19
            coords=basis[:,[0,2,1]]*[1,1,-1]-centre3
            proj=np.clip(.5+coords@np.stack([right,up]).T/side,.005,.995)
            mask=plates&((centre_face[:,1]<-9)==bool(head))
            coat[mask]=proj[tris[mask]]
            shell=np.array(Image.open(SHELLS/f"shell{view}{head}.png").convert("RGB"),float)
            # Fill the margins from adjacent texels so subpixel UV errors do
            # not sample the chroma key at the silhouette.
            valid=shell[:,:,0]-shell[:,:,1]<38
            for axis in (0,1):
                ids=np.arange(len(shell))
                prev=np.maximum.accumulate(np.where(valid,ids[:,None],-2000),axis=0)
                nxt=np.minimum.accumulate(np.where(valid,ids[:,None],2000)[::-1],axis=0)[::-1]
                near=np.where(ids[:,None]-prev<nxt-ids[:,None],prev,nxt)
                shell=shell[np.clip(near,0,len(shell)-1),ids[None,:]]
                valid=(abs(near-ids[:,None])<900).T
                shell=shell.transpose(1,0,2)
            shell=(shell-100)*.73+[64,71,81]
            if far:
                shell=shell*.83+[38,39,39]
            elif head and not view:
                # Put the light-streak ramp in the clear strip above the head.
                assert proj[tris[mask],1].max()<.94
                f=np.linspace(-1,1,len(shell))
                shell[:32,:,0]=255
                shell[:32,:,1]=24+149*np.exp(-6*f*f)
                shell[:32,:,2]=20+103*np.exp(-7*f*f)
                beam_page=len(materials)
            page_of[mask]=page(f"{name}{head}",shell)
        return coat,page_of
    def put(path,which,coat,page_of):
        used,remap=np.unique(tris[which],return_inverse=True)
        print("Walker",index,len(used),"vertices",len(which),"triangles")
        add(path[:,used],remap.reshape(-1,3),coat[which],page_of[which])
    coat,page_of=armour(index,f"Armour{index}")
    if there is None:
        put(hidden(track,swapped) if swapped.any() else track,keep,coat,page_of)
    else:
        # The legs serve both places, the armour needs texels for each.
        both=np.union1d(keep,there)
        put(track,both[~plates[both]],coat,page_of)
        put(hidden(track,swapped),keep[plates[keep]],coat,page_of)
        put(hidden(track,~swapped),there[plates[there]],*armour(1,"Armour2"))
    if far:
        centre[swapped,1]=-25
    if not far:
        tube([0,16.53,6.6],[0,16.53,10.45],1.38,steel,10)
    for sign in (-1,1):
        tube([sign*.87,14.88,12.5],[sign*.87,14.88,17.55],.22,black,4)

    # A flash and a red streak with a pale centre. Collapse between shots.
    events={True:[5,14,23,35,49,58],False:[10,17,23,31,40,49,60]}
    events={k:[round(e*rate/4) for e in v] for k,v in events.items()}  # written for 4 samples a second
    life=5 if smooth else 1
    for gun in ((1,-1) if smooth else (1,)):
        source=attachment([[.87*gun,14.88,17.55]],"Head")[:,0]
        if gun<0:
            events={k:[e+2 for e in v] for k,v in events.items()}
        radius=.31
        beam=[]
        for i in range(len(source)):
            distant=far or swapped[i]
            age=i-max([-99]+[e for e in events[bool(distant)] if e<=i])
            p=source[i-age] if age<=life else source[i]
            if age>life or far and swapped[i]:
                beam.append([p]*4)
                continue
            ray=np.array([-.87,-.47,.10])
            length=14 if distant else 8
            a=p+ray*(age*length*(.9 if smooth else 1.6*4/rate))
            b=a+ray*length
            w=np.array([0,0,radius*(1.55 if distant else 1)])
            beam.append([a-w*.56,a+w*.56,b+w,b-w])
        beam_faces.update([len(faces),len(faces)+1])
        add(np.array(beam),[[0,1,2],[0,2,3]],
            [[[.01,.98],[.99,.98],[.99,.97]],[[.01,.98],[.99,.97],[.01,.97]]],beam_page)
    shade=shadow.copy() if far else shadow
    if far:
        scene.collection.objects.link(shade)
    shade.animation_data_clear()
    shade.rotation_euler=(0,0,-heading)
    shade.scale=(4.9,10.3,1)
    for frame,c in enumerate(centre,1):
        shade.location=(c[0]+1,c[1]+.5,0)
        shade.keyframe_insert("location",frame=frame)

    for limb in ("LeftFront","RightFront","LeftBack","RightBack"):
        foot=shadow.copy()
        scene.collection.objects.link(foot)
        foot.animation_data_clear()
        j=names.index(limb+"FootDamp")
        pad=attachment([bind[j,:3,3]],limb+"FootDamp")[:,0]
        for frame,p in enumerate(pad,1):
            foot.location=(p[0],p[1],0)
            r=2.7/(1+max(0,p[2]-1.38))
            foot.scale=(r,r,1)
            foot.keyframe_insert("location",frame=frame)
            foot.keyframe_insert("scale",frame=frame)

samples=np.concatenate(tracks,axis=1)-offset
print("TOTAL",samples.shape,len(faces), "X",samples.shape[1]*7+len(faces)+2)
data=bpy.data.meshes.new("Whiteout")
data.from_pydata(samples[0].tolist(),[],np.asarray(faces).tolist())
data.update()
data.uv_layers.new().data.foreach_set("uv",np.asarray(uvs,dtype="f").ravel())
for mat in materials:
    data.materials.append(mat)
data.polygons.foreach_set("material_index",np.array(slots,dtype="i"))
# Use the first non-collapsed state for the light normals of the streaks.
normal=data.attributes.new("ps1_normal","FLOAT_VECTOR","CORNER")
for poly in data.polygons:
    n=poly.normal
    if materials[poly.material_index].name.startswith("Armour"):
        n=Vector((-.5,-.4,.8)).normalized()
    if poly.index in beam_faces:
        n=Vector((-.9,.24,.63)).normalized()
    for loop in poly.loop_indices:
        normal.data[loop].vector=n
obj=bpy.data.objects.new("Whiteout",data)
scene.collection.objects.link(obj)
obj.location=offset
bpy.data.objects.remove(lead,do_unlink=True)
for frame,sample in enumerate(samples,1):
    key=obj.shape_key_add(name="Pass %02d"%frame)
    data.shape_keys.use_relative=False
    key.interpolation="KEY_LINEAR"
    key.data.foreach_set("co",sample.astype("f").ravel())
    data.shape_keys.eval_time=key.frame
    data.shape_keys.keyframe_insert("eval_time",frame=frame)
scene.frame_set(1)
bpy.context.preferences.filepaths.save_version=0
bpy.ops.outliner.orphans_purge(do_recursive=True)
bpy.ops.wm.save_as_mainfile(filepath=str(OUT/("Whiteout-HD.blend" if hires else "Whiteout.blend")),compress=True)

