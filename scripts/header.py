#!/usr/bin/env python3
"""Profile header: a ray-traced black hole in the cobalt cosmos (assets/header-v10-{light,dark}.svg).

    python3 scripts/header.py SPACE_DIR --bold Inter-ExtraBold.otf --mono JetBrainsMono.woff2
"""
import argparse, ctypes, io, random, subprocess, tempfile
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates
import space, stack

ROOT = Path(__file__).resolve().parent.parent
W, H, PX = 850, 252, 2.0
BX, BY, RS = 652, 122, 20.5                 # centre and Schwarzschild radius, svg units
X0, X1 = 420, 850                           # animated window
RIN, ROUT, FRAMES, LOOP = 2.7, 10.0, 36, 10.0
SS = 2


def trace():
    so = Path(tempfile.gettempdir()) / "blackhole.so"
    subprocess.run(["gcc", "-O3", "-march=native", "-ffast-math", "-fopenmp", "-shared", "-fPIC", str(ROOT / "scripts/blackhole.c"), "-o", str(so), "-lm"], check=True)
    L = ctypes.CDLL(str(so)); k = PX * SS; w, h = int(W * k), int(H * k)
    o = np.zeros((h, w, 14), np.float32); d = ctypes.c_double
    L.trace(space.fp(o), w, h, d(BX * k), d(BY * k), d(RS * k), d(34), d(np.radians(80.5)), d(np.radians(11)), d(RIN), d(ROUT))
    return o


def streaks(seed):
    """Gas pattern in (r, phi): long filaments along the orbit, periodic in phi."""
    nr, nf = 320, 1440
    q, f = np.meshgrid(np.linspace(0, 1, nr), np.arange(nf) / nf * 2 * np.pi, indexing="ij")
    P = lambda kr, kf, z: np.stack([np.cos(f) * kf + z, np.sin(f) * kf, q * kr + seed], -1)
    a = space.fbm(P(16, 1.3, 0), 5).reshape(nr, nf); b = space.fbm(P(44, 2.4, 7), 5).reshape(nr, nf); c = space.fbm(P(7, .8, 3), 3).reshape(nr, nf)
    return np.clip(.62 + 1.25 * a + .75 * b + .7 * c, .02, 2.2).astype(np.float32)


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
        prof = np.clip(q * 16, 0, 1) * np.clip((1 - q) * 1.9, 0, 1) ** 1.3 * (RIN / R) ** 1.55
        e = v ** 1.35 * prof * np.clip(G, .3, 1.7) ** 2.3
        a = 1 - np.exp(-(1.1 + 1.6 * v) * np.clip(q * 14, 0, 1) * np.clip((1 - q) * 2.6, 0, 1) ** 1.4)
        E[m] += Tr[m] * e; Tr[m] *= 1 - a
    return E, 1 - Tr


def down(a):
    h, w = a.shape[0] // SS, a.shape[1] // SS
    return a[:h * SS, :w * SS].reshape(h, SS, w, SS, *a.shape[2:]).mean((1, 3))


RAMP = {"dark": [(0, "#061A8C"), (.16, "#0B3FFF"), (.42, "#5C86FF"), (.72, "#D3DFFF"), (1, "#FFFFFF")],
        "light": [(0, "#B4C6FF"), (.16, "#6E92FF"), (.40, "#0B3FFF"), (.75, "#0A2FCB"), (1, "#0A1F86")]}


def colour(L, th):
    k = [a for a, _ in RAMP[th]]; c = np.array([[int(x[i:i + 2], 16) / 255 for i in (1, 3, 5)] for _, x in RAMP[th]])
    return np.stack([np.interp(L, k, c[:, m]) for m in range(3)], -1)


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
    top = np.percentile(fr[0][0][fr[0][1] > .3], 98.5)
    mean = np.zeros((int(H * PX), int(W * PX))); mean[:, int(X0 * PX):] = np.mean([e for e, _ in fr], 0) / top
    for th in ("light", "dark"):
        T = stack.THEMES[th]; dark = th == "dark"
        sky = Image.open(D / f"head-{th}.png").convert("RGB")
        # calm the lensed gas round the hole and drop the chaotic rays that graze the photon sphere
        void = np.array([2, 4, 14]) / 255 if dark else np.array([246, 249, 255]) / 255
        lens = lensed(sky, o); yy, xx = np.mgrid[0:lens.shape[0], 0:lens.shape[1]] / (PX * SS)
        rad = np.hypot(xx - BX, yy - BY); near = np.exp(-(rad / 215) ** 6)
        calm = near * (.66 if dark else .55)
        lum = lens.max(-1); star = np.clip((lens.min(-1) - .45) * 3, 0, 1) if dark else 0 * lum
        lens = lens * (1 - (calm * (1 - star))[..., None]) + void * (calm * (1 - star))[..., None]
        graze = np.clip((2.75 - o[..., 13]) / .75, 0, 1)[..., None]
        lens = lens * (1 - graze) + void * graze
        base = down(lens)
        hole = np.array([0, 0, .012]) if dark else np.array([.016, .035, .16])
        base = base * (1 - cap[..., None]) + hole * cap[..., None]
        halo = .55 * gaussian_filter(mean, 16) + .45 * gaussian_filter(mean, 46)
        glow = np.array([11, 63, 255]) / 255
        base = base + (1 - base) * glow * np.clip(halo * 1.5, 0, 1)[..., None] * (1 - cap[..., None]) if dark else base * (1 - np.clip(halo * .8, 0, .6)[..., None] * (1 - glow) * (1 - cap[..., None]))
        img = Image.fromarray((np.clip(base, 0, 1) * 255 + .5).astype(np.uint8))
        out = [f'<image width="{W}" height="{H}" href="{stack.webp(img, 86)}"/>']
        rnd = random.Random(5); tw = []
        clear = lambda x, y: np.hypot((x - BX) / 1.5, (y - BY) * 1.5) > 125
        blink = lambda lo, a, b: (f'<animate attributeName="opacity" dur="{rnd.uniform(a, b):.2f}s" begin="-{rnd.uniform(0, 9):.2f}s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.5;1" '
                                  f'keySplines=".45 0 .55 1;.45 0 .55 1" values="1;{lo};1"/>')
        while len(tw) < 34:
            x, y = rnd.uniform(8, W - 8), rnd.uniform(8, H - 8)
            if clear(x, y): tw.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rnd.uniform(.5, 1):.2f}">{blink(.1, 2.6, 6)}</circle>')
        out.append(f'<g fill="#fff">{"".join(tw)}</g>')
        flare = stack.webp(Image.open(D / "flare2.png").resize((200, 200), Image.LANCZOS), 88)
        for x, y, r in ((452, 40, 19), (812, 34, 24), (508, 222, 17), (300, 30, 15)):
            out.append(f'<image x="{x - r}" y="{y - r}" width="{2 * r}" height="{2 * r}" href="{flare}">{blink(.4, 4, 8)}</image>')
        # gas: opaque frames, each dissolving in over the one before it, so the flow is continuous and never pulses
        ids = []
        bg = base[:, int(X0 * PX):int(X0 * PX) + fr[0][0].shape[1]]
        for k, (e, a) in enumerate(fr):
            L = 1 - np.exp(-np.clip(e / top, 0, 1.6) * 1.9); c = colour(L / .95, th)
            al = np.clip(a * ((.25 + 1.1 * L ** .6) if dark else (.10 + 1.15 * L ** .55)), 0, 1)[..., None]
            f_ = Image.fromarray((np.clip(bg * (1 - al) + c * al, 0, 1) * 255 + .5).astype(np.uint8))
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
        ink, acc = ("#FFFFFF", "#FFFFFF") if dark else ("#0A1230", "#0B3FFF")
        out.append(f'<rect width="520" height="{H}" fill="url(#s)"/>')
        a1 = bold.text("Alizhan ", 44, 0, 0, track=-1.1)
        w1 = sum(bold.g[bold.c[ord(ch)]].width for ch in "Alizhan ") * 44 / bold.u - 1.1 * 8
        out.append(f'<g transform="translate(40 104)"><path fill="{acc}" d="{a1}"/><path fill="{ink}" d="{bold.text("Toleukhan", 44, w1, 0, track=-1.1)}"/></g>')
        out.append(f'<g fill="{ink}" fill-opacity=".86"><path d="{mono.text("iOS & Full-Stack Engineer", 13, 42, 135, track=.3)}"/><path d="{mono.text("Software Engineering @ AITU", 13, 42, 155, track=.3)}"/></g>')
        out.append(f'<g transform="translate(42 178)"><rect width="184" height="31" rx="8" fill="#0B3FFF"/><path fill="#fff" d="{mono.text("alizhan-t.github.io", 11.4, 14, 19.4, track=.2)}"/><path d="M160 19.2L167.4 11.8M161.4 11.8H167.4V17.8" stroke="#fff" stroke-width="1.5"/></g>')
        sc = "#02040C" if dark else "#F7F9FF"
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" fill="none" role="img" aria-labelledby="t"><title id="t">Alizhan Toleukhan — iOS &amp; Full-Stack Engineer, Software Engineering @ AITU</title>'
               f'<defs>{"".join(ids)}<clipPath id="c"><rect width="{W}" height="{H}" rx="16"/></clipPath><linearGradient id="s"><stop stop-color="{sc}" stop-opacity=".78"/><stop offset=".6" stop-color="{sc}" stop-opacity=".55"/><stop offset="1" stop-color="{sc}" stop-opacity="0"/></linearGradient></defs>'
               f'<g clip-path="url(#c)">{"".join(out)}</g><rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="15.5" stroke="{T["border"]}"/></svg>\n')
        (ROOT / f"assets/header-v10-{th}.svg").write_text(svg); print(th, len(svg) // 1024, "KB")
