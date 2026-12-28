#!/usr/bin/env python3
"""Profile header: a ray-traced black hole in the cobalt cosmos (assets/header-v17-{light,dark}.svg).

    python3 scripts/header.py SPACE_DIR --bold Inter-ExtraBold.otf --mono JetBrainsMono.woff2
"""
import argparse, ctypes, io, random, subprocess, tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates
import space, stack

ROOT = Path(__file__).resolve().parent.parent
W, CARD, PX = 850, 300, 1.5
GAP, LOW = 21, 168                          # space between the two cards on GitHub; sky height of the lower card
H = CARD + GAP + LOW                        # both cards are cut from one and the same picture
BX, BY, RS = 425, 150, 45.0                 # centre and Schwarzschild radius, svg units
X0, X1 = 0, 850                           # animated window
RIN, ROUT, FRAMES, LOOP = 2.42, 12.5, 48, 11.0
INCL, ROLL, DIST = np.radians(38), np.radians(-14), 34
WIND, FALL = 2.1, .66                      # how tightly the inflow spirals; how far gas falls per loop (ln r)
SS = 2


def trace():
    so = Path(tempfile.gettempdir()) / "blackhole.so"
    subprocess.run(["gcc", "-O3", "-march=native", "-ffast-math", "-fopenmp", "-shared", "-fPIC", str(ROOT / "scripts/blackhole.c"), "-o", str(so), "-lm"], check=True)
    L = ctypes.CDLL(str(so)); k = PX * SS; w, h = int(W * k), int(H * k)
    o = np.zeros((h, w, 14), np.float32); d = ctypes.c_double
    L.trace(space.fp(o), w, h, d(BX * k), d(BY * k), d(RS * k), d(DIST), d(INCL), d(ROLL), d(RIN), d(ROUT))
    return o


def streaks(seed):
    """Gas pattern in (r, phi): long filaments along the orbit, periodic in phi."""
    nr, nf = 320, 1440
    q, f = np.meshgrid(np.linspace(0, 1, nr), np.arange(nf) / nf * 2 * np.pi, indexing="ij")
    P = lambda kr, kf, z: np.stack([np.cos(f) * kf + z, np.sin(f) * kf, q * kr + seed], -1)
    a = space.fbm(P(11, 1.1, 0), 5).reshape(nr, nf); b = space.fbm(P(40, 2.2, 7), 5).reshape(nr, nf); c = space.fbm(P(7, .8, 3), 3).reshape(nr, nf)
    return np.clip(.70 + 1.05 * a + .95 * b + .7 * c, .05, 2.0).astype(np.float32)


def space_ss(x):
    x = np.clip(x, 0, 1); return x * x * (3 - 2 * x)


def disc(o, tex, t):
    """Emission and opacity of all disc images at loop phase t (0..1), front to back."""
    E, Tr = np.zeros(o.shape[:2], np.float32), np.ones(o.shape[:2], np.float32)
    for c in range(3):
        r, ph, g = o[..., 3 * c], o[..., 3 * c + 1], o[..., 3 * c + 2]; m = r > 0
        if not m.any(): continue
        R, F, G = r[m], ph[m], g[m]; q = (R - RIN) / (ROUT - RIN)
        om = 5.2 * (RIN / R) ** 1.5             # Keplerian: inner gas laps the outer gas
        lr = np.log(R / RIN)
        arm = .5 + .5 * np.cos(3 * (F + WIND * lr) + .9 * np.sin(2.3 * lr))
        v = 0
        for k in (0, 1):                        # two advected phases cross-fade, so the loop has no seam
            tt = (t + k / 2) % 1; w = np.sin(np.pi * tt) ** 2
            src = lr + FALL * (tt - .5) * (1 + 1.4 * np.exp(-lr * 1.6))      # where this gas was: further out
            v = v + w * map_coordinates(tex[k], [np.clip(src / np.log(ROUT / RIN), 0, 1) * 319, ((F - om * (tt - .5) + WIND * src) % (2 * np.pi)) / (2 * np.pi) * 1440], order=1, mode="grid-wrap")
        v = v * (.58 + .62 * arm)
        prof = space_ss(q / .035) * space_ss((1 - q) / .8) * (RIN / R) ** 1.75
        e = v ** 2.1 * prof * np.clip(G, .3, 1.7) ** 1.0
        a = space_ss(q / .04) * (1 - np.exp(-(1.2 + 1.5 * v) * space_ss((1 - q) / .7)))
        E[m] += Tr[m] * e; Tr[m] *= 1 - a
    return E, 1 - Tr


def down(a):
    h, w = a.shape[0] // SS, a.shape[1] // SS
    return a[:h * SS, :w * SS].reshape(h, SS, w, SS, *a.shape[2:]).mean((1, 3))


def starfield(dark):
    """Plain, quiet sky: stars and a breath of depth, nothing that competes with the hole."""
    h, w = int((H + 8) * PX), int((W + 60) * PX); rng = np.random.default_rng(4)
    y, x = np.mgrid[0:h, 0:w] / PX
    n = space.fbm(np.stack([x / 260, y / 260, 0 * x], -1), 5).reshape(h, w)
    lo, hi = (space.rgb("#01030B"), space.rgb("#071C6E")) if dark else (space.rgb("#0527B4"), space.rgb("#1440D6"))
    k = np.clip(.32 + .9 * n, 0, 1)[..., None] * (.75 if dark else 1)
    img = (lo * (1 - k) + hi * k).astype(np.float32); T = np.ones((h, w), np.float32)
    cols = [np.array(c, np.float32) for c in ((1, 1, 1), (.80, .88, 1), (.66, .78, 1))]
    space.field(img, T, np.full((h, w), .6), PX, rng, 5200 if dark else 2600, .55 if dark else .5)
    space.stars(img, T, PX, rng, 420 if dark else 260, 1.0, cols)
    return Image.fromarray((np.clip(space.srgb(img), 0, 1) * 255 + .5).astype(np.uint8))


def shine(bg, E, A, dark, wide, shadow):
    """Light adds up: gas hides what is behind it, then its glow is screened over the picture.
    Cool gas is the avatar's cobalt, hot gas burns to white; the shadow swallows stray bloom."""
    veil = 1 - .90 * shadow
    bloom = (.30 * gaussian_filter(E, 3) + .22 * gaussian_filter(E, 11) + .45 * wide) * veil
    L = 1.05 * E + bloom
    cool = np.array([11, 63, 255]) / 255 if dark else np.array([74, 116, 240]) / 255
    body = (1 - np.exp(-(2.3 if dark else 1.5) * L))[..., None] * cool
    core = (1 - np.exp(-(1.15 if dark else 1.25) * L ** (2.3 if dark else 1.9)))[..., None] * (np.array([.90, .94, 1.0]) if dark else np.array([.74, .83, 1.0]) * .86)
    hide = (A * np.clip(E * 4, 0, 1))[..., None] * (.92 if dark else .06)
    return 1 - (1 - bg * (1 - hide)) * (1 - body) * (1 - core)


def lensed(sky, o):
    """Sky seen through curved space."""
    s = np.asarray(sky, np.float32) / 255; h, w = s.shape[:2]
    d = o[..., 9:12]; f = np.maximum(d[..., 2], .12)
    x = BX + d[..., 0] / f * DIST * RS; y = BY - d[..., 1] / f * DIST * RS
    tri = lambda v, n: (n - 1) - np.abs((v % (2 * (n - 1))) - (n - 1))
    X, Y = tri((x + 30) / (W + 60) * w, w), tri((y + 4) / (H + 8) * h, h)
    img = np.stack([map_coordinates(s[..., m], [Y, X], order=1) for m in range(3)], -1)
    return img


def screen(r, ph):
    """Disc-plane point -> picture, with a first-order bend for light passing the hole."""
    r = r + .55 * np.exp(-(r - 2.6) / 3)
    X, Y = r * np.cos(ph), r * np.sin(ph)
    k = DIST / (DIST + Y * np.sin(INCL)); x, y = X * k, Y * np.cos(INCL) * k
    cr, sr = np.cos(ROLL), np.sin(ROLL)
    return BX + RS * (x * cr + y * sr), BY - RS * (-x * sr + y * cr)


def infall(dark, layers=5, each=5, seed=11):
    """Stars torn into streaks. A log spiral is self-similar: turning and shrinking a whole group slides every
    streak in it down its own spiral, so five transforms move the entire swarm. The shadow hides them at the rim."""
    rnd = random.Random(seed); wind, dur = 1.9, 7.5
    cr, sr, ci = np.cos(ROLL), np.sin(ROLL), np.cos(INCL)
    plane = f"matrix({RS * cr:.3f} {RS * sr:.3f} {RS * ci * sr:.3f} {-RS * ci * cr:.3f} {BX} {BY})"
    u = np.linspace(0, 1, 15); k = 1.55 * (1 - .84 * u ** 1.5)
    keys = ";".join(stack.num(a, 4) for a in u); out = []
    for n in range(layers):
        d = {}
        for m in range(each):
            r = 4.6 + 4.6 * (m + rnd.random()) / each; ph = 2 * np.pi * (m * .618 + rnd.uniform(-.04, .04)); L = rnd.uniform(.06, .17)
            rr = r * np.exp(-np.linspace(0, L, 4)); a = ph + wind * np.log(r / rr); x, y = rr * np.cos(a), rr * np.sin(a)
            w = rnd.choice((.018, .024, .032)); d.setdefault(w, []).append(f"M{x[0]:.3f} {y[0]:.3f}C{x[1]:.3f} {y[1]:.3f} {x[2]:.3f} {y[2]:.3f} {x[3]:.3f} {y[3]:.3f}")
        T = f'dur="{dur}s" begin="-{dur * n / layers:.2f}s" repeatCount="indefinite"'
        o0, a0 = "0", f'<animate attributeName="stroke-opacity" {T} keyTimes="0;.22;.94;1" values="0;.9;.9;0"/>'
        out.append(f'<g stroke-opacity="{o0}">{a0}<g><animateTransform attributeName="transform" type="rotate" {T} keyTimes="{keys}" values="{";".join(stack.num(np.degrees(wind * np.log(k[0] / q)), 2) for q in k)}"/>'
                   f'<g><animateTransform attributeName="transform" type="scale" {T} keyTimes="{keys}" values="{";".join(stack.num(q, 4) for q in k)}"/>'
                   + "".join(f'<path stroke-width="{w}" d="{"".join(v)}"/>' for w, v in d.items()) + "</g></g></g>")
    return f'<g transform="{plane}" stroke="{"#DCE6FF" if dark else "#FFFFFF"}" stroke-linecap="round">{"".join(out)}</g>'


# ---------------------------------------------------------------- the name falls in and comes back
CYCLE, FALL_AT, BACK_AT = 25.0, 17.0, 19.8


def glyphs(face, text, size, base, track):
    """Letters as separate outlines, each centred on its own origin: [(path, x, y)]"""
    k = size / face.u; names = [face.c[ord(c)] for c in text]
    adv = [face.g[n].width * k + track for n in names]
    x, out = BX - (sum(adv) - track) / 2, []
    for n, a in zip(names, adv):
        pen = stack.SVGPathPen(face.g, ntos=lambda v: stack.num(v, 2)); h = size * .35
        face.g[n].draw(stack.TransformPen(pen, (k, 0, 0, -k, -(a - track) / 2, h)))
        if pen.getCommands():
            out.append((pen.getCommands(), x + (a - track) / 2, base - h))
        x += a
    return out


def words(face, text, size, base, track):
    """Monospaced line split into words, each centred on its own origin."""
    a = face.g[face.c[ord("i")]].width * size / face.u + track; x = BX - (len(text) * a - track) / 2; out = []; i = 0
    for w in text.split(" "):
        cx = x + (i + len(w) / 2) * a - track / 2
        out.append((face.text(w, size, 0, size * .35, "middle", track), cx, base - size * .35)); i += len(w) + 1
    return out


def journey(path, x, y, fall, back, fill, op=1):
    """One letter: rest, spiral into the centre while being stretched, arrive again along the outer spiral."""
    dx, dy = x - BX, y - BY; r0, a0 = max(np.hypot(dx, dy), .5), np.arctan2(dy, dx)
    T_IN, T_OUT = 1.55, 1.9
    def state(t):
        if fall < t < fall + T_IN:                      # tidal pull: slow start, runaway finish
            q = ((t - fall) / T_IN) ** 2.6; rr = r0 * (1 - q); w = 1.5 * np.log(1 / max(1 - q, .03)) + .9 * q
            c = (1 - q) ** .75; pull = 1 + 1.5 * np.sin(np.pi * min(q * 1.05, 1)) ** 1.2
            return rr, a0 - w, -w, c * pull, c / pull ** .75, min(1, (1 - q) * 6)
        if fall + T_IN <= t <= back:
            return 0, a0, 0, .001, .001, 0
        if back < t < back + T_OUT:                     # caught by the flow, brakes into place
            e = 1 - (1 - (t - back) / T_OUT) ** 3.4; u = 1 - e; far = 470
            rr = r0 + (far - r0) * u ** 1.15; w = 2.5 * u ** .9; pull = 1 + 1.1 * u
            c = 1 - .45 * u
            return rr, a0 + w, w, c / pull ** .5, c * pull, min(1, (t - back) / T_OUT * 4)
        return r0, a0, 0, 1, 1, 1
    ts = sorted({0, fall, back, CYCLE, *np.linspace(fall, fall + T_IN, 40), *np.linspace(back, back + T_OUT, 46)})
    st = [state(t) for t in ts]
    rows = dict(t=[(BX + a[0] * np.cos(a[1]), BY + a[0] * np.sin(a[1])) for a in st],
                b=[(np.degrees(a[1]),) for a in st], s=[(a[3], a[4]) for a in st], c=[(np.degrees(a[2] - a[1]),) for a in st], o=[(a[5] * op,) for a in st])
    def an(key, kind, tol, nd):
        v = rows[key]; keep = stack.simplify(ts, v, tol)
        f_ = lambda q: " ".join(stack.num(float(z), nd) for z in q)
        tag = f'<animateTransform attributeName="transform" type="{kind}"' if kind else '<animate attributeName="opacity"'
        return f_(v[0]), f'{tag} dur="{CYCLE:g}s" repeatCount="indefinite" keyTimes="{";".join(stack.num(ts[i] / CYCLE, 5) for i in keep)}" values="{";".join(f_(v[i]) for i in keep)}"/>'
    t0, t1 = an("t", "translate", .06, 2); b0, b1 = an("b", "rotate", .25, 1); s0, s1 = an("s", "scale", .006, 3); c0, c1 = an("c", "rotate", .25, 1); o0, o1 = an("o", None, .01, 3)
    return (f'<g transform="translate({t0})" opacity="{o0}">{t1}{o1}<g transform="rotate({b0})">{b1}<g transform="scale({s0})">{s1}<g transform="rotate({c0})">{c1}'
            f'<path fill="{fill}" d="{path}"/></g></g></g></g>')


def lettering(bold, mono):
    L = [(g, "#fff", 0) for w, b in (("Alizhan", BY - 31), ("Toleukhan", BY + 8)) for g in glyphs(bold, w, 40.5, b, -1.2)]
    L += [(g, "#B4C6FF", 1) for w, b in (("iOS & Full-Stack Engineer", BY + 29.5), ("Software Engineering @ AITU", BY + 44.5)) for g in words(mono, w, 11, b, .05)]
    far = max(np.hypot(g[1] - BX, g[2] - BY) for g, _, _ in L); out = []; rnd = random.Random(2)
    for n, (g, col, small) in enumerate(L):
        d = np.hypot(g[1] - BX, g[2] - BY) / far
        fall = FALL_AT + .95 * d + rnd.uniform(0, .10)               # the nearest letters go first
        back = BACK_AT + (.085 * n if not small else 1.15 + .07 * (n - 16)) + rnd.uniform(0, .05)
        out.append(journey(*g, fall, back, col))
    return "".join(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument("space"); ap.add_argument("--bold", required=True); ap.add_argument("--mono", required=True)
    A = ap.parse_args(); D = Path(A.space); space.C = space.lib()
    bold, mono = stack.Face(A.bold), stack.Face(A.mono)
    o = trace(); cap = down(o[..., 12]); tex = (streaks(3.1), streaks(8.7))
    win = o[:, int(X0 * PX * SS):int(X1 * PX * SS)]
    fr = [tuple(down(a) for a in disc(win, tex, k / FRAMES)) for k in range(FRAMES)]
    top = np.percentile(fr[0][0][fr[0][1] > .3], 99.2)
    fr = [(np.clip(e / top, 0, 1.6), a) for e, a in fr]
    mean = np.zeros((int(H * PX), int(W * PX))); mean[:, int(X0 * PX):] = np.mean([e for e, _ in fr], 0)
    amean = np.zeros_like(mean); amean[:, int(X0 * PX):] = np.mean([a for _, a in fr], 0)
    wide = .55 * gaussian_filter(mean, 46) + .45 * gaussian_filter(mean, 110)
    soft_cap = gaussian_filter(cap, 1.2)
    for th in ("light", "dark"):
        T = stack.THEMES[th]; dark = th == "dark"
        lens = lensed(starfield(dark), o); void = np.array([1, 3, 11] if dark else [7, 40, 190]) / 255
        graze = space_ss((3.3 - o[..., 13]) / 1.0)[..., None]
        base = down(lens * (1 - graze) + void * graze)
        hole = np.array([0, 0, .008]) if dark else np.array([.006, .02, .11])
        base = base * (1 - cap[..., None]) + hole * cap[..., None]
        out = []
        rnd = random.Random(5)
        clear = lambda x, y: np.hypot(x - BX, y - BY) > 190
        blink = lambda lo, a, b: (f'<animate attributeName="opacity" dur="{rnd.uniform(a, b):.2f}s" begin="-{rnd.uniform(0, 9):.2f}s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.5;1" '
                                  f'keySplines=".45 0 .55 1;.45 0 .55 1" values="1;{lo};1"/>')
        groups = [[] for _ in range(5)]
        while sum(map(len, groups)) < 40:
            x, y = rnd.uniform(8, W - 8), rnd.uniform(8, CARD - 8)
            if clear(x, y): rnd.choice(groups).append(f"M{x:.1f} {y:.1f}h0")
        out.append(f'<g stroke="#fff" stroke-linecap="round" stroke-width="1.6">' + "".join(f'<path d="{"".join(g)}">{blink(.15, 2.8, 6)}</path>' for g in groups if g) + "</g>")
        flare = stack.webp(Image.open(D / "flare2.png").resize((200, 200), Image.LANCZOS), 88)
        for x, y, r in ((62, 48, 18), (790, 248, 20), (132, 262, 12)):
            out.append(f'<image x="{x - r}" y="{y - r}" width="{2 * r}" height="{2 * r}" href="{flare}">{blink(.4, 4, 8)}</image>')
        # gas: opaque frames, each dissolving in over the one before it, so the flow is continuous and never pulses
        ids = []
        # the lower card sees the thin outer gas, so the exposure opens up on the way down
        lift = 1 + (.35 if dark else .30) * space_ss((np.arange(bg_h := cap.shape[0]) / PX - CARD + 30) / 90)[:, None]
        # light settles round the hole and rests towards the sides
        edge = 1 - (.30 if dark else .38) * space_ss((np.abs(np.arange(cap.shape[1]) / PX - BX) - 170) / 220)[None, :]
        x_ = int(X0 * PX); bg, wd = base[:, x_:], wide[:, x_:]
        for k, (e, a) in enumerate(fr):
            c = shine(bg, e * lift * edge, a, dark, wd * lift * edge, soft_cap[:, x_:])
            low = c[int((CARD + GAP) * PX):]
            c = c[:int(CARD * PX)]
            f_ = Image.fromarray((np.clip(c, 0, 1) * 255 + .5).astype(np.uint8))
            yy_, xx_ = np.mgrid[0:low.shape[0], 0:low.shape[1]] / PX
            calm = .62 * np.exp(-((xx_ - BX) / 170) ** 2 - ((yy_ - 22) / 52) ** 2)[..., None]
            low = low * (1 - calm * (np.array([1.28, 1.12, .62]) if dark else np.array([1.30, 1.0, .06])))      # dims towards cobalt, never grey
            t_ = space_ss((np.arange(low.shape[0]) / low.shape[0] - .10) / .90)[:, None, None]
            if dark:            # cobalt haze gathers at the horizon
                low = 1 - (1 - low) * (1 - np.array([11, 63, 255]) / 255 * .20 * t_ ** 3)
            else:               # the same blue gas gathers into a soft glow at the horizon, behind the objects
                low = low * (1 - .80 * t_ ** 1.5) + np.array([122, 156, 255]) / 255 * .80 * t_ ** 1.5
            Image.fromarray((np.clip(low, 0, 1) * 255 + .5).astype(np.uint8)).save(D / f"low-{th}-{k:02d}.png")
            ids.append(f'<image id="f{k}" x="{X0}" width="{X1 - X0}" height="{CARD}" href="{stack.webp(f_, 72)}"/>')
        out.insert(0, stack.dissolve(FRAMES, LOOP))
        out.append(infall(dark))
        # type sits in the shadow itself, the one perfectly black and still place in the picture
        out.append(f'<circle cx="{BX}" cy="{BY}" r="{RS * 2.6 * 1.028:.1f}" fill="url(#s)"/>')
        # the light ring flares as the name disappears
        a_, b_ = (FALL_AT + 1.5) / CYCLE, (BACK_AT + .5) / CYCLE
        out.append(f'<circle cx="{BX}" cy="{BY}" r="{RS * 2.72:.1f}" stroke="#DCE6FF" stroke-width="2.2" opacity="0"><animate attributeName="opacity" dur="{CYCLE:g}s" repeatCount="indefinite" keyTimes="0;{a_:.4f};{(a_ + b_) / 2:.4f};{b_:.4f};1" values="0;0;.95;0;0"/></circle>')
        out.append(lettering(bold, mono))
        out.append(f'<g transform="translate({BX - 76} {BY + 56})"><rect width="152" height="26" rx="5.5" fill="#0B3FFF"/><path fill="#fff" d="{mono.text("alizhan-t.github.io", 10.2, 10, 16.6)}"/><path d="M134 16.2L140.2 10M135.2 10H140.2V15" stroke="#fff" stroke-width="1.4"/></g>')
        sc = "#000003" if dark else "#020722"
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{CARD}" viewBox="0 0 {W} {CARD}" fill="none" role="img" aria-labelledby="t"><title id="t">Alizhan Toleukhan — iOS &amp; Full-Stack Engineer, Software Engineering @ AITU</title>'
               f'<defs>{"".join(ids)}<clipPath id="c"><rect width="{W}" height="{CARD}" rx="16"/></clipPath><radialGradient id="s"><stop offset=".965" stop-color="{sc}"/><stop offset="1" stop-color="{sc}" stop-opacity="0"/></radialGradient></defs>'
               f'<g clip-path="url(#c)">{"".join(out)}</g><rect x=".5" y=".5" width="{W - 1}" height="{CARD - 1}" rx="15.5" stroke="{"#14235C" if dark else "#3F6BFF"}"/></svg>\n')
        (ROOT / f"assets/header-v17-{th}.svg").write_text(svg); print(th, len(svg) // 1024, "KB")
