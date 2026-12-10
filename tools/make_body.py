# Copyright 2026 大川. SPDX-License-Identifier: Apache-2.0
"""指ボーン入りの全身人型モデル body.glb を生成する。
正面 +Z、上 +Y、Aポーズ。ボーン名は Mixamo 風 (Hips, LeftArm, LeftHandIndex1 ...)。
各指の関節はローカル X 軸まわりで手のひら側(ローカル +Z)に曲がる。"""
import json
import struct

import numpy as np


# ---------------- 数学 ----------------
def quat_axis(axis, ang):
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    s = np.sin(ang / 2)
    return np.array([axis[0] * s, axis[1] * s, axis[2] * s, np.cos(ang / 2)])


def quat_mul(a, b):
    x1, y1, z1, w1 = a
    x2, y2, z2, w2 = b
    return np.array([
        w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
        w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
        w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
        w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2])


def quat_mat(q):
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def mat_quat(m):
    t = np.trace(m)
    if t > 0:
        s = np.sqrt(t + 1) * 2
        q = [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s, (m[1, 0] - m[0, 1]) / s, s / 4]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1 + m[0, 0] - m[1, 1] - m[2, 2]) * 2
        q = [s / 4, (m[0, 1] + m[1, 0]) / s, (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s]
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1 + m[1, 1] - m[0, 0] - m[2, 2]) * 2
        q = [(m[0, 1] + m[1, 0]) / s, s / 4, (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s]
    else:
        s = np.sqrt(1 + m[2, 2] - m[0, 0] - m[1, 1]) * 2
        q = [(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s, s / 4, (m[1, 0] - m[0, 1]) / s]
    q = np.array(q)
    return q / np.linalg.norm(q)


def trs(t, q):
    m = np.eye(4)
    m[:3, :3] = quat_mat(q)
    m[:3, 3] = t
    return m


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def frame(y_dir, z_hint):
    """ローカル +Y を y_dir に、+Z をできるだけ z_hint に向けた回転行列"""
    y = unit(y_dir)
    z = np.asarray(z_hint, float)
    z = unit(z - y * (y @ z))
    x = np.cross(y, z)
    return np.column_stack([x, y, z])


# ---------------- 骨格 ----------------
bones = []  # dict(name, parent, W: 4x4 ワールド行列)


def add_world(name, parent, pos, R=np.eye(3)):
    W = np.eye(4)
    W[:3, :3] = R
    W[:3, 3] = pos
    bones.append(dict(name=name, parent=parent, W=W))
    return len(bones) - 1


def add_local(name, parent, t, q=(0, 0, 0, 1)):
    W = bones[parent]["W"] @ trs(np.array(t, float), np.array(q, float))
    bones.append(dict(name=name, parent=parent, W=W))
    return len(bones) - 1


def pos(i):
    return bones[i]["W"][:3, 3]


# 体幹
hips = add_world("Hips", None, (0, 0.95, 0))
spine = add_world("Spine", hips, (0, 1.05, 0))
spine1 = add_world("Spine1", spine, (0, 1.17, 0))
spine2 = add_world("Spine2", spine1, (0, 1.30, 0))
neck = add_world("Neck", spine2, (0, 1.45, 0))
head = add_world("Head", neck, (0, 1.53, 0))

ARM_DOWN = np.radians(60)  # 水平から下げる角度(Aポーズ)
HAND_SCALE = 0.95
FINGERS = {
    # name: (付け根位置 [手ローカル], 各関節の長さ, 付け根の太さ)
    "Index":  ((0.031, 0.093, 0.0), (0.040, 0.024, 0.020), 0.0086),
    "Middle": ((0.010, 0.096, 0.0), (0.045, 0.028, 0.021), 0.0089),
    "Ring":   ((-0.011, 0.092, 0.0), (0.042, 0.026, 0.020), 0.0083),
    "Pinky":  ((-0.031, 0.084, 0.0), (0.032, 0.020, 0.018), 0.0072),
}
THUMB_LENS = (0.036, 0.031, 0.025)
THUMB_Q = quat_mul(quat_axis((0, 0, 1), -0.75), quat_axis((0, 1, 0), -0.9))  # 右手用

segs = []       # (bone, 長さ, 太さ始点, 太さ終点, 材質)
hand_roots = []

for side, sx in (("Left", 1), ("Right", -1)):
    # 腕: キャラクターの左は +X
    d = unit((sx * np.cos(ARM_DOWN), -np.sin(ARM_DOWN), 0))
    front = (0, 0, 1)
    sh_pos = np.array((sx * 0.035, 1.42, 0))
    arm_pos = np.array((sx * 0.175, 1.405, 0))
    sh = add_world(f"{side}Shoulder", spine2, sh_pos, frame(arm_pos - sh_pos, front))
    arm = add_world(f"{side}Arm", sh, arm_pos, frame(d, front))
    fore = add_world(f"{side}ForeArm", arm, arm_pos + d * 0.27, frame(d, front))
    # 手のひらは体の内側・下向き(ローカル +Z)、親指は前を向く
    palm_dir = unit((-sx * np.sin(ARM_DOWN), -np.cos(ARM_DOWN), 0))
    hand = add_world(f"{side}Hand", fore, arm_pos + d * 0.51, frame(d, palm_dir))
    hand_roots.append(hand)
    segs += [(sh, 0.12, 0.048, 0.05, 1), (arm, 0.25, 0.05, 0.043, 1), (fore, 0.23, 0.041, 0.031, 0)]

    # 指(右手の定義を左右反転: x → -x)
    mx = -1 if side == "Right" else 1
    mirror_x = 1 if side == "Right" else -1
    s = HAND_SCALE
    for fname, (base, lens, r0) in FINGERS.items():
        parent = hand
        r = r0 * s
        for k, L in enumerate(lens):
            t = (mirror_x * base[0] * s, base[1] * s, base[2] * s) if k == 0 else (0, lens[k - 1] * s, 0)
            b = add_local(f"{side}Hand{fname}{k + 1}", parent, t)
            segs.append((b, L * s, r, r * 0.9, 0))
            parent = b
            r *= 0.9
    tq = THUMB_Q if side == "Right" else THUMB_Q * np.array([1, -1, -1, 1])
    parent = hand
    r = 0.0115 * s
    for k, L in enumerate(THUMB_LENS):
        if k == 0:
            b = add_local(f"{side}HandThumb1", parent, (mirror_x * 0.033 * s, 0.018 * s, 0.004 * s), tq)
        else:
            b = add_local(f"{side}HandThumb{k + 1}", parent, (0, THUMB_LENS[k - 1] * s, 0))
        segs.append((b, L * s, r, r * 0.88, 0))
        parent = b
        r *= 0.88

    # 脚
    leg_front = (0, 0, 1)
    up = add_world(f"{side}UpLeg", hips, (sx * 0.09, 0.91, 0), frame((0, -1, 0), leg_front))
    knee = add_world(f"{side}Leg", up, (sx * 0.095, 0.50, 0.005), frame((0, -1, 0), leg_front))
    foot = add_world(f"{side}Foot", knee, (sx * 0.1, 0.085, 0), frame((0, -0.45, 1), (0, 1, 0)))
    toe = add_world(f"{side}ToeBase", foot, (sx * 0.1, 0.03, 0.12), frame((0, 0, 1), (0, 1, 0)))
    segs += [(up, 0.41, 0.078, 0.056, 2), (knee, 0.41, 0.053, 0.042, 2),
             (foot, 0.12, 0.045, 0.042, 3), (toe, 0.05, 0.04, 0.035, 3)]

world = [b["W"] for b in bones]

# ---------------- メッシュ ----------------
P, N, J = [], [], []
IDX = {}  # 材質 → インデックス列
MATERIALS = [
    ("Skin",  [0.93, 0.72, 0.60, 1.0], 0.55),
    ("Shirt", [0.25, 0.45, 0.75, 1.0], 0.8),
    ("Pants", [0.18, 0.19, 0.23, 1.0], 0.85),
    ("Shoes", [0.10, 0.10, 0.11, 1.0], 0.5),
    ("Eyes",  [0.08, 0.07, 0.07, 1.0], 0.2),
    ("Hair",  [0.28, 0.18, 0.12, 1.0], 0.7),
]


def emit(geo, bone, mat, off=(0, 0, 0)):
    verts, norms, faces = geo
    base = len(P)
    M = world[bone]
    for v, n in zip(verts, norms):
        P.append((M @ np.append(np.asarray(v) + off, 1))[:3])
        nn = M[:3, :3] @ n
        N.append(nn / np.linalg.norm(nn))
        J.append(bone)
    IDX.setdefault(mat, []).extend(base + i for f in faces for i in f)


def capsule(L, r0, r1, flat=0.85, seg=16, rings=6):
    """+Y に伸びる先細りカプセル(Z 方向に flat 倍)"""
    rows = []
    for i in range(rings, 0, -1):
        a = (np.pi / 2) * i / rings
        rows.append((-r0 * np.sin(a), r0 * np.cos(a), -np.sin(a), np.cos(a)))
    rows += [(0.0, r0, 0.0, 1.0), (L, r1, 0.0, 1.0)]
    for i in range(1, rings + 1):
        a = (np.pi / 2) * i / rings
        rows.append((L + r1 * np.sin(a), r1 * np.cos(a), np.sin(a), np.cos(a)))
    verts, norms = [], []
    for y, rad, ny, nr in rows:
        for j in range(seg):
            th = 2 * np.pi * j / seg
            c, s = np.cos(th), np.sin(th)
            verts.append(np.array([rad * c, y, rad * s * flat]))
            norms.append(np.array([nr * c, ny, nr * s / flat]))
    faces = []
    for i in range(len(rows) - 1):
        for j in range(seg):
            a, b = i * seg + j, i * seg + (j + 1) % seg
            c_, d = a + seg, b + seg
            faces += [(a, c_, b), (b, c_, d)]
    return verts, norms, faces


def sphere(r, flat=1.0):
    return capsule(0.0, r, r, flat, seg=16, rings=8)


def ellipse_tube(y0, y1, sections, seg=28):
    """y0→y1 の楕円断面の筒。sections: [(t, a, b, zoff)] t は 0〜1"""
    verts, norms, faces = [], [], []
    for t, a, b, zo in sections:
        y = y0 + (y1 - y0) * t
        for j in range(seg):
            th = 2 * np.pi * j / seg
            c, s = np.cos(th), np.sin(th)
            verts.append(np.array([a * c, y, b * s + zo]))
            norms.append(np.array([c / a, 0, s / b]))
    n = len(sections)
    for i in range(n - 1):
        for j in range(seg):
            a, b = i * seg + j, i * seg + (j + 1) % seg
            faces += [(a, a + seg, b), (b, a + seg, b + seg)]
    for end, ny in ((0, -1), (n - 1, 1)):
        center = np.mean(verts[end * seg:(end + 1) * seg], axis=0)
        ci = len(verts)
        verts.append(center)
        norms.append(np.array([0, ny, 0.0]))
        for j in range(seg):
            a, b = end * seg + j, end * seg + (j + 1) % seg
            faces.append((ci, a, b) if ny < 0 else (ci, b, a))
    return verts, norms, faces


# 胴体(シャツ)と腰(パンツ)
emit(ellipse_tube(-0.36, 0.17, [
    (0.00, 0.150, 0.100, 0.0),
    (0.25, 0.138, 0.095, 0.0),
    (0.55, 0.160, 0.105, 0.005),
    (0.80, 0.175, 0.110, 0.005),
    (0.95, 0.150, 0.090, 0.0),
    (1.00, 0.100, 0.070, 0.0),
]), spine2, 1)
emit(ellipse_tube(-0.10, 0.03, [
    (0.0, 0.140, 0.100, 0.0),
    (0.6, 0.160, 0.105, 0.0),
    (1.0, 0.155, 0.102, 0.0),
]), hips, 2)

# 首と頭
emit(capsule(0.07, 0.045, 0.043, 1.0), neck, 0)
emit(capsule(0.03, 0.095, 0.095, 0.95), head, 0, (0, 0.085, 0))
emit(capsule(0.03, 0.101, 0.101, 0.95), head, 5, (0, 0.105, -0.012))
for ex in (0.035, -0.035):
    emit(sphere(0.014), head, 4, (ex, 0.11, 0.08))

# 手のひら
for hand in hand_roots:
    s = HAND_SCALE
    emit(ellipse_tube(-0.012 * s, 0.098 * s, [
        (0.00, 0.028 * s, 0.017 * s, 0.0),
        (0.20, 0.036 * s, 0.016 * s, 0.001 * s),
        (0.60, 0.046 * s, 0.015 * s, 0.002 * s),
        (0.88, 0.046 * s, 0.013 * s, 0.001 * s),
        (1.00, 0.040 * s, 0.010 * s, 0.0),
    ]), hand, 0)

# 手足・指のカプセル
for b, L, r0, r1, mat in segs:
    emit(capsule(L, r0, r1, 0.85 if mat != 3 else 0.7), b, mat)

# ---------------- GLB 書き出し ----------------
P = np.array(P, np.float32)
N = np.array(N, np.float32)
joints = np.zeros((len(J), 4), np.uint16)
joints[:, 0] = J
weights = np.zeros((len(J), 4), np.float32)
weights[:, 0] = 1.0
ibm = np.array([np.linalg.inv(w).T.flatten() for w in world], np.float32)  # 列優先

bin_parts, views, accessors = [], [], []
offset = 0


def add(arr, comp, typ, target=None, minmax=False):
    global offset
    data = arr.tobytes()
    pad = (-len(data)) % 4
    views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(data),
                  **({"target": target} if target else {})})
    bin_parts.append(data + b"\0" * pad)
    offset += len(data) + pad
    acc = {"bufferView": len(views) - 1, "componentType": comp,
           "count": int(arr.shape[0]), "type": typ}
    if minmax:
        acc["min"] = arr.min(axis=0).tolist()
        acc["max"] = arr.max(axis=0).tolist()
    accessors.append(acc)
    return len(accessors) - 1


attrs = {"POSITION": add(P, 5126, "VEC3", 34962, True),
         "NORMAL": add(N, 5126, "VEC3", 34962),
         "JOINTS_0": add(joints, 5123, "VEC4", 34962),
         "WEIGHTS_0": add(weights, 5126, "VEC4", 34962)}
prims = [{"attributes": attrs, "indices": add(np.array(IDX[m], np.uint32), 5125, "SCALAR", 34963),
          "material": m} for m in sorted(IDX)]
a_ibm = add(ibm, 5126, "MAT4")

nodes = []
for i, b in enumerate(bones):
    local = b["W"] if b["parent"] is None else np.linalg.inv(world[b["parent"]]) @ b["W"]
    node = {"name": b["name"], "translation": local[:3, 3].tolist(),
            "rotation": mat_quat(local[:3, :3]).tolist()}
    kids = [j for j, c in enumerate(bones) if c["parent"] == i]
    if kids:
        node["children"] = kids
    nodes.append(node)
mesh_node = len(nodes)
nodes.append({"name": "BodyMesh", "mesh": 0, "skin": 0})

gltf = {
    "asset": {"version": "2.0", "generator": "make_body.py"},
    "scene": 0,
    "scenes": [{"nodes": [0, mesh_node]}],
    "nodes": nodes,
    "meshes": [{"name": "Body", "primitives": prims}],
    "materials": [{"name": n, "pbrMetallicRoughness": {
        "baseColorFactor": c, "metallicFactor": 0.0, "roughnessFactor": r}} for n, c, r in MATERIALS],
    "skins": [{"joints": list(range(len(bones))), "inverseBindMatrices": a_ibm, "skeleton": 0}],
    "accessors": accessors,
    "bufferViews": views,
    "buffers": [{"byteLength": offset}],
}

js = json.dumps(gltf, separators=(",", ":")).encode()
js += b" " * ((-len(js)) % 4)
binary = b"".join(bin_parts)
glb = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(binary))
glb += struct.pack("<II", len(js), 0x4E4F534A) + js
glb += struct.pack("<II", len(binary), 0x004E4942) + binary
if __name__ == "__main__":
    import os
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "brainpuppet", "web", "models", "body.glb")
    open(out, "wb").write(glb)
    print(f"body.glb: {len(bones)} bones, {len(P)} verts, "
          f"{sum(len(v) for v in IDX.values()) // 3} tris, {len(glb)} bytes, "
          f"height {P[:, 1].min():.3f}〜{P[:, 1].max():.3f} m")
