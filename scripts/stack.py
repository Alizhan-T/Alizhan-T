#!/usr/bin/env python3
"""Render the vector Tech Stack carousel (assets/stack-v10-{light,dark}.svg).

Pure SVG + SMIL: sharp at any pixel density, paced by the browser's own frame
clock. All text is outlined, so it looks the same on every device.

    pip install fonttools brotli
    python3 scripts/stack.py --inter Inter-Bold.otf --mono JetBrainsMono-Bold.woff2
"""
import argparse, math, re
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

ROOT = Path(__file__).resolve().parent.parent
W, H = 1275, 486

# name, sub, cover light -> cover dark, spine, accent, text colour
CARDS = [
    ("Swift", "SWIFTUI · IOS", "#F2705A", "#C53621", "#B5301D", "#F05138", "#FFFFFF"),
    ("TypeScript", "REACT · WEB", "#4A90DE", "#20559C", "#1C4A88", "#3178C6", "#FFFFFF"),
    ("Python", "FASTAPI · CV", "#F1ECDF", "#C9C0AD", "#C6B88F", "#E0A32E", "#1C1917"),
    ("Node.js", "API · MONGO", "#76B480", "#2A6638", "#2A6236", "#4C9A5B", "#FFFFFF"),
    ("Flutter", "MOBILE", "#72BBF8", "#2579CB", "#1F69B4", "#42A5F5", "#FFFFFF"),
    ("Docker", "DEVOPS", "#35536E", "#142433", "#152738", "#2496ED", "#FFFFFF"),
    ("Bybit", "P2P · CRYPTO", "#4B4E5A", "#0A0B10", "#12141B", "#F7A600", "#FFFFFF"),
]
N = len(CARDS)

THEMES = {
    "light": dict(bg=("#FBFAF6", "#F5F0E6", "#E6DED0"), border="#D9D2C5", ink="#1C1917",
                  cross="#B8B0A2", line="#8C8478", shadow="#3B3226", sh=.34, glow=.20, dot=.30, dim=.26, orb=.42, lit=.62, halo=1, refl=.34),
    "dark": dict(bg=("#0E1420", "#0B0F18", "#05070B"), border="#1E293B", ink="#F5F5F4",
                 cross="#475569", line="#3B6E8F", shadow="#000000", sh=.75, glow=.26, dot=.34, dim=.36, orb=.50, lit=.70, halo=1, refl=.42),
}

# ---------------------------------------------------------------- timeline
HOLD, MOVE, REWIND = 1.7, 1.15, 1.9
segs, t = [], 0.0            # (t0, t1, from, to)
for i in range(N):
    t += HOLD
    d = REWIND if i == N - 1 else MOVE
    segs.append((t, t + d, i, 0 if i == N - 1 else i + 1))
    t += d
TOTAL = t


def ease(x):                 # smootherstep: zero velocity and acceleration at both ends
    return x * x * x * (x * (6 * x - 15) + 10)


def pos(t):
    p = 0
    for a, b, i, j in segs:
        if t <= a:
            return i
        if t < b:
            return i + (j - i) * ease((t - a) / (b - a))
        p = j
    return p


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


# ---------------------------------------------------------------- geometry
F, HALF, THICK, TILT = 2100.0, 120.0, 15.0, math.radians(60)
CY = 216.0


def turn(u):
    return math.sin(math.pi / 2 * max(-1.0, min(1.0, u)))


def center(i, t):
    p = pos(t)
    u = i - p
    s = turn(u)
    return 522 + 24.8 * p + 58 * u + (125 if u < 0 else 222) * s


def pose(u):
    s = turn(u)
    return TILT * s, 364 * s * s, CY + 7 * s * s


def project(x, y, dz, u):
    """Card-space point (dz = depth behind the cover) -> offset from card centre."""
    th, z, cy = pose(u)
    # left cards (u<0) turn their left edge towards the viewer, right cards mirror that
    X = x * math.cos(th) + dz * math.sin(th)
    Z = F + z - x * math.sin(th) + dz * math.cos(th)
    return X * F / Z, cy + y * F / Z


def quad(corners):
    def f_(u):
        out = []
        for c in corners:
            out += project(*c, u)
        return out
    return f_


FACE = quad([(-HALF, -HALF, 0), (HALF, -HALF, 0), (HALF, HALF, 0), (-HALF, HALF, 0)])
LSIDE = quad([(-HALF, -HALF, THICK), (-HALF, -HALF, 0), (-HALF, HALF, 0), (-HALF, HALF, THICK)])
RSIDE = quad([(HALF, -HALF, 0), (HALF, -HALF, THICK), (HALF, HALF, THICK), (HALF, HALF, 0)])


def local(u, x0, y0):
    """Best affine for the area round (x0, y0): origin, scale x, scale y, skew."""
    e = 60
    ax, ay = project(x0 - e, y0, 0, u)
    bx, by = project(x0 + e, y0, 0, u)
    ox, oy = (ax + bx) / 2, (ay + by) / 2
    _, y2 = project(x0, y0 - 1, 0, u)
    _, y1 = project(x0, y0 + 1, 0, u)
    return ox, oy, (bx - ax) / (2 * e), (y1 - y2) / 2, math.degrees(math.atan2(by - ay, bx - ax))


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


# ---------------------------------------------------------------- icons
def icons():
    src = (ROOT / "assets/stack-v6-light.svg").read_text()
    ds = {}
    for i, chunk in enumerate(re.split(r'<g class="st_card st_c\d"', src)[1:]):
        ds[i] = re.findall(r'<path fill="[^"]*" d="([^"]+)"', chunk)
    poly = re.findall(r'<polygon fill="([^"]+)" points="([^"]+)"', src)
    c = lambda s, v, body, fill="#fff": f'<g transform="scale({s}) translate({-v / 2:g} {-v / 2:g})" fill="{fill}">{body}</g>'
    p = lambda d, a="": f'<path d="{d}"{a}/>'
    j = lambda i: "".join(p(d) for d in ds[i])
    out = [
        c(.30, 256, j(0)),
        f'<rect x="-26" y="-26" width="52" height="52" rx="8" stroke="#fff" stroke-width="3.2"/>' + c(1.62, 33, j(1)),
        c(.31, 256, p(ds[2][0], ' fill="url(#pb)"') + p(ds[2][1], ' fill="url(#py)"')),
        c(2.45, 24, j(3)), c(2.25, 24, j(4)), c(2.5, 24, j(5)),
        '<g transform="scale(.0059) translate(-6773 -2257)" fill="#fff">' + "".join(p(d) for d in ds[6]) +
        "".join(f'<polygon points="{q}" fill="{f}"/>' for f, q in poly) + "</g>",
    ]
    return out


# ---------------------------------------------------------------- scene
def mix(a, b, f):
    h = lambda c: [int(c[k:k + 2], 16) for k in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * f):02X}" for x, y in zip(h(a), h(b)))


def orbits(T):
    """Backdrop: tilted orbits echoing the header vortex, with satellites in the stack colours."""
    cx, cy, o = W / 2, 208, []
    loop = 'repeatCount="indefinite"'
    # tint follows the cover on stage
    keys, cols = [0.0], [CARDS[0][5]]
    for a, b, i, j in segs:
        keys += [a, b]
        cols += [CARDS[i][5], CARDS[j][5]]
    keys.append(TOTAL); cols.append(CARDS[0][5])
    tint = f'<animate attributeName="stroke" dur="{TOTAL:g}s" {loop} keyTimes="{";".join(num(k / TOTAL, 5) for k in keys)}" values="{";".join(cols)}"/>'
    # parallax: the backdrop drifts against the camera
    v, a = anim("", lambda t: (30 - 10 * pos(t), 0), .04, 2, "translate")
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
    o.append(f'<g stroke="{CARDS[0][5]}" stroke-linecap="round">{tint}{"".join(lit)}</g>')
    for i, c in enumerate(CARDS):
        k = (2, 7, 4, 9, 6, 8, 5)[i]
        rx = 215 + 52 * k
        ry = rx * (.30 - .004 * k)
        d = f"M{cx - rx:.1f} {cy}a{rx} {ry:.1f} 0 1 1 {2 * rx} 0a{rx} {ry:.1f} 0 1 1 -{2 * rx} 0"
        dur = 24 + 3.5 * k
        o.append(f'<g><circle r="17" fill="url(#g{i})" opacity="{T["halo"]}"/><circle r="{4.4 - .5 * (i % 3):g}" fill="{c[5]}"/>'
                 f'<animateMotion dur="{dur:g}s" begin="-{dur * ((i * .382 + .06) % 1):.2f}s" {loop} path="{d}"/></g>')
    o.append("</g></g>")
    # keep the caption area calm
    o.append(f'<rect y="330" width="{W}" height="{H - 330}" fill="url(#calm)"/>')
    return "".join(o)


def render(theme, inter, mono):
    T = THEMES[theme]
    o, defs = [], []
    g = lambda i, a, b: f'<linearGradient id="{i}" x1="0" y1="0" x2="1" y2="1"><stop stop-color="{a}"/><stop offset="1" stop-color="{b}"/></linearGradient>'
    defs.append(f'<clipPath id="clip"><rect width="{W}" height="{H}" rx="24"/></clipPath>')
    defs.append(f'<linearGradient id="bg" x2="0" y2="1"><stop stop-color="{T["bg"][0]}"/><stop offset=".55" stop-color="{T["bg"][1]}"/><stop offset="1" stop-color="{T["bg"][2]}"/></linearGradient>')
    defs.append('<linearGradient id="pb" x1="47" y1="47" x2="146" y2="145" gradientUnits="userSpaceOnUse"><stop stop-color="#387EB8"/><stop offset="1" stop-color="#366994"/></linearGradient>'
                '<linearGradient id="py" x1="108" y1="110" x2="214" y2="210" gradientUnits="userSpaceOnUse"><stop stop-color="#FFE052"/><stop offset="1" stop-color="#FFC331"/></linearGradient>')
    rg = lambda i, c, a: f'<radialGradient id="{i}"><stop stop-color="{c}" stop-opacity="{a}"/><stop offset=".45" stop-color="{c}" stop-opacity="{a * .42:.3f}"/><stop offset="1" stop-color="{c}" stop-opacity="0"/></radialGradient>'
    defs.append(rg("sh", T["shadow"], T["sh"]))
    lg = lambda i, st, v="": f'<linearGradient id="{i}"{v}>' + "".join(f'<stop offset="{a}" stop-color="{c}" stop-opacity="{q}"/>' for a, c, q in st) + "</linearGradient>"
    defs.append(lg("fl", [(0, T["line"], 0), (.5, T["line"], .55), (1, T["line"], 0)]))
    defs.append(lg("sl", [(0, "#000", 0), (.6, "#000", .09), (1, "#000", .30)]))
    defs.append(lg("sr", [(0, "#000", .30), (.4, "#000", .09), (1, "#000", 0)]))
    defs.append(lg("tile", [(0, "#fff", .30), (1, "#fff", .10)], ' x2="0" y2="1"'))
    defs.append(lg("tiled", [(0, "#8A7E68", .10), (1, "#8A7E68", .26)], ' x2="0" y2="1"'))
    defs.append(lg("shine", [(0, "#fff", .02), (.5, "#fff", .26), (1, "#fff", .02)], ' x2="1" y2=".25"'))
    defs.append(lg("cast", [(0, "#000", .5), (.18, "#000", .2), (.45, "#000", 0)], f' gradientUnits="userSpaceOnUse" x1="22" x2="110"'))
    defs.append('<radialGradient id="ring"><stop offset=".84" stop-color="#fff" stop-opacity="0"/><stop offset=".92" stop-color="#fff" stop-opacity=".15"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>')

    ic = icons()
    for i, (name, sub, a, b, spine, acc, ink) in enumerate(CARDS):
        defs.append(g(f"c{i}", a, b) + rg(f"g{i}", acc, T["glow"]))
        tile, edge = ("tiled", "#fff") if ink != "#FFFFFF" else ("tile", "#fff")
        defs.append(f'<g id="i{i}"><circle r="112" fill="url(#ring)"/>'
                    f'<rect x="-51" y="-51" width="102" height="102" rx="25" fill="url(#{tile})" stroke="{edge}" stroke-opacity=".28"/>{ic[i]}</g>')
        # footer origin sits at the cover point (0, 86)
        defs.append(f'<g id="t{i}"><path d="M-100 -14H100" stroke="{ink}" stroke-opacity=".28"/>'
                    f'<path fill="{ink}" d="{inter.text(name, 19.5, -100, 12)}"/>'
                    f'<path fill="{ink}" fill-opacity=".72" d="{mono.text(sub, 9.6, 100, 11.5, "end", 1)}"/></g>')
        defs.append(f'<path id="s{i}" fill="{ink}" fill-opacity=".88" d="{mono.text(name.upper(), 9.6, 0, 3.4, "middle", 1.5)}"/>')

    mid = lambda y: mix(T["bg"][1], T["bg"][2], (y / H - .55) / .45)
    defs.append(f'<linearGradient id="calm" x2="0" y2="1"><stop stop-color="{mid(330)}" stop-opacity="0"/><stop offset=".42" stop-color="{mid(396)}" stop-opacity=".88"/><stop offset="1" stop-color="{T["bg"][2]}" stop-opacity=".94"/></linearGradient>')
    for i, c in enumerate(CARDS):
        lo = mix(c[2], c[3], .7) if theme == "light" else c[2]
# opaque where it is strong, so overlapping reflections hide each other like the cards do
        st = [(0, mix(mid(338), lo, T["refl"] * 1.25), 1), (.35, mix(mid(357), lo, T["refl"] * .6), 1),
              (.7, mix(mid(376), lo, T["refl"] * .2), .75), (1, mid(392), 0)]
        defs.append(lg(f"m{i}", st, ' x2="0" y2="1"'))

    # --- backdrop
    o.append(f'<rect width="{W}" height="{H}" fill="url(#bg)"/>')
    for i in range(N):
        v, a = anim("opacity", lambda t: (max(0, 1 - abs(i - pos(t)) * 1.6),), .01, 3)
        o.append(f'<ellipse cx="{522 + 24.8 * i + 40:g}" cy="216" rx="330" ry="215" fill="url(#g{i})" opacity="{v}">{a}</ellipse>')
    o.append(orbits(T))
    o.append(f'<path d="M42 28.5V43.5M34.5 36H49.5M1233 28.5V43.5M1225.5 36H1240.5" stroke="{T["cross"]}" stroke-width="1.5"/>')
    o.append(f'<path fill="{T["ink"]}" d="{mono.text("II · TECH STACK", 15.6, 64, 41.5, track=3.1)}"/>')
    o.append(f'<rect x="90" y="355" width="1100" height="1.3" fill="url(#fl)"/>')

    def card(i, side):
        u = lambda t: i - pos(t)
        shown = (lambda t: u(t) > .5) if side == "R" else (lambda t: u(t) <= .5)
        # a copy only needs motion data while it is on screen
        cu = (lambda t: max(.5, u(t))) if side == "R" else (lambda t: min(.5, u(t)))
        if not any(shown(t) for t in TIMES):
            return ""
        def cx(t):
            return (center(i, t),) if shown(t) else (last(t),)
        def last(t):
            pt = i - .5
            return 522 + 24.8 * pt + 58 * .5 + 222 * turn(.5)
        s = []
        vis, va = switch(shown)
        x, xa = anim("", lambda t: cx(t) + (0,), .03, 2, "translate")
        s.append(f'<g visibility="{vis}">{va}<g transform="translate({x})">{xa}')
        A = lambda attr, fn, tol, nd=2, kind=None: anim(attr, lambda t: fn(cu(t)), tol, nd, kind)
        # reflection in the glossy floor
        def mirror(q):
            f_ = FACE(q)
            x2, y2, x3, y3 = f_[4:]
            return [x3, y3 + 2, x2, y2 + 2, x2, 2 * y3 - y2 + 56, x3, y3 + 56]
        v, a = A("points", mirror, .06)
        s.append(f'<polygon points="{v}" fill="url(#m{i})">{a}</polygon>')
        # contact shadow
        v, a = A("rx", lambda q: (150 - 72 * turn(q) ** 2,), .1, 1)
        s.append(f'<ellipse cy="349" ry="11" fill="url(#sh)" rx="{v}">{a}</ellipse>')
        # soft shadow on the neighbour this card covers
        if side == "L" and i > 0:
            v, a = A("opacity", lambda q: (max(0, min(1, (.1 - q) / .4)),), .01, 3)
            def left(q):
                (x1, y1) = project(-HALF, -HALF, THICK, q); (x2, y2) = project(-HALF, HALF, THICK, q)
                return [x1 - 20, y1 + 4, x1 + 2, y1, x1 + 2, y2, x1 - 20, y2 - 2]
            pv, pa = A("points", left, .05)
            s.append(f'<polygon points="{pv}" fill="url(#sl)" opacity="{v}">{pa}{a}</polygon>')
        if side == "R" and i < N - 1:
            def right(q):
                (x1, y1) = project(HALF, -HALF, THICK, q); (x2, y2) = project(HALF, HALF, THICK, q)
                return [x1 - 2, y1, x1 + 20, y1 + 4, x1 + 20, y2 - 2, x1 - 2, y2]
            pv, pa = A("points", right, .05)
            v, a = A("opacity", lambda q: (max(0, min(1, (q - .5) / .35)),), .01, 3)
            s.append(f'<polygon points="{pv}" fill="url(#sr)" opacity="{v}">{pa}{a}</polygon>')
        # visible box side: printed spine on the left, sleeve opening on the right
        name, sub, ca, cb, spine, acc, ink = CARDS[i]
        if side == "L":
            pv, pa = A("points", LSIDE, .04)
            s.append(f'<polygon points="{pv}" fill="{spine}" stroke="{spine}" stroke-linejoin="round">{pa}</polygon>')
        # the left copy takes over mid-turn, while its right side still shows (past centre it hides behind the cover)
        pv, pa = A("points", RSIDE, .04)
        s.append(f'<polygon points="{pv}" fill="#17181D" stroke="#17181D" stroke-linejoin="round">{pa}</polygon>')
        for f_, col, op in ((.3, "#fff", .22), (.62, "#C9B79A", .55)):
            pv, pa = A("points", quad([(HALF, -HALF + 3, THICK * f_), (HALF, HALF - 3, THICK * f_)]), .04)
            s.append(f'<polyline points="{pv}" stroke="{col}" stroke-opacity="{op}" stroke-width="1.1">{pa}</polyline>')
        # cover
        pv, pa = A("points", FACE, .04)
        s.append(f'<polygon points="{pv}" fill="url(#c{i})" stroke="url(#c{i})" stroke-width="3" stroke-linejoin="round">{pa}</polygon>')
        def place(ref, x0, y0):
            f_ = lambda q: local(q, x0, y0)
            m, ma = A("", lambda q: f_(q)[:2], .03, 2, "translate")
            k, ka = A("", lambda q: (f_(q)[4],), .01, 3, "skewY")
            z, za = A("", lambda q: f_(q)[2:4], .0004, 4, "scale")
            body = f'<g transform="scale({z})">{za}<use href="#{ref}"/></g>'
            if ka or float(k):
                body = f'<g transform="skewY({k})">{ka}{body}</g>'
            return f'<g transform="translate({m})">{ma}{body}</g>'
        s.append(place(f"i{i}", 0, -12))
        s.append(place(f"t{i}", 0, 86))
        # lighting: covers fall into shade as they turn away, plus a fine edge highlight
        v, a = A("fill-opacity", lambda q: (T["dim"] * turn(q) ** 2,), .003, 3)
        s.append(f'<polygon points="{pv}" fill="#000" fill-opacity="{v}" stroke="#fff" stroke-opacity=".2" stroke-width="1" stroke-linejoin="round">{pa}{a}</polygon>')
        if side == "L":
            def sp(q):
                a_ = project(-HALF, 0, 0, q); b_ = project(-HALF, 0, THICK, q)
                return (a_[0] + b_[0]) / 2, a_[1], max(0, (a_[0] - b_[0]) / 12)
            m, ma = A("", lambda q: sp(q)[:2], .03, 2, "translate")
            z, za = A("", lambda q: (max(.001, sp(q)[2]), .9), .002, 3, "scale")
            s.append(f'<g transform="translate({m})">{ma}<g transform="scale({z})">{za}<use href="#s{i}" transform="rotate(-90)"/></g></g>')
        s.append("</g></g>")
        return "".join(s)

    # --- right-hand cards, far to near
    o += [card(i, "R") for i in reversed(range(N))]

    # --- vinyl record: slides out while a cover rests
    OUT = 97
    def slide(t):
        e = lambda x: ease(max(0, min(1, x)))
        for k, (a, b, i, j) in enumerate(segs):
            start = segs[k - 1][1] if k else segs[-1][1] - TOTAL
            if t <= b:
                up = e((t - (start - .22)) / .85)
                down = e((t - (a - .42)) / .60)
                nxt = e((t - (b - .22)) / .85)
                return OUT * (up * (1 - down) + nxt)
        return 0
    ts = sorted(set(TIMES + [k * TOTAL / 1200 for k in range(1201)]))
    def disc_x(t):
        return (min(range(N), key=lambda i: abs(i - pos(t))),)
    def dx(t):
        p = pos(t); i = min(range(N), key=lambda k: abs(k - p))
        return (center(i, t) + slide(t), CY)
    # hidden mid-flight, so the hop to the next cover is never seen
    on = lambda t: slide(t) > .3 and abs(pos(t) - round(pos(t))) < .12
    vals = [dx(t) for t in ts]
    k = simplify(ts, vals, .04)
    hidden = [(0.0, on(0.0))]
    for t in ts[1:]:
        if on(t) != hidden[-1][1]:
            hidden.append((t, on(t)))
    nm = {True: "visible", False: "hidden"}
    o.append(f'<g visibility="{nm[hidden[0][1]]}"><animate attributeName="visibility" calcMode="discrete" dur="{TOTAL:g}s" repeatCount="indefinite" keyTimes="{";".join(num(t / TOTAL, 5) for t, _ in hidden)}" values="{";".join(nm[v] for _, v in hidden)}"/>')
    o.append(f'<g transform="translate({num(vals[0][0])} {CY:g})"><animateTransform attributeName="transform" type="translate" dur="{TOTAL:g}s" repeatCount="indefinite" keyTimes="{";".join(num(ts[q] / TOTAL, 5) for q in k)}" values="{";".join(num(vals[q][0]) + " " + num(CY) for q in k)}"/>')
    o.append('<ellipse cx="9" cy="10" rx="126" ry="124" fill="url(#sh)"/><circle r="108" fill="#121317" stroke="#34363D"/>')
    o += [f'<circle r="{r}" stroke="#fff" stroke-opacity="{.13 if k % 3 == 0 else .065}" stroke-width=".9"/>' for k, r in enumerate(range(50, 106, 5))]
    wedge = lambda a, b: f'M0 0L{107 * math.cos(math.radians(a)):.1f} {107 * math.sin(math.radians(a)):.1f}A107 107 0 0 1 {107 * math.cos(math.radians(b)):.1f} {107 * math.sin(math.radians(b)):.1f}Z'
    for a0, op in ((-62, .05), (-57, .07), (-52, .08)):
        w = -45 - a0
        o.append(f'<path d="{wedge(-45 - w, -45 + w)}{wedge(135 - w, 135 + w)}" fill="#fff" fill-opacity="{op}"/>')
    # label: colour follows the resting cover, print spins steadily
    lab = [(0.0, CARDS[0][5])] + [((a + b) / 2, CARDS[j][5]) for a, b, i, j in segs]
    o.append(f'<circle r="40" stroke="#000" stroke-opacity=".5" stroke-width="3" fill="{lab[0][1]}"><animate attributeName="fill" calcMode="discrete" dur="{TOTAL:g}s" repeatCount="indefinite" keyTimes="{";".join(num(t / TOTAL, 5) for t, _ in lab)}" values="{";".join(c for _, c in lab)}"/></circle>')
    o.append(f'<g><animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="{TOTAL / 6:.4f}s" repeatCount="indefinite"/>'
             '<path d="M0 -30A30 30 0 0 1 30 0M0 30A30 30 0 0 1 -30 0" stroke="#fff" stroke-opacity=".75" stroke-width="3" stroke-linecap="round"/><path d="M0 -21A21 21 0 0 1 21 0M0 21A21 21 0 0 1 -21 0" stroke="#000" stroke-opacity=".28" stroke-width="2" stroke-linecap="round"/></g><circle r="5" fill="#0B0C10"/>')
    o.append(f'<g transform="translate(-{OUT} 0)"><path transform="translate({OUT} 0)" d="M0 -108A108 108 0 0 1 0 108Z" fill="url(#cast)"/></g></g></g>')

    # --- left-hand cards and the resting cover, far to near
    o += [card(i, "L") for i in range(N)]

    # --- caption + pager
    for i, c in enumerate(CARDS):
        def op(t):
            for a, b, x, y in segs:
                if a <= t <= b:
                    f_ = (t - a) / (b - a)
                    return ease(max(0, 1 - f_ / .42)) if x == i else ease(max(0, (f_ - .58) / .42)) if y == i else 0
            return 1.0 if abs(pos(t) - i) < .01 else 0.0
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
        n = lambda t: max(0.0, 1 - abs(i - pos(t)))
        r, ra = anim("r", lambda t: (4.6 + 2.6 * n(t),), .02)
        v, a = anim("opacity", lambda t: (T["dot"] + (1 - T["dot"]) * n(t),), .006, 3)
        o.append(f'<circle cx="{W / 2 + (i - 3) * 22:g}" cy="447.5" r="{r}" fill="{c[5]}" opacity="{v}">{ra}{a}</circle>')

    names = ", ".join(c[0] for c in CARDS)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" role="img" aria-labelledby="t">'
            f'<title id="t">Tech Stack: {names}</title><defs>{"".join(defs)}</defs>'
            f'<g clip-path="url(#clip)">{"".join(o)}</g>'
            f'<rect x=".75" y=".75" width="{W - 1.5}" height="{H - 1.5}" rx="23.25" stroke="{T["border"]}" stroke-width="1.5"/></svg>\n')


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inter", required=True)
    ap.add_argument("--mono", required=True)
    a = ap.parse_args()
    inter, mono = Face(a.inter), Face(a.mono)
    for theme in THEMES:
        out = ROOT / f"assets/stack-v10-{theme}.svg"
        out.write_text(render(theme, inter, mono))
        print(out.name, out.stat().st_size // 1024, "KB")
