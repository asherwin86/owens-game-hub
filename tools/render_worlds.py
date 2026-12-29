"""Builds one looping 3D "toy world" per game and renders it with a see-through background.

    E:\\Blender\\blender.exe -b --factory-startup -P tools/render_worlds.py -- --out <folder> [--only a,b] [--still]

--still renders one frame per game (quick look). Otherwise it renders FRAMES frames per game
into <out>/<game>/0000.png ... which tools/encode_worlds.py turns into looping videos.
Every motion below is a function of t in [0, 1) that ends where it started, so loops are seamless.
Lit with Cycles (real light paths) on the graphics card: about a second a frame on an RTX 3070 Ti.
--from A --to B renders only some of the frames, so two copies can share the work.
--pick 10-40,95 renders just those frames.
"""
import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

ARGS = sys.argv[sys.argv.index("--") + 1:]


def arg(name, default=None):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else default


OUT = arg("--out")
ONLY = [x for x in (arg("--only") or "").split(",") if x]
STILL = "--still" in ARGS
FRAMES = 240         # 4 seconds at 60 a second
W, H = 1600, 1200    # the hub shows these up to about 1150 wide, and twice that on a 4K screen
TAU = math.tau
CARS = "E:/traffic/assets/"
HCARS = "E:/bigest highway/assets/models/"
LOW_ORBIT = "E:/owen-car-game/Art/Exports/"
PC_SHOP = "E:/owen-pc-shop-game/Art/"

# ---------------------------------------------------------------- helpers
_mats = {}
ANIM = []          # functions called with t every frame


def lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def mat(hexcol, rough=0.5, metal=0.0, emit=0.0, coat=0.25):
    key = (hexcol, rough, metal, emit, coat)
    if key in _mats:
        return _mats[key]
    rgb = [lin(int(hexcol[i:i + 2], 16) / 255) for i in (1, 3, 5)]
    m = bpy.data.materials.new(hexcol)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = 0.12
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
        b.width, b.segments, b.limit_method = bevel, 5, "ANGLE"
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


def cyl(r, h, loc, m, bevel=0.03, parent=None, rot=(0, 0, 0), v=64, r2=None):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=loc, rotation=rot, vertices=v)
    else:
        bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=h, location=loc, rotation=rot, vertices=v)
    return finish(bpy.context.object, m, min(bevel, h * 0.4), parent=parent)


def ball(r, loc, m, parent=None, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=56, ring_count=32)
    bpy.context.object.scale = scale
    return finish(bpy.context.object, m, smooth=True, parent=parent)


def ring(r, w, loc, m, parent=None, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=w, location=loc, rotation=rot,
                                     major_segments=72, minor_segments=16)
    return finish(bpy.context.object, m, smooth=True, parent=parent)


def fades(o, r):
    """Lets a ring get thinner until it's gone, so it never vanishes with a pop. Returns set(0..1)."""
    o.shape_key_add(name="Basis")
    k = o.shape_key_add(name="thin")
    for i, v in enumerate(o.data.vertices):
        d = math.hypot(v.co.x, v.co.y) or 1
        k.data[i].co = (v.co.x / d * r, v.co.y / d * r, 0)
    return lambda u: setattr(k, "value", min(0.985, ease((u - 0.5) / 0.5)))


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


def soften(o, seen):
    """The games' own models have knife-sharp edges. Round them off so they catch the light."""
    if o.data not in seen:
        seen.add(o.data)
        bm = bmesh.new()
        bm.from_mesh(o.data)
        size = max(o.dimensions) or 1
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=size * 1e-4)
        bm.to_mesh(o.data)
        bm.free()
        for p in o.data.polygons:
            p.use_smooth = True
        for m in o.data.materials:
            if m and m.use_nodes and m.node_tree.nodes.get("Principled BSDF"):
                b = m.node_tree.nodes["Principled BSDF"]
                b.inputs["Coat Weight"].default_value = 0.8
                b.inputs["Coat Roughness"].default_value = 0.06
    k = max(o.matrix_world.to_scale()) or 1
    b = o.modifiers.new("b", "BEVEL")
    b.width, b.segments, b.limit_method, b.angle_limit = max(o.dimensions) / k * 0.012, 3, "ANGLE", 0.45
    b.use_clamp_overlap = True
    w = o.modifiers.new("w", "WEIGHTED_NORMAL")
    w.keep_sharp = True


def model(path, length, paint=None, soft=True):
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
    seen = set()
    for o in new:
        if o.type == "MESH" and soft:
            soften(o, seen)
        if o.parent is None or o.parent not in new:
            o.parent = off
        if paint and o.type == "MESH":
            for sl in o.material_slots:
                if sl.material and sl.material.name.startswith("paint"):
                    sl.material = mat(paint, 0.3, 0.1, coat=1.0)
    return root


def base(col, size=4.6, side=None, thick=0.4):
    box((size, size, thick), (0, 0, -thick / 2), col, 0.12)
    if side:
        box((size - 0.1, size - 0.1, thick * 0.9), (0, 0, -thick * 1.2), side, 0.12)
        rnd = random.Random(9)
        r_, g_, b_ = (int(side[i:i + 2], 16) for i in (1, 3, 5))
        for i in range(34 if r_ > b_ + 25 else 0):  # stones showing in the earth on the two sides you can see
            a, z, r = rnd.uniform(-size / 2 + 0.25, size / 2 - 0.25), rnd.uniform(-thick * 1.45, -thick * 1.15), rnd.uniform(0.03, 0.08)
            p, k = ((a, -size / 2 + 0.05, z), (1, 0.25, 0.7)) if i % 2 else ((size / 2 - 0.05, a, z), (0.25, 1, 0.7))
            ball(r, p, shade(side, rnd.uniform(-0.2, 0.35)), scale=k)


def sway(e, amount=0.03, laps=1):
    ph = (e.location.x * 1.7 + e.location.y * 2.3) % TAU

    def go(t):
        e.rotation_euler.x = amount * math.sin(TAU * laps * t + ph)
        e.rotation_euler.y = amount * 1.3 * math.sin(TAU * laps * t + ph + 1.1)
    ANIM.append(go)
    return e


def shade(hexcol, k):
    """The same colour, lighter (k > 0) or darker (k < 0)."""
    v = [int(hexcol[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02X%02X%02X" % tuple(int(c + ((255 - c) * k if k > 0 else c * k)) for c in v)


def tree(loc, s=1.0, col="#3E9B4F"):
    """A fir tree on even spots, a round leafy tree on others."""
    e = empty(loc)
    e.scale = (s, s, s)
    cyl(0.05, 0.36, (0, 0, 0.18), "#7A5230", 0.01, e, v=20, r2=0.038)
    if int(abs(loc[0] * 10) + abs(loc[1] * 7)) % 3:
        for i, (r, h, z) in enumerate(((0.33, 0.4, 0.42), (0.27, 0.37, 0.63), (0.2, 0.34, 0.83))):
            cyl(r, h, (0, 0, z), shade(col, 0.07 * i), 0.045, e, v=40, r2=0.02)
    else:
        for i, (x, y, z, r) in enumerate(((0, 0, 0.62, 0.27), (0.17, 0.05, 0.52, 0.18), (-0.15, -0.09, 0.54, 0.19), (0.02, -0.15, 0.74, 0.18), (-0.05, 0.13, 0.8, 0.17))):
            ball(r, (x, y, z), shade(col, 0.05 * i), e)
    return sway(e)


def bush(loc, s=1.0, col="#4CA653"):
    e = empty(loc)
    e.scale = (s, s, s)
    for i, (x, y, r) in enumerate(((0, 0, 0.15), (0.14, 0.03, 0.11), (-0.13, 0.02, 0.12), (0.03, -0.1, 0.1))):
        ball(r, (x, y, r * 0.75), shade(col, 0.06 * i), e)
    return sway(e, 0.02)


def cloud(loc, s=0.35, drift=0.15, laps=1, parent=None, col="#FFFFFF"):
    c = empty(loc, parent)
    m = mat(col, 0.95, coat=0.0)
    for dx, dy, dz, r in ((-0.85, 0, -0.1, 0.62), (-0.2, 0.1, 0.18, 0.92), (0.55, -0.05, 0.05, 0.78), (1.15, 0, -0.14, 0.5), (0.1, -0.4, -0.12, 0.6)):
        ball(s * r, (dx * s, dy * s, dz * s), m, c, (1, 0.9, 0.82))
    x, z, ph = loc[0], loc[2], (loc[0] * 2 + loc[1]) % TAU

    def go(t):
        c.location.x = x + drift * math.sin(TAU * laps * t + ph)
        c.location.z = z + drift * 0.25 * math.sin(TAU * laps * t + ph + 1.6)
    ANIM.append(go)
    return c


def lamp(x, y, h=1.0, arm=(0.3, 0.0), col="#FFE3A3", em=7.0, z=0.0, post="#5B6170"):
    a = math.atan2(arm[1], arm[0])
    cyl(0.05, 0.06, (x, y, z + 0.03), post, 0.01, v=24)
    cyl(0.024, h, (x, y, z + h / 2), post, 0, v=20)
    box((math.hypot(*arm) + 0.03, 0.035, 0.03), (x + arm[0] / 2, y + arm[1] / 2, z + h), post, 0.008, rot=(0, 0, a))
    box((0.18, 0.085, 0.03), (x + arm[0], y + arm[1], z + h - 0.018), mat(col, emit=em), 0.01, rot=(0, 0, a))


def copies(protos, spots):
    """Lots of small things that share their shape, so a field of grass costs almost nothing."""
    for i, (x, y, z, r, s) in enumerate(spots):
        for p in protos[i % len(protos)]:
            o = p.copy()
            bpy.context.scene.collection.objects.link(o)
            o.location, o.rotation_euler, o.scale = (x, y, z), (0, 0, r), (s, s, s)
    for ps in protos:
        for p in ps:
            p.hide_render = True


def meadow(free, n=170, seed=1, half=2.2, z=0.0, green="#6DB65B", flowers=("#FFFFFF", "#FFD84A", "#FF8FB5")):
    """Tufts of grass, flowers and pebbles wherever free(x, y) says there is room."""
    rnd = random.Random(seed)
    protos = []
    for k in (-0.22, 0.12):
        me = bpy.data.meshes.new("tuft")
        v, f = [], []
        for i in range(6):
            a, h, l = TAU * i / 6 + rnd.random(), rnd.uniform(0.07, 0.12), rnd.uniform(0.02, 0.06)
            c, d = math.cos(a), math.sin(a)
            j = len(v)
            v += [(c * 0.012 - d * 0.011, d * 0.012 + c * 0.011, 0), (c * 0.012 + d * 0.011, d * 0.012 - c * 0.011, 0), (c * l, d * l, h)]
            f.append((j, j + 1, j + 2))
        me.from_pydata(v, [], f)
        o = bpy.data.objects.new("tuft", me)
        bpy.context.scene.collection.objects.link(o)
        protos.append([finish(o, mat(shade(green, k), 0.8, coat=0))])
    for c in flowers:
        protos.append([cyl(0.006, 0.09, (0, 0, 0), shade(green, -0.2), 0, v=6), ball(0.026, (0, 0, 0), c)])
        for vtx in protos[-1][0].data.vertices:
            vtx.co.z += 0.045
        for vtx in protos[-1][1].data.vertices:
            vtx.co.z = vtx.co.z * 0.6 + 0.095
    protos.append([ball(0.035, (0, 0, 0), "#B9B6AE", scale=(1, 0.8, 0.6))])
    order = [0, 1, 0, 1, 2, 0, 1, 0, 1, 3, 1, 0, 0, 1, 4, 1, 0, 5]
    spots = []
    while len(spots) < n:
        x, y = rnd.uniform(-half, half), rnd.uniform(-half, half)
        if free(x, y):
            spots.append((x, y, z, rnd.uniform(0, TAU), rnd.uniform(0.7, 1.25)))
    for k in range(len(protos)):
        copies([protos[k]], [p for i, p in enumerate(spots) if order[i % len(order)] == k])


def fence(x0, y0, x1, y1, m="#FFFDF5", step=0.15, h=0.26):
    d = math.hypot(x1 - x0, y1 - y0)
    a = math.atan2(y1 - y0, x1 - x0)
    for i in range(int(d / step) + 1):
        k = i * step / d
        box((0.07, 0.025, h), (lerp(x0, x1, k), lerp(y0, y1, k), h / 2), m, 0.012, rot=(0, 0, a))
    for z in (0.09, 0.19):
        box((d, 0.018, 0.03), ((x0 + x1) / 2, (y0 + y1) / 2, z), m, 0.005, rot=(0, 0, a))


def confetti(n, x0, x1, y0, y1, z0, z1, cols=("#FFD23F", "#FF5C7A", "#2EC8E8", "#8CFF6B", "#FFFFFF", "#C08CFF"), seed=3, laps=1):
    rnd = random.Random(seed)
    for i in range(n):
        o = box((0.07, 0.045, 0.008), (0, 0, 0), cols[i % len(cols)], 0)
        x, y, ph, sp = rnd.uniform(x0, x1), rnd.uniform(y0, y1), rnd.random(), rnd.choice((1, 2))

        def go(t, o=o, x=x, y=y, ph=ph, sp=sp):
            u = (t * laps + ph) % 1
            o.location = (x + 0.12 * math.sin(TAU * (u * 2 + ph)), y + 0.1 * math.cos(TAU * (u * 2 + ph)), lerp(z1, z0, u))
            o.rotation_euler = (TAU * sp * u, TAU * 2 * u, ph * 6)
            k = max(0.001, min(1, u * 8, (1 - u) * 8))
            o.scale = (k, k, k)
        ANIM.append(go)


def smoke(x, y, z, n=7, rise=1.1, r=0.12, col="#FFFFFF", lean=0.35, laps=1):
    for i in range(n):
        o = ball(r, (0, 0, 0), mat(col, 0.95, coat=0))

        def go(t, o=o, i=i):
            u = (t * laps + i / n) % 1
            o.location = (x + lean * u * u + 0.05 * math.sin(TAU * (u + i * 0.3)), y, z + rise * u)
            k = max(0.001, (0.45 + 1.1 * u) * min(1, u * 9) * min(1, (1 - u) * 2.6))
            o.scale = (k, k, k)
        ANIM.append(go)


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
    box((0.32, 0.03, 0.3), (0.22, -0.45, 0.42), "#FFFFFF", 0.008, e)
    box((0.26, 0.04, 0.24), (0.22, -0.455, 0.42), mat("#FFE9A8", emit=1.4), 0.01, e)
    for dx, dz in ((0.03, 0.26), (0.28, 0.03)):
        box((dx, 0.05, dz), (0.22, -0.458, 0.42), "#FFFFFF", 0.004, e)
    box((0.32, 0.03, 0.09), (0.22, -0.48, 0.26), "#7A5230", 0.01, e)
    for i in range(5):
        ball(0.032, (0.1 + i * 0.06, -0.49, 0.32), ("#FF5C7A", "#FFD84A")[i % 2], e)
    ball(0.016, (-0.15, -0.48, 0.22), "#FFD23F", e)
    box((0.34, 0.16, 0.05), (-0.22, -0.52, 0.02), "#C9C3B6", 0.012, e)
    box((0.03, 0.26, 0.24), (0.55, 0.0, 0.42), mat("#FFE9A8", emit=1.4), 0.01, e)
    box((0.16, 0.16, 0.42), (0.34, 0.14, 1.06), shade(roof, -0.25), 0.015, e)
    box((0.2, 0.2, 0.05), (0.34, 0.14, 1.28), shade(roof, 0.25), 0.012, e)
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
    if parent is None and w > 0.5:
        box((w + 0.05, w + 0.05, 0.05), (x, y, z + 0.06), shade(col, -0.3), 0.01)
        box((w * 0.3, w * 0.24, 0.12), (x - w * 0.18, y + w * 0.12, z + h + 0.15), "#C9CED8", 0.015)
        cyl(w * 0.1, 0.16, (x + w * 0.24, y + w * 0.1, z + h + 0.17), "#9BA3B3", 0.012, v=32)
        cyl(0.008, 0.4, (x + w * 0.3, y - w * 0.25, z + h + 0.28), "#5B6170", 0, v=10)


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
            cyl(w, l, (0, 0, -l / 2), c, 0.03, p, v=28)
            ball(w * (1.25 if z < 0.4 else 1.05), (0.03 if z < 0.4 else 0, 0, -l), "#F7F7F7" if z < 0.4 else skin, p, (1.4, 1, 0.8) if z < 0.4 else (1, 1, 1))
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
            cyl(0.1, 0.1, (x, y, 0.1), "#22242C", 0.025, e, (math.pi / 2, 0, 0), 48)
            cyl(0.055, 0.106, (x, y, 0.1), mat("#D5DAE3", 0.25, 0.7), 0.008, e, (math.pi / 2, 0, 0), 32)
    box((0.15, 0.2, 0.12), (-0.25, 0, 0.2), mat("#8A92A3", 0.3, 0.7), 0.02, e)
    for y in (-0.06, 0.06):
        cyl(0.022, 0.16, (-0.36, y, 0.2), mat("#C9CED8", 0.25, 0.8), 0, e, (0, math.pi / 2, 0), 20)
    ring(0.055, 0.012, (0.1, 0, 0.3), "#16181F", e, (0, -0.9, 0))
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
    for y in (-1.6, 0.9):  # crash barriers
        box((4.5, 0.03, 0.07), (0, y, 0.17), mat("#D5DAE3", 0.3, 0.6), 0.012)
        for i in range(12):
            box((0.03, 0.04, 0.16), (-2.1 + i * 0.382, y, 0.08), "#8A92A3", 0.005)
    for x in (-1.55, 1.05):
        lamp(x, 1.02, 1.25, (0, -0.42))
    g = "#1E8A54"
    for y in (-1.72, 1.12):
        cyl(0.045, 1.55, (1.75, y, 0.78), "#8A92A3", 0, v=20)
    box((0.07, 2.9, 0.07), (1.75, -0.3, 1.5), "#8A92A3", 0.01)
    for y, a in ((-0.98, "EXIT 14"), (0.28, "AIRPORT")):
        box((0.05, 1.12, 0.44), (1.69, y, 1.42), g, 0.03)
        box((0.02, 1.04, 0.36), (1.668, y, 1.42), "#FFFFFF", 0.02)
        box((0.024, 1.0, 0.32), (1.665, y, 1.42), g, 0.02)
        words(a, 0.2, (1.79, y, 1.42), "#FFFFFF", 0.004, rot=(math.pi / 2, 0, math.pi / 2))
        box((0.012, 1.08, 0.4), (1.721, y, 1.42), g, 0.02)
    flames = []
    for sy in (-0.3, 0.3):
        o = cyl(0.07, 0.42, (0, 0, 0), mat("#6FE3FF", emit=2.6), 0, fly, (0, -math.pi / 2, 0), 32, r2=0.0)
        flames.append((o, sy))

    def soar(t):
        a = TAU * t
        fly.location = (math.sin(a) * 0.75, -0.35 + 0.35 * math.sin(2 * a), 1.95 + 0.22 * math.sin(a + 0.8))
        fly.rotation_euler = (0.3 * math.cos(2 * a), -0.12 * math.cos(a + 0.8), 0.16 * math.cos(2 * a))
        for i, (o, sy) in enumerate(flames):
            k = 1 + 0.3 * math.sin(TAU * 13 * t + i * 2)
            o.location, o.scale = (-0.78 - 0.21 * k, sy, 0.2), (1, 1, k)
    ANIM.append(soar)
    cloud((-1.7, 1.9, 2.5), 0.3), cloud((1.5, 2.0, 2.9), 0.24, 0.22)
    meadow(lambda x, y: y > 1.1 or y < -1.75, 190, green="#6DB65B")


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
    rnd = random.Random(12)
    for i in range(5):  # little woods on the hills. The same in every sixth of the planet, because a loop is a sixth of a turn
        side, a0 = (1, -1)[i % 2], rnd.uniform(0, TAU / 6)
        y, r, col = side * rnd.uniform(0.98, 1.3), 1.62, shade("#3E9B4F", rnd.uniform(-0.1, 0.2))
        rr = math.sqrt(max(0.1, r * r - y * y)) + 0.16
        for k in range(6):
            a = a0 + TAU * k / 6
            e = empty((math.cos(a) * rr, y, math.sin(a) * rr), g)
            e.rotation_euler = (0, math.pi / 2 - a, 0)
            cyl(0.12, 0.32, (0, 0, 0.16), col, 0.012, e, v=20, r2=0.0)
    for i in range(6):
        cl = empty((0, 0, 0.35))
        cloud((0, (1.5, -1.45)[i % 2], 2.2), 0.17, 0.0, parent=cl)
        ANIM.append(lambda t, cl=cl, i=i: setattr(cl.rotation_euler, "y", TAU * (i / 6 - t / 3)))
    moon = ball(0.3, (0, 0, 0), mat("#E9E6DC", 0.9, coat=0))
    for v_ in ((0.5, -0.7, 0.5), (-0.4, -0.8, 0.1), (0.1, -0.85, -0.45), (0.8, -0.4, 0)):
        ball(0.09, Vector(v_).normalized() * 0.235, mat("#C9C5B8", 0.9, coat=0), moon)

    def orbit(t):
        a = TAU * t
        moon.location = (math.cos(a) * 2.75, 0.4 + math.sin(a) * 2.2, 1.75 + 0.6 * math.cos(a + 0.5))
        moon.rotation_euler.z = a * 1
    ANIM.append(orbit)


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
        about = seg(t, 0.465, 0.535) + seg(t, 0.955, 1.0)  # turn round at each end
        r.rotation_euler.z = -math.pi / 2 + 0.5 * seg(k, 0.5, 0.7) + math.pi * about
        b_ = max(0.001, 1 - seg(t, 0.45, 0.5) + seg(t, 0.96, 1.0))  # into the truck, and a new one from the house
        bag.scale = (b_, b_, 1.1 * b_)
        sw(TAU * 7 * t)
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
    fence(-2.1, -0.75, -0.85, -0.75), fence(-0.25, -0.75, 2.1, -0.75)
    for x, y, k in ((-1.05, 0.2, 1.1), (0.75, 0.25, 1.3), (1.15, 0.35, 1.0), (-1.75, -0.45, 1.0)):
        bush((x, y, 0), k)
    lamp(-1.75, -0.95, 1.35, (0, -0.35), em=12)
    red, blue = [box((0.12, 0.16, 0.09), (0, 0, 0), mat(c, emit=3.5), 0.02) for c in ("#FF2B3D", "#2B6BFF")]
    pc = empty()  # here come the police
    box((1.0, 0.46, 0.2), (0, 0, 0.24), mat("#F7F8FA", 0.3, coat=1), 0.07, pc)
    box((0.52, 0.42, 0.2), (-0.05, 0, 0.42), "#1D2028", 0.07, pc)
    box((0.42, 0.47, 0.17), (0.02, 0, 0.245), "#1D2028", 0.02, pc)
    for x in (-0.3, 0.32):
        for y in (-0.22, 0.22):
            cyl(0.11, 0.09, (x, y, 0.12), "#16181F", 0.025, pc, (math.pi / 2, 0, 0))
            cyl(0.055, 0.1, (x, y, 0.12), mat("#D5DAE3", 0.25, 0.7), 0.01, pc, (math.pi / 2, 0, 0))
    for y in (-0.14, 0.14):
        box((0.03, 0.09, 0.06), (0.5, y, 0.27), mat("#FFF6D8", emit=8), 0.01, pc)
    for o, y in ((red, -0.09), (blue, 0.09)):
        o.parent, o.location = pc, (-0.05, y, 0.55)

    def chase(t):
        k = seg(t, 0.55, 0.8) - seg(t, 0.86, 1.0)
        pc.location = (lerp(-2.75, -0.95, k), -1.85, 0.045)
        q = max(0.001, min(1, k * 6))
        pc.scale = (q, q, q)
        on = int(t * 32) % 2
        red.scale, blue.scale = ((1, 1, 1), (0.5, 0.5, 0.3))[::1 if on else -1]
    ANIM.append(chase)
    meadow(lambda x, y: y > -0.7 and not (-0.85 < x < -0.2 and y < 0.2) and not (abs(x) < 1.1 and 0.05 < y < 1.75), 170, green="#3F8F57")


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
    for y in (-1.27, -1.83):
        box((4.5, 0.07, 0.07), (0, y, 0.03), "#D8CDB8", 0.015)
    for i in range(2):  # river boats
        b_ = empty()
        box((0.62, 0.2, 0.1), (0, 0, 0.06), "#FFFFFF", 0.04, b_)
        box((0.36, 0.15, 0.08), (-0.05, 0, 0.14), ("#FF5A36", "#1C4796")[i], 0.02, b_)
        box((0.3, 0.155, 0.04), (-0.05, 0, 0.14), "#27303F", 0.005, b_)

        def sail(t, b_=b_, i=i):
            u = (t + i / 2) % 1
            k = max(0.001, min(1, u * 9, (1 - u) * 9))
            b_.location = (lerp(-2.05, 2.05, u) * (1, -1)[i], (-1.42, -1.68)[i], 0.03 + 0.008 * math.sin(TAU * 4 * t + i))
            b_.rotation_euler.z, b_.scale = (0, math.pi)[i], (k, k, k)
        ANIM.append(sail)
    box((0.4, 0.78, 0.05), (0.75, -1.55, 0.27), "#E3D3B4", 0.015)
    for y in (-1.3, -1.8):
        box((0.36, 0.09, 0.26), (0.75, y, 0.13), "#D8C49E", 0.015)
    for x in (0.57, 0.93):
        box((0.03, 0.78, 0.07), (x, -1.55, 0.33), "#CDB88F", 0.01)
    for x in (-1.75, -0.75, 1.75):
        lamp(x, -1.14, 0.55, (0, -0.1))
    for x, y in ((-0.95, -0.35), (0.95, -0.35), (-1.0, 1.05), (1.05, 1.1)):
        bush((x, y, 0), 0.9, "#4C9C50")
    box((0.4, 1.3, 0.012), (0, -0.55, 0.004), "#E8DCC0", 0)
    cloud((-1.5, 1.6, 2.3), 0.27), cloud((1.75, 1.2, 1.9), 0.22, 0.2)
    light = ball(0.03, (-0.2, 0, 0.08), mat("#FF2B3D", emit=20), d)
    ANIM.append(lambda t: setattr(light, "scale", (1,) * 3 if int(t * 8) % 2 else (0.4,) * 3))
    meadow(lambda x, y: y > -1.05 and abs(x) > 0.25 and not (abs(x) < 0.7 and -0.3 < y < 1) and not (abs(x) > 1.35 and y > 0.1), 170, 3, green="#8CC26B")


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
    fence(-2.15, 0.52, -1.7, 0.52), fence(-1.05, 0.52, 0.05, 0.52), fence(0.9, 0.52, 2.15, 0.52)
    for x, y, k in ((-0.45, 0.8, 1.2), (1.25, 0.85, 1.1), (-2.0, 0.85, 0.9)):
        bush((x, y, 0), k)
    lamp(-0.45, 0.3, 1.2, (0, -0.35))
    smoke(-0.96, 1.5, 1.55, 6, 0.8, 0.09)
    beacon = cyl(0.06, 0.09, (0.98, 0, 1.1), mat("#FF9A1F", emit=4), 0.02, tr)
    ANIM.append(lambda t: setattr(beacon, "scale", (1, 1, 1) if int(t * 12) % 2 else (0.6, 0.6, 0.5)))
    for y in (-0.3, 0.3):
        box((0.03, 0.14, 0.1), (1.3, y, 0.42), mat("#FFF6D8", emit=6), 0.01, tr)
    ring(0.0951, 0.012, (0, -0.44, 0.72), "#FFFFFF", tr, (math.pi / 2, 0, 0)).location.x = 0.42
    birds = []
    for i in range(3):
        e = empty()
        ball(0.05, (0, 0, 0), "#FFFFFF", e, (1.6, 0.8, 0.8))
        birds.append((e, [box((0.07, 0.2, 0.012), (0, sy * 0.1, 0), "#FFFFFF", 0.004, empty((0, 0, 0.02), e)) for sy in (-1, 1)]))

    def flap(t):
        for i, (e, ws) in enumerate(birds):
            a = TAU * t + i * 0.45
            e.location = (0.1 + math.cos(a) * 1.7, 0.6 + math.sin(a) * 1.0, 2.35 + 0.15 * math.sin(2 * a + i))
            e.rotation_euler = (0, 0, a + math.pi / 2)
            for w_, sy in zip(ws, (-1, 1)):
                w_.parent.rotation_euler.x = sy * 0.7 * math.sin(TAU * 12 * t + i)
    ANIM.append(flap)
    meadow(lambda x, y: (y > 0.55 and not (abs(x + 1.35) < 0.7 and y > 0.75) and not (abs(x - 0.45) < 0.7 and y > 0.8)) or y < -1.95, 150, 4, green="#79B85E")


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
            sw(TAU * 7 * t + i)
            if i == 3:
                mark.location = (x, y, 1.27 + 0.07 * math.sin(TAU * 3 * t))
                mark.rotation_euler.z = TAU * t
    ANIM.append(go)
    neon = [mat(c, emit=1.7) for c in ("#2EE8D8", "#FF4FA8", "#FFD23F", "#8C6BFF")]
    for i, (x, y, w, h) in enumerate(((-1.4, 1.4, 1.15, 2.2), (1.4, 1.4, 1.15, 1.6), (-1.4, -1.4, 1.0, 0.5), (1.45, -1.45, 0.95, 0.62))):
        for a, b in (((w + 0.1, 0.03, 0.03), (0, -1)), ((0.03, w + 0.1, 0.03), (1, 0))):
            box(a, (x + b[0] * (w / 2 + 0.05), y + b[1] * (w / 2 + 0.05), h + 0.02), neon[i], 0)
    for x, y, arm in ((-0.6, 2.05, (0.3, 0)), (0.62, -2.05, (-0.3, 0)), (2.05, 0.62, (0, -0.3)), (-2.05, -0.6, (0, 0.3))):
        lamp(x, y, 0.95, arm, "#FFD9A3", 12, post="#5A4A80")
    words("TAG", 0.5, (1.4, 0.75, 1.95), neon[1], 0.05)
    gems = [cyl(0.11, 0.13, (0, 0, 0), neon[i % 4], 0, v=6, r2=0.0) for i in range(4)]
    for g_ in gems:
        cyl(0.11, 0.13, (0, 0, -0.13), g_.data.materials[0], 0, g_, (math.pi, 0, 0), 6, r2=0.0)

    def spin(t):
        for i, g_ in enumerate(gems):
            a = TAU * (i / 4) + 0.785
            g_.location = (math.cos(a) * 1.75 * (1 if i % 2 else 0.0) + (0 if i % 2 else (1.75, 0, -1.75, 0)[i]), math.sin(a) * 0.0 + ((0, 1.75, 0, -1.75)[i]), 0.42 + 0.07 * math.sin(TAU * (2 * t + i / 4)))
            if i % 2:
                g_.location.x = 0
            g_.rotation_euler.z = TAU * t
    ANIM.append(spin)
    beam = ring(0.3, 0.025, (0, 0, 0), mat("#FF3B3B", emit=2.2))
    beam_out = fades(beam, 0.3)

    def follow(t):
        u = (t * 6) % 1
        beam.location = (mark.location.x, mark.location.y, 0.05)
        beam.scale = (0.6 + 0.9 * u, 0.6 + 0.9 * u, max(0.05, 1 - u))
        beam_out(u)
    ANIM.append(follow)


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
    rnd = random.Random(21)
    for i, (p, z) in enumerate(pads):  # each island gets its own look
        for k in range(3):
            a = rnd.uniform(0, TAU)
            ball(rnd.uniform(0.07, 0.13), (math.cos(a) * 0.3, math.sin(a) * 0.3, -0.22 - 0.1 * k), "#A9784F", p, (1, 1, 1.4))
        ring(0.5, 0.045, (0, 0, 0.03), shade(cols[i], 0.35), p)
        for k in range(5):
            a = TAU * k / 5 + i
            ball(0.035, (math.cos(a) * 0.4, math.sin(a) * 0.4, 0.13), ("#FFFFFF", "#FFE14D", "#FF7FA8")[k % 3], p, (1, 1, 0.7))
        a = TAU * i / 6
        e = empty((math.cos(a) * 0.34, math.sin(a) * 0.34, 0.1), p)
        if i % 2:
            cyl(0.03, 0.2, (0, 0, 0.1), "#9B6B43", 0, e, v=16)
            ball(0.15, (0, 0, 0.29), shade(cols[(i + 2) % 6], -0.08), e)
        else:
            cyl(0.04, 0.1, (0, 0, 0.05), "#FFF6E3", 0.01, e, v=20)
            ball(0.1, (0, 0, 0.12), "#FF5C7A", e, (1, 1, 0.7))
            for b_ in range(4):
                ball(0.022, (math.cos(b_ * 1.6) * 0.07, math.sin(b_ * 1.6) * 0.07, 0.155), "#FFFFFF", e)
    ring(0.55, 0.04, (0, 0, 0.87), "#FFD23F")
    for i in range(3):
        z = 0.5 - i * 0.2
        ball(0.13, (0.1 * (-1) ** i, 0.05, z - 0.2), "#B98255", scale=(1, 1, 1.5))
    racers = []
    for col, lag in (("#2EC8E8", 2.0), ("#FFC94D", 4.0)):  # two others chasing round
        e = empty()
        ball(0.22, (0, 0, 0.22), col, e, (1, 1, 1.08))
        for sy in (-1, 1):
            ball(0.046, (0.19, 0.075 * sy, 0.28), "#FFFFFF", e)
            ball(0.025, (0.226, 0.075 * sy, 0.28), "#1B1B22", e)
            ball(0.075, (0.04, 0.11 * sy, 0.03), shade(col, -0.25), e, (1.4, 1, 0.7))
        racers.append((e, lag))

    def hop(t):
        for e, lag in racers:
            s_ = (t * 6 + lag) % 6
            i, u = int(s_), s_ - int(s_)
            a, b = pads[i][0], pads[(i + 1) % 6][0]
            k = ease(max(0, (u - 0.18) / 0.82))
            e.location = (lerp(a.location.x, b.location.x, k), lerp(a.location.y, b.location.y, k), lerp(a.location.z, b.location.z, k) + 0.1 + 0.95 * math.sin(math.pi * k))
            e.rotation_euler.z = math.atan2(b.location.y - a.location.y, b.location.x - a.location.x)
            sq = 0.24 * math.sin(math.pi * min(1, u / 0.18)) if u < 0.18 else -0.12 * math.sin(math.pi * k)
            e.scale = (1 + sq * 0.6, 1 + sq * 0.6, 1 - sq)
    ANIM.append(hop)
    cloud((-2.35, -0.9, -0.75), 0.36, 0.2), cloud((0.2, 2.2, 0.2), 0.42, 0.12), cloud((-0.9, -1.9, -0.9), 0.25, 0.25), cloud((0.9, 1.7, 2.75), 0.24, 0.2)
    confetti(34, -1.7, 1.7, -1.4, 1.4, 0.1, 2.9)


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
    for i in range(3):  # ripples running out to sea
        r_ = ring(1, 0.008, (0, 0, -0.2), "#BFEBFF")

        def rip(t, r_=r_, i=i, out=fades(r_, 1)):
            u = (t + i / 3) % 1
            k = lerp(2.2, 2.48, u)
            r_.scale = (k, k, 1)
            out(1 - 0.5 * math.sin(math.pi * u) ** 0.7)
        ANIM.append(rip)
    boat = empty()
    box((0.34, 0.14, 0.08), (0, 0, 0.03), "#FFFFFF", 0.03, boat)
    cyl(0.01, 0.42, (0, 0, 0.26), "#9B6B43", 0, boat, v=10)
    sail = cyl(0.2, 0.36, (0.0, 0, 0.3), "#FF5C7A", 0, boat, v=3, r2=0.0)
    sail.scale = (0.75, 0.06, 1)

    def cruise(t):
        a = -TAU * t + 0.6
        boat.location = (math.cos(a) * 2.36, math.sin(a) * 2.36, -0.18 + 0.012 * math.sin(TAU * 5 * t))
        boat.rotation_euler = (0.06 * math.sin(TAU * 3 * t), 0, a - math.pi / 2)
    ANIM.append(cruise)
    for a, c in ((0.85, "#FF5C7A"), (2.1, "#FFD23F"), (3.6, "#2EC8E8"), (5.05, "#8CFF6B")):
        x, y = math.cos(a) * 2.07, math.sin(a) * 2.07
        cyl(0.012, 0.3, (x, y, 0.12), "#FFFFFF", 0, v=10)
        cyl(0.17, 0.09, (x, y, 0.29), c, 0.008, v=16, r2=0.01)
    boxes = [box((0.16, 0.16, 0.16), (0, 0, 0), mat(("#FFD23F", "#FF7FD0", "#4FDCFF")[i], 0.15, emit=1.2), 0.03) for i in range(3)]
    for b_ in boxes:
        words("?", 0.14, (0, -0.083, 0), "#FFFFFF", 0.004, b_)

    def bob(t):
        for i, b_ in enumerate(boxes):
            a = TAU * i / 3 + 0.35
            b_.location = (math.cos(a) * 1.45, math.sin(a) * 1.45, 0.55 + 0.05 * math.sin(TAU * (2 * t + i / 3)))
            b_.rotation_euler = (0, 0, TAU * t + i)
    ANIM.append(bob)
    cloud((-1.7, 1.5, 2.0), 0.25), cloud((1.6, 1.7, 1.75), 0.28, 0.2)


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
    for x, y, k in ((-2.05, 0.9, 0.9), (2.08, 0.75, 1.0), (-1.2, 1.95, 0.8), (1.15, 2.0, 0.95), (0.1, 2.05, 0.75), (-2.05, -1.1, 0.8), (2.05, -1.0, 0.75)):
        tree((x, y, 0), k)
    for x, y, arm in ((-1.75, 1.6, (0.25, -0.25)), (1.75, 1.6, (-0.25, -0.25)), (-1.72, -1.6, (0.25, 0.25))):
        lamp(x, y, 1.3, arm, "#FFFFFF", 9)
    box((1.25, 0.05, 0.05), (0, 0.27, 0.98), "#E63232", 0.01)
    for x in (-0.6, 0.6):
        cyl(0.02, 0.55, (x, 0.27, 0.7), "#D9DDE5", 0, v=12)
    box((1.3, 0.55, 0.03), (0, 0.05, 1.0), "#E63232", 0.01)
    flags = [box((0.2, 0.012, 0.13), (0, 0, 0), c, 0.004, empty((x, 0.27, 1.17))) for x, c in ((-0.5, "#FFD23F"), (0.0, "#FFFFFF"), (0.5, "#2B7BFF"))]
    for f_ in flags:
        cyl(0.01, 0.3, (0, 0, -0.03), "#D9DDE5", 0, f_.parent, v=8)
        f_.location = (0.1, 0, 0.05)
    ANIM.append(lambda t: [setattr(f_.parent.rotation_euler, "z", 0.4 * math.sin(TAU * (2 * t + i / 3))) for i, f_ in enumerate(flags)] and None)
    dust = [ball(0.05, (0, 0, 0), mat("#E9E2D2", 0.95, coat=0)) for _ in range(15)]

    def kick(t):  # a puff behind each kart
        for j, o in enumerate(dust):
            i, u = j % n, ((t * 10) + j / 15 * 3) % 1
            a = TAU * (t + i / n) - 0.24 - 0.3 * u
            d = karts[i][1]
            o.location = (math.cos(a) * (1.59 + d), math.sin(a) * (1.14 + d), 0.08 + 0.12 * u)
            k = max(0.001, (0.5 + u) * (1 - u) * 1.2)
            o.scale = (k, k, k)
    ANIM.append(kick)
    cloud((-1.6, 1.7, 2.1), 0.26), cloud((1.7, 1.3, 2.3), 0.22, 0.2)
    confetti(16, -0.5, 0.5, -1.6, -0.7, 0.3, 1.9)
    meadow(lambda x, y: (x / 2.08) ** 2 + (y / 1.66) ** 2 > 1 or ((x / 1.05) ** 2 + (y / 0.6) ** 2 < 1 and abs(x) > 0.65), 170, 5, green="#58A34B")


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
    lamp(-0.2, -1.25, 0.95, (0, -0.3)), lamp(2.05, -1.25, 0.95, (0, -0.3))
    tree((-2.0, 0.65, 0), 0.75), tree((1.95, 1.75, 0), 0.8), tree((0.05, 1.9, 0), 0.8)
    for x, y in ((-0.05, 0.35), (1.75, 0.45), (-1.35, 0.75)):
        bush((x, y, 0), 0.9)
    heli = empty()  # the boss arrives
    ball(0.17, (0, 0, 0), mat("#E3262E", 0.3, coat=1), heli, (1.45, 1, 1))
    ball(0.135, (0.11, 0, 0.02), mat("#16202E", 0.1, coat=1), heli, (1.2, 1, 0.95))
    box((0.42, 0.045, 0.05), (-0.36, 0, 0.05), "#E3262E", 0.015, heli)
    box((0.09, 0.02, 0.16), (-0.55, 0, 0.1), "#E3262E", 0.008, heli)
    cyl(0.015, 0.1, (0, 0, 0.2), "#5B6170", 0, heli, v=12)
    for y in (-0.12, 0.12):
        box((0.4, 0.02, 0.02), (0, y, -0.2), "#5B6170", 0.005, heli)
    rotor = empty((0, 0, 0.26), heli)
    for a in (0, math.pi / 2):
        box((1.0, 0.05, 0.01), (0, 0, 0), "#2B2F3A", 0, rotor, (0, 0, a))

    def hover(t):
        a = TAU * t
        heli.location = (-0.85 + 0.55 * math.sin(a), 0.75 + 0.35 * math.cos(a), 2.35 + 0.1 * math.sin(2 * a))
        heli.rotation_euler = (0.1 * math.sin(a), 0.1 * math.cos(a), 0.25 * math.cos(a))
        rotor.rotation_euler.z = TAU * 21 * t / 2
    ANIM.append(hover)
    cloud((1.95, 1.0, 2.9), 0.22, 0.15), cloud((-1.9, 1.7, 1.85), 0.25)
    meadow(lambda x, y: y < -1.05 and y > -1.28 or (y > -0.15 and not (0.25 < x < 1.45 and y > 0.45) and not (x < -0.25 and y > 0.85)) or y < -2.08, 130, 6, green="#5BB84C")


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
    for sx in (-1, 1):
        ring(0.275, 0.022, (sx * 0.5, -0.36, 0.36), "#8C9BFF", pad)
    box((0.42, 0.16, 0.06), (0, 0.42, 0.255), mat("#5B5BF0", 0.2, emit=1.5), 0.04, pad)
    for sx in (-1, 1):
        box((0.6, 0.16, 0.2), (sx * 0.98, 0.76, 0.05), "#C9CEE8", 0.07, pad)
        cyl(0.05, 0.05, (sx * 0.38, 0.3, 0.26), "#3F497A", 0.01, pad)
    more = []
    p = empty()  # a chess pawn
    cyl(0.14, 0.06, (0, 0, -0.18), "#2B2F45", 0.02, p)
    cyl(0.1, 0.26, (0, 0, -0.03), "#2B2F45", 0.01, p, r2=0.045)
    ball(0.09, (0, 0, 0.16), "#2B2F45", p)
    more.append(p)
    p = empty()  # a bowling pin
    ball(0.1, (0, 0, -0.08), "#FFFFFF", p, (1, 1, 1.6))
    ball(0.062, (0, 0, 0.16), "#FFFFFF", p, (1, 1, 1.25))
    ring(0.055, 0.012, (0, 0, 0.08), "#E3262E", p)
    more.append(p)
    p = empty()  # a dice
    box((0.32, 0.32, 0.32), (0, 0, 0), "#FF4F7B", 0.05, p)
    for v_ in ((0.161, 0, 0), (0.08, 0.161, 0.08), (-0.08, 0.161, -0.08), (0.08, -0.161, 0.08), (0, -0.161, 0), (-0.08, -0.161, -0.08), (0.08, 0.08, 0.161), (-0.08, -0.08, 0.161)):
        ball(0.032, v_, "#FFFFFF", p)
    more.append(p)
    p = empty()  # a snake with somewhere to be
    for k in range(6):
        ball(0.085 - 0.006 * k, (0.12 * (2.5 - k), 0.07 * math.sin(k * 1.4), 0), ("#5CD66B", "#3FB34F")[k % 2], p)
    for sy in (-1, 1):
        ball(0.022, (0.36, 0.035 * sy, 0.055), "#16181F", p)
    more.append(p)

    def drift(t):
        for i, o in enumerate(more):
            a = -TAU * (i / len(more) + t) + 0.9
            o.location = (math.cos(a) * 1.25, 0.7 + math.sin(a) * 0.8, 2.6 + 0.15 * math.sin(2 * a + i))
            o.rotation_euler = (0.4 * math.sin(TAU * t + i), 0.35 * math.cos(TAU * t + i), TAU * t + i)
    ANIM.append(drift)
    confetti(22, -2.2, 2.2, -0.7, 1.5, 0.3, 2.9)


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


def arcade(back, screens):
    """Little arcade machines around the back of the stage, with their screens flickering."""
    for i, c in enumerate(screens):
        a = 2.17 + (i - (len(screens) - 1) / 2) * (0.5 if len(screens) < 6 else 0.41)
        e = empty((math.cos(a) * 1.72, math.sin(a) * 1.72, 0.12))
        e.rotation_euler.z, e.scale = a - math.pi / 2, (0.82,) * 3
        box((0.42, 0.34, 0.95), (0, 0.04, 0.475), back, 0.04, e)
        box((0.44, 0.2, 0.17), (0, -0.09, 0.98), mat(c, emit=0.7), 0.03, e)
        box((0.36, 0.05, 0.3), (0, -0.135, 0.68), "#0E1030", 0.02, e)
        scr = box((0.31, 0.03, 0.25), (0, -0.155, 0.68), mat(c, emit=1.6), 0.01, e)
        box((0.4, 0.22, 0.07), (0, -0.2, 0.46), shade(back, 0.2), 0.02, e)
        cyl(0.014, 0.09, (-0.09, -0.22, 0.53), "#16181F", 0, e, v=12)
        ball(0.032, (-0.09, -0.22, 0.58), "#FF3B4E", e)
        for k in range(3):
            cyl(0.022, 0.03, (0.04 + k * 0.055, -0.22, 0.5), ("#FFD23F", "#5CD66B", "#4FDCFF")[k], 0.005, e, v=16)
        ANIM.append(lambda t, scr=scr, i=i: setattr(scr, "scale", (1, 1, 0.82 + 0.18 * abs(math.sin(TAU * 3 * t + i)))))


def mimi100():
    number("100", ("#FF4757", "#FFFFFF", "#18BFE0"), "#4FD8F5", [
        ball(0.22, (0, 0, 0), "#FF4757"), box((0.34, 0.34, 0.34), (0, 0, 0), "#FFD23F", 0.04),
        ring(0.2, 0.08, (0, 0, 0), "#18BFE0"), ball(0.2, (0, 0, 0), "#5CD66B"), cyl(0.2, 0.36, (0, 0, 0), "#FF8A3D", 0.03)])
    arcade("#1B2A78", ("#FF4757", "#FFD23F", "#4FD8F5", "#5CD66B", "#FF8A3D"))
    for i in range(20):
        a = TAU * i / 20
        b_ = ball(0.05, (math.cos(a) * 1.96, math.sin(a) * 1.96, 0.02), mat(("#FFD23F", "#FFFFFF")[i % 2], emit=2))
        ANIM.append(lambda t, b_=b_, i=i: setattr(b_, "scale", ((1.25,) * 3 if (i + int(t * 16)) % 2 else (0.7,) * 3)))
    confetti(28, -1.9, 1.9, -1.5, 1.5, 0.2, 2.9)


def mimi200():
    pac = ball(0.27, (0, 0, 0), "#FFD23F")
    star = cyl(0.27, 0.1, (0, 0, 0), "#FFE680", 0.03, v=5)
    number("200", ("#FFD23F", "#FF4757", "#FFD23F"), "#8CFF6B", [
        pac, box((0.34, 0.34, 0.34), (0, 0, 0), "#5CD66B", 0.03), star, box((0.4, 0.28, 0.05), (0, 0, 0), "#FFFFFF", 0.02),
        ball(0.22, (0, 0, 0), "#FF8A3D"), ring(0.2, 0.08, (0, 0, 0), "#C08CFF"), cyl(0.23, 0.42, (0, 0, 0), "#18BFE0", 0.02, r2=0.0, v=4), box((0.3, 0.3, 0.3), (0, 0, 0), "#FF4757", 0.03)])
    arcade("#0B5B63", ("#FFD23F", "#8CFF6B", "#FF4757", "#C08CFF", "#4FD8F5", "#FF8A3D", "#FF7FD0"))
    for i in range(24):
        a = TAU * i / 24
        b_ = ball(0.05, (math.cos(a) * 1.96, math.sin(a) * 1.96, 0.02), mat(("#8CFF6B", "#FFD23F")[i % 2], emit=2))
        ANIM.append(lambda t, b_=b_, i=i: setattr(b_, "scale", ((1.25,) * 3 if (i + int(t * 16)) % 2 else (0.7,) * 3)))
    confetti(44, -2.0, 2.0, -1.6, 1.6, 0.2, 3.0, seed=8)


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
    halo_out = fades(halo, 0.4)

    def go(t):
        pin.location = (0.1, -0.1, 0.12 + 0.28 * abs(math.sin(TAU * t)))
        pin.rotation_euler.z = 0.0
        s = 0.5 + 0.8 * ((2 * t) % 1)
        halo.scale = (s, s, max(0.02, 1 - (2 * t) % 1))
        u = (2 * t) % 1
        halo_out(u if u > 0.12 else 1 - 0.5 * u / 0.12)
    ANIM.append(go)
    fly = model(HCARS + "volt.glb", 1.15)

    def up(t):
        a = TAU * t
        fly.location = (math.cos(a) * 1.0, 0.2 + math.sin(a) * 0.95, 2.35 + 0.12 * math.sin(2 * a))
        fly.rotation_euler = (-0.28, 0.0, a + math.pi / 2)
    ANIM.append(up)
    for x, y, arm in ((-0.42, -0.62, (0, -0.35)), (0.62, 0.42, (0, 0.35)), (2.05, -0.62, (0, -0.35)), (-2.05, 0.42, (0, 0.35))):
        lamp(x, y, 1.0, arm)
    for y0 in (-1.15, 0.95):  # zebra crossings
        for sx in (-1, 1):
            for k in range(5):
                box((0.2, 0.07, 0.012), (0.1 + sx * 0.52, y0 - 0.26 + k * 0.13, 0.034), "#F5F5F5", 0)
    lights = []
    for x, y in ((0.62, -0.68), (-0.42, 0.48)):
        cyl(0.022, 0.75, (x, y, 0.37), "#2B2F3A", 0, v=14)
        box((0.11, 0.1, 0.3), (x, y, 0.82), "#2B2F3A", 0.02)
        lights.append([ball(0.036, (x + 0.02, y - 0.05, 0.91 - 0.09 * k), mat(c, emit=2.6)) for k, c in enumerate(("#FF3B3B", "#FFC83D", "#4CFF7A"))])

    def change(t):
        now = 2 if t < 0.5 else 1 if t < 0.62 else 0
        for ls in lights:
            for k, l in enumerate(ls):
                l.scale = (1, 1, 1) if k == now else (0.35,) * 3
    ANIM.append(change)
    drive_lane([model(CARS + "basic_car.glb", 0.8)], -0.97, 0.04, direction=-1)
    drive_lane([model(CARS + "truck.glb", 1.15)], 0.76, 0.04)
    jets = [cyl(0.045, 0.3, (-0.62, sy * 0.2, 0.14), mat("#6FE3FF", emit=2.6), 0, fly, (0, -math.pi / 2, 0), 24, r2=0.0) for sy in (-1, 1)]
    ANIM.append(lambda t: [setattr(j, "scale", (1, 1, 1 + 0.35 * math.sin(TAU * 13 * t + i))) for i, j in enumerate(jets)] and None)
    cloud((-1.75, 1.2, 2.75), 0.28), cloud((1.9, 0.9, 2.55), 0.24, 0.2)
    meadow(lambda x, y: (-0.7 < y < 0.5 and abs(x - 0.1) > 0.45 and not (-1.9 < x < -1.0 and y > -0.55) and not (x > 0.95 and y > -0.52)) or y < -1.6 and abs(x - 0.1) > 0.45, 120, 7, green="#8DB870")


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
    for x in (-1.9, 0.0, 1.9):
        lamp(x, 1.35, 1.05, (0, -0.3), "#FFFFFF", 12)
    for k in range(3):  # a full grandstand
        box((3.9, 0.2, 0.2 + 0.18 * k), (0, 1.62 + 0.2 * k, 0.1 + 0.09 * k), "#4A5060", 0.015)
    rnd = random.Random(5)
    crowd = []
    for i in range(54):
        c = ("#FFD23F", "#2EC8E8", "#FF5C7A", "#FFFFFF", "#8CFF6B", "#FF8A3D")[rnd.randrange(6)]
        o = ball(0.055, (-1.85 + (i % 18) * 0.217 + rnd.uniform(-0.03, 0.03), 1.6 + 0.2 * (i // 18), 0.27 + 0.18 * (i // 18)), c, scale=(1, 1, 1.25))
        crowd.append((o, o.location.z, (i % 18) / 18))
    for x in (-1.6, 1.6):
        box((0.06, 0.06, 0.5), (x, 1.75, 0.95), "#8A92A3", 0.01)
    exhaust = [cyl(0.06, 0.45, (0, 0, 0), mat(c, emit=2.6), 0, car, (0, -math.pi / 2, 0), 28, r2=0.0) for c in ("#FF8A1F", "#FF8A1F")]
    sparks = [box((0.09, 0.012, 0.012), (0, 0, 0), mat("#FFD98A", emit=14), 0) for _ in range(16)]
    wind = [box((0.75, 0.012, 0.012), (0, 0, 0), mat("#FFFFFF", emit=1.2), 0) for _ in range(9)]
    sp = [(rnd.random(), rnd.uniform(-0.35, 0.35), rnd.uniform(0.15, 0.6)) for _ in sparks]
    wp = [(rnd.random(), rnd.uniform(-1.5, 0.75), rnd.uniform(0.25, 1.1)) for _ in wind]

    def rush(t):
        for o, z, ph in crowd:  # a wave goes along the seats
            o.location.z = z + 0.1 * max(0, math.sin(TAU * (t - ph))) ** 3 + 0.015 * abs(math.sin(TAU * (4 * t + ph * 7)))
        for i, o in enumerate(exhaust):
            k = 1 + 0.4 * math.sin(TAU * 17 * t + i * 2)
            o.location, o.scale = (-1.08 - 0.22 * k, (-0.2, 0.2)[i], 0.24), (1, 1, k)
        for o, (ph, y, h) in zip(sparks, sp):
            u = (t * 5 + ph) % 1
            o.location = (car.location.x - 0.95 - 1.1 * u, car.location.y + y * (0.6 + u), 0.06 + h * 4 * u * (1 - u) * 0.5)
            k = max(0.001, 1 - u)
            o.scale = (k, k, k)
        for o, (ph, y, z) in zip(wind, wp):
            u = (ph - 3 * t) % 1
            o.location = (lerp(-1.85, 1.85, u), y, z)
            o.scale = (max(0.001, min(1, u * 5, (1 - u) * 5)), 1, 1)
    ANIM.append(rush)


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
    for i, (x, y, z, face) in enumerate(((-3, -3, 0, 0), (-1, -4, -1, 0), (0, -4, -1, 0), (-2, -4, 0, 0), (4, 0, 0, 1), (4, 2, -1, 1), (4, 1, 0, 1), (3, 3, -1, 1), (2, 4, 0, 1))):
        c = ("#5FE0E8", "#FFD23F", "#FF5C5C")[i % 3]
        for k in range(4):  # gems showing in the sides
            u, v = (k % 2 - 0.5) * 0.2 + rnd.uniform(-0.04, 0.04), (k // 2 - 0.5) * 0.2 + rnd.uniform(-0.04, 0.04)
            at = (x * s + u, y * s - s / 2, z * s + v) if face == 0 else (x * s + s / 2, y * s + u, z * s + v)
            box((0.1, 0.1, 0.1), at, mat(c, 0.15, emit=0.5), 0.012)
    pig = empty()
    box((0.44, 0.28, 0.26), (0, 0, 0.3), "#FF9DB5", 0.02, pig)
    head = empty((0.28, 0, 0.38), pig)
    box((0.22, 0.25, 0.24), (0, 0, 0), "#FFABC0", 0.02, head)
    box((0.05, 0.13, 0.09), (0.125, 0, -0.03), "#F07F9C", 0.01, head)
    for sy in (-1, 1):
        box((0.02, 0.04, 0.04), (0.112, sy * 0.085, 0.05), "#22242C", 0, head)
    legs = [box((0.09, 0.09, 0.18), (sx * 0.15, sy * 0.09, 0.09), "#F58FA9", 0.01, pig) for sx in (-1, 1) for sy in (-1, 1)]

    def trot(t):
        a = TAU * t
        pig.location = (-0.75 + 0.42 * math.cos(a), -1.05 + 0.42 * math.sin(a), 0.23 + 0.02 * abs(math.sin(TAU * 8 * t)))
        pig.rotation_euler.z = a + math.pi / 2
        head.rotation_euler.y = 0.12 * math.sin(TAU * 4 * t)
        for i, l in enumerate(legs):
            l.rotation_euler.y = 0.5 * math.sin(TAU * 8 * t + (0, math.pi, math.pi, 0)[i])
    ANIM.append(trot)
    for x, y, c in ((-3, -1, "#FF4D5E"), (-2, -3, "#FFD84A"), (0, -3, "#FF4D5E"), (1, 0, "#FFD84A"), (-4, 0, "#FFFFFF"), (4, 1, "#FF4D5E")):
        box((0.03, 0.03, 0.14), (x * s, y * s, 0.3), "#3F9E45", 0)
        box((0.09, 0.09, 0.08), (x * s, y * s, 0.4), c, 0.012)
    for x, y in ((0.55, -0.15), (1.95, 0.35)):  # torches
        box((0.05, 0.05, 0.26), (x, y, 0.36), WD, 0.005)
        fl_ = box((0.07, 0.07, 0.09), (x, y, 0.53), mat("#FFB02E", emit=5), 0.01)
        ANIM.append(lambda t, fl_=fl_, x=x: setattr(fl_, "scale", (1, 1, 1 + 0.3 * math.sin(TAU * 9 * t + x * 4))))
    for i, (x, y, z) in enumerate(((1.5, 1.6, 2.6), (-0.4, 2.1, 3.0), (2.2, -0.4, 2.2))):  # square clouds
        e = empty()
        for dx, dy, w, d in ((0, 0, 0.75, 0.36), (0.2, 0.18, 0.42, 0.36), (-0.24, -0.12, 0.36, 0.3)):
            box((w, d, 0.17), (dx, dy, 0), mat("#FFFFFF", 0.95, coat=0), 0.012, e)
        ANIM.append(lambda t, e=e, x=x, y=y, z=z, i=i: setattr(e, "location", (x + 0.25 * math.sin(TAU * t + i * 2), y, z)))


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
    hit = [ring(0.5, 0.025, (0.35, -0.35, 0.54), mat("#FFD23F", emit=2.6)) for _ in range(2)]
    hit_out = [fades(r_, 0.5) for r_ in hit]
    bits = [box((0.07, 0.05, 0.02), (0, 0, 0), mat(("#4FC3FF", "#FFFFFF", "#FFD23F")[i % 3], emit=1.0), 0.004) for i in range(14)]
    rnd = random.Random(2)
    bp = [(TAU * i / 14, rnd.uniform(0.6, 1.3), rnd.uniform(0.7, 1.5)) for i in range(14)]

    def smash(t):  # it lands halfway through
        for i, r_ in enumerate(hit):
            u = (t - 0.5 - i * 0.04) / 0.2
            k = 0.001 if not 0 < u < 1 else 0.7 + 1.6 * u
            r_.scale = (k, k, max(0.001, 1 - u) if 0 < u < 1 else 0.001)
            hit_out[i](u)
        for i, (o, (a, d, h)) in enumerate(zip(bits, bp)):
            u = (t - 0.5) / 0.32
            if 0 < u < 1:
                o.location = (0.35 + math.cos(a) * d * u, -0.35 + math.sin(a) * d * u, 0.55 + h * 4 * u * (1 - u) * 0.7 - 0.4 * u)
                o.rotation_euler = (9 * u + i, 7 * u, i)
                k = min(1, (1 - u) * 4)
                o.scale = (k, k, k)
            else:
                o.scale = (0.001,) * 3
    ANIM.append(smash)
    for i in range(6):  # bubbling lava
        o = ball(0.07, (1.3 + 0.1 * i, 1.05 + 0.23 * (i % 3), 0.25), mat("#FFB02E", emit=8))
        ANIM.append(lambda t, o=o, i=i: setattr(o, "scale", (max(0.001, math.sin(math.pi * ((2 * t + i / 6) % 1))),) * 3))
    smoke(1.55, 1.3, 0.35, 6, 1.0, 0.1, "#FFE0C9", 0.1)
    for y in (0.0, 0.42, 0.84):  # broken ones so far
        q = phone(0.5, "#5B6170", "#22262F")
        q.location, q.rotation_euler = (1.75, -1.75 + y, 0.04), (-math.pi / 2, 0, 0.4 + y)
    can = empty((1.55, -0.35 + 0.1, 0.3))
    lamp(-1.95, 1.95, 1.6, (0.3, -0.3), "#FFFFFF", 10), lamp(2.0, 0.35, 1.1, (-0.3, -0.1), "#FFFFFF", 10)
    bpy.data.objects.remove(can)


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
            p.scale = (0.72 * max(0.001, min(ease(u / 0.07), ease((1 - u) / 0.07))),) * 3
        f = max(0, math.sin(TAU * t + math.pi / 2)) ** 6
        press.location = (0, -0.85, 1.4 - 0.62 * f)
        ph0.location = (1.45, 1.35, 3.12 + 0.06 * math.sin(TAU * t))
        ph0.rotation_euler = (0, 0, TAU * t)
    # the belt moves one phone per loop, so phones must look alike at the seam: use one design
    for p in items[1:]:
        for a, b in zip(p.children, items[0].children):
            a.data = b.data
    ANIM.append(go)
    cyl(0.13, 0.75, (-1.75, 1.6, 1.7), "#C9503E", 0.02)
    ring(0.13, 0.025, (-1.75, 1.6, 2.07), "#F5F0E6")
    smoke(-1.75, 1.6, 2.15, 7, 0.95, 0.13)
    words("PHONES", 0.3, (-0.95, 0.28, 1.45), mat("#FFD23F", emit=2.5), 0.03)
    for x, y, z, r in ((1.75, -0.02, 0.13, 0.1), (1.45, 0.05, 0.13, -0.15), (1.62, 0.02, 0.39, 0.3), (2.0, 0.12, 0.13, 0.2)):
        box((0.26, 0.26, 0.26), (x, y, z), "#D9A15E", 0.015, rot=(0, 0, r))
        box((0.265, 0.05, 0.265), (x, y, z), "#F2D9A8", 0.004, rot=(0, 0, r))
    lamp(0.55, 0.35, 1.05, (0, -0.35)), tree((2.05, 0.75, 0), 0.65), tree((0.55, 1.95, 0), 0.9)
    bot = empty((-1.75, -1.65, 0))  # a robot waving the phones through
    box((0.3, 0.24, 0.3), (0, 0, 0.36), "#F5F5F5", 0.05, bot)
    box((0.26, 0.22, 0.2), (0, 0, 0.64), "#35BEEB", 0.05, bot)
    for sx in (-1, 1):
        ball(0.03, (sx * 0.06, 0.112, 0.66), mat("#FFFFFF", emit=5), bot)
        cyl(0.06, 0.09, (sx * 0.1, 0, 0.07), "#3C4049", 0.02, bot, (0, math.pi / 2, 0))
    cyl(0.01, 0.12, (0, 0, 0.79), "#5B6170", 0, bot, v=10)
    ball(0.03, (0, 0, 0.86), mat("#FF3B4E", emit=8), bot)
    arms = []
    for sx in (-1, 1):
        p_ = empty((sx * 0.18, 0, 0.46), bot)
        cyl(0.035, 0.26, (0, 0, -0.12), "#C9CED8", 0.02, p_, v=20)
        ball(0.05, (0, 0, -0.26), "#FFC800", p_)
        arms.append(p_)

    def wave(t):
        arms[0].rotation_euler.x = 1.3 + 0.7 * math.sin(TAU * 2 * t)
        arms[1].rotation_euler.x = 0.25 * math.sin(TAU * 2 * t)
        bot.rotation_euler.z = -0.5 + 0.12 * math.sin(TAU * t)
        bot.location.z = 0.02 * abs(math.sin(TAU * 2 * t))
    ANIM.append(wave)
    pops = [ball(0.045, (0, 0, 0), mat("#FFE680", emit=12)) for _ in range(8)]

    def stamp(t):  # sparks as the press comes down
        for i, o in enumerate(pops):
            u = (t + 0.02) % 1 / 0.16
            a = TAU * i / 8
            o.location = (math.cos(a) * 0.5 * (0.6 + u), -0.85 + math.sin(a) * 0.5 * (0.6 + u), 0.45 + 0.5 * u * (1.4 - u))
            o.scale = (max(0.001, 1 - u) if u < 1 else 0.001,) * 3
    ANIM.append(stamp)
    cloud((-0.4, 1.9, 2.7), 0.24), cloud((2.0, 0.3, 2.5), 0.2, 0.2)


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
    team = []
    for i, (c, x, y, turn) in enumerate((("#1D3B8B", 1.25, -1.55, 2.0), ("#E3262E", 0.55, 0.75, 1.2), ("#1D3B8B", -0.55, 0.55, 0.6), ("#E3262E", 0.3, -1.6, 2.9), ("#FFD23F", -1.65, -0.35, -0.2))):
        e, sw = runner(c, ("#F2C9A0", "#8A5A3A", "#D9A57A")[i % 3], 0.95, hat=("#3A2A1E", "#16181F", "#C9803F")[i % 3])
        team.append((e, sw, x, y, turn, i))

    def match(t):
        for e, sw, x, y, turn, i in team:
            a = TAU * t + i * 1.3
            jump = 0.42 * max(0, math.sin(TAU * t - (0.6, 2.2, 3.4, 5.0, 1.5)[i])) ** 4
            e.location = (x + 0.14 * math.sin(a), y + 0.12 * math.cos(a), 0.02 + jump)
            e.rotation_euler.z = turn + 0.35 * math.sin(a)
            sw(TAU * 5 * t + i)
    ANIM.append(match)
    for x, y, arm in ((-2.15, 2.1, (0.35, -0.35)), (2.15, 2.1, (-0.35, -0.35))):
        lamp(x, y, 2.0 if y > 0 else 1.2, arm, "#FFFFFF", 14)
    box((0.95, 0.09, 0.5), (1.5, 2.05, 1.25), "#16181F", 0.03)
    for x in (1.15, 1.85):
        cyl(0.03, 1.0, (x, 2.07, 0.5), "#4A4F59", 0, v=16)
    words("21 : 18", 0.24, (1.5, 1.99, 1.25), mat("#FFD23F", emit=5), 0.006)
    ring(0.3, 0.014, (0, 1.5, 1.72), "#FFFFFF")


def apex():
    base("#2A1240", side="#17082A")
    sun = mat("#FF8A3D", emit=0.9)
    s = cyl(1.75, 0.08, (0, 2.0, 1.05), sun, 0.0, rot=(math.pi / 2, 0, 0), v=96)
    for i in range(5):
        box((3.6, 0.1, 0.05 + 0.02 * (4 - i)), (0, 1.94, 0.35 + i * 0.26), "#2A1240", 0)
    for x, h, w in ((-1.75, 0.95, 0.85), (-0.95, 0.65, 0.7), (1.0, 0.7, 0.75), (1.8, 1.05, 0.9)):
        cyl(w * 0.8, h, (x, 1.65, h / 2), "#5A2A6E", 0.02, r2=0.02, v=5)
    box((4.6, 2.1, 0.04), (0, -0.75, 0.01), "#3A1B55", 0)
    box((4.6, 0.09, 0.08), (0, -1.8, 0.04), mat("#22E6FF", emit=2.6), 0)
    box((4.6, 0.09, 0.08), (0, 0.3, 0.04), mat("#FF3FA8", emit=2.6), 0)
    lines = [box((0.55, 0.09, 0.02), (0, -0.75, 0.035), "#FFD98A", 0) for _ in range(5)]
    car = model(CARS + "sports_car.glb", 2.1, "#E3262E")
    fl = []
    for y in (-0.26, 0.26):
        for l, c, r in ((0.75, "#FF7A1F", 0.14), (0.45, "#FFE680", 0.08)):
            o = cyl(r, l, (0, 0, 0), mat(c, emit=2.4), 0, r2=0.0, v=20, rot=(0, -math.pi / 2, 0))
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
    palms = []
    for i in range(6):  # palm trees rushing past
        e = empty()
        for k in range(5):
            cyl(0.045 - 0.004 * k, 0.22, (0.02 * k * k * 0.5, 0, 0.1 + 0.2 * k), "#7A3F8A", 0.01, e, v=20)
        for k in range(7):
            b_ = TAU * k / 7
            box((0.42, 0.1, 0.02), (0.16 + math.cos(b_) * 0.18, math.sin(b_) * 0.18, 1.02), "#2EC8A8", 0.008, e, (0, 0.5, b_))
        ball(0.05, (0.16, 0, 0.98), "#FF9A3D", e)
        palms.append((e, i / 6))
    for x, w, h in ((-1.35, 0.3, 0.9), (-0.55, 0.26, 1.25), (0.15, 0.34, 0.8), (0.75, 0.24, 1.35), (1.4, 0.3, 1.0)):  # skyline
        box((w, 0.2, h), (x, 1.15, h / 2), "#3A1B55", 0.01)
        for k in range(int(h / 0.16)):
            for q in (-1, 1):
                if (k * 3 + int(x * 10) + q) % 4:
                    box((w * 0.25, 0.01, 0.06), (x + q * w * 0.22, 1.045, 0.12 + k * 0.16), mat(("#FFD98A", "#FF7FD0", "#7CE8FF")[(k + q) % 3], emit=4), 0)
    grid = [box((4.5, 0.02, 0.012), (0, 0, 0), mat("#FF3FA8", emit=3), 0) for _ in range(4)]
    for i, o in enumerate(grid):
        o.location = (0, 0.42 + i * 0.17, 0.006)

    def blur(t):
        for e, ph in palms:
            u = (ph - 2 * t) % 1
            e.location = (lerp(-2.15, 2.15, u), (0.62, -2.05)[int(ph * 6) % 2], 0)
            k = max(0.001, min(1, u * 7, (1 - u) * 7)) * 0.8
            e.scale = (k, k, k)
    ANIM.append(blur)
    sparks = [box((0.1, 0.014, 0.014), (0, 0, 0), mat("#FFE680", emit=14), 0) for _ in range(14)]
    sp = [(rnd.random(), rnd.uniform(-0.4, 0.4), rnd.uniform(0.2, 0.6)) for _ in sparks]

    def grind(t):
        for o, (ph, y, h) in zip(sparks, sp):
            u = (t * 5 + ph) % 1
            o.location = (car.location.x - 0.9 - 0.9 * u, car.location.y + y, 0.06 + h * 2 * u * (1 - u))
            o.scale = (max(0.001, 1 - u),) * 3
    ANIM.append(grind)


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
        j = 0 if t < 0.18 or t >= 0.72 else (1 if t < 0.45 else 2)
        prev = (j - 1) % 3
        start = (0.72, 0.18, 0.45)[j] if j else 0.72
        k = ease(((t - start) % 1) / 0.14)
        a, b = pts[prev], pts[j]
        cx, cy, cz = (lerp(a[m], b[m], k) for m in range(3))
        cross.location = (cx, cy - 0.12, cz)
        gun.rotation_euler = (math.atan2(cz - 0.5, 2.3), 0, -math.atan2(cx - 0.1, cy + 1.55))
    ANIM.append(go)
    for i, (x, y, r) in enumerate(((-0.75, -1.35, 0.2), (0.95, -1.4, -0.25), (-1.0, -0.15, 0.1))):  # sandbags
        for k in range(5):
            b_ = ball(0.15, (x + (k % 3 - 1) * 0.24 + (0.12 if k > 2 else 0), y, 0.09 + (0.14 if k > 2 else 0)), "#C9A46C", scale=(1, 0.65, 0.55))
            b_.rotation_euler.z = r
    boom = [ring(0.2, 0.02, (0, 0, 0), mat("#FFD23F", emit=2.6), rot=(math.pi / 2, 0, 0)) for _ in tg]
    boom_out = [fades(r_, 0.2) for r_ in boom]
    chips_ = [[box((0.06, 0.06, 0.02), (0, 0, 0), ("#E3262E", "#FFFFFF")[k % 2], 0.004) for k in range(8)] for _ in tg]
    flash = ball(0.16, (0, 0.98, 0.05), mat("#FFE680", emit=20), gun)

    def burst(t):
        f_ = 0.001
        for (p, h, hit), r_, cs, out in zip(tg, boom, chips_, boom_out):
            x, y = p.location.x, p.location.y - 0.15
            u = (t - hit) / 0.13
            k = 0.7 + 1.6 * u if 0 <= u <= 1 else 0.001
            r_.location, r_.scale = (x, y, h), (k, k, max(0.05, 1 - u) if 0 <= u <= 1 else 0.001)
            out(u)
            for j, c in enumerate(cs):
                a, v_ = TAU * j / 8, (t - hit) / 0.22
                on = 0 < v_ < 1
                c.location = (x + math.cos(a) * 0.75 * v_, y - 0.3 * v_, h + math.sin(a) * 0.6 * v_ - 0.9 * v_ * v_)
                c.rotation_euler, c.scale = (v_ * 9, v_ * 7, j), ((1 - v_) if on else 0.001,) * 3
            w = (t - (hit - 0.08)) / 0.03
            if 0 <= w <= 1:
                f_ = 1.2 * (1 - w) + 0.001
        flash.scale = (f_, f_, f_)
    ANIM.append(burst)
    for x, y, c in ((-2.1, 2.1, "#E3262E"), (2.1, 2.1, "#1F5FD0"), (2.1, -2.1, "#1F5FD0"), (-2.1, -2.1, "#E3262E")):
        cyl(0.022, 1.2, (x, y, 0.6), "#F7F7F7", 0, v=14)
        e = empty((x, y, 1.03))
        box((0.42, 0.015, 0.26), (0.21, 0, 0), c, 0.005, e)
        ANIM.append(lambda t, e=e, x=x: setattr(e.rotation_euler, "z", 0.35 * math.sin(TAU * 2 * t + x)))
    for x, y in ((-0.1, 1.85), (1.0, 1.75)):
        cyl(0.17, 0.42, (x, y, 0.21), "#C9503E", 0.02)
        ring(0.17, 0.012, (x, y, 0.3), "#F5F0E6"), ring(0.17, 0.012, (x, y, 0.13), "#F5F0E6")
    meadow(lambda x, y: abs(x) > 1.3 or abs(y) > 1.5, 60, 9, green="#A9935A", flowers=("#E8D9A8", "#C9B27A", "#FFE9B0"))


def airfield():
    """Cleared to Land: a Skipper flying round and round, touching down on runway 09 each time."""
    grass = "#7CC25E"
    base(grass, side="#7A5A3C")
    RY = -1.2
    box((4.6, 1.0, 0.04), (0, RY, 0.012), "#3D424D", 0.0)
    for y in (-0.46, 0.46):
        box((4.5, 0.03, 0.01), (0, RY + y, 0.036), "#F5F5F5", 0)
    for i in range(6):
        box((0.36, 0.045, 0.01), (-0.45 + i * 0.52, RY, 0.036), "#F5F5F5", 0)
    for k in range(6):
        box((0.36, 0.07, 0.01), (-2.02, RY + (k - 2.5) * 0.14, 0.036), "#F5F5F5", 0)
    for sy in (-1, 1):
        box((0.42, 0.12, 0.01), (0.1, RY + sy * 0.24, 0.036), "#F5F5F5", 0)
    for i in range(10):  # lights along the edges
        for sy in (-1, 1):
            x = lerp(-2.15, 2.15, i / 9)
            cyl(0.022, 0.05, (x, RY + sy * 0.56, 0.03), "#5B6170", 0, v=12)
            ball(0.03, (x, RY + sy * 0.56, 0.07), mat("#38F28A" if i == 0 else "#FF4A4A" if i == 9 else "#FFF3C4", emit=5))
    for k in range(4):  # two white, two red: just right
        box((0.09, 0.1, 0.07), (-0.95 + 0.0 * k, RY + 0.66 + k * 0.13, 0.07), "#F0F0F0", 0.01)
        ball(0.032, (-1.0, RY + 0.66 + k * 0.13, 0.08), mat("#FFFFFF" if k > 1 else "#FF2A2A", emit=6))
    # taxiway and apron
    box((0.42, 0.95, 0.03), (1.55, -0.35, 0.008), "#4B505C", 0.0)
    box((2.9, 1.0, 0.03), (0.35, 0.5, 0.008), "#4B505C", 0.0)
    box((0.025, 0.95, 0.008), (1.55, -0.3, 0.027), "#FFC51F", 0)
    box((2.4, 0.025, 0.008), (0.36, 0.17, 0.027), "#FFC51F", 0)
    # hangar
    h = empty((-0.95, 1.5, 0))
    cyl(0.62, 1.1, (0, 0, 0.06), "#E9EEF5", 0.03, h, (math.pi / 2, 0, 0), 64)
    box((1.24, 1.1, 0.12), (0, 0, 0.02), "#C6CFDB", 0.02, h)
    box((0.86, 0.03, 0.44), (0, -0.55, 0.24), "#2E4A7D", 0.01, h)
    for k in range(3):
        box((0.02, 0.035, 0.44), (-0.22 + k * 0.22, -0.56, 0.24), "#DCE4EF", 0, h)
    box((1.3, 1.12, 0.05), (0, 0, 0.0), "#F0B429", 0.01, h)
    # control tower
    tw = empty((0.62, 1.3, 0))
    tw.scale = (0.88, 0.88, 0.88)
    box((0.95, 0.75, 0.42), (0, 0.05, 0.21), "#DCE4EF", 0.03, tw)
    for k in range(5):
        box((0.12, 0.02, 0.15), (-0.34 + k * 0.17, -0.33, 0.24), mat("#FFE9A8", emit=1.0), 0, tw)
    cyl(0.23, 1.15, (0, 0.08, 0.95), "#F7F9FC", 0.02, tw, r2=0.17)
    for z in (0.72, 1.08):
        cyl(0.226 - (z - 0.7) * 0.05, 0.1, (0, 0.08, z), "#E3262E", 0.004, tw)
    cyl(0.26, 0.12, (0, 0.08, 1.54), "#C6CFDB", 0.01, tw, r2=0.38, v=8)
    cyl(0.35, 0.24, (0, 0.08, 1.72), mat("#2A4C78", 0.08, 0.3, coat=1.0), 0.01, tw, r2=0.42, v=8)
    for k in range(8):
        a = TAU * (k + 0.5) / 8
        box((0.02, 0.02, 0.27), (math.cos(a) * 0.385, 0.08 + math.sin(a) * 0.385, 1.72), "#F7F9FC", 0, tw, (0.0, 0, a))
    cyl(0.46, 0.07, (0, 0.08, 1.88), "#F7F9FC", 0.02, tw, v=8)
    cyl(0.02, 0.26, (0, 0.08, 2.03), "#5B6170", 0, tw, v=12)
    dish = empty((0, 0.08, 2.14), tw)
    box((0.42, 0.03, 0.12), (0, 0, 0), "#E3262E", 0.01, dish)
    red = ball(0.035, (0.28, 0.2, 1.97), mat("#FF2A2A", emit=9), tw)
    calls = [ring(0.4, 0.014, (0, 0.08, 1.72), mat("#59E0FF", emit=2.2), tw) for _ in range(2)]
    call_out = [fades(r_, 0.4) for r_ in calls]

    def talk(t):
        dish.rotation_euler.z = TAU * t
        k = 0.4 + 0.9 * pulse(t, 4)
        red.scale = (k, k, k)
        for i, (r_, out) in enumerate(zip(calls, call_out)):
            u = (t * 2 + i / 2) % 1
            k = 1.15 + 0.95 * u
            r_.scale = (k, k, 1)
            out(1 - 0.5 * min(1, u * 6) if u < 0.3 else 0.5 + 0.5 * (u - 0.3) / 0.7)
    ANIM.append(talk)
    # windsock
    cyl(0.018, 0.75, (2.05, 0.62, 0.37), "#F7F7F7", 0, v=12)
    sock = empty((2.05, 0.62, 0.72))
    for k in range(5):
        r = 0.085 - k * 0.011
        cyl(r, 0.09, (0.06 + k * 0.09, 0, 0), "#FF6A2B" if k % 2 == 0 else "#FFFFFF", 0, sock, (0, math.pi / 2, 0), 24, r2=r - 0.011)

    def flap(t):
        sock.rotation_euler = (0, 0.22 + 0.1 * math.sin(TAU * 3 * t), 0.35 + 0.22 * math.sin(TAU * 2 * t))
    ANIM.append(flap)
    # the sign from the menu
    for x, w, c, s_, tc in ((-2.0, 0.34, "#D8232F", "09", "#FFFFFF"), (-1.62, 0.36, "#FFC51F", "A", "#14120A")):
        box((w, 0.08, 0.27), (x, -0.42, 0.2), c, 0.015)
        words(s_, 0.2, (x, -0.465, 0.195), mat(tc, emit=0.5), 0.004)
        for sx in (-1, 1):
            cyl(0.015, 0.1, (x + sx * w * 0.32, -0.42, 0.04), "#3C4049", 0, v=10)
    PL = "E:/owen-plane-game/models/"
    zig = model(PL + "zigzag.glb", 0.72, soft=False)
    zig.location, zig.rotation_euler.z = (0.42, 0.5, 0.025), -0.75
    dart = model(PL + "dart.glb", 0.95, soft=False)
    dart.location, dart.rotation_euler.z = (-0.72, 0.5, 0.025), -1.15
    # the one that flies
    was = set(bpy.data.objects)
    fly = model(PL + "skipper.glb", 1.4, soft=False)
    new = [o for o in bpy.data.objects if o not in was]
    prop = next(o for o in new if o.name.split(".")[0] == "prop")
    for o in new:
        if o.name.split(".")[0] == "blade":
            o.hide_render = True
    prop.rotation_mode = "QUATERNION"
    rest = prop.rotation_quaternion.copy()
    blur = mat("#FFE08A", 0.4, coat=0.0).copy()
    blur.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.16
    edge = mat("#FFC21A", 0.4, coat=0.0).copy()
    edge.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.6
    cyl(0.9, 0.01, (0, 0.03, 0), blur, 0, prop, (math.pi / 2, 0, 0))
    ring(0.92, 0.022, (0, 0.03, 0), edge, prop, (math.pi / 2, 0, 0))
    for a in (0, 1):
        cyl(0.07, 1.8, (0, 0.03, 0), blur, 0, prop, (0, a * math.pi / 2, 0), 12)

    def at(t):
        a = TAU * (t + 0.55)
        return Vector((1.62 * math.sin(a), 0.2 - 1.4 * math.tanh(1.5 * math.cos(a)) / math.tanh(1.5), 0.035 + 2.5 * (0.5 - 0.5 * math.cos(a)) ** 1.35))

    def pose(t):
        d = 1 / 480
        p, v, w = at(t), at(t + d) - at(t - d), None
        w = at(t + 6 * d) - at(t + 4 * d)
        q = at(t - 4 * d) - at(t - 6 * d)
        turn = math.atan2(q.x * w.y - q.y * w.x, q.x * w.x + q.y * w.y) / (10 * d)
        return p, math.atan2(v.y, v.x), math.atan2(v.z, math.hypot(v.x, v.y)), turn

    def circuit_(t):
        p, yaw, up, turn = pose(t)
        low = min(1, p.z / 0.5)
        fly.location = p
        fly.rotation_euler = (-min(0.5, 0.05 * turn) * low, -(up * 0.75 + 0.07 * (1 - low)), yaw)
        prop.rotation_quaternion = rest @ Quaternion((0, 1, 0), TAU * 9 * t)
    ANIM.append(circuit_)
    puffs = [ball(0.05, (0, 0, 0), mat("#FFFFFF", 0.95, coat=0.0)) for _ in range(8)]

    def touch(t):  # a puff of smoke from each wheel
        for i, o in enumerate(puffs):
            u = (t - 0.435 - (i // 2) * 0.008) / 0.16
            k = 0.001 if not 0 < u < 1 else 1.7 * math.sin(math.pi * u ** 0.6) * (0.7 + 0.1 * (i // 2))
            o.location = (-0.16 + (i // 2) * 0.05 - 0.12 * u, RY + (1 if i % 2 else -1) * (0.21 + 0.1 * u), 0.05 + 0.16 * u)
            o.scale = (max(0.001, k),) * 3
    ANIM.append(touch)
    for x, y, s_ in ((-1.95, 1.9, 0.95), (-1.6, 1.25, 0.7), (-2.0, 0.75, 0.8), (-0.12, 2.0, 0.85), (2.0, 1.95, 0.9), (1.45, 2.05, 0.7), (1.95, 1.3, 0.75)):
        tree((x, y, 0), s_)
    bush((-1.75, 0.25, 0), 0.8), bush((1.3, 1.45, 0), 0.7), bush((2.05, 0.1, 0), 0.8)
    cloud((-2.45, 1.3, 2.75), 0.25), cloud((2.5, 1.3, 2.5), 0.27, 0.2), cloud((0.4, 2.4, 3.05), 0.2, 0.18)
    meadow(lambda x, y: (y < -1.82 or -0.6 < y < -0.06 and abs(x - 1.55) > 0.3 and x > -0.8 or x < -1.25 and -0.25 < y < 1.0 or y > 1.05 and 1.15 < x), 120, 12, green="#6DB65B")


def space_car(paint):
    """The car from Low Orbit itself, made toy size. Returns it, its body and its wheels."""
    looks = {"Paint": mat(paint, 0.22, 0.35, coat=1.0), "Glass": mat("#0B0E16", 0.05, 0.0, coat=1.0), "Carbon": mat("#1B1D24", 0.4, 0.2), "Black": mat("#0A0B0E", 0.6), "HeadLight": mat("#EAF4FF", emit=9),
             "TailLight": mat("#FF2A1A", emit=7), "Tyre": mat("#15161A", 0.8), "Rim": mat("#C9CED8", 0.25, 0.9), "Brake": mat("#8B93A3", 0.35, 0.8), "Caliper": mat("#FFB01F", 0.4), "Jet": mat("#9CD2FF", emit=14), "Flame": mat("#8CC4FF", emit=11)}

    def bring(name, parent):
        bpy.ops.object.select_all(action="DESELECT")
        bpy.ops.import_scene.fbx(filepath=LOW_ORBIT + name + ".fbx")
        o = [x for x in bpy.context.selected_objects if x.type == "MESH"][0]
        o.data.transform(o.matrix_world)
        o.matrix_world.identity()
        o.parent = parent
        for slot in o.material_slots:
            slot.material = looks[slot.material.name.split(".")[0]]
        return o
    car, lift = empty(), empty()
    lift.parent = car
    bring("SM_Car_Body", lift)
    bring("SM_Car_Rockets", lift)
    fire = []
    for s in (-1, 1):
        f = bring("SM_Car_Flame", lift)
        f.location = (-2.36, 0.60 * s, 1.07)
        fire.append(f)
    wheels, first = [], None
    for x, y, r in ((1.36, 0.835, 0.345), (1.36, -0.835, 0.345), (-1.32, 0.825, 0.36), (-1.32, -0.825, 0.36)):
        hub = empty((x, y, r), car)
        hub.scale = (r / 0.35,) * 3
        hub.rotation_euler.z = 0 if y > 0 else math.pi
        if first is None:
            first = w = bring("SM_Car_Wheel", hub)
        else:
            w = first.copy()
            bpy.context.scene.collection.objects.link(w)
            w.parent = hub
        wheels.append((w, 1 if y > 0 else -1))
    return car, lift, wheels, fire


def loworbit():
    base("#1B2238", side="#0C1122")
    Y = -0.62                                                  # the road: dark, wet and shiny
    box((4.6, 1.56, 0.05), (0, Y, 0.015), mat("#14161D", 0.09, 0.0, coat=1.0), 0)
    box((4.6, 0.05, 0.10), (0, Y - 0.80, 0.05), mat("#22D3FF", emit=5), 0)
    box((4.6, 0.05, 0.10), (0, Y + 0.80, 0.05), mat("#22D3FF", emit=5), 0)
    for x in (-2.0, 0.35, 0.95, 1.55, 2.1):
        box((0.3, 0.035, 0.008), (x, Y, 0.043), "#E9EDF5", 0)
    X0, X1, HI, C = 0.30, 1.15, 0.33, 1.6                       # the ramp
    n, half = 24, 0.62
    v = [(lerp(X0, X1, i / n), Y + s * half, z) for i in range(n + 1) for s in (-1, 1) for z in (0.04, 0.045 + HI * (i / n) ** C)]
    f = []
    for i in range(n):
        a, b = 4 * i, 4 * i + 4
        f += [(a + 1, b + 1, b + 3, a + 3), (a, b, b + 1, a + 1), (a + 2, a + 3, b + 3, b + 2)]
    f.append((4 * n, 4 * n + 2, 4 * n + 3, 4 * n + 1))
    me = bpy.data.meshes.new("ramp")
    me.from_pydata(v, [], f)
    o = bpy.data.objects.new("ramp", me)
    bpy.context.scene.collection.objects.link(o)
    finish(o, mat("#242936", 0.3))
    up = lambda x: 0.045 + (HI * max(0.0, (x - X0) / (X1 - X0)) ** C if x < X1 else 0)
    v, f = [], []
    for i in range(5):                                         # orange arrows painted on it, glowing
        for s in (-1, 1):
            at = len(v)
            for k in range(9):
                x, y = X0 + 0.17 + i * 0.155 - 0.15 * k / 8, Y + s * 0.56 * k / 8
                v += [(x - 0.05, y, up(max(X0, x - 0.05)) + 0.006), (x, y, up(max(X0, x)) + 0.006)]
            f += [(at + 2 * k, at + 2 * k + 1, at + 2 * k + 3, at + 2 * k + 2) for k in range(8)]
    me = bpy.data.meshes.new("arrows")
    me.from_pydata(v, [], f)
    o = bpy.data.objects.new("arrows", me)
    bpy.context.scene.collection.objects.link(o)
    finish(o, mat("#FF7A1F", emit=5))
    box((0.03, 1.2, 0.05), (X1 + 0.012, Y, 0.045 + HI - 0.05), mat("#FF7A1F", emit=9), 0)
    cols = ("#FF4FB0", "#37E08A", "#9B5CFF", "#22D3FF", "#FFD23F", "#FF6A3D")
    rnd = random.Random(12)
    box((4.6, 0.32, 0.05), (0, 0.34, 0.02), "#39435F", 0)
    for i in range(6):                                         # shops with full, bright shelves
        x = -1.92 + i * 0.77
        box((0.73, 0.55, 0.52), (x, 0.80, 0.28), "#1A2036", 0.02)
        box((0.64, 0.02, 0.36), (x, 0.522, 0.24), mat(shade(cols[i], -0.45), emit=1.5), 0)
        for r in range(3):
            for k in range(6):
                if rnd.random() < 0.85:
                    box((0.07, 0.02, rnd.uniform(0.04, 0.075)), (x - 0.25 + k * 0.1, 0.508, 0.11 + r * 0.115), mat(rnd.choice(cols), emit=3.2), 0)
        box((0.75, 0.03, 0.035), (x, 0.515, 0.475), mat(cols[(i + 2) % 6], emit=8), 0)
    for x, y, w, h, g in ((-1.95, 1.55, 0.62, 1.55, "#FFD9A0"), (-1.15, 1.75, 0.66, 1.05, "#A9DCFF"), (0.65, 1.70, 0.6, 1.25, "#FFC46B"), (1.35, 1.55, 0.58, 2.0, "#BFE3FF"), (2.0, 1.75, 0.5, 1.35, "#FFB3DC")):
        tower(x, y, w, h, "#232B45", g, em=1.5)
        box((w + 0.03, w + 0.03, 0.03), (x, y, h - 0.06), mat(cols[int(h * 10) % 6], emit=6), 0)
    for x in (-1.7, -0.55, 0.6, 1.75):                         # pavement in front, with trees in glowing pots
        tree((x, -1.86, 0.0), 0.62, "#2F9E63")
        cyl(0.17, 0.05, (x, -1.86, 0.03), mat("#37E08A", emit=3), 0, v=40)
    planet = empty((-0.55, 1.95, 2.55))
    sph = ball(0.74, (0, 0, 0), "#FFFFFF", planet)
    m = bpy.data.materials.new("planet")
    m.use_nodes = True
    nt, L = m.node_tree, m.node_tree.links
    co, sep, noise, add, ramp, mul = (nt.nodes.new("ShaderNode" + k) for k in ("TexCoord", "SeparateXYZ", "TexNoise", "Math", "ValToRGB", "Math"))
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 3.0, 5.0
    mul.operation, mul.inputs[1].default_value = "MULTIPLY", 0.11
    L.new(co.outputs["Object"], sep.inputs[0]); L.new(co.outputs["Object"], noise.inputs["Vector"])
    L.new(noise.outputs[0], mul.inputs[0]); L.new(sep.outputs["Z"], add.inputs[0]); L.new(mul.outputs[0], add.inputs[1])
    half_way = nt.nodes.new("ShaderNodeMapRange")
    half_way.inputs[1].default_value, half_way.inputs[2].default_value = -0.70, 0.80
    L.new(add.outputs[0], half_way.inputs[0]); L.new(half_way.outputs[0], ramp.inputs[0])
    bands = ["#C99B5B", "#E8CB90", "#D3A566", "#F4E0B0", "#C08A4A", "#EFD59C", "#DDB673", "#F6E6BD", "#C7954F", "#E6C584"]
    while len(ramp.color_ramp.elements) < len(bands):
        ramp.color_ramp.elements.new(0.5)
    for i, e in enumerate(ramp.color_ramp.elements):
        e.position, e.color = i / (len(bands) - 1), (*[lin(int(bands[i][k:k + 2], 16) / 255) for k in (1, 3, 5)], 1)
    b = nt.nodes["Principled BSDF"]
    L.new(ramp.outputs[0], b.inputs["Base Color"]); L.new(ramp.outputs[0], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value, b.inputs["Roughness"].default_value = 0.28, 0.6
    sph.data.materials.clear()
    sph.data.materials.append(m)
    for r0, r1, c in ((1.03, 1.055, "#C9B48A"), (1.13, 1.142, "#E9DDBF"), (1.22, 1.262, "#B7A27A"), (1.345, 1.36, "#D8C8A2"), (1.47, 1.50, "#A8966F")):   # Saturn's rings: thin lines of dust, and blocks of ice going round between them
        flat_ring(r0, r1, 0, mat(c, 0.6, emit=0.25)).parent = planet
    ice, going, dice = (mat("#CFEBF8", 0.12, coat=1.0), mat("#F2FAFD", 0.2, coat=0.8), mat("#9CCBE2", 0.15, coat=1.0)), empty((0, 0, 0), planet), random.Random(8)
    for k in range(26):                                        # a twelfth of the ring, twelve times: turn it by a twelfth and it looks the same again
        rad, ang, size = dice.uniform(0.98, 1.56), dice.uniform(0, TAU / 12), dice.uniform(0.034, 0.088)
        one = box((size, size * dice.uniform(0.6, 1), size * dice.uniform(0.5, 0.9)), (0, 0, 0), ice[k % 3], size * 0.16)
        spots = [(rad * math.cos(ang + TAU * j / 12), rad * math.sin(ang + TAU * j / 12), dice.uniform(-0.02, 0.02)) for j in range(12)]
        level, turn = spots[0][2], [dice.uniform(0, TAU) for _ in range(3)]
        for j, (x, y, _) in enumerate(spots):
            o = one if j == 0 else one.copy()
            if j:
                bpy.context.scene.collection.objects.link(o)
            o.parent, o.location, o.rotation_euler = going, (x, y, level), (turn[0], turn[1], turn[2] + TAU * j / 12)
    ANIM.append(lambda t: setattr(going, "rotation_euler", (0, 0, TAU / 12 * t)))
    planet.scale = (0.86,) * 3
    ANIM.append(lambda t: (setattr(planet, "location", (-0.62, 1.95, 2.24 + 0.05 * math.sin(TAU * t))), setattr(planet, "rotation_euler", (0.42 + 0.03 * math.sin(TAU * t + 1), 0.30 + 0.03 * math.sin(TAU * t), 0))))
    # up the ramp, off into space, round behind Saturn, and back down onto the road
    K, way = 0.285, [Vector(p) for p in ((-1.62, Y, 0.045), (-0.80, Y, 0.045), (0.20, Y, 0.045), (0.76, Y, 0.165), (1.14, Y, 0.375), (1.98, -0.55, 0.98), (2.36, 0.35, 1.70), (1.58, 1.62, 2.44), (0.46, 2.62, 2.80), (-0.72, 3.00, 2.58),
                                         (-1.94, 2.14, 2.10), (-2.44, 0.92, 1.48), (-2.50, -0.18, 0.80), (-2.20, -0.60, 0.20))]
    line, n = [], len(way)
    for i in range(1400):
        x = i / 1400 * n
        k, u = int(x), x % 1
        a, b, d, e = (way[(k + j) % n] for j in (-1, 0, 1, 2))
        line.append(0.5 * (2 * b + (d - a) * u + (2 * a - 5 * b + 4 * d - e) * u * u + (3 * b - 3 * d + e - a) * u ** 3))
    far = [0.0]
    for i in range(1400):
        far.append(far[-1] + (line[(i + 1) % 1400] - line[i]).length)

    def spot(u):
        """Where a car is after this much of the trip."""
        import bisect
        d = (u % 1) * far[-1]
        i = min(bisect.bisect_right(far, d) - 1, 1399)
        return line[i].lerp(line[(i + 1) % 1400], (d - far[i]) / max(far[i + 1] - far[i], 1e-9))
    cars = [(*space_car(c), ph) for c, ph in (("#FF4A14", 0.0), ("#1F86FF", 0.5))]

    def go(t):
        for car, lift, wheels, fire, ph in cars:
            u = t + ph
            p, q0, q1 = spot(u), spot(u - 0.012), spot(u + 0.012)
            high = seg(p.z, 0.30, 0.75)                        # 0 on its wheels, 1 flying
            nose, bend = (q1 - q0).normalized(), (q0 + q1 - 2 * p) * 260
            z = (Vector((0, 0, 1)) + bend * high * 0.55).normalized()
            z = (z - nose * z.dot(nose)).normalized()
            car.rotation_mode = "QUATERNION"
            car.rotation_quaternion = Matrix((nose, z.cross(nose), z)).transposed().to_quaternion()
            car.location, car.scale = p, (K,) * 3
            for w, s in wheels:
                w.rotation_euler.y = s * TAU * 14 * t
                w.parent.rotation_euler.x = math.pi / 2 * high * (1 if s > 0 else -1)
            for f in fire:
                long = max(0.001, high * (2.3 + 0.35 * math.sin(TAU * 21 * t + ph * 5)))
                f.scale = (long, 0.30 * min(1, high * 3 + 0.001), 0.30 * min(1, high * 3 + 0.001))
    ANIM.append(go)


def through(ctrl, n):
    """n points along a smooth line that goes through every point of ctrl."""
    c = [Vector(p) for p in ctrl]
    c = [2 * c[0] - c[1]] + c + [2 * c[-1] - c[-2]]
    out = []
    for i in range(n):
        x = i / (n - 1) * (len(c) - 3)
        k = min(int(x), len(c) - 4)
        u, (a, b, d, e) = x - k, c[k:k + 4]
        out.append(0.5 * (2 * b + (d - a) * u + (2 * a - 5 * b + 4 * d - e) * u * u + (3 * b - 3 * d + e - a) * u ** 3))
    return out


def tube(r, m, n=40, parent=None):
    """A bendy cable. Returns bend(points, fat): fat(0..1) makes it thicker along the way."""
    cu = bpy.data.curves.new("tube", "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution, cu.use_fill_caps = "3D", r, 7, True
    sp = cu.splines.new("POLY")
    sp.points.add(n - 1)
    sp.use_smooth = True
    o = bpy.data.objects.new("tube", cu)
    bpy.context.scene.collection.objects.link(o)
    cu.materials.append(mat(m) if isinstance(m, str) else m)
    o.parent = parent

    def bend(ctrl, fat=lambda s: 1.0):
        sp.points.foreach_set("co", [v for p in through(ctrl, n) for v in (*p, 1)])
        sp.points.foreach_set("radius", [fat(i / (n - 1)) for i in range(n)])
        cu.update_tag()
        return o
    return bend


def shop_parts(names):
    """The PC parts from Loose Cable itself. put(mesh, product, at, turn, parent, Slot=material) works in the game's own centimetres."""
    import json
    sys.path.insert(0, PC_SHOP)
    import looks
    by = {p["id"]: p for p in json.load(open(PC_SHOP + "products.json", encoding="utf-8"))["products"]}
    kinds, made = {}, {}
    for f in ("Parts/parts.blend", "Shop/shop.blend"):
        with bpy.data.libraries.load(PC_SHOP + "Exports/" + f) as (there, here):
            here.objects = [n for n in there.objects if n[3:] in names]
        kinds.update({o.name[3:]: o for o in here.objects})

    def surface(look, key):
        if key in made:
            return made[key]
        m = made[key] = bpy.data.materials.new(key)
        m.use_nodes = True
        t = m.node_tree
        b, L = t.nodes["Principled BSDF"], t.links
        b.inputs["Roughness"].default_value, b.inputs["Metallic"].default_value = look.get("Rough", 0.4), look.get("Metal", 0)
        b.inputs["Base Color"].default_value = (*look.get("Colour", (0.13, 0.058, 0.03) if look.get("Surface") else (0.008, 0.008, 0.009)), 1)
        pic = look.get("Picture") or ("PcbBoard" if look.get("Board") else None)
        if pic:
            i = t.nodes.new("ShaderNodeTexImage")
            i.image = bpy.data.images.load(PC_SHOP + "Exports/Pictures/%s.png" % pic, check_existing=True)
            if look.get("Board"):                              # the board's picture says where the tracks, the gold and the ink go
                i.image.colorspace_settings.name = "Non-Color"
                sep = t.nodes.new("ShaderNodeSeparateColor")
                L.new(i.outputs["Color"], sep.inputs[0])
                last = None
                for ch, c in ((0, look["Track"]), (2, (0.9, 0.62, 0.3)), (1, look["Ink"])):
                    x = t.nodes.new("ShaderNodeMix")
                    x.data_type = "RGBA"
                    L.new(sep.outputs[ch], x.inputs["Factor"])
                    if last:
                        L.new(last, x.inputs[6])
                    else:
                        x.inputs[6].default_value = (*look["Mask"], 1)
                    x.inputs[7].default_value = (*c, 1)
                    last = x.outputs[2]
                L.new(last, b.inputs["Base Color"])
            else:
                L.new(i.outputs["Color"], b.inputs["Base Color"])
                if look.get("Masked"):
                    L.new(i.outputs["Alpha"], b.inputs["Alpha"])
        return m

    def put(mesh, product=None, at=(0, 0, 0), turn=0.0, parent=None, **own):
        o = kinds[mesh].copy()
        bpy.context.scene.collection.objects.link(o)
        o.hide_render = False
        skin = looks.skin(by[product]) if product else {}
        for slot in o.material_slots:
            n = slot.material.name.split(".")[0]
            slot.link = "OBJECT"
            slot.material = own.get(n) or surface(skin.get(n) or looks.PARTS.get(n) or looks.SHOP[n], n + (product if n in skin else ""))
        o.parent = parent
        o.location, o.rotation_euler = (at[0] / 100, -at[1] / 100, at[2] / 100), (0, 0, -turn)
        return o
    return put


def loosecable():
    """A loose plug with a mind of its own. It pops out and the PC dies; it flops, looks round, dives back in, and everything lights up."""
    px = Vector((0.566, -0.824, 0))                            # towards you, along the ground
    rt = Vector((0.824, 0.566, 0))                             # to the right, as you see it
    up, down = Vector((0, 0, 1)), Vector((0, 0, -1))
    rnd = random.Random(5)
    # ---- a corner of the shop's workbench, drawers and all
    woods = ("#D9A265", "#CF9557", "#DDAA70", "#C98D50", "#D59C5E", "#E0AF78", "#CC9254")
    for i, c in enumerate(woods):
        box((4.6, 4.6 / 7 - 0.012, 0.2), (0, -2.3 + 4.6 / 7 * (i + 0.5), -0.1), mat(c, 0.42, coat=0.35), 0.03)
    teal = mat("#17877F", 0.4, coat=0.5)
    box((4.42, 4.42, 0.44), (0, 0, -0.42), "#23303A", 0.05)
    for sx in (-1.1, 1.1):
        for z in (-0.32, -0.53):
            for at, size, bar in (((sx, -2.215, z), (2.1, 0.05, 0.185), (1, 0)), ((2.215, sx, z), (0.05, 2.1, 0.185), (0, 1))):
                box(size, at, teal, 0.02)
                out = Vector((0, -0.07, 0)) if bar[0] else Vector((0.07, 0, 0))
                cyl(0.018, 0.75, Vector(at) + out + Vector((0, 0, 0.035)), mat("#D8DCE2", 0.2, 0.9), 0.005, rot=(0, math.pi / 2, 0) if bar[0] else (math.pi / 2, 0, 0), v=20)
                box((0.26, 0.012, 0.075) if bar[0] else (0.012, 0.26, 0.075), Vector(at) + out * 0.42 + Vector((0, 0, -0.045)), "#F6EFDF", 0.004)
    box((4.1, 2.42, 0.024), (0, -0.94, 0.012), mat("#13635F", 0.7, coat=0.05), 0.012)
    line = mat("#4FB3A8", 0.7, coat=0)
    for i in range(9):
        box((0.012, 2.26, 0.004), (-1.92 + i * 0.48, -0.94, 0.025), line, 0)
    for i in range(5):
        box((3.94, 0.012, 0.004), (0, -2.04 + i * 0.55, 0.025), line, 0)
    # ---- the wall: a rack of little drawers and a pegboard with tools
    box((4.5, 0.12, 2.3), (0, 2.18, 1.15), mat("#F0803A", 0.75, coat=0.05), 0.03)
    box((4.6, 0.2, 0.1), (0, 2.17, 2.33), "#B97C45", 0.03)
    box((2.62, 0.05, 1.2), (0.83, 2.10, 1.62), mat("#F4EAD3", 0.7, coat=0.05), 0.02)
    for a, b, w, h in ((0.83, 2.23, 2.7, 0.07), (0.83, 1.01, 2.7, 0.07), (-0.5, 1.62, 0.07, 1.2), (2.16, 1.62, 0.07, 1.2)):
        box((w, 0.07, h), (a, 2.085, b), "#B97C45", 0.015)
    hole = cyl(0.014, 0.01, (0, 0, 0), "#7A6A52", 0, rot=(math.pi / 2, 0, 0), v=12)
    for i in range(18):
        for j in range(8):
            o = hole.copy()
            bpy.context.scene.collection.objects.link(o)
            o.location = (-0.37 + i * 0.141, 2.073, 1.13 + j * 0.141)
    hole.hide_render = True
    box((1.42, 0.2, 1.12), (-1.36, 2.05, 1.62), "#23262E", 0.03)
    cols = ("#FF6A1A", "#12A096", "#FFC22E", "#F3EAD6")
    for i in range(4):
        for j in range(4):
            x, z = -1.86 + i * 0.334, 1.22 + j * 0.267
            box((0.305, 0.08, 0.235), (x, 1.935, z), mat(cols[(i * 3 + j) % 4], 0.3, coat=0.6), 0.02)
            box((0.17, 0.01, 0.07), (x, 1.892, z + 0.04), "#FFFDF5", 0.002)
            ball(0.022, (x, 1.885, z - 0.06), "#23262E")
    steel = mat("#C9CED8", 0.22, 0.9)
    for x, c in ((-0.18, "#FF6A1A"), (0.08, "#12A096"), (0.34, "#E2382F")):
        cyl(0.062, 0.32, (x, 1.99, 1.95), mat(c, 0.3, coat=0.7), 0.03, v=32)
        cyl(0.067, 0.04, (x, 1.99, 1.83), "#23262E", 0.01, v=32)
        cyl(0.021, 0.42, (x, 1.99, 1.60), steel, 0.004, v=20)
    for k, (x, z, r, c) in enumerate(((0.82, 1.72, 0.25, "#FF6A1A"), (1.36, 1.76, 0.22, "#12A096"), (1.86, 1.70, 0.24, "#2B2F3A"))):
        for i in range(3):
            ring(r - 0.012 * i, 0.03, (x + 0.01 * i, 2.03 - 0.035 * i, z - 0.012 * i), mat(c, 0.45), rot=(math.pi / 2 + 0.05 * (i - 1), 0.06 * i, 0))
        cyl(0.02, 0.2, (x, 1.98, z + r), steel, 0.004, rot=(math.pi / 2, 0, 0), v=16)
    # ---- the PC, made of the game's own parts, on its turntable
    put = shop_parts(("Case", "Front_Mesh", "Board", "Cpu", "Cooler_B", "Ram_C", "Gpu_L", "Psu", "Ssd", "Fan120", "Rotor120", "Button", "Plug24", "Plug8", "PlugData", "Mug", "Ram_B"))
    PC = Vector((-0.38, 0.80, 0.0))
    cyl(1.10, 0.06, (PC.x, PC.y, 0.03), "#23262E", 0.02, v=96)
    cyl(1.16, 0.05, (PC.x, PC.y, 0.085), mat("#F4EAD3", 0.35, coat=0.4), 0.02, v=96)
    pc = empty((PC.x, PC.y, 0.11))
    pc.rotation_euler.z = math.radians(101)
    pc.scale = (4.3,) * 3
    lights = []

    def rgb(ph, power=9.0):
        """A light of its own, so the colours can run round the PC."""
        m = bpy.data.materials.new("rgb")
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (0.05, 0.05, 0.06, 1)
        lights.append((b, ph, power))
        return m
    shell, dark = mat("#F7F4EC", 0.32, coat=0.5), mat("#2A2D36", 0.5, 0.1)
    put("Case", parent=pc, CaseSteel=shell, CaseInside=dark, CaseGlow=rgb(0.0, 22))
    put("Front_Mesh", parent=pc, Front=shell, CaseSteel=shell)
    put("Psu", "heartwood850", (0, -21.5, 1.8), parent=pc)
    put("Board", "foundation", (6.9, -8.3, 28.6), parent=pc)
    put("Cooler_B", "canopy", (6.14, -9.8, 36.6), parent=pc, Glow=rgb(0.15, 16))
    put("Ram_C", "lantern32", (6.45, -3.3, 36.1), parent=pc, Glow=rgb(0.35, 18))
    put("Ram_C", "lantern32", (6.45, -1.4, 36.1), parent=pc, Glow=rgb(0.42, 18))
    put("Gpu_L", "quasar9", (6.3, -21.0, 26.0), parent=pc, Glow=rgb(0.55, 18))
    put("Ssd", "firefly500", (7.4, 3.2, 12.0), parent=pc)
    put("Button", None, (-10.5, 20, 41.2), parent=pc, Glow=rgb(0.0))
    rotors = []
    for at, turn, ph in (((0, 16.0, 34.4), math.pi / 2, 0.62), ((0, 16.0, 13.4), math.pi / 2, 0.82), ((-3.6, -20.3, 37.0), math.pi / 2, 0.25), ((-1.46, -9.8, 36.6), 0, 0.15)):
        if turn:
            put("Fan120", None, at, turn, pc, Glow=rgb(ph, 18))
        rotors.append(put("Rotor120", "canopy", at, turn, pc, Blade=mat("#E9EDF5", 0.35)))
    put("Plug24", None, (5.65, 2.6, 34.1), parent=pc)
    put("Plug8", None, (5.65, -15.8, 43.0), parent=pc)
    for pts, r, c in (([(7.7, 6.6, 34.0), (3.6, 6.6, 34.0), (1.9, 4.6, 34.1), (4.9, 2.6, 34.1)], 0.0105, "#FF6A1A"), ([(7.7, -15.8, 45.3), (4.0, -15.8, 45.6), (2.4, -15.8, 44.2), (5.0, -15.8, 43.0)], 0.0085, "#FF6A1A"),
                      ([(7.7, 6.6, 20.2), (1.0, 6.4, 18.6), (-6.2, 3.0, 18.2), (-8.6, -3.8, 21.4), (-6.2, -7.0, 24.6)], 0.0085, "#12A096"), ([(6.3, 5.9, 24.1), (4.9, 8.0, 21.6), (4.0, 5.0, 17.6), (6.6, 2.4, 13.6)], 0.006, "#E2382F")):
        tube(r, mat(c, 0.55), 30, pc)([(x / 100, -y / 100, z / 100) for x, y, z in pts])
    for z, ph in ((0.344, 0.62), (0.134, 0.82)):                # the front fans shine through the mesh
        for rad, wide in ((0.056, 0.0055), (0.030, 0.0035)):
            ring(rad, wide, (0, -0.2345, z), rgb(ph + rad * 3, 10), pc, (math.pi / 2, 0, 0))
    for i in range(30):
        a = TAU * i / 30
        ball(0.036, (PC.x + 1.17 * math.cos(a), PC.y + 1.17 * math.sin(a), 0.075), rgb(-i / 30 * 2, 7))
    inside = bpy.data.lights.new("in", "POINT")
    inside.shadow_soft_size = 0.12
    o = bpy.data.objects.new("in", inside)
    bpy.context.scene.collection.objects.link(o)
    o.parent, o.location = pc, (-0.045, -0.06, 0.30)
    # ---- the monitor, with a face
    scr = empty((1.52, 0.98, 0.0))
    scr.rotation_euler.z = math.atan2(px.y, px.x) + math.pi / 2 - 0.10
    cyl(0.30, 0.04, (0, 0.05, 0.03), "#23262E", 0.015, scr)
    box((0.09, 0.06, 0.42), (0, 0.09, 0.24), "#23262E", 0.02, scr)
    box((1.26, 0.09, 0.82), (0, 0.02, 0.86), "#23262E", 0.05, scr)
    shown = bpy.data.materials.new("screen")
    shown.use_nodes = True
    glass = shown.node_tree.nodes["Principled BSDF"]
    glass.inputs["Roughness"].default_value = 0.2
    glass.inputs["Base Color"].default_value = (0.012, 0.015, 0.02, 1)
    box((1.14, 0.02, 0.70), (0, -0.03, 0.86), shown, 0.02, scr)
    glad, sad = empty((0, -0.05, 0.86), scr), empty((0, -0.05, 0.86), scr)

    def arc(cx, cz, r, a0, a1, w, m, parent):
        tube(w, m, 24, parent)([(cx + r * math.cos(math.radians(lerp(a0, a1, i / 8))), 0, cz + r * math.sin(math.radians(lerp(a0, a1, i / 8)))) for i in range(9)])
    ink = mat("#FFFDF0", emit=6)
    for s in (-1, 1):
        arc(s * 0.27, 0.05, 0.10, 20, 160, 0.030, ink, glad)
    arc(0, 0.02, 0.21, 205, 335, 0.032, ink, glad)
    dim = mat("#5E6F7C", emit=0.5)
    for s in (-1, 1):
        for a in (-1, 1):
            box((0.17, 0.02, 0.032), (s * 0.27, 0, 0.09), dim, 0.008, sad, (0, a * math.pi / 4, 0))
    arc(0, -0.27, 0.13, 35, 145, 0.018, dim, sad)
    # ---- the power strip, with the monitor's plug in it already
    st = empty((1.04, -1.22, 0.024))
    st.rotation_euler.z = math.atan2(rt.y, rt.x)
    box((2.0, 0.70, 0.30), (0, 0, 0.15), mat("#2B2F3A", 0.35, coat=0.6), 0.09, st)
    for x in (-0.58, 0.06):
        cyl(0.27, 0.03, (x, 0, 0.30), mat("#F4EAD3", 0.4), 0.012, st)
        for s in (-1, 1):
            box((0.075, 0.17, 0.01), (x + s * 0.15, 0, 0.317), "#1A1C22", 0.002, st)
    box((0.36, 0.30, 0.34), (0.06, 0, 0.48), mat("#3B4150", 0.4), 0.09, st)
    rock = rgb(0.0, 0)
    box((0.26, 0.36, 0.08), (0.68, 0, 0.32), rock, 0.03, st, (0, 0.14, 0))
    rock = rock.node_tree.nodes["Principled BSDF"]
    w = lambda x, y, z: Vector((1.04, -1.22, 0.024)) + rt * x + Vector((-rt.y, rt.x, 0)) * y + up * z
    tube(0.035, mat("#3B4150", 0.5), 50)([w(0.06, 0, 0.62), w(0.08, 0.10, 0.86), w(0.20, 0.46, 0.55), w(0.42, 0.78, 0.06), w(0.62, 1.15, 0.05), w(0.50, 1.62, 0.05), (1.52, 1.10, 0.06)])
    # ---- a tin for the money, a mug, a spare stick of memory, some screws
    tin = empty((1.93, -0.06, 0.024))
    tin.rotation_euler.z = math.atan2(rt.y, rt.x) - 0.15
    box((0.62, 0.42, 0.34), (0, 0, 0.17), mat("#E2382F", 0.3, 0.2, coat=0.8), 0.05, tin)
    box((0.66, 0.46, 0.07), (0, 0, 0.35), mat("#C22A23", 0.3, 0.2, coat=0.8), 0.03, tin)
    box((0.30, 0.05, 0.01), (0, 0, 0.387), "#1A1C22", 0, tin)
    words("$", 0.27, (0, -0.215, 0.16), "#FFD23F", 0.01, tin)
    mug = empty((1.88, -1.86, 0.024))
    o = put("Mug", parent=mug)
    o.scale, o.rotation_euler.z = (4.6,) * 3, 2.2
    stick = empty((-1.02, -0.62, 0.05))
    stick.rotation_euler.z = 0.5
    o = put("Ram_B", "ledger16", parent=stick)
    o.scale, o.rotation_euler.x = (4.3,) * 3, math.pi / 2
    bits = [mug, stick]
    for x, y in ((-1.42, -0.42), (-0.52, -0.42), (-0.30, -0.62), (0.32, -0.46), (0.02, -0.34)):
        s = empty((x, y, 0.024))
        cyl(0.045, 0.03, (0, 0, 0.03), steel, 0.012, s, v=24)
        cyl(0.018, 0.09, (0.05, 0, 0.018), steel, 0.004, s, (0, math.pi / 2, 0), 12)
        s.rotation_euler.z = rnd.uniform(0, TAU)
        bits.append(s)
    # ---- the star: an orange cable with a plug for a head
    orange, cream, gold = mat("#FF6212", 0.36, coat=0.5), mat("#FFF5E1", 0.26, coat=0.7), mat("#FFC23C", 0.2, 0.9)
    cable = tube(0.105, orange, 110)
    head = empty()
    head.rotation_mode = "QUATERNION"
    cyl(0.112, 0.30, (0.08, 0, 0), orange, 0.01, head, (0, math.pi / 2, 0), 40, r2=0.175)
    for i in range(3):
        ring(0.135 + 0.016 * i, 0.026, (-0.005 + 0.075 * i, 0, 0), orange, head, (0, math.pi / 2, 0))
    box((0.54, 0.68, 0.46), (0.47, 0, 0), cream, 0.17, head)
    box((0.05, 0.52, 0.33), (0.735, 0, 0), "#E6D8BC", 0.02, head)
    for s in (-1, 1):
        box((0.25, 0.065, 0.16), (0.86, 0.15 * s, 0), gold, 0.018, head)
    eyes = [(ball(0.175, (0.42, 0.178 * s, 0.225), mat("#FFFFFF", 0.08, coat=1.0), head), ball(0.088, (0, 0, -9), mat("#14161C", 0.06, coat=1.0)), Vector((0.42, 0.178 * s, 0.225))) for s in (-1, 1)]
    grin = empty((0.60, 0, 0.232), head)
    tube(0.018, "#3A2A22", 20, grin)([(0.075 * (1 - (i / 4 - 1) ** 2), 0.13 * (i / 4 - 1), 0) for i in range(9)])

    def aim(nose, face):
        x = Vector(nose).normalized()
        z = Vector(face)
        z = (z - x * z.dot(x)).normalized()
        return Matrix((x, z.cross(x), z)).transposed().to_quaternion()
    HOLE = w(-0.58, 0, 0.30 + 0.02 + 0.76)
    # each pose: the cable on its way there, the plug, where its nose and its face point
    IN = ([(-2.04, -0.28, 0.13), (-1.76, -1.20, 0.13), (-0.98, -1.76, 0.14), (-0.36, -1.76, 0.72), (0.10, -1.66, 1.52)], HOLE, aim(down, px))
    POP = ([(-2.04, -0.28, 0.13), (-1.80, -1.14, 0.17), (-1.10, -1.60, 0.45), (-0.55, -1.52, 1.35), (0.02, -1.36, 2.15)], HOLE + Vector((0.10, 0.10, 1.10)), aim((0.35, -0.75, -0.35), (0.35, -0.3, 0.9)))
    FLAT = ([(-1.74, -0.26, 0.13), (-1.58, -0.86, 0.13), (-1.98, -1.36, 0.13), (-1.92, -1.86, 0.13), (-1.56, -2.00, 0.17)], Vector((-0.94, -1.86, 0.26)), aim((0.96, -0.02, -0.06), (0.22, -0.25, 1)))
    LOOK = ([(-2.05, -0.36, 0.13), (-1.84, -1.22, 0.13), (-1.28, -1.62, 0.15), (-1.02, -1.42, 0.62), (-0.92, -1.20, 1.18)], Vector((-0.50, -1.50, 1.44)), aim(px * 0.95 + rt * 0.10 + down * 0.42, px * 0.55 + up))
    SPOT = ([(-2.05, -0.34, 0.13), (-1.82, -1.20, 0.13), (-1.20, -1.68, 0.18), (-0.90, -1.52, 0.80), (-0.66, -1.40, 1.44)], Vector((-0.16, -1.50, 1.70)), aim(rt * 0.80 + down * 0.62 + px * 0.25, px * 0.9 + up * 0.8))
    WIND = ([(-2.04, -0.30, 0.13), (-1.78, -1.18, 0.13), (-1.02, -1.70, 0.22), (-0.46, -1.66, 1.20), (0.0, -1.62, 2.20)], HOLE + up * 0.98 - rt * 0.06, aim(down - rt * 0.10, px))
    soft = lambda x: ease(x)
    fall = lambda x: x * x
    fast = lambda x: 1 - (1 - x) ** 3
    over = lambda x: 1 + 2.4 * (x - 1) ** 3 + 1.4 * (x - 1) ** 2
    STEPS = [(0.0, (IN[0], HOLE + up * 0.09, IN[2]), soft), (0.030, POP, fast), (0.125, FLAT, fall), (0.285, FLAT, soft), (0.360, LOOK, over), (0.440, LOOK, soft), (0.482, SPOT, soft), (0.500, SPOT, soft), (0.546, WIND, fast), (0.576, IN, fall), (1.0, IN, soft)]
    PLUG = 0.576

    def pose(u):
        for (a, p, _), (b, q, how) in zip(STEPS, STEPS[1:]):
            if u <= b:
                k = how((u - a) / (b - a))
                return [Vector(x).lerp(Vector(y), k) for x, y in zip(p[0], q[0])], p[1].lerp(q[1], k), p[2].slerp(q[2], min(1, max(0, k)))

    def power(u):
        """1 when the PC is on. It flickers as it comes on, and shivers just before the plug falls out."""
        if u < 0.010:
            return 1 - u / 0.010
        if u < PLUG + 0.004:
            return 0.0
        f = int((u - PLUG - 0.004) * FRAMES)
        return 0.12 if f in (2, 3, 6) else 1 - 0.45 * max(0, u - 0.93) / 0.07 * (0.5 + 0.5 * math.sin(u * 700))
    speed = [math.exp(-(f / FRAMES) / 0.075) if f / FRAMES < PLUG else 1 - math.exp(-(f / FRAMES - PLUG) / 0.05) for f in range(FRAMES)]
    total, spun, a = sum(speed), [], 0.0
    for v in speed:                                            # whole turns, so the fans end where they began
        spun.append(TAU * 4 * a / total)
        a += v
    GULPS = [PLUG + 0.015 + 0.075 * k for k in range(4)]       # power goes down the cable in lumps, like a snake that has eaten
    TRIP = 0.17
    coins = []
    for _ in GULPS:
        c = empty((0, 0, -9))
        cyl(0.125, 0.035, (0, 0, 0), mat("#FFC52B", 0.18, 0.7, coat=0.8), 0.012, c, (math.pi / 2, 0, 0), 48)
        for s in (-1, 1):
            ring(0.095, 0.010, (0, 0.018 * s, 0), mat("#E89A12", 0.25, 0.7), c, (math.pi / 2, 0, 0))
        coins.append(c)
    zap = [(rnd.uniform(0, TAU), rnd.uniform(0.5, 1.15), rnd.uniform(0.5, 1.3), rnd.uniform(0.55, 1.0)) for _ in range(26)]
    sparks = [box((0.10, 0.017, 0.017), (0, 0, -9), mat("#FFD85A", emit=20), 0) for _ in zap]
    wave = flat_ring(0.40, 0.44, 0, mat("#FFC21F", emit=1.5))
    thin = fades(wave, 0.40)
    sky = [(l, l.energy) for l in bpy.data.lights if l.type == "AREA"]
    import colorsys

    def go(t):
        u = (t + 0.525) % 1                                    # frame 66, the still picture, is when all is well
        on, since = power(u), u - PLUG
        ctrl, at, turn = pose(u)
        hit = math.exp(-since / 0.030) if since >= 0 else 0.0  # the thump as it goes in
        if 0.125 <= u < 0.225:                                 # two little bounces when it lands
            x = (u - 0.125) / 0.05
            hop = (0.24 if x < 1 else 0.07) * 4 * (x % 1) * (1 - x % 1)
            at = at + up * hop
            ctrl = ctrl[:3] + [ctrl[3] + up * hop * 0.35, ctrl[4] + up * hop * 0.8]
            turn = turn @ Quaternion((0, 1, 0), 0.5 * hop)
        if 0.330 < u < 0.52:                                   # looks about
            k = math.sin((u - 0.330) / 0.19 * math.pi)
            turn = Quaternion(up, 0.16 * k * math.sin((u - 0.330) * 75)) @ turn
        if since > 0.02 and u < 0.93:                          # a happy wobble
            k = min(1, (since - 0.02) / 0.05) * min(1, (0.93 - u) / 0.05)
            ctrl[4] = ctrl[4] + (rt * math.sin(since * 60) + up * 0.6 * math.sin(since * 120)) * 0.055 * k
            ctrl[3] = ctrl[3] + rt * 0.04 * k * math.sin(since * 60 + 1)
        if u > 0.90:                                           # it's working itself loose
            k = (u - 0.90) / 0.10
            at = at + up * 0.09 * k * k + rt * 0.022 * k * math.sin(u * 640)
            turn = Quaternion(px, 0.07 * k * math.sin(u * 640)) @ turn
        nose = turn @ Vector((1, 0, 0))
        lumps = [(1 - (u - g) / TRIP, math.sin(math.pi * (u - g) / TRIP) ** 0.5) for g in GULPS if 0 < u - g < TRIP]
        cable([(-1.16, 0.60, 0.26), (-1.76, 0.42, 0.14)] + ctrl + [at - nose * 0.34, at],
              lambda s: 1 + sum(0.85 * a * math.exp(-((s - c) / 0.030) ** 2) for c, a in lumps))
        head.location, head.rotation_quaternion = at, turn
        k = 1 + 0.10 * hit * math.cos(since * 110) if since >= 0 else 1
        head.scale = (1 / k, k, k)
        shock = max(0.0, 1 - u / 0.16)                         # big eyes when it pops out
        cam = bpy.context.scene.camera
        for i, (eye, dot, spot) in enumerate(eyes):
            c = at + turn @ spot
            if u < 0.13 or u > 0.90:
                to = HOLE - up * 0.7 if u > 0.90 else cam.location
            elif u < 0.30:
                a = TAU * (u - 0.13) / 0.17 * 3 * (1 if i else -1)  # dizzy
                to = c + (turn @ Vector((0.45 * math.cos(a), 0.45 * math.sin(a), 0.75)))
            elif 0.455 < u < PLUG + 0.02:
                to = HOLE - up * 0.7
            else:
                to = cam.location
            d = (to - c).normalized()
            face = turn @ Vector((0, 0, 1))                    # never look right through its own head
            if d.dot(face) < 0.80:
                side = (d - face * d.dot(face)).normalized()
                d = face * 0.80 + side * 0.60
            big, small = 1 + 0.28 * shock, 1 - 0.35 * shock
            dot.location = c + d * (0.175 * big - 0.088 * small + 0.018)
            dot.scale, eye.scale = (small,) * 3, (big,) * 3
        grin.scale.x = lerp(-0.7, 1, ease(min(1, max(0, (u - 0.40) / 0.08)))) if u > 0.03 else lerp(0.1, -0.7, u / 0.03)
        if u > 0.93:
            grin.scale.x = lerp(1, 0.1, (u - 0.93) / 0.07)
        # what the power does
        for b, ph, much in lights:
            b.inputs["Emission Color"].default_value = (*(lin(v) for v in colorsys.hsv_to_rgb((2 * t + ph) % 1, 0.82, 1)), 1)
            b.inputs["Emission Strength"].default_value = much * on
        rock.inputs["Base Color"].default_value = (0.55, 0.03, 0.02, 1)
        rock.inputs["Emission Color"].default_value = (1, 0.10, 0.03, 1)
        rock.inputs["Emission Strength"].default_value = 5 * on
        inside.color = [lin(v) for v in colorsys.hsv_to_rgb((2 * t + 0.4) % 1, 0.55, 1)]
        inside.energy = 85 * on
        for o in rotors:
            o.rotation_euler.x = spun[round(u * FRAMES) % FRAMES]
        glass.inputs["Emission Color"].default_value = (*(lerp(a, b, on) for a, b in zip((0.010, 0.018, 0.024), (0.006, 0.36, 0.31))), 1)
        glass.inputs["Emission Strength"].default_value = 1
        for e, k in ((glad, on > 0.5), (sad, on <= 0.5)):
            e.scale = (1, 1, 1) if k else (0.001,) * 3
        glad.location.z = 0.86 + 0.018 * math.sin(TAU * 6 * t)
        bright = 1 - 0.26 * (1 - ease(min(1, max(0, since / 0.03)))) if u > 0.02 else 1 - 0.26 * ease(u / 0.02)
        for l, e in sky:
            l.energy = e * bright
        # the PC jumps as it wakes, and again for every lump of power that reaches it
        beat = 0.0
        for g, c in zip(GULPS, coins):
            a = (u - g - TRIP) % 1
            beat += math.exp(-a / 0.018) * math.sin(min(1, a / 0.018) * math.pi / 2)
            a /= 0.20
            if a >= 1:
                c.location = (0, 0, -9)
                continue
            c.location = Vector((-0.20, 0.72, 1.98)).lerp(tin.location + up * 0.30, a) + up * 4 * 0.95 * a * (1 - a)
            c.rotation_euler = (0, 0, math.atan2(px.y, px.x) + math.pi / 2 + TAU * 1.5 * a)
            c.scale = (min(1, a / 0.12),) * 3
        s = 0.030 * beat + 0.045 * hit * math.sin(since * 100)
        pc.scale = (4.3 * (1 - 0.4 * s), 4.3 * (1 - 0.4 * s), 4.3 * (1 + s))
        got = sum(math.exp(-((u - g - TRIP - 0.20) % 1) / 0.02) for g in GULPS)
        tin.scale = (1 + 0.05 * got, 1 + 0.05 * got, 1 - 0.09 * got)
        for i, e in enumerate(bits):                           # small things hop when it goes in
            a = (since - 0.004 * (i % 3)) / 0.075
            e.location.z = (0.05 if e is stick else 0.024) + (0.42 * (0.7 + 0.1 * (i % 4)) * a * (1 - a) if 0 < a < 1 else 0)
        for o, (a0, vr, vz, life) in zip(sparks, zap):
            a = since / (0.085 * life)
            if not 0 <= a < 1:
                o.location = (0, 0, -9)
                continue
            o.location = HOLE - up * 0.70 + Vector((math.cos(a0), math.sin(a0), 0)) * (0.30 + vr * a) + up * (vz * 2.4 * a * (1 - a))
            o.rotation_euler = (0, -math.atan2(vz * 2.4 * (1 - 2 * a), vr), a0)
            o.scale = (1.2 * (1 - 0.6 * a), 1 - a, 1 - a)
        a = since / 0.085
        wave.location = HOLE - up * 0.73 if 0 <= a < 1 else (0, 0, -9)
        wave.scale = (1 + 2.0 * fast(min(1, max(0, a))),) * 3
        thin(0.40 + 0.60 * min(1, max(0, a)))
        cam.location.z += 0.05 * hit * math.sin(since * 190)
        cam.rotation_euler.x += 0.0030 * hit * math.sin(since * 190)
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
    "kart-circuit": circuit, "money-game": money, "mimi-51": mimi51,
    "mimi-100": mimi100, "mimi-200": mimi200, "open-road-city": openroad, "hypercar": hypercar,
    "blockcraft": blockcraft, "phone-drop-lab": phonedrop, "phone-tycoon": phonetycoon,
    "low-orbit": loworbit, "sports-arena": sports, "apex-rush": apex, "crossfire-arena": crossfire,
    "cleared-to-land": airfield, "loose-cable": loosecable,
    "hub-icon": hubicon,
}


# ---------------------------------------------------------------- stage
def stage(name):
    global ANIM
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _mats.clear()
    ANIM.clear()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    cy = sc.cycles
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "HIP", "ONEAPI", "NONE"):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
        except TypeError:
            continue
        if kind == "NONE" or any(d.type == kind for d in prefs.devices):
            break
    for d in prefs.devices:
        d.use = d.type == kind
    cy.device = "CPU" if kind == "NONE" else "GPU"
    cy.samples, cy.adaptive_threshold = int(arg("--samples", 96)), 0.015
    cy.use_denoising, cy.denoiser = True, "OPTIX" if kind == "OPTIX" else "OPENIMAGEDENOISE"
    cy.max_bounces, cy.sample_clamp_indirect = 6, 3.0
    cy.caustics_reflective = cy.caustics_refractive = False
    sc.render.resolution_x, sc.render.resolution_y = W, H
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.compression = 5
    sc.render.use_persistent_data = True
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    bg = w.node_tree.nodes.get("Background") or w.node_tree.nodes.new("ShaderNodeBackground")
    dark = name in ("apex-rush", "low-orbit")
    bg.inputs[0].default_value = (0.62, 0.72, 1.0, 1) if not dark else (0.35, 0.3, 0.7, 1)
    bg.inputs[1].default_value = 0.55 if not dark else 0.4
    sc.world = w
    for loc, e, size, col in (((-4.5, -5.5, 8.5), 1000 if not dark else 420, 1.7, (1, 0.94, 0.84)), ((7, -3, 4), 160, 5, (0.8, 0.88, 1)), ((2, 7, 6), 300, 4, (1, 0.9, 0.95))):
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
    sc.camera = co

    def look(t):  # the whole world turns a little from side to side
        a = math.atan2(-9.6, 6.6) + (0.13 * math.sin(TAU * t) if name != "hub-icon" else 0)
        co.location = (math.cos(a) * 11.65, math.sin(a) * 11.65, 7.0 + (0.25 * math.sin(TAU * t + 1.2) if name != "hub-icon" else 0))
        co.rotation_euler = (Vector((0, 0, 0.62)) - co.location).to_track_quat("-Z", "Y").to_euler()
    ANIM.append(look)


def run():
    sc = None
    for name, build in WORLDS.items():
        if (ONLY and name not in ONLY) or (not ONLY and name == "hub-icon"):
            continue
        stage(name)
        sc = bpy.context.scene
        build()
        d = os.path.join(OUT, name)
        if not STILL:
            os.makedirs(d, exist_ok=True)
        frames = [int(arg("--frame", 66))] if STILL else range(int(arg("--from", 0)), int(arg("--to", FRAMES)))
        if arg("--pick"):
            frames = [f for a in arg("--pick").split(",") for f in range(int(a.split("-")[0]), int(a.split("-")[-1]) + 1)]
        for f in frames:
            sc.render.filepath = os.path.join(d, "%04d.png" % f) if not STILL else os.path.join(OUT, name + ".png")
            if not STILL and os.path.exists(sc.render.filepath):
                continue  # carry on after a stop
            for fn in ANIM:
                fn(f / FRAMES)
            bpy.ops.render.render(write_still=True)
        print("WORLD", name, "ok", flush=True)


run()
