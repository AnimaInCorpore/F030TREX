#!/usr/bin/env python3
"""Build the fixed-camera trail, projected contact shadow and model-space XYZ16 morph poses."""
import math
import struct
import sys
from pathlib import Path

import numpy as np


FOCAL_X, FOCAL_Y, CENTRE_Y = 1320, 1219, 200
CAMERA_HEIGHT = -3405  # 3545 units above the ground, about 1.65 m.
PITCH = math.radians(-3.4)
ROUTE_YAW = math.radians(14)   # turns the whole route about the camera's vertical
LAP_CENTRE = (0, 48500)        # hip circle centre: camera-level X and depth, model units


def pitch_view(y, z):
    """Rotate a world-space direction or camera-relative point into the fixed view."""
    return y * math.cos(PITCH) - z * math.sin(PITCH), y * math.sin(PITCH) + z * math.cos(PITCH)


def shadow_rows(hip_x, depth, c, s, radius):
    """Intersect each screen row's ground-plane depth with an ellipse."""
    width, length = 3150, 7700
    ground_y = CAMERA_HEIGHT + 6950  # Standing foot in the TANM poses.
    centre_x = hip_x + 950  # the sun is at the upper left, behind the scene
    centre_z = depth - 750
    inv_w, inv_l = 1 / width**2, 1 / length**2
    a = c*c*inv_w + s*s*inv_l
    rows = []
    cp, sp = math.cos(PITCH), math.sin(PITCH)
    for y in range(400):
        slope = (y + 0.5 - CENTRE_Y) / FOCAL_Y
        if sp + slope * cp <= 0:
            continue
        z = ground_y * (cp - slope * sp) / (sp + slope * cp)
        camera_z = ground_y * sp + z * cp
        dz = z - centre_z
        b = dz*c*s*(inv_l - inv_w)
        disc = a*radius**2 - dz*dz*inv_w*inv_l
        if disc <= 0:
            continue
        mid = 320 + FOCAL_X * (centre_x - b/a) / camera_z
        half = FOCAL_X * math.sqrt(disc) / (a*camera_z)
        # Two adjacent RGB565 pixels per 68030 longword.
        left = max(0, 2 * round((mid-half)/2))
        right = min(640, 2 * round((mid+half)/2))
        if right > left:
            rows.append((y, left, right))
    return rows


MODEL = Path(__file__).resolve().parents[1] / "TREX/model"
GAIT_FIRST = 52
# Route in source gait keys, 32 to a stride: a straight approach, one and a
# half strides that ease the turn rate up to the lap's, then a lap of eight
# strides. LAP_START and LAP are multiples of 8 and
# 32, so every phase lands on a whole displayed sample.
TURN_START, ENTRY = 64, 48
LAP_START, LAP = TURN_START + ENTRY, 256
OVAL, OVAL_KEY = 0.4, 32      # how much the turn rate varies, and the lap key of a tight end
# Published figures for an adult (van Bijlert et al. 2021, R. Soc. Open Sci. 8:
# 201441): steps of 1.94 m at a hip height of 3.1 m, 0.66 steps a second. The
# PS1 gait strides 5.4 m; this brings it to 3.9 m.
STRIDE_SCALE = 0.72
FRAMES_PER_STRIDE = 12  # Samples displayed from one 32-key source gait.
GROUND = 6950           # model Y of the ground under a standing foot
# Walk cleanup (OPTIMIZATION.md 6.6m). The PS1 gait limps, and its feet rise
# and land about five keys before they stop and start moving over the ground.
STANCE = (18, 38)       # left toes pinned to the ground, gait keys (right: +16): duty factor 0.63
STEP_CENTRE = -6000     # model Z of the ball of the foot at mid-stance, under the hip
SWING_OUT = 800         # how far the swing arcs outward, around the standing foot
# On a curve the path ahead and behind lies to the inside: centre the stances.
STEP_SHIFT = 240
STEP_WIDTH = 800        # the ball of the foot from the midline: a narrow track, under the weight
HEEL_OFF, TOE_OFF = 0.38, math.radians(-46)   # stance share, metatarsus pitch at the end
SHANK_TWIST = 0.5                             # share of the foot's turn the shank takes
KNEE_OUT = math.radians(2)                    # the swinging knee opens outward
# Metatarsus pitch through the swing, sampled from a smooth curve.
_u = np.linspace(0, 1, 33)
FOLD = (_u, np.radians(-46 * (1 - _u)**2 * (1 + 2 * _u) - 30 * np.sin(np.pi * np.minimum(_u / 0.7, 1))**2 * (1 - _u)
                       + 14 * np.sin(np.pi * np.maximum(_u - 0.5, 0) / 0.5)**2))
SWING_HEIGHT = 800      # lowest point of the foot at mid-swing, about 37 cm
# The hips ride this much higher than in the PS1 gait: straighter legs, as the
# leg model of MOR 555 favours.
HIP_LIFT = 200
TOE_DROOP, TOE_LIFT = math.radians(52), math.radians(14)
HEAD_STEADY = 0.75      # share of the head's vertical bob taken out
# Tail: elevation above the horizontal at the root, middle and tip, how far
# the tip's bob trails the hips' and how many keys late it arrives.
TAIL_ROOT, TAIL_BLEND, TAIL_END = -8200, 3000, -22300
TAIL_LINE = np.radians([15.0, 6.0, 3.0])
TAIL_BOB, TAIL_LAG = math.radians(2.2), 5.0


def turn_rate(frame):
    """Turn rate over the lap's mean: tight at the near and far ends."""
    if frame <= TURN_START:
        return 0.0
    lap = 1 + OVAL * math.cos(2 * math.tau * (max(frame, LAP_START) - LAP_START - OVAL_KEY) / LAP)
    return lap * smoothstep((frame - TURN_START) / ENTRY) if frame < LAP_START else lap


def heading(frame):
    """Walk straight in, ease into the turn, then follow the oval lap.

    Half a lap turns by exactly half a circle in four whole strides, so the
    other half undoes its displacement and the lap closes.
    """
    rate = -math.tau / LAP
    start = turn_rate(LAP_START)
    if frame <= TURN_START:
        return 0.0
    if frame < LAP_START:
        # The turn rate rises as a smoothstep; this is its integral.
        t = (frame - TURN_START) / ENTRY
        return rate * start * ENTRY * (t**3 - t**4 / 2)
    k = frame - LAP_START
    wave = 2 * math.tau / LAP
    swing = OVAL / wave * (math.sin(wave * (k - OVAL_KEY)) + math.sin(wave * OVAL_KEY))
    return rate * (start * ENTRY / 2 + k + swing)


def load_stride():
    """Read one period of the extracted TANM gait and its sparse face weights."""
    base = np.fromfile(MODEL / "trex.tmd", "<i2", offset=0x125d8,
                       count=1376*4).reshape(-1, 4)[:, :3].astype(float)
    anim = (MODEL / "trex_animation.bin").read_bytes()
    gait = np.frombuffer(anim, ">i2", offset=64640, count=46*1376*3).reshape(46, 1376, 3)
    poses, brow = [], []
    for i in range(32):
        record = 47104 + (GAIT_FIRST + i) * 64
        pose, = struct.unpack_from(">H", anim, record + 54)
        brow.append(struct.unpack_from(">h", anim, record + 46)[0])
        poses.append(base + gait[pose])
    return base, balanced(base, np.asarray(poses)), brow, anim


def balanced(base, gait):
    """Take the limp out: average each half stride with the mirrored other one.

    The mesh is mirror-symmetric to within 2 cm, so every vertex has a partner.
    """
    mirrored = base * [-1, 1, 1]
    partner = np.array([np.argmin(((base - m)**2).sum(axis=1)) for m in mirrored])
    motion = gait - base
    other = np.roll(motion, -16, axis=0)[:, partner] * [-1, 1, 1]
    return base + (motion + other) / 2


def leg_weight(base):
    """1 at the feet, 0 at the hips; the tail and the belly carry none of it."""
    down = smoothstep((base[:, 1] - 1200) / 3800)
    return down * smoothstep((base[:, 2] + 9800) / 1400) * smoothstep((-base[:, 2] - 2800) / 1600)


def level_hips(base, gait):
    """Body height per gait key: the hips vault once per step, without corners."""
    hip = (np.abs(base[:, 0]) < 2500) & (np.abs(base[:, 2] + 6144) < 900) & (base[:, 1] < 3000)
    mesh_hip = gait[:, hip, 1].mean(axis=1)
    hip_y = mesh_hip + GROUND - gait[:, :, 1].max(axis=1)
    step = np.exp(-2j * math.pi * np.arange(32) / 16)
    size = abs(2 * (hip_y * step).mean())
    # Y is down: highest (least Y) in the middle of each stance.
    vault = -size * np.cos(math.tau * (np.arange(32) - (STANCE[0] + STANCE[1]) / 2) / 16)
    return hip_y.mean() - HIP_LIFT + vault - mesh_hip, vault


HIP_YAW, HIP_ROLL, HIP_SWAY = math.radians(6.5), math.radians(3.2), 110
LEAN = math.radians(4.5)     # bank into the turn at the lap's mean turn rate
HIP_PIVOT = np.array([0, 100.0, -6350])
# Leg joints in the rest mesh, right side (the left is mirrored). Hip and knee
# are where the PS1 gait bends the mesh. The hock is set by proportion: in
# Hutchinson et al.'s model of MOR 555 (Paleobiology 31:676, files CC BY 4.0,
# doi 10.6084/m9.figshare.4982492) the tibiotarsus is 1.04 and the metatarsus
# 0.57 of the femur; here 1.11 and 0.59. A first guess 25 cm higher gave 0.95
# and 0.71.
# The hip joint lies close to the midline, inside the pelvis (the acetabula of
# that model are 0.2 m apart); "haunch" is the middle of the thigh's muscle
# mass, where the weights tool puts the thigh bone's head.
LEG_JOINTS = dict(hip=(500.0, 100.0, -6350.0), knee=(1400.0, 3000.0, -5350.0),
                  hock=(1020.0, 5550.0, -7600.0), haunch=(1250.0, 100.0, -6350.0))
# Soft tissue (OPTIMIZATION.md 6.6m). The PS1 model has a tucked waist: scaled
# to this animal, the pubis of MOR 555 would stick out of its belly. BELLY
# lowers the underside ahead of the hips; TAIL_BASE widens the lower tail
# base, where the caudofemoralis lies (Persons & Currie 2011). The bulges are
# muscles working: thigh and calf in stance, the caudofemoralis as it pulls
# the femur back.
BELLY, TAIL_BASE = 750.0, 0.12
THIGH_BULGE, CALF_BULGE, TAIL_BULGE = 90.0, 90.0, 110.0
# The femur cannot swing inward past the vertical (hip abduction 0 to 45 degrees
# in that model): the knees stay outside the hips and the shanks angle in to
# the narrow track.
ABDUCTION = math.radians(4)


def carriage(frame):
    """Pelvis yaw, roll and side shift at one key."""
    left = math.cos(math.tau * (frame - STANCE[0]) / 32)            # left hip leads as it lands
    load = -math.cos(math.tau * (frame - (STANCE[0] + STANCE[1]) / 2) / 32)   # + over the right foot
    # Y is down: the pelvis sags toward the lifted leg and banks into the turn.
    return HIP_YAW * left, -HIP_ROLL * load + LEAN * turn_rate(frame), HIP_SWAY * load


# Posture. The PS1 gait leans forward like a runner: its trunk slopes 30
# degrees down to the shoulders and the head hangs below the hips. A walking
# T. rex carried its spine about level (OPTIMIZATION.md 6.6m), as the rest
# model does. RAISE pitches the body up about the hip joints, the tail takes
# TAIL_SHARE of it as the counterweight, and the neck bends the same angle
# back, so the skull keeps the attitude the gestures were made for.
RAISE = math.radians(18)
TAIL_SHARE = 0.6
NECK_FROM, NECK_TO = -2600, 900


def raised(points, rest=None):
    """Points pitched up about the hips. With the rest vertices, per vertex:
    less at the tail, and bent back along the neck."""
    rel = points - HIP_PIVOT
    angle = RAISE
    if rest is not None:
        angle = RAISE * (1 - (1 - TAIL_SHARE) * smoothstep((TAIL_ROOT - rest[:, 2]) / TAIL_BLEND))
    c, s = np.cos(angle), np.sin(angle)
    out = np.column_stack([rel[:, 0], rel[:, 1] * c - rel[:, 2] * s,
                           rel[:, 1] * s + rel[:, 2] * c]) + HIP_PIVOT
    if rest is not None:
        base_of_neck = np.abs(rest[:, 2] - NECK_FROM) < 500
        pivot = out[base_of_neck].mean(axis=0)
        back = -RAISE * smoothstep((rest[:, 2] - NECK_FROM) / (NECK_TO - NECK_FROM))
        c, s = np.cos(back), np.sin(back)
        rel = out - pivot
        out = np.column_stack([rel[:, 0], rel[:, 1] * c - rel[:, 2] * s,
                               rel[:, 1] * s + rel[:, 2] * c]) + pivot
    return out


def carried(points, frame, weight=1.0, rest=None):
    """Points moved with the pelvis; weight fades its sway out toward the head."""
    yaw, roll, sway = carriage(frame)
    weight = np.broadcast_to(weight, len(points))
    rel = raised(points, rest) - HIP_PIVOT
    c, s = np.cos(roll * weight), np.sin(roll * weight)
    x, y = rel[:, 0] * c - rel[:, 1] * s, rel[:, 0] * s + rel[:, 1] * c
    c, s = np.cos(yaw * weight), np.sin(yaw * weight)
    return np.column_stack([x * c + rel[:, 2] * s + sway * weight, y,
                            rel[:, 2] * c - x * s]) + HIP_PIVOT


def carry_weight(base):
    """Legs and hips follow the pelvis; shoulders, head and tail tip stay calm."""
    z = base[:, 2]
    return ((1 - 0.75 * smoothstep((z + 3600) / 4400))
            * (1 - 0.85 * smoothstep((TAIL_ROOT - z) / 9000)))


class Foot:
    """The modelled foot as two rigid parts, toes and metatarsus, on a hinge.

    The rest mesh stands on a flat sole, so its own shape is the footprint.
    Local axes of the left foot (the right one is its mirror): across the
    ball, down, and along the toes.
    """

    def __init__(self, base, side):
        self.side = side
        self.verts = np.flatnonzero((base[:, 1] > 4300) & (side * base[:, 0] > 0)
                                    & (base[:, 2] < -4400))
        mirror = np.array([-side, 1, 1])          # work in left-foot coordinates
        rest = base[self.verts] * mirror
        across = np.array([1451, 0, 302]) / math.hypot(1451, 302)
        along = np.array([-302, 0, 1451]) / math.hypot(1451, 302)
        self.axes = np.stack([across, [0, 1, 0], along])        # rows: local axes
        self.mirror = mirror
        sole = rest[:, 1].max()
        self.hinge = np.array([-1041, sole, -6692])
        self.local = (rest - self.hinge) @ self.axes.T
        reach = self.local[:, 2]
        self.toe = smoothstep((reach + 250) / 500) * smoothstep((self.local[:, 1] + 1000) / 250)
        self.rigid = smoothstep((rest[:, 1] - 5400) / 700)       # below the hock
        self.fit_toes = (self.toe > 0.95) & (self.local[:, 1] > -850)
        self.fit_meta = (reach < -300) & (rest[:, 1] > 5600)
        self.ankle = (rest[:, 1] > 5000) & (rest[:, 1] < 5500)

    def to_local(self, pose):
        """Vertices of one pose, left-handed feet only, in the foot's rest axes."""
        return (pose[self.verts] * self.mirror) @ self.axes.T

    def fit(self, points, pick):
        """Rigid rotation as yaw, pitch, roll and the translation of the hinge."""
        flat, posed = self.local[pick], points[pick]
        a, _, b = np.linalg.svd((flat - flat.mean(0)).T @ (posed - posed.mean(0)))
        turn = b.T @ np.diag([1, 1, np.linalg.det(b.T @ a.T)]) @ a.T
        pitch = math.asin(np.clip(-turn[1, 2], -1, 1))
        yaw = math.atan2(turn[0, 2], turn[2, 2])
        roll = math.atan2(turn[1, 0], turn[1, 1])
        return np.array([yaw, pitch, roll]), posed.mean(0) - turn @ flat.mean(0)

    def bone(self, angles, hinge):
        """Model-space transform of one rigid part of the foot: rotation, shift."""
        frame = self.axes * self.mirror              # model to foot axes
        turn = frame.T @ rotation(angles) @ frame
        return turn, (hinge - rotation(angles) @ (self.axes @ self.hinge)) @ self.axes * self.mirror

    def pose(self, toes, meta, hinge):
        return hinge + (self.toe[:, None] * (self.local @ rotation(toes).T)
                        + (1 - self.toe)[:, None] * (self.local @ rotation(meta).T))


def rotation(angles):
    """Yaw about Y, then pitch about X, then roll about Z (local foot axes)."""
    (cy, sy), (cp, sp), (cr, sr) = [(math.cos(v), math.sin(v)) for v in angles]
    yaw = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    pitch = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    roll = np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]])
    return yaw @ pitch @ roll


def rigid_fit(flat, posed):
    """Rotation and translation that carry one point set onto another."""
    a, _, b = np.linalg.svd((flat - flat.mean(0)).T @ (posed - posed.mean(0)))
    turn = b.T @ np.diag([1, 1, np.linalg.det(b.T @ a.T)]) @ a.T
    return turn, posed.mean(0) - turn @ flat.mean(0)


def swing_to(a, b):
    """The smallest rotation that turns direction a into direction b."""
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), a @ b
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


class Leg:
    """Hip, knee and hock of one side, and how the skin follows them.

    The shank is rigid in the PS1 gait to 2.4 cm, so its fitted motion gives
    the knee; the hip is the middle of the haunch.
    """

    def __init__(self, base, gait, side):
        self.side = side
        limb = (side * base[:, 0] > 150) & (base[:, 2] < -3500) & (base[:, 2] > -9500)
        shank = limb & (base[:, 1] >= 3000) & (base[:, 1] < 5000) & (base[:, 2] < -4400)
        meta = limb & (base[:, 1] >= 5000) & (base[:, 1] < 6500) & (base[:, 2] < -6600)
        sacrum = (base[:, 2] < -5500) & (base[:, 2] > -8700) & (base[:, 1] < 1200)
        self.pelvis = [rigid_fit(base[sacrum], pose[sacrum]) for pose in gait]
        self.shank = [rigid_fit(base[shank], pose[shank]) for pose in gait]
        self.meta = [rigid_fit(base[meta], pose[meta]) for pose in gait]
        mirror = np.array([side, 1, 1])
        self.knee0 = np.array(LEG_JOINTS["knee"]) * mirror
        self.hock0 = np.array(LEG_JOINTS["hock"]) * mirror
        knees = np.array([r.T @ (s[0] @ self.knee0 + s[1] - d)
                          for (r, d), s in zip(self.pelvis, self.shank)])
        self.hip0 = np.array(LEG_JOINTS["hip"]) * mirror         # middle of the haunch
        self.thigh_length = np.median(np.linalg.norm(knees - self.hip0, axis=1))
        self.thigh_spread = np.ptp(np.linalg.norm(knees - self.hip0, axis=1))
        self.shank_length = np.linalg.norm(self.knee0 - self.hock0)
        self.thigh = []
        for (r, d), s in zip(self.pelvis, self.shank):
            hip, knee = r @ self.hip0 + d, s[0] @ self.knee0 + s[1]
            turn = swing_to(r @ (self.knee0 - self.hip0), knee - hip) @ r
            self.thigh.append((turn, hip - turn @ self.hip0))

    def carry(self, frame):
        """The gait's bones at this frame, moved with the pelvis."""
        origin = carried(np.zeros((1, 3)), frame)[0]
        turn = (carried(np.eye(3), frame) - origin).T
        return [(turn @ r, turn @ d + origin) for r, d in
                (bone[frame % 32] for bone in (self.pelvis, self.thigh, self.shank))]

    def solve(self, bones, hock, out):
        """Thigh and shank transforms that put the hock where it belongs.

        `out` is how far the knee's plane turns: it follows the foot a little.
        """
        turn, shift = bones[0]
        hip = turn @ self.hip0 + shift
        line = hock - hip
        reach = np.linalg.norm(line)
        stretch = reach / (self.thigh_length + self.shank_length)
        d = min(reach, 0.995 * (self.thigh_length + self.shank_length))
        along = line / reach
        lateral = np.array([math.cos(out), 0, -math.sin(out)])
        front = np.cross(along, lateral)
        front /= np.linalg.norm(front)
        if front[2] < 0:
            front = -front                        # a knee points forward
        x = (self.thigh_length**2 - self.shank_length**2 + d * d) / (2 * d)
        y = math.sqrt(max(self.thigh_length**2 - x * x, 0))
        # Swing the knee outward about the line from hip to hock until the
        # femur is abducted by ABDUCTION.
        outward = np.array([self.side, 0.0, 0.0])
        outward -= along * (outward @ along)
        outward /= np.linalg.norm(outward)
        wanted = math.sin(ABDUCTION) * self.thigh_length
        for swing in np.radians(np.arange(0, 46)):
            knee = hip + along * x + (front * math.cos(swing) + outward * math.sin(swing)) * y
            if self.side * (knee[0] - hip[0]) >= wanted:
                break
        thigh_r, thigh_d = bones[1]
        shank_r, shank_d = bones[2]
        old_knee = shank_r @ self.knee0 + shank_d
        old_hock = shank_r @ self.hock0 + shank_d
        new_thigh = swing_to(old_knee - hip, knee - hip) @ thigh_r
        new_shank = swing_to(old_hock - old_knee, hock - knee) @ shank_r
        return ((new_thigh, hip - new_thigh @ self.hip0),
                (new_shank, knee - new_shank @ self.knee0), stretch)


def vertex_normals(base):
    """Outward unit normals per vertex, from the TMD's corner normals."""
    from blender_seed_data import read_tmd
    _, normals, triangles = read_tmd()
    total = np.zeros_like(base)
    for triangle in triangles:
        for corner, vertex in zip(triangle["normals"], triangle["vertices"]):
            total[vertex] += normals[corner]
    return total / np.maximum(np.linalg.norm(total, axis=1, keepdims=True), 1e-9)


def anatomy(base, normals, weights):
    """The rest shape with a belly that holds the pelvis and a fuller tail base."""
    ahead = (base[:, 2] - HIP_PIVOT[2]) / 2150            # metres ahead of the hips
    trunk = weights[:, 0] + weights[:, 1]                 # not the legs
    shape = base.copy()
    under = smoothstep((normals[:, 1] - 0.1) / 0.6)       # facing down (Y is down)
    along = smoothstep((ahead + 0.4) / 1.5) * (1 - smoothstep((ahead - 1.1) / 1.6))
    # Not the arms, which hang beside the chest.
    chest = np.where(ahead < 1.6, 1.0, smoothstep((900 - np.abs(base[:, 0])) / 500))
    shape[:, 1] += BELLY * under * along * chest * trunk
    low = smoothstep((normals[:, 1] + 0.5) / 0.7)         # the sides and below
    tail = smoothstep((-0.3 - ahead) / 0.7) * (1 - smoothstep((-ahead - 2.0) / 1.8))
    shape[:, 0] *= 1 + TAIL_BASE * tail * low * trunk
    return shape


def muscles(base, normals, weights, activity):
    """Displacements along the normals for working muscles.

    activity: per side (left, right) the thigh, calf and tail-base activations, 0 to 1.
    """
    ahead = (base[:, 2] - HIP_PIVOT[2]) / 2150
    out = np.zeros(len(base))
    for index, side in enumerate((-1, 1)):
        thigh, calf, tail = activity[index]
        own = side * base[:, 0] > 0
        first = 2 + 4 * index
        front = smoothstep((normals[:, 2] + side * normals[:, 0] * 0.6 + 0.1) / 0.7)
        belly = np.sin(math.pi * np.clip((base[:, 1] - 400) / 2600, 0, 1))
        out += THIGH_BULGE * thigh * weights[:, first] * front * belly * own
        back = smoothstep((-normals[:, 2] - 0.1) / 0.6)
        swell = np.sin(math.pi * np.clip((base[:, 1] - 2900) / 2600, 0, 1)**0.7)
        out += CALF_BULGE * calf * weights[:, first + 1] * back * swell * own
        flank = smoothstep((side * normals[:, 0] + 0.5 * normals[:, 1] - 0.2) / 0.6)
        reach = smoothstep((-0.2 - ahead) / 0.6) * (1 - smoothstep((-ahead - 1.6) / 1.4))
        out += TAIL_BULGE * tail * (weights[:, 0] + weights[:, 1]) * flank * reach * own
    return out[:, None] * normals


def quaternion(turn):
    """Unit quaternion (w, x, y, z) of a rotation matrix."""
    w = math.sqrt(max(0.0, 1 + turn[0, 0] + turn[1, 1] + turn[2, 2])) / 2
    x = math.sqrt(max(0.0, 1 + turn[0, 0] - turn[1, 1] - turn[2, 2])) / 2
    y = math.sqrt(max(0.0, 1 - turn[0, 0] + turn[1, 1] - turn[2, 2])) / 2
    z = math.sqrt(max(0.0, 1 - turn[0, 0] - turn[1, 1] + turn[2, 2])) / 2
    return np.array([w, math.copysign(x, turn[2, 1] - turn[1, 2]),
                     math.copysign(y, turn[0, 2] - turn[2, 0]),
                     math.copysign(z, turn[1, 0] - turn[0, 1])])


def skinned(points, weights, bones):
    """Dual-quaternion skinning: joints keep their volume where linear blending
    would thin them. A vertex on one bone moves exactly with it."""
    real = np.array([quaternion(turn) for turn, _ in bones])
    for i in range(1, len(real)):
        if real[i] @ real[0] < 0:
            real[i] = -real[i]
    dual = np.empty_like(real)
    for i, (_, shift) in enumerate(bones):
        w, v = real[i, 0], real[i, 1:]
        dual[i, 0] = -0.5 * (shift @ v)
        dual[i, 1:] = 0.5 * (shift * w + np.cross(shift, v))
    r, d = weights @ real, weights @ dual
    norm = np.linalg.norm(r, axis=1, keepdims=True)
    r, d = r / norm, d / norm
    rw, rv, dw, dv = r[:, :1], r[:, 1:], d[:, :1], d[:, 1:]
    turned = points + 2 * np.cross(rv, np.cross(rv, points) + rw * points)
    return turned + 2 * (rw * dv - dw * rv + np.cross(rv, dv))


def axis_turn(axis, angle):
    """Rotation by an angle about an axis (Rodrigues)."""
    u = axis / np.linalg.norm(axis)
    k = np.array([[0, -u[2], u[1]], [u[2], 0, -u[0]], [-u[1], u[0], 0]])
    return np.eye(3) + math.sin(angle) * k + (1 - math.cos(angle)) * (k @ k)


def skin_weights(base):
    """Bone weights per vertex: pelvis, body, then thigh, shank, metatarsus and
    toes for the left and the right leg. Blender's automatic weights, with the
    feet's own two rigid parts kept exact so a planted sole cannot creep."""
    weights = np.fromfile(MODEL / "trail/skin_weights.bin", "<f4").reshape(len(base), 10).astype(float)
    for side, first in ((-1, 2), (1, 6)):
        foot = Foot(base, side)
        exact = np.zeros((len(foot.verts), 10))
        exact[:, first + 2], exact[:, first + 3] = 1 - foot.toe, foot.toe
        rigid = foot.rigid[:, None]
        weights[foot.verts] = (1 - rigid) * weights[foot.verts] + rigid * exact
    return weights / weights.sum(axis=1, keepdims=True)


def pin_feet(steps, base, gait, roots, lift, form, normals, weights):
    """Walk on the ground: pinned footprints, and legs that reach them.

    Through a stance the toes keep one world position and one world heading,
    turns included; the metatarsus peels off around the ball. Hip, knee and
    hock are solved with constant bone lengths, so a leg never stretches to
    reach its foot. All of it is vertex data: the poses are full-body morphs,
    and the Falcon pays nothing.
    """
    frames, period = len(steps), STANCE[1] - STANCE[0]
    worst, follow, poses, flexed = 0.0, carry_weight(base), [], []
    activity = [[None, None] for _ in range(frames)]

    def axes_at(k):
        c, s = math.cos(heading(k)), math.sin(heading(k))
        return np.array([[c, -s], [-s, -c]])             # model (x, z) to world

    def root_at(k):
        """The root on an unbounded timeline: the lap repeats in the world."""
        if k < 0:
            return roots[0] + k * (roots[8] - roots[0]) / 8
        return roots[int(k) if k < LAP_START + LAP else LAP_START + (int(k) - LAP_START) % LAP]

    for side in (-1, 1):
        foot, leg = Foot(base, side), Leg(base, gait, side)
        flip = foot.mirror[0]
        offset = STANCE[0] + (16 if side > 0 else 0)
        mids = {}

        def footprint(first, lap):
            """World position of the ball, and the foot's heading in the world."""
            # A step the lap shows is the lap's own, also where it starts on
            # the approach: the last lap frame must lead back into the first.
            lap = lap or first + period >= LAP_START
            if (first, lap) not in mids:
                k = first + period // 2
                q = k + LAP if lap and k < LAP_START else k
                mids[first, lap] = (
                    root_at(q) + axes_at(q) @ np.array([side * STEP_WIDTH - STEP_SHIFT * turn_rate(q), STEP_CENTRE]),
                    heading(q) + math.tau * (q - k) / LAP)
            return mids[first, lap]

        def in_body(first, k, lap=False):
            spot, facing = footprint(first, lap)
            if lap and k < LAP_START:
                k, facing = k + LAP, facing - math.tau
            x, z = axes_at(k).T @ (spot - root_at(k))
            return np.array([x, z, facing - heading(k)])

        for k in range(frames):
            key = k % 32
            first = offset + 32 * ((k - offset) // 32)   # the stance begun last
            since = k - first
            height = toe = swing_share = 0.0
            progress = min(since / period, 1.0)
            relax = 1 - smoothstep((since - period) / (0.35 * (32 - period)))
            activity[k][0 if side < 0 else 1] = (
                math.sin(math.pi * progress) * relax,                   # thigh: carrying
                smoothstep((progress - 0.45) / 0.4) * relax,            # calf: pushing off
                smoothstep(progress / 0.9) * relax)                     # tail base: femur pulled back
            if since <= period:
                x, z, turn = in_body(first, k)
                late = max((since / period - HEEL_OFF) / (1 - HEEL_OFF), 0)
                pitch = TOE_OFF * late * late * (1.6 - 0.6 * late)
            else:
                u = (since - period) / (32 - period)
                w = smoothstep(u)
                start, stop = first + period, first + 32
                a, b = in_body(first, start), in_body(first + 32, stop)
                # Leave and arrive at the ground's own speed.
                va = (in_body(first, start) - in_body(first, start - 1)) * (32 - period)
                if start < LAP_START <= stop:
                    # The swing that opens the lap also ends it: it eases from
                    # the approach's footprint to the lap's before the seam.
                    s = smoothstep((k - start) / (LAP_START - start))
                    a = a + s * (in_body(first, start, True) - a)
                    va = va + s * ((in_body(first, start, True) - in_body(first, start - 1, True))
                                   * (32 - period) - va)
                vb = (in_body(first + 32, stop + 1) - in_body(first + 32, stop)) * (32 - period)
                h = (2*u**3 - 3*u**2 + 1, u**3 - 2*u**2 + u, 3*u**2 - 2*u**3, u**3 - u**2)
                x, z, turn = h[0] * a + h[1] * va + h[2] * b + h[3] * vb
                x += side * SWING_OUT * math.sin(math.pi * u)**2     # clear of the other leg
                height = SWING_HEIGHT * math.sin(math.pi * u**0.85)**2
                # Fold under, reach forward with the toes up, settle.
                pitch = np.interp(u, *FOLD) if u < 1 else 0.0
                swing_share = math.sin(math.pi * u)**2
                toe = (-TOE_DROOP * math.sin(math.pi * min(u / 0.65, 1))**2
                       + TOE_LIFT * math.sin(math.pi * max(u - 0.55, 0) / 0.45)**2)
            # Model yaw that keeps the world heading: phi = heading(k) - facing.
            yaw = -turn * flip
            spot = foot.axes @ (np.array([x, 0, z]) * foot.mirror)
            shape = foot.pose((yaw, toe, 0.0), (yaw, pitch, 0.0), spot)
            drop = GROUND - lift[key] - height - shape[:, 1].max()
            shape[:, 1] += drop
            spot[1] += drop

            # The hock rides on the metatarsus.
            local = (leg.hock0 * foot.mirror - foot.hinge) @ foot.axes.T
            hock = ((spot + rotation((yaw, pitch, 0.0)) @ local) @ foot.axes) * foot.mirror
            bones = leg.carry(k)
            knee_out = 0.2 * (carriage(k)[0] - turn) + side * KNEE_OUT * swing_share
            thigh, shank, stretch = leg.solve(bones, hock, knee_out)
            worst = max(worst, stretch)
            reach = min(stretch * (leg.thigh_length + leg.shank_length), leg.thigh_length + leg.shank_length)
            inner = (leg.thigh_length**2 + leg.shank_length**2 - reach**2) / (2 * leg.thigh_length * leg.shank_length)
            flexed.append(180 - math.degrees(math.acos(max(-1.0, min(1.0, inner)))))
            # The shank takes part of the foot's twist, so the hock does not
            # carry all of it.
            knee = shank[0] @ leg.knee0 + shank[1]
            twist = axis_turn(hock - knee, SHANK_TWIST * yaw * flip)
            shank = (twist @ shank[0], knee - twist @ shank[0] @ leg.knee0)
            if side < 0:
                skin = [bones[0]]
                poses.append(skin)
            poses[k] += [thigh, shank, foot.bone((yaw, pitch, 0.0), spot),
                         foot.bone((yaw, toe, 0.0), spot)]

    # Skin the rest mesh with those bones (weights: tools/blender_skin_weights.py).
    # The legs and hips are the modelled shape turned by the skeleton; the PS1
    # walk's own flesh, sculpted for another walk, stays out of them. The rest
    # of the body keeps the PS1 walk's skin, carried with the pelvis.
    rigid = weights[:, [0, 2, 3, 4, 5, 6, 7, 8, 9]]
    share = rigid.sum(axis=1, keepdims=True)
    rigid = rigid / np.maximum(share, 1e-9)
    rigid[share[:, 0] < 1e-6] = np.eye(9)[0]          # no bone: any one will do, its share is nil
    for k in range(frames):
        flex = muscles(base, normals, weights, activity[k])
        pose = weights[:, 1:2] * carried(gait[k % 32] + (form - base) + flex, k, follow, base)
        steps[k] = pose + share * skinned(form + flex, rigid, poses[k])

    print("legs: longest reach %.3f of the bones, thigh %.2f m, shank %.2f m, hip %s"
          % (worst, leg.thigh_length / 2150, leg.shank_length / 2150, leg.hip0.round()))
    print("knee flexion %.0f to %.0f degrees (the model of MOR 555 allows 90)" % (min(flexed), max(flexed)))
    assert worst < 1, "a leg cannot reach its footprint"


def stride_path(feet):
    """Move the root so the stance foot holds its ground as the body turns."""

    def yaw_axes(frame):
        c, s = math.cos(heading(frame)), math.sin(heading(frame))
        return np.array([[c, -s], [-s, -c]])

    roots = [np.zeros(2)]
    for i in range(LAP_START+LAP):
        old, new = feet[i], feet[i+1]
        backward = old[:, 1] - new[:, 1]
        # The foot sweeping backwards relative to the torso bears the weight.
        # Crossfade where the left and right stance velocities meet.
        left = np.clip(0.5 + (backward[0]-backward[1])/500, 0, 1)
        step = (old @ yaw_axes(i) - new @ yaw_axes(i+1)) * STRIDE_SCALE
        roots.append(roots[-1] + left*step[0] + (1-left)*step[1])
    roots = np.asarray(roots)
    assert np.allclose(roots[-1], roots[LAP_START], atol=0.001)
    return roots


def steady_stride(roots, steps, base):
    """Carry the hips through support changes while keeping the soles planted."""
    keys = np.arange(len(roots))
    yaw = np.array([heading(k) for k in keys])
    forward = np.column_stack((-np.sin(yaw), -np.cos(yaw)))
    hips = roots - 6144 * forward
    offsets = np.arange(-24, 25)
    weights = np.exp(-0.5 * (offsets / 8)**2)
    weights /= weights.sum()
    samples = keys[:, None] + offsets
    wrapped = LAP_START + (samples - LAP_START) % LAP
    ids = np.where(samples >= len(hips), wrapped, np.maximum(samples, 0))
    extended = hips[ids] + np.minimum(samples, 0)[:, :, None] * (hips[8] - hips[0]) / 8
    steady = weights @ extended
    periodic = weights @ hips[wrapped]
    join = smoothstep((keys - LAP_START + 15) / 15)[:, None]
    steady += join * (periodic - steady)
    delta = steady - hips
    # Bring the soles back to their stance positions in mesh coordinates.
    # Ease the correction up the leg to leave the load-bearing hip free.
    leg = leg_weight(base)
    local_x = delta[:, 0] * np.cos(yaw) - delta[:, 1] * np.sin(yaw)
    local_z = (delta * forward).sum(axis=1)
    steps[:, :, 0] -= local_x[:, None] * leg
    steps[:, :, 2] -= local_z[:, None] * leg
    assert np.all((np.diff(steady, axis=0) * (forward[1:] + forward[:-1])).sum(axis=1) > 0)
    return roots + delta


def smoothstep(value):
    t = np.clip(value, 0, 1)
    return t * t * (3 - 2 * t)


def presentation_time(key):
    """A steady cadence: every stride shows the same number of samples."""
    return key * FRAMES_PER_STRIDE / 32


def turning_steps(base, gait, feet):
    """Shorten the steps on the lap, the inside one more."""
    leg = smoothstep((base[:, 1] - 850) / 4200) * smoothstep((-base[:, 2] - 2800) / 1600)
    side = (base[:, 0] > 0).astype(int)
    poses = []
    mean_foot_z = feet[:, :, 1].mean(axis=0)
    for frame in range(LAP_START + LAP + 1):
        phase = frame % 32
        on_lap = smoothstep((frame - TURN_START) / ENTRY)
        reduction = np.array([0.05, 0.16]) * on_lap
        pose = gait[phase].copy()
        excursion = feet[phase, :, 1] - mean_foot_z
        pose[:, 2] -= leg * (excursion * reduction)[side]
        poses.append(pose)
    return np.asarray(poses)


def tail_chain(base, gait, vault):
    """Re-pose the tail, per gait key, as a chain carried by the pelvis.

    The PS1 tail is linear morph data: its root heaves by a third of a metre
    per step and creases behind the hips. Here each cross-section keeps its
    modelled shape and turns with a smooth centreline.
    """
    z = base[:, 2]
    joints = np.linspace(TAIL_ROOT, TAIL_END, 15)
    half = (joints[0] - joints[1]) / 2
    centre = np.zeros((len(joints), 3))
    for k, joint in enumerate(joints):
        near = (np.abs(z - joint) < 1.6 * half) & (base[:, 1] < 2600)  # no thighs
        centre[k] = 0, (base[near, 1].min() + base[near, 1].max()) / 2, joint
    centre[:, 1] = np.convolve(np.pad(centre[:, 1], 1, mode="edge"), [0.25, 0.5, 0.25], "valid")
    along = np.diff(centre, axis=0)
    length = np.linalg.norm(along, axis=1)
    rest = np.arctan2(-along[:, 1], -along[:, 2])
    u = (np.arange(len(joints) - 1) + 0.5) / (len(joints) - 1)
    line = np.interp(u, [0, 0.5, 1], TAIL_LINE)

    position = np.clip((joints[0] - z) / (joints[0] - joints[1]), 0, len(joints) - 1 - 1e-6)
    k0 = position.astype(int)
    f = (position - k0)[:, None]
    # The pelvis carries the root: a rigid fit of the sacrum's vertices.
    sacrum = (z < -5500) & (z > -8700) & (base[:, 1] < 1200)
    flat = base[sacrum] - base[sacrum].mean(axis=0)
    chains = []
    for key in range(32):
        posed = gait[key, sacrum]
        a, _, b = np.linalg.svd(flat.T @ (posed - posed.mean(axis=0)))
        turn = b.T @ np.diag([1, 1, np.linalg.det(b.T @ a.T)]) @ a.T
        root = turn @ (centre[0] - base[sacrum].mean(axis=0)) + posed.mean(axis=0)
        # Each segment is still where the hips were a moment ago. Y is down,
        # so a hip that has risen (smaller vault) leaves the tip low.
        late = np.interp(key - TAIL_LAG * u, np.arange(-32, 64), np.tile(vault, 3))
        swing = line - 2 * TAIL_BOB * u * (late - vault[key]) / np.ptp(vault)
        moved = np.vstack([np.zeros((1, 3)), np.cumsum(
            np.column_stack([np.zeros(len(u)), -np.sin(swing), -np.cos(swing)]) * length[:, None],
            axis=0)]) + root
        bend = swing - rest
        pitch = np.concatenate([bend[:1], (bend[1:] + bend[:-1]) / 2, bend[-1:]])
        pose = np.zeros_like(base)
        for k, weight in ((k0, 1 - f), (k0 + 1, f)):
            rel = base - centre[k]
            c, s = np.cos(pitch[k]), np.sin(pitch[k])
            turned = np.column_stack([rel[:, 0], rel[:, 1] * c + rel[:, 2] * s,
                                      -rel[:, 1] * s + rel[:, 2] * c])
            pose += weight * (moved[k] + turned)
        chains.append(pose)
    return np.asarray(chains), smoothstep((TAIL_ROOT - z) / TAIL_BLEND)[:, None]


def trail_poses(base, gait, steps, lift, vault, brow, anim, look=0, body=0, tail=0, shape=None):
    """Compose signed vertex deltas in model space, before camera projection."""
    y, z = base[:, 1], base[:, 2]
    upper = smoothstep((4800 - y) / 4200)
    skull = smoothstep((z + 4800) / 3900) * upper
    ribs = smoothstep((z + 4200) / 3000) * (1 - 0.85 * skull) * upper    # ahead of the legs
    muzzle = z > 1200
    muzzle_height = gait[:, muzzle, 1].mean(axis=1) + lift
    # Ground-relative head height includes the lift used to plant the feet.
    bob = muzzle_height - muzzle_height.mean()
    chain, tail_weight = tail_chain(base if shape is None else shape, gait, vault)
    follow = carry_weight(base)
    head_delta = np.frombuffer(anim, ">i2", offset=35412, count=557*3).reshape(557, 3).astype(np.int32)
    right_delta = np.frombuffer(anim, ">i2", offset=38828, count=557*3).reshape(557, 3).astype(np.int32)
    brow_delta = np.frombuffer(anim, ">i2", offset=38756, count=12*3).reshape(12, 3).astype(np.int32)

    for frame in range(LAP_START + LAP + 1):
        phase = frame % 32
        pose = steps[frame].copy()
        angle = heading(frame)
        delta = head_delta if look >= 0 else right_delta
        pose[:557] += (delta * abs(look)) >> 12
        pose[78:90] += (brow_delta * brow[phase]) >> 12

        # The neck steadies the eyes; the hips' own roll is in carriage().
        pose[:, 1] -= HEAD_STEADY * bob[phase] * skull

        # Bend through the ribs ahead of the pelvis, with both feet still
        # governed by the source gait and the inside/outside step lengths.
        # Keep the head mostly free of the torso bend so it can look ahead.
        rib_yaw = math.radians(6) * body * ribs
        side, reach = pose[:, 0].copy(), pose[:, 2] + 6400
        pose[:, 0] = side * np.cos(rib_yaw) - reach * np.sin(rib_yaw)
        pose[:, 2] = -6400 + side * np.sin(rib_yaw) + reach * np.cos(rib_yaw)
        lean = -math.radians(1.5) * body * ribs
        side, height = pose[:, 0].copy(), pose[:, 1] - 1600
        pose[:, 0] = side * np.cos(lean) - height * np.sin(lean)
        pose[:, 1] = 1600 + side * np.sin(lean) + height * np.cos(lean)

        # The head and neck stay in the gait's own frame: glances, the jaw
        # and the lips are run-time gestures, PS1 deltas authored for exactly
        # this frame (OPTIMIZATION.md 6.6i), so nothing here may turn it.

        # Bend the tail along a circular arc of the same centreline length.
        # The base follows the pelvis, the tip retains several poses of yaw.
        bend = 0.42 * tail
        # Faded in behind the hips, so the pelvis and thighs stay the gait's.
        pose += (carried(chain[phase], frame, follow, base) - pose) * tail_weight
        # Tail vertices only: a hock that trails as far back is not bent.
        length = np.maximum(-8700 - pose[:, 2], 0) * smoothstep((TAIL_ROOT - z) / 900)
        tail_angle = bend * length / 13000
        side = pose[:, 0].copy()
        pose[:, 0] = (side * np.cos(tail_angle)
                      - length * tail_angle / 2 * np.sinc(tail_angle / (2 * math.pi))**2)
        pose[:, 2] += length * (1 - np.sinc(tail_angle / math.pi)) - side * np.sin(tail_angle)
        pose[y >= 4800] = steps[frame, y >= 4800]
        yield pose - base


def main(output, shadow_output, pose_output):
    base, gait, brow, anim = load_stride()
    soles = [(base[:, 1] > 5900) & (sign * base[:, 0] > 0) for sign in (-1, 1)]
    feet = np.stack([gait[:, sole].mean(axis=1)[:, [0, 2]] for sole in soles], axis=1)
    lift, vault = level_hips(base, gait)
    steps = turning_steps(base, gait, feet)
    placed_feet = np.stack([steps[:, sole].mean(axis=1)[:, [0, 2]] for sole in soles], axis=1)
    roots = steady_stride(stride_path(placed_feet), steps, base)
    weights, normals = skin_weights(base), vertex_normals(base)
    shape = anatomy(base, normals, weights)
    pin_feet(steps, base, gait, roots, lift, shape, normals, weights)
    # Place the whole track once: turn it by ROUTE_YAW, then put the centre of
    # the hips' lap at LAP_CENTRE. Camera, lens and horizon stay fixed.
    c_route, s_route = math.cos(ROUTE_YAW), math.sin(ROUTE_YAW)
    lap_keys = np.arange(LAP_START, LAP_START + LAP)
    lap_yaw = np.array([heading(k) for k in lap_keys])
    hips = roots[lap_keys] + 6144 * np.column_stack((np.sin(lap_yaw), np.cos(lap_yaw)))
    centre = hips.mean(axis=0)
    offset_x = LAP_CENTRE[0] - (c_route * centre[0] + s_route * centre[1])
    offset_z = LAP_CENTRE[1] - (-s_route * centre[0] + c_route * centre[1])
    poses = list(trail_poses(base, gait, steps, lift, vault, brow, anim, shape=shape))
    assert np.allclose(poses[-1], poses[LAP_START], atol=1e-7, rtol=0)
    targets = [np.asarray(list(trail_poses(base, gait, steps, lift, vault, brow, anim, shape=shape, **control)))
               for control in (dict(look=4096), dict(look=-4096), dict(body=1), dict(tail=1))]
    key_times = presentation_time(np.arange(len(poses)))
    sample_count = int(key_times[-1])
    lap_sample = int(key_times[LAP_START])
    pose_bank = bytearray()
    records = bytearray(struct.pack(">4I", lap_sample, FOCAL_X, FOCAL_Y, CENTRE_Y))
    shadow_index = bytearray()
    shadows = bytearray()
    for sample in range(sample_count):
        # Interpolate geometry, root and yaw at the same source time.
        key = np.searchsorted(key_times, sample, side="right") - 1
        t = (sample - key_times[key]) / (key_times[key + 1] - key_times[key])
        tx, z = roots[key] + t * (roots[key + 1] - roots[key])
        body_y = (1 - t) * lift[key % 32] + t * lift[(key + 1) % 32]
        angle = heading(key + t) + ROUTE_YAW
        tx, z = c_route * tx + s_route * z + offset_x, -s_route * tx + c_route * z + offset_z
        c, s = math.cos(angle), math.sin(angle)
        # The yaw puts model +Z along the horizontal tangent. Apply the
        # same camera pitch to its three axes, translation and shadow.
        yx, zx = pitch_view(0, -s)
        yy, zy = pitch_view(1, 0)
        yz, zz = pitch_view(0, -c)
        matrix = (c, 0, -s, yx, yy, yz, zx, zy, zz)
        ty, tz = pitch_view(CAMERA_HEIGHT + body_y, z)
        q23 = [round(v * ((1 << 23) - 1)) for v in matrix]
        records.extend(struct.pack(">12i", *q23, round(tx), round(ty), round(tz)))
        records.extend(struct.pack(">IH", len(pose_bank), round(angle * 65536 / math.tau) & 65535))
        pose = np.rint(poses[key] + t * (poses[key + 1] - poses[key]))
        assert pose.min() >= -32768 and pose.max() <= 32767
        pose_bank.extend(pose.astype(">i2").tobytes())
        # Store difference shapes in contiguous vertex runs. The 030
        # supplies their weights each frame before the normal gait upload.
        for shape in targets:
            delta = np.rint(shape[key] + t * (shape[key + 1] - shape[key])) - pose
            assert np.max(np.abs(delta)) < 32768
            active = np.any(delta != 0, axis=1)
            edges = np.flatnonzero(np.diff(np.r_[False, active, False])).reshape(-1, 2)
            for first, end in edges:
                pose_bank.extend(struct.pack(">HH", first * 6, (end - first) * 3))
                pose_bank.extend(delta[first:end].astype(">i2").tobytes())
            pose_bank.extend(bytes(4))
        hip_x = tx + 6144*s
        depth = z + 6144*c
        # Only geometry is baked. The live renderer darkens the ground first,
        # then draws the fully textured mesh over it.
        shadow_index.extend(struct.pack(">I", 4*sample_count + len(shadows)))
        for scale in (1.0, 0.77, 0.51):
            rows = shadow_rows(hip_x, depth, c, s, scale)
            if rows:
                y0, y1 = rows[0][0], rows[-1][0]
                assert len(rows) == y1 - y0 + 1
            if scale == 1.0:
                box = (min(x for _, x, _ in rows), max(x for _, _, x in rows)-1,
                       y0, y1) if rows else (0, 0, 1, 0)
                shadows.extend(struct.pack(">4H", *box))
            shadows.extend(struct.pack(">Hh", rows[0][0] if rows else 0, len(rows)-1))
            for _, left, right in rows:
                shadows.extend(struct.pack(">HH", left*2, (right-left)//2-1))
    Path(output).write_bytes(records)
    Path(shadow_output).write_bytes(shadow_index + shadows)
    Path(pose_output).write_bytes(pose_bank)


if __name__ == "__main__":
    main(*sys.argv[1:])
