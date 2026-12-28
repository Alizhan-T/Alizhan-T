#!/usr/bin/env python3
"""Render the cosmic backdrop layers for both themes: python3 scripts/space.py OUT_DIR [--px 1.6]"""
import argparse, ctypes, subprocess, tempfile
from pathlib import Path
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
SKY_W, SKY_H = 1375, 312          # svg units: 50 spare on each side for the drift


def lib():
    so = Path(tempfile.gettempdir()) / "nebula.so"
    subprocess.run(["gcc", "-O3", "-march=native", "-ffast-math", "-fopenmp", "-shared", "-fPIC", str(HERE / "nebula.c"), "-o", str(so), "-lm"], check=True)
    return ctypes.CDLL(str(so))


C = None
fp = lambda a: a.ctypes.data_as(ctypes.POINTER(ctypes.c_float))
f = ctypes.c_float


def rgb(h):
    c = np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)]) / 255
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4).astype(np.float32)


def srgb(c):
    c = np.clip(c, 0, 1)
    return np.where(c <= .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055)


def nebula(px, seed, cover, absorb, lights, pal, amb, steps=64):
    w, h = round(SKY_W * px), round(SKY_H * px)
    out = np.zeros((h, w, 4), np.float32)
    L = np.array([[x, y, z, p, *rgb(c)] for x, y, z, p, c in lights], np.float32)
    P = np.concatenate([rgb(c) for c in pal]).astype(np.float32)
    xr = 4.3
    C.nebula(fp(out), w, h, f(xr), f(xr * h / w), f(seed), f(cover), f(absorb), steps, fp(L), len(lights), fp(P), f(amb))
    return out


def fbm(p, o):
    p = np.ascontiguousarray(p.reshape(-1, 3), np.float32); r = np.zeros(len(p), np.float32)
    C.fbm_arr(fp(p), fp(r), len(p), o)
    return r


def stars(img, T, px, rng, n, gain, cols):
    """Point-spread stars, dimmed by the gas in front of them."""
    h, w = T.shape
    for _ in range(n):
        x, y, m = rng.uniform(0, w), rng.uniform(0, h), rng.pareto(1.5) * .16 + .10
        m = min(m, 2.2); s = (.42 + .22 * m ** .5) * px / 1.36; r = int(s * 5 + 2)
        x0, y0 = int(x), int(y)
        xs, ys = np.arange(max(0, x0 - r), min(w, x0 + r + 1)), np.arange(max(0, y0 - r), min(h, y0 + r + 1))
        d2 = (xs[None] - x) ** 2 + (ys[:, None] - y) ** 2
        k = np.exp(-d2 / (2 * s * s)) * m + .05 * m / (1 + d2 / (s * s) * .6) * np.exp(-d2 / (r * r * .4))
        img[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1] += (k * gain * T[y0, x0])[..., None] * cols[rng.integers(len(cols))]


def planet_texture(w, h, cols, seed):
    """Seamless gas-giant bands."""
    u, v = np.meshgrid(np.arange(w) / w * 2 * np.pi, np.linspace(-1, 1, h))
    P = lambda a, b, s: np.stack([np.cos(u) * a + s, v * b, np.sin(u) * a], -1)
    warp = fbm(P(1.1, 3.2, seed), 5).reshape(h, w)
    fine = fbm(P(3.0, 16, seed + 9), 6).reshape(h, w)
    lat = v + .10 * warp + .035 * fine
    band = .5 + .5 * np.sin(lat * 11 + 2.2 * np.sin(lat * 4.3 + seed)) + .55 * fine + .25 * warp
    t = np.clip(band, 0, 1) * (len(cols) - 1)
    c = np.array([rgb(x) for x in cols]); i = np.clip(t.astype(int), 0, len(cols) - 2); k = (t - i)[..., None]
    return c[i] * (1 - k) + c[i + 1] * k


def rings(n, tilt, r0, r1, col, seed, light):
    """Ring system seen at an angle; returns back and front halves (premultiplied-free RGBA)."""
    y, x = np.mgrid[0:int(n * tilt) + 4, 0:n].astype(np.float32)
    X = (x - n / 2) / (n / 2) * r1; Y = (y - y.shape[0] / 2) / (n / 2) * r1 / tilt
    r = np.hypot(X, Y); q = (r - r0) / (r1 - r0)
    prof = fbm(np.stack([q * 9 + seed, 0 * q, 0 * q], -1), 6).reshape(q.shape)
    a = np.clip(.62 + 1.5 * prof, .04, 1) * np.clip(q * 14, 0, 1) * np.clip((1 - q) * 9, 0, 1)
    a *= 1 - .92 * np.exp(-((q - .62) / .030) ** 2)
    shade = np.ones_like(r)                         # planet shadow falls away from the light (upper left)
    lx, ly = .80, .60
    along, across = X * lx + Y * ly, np.abs(X * ly - Y * lx)
    shade -= .88 * np.clip((1.02 - across) * 9, 0, 1) * (along > 0)
    c = rgb(col[0]) * (1 - np.clip(q, 0, 1)[..., None]) + rgb(col[1]) * np.clip(q, 0, 1)[..., None]
    img = np.dstack([srgb(c * (shade * light)[..., None]), np.clip(a, 0, 1)])
    back, front = img.copy(), img
    back[Y > 0, 3] = 0; front = front.copy(); front[Y <= 0, 3] = 0
    return back, front


def moon(n, cols, seed, night):
    y, x = (np.mgrid[0:n, 0:n] + .5) / n * 2 - 1
    r2 = x * x + y * y; z = np.sqrt(np.clip(1 - r2, 0, 1)); N = np.stack([x, y, z], -1)
    H = lambda M: fbm(M * 2.0 + seed, 5).reshape(M.shape[:2]) * .35 + .12 * np.abs(fbm(M * 4 + seed, 3).reshape(M.shape[:2]))
    rng = np.random.default_rng(6); G = []
    for _ in range(46):
        q = rng.normal(size=3); q[2] = abs(q[2]); G.append((q / np.linalg.norm(q), rng.pareto(2.2) * .05 + .05))
    def H(M, base=H):
        M_ = M / np.linalg.norm(M, axis=-1, keepdims=True); out = base(M) * .55
        for q, R in G:
            d = np.arccos(np.clip(M_ @ q, -1, 1)) / min(R, .3)
            out += min(R, .3) * (np.where(d < 1, .9 * (d * d - 1), 0) + .45 * np.exp(-((d - 1) / .22) ** 2))
        return out
    e = .012; h0 = H(N); gx, gy = (H(N + [e, 0, 0]) - h0) / e, (H(N + [0, e, 0]) - h0) / e
    B = N - .55 * np.stack([gx, gy, 0 * gx], -1); B /= np.linalg.norm(B, axis=-1, keepdims=True)
    l = np.array([-.62, -.52, .58]); lit = np.clip(B @ l, 0, 1)
    k = np.clip(.4 + 2.6 * h0, 0, 1)[..., None]
    c = (rgb(cols[0]) * (1 - k) + rgb(cols[1]) * k) * (night + lit * 1.25)[..., None]
    a = np.clip((1 - np.sqrt(r2)) * n / 2, 0, 1)
    return np.dstack([srgb(c), a])


TONE = {     # luminance -> colour: everything lives between ink, the avatar's cobalt and white
    "dark": [(0, "#02040C"), (.10, "#050C2A"), (.26, "#08218A"), (.44, "#0B3FFF"), (.66, "#6E92FF"), (.86, "#DCE6FF"), (1, "#FFFFFF")],
    "light": [(0, "#0B3FFF"), (.40, "#4F7BFF"), (.60, "#9DB7FF"), (.78, "#D6E1FF"), (.92, "#F4F7FF"), (1, "#FFFFFF")],
    "grey": [(0, "#05070F"), (.5, "#7C879F"), (1, "#FFFFFF")],
}


def tone(a, key, gain=1.0, gamma=1.0):
    L = np.clip((a[..., 0] * .30 + a[..., 1] * .52 + a[..., 2] * .18) * gain, 0, 1) ** gamma
    k = [q for q, _ in TONE[key]]; c = np.array([[int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)] for _, h in TONE[key]])
    out = np.stack([np.interp(L, k, c[:, m]) for m in range(3)], -1)
    return np.dstack([out, a[..., 3]]) if a.shape[2] == 4 else out


def save(name, a, q=88):
    th = "light" if name.endswith("light") else "dark"
    if name.startswith("sky") or name.startswith("head"):
        a = tone(a, th, *(((.90, 1.42) if name.startswith("sky") else (1.0, 1.32)) if th == "dark" else (1.06, 1.15)))
    elif name.startswith(("mist", "gas", "ring")):
        a = tone(a, th, 1.0 if th == "dark" else 1.05)
    elif name.startswith("moon"):
        a = tone(a, "grey", 1.05)
    im = Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8), "RGBA" if a.shape[2] == 4 else "RGB")
    im.save(OUT / f"{name}.png")


STAR = [np.array(c, np.float32) for c in ((1, 1, 1), (.70, .82, 1), (.82, .90, 1), (1, .90, .76), (1, .76, .55))]


def milky(w, h, px, seed, tilt, mid):
    """Galactic band: diffuse star glow cut by dark dust lanes. Returns glow, lanes, density."""
    x, y = np.meshgrid(np.arange(w) / (px * 200), np.arange(h) / (px * 200))
    P = lambda k, dz: np.stack([x * k + seed, y * k, np.full_like(x, dz)], -1)
    a, b, c = (fbm(P(k, z), o).reshape(h, w) for k, z, o in ((1.0, 0, 6), (2.3, 4, 8), (.6, 9, 4)))
    d = (y - mid + tilt * x + .35 * c) / .46
    band = np.exp(-d * d)
    core = np.exp(-((y - mid + tilt * x + .22 * a) / .20) ** 2)
    lane = np.clip((b + .55 * a) * 2.6 * core + .15 * core, 0, 1)
    glow = band * (.55 + 1.1 * np.clip(b + .25, 0, 1)) * (1 - .88 * lane)
    return glow, lane, band


def field(img, T, dens, px, rng, n, gain):
    """Thousands of faint stars, crowded where the galaxy is dense."""
    h, w = T.shape
    k = 0
    while k < n:
        m = 4 * n
        X, Y = rng.integers(1, w - 1, m), rng.integers(1, h - 1, m)
        ok = rng.random(m) < dens[Y, X]
        X, Y = X[ok][:n - k], Y[ok][:n - k]
        L = np.minimum(rng.pareto(1.45, len(X)) * .10 + .04, 1.6) * gain * T[Y, X]
        C_ = np.stack([STAR[q] for q in rng.integers(0, len(STAR), len(X))]) * L[:, None]
        np.add.at(img, (Y, X), C_)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            np.add.at(img, (Y + dy, X + dx), C_ * .26)
        k += len(X)


def crisp(img, k=.55):
    """Local contrast on the gas, so filaments read as filaments."""
    from scipy.ndimage import gaussian_filter
    L = img @ np.array([.2126, .7152, .0722])
    d = L - gaussian_filter(L, 5) + .6 * (L - gaussian_filter(L, 16))
    return np.clip(img * (1 + k * d / (L + .08))[..., None], 0, None)


def sky(theme, px, seed, sun, band=(3.1, .16, .95), counts=(9000, 900), rs=5):
    """Complete backdrop. sun: star lights inside the nebula as (x, y, z, power, colour)."""
    rng = np.random.default_rng(rs)
    if theme == "dark":
        n = nebula(px, seed, .40, 7.0, sun, ["#1C8BE0", "#5B57DC", "#FF7A4C"], .035)
        h, w = n.shape[:2]; T = np.clip(1 - n[..., 3], 0, 1)
        glow, lane, dens = milky(w, h, px, *band)
        back = rgb("#040814") * 1.0 + glow[..., None] * (rgb("#5F7FE0") * .062 + rgb("#C98BD0") * .040 * glow[..., None])
        field(back, 1 - .8 * lane, .07 + .93 * dens, px, rng, int(counts[0] * px), .62)
        img = back * T[..., None] + crisp(n[..., :3]) * 1.75
        stars(img, .3 + .7 * T, px, rng, counts[1], 1.25, STAR)
        return srgb(1 - np.exp(-img * 1.35))
    n = nebula(px, seed, .42, 5.5, [(x, y + .5, z - .4, p * .8, c) for x, y, z, p, c in sun], ["#8FBBF6", "#B9B2F2", "#FFC2A4"], .60)
    h, w = n.shape[:2]; T = np.clip(1 - n[..., 3], 0, 1)
    glow, lane, dens = milky(w, h, px, *band)
    y = np.linspace(0, 1, h)[:, None, None]
    # dawn: deep periwinkle overhead, rose, then warm light on the horizon
    stops = [(0, "#6F8FE0"), (.38, "#A3B4F2"), (.68, "#E3C8EC"), (1, "#FFE9DC")]
    back = np.stack([np.interp(y[:, 0, 0], [a for a, _ in stops], [rgb(c)[m] for _, c in stops]) for m in range(3)], -1)[:, None] * np.ones((1, w, 1))
    back = back + glow[..., None] * rgb("#FFF4EC") * .22 * (1 - y * .6)
    field(back, 1 - .6 * lane, (.10 + .90 * dens) * (1 - .55 * y[..., 0]), px, rng, int(counts[0] * px * .45), 1.1)
    img = back * T[..., None] + crisp(n[..., :3], .4) * 1.10
    stars(img, .3 + .7 * T, px, rng, counts[1] // 2, 1.1, STAR[:4])
    return srgb(np.where(img > .8, .8 + .2 * (1 - np.exp(-(img - .8) / .2)), img))


def flare(n, col):
    """Bright star as a segmented-mirror telescope records it: six long spikes, two short, soft halo."""
    y, x = (np.mgrid[0:n, 0:n] + .5) / n * 2 - 1
    r = np.hypot(x, y) + 1e-4
    I = 1.6 * np.exp(-(r / .050) ** 2) + .42 * np.exp(-r / .075) + .085 * np.exp(-r / .22)
    for a, L, k in [(q, .42, 1.5) for q in (30, 90, 150)] + [(0, .20, .9)]:
        c, s_ = np.cos(np.radians(a)), np.sin(np.radians(a))
        u, v = np.abs(x * c + y * s_), np.abs(-x * s_ + y * c)
        I += k * np.exp(-u / L * 1.7) * np.exp(-(v / (.015 + .012 * np.exp(-u * 9))) ** 2) * (.80 + .20 * np.cos(u * 70))
    I *= np.clip((1 - r) * 4, 0, 1)
    a = 1 - np.exp(-I * 1.8)
    k = np.clip(I, 0, 1)[..., None] ** .6
    return np.dstack([srgb(rgb(col) * (1 - k) + k), a])


def galaxy(n, theme):
    """Face-on barred spiral; the SVG tilts and spins it."""
    y, x = (np.mgrid[0:n, 0:n] + .5) / n * 2 - 1
    r, t = np.hypot(x, y) + 1e-4, np.arctan2(y, x)
    P = lambda k, z: np.stack([x * k, y * k, np.full_like(x, z)], -1)
    w, f_ = fbm(P(3, 1), 5).reshape(n, n), fbm(P(9, 5), 7).reshape(n, n)
    ph = 2 * (t + 3.3 * np.log(r + .06) + .9 * w)
    arm = (.5 + .5 * np.cos(ph)) ** 2.4; dust = (.5 + .5 * np.cos(ph + .85)) ** 5
    disk = np.exp(-r / .30) * np.clip((1 - r) * 3, 0, 1)
    blue = disk * (.10 + 1.9 * arm * (1 + 2.2 * f_)) * np.clip(r / .12, 0, 1)
    core = 1.9 * np.exp(-(r / .085) ** 1.15) + .30 * np.exp(-r / .17)
    img = np.clip(blue, 0, None)[..., None] * (rgb("#7FB0FF") * 1.7) + core[..., None] * rgb("#DCE6FF")
    img *= (1 - .72 * dust * np.clip(r / .1, 0, 1) * (r < .8))[..., None]
    rng = np.random.default_rng(2); m = 1500
    R, A = rng.exponential(.27, m), rng.uniform(0, 7, m)
    X, Y = ((R * np.cos(A) + 1) * n / 2).astype(int), ((R * np.sin(A) + 1) * n / 2).astype(int)
    ok = (R < .95) & (X > 0) & (X < n) & (Y > 0) & (Y < n); X, Y = X[ok], Y[ok]
    pink = rgb("#8FB0FF"); hot = rgb("#BFD8FF")
    np.add.at(img, (Y, X), (np.where(rng.random(len(X))[:, None] < .25, pink, hot) * (arm[Y, X] * rng.pareto(2, len(X)) * .8)[:, None]))
    img = 1 - np.exp(-img * 2.1)
    a = img.max(-1); c = img / np.maximum(a, 1e-3)[..., None]
    if theme == "light":
        c = c * .35 + .65
    return np.dstack([srgb(c), a])


SUNS = [(-1.75, .12, -.5, .85, "#FFB27A"), (.9, .52, -.45, .70, "#8FD0FF"), (3.2, -.10, -.4, .55, "#FF9A86"), (-3.6, .35, -.4, .45, "#7FB2FF"), (2.0, .7, -.4, .3, "#C9A2FF")]


def mist(theme, px):
    pal, amb, gain = (["#3E7CE0", "#8C58D8", "#E8729A"], .10, 1.4) if theme == "dark" else (["#D3E2FF", "#EADCFB", "#FFE6DA"], .85, 1)
    w = nebula(px * .7, 11.7, .30, 2.0, SUNS, pal, amb, 40)
    save(f"mist-{theme}", np.dstack([srgb(np.clip(w[..., :3] / np.maximum(w[..., 3:], 1e-3) * gain, 0, 1)), np.clip(w[..., 3:] * .6, 0, 1)]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("--px", type=float, default=2.0)
    a = ap.parse_args(); OUT = Path(a.out); OUT.mkdir(parents=True, exist_ok=True); C = lib()
    for th in ("dark", "light"):
        save(f"sky-{th}", sky(th, a.px, 4.2, SUNS)); mist(th, a.px)
        save(f"galaxy-{th}", galaxy(420, th))
    for k, c in enumerate(("#7FA2FF", "#C9D6FF", "#FFFFFF")):
        save(f"flare{k}", flare(300, c))
    for th, tex, ring, mo, lt, night in (("dark", ["#5A2E3E", "#B5654C", "#E8B48A", "#F6E2C6", "#C98A6E"], ("#D9B48C", "#8E7FA8"), ("#5D6B88", "#C7D2E8"), 1.0, .02),
                                         ("light", ["#C98F86", "#EDBFA4", "#FBE3CC", "#FFF6EA", "#EBC9C6"], ("#E8C9A6", "#B9B2DA"), ("#9FAACB", "#EEF2FC"), 1.1, .22)):
        save(f"gas-{th}", srgb(planet_texture(720, 200, tex, 2.4)))
        b, fr = rings(520, .30, 1.28, 2.25, ring, 3.1, lt)
        save(f"ringb-{th}", b); save(f"ringf-{th}", fr); save(f"moon-{th}", moon(200, mo, 5.5, night))
