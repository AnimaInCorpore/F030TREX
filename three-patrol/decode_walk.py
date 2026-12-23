"""Decode the named 2015 walk and sample its joint transforms for offline baking."""

from pathlib import Path
import json
import numpy as np
from scipy.spatial.transform import Rotation, Slerp
from ant_bank import Bank

ROOT = Path(__file__).resolve().parents[1]
out = ROOT / "blender/swbf/patrol"
level = Bank(out / "motion/arctic_01/0.res")
mode = Bank(out / "motion/walkerassault/0.res")


def find(kind, name):
    return level.get(next(k for k in level.objects if level.named(k) == (kind, name)))


controller = find("ClipControllerAsset", "C_ATAT_Stand_Walk_FWD")
clip = mode.get(controller["Anims"][0])
rig = find("RigAsset", "ATAT (Rig)")
joints = level.get(rig["Skeleton"])["Joints"]
names = [j["JointName"] for j in joints]
slots = {}
for key, start in zip(rig["RigDofSets"], rig["DofSetIdIndices"]):
    for i, slot in enumerate(level.get(key).get("Slots", [])):
        slots[rig["DofIds"][start + i]] = slot["Name"]
rest = {}
for group in ["DefaultVector3Values", "DefaultVector4Values"]:
    for entry in rig[group]:
        if entry["DofId"] in slots:
            rest[slots[entry["DofId"]]] = list(entry["Value"].values())
mapping = level.get(clip["ChannelToDofAsset"])["DofIds"]
n = clip["NumKeys"]
q, t, cq, ct = [
    clip[k] for k in ("QuatCount", "Vec3Count", "ConstQuatCount", "ConstVec3Count")
]
assert len(clip["Data"]) == n * 4 * (q + t) and len(clip["ConstData"]) == 4 * (cq + ct)
dynamic = np.array(clip["Data"]).reshape(n, q + t, 4)
constant = np.array(clip["ConstData"]).reshape(cq + ct, 4)
keys = np.array(clip["KeyTimes"])
# 400 controller ticks over 200 animation ticks at 30 fps.
duration = controller["NumTicks"] / controller["FPS"]
samples = np.linspace(0, keys[-1], round(duration * 8), endpoint=False)
tracks = {}
source_channels = {}
for index, dof in enumerate(mapping):
    channel = clip["ChannelIndices"][index]
    assert clip["MappingIndices"][channel] == index
    label = slots[dof]
    data = dynamic[:, channel] if channel < q + t else constant[None, channel - q - t]
    rot = channel < q or q + t <= channel < q + t + cq
    source_channels[label] = {
        "type": "rotation-xyzw" if rot else "translation",
        "constant": len(data) == 1,
        "values": (data if rot else data[:, :3]).tolist(),
    }
    if rot:
        assert np.max(abs(np.linalg.norm(data, axis=1) - 1)) < 0.001, (label, channel)
    if len(data) == 1:
        v = np.tile(data, (len(samples), 1))
    elif rot:
        v = Slerp(keys, Rotation.from_quat(data))(samples).as_quat()
    else:
        v = np.stack([np.interp(samples, keys, c) for c in data.T], axis=1)
    tracks[label] = v if rot else v[:, :3]
raw_export = dict(
    clip=clip["__name"],
    controller=controller,
    keyTimes=keys.tolist(),
    endFrame=clip["EndFrame"],
    joints=joints,
    restChannels=rest,
    channels=source_channels,
)
(out / "C_ATAT_Stand_Walk_FWD.json").write_text(
    json.dumps(raw_export, separators=(",", ":"))
)


def transforms(frame):
    result = []
    for j in joints:
        name = j["JointName"]

        def value(suffix, default):
            field = name + suffix
            if frame is not None and field in tracks:
                return tracks[field][frame]
            return rest.get(field, default)

        m = np.eye(4)
        m[:3, :3] = Rotation.from_quat(value(".q", [0, 0, 0, 1])).as_matrix()
        m[:3, 3] = value(".t", [0, 0, 0])
        parent = j["ParentIndex"]
        result.append(result[parent] @ m if parent >= 0 else m)
    return np.array(result)


bind = transforms(None)
poses = np.stack([transforms(i) for i in range(len(samples))])
np.savez_compressed(
    out / "walk.npz", names=names, bind=bind, poses=poses, duration=duration
)
print(n, "source keys;", len(samples), "baked poses;", duration, "seconds")
for name in [
    "Hips",
    "Head",
    "LeftFrontHip",
    "LeftFrontUpLeg",
    "LeftFrontLeg",
    "LeftFrontLowLeg",
    "LeftFrontFoot",
    "LeftFrontFoot2",
    "LeftFrontFootDamp",
    "RightBackFoot",
]:
    i = names.index(name)
    print(
        name,
        bind[i, :3, 3].round(2),
        poses[0, i, :3, 3].round(2),
        np.ptp(poses[:, i, :3, 3], axis=0).round(2),
    )
