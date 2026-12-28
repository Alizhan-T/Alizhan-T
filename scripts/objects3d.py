#!/usr/bin/env python3
"""Path-trace the seven tech stack objects with Blender (pip install bpy fonttools shapely scikit-image).

    python3 scripts/objects3d.py OUT_DIR --yaw -30 0 30 [--only 0 3] [--size 512] [--spp 64]
"""
import argparse, math, os, re
from pathlib import Path
from PIL import Image
import bpy
import numpy as np
import shapely
from shapely.geometry import Polygon
from scipy.ndimage import map_coordinates
from skimage.measure import marching_cubes
from mathutils import Vector
from fontTools.svgLib.path import parse_path
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.basePen import decomposeQuadraticSegment

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "assets/stack-v6-light.svg").read_text()
CH = re.split(r'<g class="st_card st_c\d"', SRC)[1:]
PATHS = [re.findall(r'<path fill="[^"]*" d="([^"]+)"', c) for c in CH]
POLY = re.findall(r'<polygon fill="([^"]+)" points="([^"]+)"', SRC)


def lin(h):
    f = lambda c: c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
    return tuple(f(int(h[i:i + 2], 16) / 255) for i in (1, 3, 5)) + (1,)


def mat(name, color, rough=.2, metal=0, coat=1, sss=0, trans=0, ior=1.5, glow=None, power=0, wear=0, wear_scale=5):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    def s(k, v):
        if k in b.inputs:
            b.inputs[k].default_value = v
    s("Base Color", lin(color)); s("Roughness", rough); s("Metallic", metal); s("IOR", ior)
    s("Coat Weight", coat); s("Coat Roughness", .04); s("Transmission Weight", trans)
    s("Subsurface Weight", sss); s("Subsurface Radius", (.12, .08, .06))
    if glow:
        s("Emission Color", lin(glow)); s("Emission Strength", power)
    if wear:            # fine scratches and handling marks: uneven gloss plus a whisper of relief
        nt = m.node_tree
        N, L = nt.nodes.new, nt.links.new
        tc, big, fine, mp, add, rng, bump = (N(k) for k in ("ShaderNodeTexCoord", "ShaderNodeTexNoise", "ShaderNodeTexNoise", "ShaderNodeMapping", "ShaderNodeMath", "ShaderNodeMapRange", "ShaderNodeBump"))
        big.inputs["Scale"].default_value, big.inputs["Detail"].default_value = wear_scale, 9
        mp.inputs["Scale"].default_value = (3, 3, 70)
        mp.inputs["Rotation"].default_value = (.3, .5, .2)
        fine.inputs["Scale"].default_value, fine.inputs["Detail"].default_value = 3, 6
        L(tc.outputs["Object"], big.inputs["Vector"]); L(tc.outputs["Object"], mp.inputs["Vector"]); L(mp.outputs[0], fine.inputs["Vector"])
        L(big.outputs[0], add.inputs[0]); L(fine.outputs[0], add.inputs[1])
        rng.inputs["From Min"].default_value, rng.inputs["From Max"].default_value = .75, 1.3
        rng.inputs["To Min"].default_value, rng.inputs["To Max"].default_value = max(.04, rough - wear), rough + wear * 1.6
        L(add.outputs[0], rng.inputs[0]); L(rng.outputs[0], b.inputs["Roughness"])
        bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = .10, .01
        L(add.outputs[0], bump.inputs["Height"]); L(bump.outputs[0], b.inputs["Normal"])
    return m


def subpaths(d):
    pen = RecordingPen()
    parse_path(d, pen)
    out, cur = [], None
    for op, a in pen.value:
        if op == "moveTo":
            cur = [("M", a[0])]; out.append(cur)
        elif op == "lineTo":
            cur.append(("L", a[0]))
        elif op == "curveTo":
            cur.append(("C", *a))
        elif op == "qCurveTo":
            for c, p in decomposeQuadraticSegment(a):
                q = cur[-1][-1]
                cur.append(("C", tuple(q[k] + 2 / 3 * (c[k] - q[k]) for k in (0, 1)), tuple(p[k] + 2 / 3 * (c[k] - p[k]) for k in (0, 1)), p))
    return [s for s in out if len(s) > 2]


def points(subs):
    return [p for s in subs for seg in s for p in seg[1:]]


def outline(subs, f):
    """Flatten sub-paths into one even-odd shapely area."""
    area = Polygon()
    for s in subs:
        pts = [f(s[0][1])]
        for seg in s[1:]:
            if seg[0] == "L":
                pts.append(f(seg[1]))
            else:
                a, b, c, d = pts[-1], *map(f, seg[1:])
                for k in range(1, 25):
                    t = k / 24; u = 1 - t
                    pts.append(tuple(u**3 * a[m] + 3 * u * u * t * b[m] + 3 * u * t * t * c[m] + t**3 * d[m] for m in (0, 1)))
        area = area.symmetric_difference(Polygon(pts).buffer(0))
    return area


def extrude(name, subs, material, scale, origin, depth, bevel, y=0.0, parent=None, soft=.02, step=.011, puff=0.0):
    """SVG sub-paths -> solid with truly round edges, from the exact distance field.

    Works for any outline (holes, spikes, thin joints); normals come from the field
    itself, so highlights stay perfectly clean.
    """
    A = outline(subs, lambda p: ((p[0] - origin[0]) * scale, -(p[1] - origin[1]) * scale))
    if soft:
        A = A.buffer(-soft * .5).buffer(soft * 1.5).buffer(-soft) if A.buffer(-soft * .5).area > .6 * A.area else A
    x0, z0, x1, z1 = A.bounds
    pad = 3 * step
    xs, zs = np.arange(x0 - pad, x1 + pad, step), np.arange(z0 - pad, z1 + pad, step)
    # shifted off the grid so no cell corner lands exactly on a flat face
    ys = np.arange(-depth / 2 - puff - pad - .37 * step, depth / 2 + puff + pad, step)
    X, Z = np.meshgrid(xs, zs, indexing="ij")
    P = shapely.points(X.ravel(), Z.ravel())
    shapely.prepare(A)
    d = shapely.distance(A.boundary, P)
    d = np.where(shapely.contains(A, P), -d, d).reshape(X.shape).astype(np.float32)
    a = d[:, None, :] + bevel
    R2 = max(x1 - x0, z1 - z0) ** 2 / 4
    mx, mz = (x0 + x1) / 2, (z0 + z1) / 2
    dome = (puff * (1 - ((X - mx) ** 2 + (Z - mz) ** 2) / R2)).astype(np.float32)
    b = np.abs(ys).astype(np.float32)[None, :, None] - depth / 2 + bevel - dome[:, None, :]
    vol = np.minimum(np.maximum(a, b), 0) + np.hypot(np.maximum(a, 0), np.maximum(b, 0)) - bevel
    v, f, _, _ = marching_cubes(vol, 0)
    # analytic normals, sampled from the smooth 2D field instead of the voxels
    at = lambda g: map_coordinates(g, [v[:, 0], v[:, 2]], order=1)
    gx, gz = np.gradient(d, step)
    v3 = np.stack([xs[0] + v[:, 0] * step, ys[0] + v[:, 1] * step, zs[0] + v[:, 2] * step], 1)
    wa, y3 = np.maximum(at(d) + bevel, 0), v3[:, 1]
    wb = np.maximum(np.abs(y3) - depth / 2 + bevel - at(dome), 0)
    nrm = np.stack([wa * at(gx) + wb * 2 * puff * (v3[:, 0] - mx) / R2, wb * np.sign(y3),
                    wa * at(gz) + wb * 2 * puff * (v3[:, 2] - mz) / R2], 1)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    v = v3 + np.array([0, y, 0])
    me = bpy.data.meshes.new(name)
    me.from_pydata(v.tolist(), [], f.tolist())
    me.polygons.foreach_set("use_smooth", np.ones(len(f), bool))
    c = v[f]
    if signed_volume(c) < 0:
        me.flip_normals()
    me.normals_split_custom_set_from_vertices(nrm.tolist())
    me.materials.append(material)
    ob = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(ob)
    ob.parent = parent
    return ob


def signed_volume(c):
    return np.einsum("ij,ij->i", c[:, 0], np.cross(c[:, 1], c[:, 2])).sum()


def shape(fn, n=128):
    p = [fn(2 * math.pi * k / n) for k in range(n)]
    return [[("M", p[0])] + [("L", q) for q in p[1:]]]


def squircle(r, e=5):
    g = lambda v: math.copysign(abs(v) ** (2 / e), v)
    return shape(lambda t: (r * g(math.cos(t)), r * g(math.sin(t))), 240)


def hexagon(r, round_=.16):
    c = [(r * math.sin(k * math.pi / 3), -r * math.cos(k * math.pi / 3)) for k in range(6)]
    l = lambda a, b, f: (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f)
    s = []
    for k in range(6):
        a, b, d = c[k - 1], c[k], c[(k + 1) % 6]
        p, q = l(b, a, round_), l(b, d, round_)
        s += [("L" if s else "M", p), ("C", l(p, b, .6), l(q, b, .6), q)]
    return [s]


def bounds(subs):
    P = points(subs); X = [p[0] for p in P]; Y = [p[1] for p in P]
    return min(X), min(Y), max(X), max(Y)


def fit(subs, w=None, h=None):
    a, b, c, d = bounds(subs)
    s = min([v for v in ((w / (c - a)) if w else None, (h / (d - b)) if h else None) if v])
    return s, ((a + c) / 2, (b + d) / 2)


def build(i, root, theme=None):
    if theme:
        return build_space(i, root, theme)
    white = mat("white", "#FFFFFF", .16, sss=.05)
    if i == 0:      # Swift: thick app-icon block
        extrude("b", squircle(1), mat("o", "#FF4A17", .2, sss=.08), 1, (0, 0), .62, .13, parent=root, puff=.07)
        s = subpaths(PATHS[0][0]); k, o = fit(s, w=1.34)
        extrude("l", s, white, k, o, .26, .035, -.40, root)
    elif i == 1:    # TypeScript: soft cube
        extrude("b", squircle(.93, 7), mat("b", "#1F6FD0", .2, sss=.06), 1, (0, 0), 1.25, .16, parent=root, puff=.07)
        s = subpaths(PATHS[1][-1]); k, o = fit(s, w=1.06)
        o = (o[0] - .13 / k, o[1] - .30 / k)
        extrude("l", s, white, k, o, .24, .03, -.70, root)
    elif i == 2:    # Python: two interlocked snakes
        a, b = subpaths(PATHS[2][0]), subpaths(PATHS[2][1])
        k, o = fit(a + b, h=2.12)
        extrude("a", a, mat("pb", "#2F74B5", .18, sss=.05), k, o, .62, .14, parent=root, puff=.06)
        extrude("b", b, mat("py", "#FFC21A", .18, sss=.08), k, o, .62, .14, parent=root, puff=.06)
    elif i == 3:    # Node.js: hexagonal prism
        extrude("b", hexagon(1.12), mat("g", "#2E8B3D", .16, sss=.05), 1, (0, 0), .66, .12, parent=root, puff=.05)
        s = subpaths(PATHS[3][0]); k, o = fit(s, h=1.74)
        extrude("l", s, white, k, o, .2, .02, -.40, root)
    elif i == 4:    # Flutter: folded ribbons
        s = subpaths(PATHS[4][0]); k, o = fit(s, h=2.1)
        extrude("a", s[:1], mat("f1", "#38B6FF", .14, sss=.05), k, o, .56, .09, parent=root)
        extrude("b", s[1:], mat("f2", "#0A66C2", .14, sss=.05), k, o, .56, .09, parent=root)
    elif i == 5:    # Docker: whale carrying containers
        s = subpaths(PATHS[5][0]); k, o = fit(s, w=2.5)
        area = lambda q: (lambda b: (b[2] - b[0]) * (b[3] - b[1]))(bounds([q]))
        s.sort(key=area, reverse=True)
        extrude("w", s[:1], mat("w", "#1486EA", .18, sss=.06), k, o, .8, .16, parent=root, puff=.06)
        eye = shape(lambda t: (-.80 + .055 * math.cos(t), .20 + .055 * math.sin(t)))
        extrude("eye", eye, white, 1, (0, 0), .12, .04, -.43, root)
        pal = ["#FFFFFF", "#7CC8FF", "#FFB020", "#FFFFFF", "#FF6A4D", "#7CC8FF", "#FFFFFF", "#FFB020", "#7CC8FF"]
        for n, q in enumerate(s[1:]):
            extrude(f"c{n}", [q], mat(f"c{n}", pal[n % len(pal)], .25), k * 1, o, .56, .03, parent=root)
    else:           # Bybit: heavy coin
        gold = mat("gold", "#FFB52E", .24, metal=1, coat=.2)
        ring = shape(lambda t: (1.06 * math.cos(t), 1.06 * math.sin(t)), 240)
        inner = shape(lambda t: (.93 * math.cos(t), -.93 * math.sin(t)), 240)
        extrude("rim", ring + inner, gold, 1, (0, 0), .42, .05, parent=root)
        for n in range(96):         # reeded edge
            a = 2 * math.pi * n / 96
            bpy.ops.mesh.primitive_cube_add(size=1, location=(1.052 * math.cos(a), 0, 1.052 * math.sin(a)), rotation=(0, -a, 0))
            c = bpy.context.object; c.scale = (.03, .33, .03); c.parent = root; c.data.materials.append(gold)
        extrude("face", shape(lambda t: (.95 * math.cos(t), .95 * math.sin(t)), 200), mat("k", "#0B0D13", .22, coat=1), 1, (0, 0), .30, .01, parent=root)
        line = shape(lambda t: (.83 * math.cos(t), .83 * math.sin(t)), 200) + shape(lambda t: (.805 * math.cos(t), -.805 * math.sin(t)), 200)
        extrude("line", line, gold, 1, (0, 0), .05, .008, -.16, root)
        P = lambda q: [[("M" if j == 0 else "L", tuple(map(float, xy.split(",")))) for j, xy in enumerate(q.split())]]
        parts = [(subpaths(d), white) for d in PATHS[6]] + [(P(q), gold if f == "#F7A600" else white) for f, q in POLY]
        k, o = fit([x for p, _ in parts for x in p], w=1.36)
        for n, (p, m) in enumerate(parts):
            extrude(f"t{n}", p, m, k, o, .14, .014, -.18, root)


def build_space(i, root, theme):
    """Strict set: every object in the same satin metal, deep brand colour, white emblem."""
    body = lambda n, c: mat(n, c, .34, metal=.62, coat=.18, wear=.03)
    white = mat("emblem", "#F4F7FF", .30, metal=.10, coat=.3)
    if i == 0:
        extrude("b", squircle(1), body("o", "#F0441C"), 1, (0, 0), .62, .10, parent=root, puff=.05)
        s = subpaths(PATHS[0][0]); k, o = fit(s, w=1.34); extrude("l", s, white, k, o, .24, .03, -.37, root)
    elif i == 1:
        extrude("b", squircle(.95, 7), body("b", "#1C62DE"), 1, (0, 0), .90, .12, parent=root, puff=.05)
        s = subpaths(PATHS[1][-1]); k, o = fit(s, w=1.08); o = (o[0] - .13 / k, o[1] - .30 / k)
        extrude("l", s, white, k, o, .24, .03, -.51, root)
    elif i == 2:
        a, b = subpaths(PATHS[2][0]), subpaths(PATHS[2][1]); k, o = fit(a + b, h=2.08)
        extrude("a", a, body("pb", "#2C6BB8"), k, o, .58, .11, parent=root, puff=.04)
        extrude("b", b, body("py", "#FFC02A"), k, o, .58, .11, parent=root, puff=.04)
    elif i == 3:
        extrude("b", hexagon(1.12), body("g", "#1F8A3E"), 1, (0, 0), .62, .10, parent=root, puff=.04)
        s = subpaths(PATHS[3][0]); k, o = fit(s, h=1.72); extrude("l", s, white, k, o, .18, .02, -.36, root)
    elif i == 4:
        s = subpaths(PATHS[4][0]); k, o = fit(s, h=2.06)
        extrude("a", s[:1], body("f1", "#4DBBFF"), k, o, .54, .07, parent=root)
        extrude("b", s[1:], body("f2", "#0F5FD0"), k, o, .54, .07, parent=root)
    elif i == 5:
        s = subpaths(PATHS[5][0]); k, o = fit(s, w=2.46)
        area = lambda q: (lambda b: (b[2] - b[0]) * (b[3] - b[1]))(bounds([q])); s.sort(key=area, reverse=True)
        extrude("w", s[:1], body("w", "#1B86EE"), k, o, .74, .13, parent=root, puff=.05)
        for n, q in enumerate(s[1:]):
            extrude(f"c{n}", [q], white, k, o, .52, .03, parent=root)
    else:
        build(6, root)
        steel, face = mat("rim2", "#F2A21C", .27, metal=1, coat=0, wear=.05), body("face2", "#12151F")
        for ob in root.children:
            for n, m in enumerate(ob.data.materials):
                nm = m.name.split(".")[0]
                ob.data.materials[n] = steel if nm == "gold" else face if nm == "k" else white if nm == "white" else m


def strict_light(sc):
    """Neutral key for honest colour, cobalt from the sky at the edges and from the floor."""
    for o in [o for o in bpy.data.objects if o.type == "LIGHT"]:
        bpy.data.objects.remove(o)
    nt = sc.world.node_tree
    r = next(n for n in nt.nodes if n.type == "VALTORGB"); e = r.color_ramp.elements
    e[0].position, e[0].color = .22, lin("#0A2AA8"); e[1].position, e[1].color = .70, lin("#D8E3FF")
    next(n for n in nt.nodes if n.type == "BACKGROUND").inputs[1].default_value = .55
    def area(loc, size, power, col="#FFFFFF", sy=None):
        l = bpy.data.lights.new("a", "AREA"); l.energy, l.size, l.color = power, size, lin(col)[:3]
        if sy: l.shape, l.size_y = "RECTANGLE", sy
        o = bpy.data.objects.new("a", l); sc.collection.objects.link(o); o.location = loc
        o.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    area((-3.4, -5.0, 4.6), 2.2, 400)
    area((5.4, -6.0, .6), 3.4, 230, "#EEF3FF", 5)
    area((-4.6, 2.0, 1.6), 1.0, 330, "#4F7BFF", 4.4)
    area((4.6, 1.8, 1.8), 1.0, 330, "#4F7BFF", 4.4)
    area((0, 2.2, 5), 3.4, 190)


def studio(size, spp):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    cy = sc.cycles
    cy.device, cy.samples, cy.use_denoising = "CPU", spp, True
    cy.denoiser = "OPENIMAGEDENOISE"
    cy.use_adaptive_sampling, cy.adaptive_threshold = True, .02
    cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces, cy.transmission_bounces = 6, 3, 4, 4
    cy.caustics_reflective = cy.caustics_refractive = False
    sc.render.use_persistent_data = True
    sc.render.threads_mode, sc.render.threads = "FIXED", os.cpu_count()
    sc.render.film_transparent = True
    sc.render.resolution_x = sc.render.resolution_y = size
    sc.render.image_settings.file_format, sc.render.image_settings.color_mode = "PNG", "RGBA"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.look = "None"
    w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
    nt = w.node_tree; bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    # vertical studio gradient: bright ceiling, darker floor
    tc, sep, ramp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeSeparateXYZ"), nt.nodes.new("ShaderNodeValToRGB")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0]); nt.links.new(sep.outputs["Z"], ramp.inputs[0]); nt.links.new(ramp.outputs[0], bg.inputs[0])
    e = ramp.color_ramp.elements
    e[0].position, e[0].color = 0, (.22, .21, .20, 1); e[1].position, e[1].color = .75, (.62, .66, .72, 1)
    bg.inputs[1].default_value = .8
    def area(loc, size, power, col=(1, 1, 1), sy=None):
        l = bpy.data.lights.new("a", "AREA"); l.energy, l.size, l.color = power, size, col
        if sy: l.shape, l.size_y = "RECTANGLE", sy
        o = bpy.data.objects.new("a", l); sc.collection.objects.link(o); o.location = loc
        o.rotation_euler = (-Vector(loc)).to_track_quat("-Z", "Y").to_euler()
    area((-3.6, -4.2, 4.2), 2.6, 330, (1, .97, .93))              # key softbox
    area((4.6, -2.2, 1.6), .9, 150, (.86, .93, 1), 4.2)           # strip, right
    area((0, 1.6, 5), 4.5, 210)                                   # top
    area((-4.2, 3.2, 1.4), 1.2, 210, (1, .95, .9), 4)             # rim, left
    area((4.0, 3.6, 2.2), 1.2, 210, (.8, .9, 1), 4)               # rim, right
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam")); sc.collection.objects.link(cam); sc.camera = cam
    el, dist = math.radians(9), 11
    cam.location = (0, -dist * math.cos(el), dist * math.sin(el))
    cam.rotation_euler = (-cam.location).to_track_quat("-Z", "Y").to_euler()
    cam.data.sensor_width, cam.data.lens = 36, 36 * dist / 3.1     # 3.1 units across the frame
    root = bpy.data.objects.new("root", None); sc.collection.objects.link(root)
    return sc, root


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out"); ap.add_argument("--yaw", nargs="+", type=float, default=[0])
    ap.add_argument("--only", nargs="+", type=int, default=list(range(7)))
    ap.add_argument("--size", type=int, default=512); ap.add_argument("--spp", type=int, default=64)
    ap.add_argument("--theme", choices=("strict",))
    a = ap.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    for i in a.only:
        sc, root = studio(a.size, a.spp)
        if a.theme:
            strict_light(sc)
        build(i, root, a.theme)
        for n, y in enumerate(a.yaw):
            f = Path(a.out).resolve() / f"{i}_{n:02d}.png"
            if f.exists():
                continue
            root.rotation_euler = (0, 0, math.radians(y))
            sc.render.filepath = str(f)
            bpy.ops.render.render(write_still=True)
