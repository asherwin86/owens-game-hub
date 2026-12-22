"""Builds one looping 3D "toy world" per game and renders it with a see-through background.

    E:\\Blender\\blender.exe -b --factory-startup -P tools/render_worlds.py -- --out <folder> [--only a,b] [--still]

--still renders one frame per game (quick look). Otherwise it renders FRAMES frames per game
into <out>/<game>/0000.png ... which tools/encode_worlds.py turns into looping videos.
Every motion below is a function of t in [0, 1) that ends where it started, so loops are seamless.
"""
import math
import os
import random
import sys

import bpy
from mathutils import Vector

ARGS = sys.argv[sys.argv.index("--") + 1:]


def arg(name, default=None):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else default


OUT = arg("--out")
ONLY = [x for x in (arg("--only") or "").split(",") if x]
STILL = "--still" in ARGS
FRAMES = 72
W, H = 800, 600
TAU = math.tau
CARS = "E:/traffic/assets/"
HCARS = "E:/bigest highway/assets/models/"
SPACE_CAR = "E:/space city racing/Art/Blender/SpaceCar.blend"

# ---------------------------------------------------------------- helpers
_mats = {}
ANIM = []          # functions called with t every frame


def lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def mat(hexcol, rough=0.55, metal=0.0, emit=0.0):
    key = (hexcol, rough, metal, emit)
    if key in _mats:
        return _mats[key]
    rgb = [lin(int(hexcol[i:i + 2], 16) / 255) for i in (1, 3, 5)]
    m = bpy.data.materials.new(hexcol)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*rgb, 1)
        b.inputs["Emission Strength"].default_value = emit
    _mats[key] = m
    return m


def finish(o, m, bevel=0.0, smooth=False, parent=None):
    o.data.materials.clear()
    o.data.materials.append(m if not isinstance(m, str) else mat(m))
    if bevel:
        b = o.modifiers.new("b", "BEVEL")
        b.width, b.segments, b.limit_method = bevel, 3, "ANGLE"
        smooth = True
    if smooth:
        for p in o.data.polygons:
            p.use_smooth = True
        if bevel:
            w = o.modifiers.new("w", "WEIGHTED_NORMAL")
            w.keep_sharp = True
    if parent:
        o.parent = parent
    return o


def box(size, loc, m, bevel=0.04, parent=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(o, m, min(bevel, min(size) * 0.45), parent=parent)


def cyl(r, h, loc, m, bevel=0.03, parent=None, rot=(0, 0, 0), v=40, r2=None):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, rotation=rot, vertices=v)
    else:
        bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=h, location=loc, rotation=rot, vertices=v)
    return finish(bpy.context.object, m, min(bevel, h * 0.4), parent=parent)


def ball(r, loc, m, parent=None, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=36, ring_count=20)
    bpy.context.object.scale = scale
    return finish(bpy.context.object, m, smooth=True, parent=parent)


def ring(r, w, loc, m, parent=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=w, location=loc, rotation=rot,
                                     major_segments=72, minor_segments=16)
    return finish(bpy.context.object, m, smooth=True, parent=parent)


def empty(loc=(0, 0, 0), parent=None):
    o = bpy.data.objects.new("e", None)
    bpy.context.scene.collection.objects.link(o)
    o.location = loc
    o.parent = parent
    return o


def words(s, size, loc, m, depth=0.12, parent=None, rot=(math.pi / 2, 0, 0)):
    bpy.ops.object.text_add(location=loc, rotation=rot)
    o = bpy.context.object
    o.data.body = s
    o.data.size = size
    o.data.extrude = depth
    o.data.bevel_depth = min(0.025, size * 0.014)
    o.data.bevel_resolution = 3
    o.data.align_x, o.data.align_y = "CENTER", "CENTER"
    for f in ("C:/Windows/Fonts/ariblk.ttf",):
        if os.path.exists(f):
            o.data.font = bpy.data.fonts.load(f, check_existing=True)
    o.data.materials.append(mat(m) if isinstance(m, str) else m)
    o.parent = parent
    return o


def flat_ring(r0, r1, z, m, squash=1.0, n=96):
    """A flat road ring (r0..r1), stretched along X by squash."""
    v, f = [], []
    for i in range(n):
        a = TAU * i / n
        for r in (r0, r1):
            v.append((math.cos(a) * (r + squash - 1), math.sin(a) * r, z))
    for i in range(n):
        a, b = 2 * i, 2 * ((i + 1) % n)
        f.append((a, a + 1, b + 1, b))
    me = bpy.data.meshes.new("ring")
    me.from_pydata(v, [], f)
    o = bpy.data.objects.new("ring", me)
    bpy.context.scene.collection.objects.link(o)
    return finish(o, m)


def model(path, length, paint=None):
    """Import a .glb (its nose is +Y), stand it on z=0, centre it, make it `length` long, nose to +X."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=path)
    new = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    lo, hi = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for o in new:
        if o.type == "MESH":
            for c in o.bound_box:
                p = o.matrix_world @ Vector(c)
                lo = Vector(map(min, lo, p))
                hi = Vector(map(max, hi, p))
    dim, mid = hi - lo, (hi + lo) / 2
    along_y = dim.y > dim.x
    root, fix = empty(), empty()
    fix.parent = root
    k = length / max(dim.x, dim.y)
    fix.scale = (k, k, k)
    fix.rotation_euler.z = (-math.pi / 2 if along_y else 0)
    off = empty((-mid.x, -mid.y, -lo.z), fix)
    for o in new:
        if o.parent is None or o.parent not in new:
            o.parent = off
        if paint and o.type == "MESH":
            for sl in o.material_slots:
                if sl.material and sl.material.name.startswith("paint"):
                    sl.material = mat(paint, 0.35)
    return root


def base(col, size=4.6, side=None, thick=0.4):
    box((size, size, thick), (0, 0, -thick / 2), col, 0.12)
    if side:
        box((size - 0.1, size - 0.1, thick * 0.9), (0, 0, -thick * 1.2), side, 0.12)


def tree(loc, s=1.0, col="#3E9B4F"):
    cyl(0.05 * s, 0.3 * s, (loc[0], loc[1], loc[2] + 0.15 * s), "#7A5230", 0.01)
    cyl(0.28 * s, 0.5 * s, (loc[0], loc[1], loc[2] + 0.5 * s), col, 0.02, r2=0.02, v=10)
    cyl(0.21 * s, 0.42 * s, (loc[0], loc[1], loc[2] + 0.78 * s), col, 0.02, r2=0.01, v=10)


def house(loc, wall="#F2E3C6", roof="#B5483A", s=1.0, rot=0.0):
    e = empty(loc)
    e.scale = (s, s, s)
    e.rotation_euler.z = rot
    box((1.1, 0.9, 0.7), (0, 0, 0.35), wall, 0.02, e)
    me = bpy.data.meshes.new("roof")
    a, b, h = 0.66, 0.56, 0.5
    me.from_pydata([(-a, -b, 0), (a, -b, 0), (a, b, 0), (-a, b, 0), (-a, 0, h), (a, 0, h)], [],
                   [(0, 1, 5, 4), (2, 3, 4, 5), (0, 4, 3), (1, 2, 5), (0, 3, 2, 1)])
    o = bpy.data.objects.new("roof", me)
    bpy.context.scene.collection.objects.link(o)
    o.location = (0, 0, 0.68)
    finish(o, roof, 0.03, parent=e)
    box((0.2, 0.04, 0.42), (-0.22, -0.455, 0.21), "#5B3A29", 0.01, e)
    box((0.26, 0.04, 0.24), (0.22, -0.455, 0.42), mat("#FFE9A8", emit=0.6), 0.01, e)
    return e


def tower(x, y, w, h, col, glow="#FFE9A8", z=0.0, em=0.7, parent=None):
    box((w, w, h), (x, y, z + h / 2), col, 0.03, parent)
    n = max(1, int(h / 0.32))
    for i in range(n):
        zz = z + 0.2 + i * 0.32
        if zz > z + h - 0.12:
            break
        for k in (-1, 0, 1):
            g = mat(glow, emit=em)
            box((w * 0.18, 0.02, 0.13), (x + k * w * 0.28, y - w / 2 - 0.005, zz), g, 0, parent)
            box((0.02, w * 0.18, 0.13), (x + w / 2 + 0.005, y + k * w * 0.28, zz), g, 0, parent)


def runner(col, skin="#F2C9A0", s=1.0, hat=None, stripes=None):
    """A little running person. Returns (root, swing) where swing(phase) moves arms and legs."""
    e = empty()
    e.scale = (s, s, s)
    b = empty((0, 0, 0), e)
    cyl(0.13, 0.34, (0, 0, 0.45), col, 0.05, b)
    if stripes:
        for z in (0.36, 0.45, 0.54):
            cyl(0.134, 0.04, (0, 0, z), stripes, 0.0, b)
    ball(0.14, (0, 0, 0.76), skin, b)
    if hat:
        ball(0.147, (0, 0, 0.785), hat, b, (1, 1, 0.8))
        ball(0.12, (0.05, 0, 0.745), skin, b)
    for sy in (-1, 1):
        ball(0.022, (0.128, 0.05 * sy, 0.77), "#1B1B22", b)
    limbs = []
    for sy in (-1, 1):
        for z, l, c, w, sgn in ((0.3, 0.28, "#2E3350", 0.05, sy), (0.57, 0.26, col, 0.04, -sy)):
            y = sy * (0.07 if z < 0.4 else 0.17)
            p = empty((0, y, z), b)
            cyl(w, l, (0, 0, -l / 2), c, 0.03, p, v=16)
            limbs.append((p, sgn))

    def swing(ph):
        for p, sgn in limbs:
            p.rotation_euler.y = math.sin(ph) * 0.9 * sgn
        b.location.z = abs(math.sin(ph)) * 0.06
        b.rotation_euler.y = 0.15
    return e, swing


def kart(col, s=1.0, helmet="#F5F5F5"):
    e = empty()
    e.scale = (s, s, s)
    box((0.62, 0.3, 0.12), (0, 0, 0.13), col, 0.05, e)
    box((0.2, 0.4, 0.07), (0.3, 0, 0.11), col, 0.03, e)
    box((0.06, 0.42, 0.05), (-0.32, 0, 0.32), "#F5F5F5", 0.02, e)
    box((0.05, 0.05, 0.16), (-0.3, 0, 0.22), "#22242C", 0.01, e)
    for x in (-0.21, 0.23):
        for y in (-0.21, 0.21):
            cyl(0.1, 0.1, (x, y, 0.1), "#22242C", 0.02, e, (math.pi / 2, 0, 0), 24)
    cyl(0.1, 0.2, (-0.06, 0, 0.28), "#2E3350", 0.04, e)
    ball(0.12, (-0.05, 0, 0.45), helmet, e)
    box((0.03, 0.16, 0.06), (0.055, 0, 0.46), "#1B1B22", 0.01, e)
    return e


def pulse(t, n=1, ph=0.0):
    return 0.5 - 0.5 * math.cos(TAU * (n * t + ph))


def lerp(a, b, k):
    return a + (b - a) * k


def ease(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def seg(t, a, b):
    """0..1 while t goes from a to b."""
    return ease((t - a) / (b - a))


def drive_lane(objs, y, z=0.0, half=2.15, direction=1, laps=1, scales=None):
    """Cars roll across the tile, popping up and down like toys at the edges."""
    n = len(objs)

    def go(t):
        for i, o in enumerate(objs):
            u = (t * laps + i / n) % 1.0
            x = lerp(-half, half, u) * direction
            k = min(ease(u / 0.09), ease((1 - u) / 0.09))
            k = max(k, 0.001)
            o.location = (x, y, z)
            o.scale = (k, k, k)
            o.rotation_euler.z = 0 if direction > 0 else math.pi
    ANIM.append(go)


def dashes(y, z, n=6, half=2.2, laps=0, m="#F5F5F5", size=(0.32, 0.05, 0.02)):
    for i in range(n):
        box(size, (lerp(-half, half, (i + 0.5) / n), y, z), m, 0)


def on_loop(objs, rx, ry, z=0.0, laps=1, lean=0.0):
    n = len(objs)

    def go(t):
        for i, (o, dr) in enumerate(objs):
            a = TAU * (t * laps + i / n)
            x, y = math.cos(a) * (rx + dr), math.sin(a) * (ry + dr)
            dx, dy = -math.sin(a) * (rx + dr), math.cos(a) * (ry + dr)
            o.location = (x, y, z)
            o.rotation_euler = (lean, 0, math.atan2(dy, dx))
    ANIM.append(go)


def checker(cx, cy, z, n, m, s=0.13, vertical=False, parent=None):
    for i in range(n):
        for j in range(m):
            c = "#F7F7F7" if (i + j) % 2 else "#16181F"
            if vertical:
                box((0.03, s, s), (cx, cy + (i - n / 2 + 0.5) * s, z + j * s), c, 0, parent)
            else:
                box((s, s, 0.02), (cx + (j - m / 2 + 0.5) * s, cy + (i - n / 2 + 0.5) * s, z), c, 0, parent)


# ---------------------------------------------------------------- worlds
def traffic():
    base("#6DB65B", side="#7A5B3E")
    box((4.6, 2.5, 0.06), (0, -0.35, 0.02), "#3C4049", 0.01)
    for y in (-0.93, -0.1 + 0.33):
        dashes(y, 0.06)
    for y in (-1.52, 0.82):
        box((4.6, 0.05, 0.02), (0, y, 0.06), "#F5F5F5", 0)
    names = ["basic_car", "sedan", "suv", "van", "truck", "sports_car"]
    ln = {"truck": 1.25, "van": 0.95}
    rows = [(-1.22, ["sedan", "van", "basic_car"]), (-0.35, ["truck", "suv", "sedan"]), (0.52, ["sports_car", "basic_car", "van"])]
    for y, row in rows:
        drive_lane([model(CARS + n + ".glb", ln.get(n, 0.88)) for n in row], y, 0.06)
    tree((-1.7, 1.6, 0)), tree((0.4, 1.75, 0), 1.2), tree((1.8, 1.45, 0), 0.9), tree((-0.7, 1.35, 0), 0.8)
    fly = model(CARS + "flying_car.glb", 1.5)

    def go(t):
        fly.location = (math.sin(TAU * t) * 0.5, -0.3, 1.75 + math.sin(TAU * 2 * t) * 0.1)
        fly.rotation_euler = (math.sin(TAU * t) * 0.12, math.cos(TAU * t) * -0.08, 0)
    ANIM.append(go)


def highway():
    g = empty((0, 0, 0.35))
    ball(1.72, (0, 0, 0), "#3B8FE0", g)
    rnd = random.Random(4)
    for k in range(6):
        for (la, lo, r) in ((0.95, 0.1, 0.62), (-0.98, 0.5, 0.55), (1.2, 0.75, 0.45)):
            a = TAU * (k + lo) / 6
            p = Vector((math.cos(la) * math.cos(a), math.sin(la), math.cos(la) * math.sin(a))) * 1.42
            ball(r, p, "#5FB45A", g)
    cyl(1.86, 1.75, (0, 0, 0), "#3A3E47", 0.05, g, (math.pi / 2, 0, 0), 96)
    for k in range(36):
        a = TAU * k / 36
        for y in (-0.6, -0.3, 0, 0.3, 0.6):
            box((0.17, 0.028, 0.02), (math.cos(a) * 1.862, y, math.sin(a) * 1.862), "#F5F5F5", 0, g, (0, math.pi / 2 - a, 0))
    for k in range(6):
        for i, (h, y) in enumerate(((0.55, 1.06), (0.36, 1.2), (0.5, -1.08), (0.3, -1.2))):
            a = TAU * (k + i * 0.21 + (0.1 if y < 0 else 0)) / 6
            r = 1.36 + h / 2
            box((0.2, 0.2, h), (math.cos(a) * r, y, math.sin(a) * r), ("#F2D9A0", "#E88A6A", "#E9EEF5", "#8FB7E8")[i], 0.02, g, (0, math.pi / 2 - a, 0))
    ANIM.append(lambda t: setattr(g.rotation_euler, "y", -TAU * t / 6))
    cars = [("volt", -0.45, -0.32, 0), ("aero", 0.15, 0.22, 1), ("bolt", 0.45, -0.38, 2), ("hauler", -0.15, 0.36, 3), ("trail", -0.75, 0.02, 4)]
    for n, y, off, i in cars:
        c = model(HCARS + n + ".glb", 0.62 if n != "hauler" else 0.85)

        def go(t, c=c, y=y, off=off, i=i):
            a = off + math.sin(TAU * t + i * 1.3) * 0.13
            c.location = (math.sin(a) * 1.865, y, 0.35 + math.cos(a) * 1.865)
            c.rotation_euler = (0, a, 0)
        ANIM.append(go)


def cashgrab():
    base("#3F8F57", side="#5B4630")
    box((4.6, 1.25, 0.05), (0, -1.5, 0.02), "#3A3E47", 0.01)
    dashes(-1.5, 0.05)
    box((0.4, 0.9, 0.03), (-0.55, -0.5, 0.02), "#D8CDB8", 0.01)
    house((0, 0.85, 0), "#F0DDB8", "#7D3F98", 1.75)
    tree((-1.85, 0.7, 0), 1.1), tree((1.85, 1.2, 0), 1.3), tree((-1.6, 1.8, 0), 0.9)
    v = empty((1.05, -1.45, 0.05))
    box((1.15, 0.68, 0.72), (-0.15, 0, 0.55), "#E9ECF2", 0.05, v)
    box((0.42, 0.64, 0.5), (0.66, 0, 0.42), "#FFB000", 0.07, v)
    box((0.05, 0.5, 0.2), (0.87, 0, 0.52), "#27303F", 0.01, v)
    words("$", 0.55, (-0.15, -0.35, 0.56), "#1E9E57", 0.01, v)
    for x in (-0.45, 0.55):
        for y in (-0.33, 0.33):
            cyl(0.15, 0.12, (x, y, 0.15), "#1D2028", 0.03, v, (math.pi / 2, 0, 0), 28)
    r, sw = runner("#F5F5F5", s=1.15, hat="#1D2028", stripes="#1D2028")
    bag = ball(0.2, (-0.25, 0, 0.72), "#B98B4E", r, (1, 1, 1.1))

    def go(t):
        # out of the door, down the path to the truck, then back for more
        k = seg(t, 0.02, 0.48) - seg(t, 0.52, 0.98)
        x, y = lerp(-0.55, 0.15, ease(max(0, k * 2 - 1))), lerp(0.0, -1.05, min(1, k * 1.3))
        r.location = (x, y, 0.03)
        back = 0.5 < t
        r.rotation_euler.z = -math.pi / 2 + (0.5 if k > 0.6 else 0) + (math.pi if back else 0)
        bag.scale = (0.001,) * 3 if back else (1, 1, 1.1)
        sw(TAU * 5 * t)
    ANIM.append(go)
    rnd = random.Random(2)
    for i in range(12):
        n = box((0.27, 0.14, 0.012), (0, 0, 0), "#5FD68A", 0)
        cyl(0.04, 0.016, (0, 0, 0), "#E9FFE9", 0, n, v=16)
        sx, ph, rr = rnd.uniform(-0.9, 0.9), i / 12, rnd.uniform(0, TAU)

        def fly(t, n=n, sx=sx, ph=ph, rr=rr):
            u = (t + ph) % 1
            n.location = (-0.5 + sx * u * 1.5, 0.1 - u * 0.6 + math.sin(rr) * u, 0.5 + 2.3 * u - 0.7 * u * u)
            n.rotation_euler = (rr + TAU * u, TAU * u, rr)
            k = max(0.001, min(1, u * 6, (1 - u) * 5))
            n.scale = (k, k, k)
        ANIM.append(fly)


def drone():
    base("#8CC26B", side="#6E6A72")
    box((4.6, 0.6, 0.04), (0, -1.55, 0.01), "#7FC4E8", 0.01)
    iron = "#A9714B"
    for sx in (-1, 1):
        for sy in (-1, 1):
            for z0, z1, a, b in ((0, 0.75, 0.62, 0.36), (0.75, 1.5, 0.36, 0.17), (1.5, 2.55, 0.17, 0.03)):
                p, q = Vector((sx * a, 0.35 + sy * a, z0)), Vector((sx * b, 0.35 + sy * b, z1))
                d = q - p
                o = box((0.11, 0.11, d.length + 0.04), (p + q) / 2, iron, 0.01)
                o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    for z, s in ((0.75, 0.92), (1.5, 0.5)):
        box((s, s, 0.09), (0, 0.35, z), "#8B5A3A", 0.02)
    for z, s in ((0.38, 0.98), (1.1, 0.56), (1.95, 0.24)):
        for sy in (-1, 1):
            box((s, 0.05, 0.05), (0, 0.35 + sy * s / 2, z), iron, 0)
            box((0.05, s, 0.05), (sy * s / 2, 0.35, z), iron, 0)
    cyl(0.025, 0.4, (0, 0.35, 2.75), iron, 0)
    for x, y, h, c in ((-1.7, 1.5, 0.8, "#EAD9C2"), (-1.75, 0.5, 0.55, "#D9C4A5"), (1.7, 1.5, 0.95, "#E3CDB0"), (1.75, 0.4, 0.6, "#F0E2CC"), (-0.9, 1.8, 0.6, "#D9C4A5"), (0.9, 1.8, 0.7, "#EAD9C2")):
        tower(x, y, 0.62, h, c, "#5D7FA6", em=0.05)
        box((0.66, 0.66, 0.12), (x, y, h + 0.05), "#5F7488", 0.04)
    for x in (-1.2, -0.3, 0.5, 1.3):
        tree((x, -1.0, 0), 0.6, "#4C9C50")
    d = empty()
    box((0.42, 0.3, 0.13), (0, 0, 0), "#F7F8FA", 0.05, d)
    ball(0.07, (0.2, 0, -0.04), "#1B1E27", d)
    rot = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            box((0.42, 0.045, 0.04), (sx * 0.26, sy * 0.22, 0.02), "#22262F", 0.01, d, (0, 0, sx * sy * 0.7))
            cyl(0.045, 0.1, (sx * 0.42, sy * 0.36, 0.06), "#FF5A36", 0.01, d, v=20)
            p = box((0.46, 0.045, 0.012), (sx * 0.42, sy * 0.36, 0.12), "#2F3542", 0, d)
            rot.append((p, sx * sy))
    cyl(0.008, 0.34, (0, 0, -0.22), "#22262F", 0, d, v=8)
    box((0.26, 0.26, 0.2), (0, 0, -0.46), "#C99A5B", 0.02, d)
    box((0.265, 0.05, 0.205), (0, 0, -0.46), "#FF5A36", 0.0, d)

    def go(t):
        a = TAU * t
        d.location = (math.cos(a) * 1.35, 0.15 + math.sin(a) * 1.2, 1.95 + math.sin(2 * a) * 0.14)
        d.rotation_euler = (0.16, 0.06, a + math.pi / 2)
        for p, s in rot:
            p.rotation_euler.z = s * TAU * 7.5 * t * 2
    ANIM.append(go)


def binday():
    base("#79B85E", side="#7A5B3E")
    box((4.6, 1.7, 0.05), (0, -1.0, 0.02), "#4A4F59", 0.01)
    dashes(-1.0, 0.05, 6, m="#FFD84A")
    box((4.6, 0.5, 0.07), (0, 0.13, 0.02), "#CFCBC2", 0.01)
    house((-1.35, 1.35, 0), "#F1D7B2", "#B5483A", 1.15)
    house((0.45, 1.4, 0), "#DCE6EE", "#4E6A8A", 1.15)
    tree((1.75, 1.35, 0), 1.2)
    tr = empty((0.1, -1.0, 0.05))
    G = "#1F9D5C"
    box((1.75, 0.85, 0.85), (-0.25, 0, 0.68), G, 0.07, tr)
    box((1.2, 0.6, 0.06), (-0.3, 0, 1.09), "#123F2A", 0.02, tr)
    box((0.62, 0.82, 0.86), (0.98, 0, 0.62), "#F7F8FA", 0.1, tr)
    box((0.05, 0.66, 0.32), (1.28, 0, 0.78), "#27303F", 0.02, tr)
    box((0.3, 0.02, 0.28), (1.02, -0.41, 0.8), "#27303F", 0.01, tr)
    for x in (-0.8, -0.35, 0.95):
        for y in (-0.38, 0.38):
            cyl(0.21, 0.16, (x, y, 0.2), "#1D2028", 0.04, tr, (math.pi / 2, 0, 0), 32)
            cyl(0.09, 0.17, (x, y, 0.2), "#C9CED8", 0.02, tr, (math.pi / 2, 0, 0), 20)
    words("BIN DAY", 0.27, (-0.27, -0.43, 0.72), "#FFFFFF", 0.004, tr)
    lids = ("#FFC800", "#E23B3B", "#5CC04A")
    for i, x in enumerate((-1.75, 1.35, 1.85)):
        box((0.27, 0.27, 0.42), (x, 0.13, 0.27), "#2B3340", 0.03)
        box((0.31, 0.31, 0.07), (x, 0.13, 0.51), lids[(i + 1) % 3], 0.02)
    arm = empty((-0.3, 0.42, 0.95), tr)
    box((0.11, 0.62, 0.11), (0, 0.3, 0), "#FF8A1F", 0.03, arm)
    b = empty((0, 0.62, -0.02), arm)
    box((0.3, 0.3, 0.46), (0, 0.08, -0.12), "#2B3340", 0.04, b)
    lid = empty((0, 0.23, 0.12), b)
    box((0.35, 0.35, 0.07), (0, -0.15, 0.02), "#FFC800", 0.02, lid)
    junk = []
    rnd = random.Random(5)
    for i in range(8):
        c = ("#4AA8FF", "#FFD84A", "#F5F5F5", "#FF6B5A")[i % 4]
        o = cyl(0.05, 0.16, (0, 0, 0), c, 0.01, tr, v=14) if i % 2 else box((0.13, 0.1, 0.1), (0, 0, 0), c, 0.01, tr)
        junk.append((o, rnd.uniform(-0.3, 0.3), rnd.uniform(-0.1, 0.1)))

    def go(t):
        up = seg(t, 0.08, 0.38) - seg(t, 0.66, 0.94)
        shake = math.sin(TAU * 9 * t) * 0.09 * (seg(t, 0.4, 0.44) - seg(t, 0.58, 0.62))
        arm.rotation_euler.x = lerp(-0.72, 1.25, up)
        b.rotation_euler.x = lerp(0.72, 0.95, up) + shake
        lid.rotation_euler.x = -lerp(0, 1.9, seg(t, 0.3, 0.42) - seg(t, 0.62, 0.72))
        for i, (o, dx, dy) in enumerate(junk):
            u = (t - 0.4 - i * 0.018) / 0.14
            if 0 < u < 1:
                o.location = (-0.3 + dx * 0.6, 0.35 - u * 0.35 + dy, 1.75 - 0.65 * u * u)
                o.rotation_euler = (u * 5 + i, u * 4, i)
                o.scale = (1, 1, 1)
            else:
                o.scale = (0.001,) * 3
        tr.location.z = 0.05 + 0.012 * math.sin(TAU * 12 * t)
    ANIM.append(go)


def tag():
    base("#4A3B66", side="#2A1B44")
    box((4.6, 0.95, 0.04), (0, 0, 0.01), "#2C2440", 0.0)
    box((0.95, 4.6, 0.04), (0, 0, 0.012), "#2C2440", 0.0)
    dashes(0, 0.035, m="#FFD23F")
    for x, y, w, h, c in ((-1.4, 1.4, 1.15, 2.2, "#3FBF7A"), (1.4, 1.4, 1.15, 1.6, "#E35DA0"), (-1.4, -1.4, 1.0, 0.5, "#FF8A4C"), (1.45, -1.45, 0.95, 0.62, "#4C8DFF")):
        tower(x, y, w, h, c, "#2A1B5C", em=0.0)
        box((w + 0.08, w + 0.08, 0.1), (x, y, h + 0.02), "#241638", 0.03)
    ppl = []
    for i, (c, hat) in enumerate((("#2EE8D8", None), ("#FFD23F", None), ("#8CFF6B", None), ("#FF3B3B", "#FF3B3B"))):
        e, sw = runner(c, s=1.0, hat=hat)
        ppl.append((e, sw))
    path = [(-0.62, -0.62), (0.62, -0.62), (0.62, 0.62), (-0.62, 0.62)]
    mark = cyl(0.001, 0.3, (0, 0, 0), "#FF3B3B", 0.02, r2=0.16, v=4)

    def go(t):
        for i, (e, sw) in enumerate(ppl):
            a = -TAU * t - (0.0, 1.35, 2.7, -1.0)[i]
            r = 0.92 + 0.1 * math.sin(3 * a)
            x, y = math.cos(a) * r, math.sin(a) * r
            e.location = (x, y, 0.03)
            e.rotation_euler.z = a - math.pi / 2
            sw(TAU * 5 * t + i)
            if i == 3:
                mark.location = (x, y, 1.27 + 0.07 * math.sin(TAU * 3 * t))
                mark.rotation_euler.z = TAU * t
    ANIM.append(go)


def skyhop():
    cols = ("#8EE69A", "#FFAED1", "#FFE680", "#C2A8FF", "#FFBD75", "#80D1FF")
    pads = []
    for i in range(6):
        a = TAU * i / 6
        z = 0.15 + 0.42 * math.sin(a * 1.0) + (0.25 if i % 2 else 0)
        p = empty((math.cos(a) * 1.55, math.sin(a) * 1.35, z))
        cyl(0.56, 0.2, (0, 0, 0), cols[i], 0.07, p)
        cyl(0.1, 0.62, (0, 0, -0.4), "#C98F63", 0.04, p, r2=0.42, v=14)
        pads.append((p, z))
    cyl(0.62, 0.22, (0, 0, 0.75), "#FFFFFF", 0.07)
    cyl(0.12, 0.7, (0, 0, 0.32), "#C98F63", 0.04, r2=0.46, v=14)
    cyl(0.035, 1.35, (0, 0, 1.5), "#F5F5F5", 0.01, v=16)
    flag = box((0.62, 0.03, 0.4), (0.33, 0, 1.95), "#FF4D6D", 0.01)
    ball(0.07, (0, 0, 2.2), "#FFD23F")
    for x, y, z, s in ((-2.1, 1.3, 1.5, 0.35), (2.0, 1.4, 1.9, 0.3), (2.05, -1.2, -0.5, 0.33)):
        c = empty((x, y, z))
        for dx, r in ((-0.4, 0.7), (0, 1), (0.45, 0.75)):
            ball(s * r, (dx * s * 2, 0, 0), "#FFFFFF", c, (1, 0.8, 0.8))
        ANIM.append(lambda t, c=c, x=x: setattr(c.location, "x", x + 0.15 * math.sin(TAU * t)))
    hero = empty()
    ball(0.27, (0, 0, 0.27), "#FF5C7A", hero, (1, 1, 1.08))
    for sy in (-1, 1):
        ball(0.055, (0.235, 0.09 * sy, 0.34), "#FFFFFF", hero)
        ball(0.03, (0.28, 0.09 * sy, 0.34), "#1B1B22", hero)
        ball(0.09, (0.05, 0.13 * sy, 0.03), "#C93A58", hero, (1.4, 1, 0.7))

    def go(t):
        s = t * 6
        i, u = int(s) % 6, s - int(s)
        for k, (p, z) in enumerate(pads):
            dip = 0.13 * math.sin(math.pi * min(1, u * 2.4)) * (1 if u < 0.42 else 0) if k == i else 0
            p.location.z = z - dip
        a, b = pads[i][0], pads[(i + 1) % 6][0]
        k = ease(max(0, (u - 0.18) / 0.82))
        x, y = lerp(a.location.x, b.location.x, k), lerp(a.location.y, b.location.y, k)
        z = lerp(a.location.z, pads[(i + 1) % 6][1], k) + 0.1 + 1.0 * math.sin(math.pi * k)
        hero.location = (x, y, z)
        hero.rotation_euler.z = math.atan2(b.location.y - a.location.y, b.location.x - a.location.x)
        sq = 0.24 * math.sin(math.pi * min(1, u / 0.18)) if u < 0.18 else -0.12 * math.sin(math.pi * k)
        hero.scale = (1 + sq * 0.6, 1 + sq * 0.6, 1 - sq)
        flag.rotation_euler.z = 0.25 * math.sin(TAU * 2 * t)
    ANIM.append(go)


def island():
    cyl(2.5, 0.24, (0, 0, -0.32), mat("#1FA6E8", 0.15), 0.08, v=80)
    cyl(2.18, 0.24, (0, 0, -0.16), "#FFE0A3", 0.1, v=80)
    cyl(1.98, 0.2, (0, 0, -0.04), "#FF9CCB", 0.08, v=80)
    flat_ring(1.12, 1.78, 0.075, "#4A4760")
    for r in (1.09, 1.81):
        for i in range(40):
            a = TAU * i / 40
            box((0.24 if r > 1.5 else 0.15, 0.06, 0.06), (math.cos(a) * r, math.sin(a) * r, 0.09), "#FFFFFF" if i % 2 else "#FF4D6D", 0.01, rot=(0, 0, a + math.pi / 2))
    cyl(0.95, 0.5, (0, 0, 0.2), "#7BD66B", 0.15, r2=0.6)
    cyl(0.5, 0.75, (0, 0, 0.75), "#A06BFF", 0.05, r2=0.26)
    cyl(0.24, 0.1, (0, 0, 1.13), mat("#FFD23F", emit=1.5), 0.02)
    for a, c in ((0.6, "#FF5C7A"), (2.3, "#FFD23F"), (3.9, "#2EC8E8"), (5.2, "#FF8A3D")):
        x, y = math.cos(a) * 0.78, math.sin(a) * 0.78
        cyl(0.03, 0.5, (x, y, 0.6), "#FFFFFF", 0, v=12)
        ball(0.17, (x, y, 0.95), c)
    for a in (0.25, 1.5, 2.9, 4.4, 5.6):
        x, y = math.cos(a) * 2.02, math.sin(a) * 2.02
        cyl(0.045, 0.6, (x, y, 0.28), "#9B6B43", 0.01, v=12)
        for k in range(6):
            b = TAU * k / 6
            box((0.36, 0.11, 0.03), (x + math.cos(b) * 0.16, y + math.sin(b) * 0.16, 0.58), "#2FA45B", 0.01, rot=(0, 0.42, b))
    karts = [(kart(c, 0.95, h), d) for c, h, d in (("#E8323F", "#FF4D4D", 0.1), ("#2B7BFF", "#FFFFFF", -0.12), ("#FFC800", "#22242C", 0.12), ("#35C46A", "#FFFFFF", -0.08))]
    on_loop(karts, 1.44, 1.44, 0.08)
    puffs = []
    for i in range(9):
        a = TAU * i / 9
        o = ball(0.06, (0, 0, 1.2), "#FFF3D6")
        puffs.append((o, a, i / 9))

    def go(t):
        for o, a, ph in puffs:
            u = (t + ph) % 1
            o.location = (math.cos(a) * u * 0.8, math.sin(a) * u * 0.8, 1.2 + 1.5 * u - 1.4 * u * u)
            k = max(0.001, (1 - u) * 1.5 * min(1, u * 8))
            o.scale = (k, k, k)
    ANIM.append(go)


def circuit():
    base("#58A34B", side="#6E4A32")
    flat_ring(0.78, 1.5, 0.02, "#3B3F49", 1.45)
    for r in (0.76, 1.52):
        for i in range(44):
            a = TAU * i / 44
            box((0.17, 0.07, 0.05), (math.cos(a) * (r + 0.45), math.sin(a) * r, 0.03), "#FFFFFF" if i % 2 else "#E63232", 0.01, rot=(0, 0, math.atan2(math.cos(a) * r, -math.sin(a) * (r + 0.45))))
    checker(0, -1.14, 0.035, 5, 2, 0.14)
    for y in (-1.68, -0.62):
        cyl(0.05, 1.25, (0, y, 0.62), "#E9ECF2", 0.01, v=16)
    box((0.12, 1.2, 0.34), (0, -1.15, 1.3), "#16181F", 0.02)
    checker(0.075, -1.15, 1.2, 8, 2, 0.14, True)
    checker(-0.075, -1.15, 1.2, 8, 2, 0.14, True)
    box((1.15, 0.5, 0.22), (0, 0.0, 0.1), "#D9DDE5", 0.03)
    box((1.15, 0.36, 0.22), (0, 0.07, 0.32), "#C3C9D4", 0.03)
    rnd = random.Random(8)
    fans = []
    for i in range(16):
        c = rnd.choice(("#FFD23F", "#2EC8E8", "#FF5C7A", "#FFFFFF", "#8CFF6B"))
        o = ball(0.07, (-0.5 + (i % 8) * 0.143, -0.12 if i < 8 else 0.08, 0.29 if i < 8 else 0.5), c)
        fans.append((o, o.location.z, rnd.random()))
    for x, y in ((-2.0, 1.95), (2.0, 1.95), (2.0, -2.0), (-2.0, -2.0)):
        for k in range(3):
            ring(0.14, 0.07, (x, y, 0.08 + 0.13 * k), ("#22242C", "#F5F5F5", "#E63232")[k])
    karts = [(kart(c, 0.92, h), d) for c, h, d in (("#E63232", "#FFFFFF", 0.13), ("#FFC800", "#22242C", -0.12), ("#2B7BFF", "#FFD23F", 0.1), ("#FF8A1F", "#FFFFFF", -0.14), ("#A06BFF", "#FFFFFF", 0.05))]
    n = len(karts)

    def go(t):
        for i, (k, d) in enumerate(karts):
            a = TAU * (t + i / n)
            rx, ry = 1.14 + d + 0.45, 1.14 + d
            k.location = (math.cos(a) * rx, math.sin(a) * ry, 0.03)
            k.rotation_euler = (0.06, 0, math.atan2(math.cos(a) * ry, -math.sin(a) * rx) + 0.14)
        for o, z, ph in fans:
            o.location.z = z + 0.07 * abs(math.sin(TAU * (2 * t + ph)))
    ANIM.append(go)


def money():
    base("#5BB84C", side="#6E4A32")
    gold = mat("#FFC83D", 0.25, 0.65)
    dark = mat("#E09A17", 0.3, 0.6)

    def stack(x, y, n, r=0.36):
        for i in range(n):
            j = 0.02 * math.sin(i * 2.3 + x)
            cyl(r, 0.1, (x + j, y - j, 0.06 + i * 0.115), gold if i % 2 else dark, 0.025, v=48)
        return 0.06 + n * 0.115
    tower(0.85, 1.05, 1.05, 2.35, "#2F6FD6", "#CFF1FF", em=0.8)
    box((1.15, 1.15, 0.12), (0.85, 1.05, 2.4), "#1C4796", 0.03)
    words("$", 0.8, (0.85, 1.05, 2.85), gold, 0.08)
    tower(-0.75, 1.35, 0.85, 1.35, "#F28B45", "#FFF2C9", em=0.6)
    tower(-1.7, 1.45, 0.62, 0.8, "#EFE2C8", "#5D7FA6", em=0.1)
    for (x, y, n) in ((-1.6, -0.35, 4), (-0.75, -0.55, 7), (0.1, -0.75, 10), (1.0, -0.6, 6), (1.75, -0.35, 3)):
        top = stack(x, y, n)
        c = cyl(0.36, 0.1, (x, y, top), gold, 0.025, v=48)

        def go(t, c=c, x=x, y=y, top=top, ph=n * 0.137):
            u = (t + ph) % 1
            f = seg(u, 0.0, 0.0001) if False else min(1, u / 0.32)
            z = top + 1.7 * (1 - f) ** 2 if u < 0.32 else top + 0.12 * abs(math.sin((u - 0.32) * 14)) * max(0, 1 - (u - 0.32) * 5)
            c.location = (x, y, z)
            c.rotation_euler = (TAU * (1 - f), 0, 0)
            k = max(0.001, min(1, u * 9, (1 - u) * 7))
            c.scale = (k, k, k)
        ANIM.append(go)
    box((4.6, 0.72, 0.04), (0, -1.68, 0.01), "#3C4049", 0.0)
    dashes(-1.68, 0.035)
    drive_lane([model(CARS + "van.glb", 0.95), model(CARS + "sports_car.glb", 0.85)], -1.68, 0.04)


def spacecity():
    base("#14122E", side="#0A0918")
    cy, mg, am = mat("#22E6FF", emit=5), mat("#FF2FD0", emit=5), mat("#FFB02E", emit=4)
    rnd = random.Random(11)
    for x, y, w, h in ((-1.75, 1.7, 0.8, 2.3), (-0.75, 1.8, 0.7, 1.5), (0.3, 1.75, 0.85, 2.7), (1.45, 1.7, 0.9, 1.9), (-1.85, 0.7, 0.6, 1.1), (1.9, 0.65, 0.55, 1.2)):
        box((w, w, h), (x, y, h / 2), "#2B2A55", 0.03)
        c = rnd.choice((cy, mg, am))
        for k in (-1, 1):
            box((0.03, 0.03, h * 0.94), (x + k * w * 0.47, y - w / 2, h / 2), c, 0)
        for z in range(1, int(h / 0.35)):
            box((w * 0.6, 0.02, 0.05), (x, y - w / 2 - 0.005, z * 0.35), mat("#7C8CFF", emit=1.4), 0)
            box((0.02, w * 0.6, 0.05), (x + w / 2 + 0.005, y, z * 0.35), mat("#7C8CFF", emit=1.4), 0)
        box((w * 1.02, w * 1.02, 0.04), (x, y, h), c, 0)
    box((4.6, 1.6, 0.05), (0, -0.75, 0.02), "#1E1C3F", 0.0)
    box((4.6, 0.06, 0.07), (0, -1.55, 0.05), cy, 0)
    box((4.6, 0.06, 0.07), (0, 0.05, 0.05), mg, 0)
    bars = [box((0.32, 0.05, 0.02), (0, -0.75, 0.055), am, 0) for _ in range(6)]
    before = set(bpy.data.objects)
    with bpy.data.libraries.load(SPACE_CAR) as (src, dst):
        dst.objects = src.objects
    car, off = empty(), empty()
    off.parent = car
    parts = [o for o in dst.objects if o and o.name.split(".")[0] in ("SK_SpaceCar", "Armature")]
    for o in parts:
        bpy.context.scene.collection.objects.link(o)
    bpy.context.view_layer.update()
    lo, hi = Vector((1e9,) * 3), Vector((-1e9,) * 3)
    for o in parts:
        if o.type == "MESH":
            for c in o.bound_box:
                p = o.matrix_world @ Vector(c)
                lo, hi = Vector(map(min, lo, p)), Vector(map(max, hi, p))
    k = 1.75 / max(hi.x - lo.x, hi.y - lo.y)
    off.scale = (k, k, k)
    mid = (lo + hi) / 2
    inner = empty((-mid.x, -mid.y, -lo.z), off)
    for o in parts:
        if o.parent is None or o.parent not in parts:
            o.parent = inner
    if hi.y - lo.y > hi.x - lo.x:
        off.rotation_euler.z = math.pi / 2
    rings = [ring(0.72, 0.04, (0, -0.75, 0.75), (cy, mg)[i % 2], rot=(0, math.pi / 2, 0)) for i in range(2)]

    def go(t):
        car.location = (0.1 * math.sin(TAU * t), -0.75 + 0.18 * math.sin(TAU * t + 1), 0.2 + 0.05 * math.sin(TAU * 2 * t))
        car.rotation_euler = (0.1 * math.cos(TAU * t + 1), 0, 0.05 * math.cos(TAU * t))
        for i, b in enumerate(bars):
            u = (i / 6 - t * 1.0 * 3) % 1
            b.location.x = lerp(-2.15, 2.15, u)
        for i, r in enumerate(rings):
            u = (i / 2 - t) % 1
            r.location.x = lerp(-2.2, 2.2, u)
            s = max(0.001, min(1, u * 7, (1 - u) * 7))
            r.scale = (s, s, s)
    ANIM.append(go)


def mimi51():
    pad = empty((0, 0, 0.5))
    pad.rotation_euler = (0.62, 0, 0)
    W_ = mat("#EEF0FF", 0.35)
    box((2.7, 1.35, 0.5), (0, 0.1, 0), W_, 0.24, pad)
    for sx in (-1, 1):
        o = box((0.95, 1.6, 0.52), (sx * 1.35, -0.32, 0), W_, 0.25, pad, (0, 0, sx * 0.32))
        cyl(0.27, 0.16, (sx * 0.5, -0.36, 0.3), "#2C3358", 0.05, pad)
        cyl(0.2, 0.12, (sx * 0.5, -0.36, 0.42), "#3F497A", 0.05, pad)
    box((0.62, 0.2, 0.16), (-1.2, 0.22, 0.3), "#22284A", 0.04, pad)
    box((0.2, 0.62, 0.16), (-1.2, 0.22, 0.3), "#22284A", 0.04, pad)
    btn = []
    for (x, y, c) in ((1.2, 0.5, "#FF6B6B"), (1.2, -0.06, "#FFC95C"), (0.92, 0.22, "#8CFF85"), (1.48, 0.22, "#4FDCFF")):
        btn.append(cyl(0.135, 0.2, (x, y, 0.3), mat(c, 0.3), 0.05, pad))
    toys = [
        ball(0.27, (0, 0, 0), "#FF8A3D"),
        box((0.42, 0.42, 0.42), (0, 0, 0), "#FF6B6B", 0.05),
        ring(0.23, 0.09, (0, 0, 0), "#4FDCFF"),
        cyl(0.28, 0.5, (0, 0, 0), "#8CFF85", 0.03, r2=0.0, v=5),
        cyl(0.27, 0.12, (0, 0, 0), mat("#FFC95C", 0.25, 0.5), 0.03),
        box((0.36, 0.5, 0.05), (0, 0, 0), "#FFFFFF", 0.02),
        ball(0.2, (0, 0, 0), "#C08CFF"),
    ]
    n = len(toys)

    def go(t):
        pad.location.z = 0.45 + 0.09 * math.sin(TAU * t)
        pad.rotation_euler.z = 0.6 + 0.1 * math.sin(TAU * t)
        for i, b in enumerate(btn):
            b.location.z = 0.31 - 0.08 * max(0, math.sin(TAU * (2 * t - i / 4))) ** 3
        for i, o in enumerate(toys):
            a = TAU * (i / n + t / 1) + 0.3
            o.location = (math.cos(a) * 2.15, 0.5 + math.sin(a) * 1.25, 1.45 + 0.35 * math.sin(a * 2 + i))
            o.rotation_euler = (TAU * t + i, TAU * t * (1 if i % 2 else -1), i)
    ANIM.append(go)


def number(n, front, cube_col, extras):
    e = empty((0, 0, 0))
    e.rotation_euler.z = 0.6
    cyl(2.05, 0.35, (0, 0, -0.2), "#2A3F9E", 0.1, e, v=80)
    cyl(1.8, 0.2, (0, 0, 0.02), "#3A55CC", 0.07, e, v=80)
    x = 0
    letters = []
    for i, ch in enumerate(n):
        o = words(ch, 1.75, ((i - 1) * 1.2, -0.1, 0.8), front[i], 0.24, e)
        letters.append(o)
    c = empty((0, 0, 2.1))
    box((0.62, 0.62, 0.62), (0, 0, 0), mat(cube_col, 0.25), 0.05, c, (0.62, 0.62, 0))

    def go(t):
        for i, o in enumerate(letters):
            o.location.z = 0.8 + 0.13 * max(0, math.sin(TAU * (t - i / 6))) ** 2
            o.rotation_euler.z = 0.12 * math.sin(TAU * (t - i / 6))
        c.location.z = 2.15 + 0.1 * math.sin(TAU * t)
        c.rotation_euler.z = TAU * t
    ANIM.append(go)
    m = len(extras)

    def orbit(t):
        for i, o in enumerate(extras):
            a = TAU * (t + i / m)
            o.location = (math.cos(a) * 2.2, math.sin(a) * 1.95, 0.42 + 0.3 * abs(math.sin(TAU * (2 * t + i / 3))))
            o.rotation_euler = (0, TAU * t * 1, a)
    ANIM.append(orbit)


def mimi100():
    number("100", ("#FF4757", "#FFFFFF", "#18BFE0"), "#4FD8F5", [
        ball(0.22, (0, 0, 0), "#FF4757"), box((0.34, 0.34, 0.34), (0, 0, 0), "#FFD23F", 0.04),
        ring(0.2, 0.08, (0, 0, 0), "#18BFE0"), ball(0.2, (0, 0, 0), "#5CD66B"), cyl(0.2, 0.36, (0, 0, 0), "#FF8A3D", 0.03)])


def mimi200():
    pac = ball(0.27, (0, 0, 0), "#FFD23F")
    star = cyl(0.27, 0.1, (0, 0, 0), "#FFE680", 0.03, v=5)
    number("200", ("#FFD23F", "#FF4757", "#FFD23F"), "#8CFF6B", [
        pac, box((0.34, 0.34, 0.34), (0, 0, 0), "#5CD66B", 0.03), star, box((0.4, 0.28, 0.05), (0, 0, 0), "#FFFFFF", 0.02),
        ball(0.22, (0, 0, 0), "#FF8A3D"), ring(0.2, 0.08, (0, 0, 0), "#C08CFF"), cyl(0.23, 0.42, (0, 0, 0), "#18BFE0", 0.02, r2=0.0, v=4), box((0.3, 0.3, 0.3), (0, 0, 0), "#FF4757", 0.03)])


def openroad():
    base("#8DB870", side="#5F6673")
    for y in (-1.15, 0.95):
        box((4.6, 0.75, 0.04), (0, y, 0.01), "#454A55", 0.0)
        dashes(y, 0.035)
    box((0.75, 4.6, 0.04), (0.1, 0, 0.012), "#454A55", 0.0)
    for x, y, w, h, c in ((-1.45, -0.1, 0.85, 1.25, "#C9D3E0"), (1.4, -0.1, 0.8, 1.9, "#7FA3D1"), (-1.5, 1.85, 0.7, 1.9, "#E3B77F"), (-0.75, 1.85, 0.6, 1.2, "#B9C6D8"), (1.45, 1.85, 0.75, 1.5, "#D9DFE8")):
        tower(x, y, w, h, c, "#3C567A", em=0.05)
    for x in (-1.9, -1.1, 1.0, 1.9):
        tree((x, -1.88, 0), 0.75, "#4C9C50")
    drive_lane([model(CARS + "supercar.glb", 0.95), model(CARS + "suv.glb", 0.9)], -1.33, 0.04, laps=1)
    drive_lane([model(CARS + "sedan.glb", 0.85), model(CARS + "van.glb", 0.9)], 1.12, 0.04, direction=-1)
    pin = empty()
    ball(0.24, (0, 0, 0.55), "#FF3B4E", pin)
    cyl(0.02, 0.5, (0, 0, 0.25), "#FF3B4E", 0, pin, r2=0.2, v=32)
    cyl(0.1, 0.03, (0, -0.225, 0.56), "#FFFFFF", 0.0, pin, (math.pi / 2, 0, 0), 32)
    halo = ring(0.4, 0.03, (0.1, -0.1, 0.05), mat("#FF3B4E", emit=1.2))

    def go(t):
        pin.location = (0.1, -0.1, 0.12 + 0.28 * abs(math.sin(TAU * t)))
        pin.rotation_euler.z = 0.0
        s = 0.5 + 0.8 * ((2 * t) % 1)
        halo.scale = (s, s, max(0.02, 1 - (2 * t) % 1))
    ANIM.append(go)
    fly = model(HCARS + "volt.glb", 1.15)

    def up(t):
        a = TAU * t
        fly.location = (math.cos(a) * 1.0, 0.2 + math.sin(a) * 0.95, 2.35 + 0.12 * math.sin(2 * a))
        fly.rotation_euler = (-0.28, 0.0, a + math.pi / 2)
    ANIM.append(up)


def hypercar():
    base("#2C2F38", side="#16181F")
    box((4.6, 2.5, 0.04), (0, -0.4, 0.01), "#3C4049", 0.0)
    for i in range(16):
        c = "#FFFFFF" if i % 2 else "#E3262E"
        for y in (-1.72, 0.92):
            box((0.28, 0.16, 0.08), (-2.14 + i * 0.285, y, 0.04), c, 0.01)
    lines = [box((0.6, 0.035, 0.02), (0, -0.4 + dy, 0.035), "#F5F5F5", 0) for dy in (-0.75, 0.75, -0.75, 0.75, -0.75, 0.75)]
    car = model(CARS + "supercar.glb", 2.2)
    sky = model(CARS + "sky_racer.glb", 1.35)
    glow = mat("#FFD23F", emit=2.5)
    hoops = [ring(0.62, 0.05, (0, 1.35, 1.95), glow, rot=(0, math.pi / 2, 0)) for _ in range(2)]
    for x in (-1.6, 1.6):
        box((0.08, 0.08, 1.0), (x, 1.75, 0.5), "#8A92A3", 0.01)
    box((3.4, 0.1, 0.5), (0, 1.75, 1.0), "#16181F", 0.03)
    words("1:07.4", 0.38, (0, 1.68, 1.0), mat("#FF3B3B", emit=2.5), 0.01)

    def go(t):
        car.location = (0.12 * math.sin(TAU * t), -0.4 + 0.1 * math.sin(TAU * t + 0.8), 0.04 + 0.008 * math.sin(TAU * 14 * t))
        car.rotation_euler.z = 0.05 * math.cos(TAU * t + 0.8)
        for i, l in enumerate(lines):
            u = (i // 2 / 3 - t * 4) % 1
            l.location.x = lerp(-2.0, 2.0, u)
        sky.location = (0.1 * math.cos(TAU * t), 1.35, 1.78 + 0.08 * math.sin(TAU * t))
        sky.rotation_euler = (0.15 * math.sin(TAU * t), 0, 0)
        for i, h in enumerate(hoops):
            u = (i / 2 - t) % 1
            h.location.x = lerp(-2.3, 2.3, u)
            s = max(0.001, min(1, u * 6, (1 - u) * 6))
            h.scale = (s, s, s)
    ANIM.append(go)


def blockcraft():
    G, D, S, L, WD, WT = "#6CC04A", "#9A6B43", "#9BA1AB", "#3F9E45", "#7A5230", "#3E9BE8"
    s = 0.46
    rnd = random.Random(6)

    def blk(x, y, z, c, b=0.018):
        return box((s, s, s), (x * s, y * s, z * s), c, b)
    for x in range(-4, 5):
        for y in range(-4, 5):
            if abs(x) + abs(y) > 6:
                continue
            h = 1 if (x < -1 and y > 0) else 0
            if x > 1 and y < 0:
                box((s, s, s * 0.8), (x * s, y * s, -0.05 * s), mat(WT, 0.1), 0)
            else:
                blk(x, y, h, G)
            blk(x, y, h - 1, D)
            if abs(x) + abs(y) < 5:
                blk(x, y, -2, S)
            if abs(x) + abs(y) < 3:
                blk(x, y, -3, S)
    for z in (2, 3, 4):
        blk(-3, 2, z, WD)
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            blk(-3 + dx, 2 + dy, 5, L)
            if abs(dx) + abs(dy) < 2:
                blk(-3 + dx, 2 + dy, 6, L)
    order = [(x, 2, z) for z in (1, 2) for x in (0, 1, 2, 3)] + [(0, 3, 1), (3, 3, 1), (0, 3, 2), (3, 3, 2)] + [(x, y, 3) for x in (0, 1, 2, 3) for y in (2, 3)]
    n = len(order)
    for i, (x, y, z) in enumerate(order):
        o = blk(x, y, z, "#E0A85A" if z < 3 else "#C9503E")
        zz = o.location.z

        def go(t, o=o, i=i, zz=zz):
            a = 0.04 + 0.5 * i / n
            k = seg(t, a, a + 0.05) - seg(t, 0.88 + 0.06 * (1 - i / n), 0.94 + 0.06 * (1 - i / n))
            k = max(0.001, k)
            o.scale = (k, k, k)
            o.location.z = zz + 0.5 * (1 - k)
        ANIM.append(go)
    p = empty((0.3, -0.7, 1.1))
    box((0.09, 0.09, 1.0), (0, 0, 0), WD, 0.01, p)
    box((0.8, 0.11, 0.13), (0, 0, 0.48), "#5FE0E8", 0.01, p)
    for sx in (-1, 1):
        box((0.13, 0.11, 0.2), (sx * 0.4, 0, 0.4), "#5FE0E8", 0.01, p)

    def sw(t):
        p.rotation_euler = (0.15, 0.35 + 0.5 * max(0, math.sin(TAU * 4 * t)), 0.5)
        p.location.z = 1.1 + 0.05 * math.sin(TAU * t)
    ANIM.append(sw)


def phone(s=1.0, body="#22262F", screen="#4FC3FF"):
    e = empty()
    e.scale = (s, s, s)
    box((0.62, 0.09, 1.22), (0, 0, 0), mat(body, 0.25, 0.4), 0.06, e)
    box((0.55, 0.02, 1.12), (0, -0.045, 0), mat(screen, 0.15, emit=0.8), 0.03, e)
    cyl(0.035, 0.03, (0, -0.052, 0.48), "#0E1016", 0, e, (math.pi / 2, 0, 0), 20)
    for i in range(6):
        c = ("#FFFFFF", "#FFD23F", "#FF5C7A", "#8CFF85", "#FFFFFF", "#FF8A3D")[i]
        box((0.11, 0.015, 0.11), (-0.16 + (i % 3) * 0.16, -0.057, 0.2 - (i // 3) * 0.2), mat(c, emit=0.6), 0.02, e)
    box((0.24, 0.03, 0.24), (-0.14, 0.055, 0.42), mat("#3A404D", 0.3), 0.03, e)
    for dx, dz in ((-0.19, 0.47), (-0.09, 0.47), (-0.19, 0.37)):
        cyl(0.036, 0.03, (dx, 0.075, dz), "#0E1016", 0.005, e, (math.pi / 2, 0, 0), 20)
    return e


def phonedrop():
    base("#F2F4F8", side="#B9C2D0")
    for i in range(5):
        for k in range(5):
            if (i + k) % 2:
                box((0.9, 0.9, 0.012), (-1.8 + i * 0.9, -1.8 + k * 0.9, 0.003), "#DCE3EE", 0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            box((0.09, 0.09, 3.0), (-1.4 + sx * 0.33, 1.2 + sy * 0.33, 1.5), "#FF8A1F", 0.01)
    for z in (0.75, 1.5, 2.25):
        for sy in (-1, 1):
            box((0.75, 0.05, 0.05), (-1.4, 1.2 + sy * 0.33, z), "#FF8A1F", 0)
            box((0.05, 0.75, 0.05), (-1.4 + sy * 0.33, 1.2, z), "#FF8A1F", 0)
    box((1.25, 0.95, 0.1), (-1.15, 1.1, 3.0), "#FFC800", 0.02)
    ring(0.72, 0.07, (0.35, -0.35, 0.5), "#E3262E")
    bed = cyl(0.68, 0.03, (0.35, -0.35, 0.48), "#22262F", 0.0)
    for k in range(6):
        a = TAU * k / 6
        cyl(0.035, 0.5, (0.35 + math.cos(a) * 0.72, -0.35 + math.sin(a) * 0.72, 0.25), "#8A92A3", 0, v=12)
    lava = box((0.95, 0.95, 0.24), (1.55, 1.3, 0.12), "#4A4F59", 0.03)
    box((0.8, 0.8, 0.02), (1.55, 1.3, 0.245), mat("#FF5A1F", emit=3), 0)
    box((1.0, 0.8, 0.3), (-1.5, -1.45, 0.15), "#8A92A3", 0.03)
    box((0.86, 0.66, 0.02), (-1.5, -1.45, 0.3), mat("#3EA8F0", 0.08), 0)
    ph = phone(1.15)

    def go(t):
        u = (t * 1.5) if t < 2 / 3 else None
        # big fall from the tower, bounce high back to the top
        k = abs(math.cos(math.pi * t))
        z = 0.75 + 2.35 * (1 - (1 - k) ** 2)
        x = lerp(0.35, -0.25, k * k)
        y = lerp(-0.35, 0.25, k * k)
        ph.location = (x, y, z + 0.35)
        ph.rotation_euler = (0.25 + TAU * t, 0.35 * math.sin(TAU * t), 0.45 + TAU * t)
        near = max(0, 1 - k * 5)
        bed.location.z = 0.48 - 0.2 * near
    ANIM.append(go)


def phonetycoon():
    base("#C8CDD8", side="#7D8596")
    box((2.3, 1.5, 1.25), (-0.95, 1.15, 0.62), "#E9604A", 0.04)
    box((2.5, 1.7, 0.14), (-0.95, 1.15, 1.3), "#4A3B52", 0.04)
    box((1.6, 0.05, 0.95), (-0.95, 0.4, 0.48), "#33283A", 0.02)
    for i in range(3):
        box((1.6, 0.08, 0.12), (-0.95, 0.38, 0.8 + i * 0.13), "#F5F0E6", 0.01)
    box((0.95, 0.95, 2.6), (1.45, 1.35, 1.3), mat("#4FC3FF", 0.15, 0.2), 0.04)
    for i in range(7):
        box((0.97, 0.97, 0.035), (1.45, 1.35, 0.35 + i * 0.34), "#FFFFFF", 0)
    ph0 = phone(0.62, "#F5F5F5", "#FFD23F")
    box((4.4, 0.75, 0.28), (0, -0.85, 0.16), "#3C4049", 0.05)
    box((4.4, 0.6, 0.04), (0, -0.85, 0.31), "#22262F", 0.01)
    ribs = [box((0.05, 0.6, 0.02), (0, -0.85, 0.335), "#565D6B", 0) for _ in range(16)]
    items = [phone(0.72, b, s) for b, s in (("#22262F", "#4FC3FF"), ("#E3262E", "#FFD23F"), ("#F5F5F5", "#8CFF85"), ("#6B4DFF", "#FF8AD0"))]
    press = empty()
    box((0.75, 0.75, 0.3), (0, 0, 0), "#FFC800", 0.05, press)
    cyl(0.1, 1.0, (0, 0, 0.6), "#8A92A3", 0.01, press)
    for y in (-1.35, -0.35):
        box((0.14, 0.14, 2.1), (0, y, 1.05), "#8A92A3", 0.02)
    box((0.4, 1.2, 0.3), (0, -0.85, 2.1), "#FFC800", 0.05)

    def go(t):
        for i, r in enumerate(ribs):
            r.location.x = lerp(-2.15, 2.15, (i / 16 + t * 0.25 * 1) % 1)
        for i, p in enumerate(items):
            u = (t * 0.25 + i / 4) % 1
            p.location = (lerp(-2.0, 2.0, u), -0.85, 0.42)
            p.rotation_euler = (-math.pi / 2, 0, 0)
        f = max(0, math.sin(TAU * t + math.pi / 2)) ** 6
        press.location = (0, -0.85, 1.4 - 0.62 * f)
        ph0.location = (1.45, 1.35, 3.12 + 0.06 * math.sin(TAU * t))
        ph0.rotation_euler = (0, 0, TAU * t)
    # the belt moves one phone per loop, so phones must look alike at the seam: use one design
    for p in items[1:]:
        for a, b in zip(p.children, items[0].children):
            a.data = b.data
    ANIM.append(go)


def sports():
    base("#E8935A", side="#8F5230")
    box((4.2, 4.2, 0.02), (0, 0, 0.004), "#D97B40", 0)
    ring(0.8, 0.03, (0, 0, 0.012), "#FFFFFF")
    box((4.2, 0.05, 0.02), (0, 0, 0.012), "#FFFFFF", 0)
    for sx in (-1, 1):
        box((0.05, 4.2, 0.02), (sx * 2.08, 0, 0.012), "#FFFFFF", 0)
        box((4.2, 0.05, 0.02), (0, sx * 2.08, 0.012), "#FFFFFF", 0)
    cyl(0.07, 2.3, (0, 2.05, 1.15), "#4A4F59", 0.01, v=20)
    box((1.4, 0.08, 0.95), (0, 1.85, 2.35), "#FFFFFF", 0.03)
    box((0.55, 0.02, 0.4), (0, 1.8, 2.25), "#E3262E", 0)
    box((0.47, 0.025, 0.32), (0, 1.798, 2.25), "#FFFFFF", 0)
    ring(0.29, 0.032, (0, 1.5, 2.02), "#FF5A1F")
    for k in range(10):
        a = TAU * k / 10
        cyl(0.008, 0.42, (math.cos(a) * 0.24, 1.5 + math.sin(a) * 0.24, 1.82), "#FFFFFF", 0, v=6)
    # soccer goal
    for y in (-0.95, 0.35):
        cyl(0.045, 0.95, (-1.95, y, 0.47), "#FFFFFF", 0.01, v=16)
    cyl(0.045, 1.35, (-1.95, -0.3, 0.95), "#FFFFFF", 0.01, None, (math.pi / 2, 0, 0), 16)
    for k in range(6):
        cyl(0.008, 0.95, (-2.15, -0.95 + k * 0.26, 0.47), "#FFFFFF", 0, v=6)
        cyl(0.008, 1.3, (-2.15, -0.3, 0.12 + k * 0.16), "#FFFFFF", 0, None, (math.pi / 2, 0, 0), 6)
    bb = ball(0.27, (0, 0, 0), "#F07A1F")
    for r in ((0, 0, 0), (math.pi / 2, 0, 0), (0, math.pi / 2, 0)):
        ring(0.271, 0.009, (0, 0, 0), "#2A1B12", bb, r)
    sb = ball(0.25, (0, 0, 0), "#FFFFFF")
    for p in ((1, 0, 0.6), (-1, 0, 0.6), (0, 1, 0.6), (0, -1, 0.6), (0, 0, -1), (0.7, 0.7, -0.4), (-0.7, -0.7, -0.4), (0, 0, 1), (0.7, -0.7, -0.3), (-0.7, 0.7, -0.3)):
        v = Vector(p).normalized() * 0.198
        ball(0.075, v, "#1B1E27", sb)
    nb = ball(0.24, (0, 0, 0), "#FFE680")
    ring(0.241, 0.012, (0, 0, 0), "#2B7BFF", nb)
    ring(0.241, 0.012, (0, 0, 0), "#2B7BFF", nb, (math.pi / 2, 0, 0))
    db = ball(0.24, (0, 0, 0), "#E3262E")
    tb = ball(0.17, (0, 0, 0), "#C9F04A")
    ring(0.168, 0.01, (0, 0, 0), "#FFFFFF", tb, (0.6, 0.4, 0))

    def go(t):
        # basketball: an arc through the hoop, then rolls back along the floor
        if t < 0.45:
            k = t / 0.45
            bb.location = (lerp(1.0, 0, k), lerp(-1.4, 1.5, k), 0.3 + 1.75 * k + 4.4 * k * (1 - k))
        elif t < 0.62:
            k = (t - 0.45) / 0.17
            bb.location = (0, 1.5, 2.05 - 1.77 * k * k)
        else:
            k = (t - 0.62) / 0.38
            bb.location = (lerp(0, 1.0, k), lerp(1.5, -1.4, k), 0.28 + 0.55 * abs(math.sin(math.pi * 2 * k)) * (1 - k))
        bb.rotation_euler = (-TAU * 2 * t, 0, 0.4)
        k = 0.5 - 0.5 * math.cos(TAU * t)
        sb.location = (lerp(0.1, -1.75, k), lerp(-1.3, -0.35, k), 0.26 + 0.75 * 4 * k * (1 - k) * 0.6)
        sb.rotation_euler = (0, -TAU * 2 * t, 0)
        nb.location = (1.55, 0.75, 0.25 + 1.0 * abs(math.sin(TAU * t)))
        db.location = (-1.1 + 0.25 * math.sin(TAU * t), 1.1, 0.25 + 0.7 * abs(math.sin(TAU * t + 0.9)))
        tb.location = (1.7, -1.0, 0.18 + 0.55 * abs(math.sin(TAU * 1.5 * t * 2 / 3 * 2 + 0.4)))
    ANIM.append(go)


def apex():
    base("#2A1240", side="#17082A")
    sun = mat("#FF8A3D", emit=0.9)
    s = cyl(1.75, 0.08, (0, 2.0, 1.05), sun, 0.0, rot=(math.pi / 2, 0, 0), v=96)
    for i in range(5):
        box((3.6, 0.1, 0.05 + 0.02 * (4 - i)), (0, 1.94, 0.35 + i * 0.26), "#2A1240", 0)
    for x, h, w in ((-1.75, 0.95, 0.85), (-0.95, 0.65, 0.7), (1.0, 0.7, 0.75), (1.8, 1.05, 0.9)):
        cyl(w * 0.8, h, (x, 1.65, h / 2), "#5A2A6E", 0.02, r2=0.02, v=5)
    box((4.6, 2.1, 0.04), (0, -0.75, 0.01), "#3A1B55", 0)
    box((4.6, 0.09, 0.08), (0, -1.8, 0.04), mat("#22E6FF", emit=5), 0)
    box((4.6, 0.09, 0.08), (0, 0.3, 0.04), mat("#FF3FA8", emit=5), 0)
    lines = [box((0.55, 0.09, 0.02), (0, -0.75, 0.035), "#FFD98A", 0) for _ in range(5)]
    car = model(CARS + "sports_car.glb", 2.1, "#E3262E")
    fl = []
    for y in (-0.26, 0.26):
        for l, c, r in ((0.75, "#FF7A1F", 0.14), (0.45, "#FFE680", 0.08)):
            o = cyl(r, l, (0, 0, 0), mat(c, emit=5), 0, r2=0.0, v=20, rot=(0, -math.pi / 2, 0))
            o.parent = car
            fl.append((o, y, l))
    wind = [box((0.8, 0.02, 0.02), (0, 0, 0), mat("#FFE3F2", emit=1.5), 0) for _ in range(8)]
    rnd = random.Random(3)
    wp = [(rnd.uniform(-1.6, 0.2), rnd.uniform(0.3, 1.7), rnd.random()) for _ in wind]

    def go(t):
        car.location = (0.25 + 0.12 * math.sin(TAU * t), -0.75 + 0.2 * math.sin(TAU * t + 1), 0.04)
        car.rotation_euler.z = 0.12 * math.cos(TAU * t + 1)
        for i, (o, y, l) in enumerate(fl):
            k = 1 + 0.35 * math.sin(TAU * 9 * t + i * 2)
            o.location = (-1.05 - l * k / 2, y, 0.27)
            o.scale = (1, 1, k)
        for i, o in enumerate(lines):
            o.location.x = lerp(-2.0, 2.0, (i / 5 - 4 * t) % 1)
        for o, (y, z, ph) in zip(wind, wp):
            u = (ph - 2 * t) % 1
            o.location = (lerp(-1.9, 1.9, u), y, z)
            k = max(0.001, min(1, u * 6, (1 - u) * 6))
            o.scale = (k, 1, 1)
    ANIM.append(go)


def crossfire():
    base("#D8B27A", side="#6F5638")
    for x, y, w, d, h, c in ((-1.7, 1.6, 0.85, 0.85, 0.85, "#4F7DA8"), (-0.95, 1.75, 0.6, 0.6, 0.55, "#C25B3F"), (1.75, 1.7, 0.75, 0.75, 1.25, "#4F7DA8"), (-1.8, -0.4, 0.6, 1.1, 0.6, "#8A6B45"), (1.75, -0.9, 0.7, 1.3, 0.7, "#8A6B45")):
        box((w, d, h), (x, y, h / 2), c, 0.03)
        for k in (-1, 1):
            box((w * 1.02, 0.06, h * 0.98), (x, y + k * d * 0.33, h / 2), "#F0E2C4", 0.0)
    tg = []
    for i, (x, y, h) in enumerate(((-0.9, 0.85, 1.05), (0.2, 1.25, 1.45), (1.15, 0.7, 1.0))):
        p = empty((x, y, 0.0))
        cyl(0.045, h, (0, 0, h / 2), "#4A4F59", 0, p, v=12)
        for r, c, dd in ((0.46, "#F7F7F7", 0.0), (0.34, "#E3262E", 0.02), (0.21, "#F7F7F7", 0.04), (0.1, "#E3262E", 0.06)):
            cyl(r, 0.05, (0, -0.04 - dd, h), c, 0.005, p, (math.pi / 2, 0, 0), 48)
        tg.append((p, h, 0.12 + i * 0.27))
    launcher = empty((0.1, -1.55, 0.35))
    cyl(0.4, 0.35, (0, 0, -0.18), "#3C4049", 0.05, launcher)
    gun = empty((0, 0, 0.12), launcher)
    cyl(0.17, 0.95, (0, 0.35, 0.05), "#2B7BFF", 0.04, gun, (math.pi / 2, 0, 0))
    ring(0.17, 0.05, (0, 0.82, 0.05), "#FFD23F", gun, (math.pi / 2, 0, 0))
    shots_ = [ball(0.12, (0, 0, 0), mat("#FFD23F", emit=1.8)) for _ in tg]
    cross = empty()
    for a in range(4):
        b = TAU * a / 4
        box((0.17, 0.03, 0.035), (math.cos(b) * 0.27, 0, math.sin(b) * 0.27), mat("#2EE88A", emit=3), 0, cross, (0, -b, 0))
    ring(0.2, 0.018, (0, 0, 0), mat("#2EE88A", emit=3), cross, (math.pi / 2, 0, 0))

    def go(t):
        pts = [(p.location.x, p.location.y - 0.3, h) for p, h, _ in tg]
        for i, ((p, h, hit), s) in enumerate(zip(tg, shots_)):
            u = (t - (hit - 0.08)) / 0.08
            q = pts[i]
            s.location = (lerp(0.1, q[0], u), lerp(-0.75, q[1], u), lerp(0.5, q[2], u))
            k = 1 if 0 <= u <= 1 else 0.001
            s.scale = (k, k, k)
            d = t - hit
            f = seg(d, 0, 0.05) - seg(d, 0.2, 0.32) if d > 0 else 0
            p.rotation_euler.x = -1.45 * f
        seq = [0.12, 0.39, 0.66, 1.12]
        j = 0 if t < 0.12 or t >= 0.72 else (1 if t < 0.45 else 2)
        prev = (j - 1) % 3
        start = (0.72, 0.18, 0.45)[j] if j else 0.72
        k = ease(((t - start) % 1) / 0.14)
        a, b = pts[prev], pts[j]
        cx, cy, cz = (lerp(a[m], b[m], k) for m in range(3))
        cross.location = (cx, cy - 0.12, cz)
        gun.rotation_euler = (math.atan2(cz - 0.5, 2.3), 0, -math.atan2(cx - 0.1, cy + 1.55))
    ANIM.append(go)


def hubicon():
    """The app icon (only rendered when asked for: --only hub-icon --still)."""
    box((4.5, 4.5, 0.75), (0, 0, -0.38), "#FF7A2B", 0.3)
    p = empty((-0.15, 0.35, 1.52))
    p.rotation_euler = (0, 0, 0.6)
    cyl(1.62, 0.95, (0, 0, 0), "#FFFDF5", 0.2, p, (math.pi / 2, math.pi / 2, 0), 3)
    c = model(CARS + "supercar.glb", 1.75, "#E3262E")
    c.location, c.rotation_euler.z = (0.75, -1.45, 0), -0.12
    for i in range(4):
        cyl(0.42, 0.15, (-1.5, -1.0, 0.09 + i * 0.17), mat("#FFD23F", 0.25, 0.4), 0.03, v=48)
    box((0.72, 0.72, 0.72), (1.6, 0.9, 0.36), "#18BFE0", 0.07, rot=(0, 0, 0.3))
    tree((-1.65, 1.3, 0), 1.35)


WORLDS = {
    "traffic": traffic, "biggest-highway": highway, "cash-grab-getaway": cashgrab, "drone-sim": drone,
    "bin-day": binday, "tag-game": tag, "sky-hop-party": skyhop, "island-kart-rush": island,
    "kart-circuit": circuit, "money-game": money, "space-city-racing": spacecity, "mimi-51": mimi51,
    "mimi-100": mimi100, "mimi-200": mimi200, "open-road-city": openroad, "hypercar": hypercar,
    "blockcraft": blockcraft, "phone-drop-lab": phonedrop, "phone-tycoon": phonetycoon,
    "sports-arena": sports, "apex-rush": apex, "crossfire-arena": crossfire,
    "hub-icon": hubicon,
}


# ---------------------------------------------------------------- stage
def stage(name):
    global ANIM
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _mats.clear()
    ANIM.clear()
    sc = bpy.context.scene
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            sc.render.engine = eng
            break
        except TypeError:
            pass
    sc.eevee.taa_render_samples = 24
    for k, v in (("use_raytracing", False), ("use_shadows", True)):
        if hasattr(sc.eevee, k):
            setattr(sc.eevee, k, v)
    sc.render.resolution_x, sc.render.resolution_y = W, H
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.compression = 20
    sc.render.use_persistent_data = True
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background") or w.node_tree.nodes.new("ShaderNodeBackground")
    dark = name in ("space-city-racing", "apex-rush")
    bg.inputs[0].default_value = (0.62, 0.72, 1.0, 1) if not dark else (0.35, 0.3, 0.7, 1)
    bg.inputs[1].default_value = 0.55 if not dark else 0.4
    sc.world = w
    for loc, e, size, col in (((-4.5, -5.5, 8.5), 900 if not dark else 420, 3.5, (1, 0.95, 0.86)), ((7, -3, 4), 220, 5, (0.8, 0.88, 1)), ((2, 7, 6), 300, 4, (1, 0.9, 0.95))):
        l = bpy.data.lights.new("l", "AREA")
        l.energy, l.size, l.color = e, size, col
        o = bpy.data.objects.new("l", l)
        sc.collection.objects.link(o)
        o.location = loc
        o.rotation_euler = (Vector((0, 0, 0.5)) - o.location).to_track_quat("-Z", "Y").to_euler()
    cam = bpy.data.cameras.new("c")
    cam.lens = 53
    co = bpy.data.objects.new("c", cam)
    sc.collection.objects.link(co)
    co.location = (6.6, -9.6, 7.0)
    co.rotation_euler = (Vector((0, 0, 0.62)) - co.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = co


def run():
    sc = None
    for name, build in WORLDS.items():
        if (ONLY and name not in ONLY) or (not ONLY and name == "hub-icon"):
            continue
        stage(name)
        sc = bpy.context.scene
        build()
        d = os.path.join(OUT, name)
        os.makedirs(d, exist_ok=True)
        frames = [20] if STILL else range(FRAMES)
        for f in frames:
            for fn in ANIM:
                fn(f / FRAMES)
            sc.render.filepath = os.path.join(d, "%04d.png" % f) if not STILL else os.path.join(OUT, name + ".png")
            bpy.ops.render.render(write_still=True)
        print("WORLD", name, "ok", flush=True)


run()
