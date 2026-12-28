#!/usr/bin/env python3
"""Compose the Tech Stack carousel (assets/stack-v11-{light,dark}.svg).

Path-traced sprites from objects3d.py are placed and moved by SVG/SMIL, so motion
runs on the browser's own frame clock while every object keeps real 3D lighting.
All text is outlined, so it looks the same on every device.

    pip install fonttools brotli pillow
    python3 scripts/objects3d.py SPRITES --yaw $(seq -30 2.5 30) --size 500 --spp 40
    python3 scripts/stack.py --sprites SPRITES --inter Inter-Bold.otf --mono JetBrainsMono-Bold.woff2
"""
import argparse, base64, io, math
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
W, H = 1275, 486

# name, sub, accent
CARDS = [
    ("Swift", "SWIFTUI · IOS", "#F05138"), ("TypeScript", "REACT · WEB", "#3178C6"),
    ("Python", "FASTAPI · CV", "#E0A32E"), ("Node.js", "API · MONGO", "#4C9A5B"),
    ("Flutter", "MOBILE", "#42A5F5"), ("Docker", "DEVOPS", "#2496ED"), ("Bybit", "P2P · CRYPTO", "#F7A600"),
]
N = len(CARDS)

THEMES = {
    "light": dict(bg=("#FBFAF6", "#F5F0E6", "#E6DED0"), border="#D9D2C5", ink="#1C1917",
                  cross="#B8B0A2", line="#8C8478", shadow="#3B3226", sh=.34, glow=.20, dot=.30, orb=.42, lit=.62, halo=1, refl=.36),
    "dark": dict(bg=("#0E1420", "#0B0F18", "#05070B"), border="#1E293B", ink="#F5F5F4",
                 cross="#475569", line="#3B6E8F", shadow="#000000", sh=.75, glow=.26, dot=.34, orb=.50, lit=.70, halo=1, refl=.36),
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
CX, FLOOR = W / 2, 346.0
UNIT = 121.0                      # svg units per blender unit at full size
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


_x = pchip([-4, -3, -2, -1, 0, 1, 2, 3, 4], [-655, -575, -445, -266, 0, 266, 445, 575, 655])


def scale(u):
    return 1 / (1 + .46 * abs(u) ** 1.3 * (1 if abs(u) < 1 else abs(u) ** -.25))


def place(u):
    """x, floor line, scale and opacity for an object u steps from centre."""
    k = scale(u)
    return CX + _x(u), FLOOR - 30 * (1 - k), k, max(0.0, min(1.0, (3.42 - abs(u)) / 1.1))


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
def mix(a, b, f):
    h = lambda c: [int(c[k:k + 2], 16) for k in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02X}" for x, y in zip(h(a), h(b)))


def orbits(T):
    """Backdrop: tilted orbits echoing the header vortex, with satellites in the stack colours."""
    cx, cy, o = W / 2, 208, []
    loop = 'repeatCount="indefinite"'
    # tint follows the cover on stage
    keys, cols = [0.0], [CARDS[0][2]]
    for a, b, i, j in segs:
        keys += [a, b]
        cols += [CARDS[i][2], CARDS[j][2]]
    keys.append(TOTAL); cols.append(CARDS[0][2])
    tint = f'<animate attributeName="stroke" dur="{TOTAL:g}s" {loop} keyTimes="{";".join(num(k / TOTAL, 5) for k in keys)}" values="{";".join(cols)}"/>'
    # parallax: the backdrop drifts against the camera
    v, a = anim("", lambda t: (-22 * math.sin(2 * math.pi * pos(t) / N), 0), .04, 2, "translate")
    o.append(f'<g transform="translate({v})">{a}<g transform="rotate(-9 {cx:g} {cy})">')
    o.append(f'<animateTransform attributeName="transform" type="rotate" dur="16s" {loop} calcMode="spline" keyTimes="0;.5;1" keySplines=".45 0 .55 1;.45 0 .55 1" values="-10.5 {cx:g} {cy};-7 {cx:g} {cy};-10.5 {cx:g} {cy}"/>')
    lit, plain, sats = [], [], []
    for k in range(11):
        rx = 215 + 52 * k
        ry = rx * (.30 - .004 * k)
        n = 720
        q = [(rx * math.cos(2 * math.pi * m / n), ry * math.sin(2 * math.pi * m / n)) for m in range(n + 1)]
        L = sum(math.dist(x, y) for x, y in zip(q, q[1:]))
        plain.append(f'<ellipse cx="{cx:g}" cy="{cy}" rx="{rx}" ry="{ry:.1f}"/>')
        per = L / 2
        dash = " ".join(f"{per * f:.3f}" for f in (.23, .10, .05, .21, .12, .29))
        ring = (f'<ellipse cx="{cx:g}" cy="{cy}" rx="{rx}" ry="{ry:.1f}" stroke-dasharray="{dash}" stroke-width="{1.9 - .05 * k:.2f}" stroke-opacity="{{}}">'
                f'<animate attributeName="stroke-dashoffset" from="{per * k / 11:.3f}" to="{per * k / 11 - per:.3f}" dur="{13 + 1.7 * k:.1f}s" {loop}/></ellipse>')
        (lit if k % 3 == 1 else plain).append(ring.format(T["lit"] if k % 3 == 1 else T["orb"]))
    o.append(f'<g stroke="{T["line"]}" stroke-width="1" stroke-opacity="{T["orb"] * .42:.3f}" stroke-linecap="round">{"".join(plain)}</g>')
    o.append(f'<g stroke="{CARDS[0][2]}" stroke-linecap="round">{tint}{"".join(lit)}</g>')
    for i, c in enumerate(CARDS):
        k = (2, 7, 4, 9, 6, 8, 5)[i]
        rx = 215 + 52 * k
        ry = rx * (.30 - .004 * k)
        d = f"M{cx - rx:.1f} {cy}a{rx} {ry:.1f} 0 1 1 {2 * rx} 0a{rx} {ry:.1f} 0 1 1 -{2 * rx} 0"
        dur = 24 + 3.5 * k
        o.append(f'<g><circle r="17" fill="url(#g{i})" opacity="{T["halo"]}"/><circle r="{4.4 - .5 * (i % 3):g}" fill="{c[2]}"/>'
                 f'<animateMotion dur="{dur:g}s" begin="-{dur * ((i * .382 + .06) % 1):.2f}s" {loop} path="{d}"/></g>')
    o.append("</g></g>")
    # keep the caption area calm
    o.append(f'<rect y="330" width="{W}" height="{H - 330}" fill="url(#calm)"/>')
    return "".join(o)


def render(theme, sprites, inter, mono):
    T = THEMES[theme]
    o, defs = [], []
    defs.append(f'<clipPath id="clip"><rect width="{W}" height="{H}" rx="24"/></clipPath>')
    defs.append(f'<linearGradient id="bg" x2="0" y2="1"><stop stop-color="{T["bg"][0]}"/><stop offset=".55" stop-color="{T["bg"][1]}"/><stop offset="1" stop-color="{T["bg"][2]}"/></linearGradient>')
    rg = lambda i, c, a: f'<radialGradient id="{i}"><stop stop-color="{c}" stop-opacity="{a}"/><stop offset=".45" stop-color="{c}" stop-opacity="{a * .42:.3f}"/><stop offset="1" stop-color="{c}" stop-opacity="0"/></radialGradient>'
    defs.append(rg("sh", T["shadow"], T["sh"]))
    lg = lambda i, st, v="": f'<linearGradient id="{i}"{v}>' + "".join(f'<stop offset="{a}" stop-color="{c}" stop-opacity="{q}"/>' for a, c, q in st) + "</linearGradient>"
    defs.append(lg("fl", [(0, T["line"], 0), (.5, T["line"], .55), (1, T["line"], 0)]))
    for i, c in enumerate(CARDS):
        defs.append(rg(f"g{i}", c[2], T["glow"]))
        for f, q in sprites[i].items():
            defs.append(f'<image id="o{i}_{f}" x="{q.x:.2f}" y="{q.y:.2f}" width="{q.w:.2f}" height="{q.h:.2f}" preserveAspectRatio="none" href="data:image/webp;base64,{q.data}"/>')

    mid = lambda y: mix(T["bg"][1], T["bg"][2], (y / H - .55) / .45)
    defs.append(f'<linearGradient id="calm" x2="0" y2="1"><stop stop-color="{mid(330)}" stop-opacity="0"/><stop offset=".42" stop-color="{mid(396)}" stop-opacity=".88"/><stop offset="1" stop-color="{T["bg"][2]}" stop-opacity=".94"/></linearGradient>')
    defs.append(f'<linearGradient id="veil" x2="0" y2="1"><stop offset=".10" stop-color="{mid(338)}" stop-opacity="0"/><stop offset=".30" stop-color="{mid(370)}" stop-opacity=".62"/><stop offset=".46" stop-color="{mid(397)}" stop-opacity="1"/><stop offset="1" stop-color="{T["bg"][2]}" stop-opacity="1"/></linearGradient>')

    # --- backdrop
    o.append(f'<rect width="{W}" height="{H}" fill="url(#bg)"/>')
    for i in range(N):
        v, a = anim("opacity", lambda t: (max(0, 1 - abs(rel(i, t)) * 1.6),), .01, 3)
        o.append(f'<ellipse cx="{CX:g}" cy="216" rx="330" ry="215" fill="url(#g{i})" opacity="{v}">{a}</ellipse>')
    o.append(orbits(T))
    o.append(f'<path d="M42 28.5V43.5M34.5 36H49.5M1233 28.5V43.5M1225.5 36H1240.5" stroke="{T["cross"]}" stroke-width="1.5"/>')
    o.append(f'<path fill="{T["ink"]}" d="{mono.text("II · TECH STACK", 15.6, 64, 41.5, track=3.1)}"/>')
    o.append(f'<rect x="90" y="355" width="1100" height="1.3" fill="url(#fl)"/>')

    # --- objects
    floor_gap = 7
    base = [max(q.y + q.h for q in sprites[i].values()) for i in range(N)]     # lowest point -> floor
    half = [sprites[i][frame(0)].w / 2 for i in range(N)]
    mid_x = [sprites[i][frame(0)].x + half[i] for i in range(N)]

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
        m, ma = at(lambda u: place(u)[:2], .03, kind_="translate")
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
    o.append(f'<rect y="322" width="{W}" height="{H - 322}" fill="url(#veil)"/>')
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
        cap = f"{c[0]} · {c[1]}".upper()
        o.append(f'<g opacity="{v}">{a}<path transform="translate({m})" fill="{T["ink"]}" d="{inter.text(cap, 20.5, W / 2, 423, "middle", 3.6)}">{ma}</path></g>')
    for i, c in enumerate(CARDS):
        n = lambda t: max(0.0, 1 - abs(rel(i, t)))
        r, ra = anim("r", lambda t: (4.6 + 2.6 * n(t),), .02)
        v, a = anim("opacity", lambda t: (T["dot"] + (1 - T["dot"]) * n(t),), .006, 3)
        o.append(f'<circle cx="{W / 2 + (i - 3) * 22:g}" cy="447.5" r="{r}" fill="{c[2]}" opacity="{v}">{ra}{a}</circle>')

    names = ", ".join(c[0] for c in CARDS)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" role="img" aria-labelledby="t">'
            f'<title id="t">Tech Stack: {names}</title><defs>{"".join(defs)}</defs>'
            f'<g clip-path="url(#clip)">{"".join(o)}</g>'
            f'<rect x=".75" y=".75" width="{W - 1.5}" height="{H - 1.5}" rx="23.25" stroke="{T["border"]}" stroke-width="1.5"/></svg>\n')


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sprites", required=True)
    ap.add_argument("--inter", required=True)
    ap.add_argument("--mono", required=True)
    ap.add_argument("--quality", type=int, default=84)
    a = ap.parse_args()
    sprites = load(a.sprites, a.quality)
    inter, mono = Face(a.inter), Face(a.mono)
    for theme in THEMES:
        out = ROOT / f"assets/stack-v11-{theme}.svg"
        out.write_text(render(theme, sprites, inter, mono))
        print(out.name, out.stat().st_size // 1024, "KB")
