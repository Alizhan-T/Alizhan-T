#!/usr/bin/env python3
"""Profile header: a black hole hanging in the nebula, behind the name (assets/header-v19-{light,dark}.svg).

Photon paths are traced through curved space (blackhole.c), so the disc arches over the shadow and the
nebula itself bends around it. Gas flows as opaque frames dissolving into one another.

    python3 scripts/header.py SPACE_DIR --bold Inter-ExtraBold.otf --mono JetBrainsMono.woff2
"""
import argparse, ctypes, random, subprocess, tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates
import space, stack

ROOT = Path(__file__).resolve().parent.parent
W, H, PX, SS = 850, 296, 1.8, 2
BX, BY, RS = 425, 102, 22.0                 # centre and Schwarzschild radius, svg units
WIN = (96, 0, 754, 214)                     # animated window
RIN, ROUT, FRAMES, LOOP, DIST = 2.15, 12.5, 36, 12.0, 34
INCL, ROLL = np.radians(82.5), np.radians(9)


def trace():
    so = Path(tempfile.gettempdir()) / "blackhole.so"
    subprocess.run(["gcc", "-O3", "-march=native", "-ffast-math", "-fopenmp", "-shared", "-fPIC", str(ROOT / "scripts/blackhole.c"), "-o", str(so), "-lm"], check=True)
    L = ctypes.CDLL(str(so)); k = PX * SS; w, h = int(W * k), int(H * k)
    o = np.zeros((h, w, 14), np.float32); d = ctypes.c_double
    L.trace(space.fp(o), w, h, d(BX * k), d(BY * k), d(RS * k), d(DIST), d(INCL), d(ROLL), d(RIN), d(ROUT))
    return o


def ss(x):
    x = np.clip(x, 0, 1); return x * x * (3 - 2 * x)


def streaks(seed):
    """Gas pattern in (r, phi): soft filaments along the orbit, periodic in phi."""
    nr, nf = 320, 1440
    q, f = np.meshgrid(np.linspace(0, 1, nr), np.arange(nf) / nf * 2 * np.pi, indexing="ij")
    P = lambda kr, kf, z: np.stack([np.cos(f) * kf + z, np.sin(f) * kf, q * kr + seed], -1)
    a, b, c = (space.fbm(P(*k), n).reshape(nr, nf) for k, n in (((11, 1.1, 0), 5), ((40, 2.2, 7), 5), ((7, .8, 3), 3)))
    return np.clip(.74 + 1.05 * a + .70 * b + .85 * c, .05, 2.0).astype(np.float32)


def disc(o, tex, t):
    """Emission and opacity of every image of the disc at loop phase t, front to back."""
    E, Tr = np.zeros(o.shape[:2], np.float32), np.ones(o.shape[:2], np.float32)
    for c in range(3):
        r, ph, g = o[..., 3 * c], o[..., 3 * c + 1], o[..., 3 * c + 2]; m = r > 0
        if not m.any(): continue
        R, F, G = r[m], ph[m], g[m]; q = (R - RIN) / (ROUT - RIN); om = 8.0 * (RIN / R) ** 1.5; v = 0
        for k in (0, 1):                        # two advected phases cross-fade, so the loop has no seam
            tt = (t + k / 2) % 1
            v = v + np.sin(np.pi * tt) ** 2 * map_coordinates(tex[k], [q * 319, ((F - om * (tt - .5)) % (2 * np.pi)) / (2 * np.pi) * 1440], order=1, mode="grid-wrap")
        e = v ** 1.75 * ss(q / .05) * ss((1 - q) / .78) * (RIN / R) ** 1.3 * np.clip(G, .3, 1.7)
        a = ss(q / .04) * (1 - np.exp(-(1.2 + 1.5 * v) * ss((1 - q) / .7)))
        E[m] += Tr[m] * e; Tr[m] *= 1 - a
    return E, 1 - Tr


def down(a):
    h, w = a.shape[0] // SS, a.shape[1] // SS
    return a[:h * SS, :w * SS].reshape(h, SS, w, SS, *a.shape[2:]).mean((1, 3))


def lensed(sky, o):
    """The nebula as seen through curved space."""
    s = np.asarray(sky, np.float32) / 255; h, w = s.shape[:2]; d = o[..., 9:12]; f = np.maximum(d[..., 2], .12)
    x, y = BX + d[..., 0] / f * DIST * RS, BY - d[..., 1] / f * DIST * RS
    # full bending next to the hole, easing back to the untouched nebula further out
    yy, xx = np.mgrid[0:d.shape[0], 0:d.shape[1]].astype(np.float32) / (PX * SS)
    k = np.exp(-(np.hypot(xx - BX, yy - BY) / 118) ** 4)
    x, y = xx + (x - xx) * k, yy + (y - yy) * k
    tri = lambda v, n: (n - 1) - np.abs((v % (2 * (n - 1))) - (n - 1))
    X, Y = tri((x + 30) / (W + 60) * w, w), tri((y + 4) / (H + 8) * h, h)
    return np.stack([map_coordinates(s[..., m], [Y, X], order=1) for m in range(3)], -1)


hexa = lambda c: np.array([int(c[i:i + 2], 16) for i in (1, 3, 5)]) / 255
HEAT = {"dark": [(0, "#2A1466"), (.14, "#8E2F9E"), (.34, "#F0605E"), (.58, "#FFB070"), (.80, "#FFE6C4"), (1, "#FFFFFF")],
        "light": [(0, "#8A63D8"), (.16, "#C873D0"), (.36, "#FF8A80"), (.58, "#FFC08C"), (.80, "#FFEBD2"), (1, "#FFFFFF")]}


def shine(bg, E, A, th, wide, shadow):
    """Gas hides what is behind it, then its light is screened on top, coloured by heat from the nebula's palette."""
    bloom = (.40 * gaussian_filter(E, 4) + .30 * gaussian_filter(E, 13) + .75 * wide) * (1 - .92 * shadow)
    L = 1.05 * E + bloom; g = 1 - np.exp(-1.75 * L)
    k = [a for a, _ in HEAT[th]]; c = np.array([hexa(x) for _, x in HEAT[th]])
    col = np.stack([np.interp(g, k, c[:, m]) for m in range(3)], -1)
    hide = (A * np.clip(E * 4, 0, 1))[..., None] * (.92 if th == "dark" else .75)
    return 1 - (1 - bg * (1 - hide)) * (1 - col * np.clip(g * 1.25, 0, 1)[..., None])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__); ap.add_argument("space"); ap.add_argument("--bold", required=True); ap.add_argument("--mono", required=True)
    A = ap.parse_args(); D = Path(A.space); space.C = space.lib(); bold, mono = stack.Face(A.bold), stack.Face(A.mono)
    o = trace(); cap = gaussian_filter(down(o[..., 12]), 1.0); tex = (streaks(3.1), streaks(8.7))
    fr = [tuple(down(a) for a in disc(o, tex, k / FRAMES)) for k in range(FRAMES)]
    top = np.percentile(fr[0][0][fr[0][1] > .3], 97.5); fr = [(np.clip(e / top, 0, 2.0), a) for e, a in fr]
    mean, amean = np.mean([e for e, _ in fr], 0), np.mean([a for _, a in fr], 0)
    wide = .6 * gaussian_filter(mean, 40) + .4 * gaussian_filter(mean, 95)
    yy, xx = np.mgrid[0:cap.shape[0], 0:cap.shape[1]] / PX
    x0, y0, x1, y1 = (int(v * PX) for v in WIN)
    fea = (ss((xx - WIN[0]) / 46) * ss((WIN[2] - xx) / 46) * ss((WIN[3] - yy) / 36))[..., None]
    pic = lambda n, q, z: stack.webp(Image.open(D / f"{n}.png").resize((z, z), Image.LANCZOS), q)
    img = lambda a: Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8))
    for th in ("light", "dark"):
        T = stack.THEMES[th]; dark = th == "dark"
        void = hexa("#02030A") if dark else hexa("#0B0A26")
        lens = lensed(Image.open(D / f"head-{th}.png").convert("RGB"), o)
        graze = ss((2.7 - o[..., 13]) / .8)[..., None]
        base = down(lens * (1 - graze) + void * graze)
        # the hole drinks the light around it: a pocket of dusk that lets the disc glow
        r2 = ((xx - BX) / 235) ** 2 + ((yy - BY + 6) / 100) ** 2
        dusk = (np.exp(-r2 ** 1.25) * (.72 if dark else .80))[..., None]
        base = base * (1 - dusk) + base * (hexa("#0A0820") if dark else hexa("#2B2370")) * 1.15 * dusk
        base = base * (1 - cap[..., None]) + void * cap[..., None]
        still = shine(base, mean, amean, th, wide, cap)
        ids = []
        for k, (e, a) in enumerate(fr):
            c = shine(base, e, a, th, wide, cap) * fea + still * (1 - fea)
            ids.append(f'<image id="f{k}" x="{WIN[0]}" y="{WIN[1]}" width="{WIN[2] - WIN[0]}" height="{WIN[3] - WIN[1]}" preserveAspectRatio="none" href="{stack.webp(img(c[y0:y1, x0:x1]), 74)}"/>')
        out = [f'<image width="{W}" height="{H}" preserveAspectRatio="none" href="{stack.webp(img(still), 86)}"/>', stack.dissolve(FRAMES, LOOP)]
        rnd = random.Random(5)
        blink = lambda lo, a, b: (f'<animate attributeName="opacity" dur="{rnd.uniform(a, b):.2f}s" begin="-{rnd.uniform(0, 9):.2f}s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.5;1" '
                                  f'keySplines=".45 0 .55 1;.45 0 .55 1" values="1;{lo};1"/>')
        clear = lambda x, y: ((x - BX) / 300) ** 2 + ((y - BY) / 100) ** 2 > 1 and not (190 < x < 660 and y > 170)
        for g in range(5):
            pts = []
            while len(pts) < 8:
                x, y = rnd.uniform(8, W - 8), rnd.uniform(8, H - 8)
                if clear(x, y): pts.append(f"M{x:.1f} {y:.1f}h0")
            out.append(f'<path stroke="#fff" stroke-linecap="round" stroke-width="{1.3 + .15 * g:.2f}" d="{"".join(pts)}">{blink(.12, 2.6, 6)}</path>')
        out.append(f'<g>{stack.sway("translate", "744 224", "760 218", 44, 5)}<g transform="rotate(-24) scale(74 35)"><g><animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="150s" repeatCount="indefinite"/>'
                   f'<image x="-1" y="-1" width="2" height="2" href="{pic(f"galaxy-{th}", 86, 320)}"/></g></g></g>')
        out.append(f'<g>{stack.sway("translate", "-16 0", "16 0", 40, 8)}' + "".join(
            f'<image x="{x - r}" y="{y - r}" width="{2 * r}" height="{2 * r}" href="{pic(f"flare{c}", 88, 200)}">{blink(.45, 4, 8)}</image>'
            for x, y, r, c in ((92, 226, 34, 0), (74, 52, 22, 1), (790, 60, 28, 0), (640, 262, 18, 2))) + "</g>")
        ink, sub, sc = ("#FFFFFF", "#D3DAF0", "#05060F") if dark else ("#1B1B33", "#3A3D72", "#F6F1FB")
        out.append(f'<ellipse cx="{BX}" cy="222" rx="330" ry="62" fill="url(#s)"/>')
        w1 = sum(bold.g[bold.c[ord(ch)]].width for ch in "Alizhan ") * 46 / bold.u - 1.1 * 8
        tot = w1 + sum(bold.g[bold.c[ord(ch)]].width for ch in "Toleukhan") * 46 / bold.u - 1.1 * 8
        out.append(f'<g transform="translate({BX - tot / 2:.1f} 211)"><path fill="{"#fff" if dark else "#0B4AA8"}" d="{bold.text("Alizhan", 46, 0, 0, track=-1.1)}"/><path fill="{ink}" d="{bold.text("Toleukhan", 46, w1, 0, track=-1.1)}"/></g>')
        out.append(f'<path fill="{sub}" d="{mono.text("iOS & Full-Stack Engineer · Software Engineering @ AITU", 12.4, BX, 236, "middle", .3)}"/>')
        bf, bt, bs = ("#0D1226", "#7CC4FF", "#2A3560") if dark else ("#FFFFFF", "#0B4AA8", "#CFCFE4")
        out.append(f'<g transform="translate({BX - 88} 252)"><rect x=".5" y=".5" width="176" height="29" rx="8.5" fill="{bf}" stroke="{bs}"/><path fill="{bt}" d="{mono.text("alizhan-t.github.io", 11, 15, 18.8, track=.1)}"/><path d="M152 18.6L159 11.6M153.2 11.6H159V17.4" stroke="{bt}" stroke-width="1.5"/></g>')
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" role="img" aria-labelledby="t"><title id="t">Alizhan Toleukhan — iOS &amp; Full-Stack Engineer, Software Engineering @ AITU</title>'
               f'<defs>{"".join(ids)}<clipPath id="c"><rect width="{W}" height="{H}" rx="16"/></clipPath><radialGradient id="s"><stop stop-color="{sc}" stop-opacity="{.66 if dark else .70}"/><stop offset=".55" stop-color="{sc}" stop-opacity="{.42 if dark else .44}"/><stop offset="1" stop-color="{sc}" stop-opacity="0"/></radialGradient></defs>'
               f'<g clip-path="url(#c)">{"".join(out)}</g><rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="15.5" stroke="{T["border"]}"/></svg>\n')
        (ROOT / f"assets/header-v19-{th}.svg").write_text(svg); print(th, len(svg) // 1024, "KB")
