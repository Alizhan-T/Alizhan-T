#!/usr/bin/env python3
"""Profile header: a ray-traced black hole in the cobalt cosmos (assets/header-v11-{light,dark}.svg).

    python3 scripts/header.py SPACE_DIR --bold Inter-ExtraBold.otf --mono JetBrainsMono.woff2
"""
import argparse, ctypes, io, random, subprocess, tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates
import space, stack

ROOT = Path(__file__).resolve().parent.parent
W, H, PX = 850, 300, 2.0
BX, BY, RS = 618, 148, 25.5                 # centre and Schwarzschild radius, svg units
X0, X1 = 290, 850                           # animated window
RIN, ROUT, FRAMES, LOOP = 2.05, 13.2, 36, 12.0
SS = 2


def trace():
    so = Path(tempfile.gettempdir()) / "blackhole.so"
    subprocess.run(["gcc", "-O3", "-march=native", "-ffast-math", "-fopenmp", "-shared", "-fPIC", str(ROOT / "scripts/blackhole.c"), "-o", str(so), "-lm"], check=True)
    L = ctypes.CDLL(str(so)); k = PX * SS; w, h = int(W * k), int(H * k)
    o = np.zeros((h, w, 14), np.float32); d = ctypes.c_double
    L.trace(space.fp(o), w, h, d(BX * k), d(BY * k), d(RS * k), d(34), d(np.radians(85.2)), d(np.radians(7)), d(RIN), d(ROUT))
    return o


def streaks(seed):
    """Gas pattern in (r, phi): long filaments along the orbit, periodic in phi."""
    nr, nf = 320, 1440
    q, f = np.meshgrid(np.linspace(0, 1, nr), np.arange(nf) / nf * 2 * np.pi, indexing="ij")
    P = lambda kr, kf, z: np.stack([np.cos(f) * kf + z, np.sin(f) * kf, q * kr + seed], -1)
    a = space.fbm(P(11, 1.1, 0), 5).reshape(nr, nf); b = space.fbm(P(40, 2.2, 7), 5).reshape(nr, nf); c = space.fbm(P(7, .8, 3), 3).reshape(nr, nf)
    return np.clip(.74 + 1.05 * a + .62 * b + .85 * c, .05, 2.0).astype(np.float32)


def space_ss(x):
    x = np.clip(x, 0, 1); return x * x * (3 - 2 * x)


def disc(o, tex, t):
    """Emission and opacity of all disc images at loop phase t (0..1), front to back."""
    E, Tr = np.zeros(o.shape[:2], np.float32), np.ones(o.shape[:2], np.float32)
    for c in range(3):
        r, ph, g = o[..., 3 * c], o[..., 3 * c + 1], o[..., 3 * c + 2]; m = r > 0
        if not m.any(): continue
        R, F, G = r[m], ph[m], g[m]; q = (R - RIN) / (ROUT - RIN)
        om = 9.0 * (RIN / R) ** 1.5             # Keplerian: inner gas laps the outer gas
        v = 0
        for k in (0, 1):                        # two advected phases cross-fade, so the loop has no seam
            tt = (t + k / 2) % 1; w = np.sin(np.pi * tt) ** 2
            v = v + w * map_coordinates(tex[k], [q * 319, ((F - om * (tt - .5)) % (2 * np.pi)) / (2 * np.pi) * 1440], order=1, mode="grid-wrap")
        prof = space_ss(q / .05) * space_ss((1 - q) / .75) * (RIN / R) ** 1.25
        e = v ** 1.75 * prof * np.clip(G, .3, 1.7) ** 1.0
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
    lo, hi = (space.rgb("#01030B"), space.rgb("#071C6E")) if dark else (space.rgb("#0733E6"), space.rgb("#2D5CFF"))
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
    bloom = (.42 * gaussian_filter(E, 4) + .34 * gaussian_filter(E, 14) + .9 * wide) * veil
    L = 1.05 * E + bloom
    cool = np.array([11, 63, 255]) / 255 if dark else np.array([150, 182, 255]) / 255
    body = (1 - np.exp(-(2.3 if dark else 1.5) * L))[..., None] * cool
    core = (1 - np.exp(-(1.25 if dark else 1.7) * L ** (2.3 if dark else 1.6)))[..., None] * np.array([.93, .96, 1.0])
    hide = (A * np.clip(E * 4, 0, 1))[..., None] * (.92 if dark else .35)
    return 1 - (1 - bg * (1 - hide)) * (1 - body) * (1 - core)


def lensed(sky, o):
    """Sky seen through curved space."""
    s = np.asarray(sky, np.float32) / 255; h, w = s.shape[:2]
    d = o[..., 9:12]; f = np.maximum(d[..., 2], .12)
    x = BX + d[..., 0] / f * 34 * RS; y = BY - d[..., 1] / f * 34 * RS
    tri = lambda v, n: (n - 1) - np.abs((v % (2 * (n - 1))) - (n - 1))
    X, Y = tri((x + 30) / (W + 60) * w, w), tri((y + 4) / (H + 8) * h, h)
    img = np.stack([map_coordinates(s[..., m], [Y, X], order=1) for m in range(3)], -1)
    return img


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument("space"); ap.add_argument("--bold", required=True); ap.add_argument("--mono", required=True)
    A = ap.parse_args(); D = Path(A.space); space.C = space.lib()
    bold, mono = stack.Face(A.bold), stack.Face(A.mono)
    o = trace(); cap = down(o[..., 12]); tex = (streaks(3.1), streaks(8.7))
    win = o[:, int(X0 * PX * SS):int(X1 * PX * SS)]
    fr = [tuple(down(a) for a in disc(win, tex, k / FRAMES)) for k in range(FRAMES)]
    top = np.percentile(fr[0][0][fr[0][1] > .3], 97)
    fr = [(np.clip(e / top, 0, 2.2), a) for e, a in fr]
    mean = np.zeros((int(H * PX), int(W * PX))); mean[:, int(X0 * PX):] = np.mean([e for e, _ in fr], 0)
    amean = np.zeros_like(mean); amean[:, int(X0 * PX):] = np.mean([a for _, a in fr], 0)
    wide = .55 * gaussian_filter(mean, 46) + .45 * gaussian_filter(mean, 110)
    soft_cap = gaussian_filter(cap, 1.2)
    for th in ("light", "dark"):
        T = stack.THEMES[th]; dark = th == "dark"
        lens = lensed(starfield(dark), o); void = np.array([1, 3, 11] if dark else [7, 40, 190]) / 255
        graze = space_ss((2.7 - o[..., 13]) / .8)[..., None]
        base = down(lens * (1 - graze) + void * graze)
        hole = np.array([0, 0, .008]) if dark else np.array([.006, .02, .11])
        base = base * (1 - cap[..., None]) + hole * cap[..., None]
        still = shine(base, mean, amean, dark, wide, soft_cap)
        img = Image.fromarray((np.clip(still, 0, 1) * 255 + .5).astype(np.uint8))
        out = [f'<image width="{W}" height="{H}" href="{stack.webp(img, 88)}"/>']
        rnd = random.Random(5); tw = []
        clear = lambda x, y: abs(y - BY) > 48 and np.hypot(x - BX, y - BY) > 120
        blink = lambda lo, a, b: (f'<animate attributeName="opacity" dur="{rnd.uniform(a, b):.2f}s" begin="-{rnd.uniform(0, 9):.2f}s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.5;1" '
                                  f'keySplines=".45 0 .55 1;.45 0 .55 1" values="1;{lo};1"/>')
        while len(tw) < 34:
            x, y = rnd.uniform(8, W - 8), rnd.uniform(8, H - 8)
            if clear(x, y): tw.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rnd.uniform(.5, 1):.2f}">{blink(.1, 2.6, 6)}</circle>')
        out.append(f'<g fill="#fff">{"".join(tw)}</g>')
        flare = stack.webp(Image.open(D / "flare2.png").resize((200, 200), Image.LANCZOS), 88)
        for x, y, r in ((404, 44, 17), (806, 52, 22), (446, 262, 14)):
            out.append(f'<image x="{x - r}" y="{y - r}" width="{2 * r}" height="{2 * r}" href="{flare}">{blink(.4, 4, 8)}</image>')
        # gas: opaque frames, each dissolving in over the one before it, so the flow is continuous and never pulses
        ids = []
        x_ = int(X0 * PX); bg, wd = base[:, x_:], wide[:, x_:]
        # feather the window's left edge into the still picture
        fea = space_ss(np.arange(bg.shape[1]) / (50 * PX))[None, :, None]
        for k, (e, a) in enumerate(fr):
            c = shine(bg, e, a, dark, wd, soft_cap[:, x_:]) * fea + still[:, x_:] * (1 - fea)
            f_ = Image.fromarray((np.clip(c, 0, 1) * 255 + .5).astype(np.uint8))
            ids.append(f'<image id="f{k}" x="{X0}" width="{X1 - X0}" height="{H}" href="{stack.webp(f_, 78)}"/>')
        n = FRAMES; gas = [f'<use href="#f0"/>']
        for k in range(1, n + 1):
            a, b, c = (k - 1) / n, k / n, (k + 1) / n
            keys, vals = [0, a, b, c, c, 1], [0, 0, 1, 1, 0, 0]
            if k >= n - 1: keys, vals = [0, a, b, 1], [0, 0, 1, 1]
            if k == n: keys, vals = [0, a, 1], [0, 0, 1]
            if a == 0: keys, vals = keys[1:], vals[1:]
            gas.append(f'<use href="#f{k % n}" opacity="0"><animate attributeName="opacity" dur="{LOOP:g}s" repeatCount="indefinite" keyTimes="{";".join(f"{x:.5f}" for x in keys)}" values="{";".join(map(str, vals))}"/></use>')
        out.insert(1, f'<g>{"".join(gas)}</g>')
        # type: one left edge, one baseline grid
        out.append(f'<rect width="430" height="{H}" fill="url(#s)"/>')
        out.append(f'<g fill="#fff"><path d="{bold.text("Alizhan", 58, 41, 101, track=-1.9)}"/><path d="{bold.text("Toleukhan", 58, 41, 157, track=-1.9)}"/></g>')
        soft = "#A9BEFF" if dark else "#DCE5FF"
        out.append(f'<g fill="{soft}"><path d="{mono.text("iOS & Full-Stack Engineer", 13, 44, 190, track=.2)}"/><path d="{mono.text("Software Engineering @ AITU", 13, 44, 209, track=.2)}"/></g>')
        fill, txt = ("#0B3FFF", "#fff") if dark else ("#fff", "#0B3FFF")
        out.append(f'<g transform="translate(44 229)"><rect width="184" height="32" rx="6" fill="{fill}"/><path fill="{txt}" d="{mono.text("alizhan-t.github.io", 11.6, 14, 20, track=.2)}"/><path d="M160 19.7L167.4 12.3M161.4 12.3H167.4V18.3" stroke="{txt}" stroke-width="1.6"/></g>')
        sc = "#01030B" if dark else "#0733E6"
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" role="img" aria-labelledby="t"><title id="t">Alizhan Toleukhan — iOS &amp; Full-Stack Engineer, Software Engineering @ AITU</title>'
               f'<defs>{"".join(ids)}<clipPath id="c"><rect width="{W}" height="{H}" rx="16"/></clipPath><linearGradient id="s"><stop stop-color="{sc}" stop-opacity=".85"/><stop offset=".55" stop-color="{sc}" stop-opacity=".6"/><stop offset="1" stop-color="{sc}" stop-opacity="0"/></linearGradient></defs>'
               f'<g clip-path="url(#c)">{"".join(out)}</g><rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="15.5" stroke="{T["border"]}"/></svg>\n')
        (ROOT / f"assets/header-v11-{th}.svg").write_text(svg); print(th, len(svg) // 1024, "KB")
