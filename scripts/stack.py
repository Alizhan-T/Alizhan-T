#!/usr/bin/env python3
"""Compose the Tech Stack carousel (assets/stack-v20-{light,dark}.svg).

Path-traced sprites from objects3d.py are placed and moved by SVG/SMIL, so motion
runs on the browser's own frame clock while every object keeps real 3D lighting.
All text is outlined, so it looks the same on every device.

    pip install fonttools brotli pillow
    python3 scripts/objects3d.py SPRITES --yaw $(seq -30 2.5 30) --size 500 --spp 40
    python3 scripts/space.py SPACE
    python3 scripts/stack.py --sprites SPRITES --space SPACE --inter Inter-Bold.otf --mono JetBrainsMono-Bold.woff2
"""
import argparse, base64, io, math, random
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
W, H = 1275, 390

# name, sub, accent
CARDS = [
    ("Swift", "SwiftUI · iOS", "#F05138"), ("TypeScript", "React · Web", "#3178C6"),
    ("Python", "FastAPI · CV", "#E0A32E"), ("Node.js", "API · Mongo", "#4C9A5B"),
    ("Flutter", "Mobile", "#42A5F5"), ("Docker", "DevOps", "#2496ED"), ("Bybit", "P2P · Crypto", "#F7A600"),
]
N = len(CARDS)

THEMES = {
    "light": dict(accent="#C4D5FF", ink="#FFFFFF", border="#3F6BFF", shadow="#020B3A", sh=.60, glow=.42, dot=.34, refl=.40,
                  floor=("#1A45D6", "#0A2AA6"), mirror=.55, haze="#C4D5FF"),
    "dark": dict(accent="#3D6BFF", ink="#FFFFFF", cross="#5B74C9", border="#14235C", shadow="#000000", sh=.85, glow=.30, dot=.36, refl=.40,
                 floor=("#040818", "#02040B"), mirror=.75, haze="#3D68FF", star="#FFFFFF", glint=.95, night="#02030A", dusk=.94, rim="#9DB7FF"),
}

# ---------------------------------------------------------------- timeline
HOLD, MOVE = 1.75, 1.25
segs, t = [], 0.0            # (t0, t1, from, to)
for i in range(N):
    t += HOLD
    segs.append((t, t + MOVE, i, (i + 1) % N))
    t += MOVE
TOTAL = t


def ease(x):                 # smootherstep: zero velocity and acceleration at both ends
    return x * x * x * (x * (6 * x - 15) + 10)


def pos(t):
    """Carousel position, 0..N; N is the same place as 0, so the loop is seamless."""
    for a, b, i, _ in segs:
        if t <= a:
            return float(i)
        if t < b:
            return i + ease((t - a) / (b - a))
    return float(N)


def rel(i, t):
    """Signed distance of object i from the stage centre, wrapped to [-N/2, N/2)."""
    return (i - pos(t) + N / 2) % N - N / 2


TIMES = [0.0]
for a, b, i, j in segs:
    n = round((b - a) * 60)
    TIMES += [a + (b - a) * k / n for k in range(n + 1)]
TIMES.append(TOTAL)


def simplify(ts, vs, tol):
    """Drop samples that linear interpolation already reproduces within tol."""
    keep, stack = {0, len(ts) - 1}, [(0, len(ts) - 1)]
    while stack:
        a, b = stack.pop()
        worst, wi = tol, None
        for k in range(a + 1, b):
            f = (ts[k] - ts[a]) / (ts[b] - ts[a]) if ts[b] > ts[a] else 0
            e = max(abs(x + (y - x) * f - z) for x, y, z in zip(vs[a], vs[b], vs[k]))
            if e > worst:
                worst, wi = e, k
        if wi:
            keep.add(wi)
            stack += [(a, wi), (wi, b)]
    return sorted(keep)


def num(v, nd=2):
    s = f"{v:.{nd}f}".rstrip("0").rstrip(".") if nd else str(round(v))
    return "0" if s in ("-0", "") else s


def anim(attr, fn, tol, nd=2, kind=None, ts=None):
    """SMIL animation of fn(t) -> tuple. Returns (first value, element)."""
    ts = ts or TIMES
    vs = [fn(t) for t in ts]
    first = " ".join(num(v, nd) for v in vs[0])
    k = simplify(ts, vs, tol)
    if all(max(abs(a - b) for a, b in zip(v, vs[0])) <= tol for v in vs):
        return first, ""
    vals = ";".join(" ".join(num(v, nd) for v in vs[i]) for i in k)
    keys = ";".join(num(ts[i] / TOTAL, 5) for i in k)
    head = f'<animateTransform attributeName="transform" type="{kind}"' if kind else f'<animate attributeName="{attr}"'
    return first, f'{head} dur="{TOTAL:g}s" repeatCount="indefinite" keyTimes="{keys}" values="{vals}"/>'


def switch(fn):
    """Discrete visibility: hidden copies cost nothing to paint."""
    st = [(0.0, fn(0.0))]
    for t in TIMES[1:]:
        if fn(t) != st[-1][1]:
            st.append((t, fn(t)))
    name = {True: "visible", False: "hidden"}
    a = "" if len(st) == 1 else (
        f'<animate attributeName="visibility" calcMode="discrete" dur="{TOTAL:g}s" repeatCount="indefinite" '
        f'keyTimes="{";".join(num(t / TOTAL, 5) for t, _ in st)}" values="{";".join(name[v] for _, v in st)}"/>')
    return name[st[0][1]], a


# ---------------------------------------------------------------- stage
CX, FLOOR = W / 2, 287.0
UNIT = 104.0                      # svg units per blender unit at full size
FRAME = 3.1                       # blender units across one sprite
YAWS = [-30 + 2.5 * k for k in range(25)]
REST = 20.0                       # the object on stage rests slightly turned, to catch the light


def pchip(xs, ys):
    h = [b - a for a, b in zip(xs, xs[1:])]
    d = [(b - a) / k for a, b, k in zip(ys, ys[1:], h)]
    m = [d[0]] + [0 if a * b <= 0 else 2 * a * b / (a + b) for a, b in zip(d, d[1:])] + [d[-1]]
    def f(x):
        k = max(0, min(len(h) - 1, sum(x >= v for v in xs) - 1))
        t = (x - xs[k]) / h[k]
        return ((1 + 2 * t) * (1 - t) ** 2 * ys[k] + t * (1 - t) ** 2 * h[k] * m[k]
                + t * t * (3 - 2 * t) * ys[k + 1] + t * t * (t - 1) * h[k] * m[k + 1])
    return f




def scale(u):
    return 1 / (1 + .46 * abs(u) ** 1.3 * (1 if abs(u) < 1 else abs(u) ** -.25))


MARGIN = 90.0


def track(sprites, i):
    """x(u) for object i, measured on real outlines: centred on stage, outermost edges exactly on the margin,
    and halfway between its two neighbours in the slots in between."""
    v = lambda n, u: sprites[(i + n) % N][frame(u)]
    mid = lambda q: q.x + q.w / 2
    k1, k2 = scale(1), scale(2)
    left = lambda q: MARGIN - k2 * q.x                       # origin that puts an object's outline on the margin
    right = lambda q: W - MARGIN - k2 * (q.x + q.w)
    a = left(v(-1, -2)) + k2 * (v(-1, -2).x + v(-1, -2).w)   # inner edge of the left neighbour
    b = CX - v(1, 0).w / 2                                   # left edge of the object on stage
    c, d = CX + v(-1, 0).w / 2, right(v(1, 2)) + k2 * v(1, 2).x
    xl, xr = left(v(0, -2)), right(v(0, 2))
    return pchip([-4, -3, -2, -1, 0, 1, 2, 3, 4], [xl - 270, xl - 175, xl, (a + b) / 2 - k1 * mid(v(0, -1)), CX - mid(v(0, 0)),
                                                  (c + d) / 2 - k1 * mid(v(0, 1)), xr, xr + 175, xr + 270])


def place(u, x=None):
    """x, floor line, scale and opacity for an object u steps from centre."""
    k = scale(u)
    return (x(u) if x else 0), FLOOR - 25 * (1 - k), k, max(0.0, min(1.0, (2.85 - abs(u)) / .7))


def yaw(u):
    f = math.sin(math.pi / 2 * max(-1, min(1, u)))
    return REST - f * (30 + REST) if u > 0 else REST - f * (30 - REST)


def frame(u):
    y = yaw(u)
    return min(range(len(YAWS)), key=lambda k: abs(YAWS[k] - y))


def zone(u):
    return min(3, int(abs(u) + .5))


# ---------------------------------------------------------------- text
class Face:
    def __init__(self, path):
        self.f = TTFont(path)
        self.g, self.c = self.f.getGlyphSet(), self.f.getBestCmap()
        self.u = self.f["head"].unitsPerEm

    def text(self, s, size, x=0, y=0, anchor="start", track=0):
        k = size / self.u
        names = [self.c[ord(ch)] for ch in s]
        w = sum(self.g[n].width * k + track for n in names) - track
        x -= {"start": 0, "middle": w / 2, "end": w}[anchor]
        pen = SVGPathPen(self.g, ntos=lambda v: num(v, 2))
        for n in names:
            self.g[n].draw(TransformPen(pen, (k, 0, 0, -k, x, y)))
            x += self.g[n].width * k + track
        return pen.getCommands()


# ---------------------------------------------------------------- sprites
class Sprite:
    """One rendered view: cropped, shrunk to the size it is actually shown at, webp-encoded."""
    def __init__(self, path, k, quality):
        im = Image.open(path).convert("RGBA")
        a = im.getchannel("A").point(lambda v: 255 if v > 3 else 0)
        n = im.width
        x0, y0, x1, y1 = a.getbbox()
        x0, y0, x1, y1 = max(0, x0 - 2), max(0, y0 - 2), min(n, x1 + 2), min(n, y1 + 2)
        u = FRAME * UNIT / n
        self.x, self.y, self.w, self.h = (x0 - n / 2) * u, (y0 - n / 2) * u, (x1 - x0) * u, (y1 - y0) * u
        f = min(1.0, k * FRAME * UNIT * PIXELS / n)
        im = im.crop((x0, y0, x1, y1)).convert("RGBa")
        im = im.resize((max(1, round(im.width * f)), max(1, round(im.height * f))), Image.LANCZOS).convert("RGBA")
        b = io.BytesIO(); im.save(b, "WEBP", quality=quality, alpha_quality=92, method=6)
        self.data = base64.b64encode(b.getvalue()).decode()


PIXELS = 1.36                     # device pixels per svg unit on a Retina GitHub profile


def load(folder, quality):
    """Every view, encoded at the largest scale the timeline shows it at."""
    big = {}
    for k in range(0, 2001):
        u = -1.05 + 2.1 * k / 2000
        big[frame(u)] = max(big.get(frame(u), 0), scale(u))
    return [{f: Sprite(Path(folder) / f"{i}_{f:02d}.png", k, quality) for f, k in big.items()} for i in range(N)]


# ---------------------------------------------------------------- scene
HORIZON = 250
LOOP = 'repeatCount="indefinite"'


def webp(im, q):
    b = io.BytesIO(); im.save(b, "WEBP", quality=q, alpha_quality=88, method=6)
    return "data:image/webp;base64," + base64.b64encode(b.getvalue()).decode()


def sway(kind, a, b, dur, begin=0):
    """Endless eased drift between two values."""
    return (f'<animateTransform attributeName="transform" type="{kind}" dur="{dur}s" begin="-{begin}s" {LOOP} calcMode="spline" '
            f'keyTimes="0;.5;1" keySplines=".45 0 .55 1;.45 0 .55 1" values="{a};{b};{a}"/>')


def dissolve(n, loop, ref="f"):
    """Opaque frames, each fading in over the one before: continuous flow without pulsing."""
    # the first frame only shows until the second has covered it: never more than two full layers per repaint
    gas = [f'<use href="#{ref}0"><animate attributeName="visibility" calcMode="discrete" dur="{loop:g}s" repeatCount="indefinite" keyTimes="0;{1.2 / n:.5f}" values="visible;hidden"/></use>']
    for k in range(1, n + 1):
        a, b, c = (k - 1) / n, k / n, (k + 1) / n
        keys, vals = [0, a, b, c, c, 1], [0, 0, 1, 1, 0, 0]
        if k == n - 1: keys, vals = [0, a, b, 1], [0, 0, 1, 1]
        if k == n: keys, vals = [0, a, 1], [0, 0, 1]
        if a == 0: keys, vals = keys[1:], vals[1:]
        gas.append(f'<use href="#{ref}{k % n}" opacity="0"><animate attributeName="opacity" dur="{loop:g}s" repeatCount="indefinite" keyTimes="{";".join(f"{x:.5f}" for x in keys)}" values="{";".join(map(str, vals))}"/></use>')
    return f'<g>{"".join(gas)}</g>'


def space(theme, folder):
    """Animated cosmos behind the stage: returns (defs, sky, floor)."""
    import header                           # same hole, same gas, same clock as the header above
    T, rnd, d, o, fl = THEMES[theme], random.Random(8), [], [], []
    grad = lambda i, st, v=' x2="0" y2="1"': f'<linearGradient id="{i}"{v}>' + "".join(f'<stop offset="{a}" stop-color="{c}" stop-opacity="{q}"/>' for a, c, q in st) + "</linearGradient>"
    d.append(f'<clipPath id="cs"><rect width="{W}" height="{HORIZON}"/></clipPath><clipPath id="cf"><rect y="{HORIZON}" width="{W}" height="{H - HORIZON}"/></clipPath>')
    fr = [Image.open(Path(folder) / f"low-{theme}-{k:02d}.png").convert("RGB") for k in range(header.FRAMES)]
    for k, f_ in enumerate(fr):
        d.append(f'<image id="f{k}" width="{W}" height="{header.LOW * 1.5:g}" preserveAspectRatio="none" href="{webp(f_, 68)}"/>')
    small = fr[0].resize((320, 78), Image.LANCZOS).filter(ImageFilter.GaussianBlur(3))
    d.append(f'<image id="skym" width="{W}" height="{header.LOW * 1.5:g}" preserveAspectRatio="none" href="{webp(small, 80)}"/>')
    o.append(f'<g clip-path="url(#cs)">{dissolve(header.FRAMES, header.LOOP)}')
    twinkle = lambda lo, a, b: (f'<animate attributeName="opacity" dur="{rnd.uniform(a, b):.2f}s" begin="-{rnd.uniform(0, 9):.2f}s" {LOOP} calcMode="spline" '
                                f'keyTimes="0;.5;1" keySplines=".45 0 .55 1;.45 0 .55 1" values="1;{lo};1"/>')
    d.append(f'<image id="fl" x="-1" y="-1" width="2" height="2" href="{webp(Image.open(Path(folder) / "flare2.png").resize((240, 240), Image.LANCZOS), 88)}"/>')
    for x, y, r_ in ((94, 70, 26), (1176, 56, 30), (300, 36, 16)):
        o.append(f'<g transform="translate({x} {y}) scale({r_})"><use href="#fl">{twinkle(.4, 4, 8)}</use></g>')
    o.append('<g stroke="#fff" stroke-linecap="round" stroke-width="2.1">' + "".join('<path d="' + "".join(f"M{rnd.uniform(0, W):.1f} {rnd.uniform(6, 150):.1f}h0" for _ in range(8)) + f'">{twinkle(.15, 2.8, 6)}</path>' for _ in range(5)) + "</g>")
    # stars are pulled up and out of this card, towards the hole in the one above
    top = header.CARD + header.GAP
    o.append(f'<g transform="scale(1.5) translate(0 {-top})">{header.infall(theme == "dark", 5, 5, 11)}</g></g>')

    # mirror floor: blurred, flipped sky moving in step with the real one
    a, b = T["floor"]
    d.append(grad("floor", [(0, a, 1), (1, b, 1)]) + grad("depth", [(0, a, .02), (.30, a, .34), (.60, b, .80), (1, b, .96)]))
    fl.append(f'<g clip-path="url(#cf)"><rect y="{HORIZON}" width="{W}" height="{H - HORIZON}" fill="url(#floor)"/><g opacity="{T["mirror"]}"><g><use href="#skym" transform="translate(0 {2 * HORIZON}) scale(1 -1)"/></g></g>'
              f'<rect y="{HORIZON}" width="{W}" height="{H - HORIZON}" fill="url(#depth)"/></g>')
    d.append(grad("hl", [(0, T["haze"], 0), (.5, T["haze"], .8), (1, T["haze"], 0)], ""))
    fl.append(f'<rect y="{HORIZON - .7}" width="{W}" height="1.4" fill="url(#hl)"/>')
    d.append(grad("veil", [(0, a, 0), (.32, mix(a, b, .5), .55), (.62, b, .96), (1, b, 1)]))
    return "".join(d), "".join(o), "".join(fl)


def mix(a, b, f):
    h = lambda c: [int(c[k:k + 2], 16) for k in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02X}" for x, y in zip(h(a), h(b)))


def render(theme, sprites, cosmos, inter, mono):
    T = THEMES[theme]
    o, defs = [], []
    defs.append(f'<clipPath id="clip"><rect width="{W}" height="{H}" rx="24"/></clipPath>')
    d_, sky, floor = space(theme, cosmos)
    defs.append(d_)
    rg = lambda i, c, a: f'<radialGradient id="{i}"><stop stop-color="{c}" stop-opacity="{a}"/><stop offset=".45" stop-color="{c}" stop-opacity="{a * .42:.3f}"/><stop offset="1" stop-color="{c}" stop-opacity="0"/></radialGradient>'
    defs.append(rg("sh", T["shadow"], T["sh"]))
    for i, c in enumerate(CARDS):
        defs.append(rg(f"g{i}", T["accent"], T["glow"]))
        for f, q in sprites[i].items():
            defs.append(f'<image id="o{i}_{f}" x="{q.x:.2f}" y="{q.y:.2f}" width="{q.w:.2f}" height="{q.h:.2f}" preserveAspectRatio="none" href="data:image/webp;base64,{q.data}"/>')

    # --- backdrop
    o += [sky, floor]
    for i in range(N):
        v, a = anim("opacity", lambda t: (max(0, 1 - abs(rel(i, t)) * 1.6),), .01, 3)
        o.append(f'<ellipse cx="{CX:g}" cy="180" rx="300" ry="180" fill="url(#g{i})" opacity="{v}">{a}</ellipse>'
                 f'<ellipse cx="{CX:g}" cy="292" rx="270" ry="38" fill="url(#g{i})" opacity="{v}">{a}</ellipse>')
    o.append(f'<path fill="#fff" d="{mono.text("TECH STACK", 15.5, W / 2, 34, "middle", 3.2)}"/>')


    # --- objects
    floor_gap = 7
    base = [max(q.y + q.h for q in sprites[i].values()) for i in range(N)]     # lowest point -> floor
    half = [sprites[i][frame(0)].w / 2 for i in range(N)]
    mid_x = [sprites[i][frame(0)].x + half[i] for i in range(N)]

    lane = [track(sprites, i) for i in range(N)]

    def sampled(fn, i, z):
        """Hold the last on-screen value while this layer is hidden: no wasted keyframes."""
        cache, last = {}, None
        for t in TIMES:
            if zone(rel(i, t)) == z:
                last = fn(rel(i, t))
                break
        for t in TIMES:
            u = rel(i, t)
            if zone(u) == z:
                last = fn(u)
            cache[t] = last
        return lambda t: cache[t]

    def views(i, z):
        out = []
        used = {frame(rel(i, t)) for t in TIMES if zone(rel(i, t)) == z}
        for f in sorted(used):
            v, a = switch(lambda t: zone(rel(i, t)) == z and frame(rel(i, t)) == f)
            out.append(f'<use href="#o{i}_{f}" visibility="{v}">{a}</use>')
        return "".join(out)

    def layer(i, z, kind):
        at = lambda fn, tol, attr="", kind_=None, nd=2: anim(attr, sampled(fn, i, z), tol, nd, kind_)
        m, ma = at(lambda u: place(u, lane[i])[:2], .03, kind_="translate")
        k, ka = at(lambda u: (place(u)[2],), .0006, kind_="scale", nd=4)
        op, oa = at(lambda u: (place(u)[3],), .006, "opacity", nd=3)
        vis, va = switch(lambda t: zone(rel(i, t)) == z and place(rel(i, t))[3] > 0)
        body = "" if kind == "shadow" else views(i, z)
        bob = f'dur="{TOTAL / 6:.4f}s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.5;1" keySplines=".45 0 .55 1;.45 0 .55 1"'
        lift = -base[i] - floor_gap
        if kind == "mirror":
            inner = (f'<g transform="scale(1 -1)"><g transform="translate(0 {lift:.2f})"><animateTransform attributeName="transform" type="translate" {bob} values="0 {lift:.2f};0 {lift - 5:.2f};0 {lift:.2f}"/>{body}</g></g>')
        elif kind == "shadow":
            inner = "".join(f'<ellipse cx="{mid_x[i]:.1f}" cy="1" rx="{half[i] * w:.1f}" ry="{h}" fill="url(#sh)"><animate attributeName="rx" {bob} values="{half[i] * w:.1f};{half[i] * w * .93:.1f};{half[i] * w:.1f}"/></ellipse>' for w, h in ((1.25, 17), (.8, 8)))
        else:
            inner = f'<g transform="translate(0 {lift:.2f})"><animateTransform attributeName="transform" type="translate" {bob} values="0 {lift:.2f};0 {lift - 5:.2f};0 {lift:.2f}"/>{body}</g>'
        return (f'<g visibility="{vis}">{va}<g opacity="{op}">{oa}<g transform="translate({m})">{ma}<g transform="scale({k})">{ka}{inner}</g></g></g></g>')

    # glossy floor: mirrored objects, then a veil that swallows them towards the caption
    o.append(f'<g opacity="{T["refl"]}">' + "".join(layer(i, z, "mirror") for z in (3, 2, 1, 0) for i in range(N)) + "</g>")
    o.append(f'<rect y="288" width="{W}" height="{H - 288}" fill="url(#veil)"/>')
    o += [layer(i, z, "shadow") for z in (3, 2, 1, 0) for i in range(N)]
    for z in (3, 2, 1, 0):
        o += [layer(i, z, "solid") for i in range(N)]

    # --- caption + pager
    for i, c in enumerate(CARDS):
        def op(t):
            for a, b, x, y in segs:
                if a <= t <= b:
                    f_ = (t - a) / (b - a)
                    return ease(max(0, 1 - f_ / .42)) if x == i else ease(max(0, (f_ - .58) / .42)) if y == i else 0
            return 1.0 if abs(rel(i, t)) < .01 else 0.0
        def sh(t):
            for a, b, x, y in segs:
                if a <= t <= b:
                    f_ = (t - a) / (b - a)
                    return -14 * (1 - op(t)) if x == i and f_ < .5 else 14 * (1 - op(t)) if y == i else 14
            return 0 if op(t) else 14
        v, a = anim("opacity", lambda t: (op(t),), .006, 3)
        m, ma = anim("", lambda t: (sh(t), 0), .05, 2, "translate")
        role = c[1].replace(" · ", "  /  ")
        o.append(f'<g opacity="{v}">{a}<g transform="translate({m})">{ma}<path fill="{T["ink"]}" d="{inter.text(c[0], 27, W / 2, 334, "middle", -.5)}"/>'
                 f'<path fill="{T["ink"]}" fill-opacity=".72" d="{mono.text(role, 14, W / 2, 355, "middle", .6)}"/></g></g>')
    for i, c in enumerate(CARDS):
        n = lambda t: max(0.0, 1 - abs(rel(i, t)))
        v, a = anim("opacity", lambda t: (.22 + .78 * n(t),), .006, 3)
        o.append(f'<rect x="{W / 2 + (i - 3) * 38 - 15:g}" y="371" width="30" height="3" rx="1.5" fill="{T["ink"]}" opacity="{v}">{a}</rect>')

    names = ", ".join(c[0] for c in CARDS)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" role="img" aria-labelledby="t">'
            f'<title id="t">Tech Stack: {names}</title><defs>{"".join(defs)}</defs>'
            f'<g clip-path="url(#clip)">{"".join(o)}</g>'
            f'<rect x=".75" y=".75" width="{W - 1.5}" height="{H - 1.5}" rx="23.25" stroke="{T["border"]}" stroke-width="1.5"/></svg>\n')


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sprites", required=True)
    ap.add_argument("--space", required=True)
    ap.add_argument("--inter", required=True)
    ap.add_argument("--mono", required=True)
    ap.add_argument("--quality", type=int, default=84)
    a = ap.parse_args()
    sprites = load(a.sprites, a.quality)
    inter, mono = Face(a.inter), Face(a.mono)
    for theme in THEMES:
        out = ROOT / f"assets/stack-v20-{theme}.svg"
        out.write_text(render(theme, sprites, a.space, inter, mono))
        print(out.name, out.stat().st_size // 1024, "KB")
