#!/usr/bin/env python3
"""Compose the Tech Stack carousel (assets/stack-v24-{light,dark}.svg).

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
W, H = 1275, 486

# name, sub, accent
CARDS = [
    ("Swift", "iOS · macOS · Metal", "#F05138"), ("TypeScript", "React · Web", "#3178C6"),
    ("Python", "FastAPI · AI", "#E0A32E"), ("Node.js", "API · Mongo", "#4C9A5B"),
    ("Docker", "DevOps", "#2496ED"), ("Bybit", "USDT payments", "#F7A600"),
]
SPRITE = [0, 1, 2, 3, 5, 6]       # object number in objects3d.py for every card
N = len(CARDS)

THEMES = {
    "light": dict(ink="#1B1B33", cross="#8C8FB5", border="#CFCFE4", shadow="#3A3A66", sh=.40, glow=.30, dot=.34, refl=.42,
                  floor=("#F6F1F3", "#E4E3F2"), mirror=.80, haze="#FFFFFF", star="#FFFFFF", glint=.95, night="#6A6FA8", dusk=.62, rim="#FFFFFF"),
    "dark": dict(ink="#F5F5F4", cross="#64748B", border="#1E293B", shadow="#000000", sh=.85, glow=.30, dot=.36, refl=.40,
                 floor=("#070A14", "#04050A"), mirror=.85, haze="#7FA8FF", star="#FFFFFF", glint=.95, night="#02030A", dusk=.94, rim="#FFD9B8"),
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
UNIT = 95.0                       # svg units per blender unit at full size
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


MARGIN = 104.0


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
    return (x(u) if x else 0), FLOOR - 30 * (1 - k), k, max(0.0, min(1.0, (2.85 - abs(u)) / .7))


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
    return [{f: Sprite(Path(folder) / f"{i}_{f:02d}.png", k, quality) for f, k in big.items()} for i in SPRITE]


# ---------------------------------------------------------------- scene
HORIZON = 304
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
    T, rnd, img = THEMES[theme], random.Random(8), lambda n: Image.open(Path(folder) / f"{n}-{theme}.png")
    d, o, fl = [], [], []
    sky = img("sky").convert("RGB")
    small = sky.resize((344, 78), Image.LANCZOS).filter(ImageFilter.GaussianBlur(2.2))
    d.append(f'<image id="sky" x="-50" y="-4" width="1375" height="312" preserveAspectRatio="none" href="{webp(sky, 82)}"/>')
    d.append(f'<image id="mist" x="-50" y="-4" width="1375" height="312" preserveAspectRatio="none" href="{webp(img("mist"), 72)}"/>')
    d.append(f'<image id="skym" x="-50" y="-4" width="1375" height="312" preserveAspectRatio="none" href="{webp(small, 80)}"/>')
    grad = lambda i, st, v=' x2="0" y2="1"': f'<linearGradient id="{i}"{v}>' + "".join(f'<stop offset="{a}" stop-color="{c}" stop-opacity="{q}"/>' for a, c, q in st) + "</linearGradient>"
    d.append(f'<clipPath id="cs"><rect width="{W}" height="{HORIZON}"/></clipPath><clipPath id="cf"><rect y="{HORIZON}" width="{W}" height="{H - HORIZON}"/></clipPath>')
    drift = sway("translate", "-24 0", "24 0", 48, 12)

    # sky, then stars that breathe on their own
    o.append(f'<g clip-path="url(#cs)"><g>{drift}<use href="#sky"/><g fill="{T["star"]}">')
    twinkle = lambda lo, a, b: (f'<animate attributeName="opacity" dur="{rnd.uniform(a, b):.2f}s" begin="-{rnd.uniform(0, 9):.2f}s" {LOOP} calcMode="spline" '
                                f'keyTimes="0;.5;1" keySplines=".45 0 .55 1;.45 0 .55 1" values="1;{lo};1"/>')
    tints = ("#FFFFFF", "#CFE0FF", "#FFE3BE")
    for k in range(30):
        o.append(f'<circle cx="{rnd.uniform(0, W):.1f}" cy="{rnd.uniform(6, 285):.1f}" r="{rnd.uniform(.6, 1.1):.2f}" fill="{tints[k % 3]}">{twinkle(.1, 2.4, 6)}</circle>')
    o.append("</g></g>")
    for k in range(3):
        d.append(f'<image id="fl{k}" x="-1" y="-1" width="2" height="2" href="{webp(Image.open(Path(folder) / f"flare{k}.png").resize((240, 240), Image.LANCZOS), 88)}"/>')
    # a spiral galaxy, tilted and very slowly turning
    d.append(f'<image id="gx" x="-1" y="-1" width="2" height="2" href="{webp(img("galaxy"), 86)}"/>')
    o.append(f'<g>{sway("translate", "168 128", "190 122", 52, 9)}<g transform="rotate(-24) scale(104 50)"><g><animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="150s" {LOOP}/><use href="#gx"/></g></g></g>')
    # nearer stars drift further than the sky behind them
    for amp, dur, off, group in ((34, 44, 12, ((84, 64, 24, 0), (268, 196, 20, 1), (470, 60, 30, 0), (640, 34, 22, 2), (850, 150, 26, 1), (1196, 70, 34, 0))),
                                 (50, 40, 12, ((330, 150, 40, 1), (742, 62, 52, 0), (1130, 190, 40, 2), (30, 214, 34, 2)))):
        o.append(f'<g>{sway("translate", f"{-amp} 0", f"{amp} 0", dur, off)}')
        for x, y, r_, c in group:
            o.append(f'<g transform="translate({x} {y}) scale({r_ * 1.15:.1f})"><use href="#fl{c}">{twinkle(.45, 3.5, 8)}</use></g>')
        for _ in range(16):
            o.append(f'<circle cx="{rnd.uniform(-20, W + 20):.1f}" cy="{rnd.uniform(6, 280):.1f}" r="{rnd.uniform(.8, 1.35):.2f}" fill="{tints[rnd.randrange(3)]}">{twinkle(.25, 3, 7)}</circle>')
        o.append("</g>")

    # nearer veil of gas moves the other way for depth
    o.append(f'<g>{sway("translate", "42 0", "-42 0", 30)}<use href="#mist"/></g>')
    d.append(grad("tr", [(0, T["star"], 0), (1, T["star"], .95)], ""))
    for x, y, dur, off in ((230, 24, 9, 4), (820, 14, 13, 6), (560, 40, 17, 11), (1090, 20, 11, 9), (60, 90, 21, 15)):
        o.append(f'<g transform="translate({x} {y}) rotate(21)"><g opacity="0"><animate attributeName="opacity" dur="{dur}s" begin="-{off}s" {LOOP} keyTimes="0;.012;.045;.07;1" values="0;1;1;0;0"/>'
                 f'<animateTransform attributeName="transform" type="translate" dur="{dur}s" begin="-{off}s" {LOOP} calcMode="spline" keyTimes="0;.07;1" keySplines=".3 0 .5 1;0 0 1 1" values="-140 0;330 0;330 0"/>'
                 f'<path d="M-150 0L0 -1.5A1.5 1.5 0 0 1 0 1.5Z" fill="url(#tr)"/></g></g>')
    # ringed gas giant: a seamless cloud texture scrolls under fixed lighting
    R = 50
    tile = R * 7.2
    d.append(f'<image id="gas" y="{-R}" width="{tile + .6:.1f}" height="{2 * R}" preserveAspectRatio="none" href="{webp(img("gas").convert("RGB").resize((720, 200), Image.LANCZOS), 82)}"/>')
    d.append(f'<clipPath id="cp"><circle r="{R}"/></clipPath>')
    d.append(f'<radialGradient id="pl" cx=".30" cy=".27" r=".86"><stop stop-color="#fff" stop-opacity=".20"/><stop offset=".30" stop-color="{T["night"]}" stop-opacity="0"/><stop offset=".62" stop-color="{T["night"]}" stop-opacity="{T["dusk"] * .55:.2f}"/><stop offset=".92" stop-color="{T["night"]}" stop-opacity="{T["dusk"]}"/></radialGradient>')
    d.append(f'<radialGradient id="pe"><stop offset=".84" stop-color="{T["night"]}" stop-opacity="0"/><stop offset="1" stop-color="{T["night"]}" stop-opacity="{T["dusk"] * .55:.2f}"/></radialGradient>')
    d.append(f'<radialGradient id="pa"><stop offset=".74" stop-color="{T["rim"]}" stop-opacity=".30"/><stop offset="1" stop-color="{T["rim"]}" stop-opacity="0"/></radialGradient>')
    d.append(grad("pr", [(0, T["rim"], .95), (.5, T["rim"], 0)], ' x2=".8" y2=".8"'))
    rb, rf = img("ringb"), img("ringf")
    rw = 2 * R * 2.25; rh = rw * rb.height / rb.width
    ring = lambda im: f'<image x="{-rw / 2:.2f}" y="{-rh / 2:.2f}" width="{rw:.2f}" height="{rh:.2f}" href="{webp(im.resize((420, round(420 * im.height / im.width)), Image.LANCZOS), 86)}"/>'
    o.append(f'<g>{sway("translate", "1128 98", "1112 105", 34, 6)}<circle r="{R * 1.26:.1f}" cx="-3" cy="-3" fill="url(#pa)"/><g transform="rotate(-17)">{ring(rb)}'
             f'<g clip-path="url(#cp)"><g><animateTransform attributeName="transform" type="translate" from="{-R - tile:.2f} 0" to="{-R:.2f} 0" dur="70s" {LOOP}/><use href="#gas"/><use href="#gas" x="{tile:.2f}"/></g></g>'
             f'<g transform="rotate(17)"><circle r="{R + .4}" fill="url(#pl)"/><circle r="{R + .4}" fill="url(#pe)"/><circle r="{R - .4}" stroke="url(#pr)" stroke-width="1.1"/></g>{ring(rf)}</g></g>')
    o.append(f'<g>{sway("translate", "352 84", "390 72", 40, 3)}<image x="-21" y="-21" width="42" height="42" href="{webp(img("moon").resize((96, 96), Image.LANCZOS), 90)}"/></g>')

    d.append(grad("hz", [(0, T["haze"], 0), (.7, T["haze"], .10 if theme == "dark" else .35), (1, T["haze"], .34 if theme == "dark" else .85)]))
    o.append(f'<rect y="{HORIZON - 78}" width="{W}" height="78" fill="url(#hz)"/></g>')

    # mirror floor: blurred, flipped sky moving in step with the real one
    a, b = T["floor"]
    d.append(grad("f0", [(0, a, 1), (1, b, 1)]) + grad("f1", [(0, a, .02), (.30, a, .34), (.60, b, .80), (1, b, .96)]))
    fl.append(f'<g clip-path="url(#cf)"><rect y="{HORIZON}" width="{W}" height="{H - HORIZON}" fill="url(#f0)"/><g opacity="{T["mirror"]}"><g>{drift}<use href="#skym" transform="translate(0 {2 * HORIZON}) scale(1 -1)"/></g></g>'
              f'<rect y="{HORIZON}" width="{W}" height="{H - HORIZON}" fill="url(#f1)"/></g>')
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
        defs.append(rg(f"g{i}", c[2], T["glow"]))
        for f, q in sprites[i].items():
            defs.append(f'<image id="o{i}_{f}" x="{q.x:.2f}" y="{q.y:.2f}" width="{q.w:.2f}" height="{q.h:.2f}" preserveAspectRatio="none" href="data:image/webp;base64,{q.data}"/>')

    # --- backdrop
    o += [sky, floor]
    for i in range(N):
        v, a = anim("opacity", lambda t: (max(0, 1 - abs(rel(i, t)) * 1.6),), .01, 3)
        o.append(f'<ellipse cx="{CX:g}" cy="216" rx="330" ry="215" fill="url(#g{i})" opacity="{v}">{a}</ellipse>'
                 f'<ellipse cx="{CX:g}" cy="352" rx="300" ry="46" fill="url(#g{i})" opacity="{v}">{a}</ellipse>')
    o.append(f'<path fill="{T["ink"]}" d="{mono.text("TECH STACK", 16.5, W / 2, 44, "middle", 3.2)}"/>')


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
    o.append(f'<rect y="350" width="{W}" height="{H - 350}" fill="url(#veil)"/>')
    o += [layer(i, z, "shadow") for z in (3, 2, 1, 0) for i in range(N)]
    for z in (3, 2, 1, 0):
        o += [layer(i, z, "solid") for i in range(N)]

    # dust catching the light in front of the stage
    rnd = random.Random(4)
    for _ in range(16):
        x, y, q, du = rnd.uniform(30, W - 30), rnd.uniform(150, 370), rnd.uniform(.8, 1.9), rnd.uniform(9, 17)
        b_, dx_ = rnd.uniform(0, 17), rnd.uniform(-34, 34)
        o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{q:.2f}" fill="{T["star"]}" opacity="0"><animate attributeName="opacity" dur="{du:.1f}s" begin="-{b_:.1f}s" {LOOP} values="0;.75;.3;.7;0"/>'
                 f'<animateTransform attributeName="transform" type="translate" dur="{du:.1f}s" begin="-{b_:.1f}s" {LOOP} from="0 0" to="{dx_:.1f} -80"/></circle>')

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
        o.append(f'<g opacity="{v}">{a}<g transform="translate({m})">{ma}<path fill="{T["ink"]}" d="{inter.text(c[0], 31, W / 2, 413, "middle", -.5)}"/>'
                 f'<path fill="{T["ink"]}" fill-opacity=".74" d="{mono.text(role, 14.6, W / 2, 436, "middle", .6)}"/></g></g>')
    for i, c in enumerate(CARDS):
        n = lambda t: max(0.0, 1 - abs(rel(i, t)))
        r, ra = anim("r", lambda t: (4.6 + 2.6 * n(t),), .02)
        v, a = anim("opacity", lambda t: (T["dot"] + (1 - T["dot"]) * n(t),), .006, 3)
        o.append(f'<circle cx="{W / 2 + (i - (N - 1) / 2) * 22:g}" cy="459" r="{r}" fill="{c[2]}" opacity="{v}">{ra}{a}</circle>')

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
        out = ROOT / f"assets/stack-v24-{theme}.svg"
        out.write_text(render(theme, sprites, a.space, inter, mono))
        print(out.name, out.stat().st_size // 1024, "KB")
