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
    e = .012; h0 = H(N); gx, gy = (H(N + [e, 0, 0]) - h0) / e, (H(N + [0, e, 0]) - h0) / e
    B = N - .22 * np.stack([gx, gy, 0 * gx], -1); B /= np.linalg.norm(B, axis=-1, keepdims=True)
    l = np.array([-.62, -.52, .58]); lit = np.clip(B @ l, 0, 1)
    k = np.clip(.4 + 2.6 * h0, 0, 1)[..., None]
    c = (rgb(cols[0]) * (1 - k) + rgb(cols[1]) * k) * (night + lit * 1.25)[..., None]
    a = np.clip((1 - np.sqrt(r2)) * n / 2, 0, 1)
    return np.dstack([srgb(c), a])


def save(name, a, q=88):
    im = Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8), "RGBA" if a.shape[2] == 4 else "RGB")
    im.save(OUT / f"{name}.png")


def dark(px):
    sun = [(-1.75, .12, -.5, .80, "#FFB27A"), (.9, .52, -.45, .62, "#8FD0FF"), (3.2, -.10, -.4, .50, "#FF9A86"), (-3.6, .35, -.4, .40, "#7FB2FF"), (2.0, .7, -.4, .3, "#C9A2FF")]
    n = nebula(px, 4.2, .60, 6.5, sun, ["#1F86D8", "#5E5BD6", "#FF7E52"], .05)
    T = 1 - n[..., 3]
    img = n[..., :3] * 1.6 + rgb("#050914") * (T[..., None] * 1.0)
    rng = np.random.default_rng(5)
    stars(img, .25 + .75 * T, px, rng, 1500, 1.0, [np.array(c) for c in ((1, 1, 1), (.75, .86, 1), (1, .88, .74))])
    img = 1 - np.exp(-img * 1.35)
    save("sky-dark", srgb(img))
    w = nebula(px * .7, 11.7, .34, 2.2, sun, ["#3E7CE0", "#8C58D8", "#E8729A"], .10, 40)
    a = np.clip(w[..., 3:] * .75, 0, 1); save("mist-dark", np.dstack([srgb(np.clip(w[..., :3] / np.maximum(w[..., 3:], 1e-3) * 1.4, 0, 1)), a]))


def light(px):
    sun = [(-1.2, .55, -.9, .62, "#FFE3C4"), (1.2, .7, -.9, .55, "#FFF6EA"), (2.6, .3, -.8, .30, "#FFD3DC"), (-2.8, .6, -.8, .28, "#DDEBFF")]
    n = nebula(px, 4.2, .60, 5.5, sun, ["#A6CDFA", "#C9C6F6", "#FFD2BA"], .66)
    w, h = n.shape[1], n.shape[0]
    y = np.linspace(0, 1, h)[:, None, None]
    sky = rgb("#C4D6F6") * (1 - y) + rgb("#F6EDEB") * y
    img = sky * (1 - n[..., 3:]) + n[..., :3] * 1.12
    T = 1 - n[..., 3]
    rng = np.random.default_rng(5)
    stars(img, .15 + .85 * T, px, rng, 420, .9, [np.array(c) for c in ((1, 1, 1), (1, .96, .86))])
    save("sky-light", srgb(np.where(img > .8, .8 + .2 * (1 - np.exp(-(img - .8) / .2)), img)))
    m = nebula(px * .7, 11.7, .34, 2.0, sun, ["#D3E2FF", "#EADCFB", "#FFE6DA"], .85, 40)
    save("mist-light", np.dstack([srgb(np.clip(m[..., :3] / np.maximum(m[..., 3:], 1e-3), 0, 1)), np.clip(m[..., 3:] * .7, 0, 1)]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("out"); ap.add_argument("--px", type=float, default=1.6)
    a = ap.parse_args(); OUT = Path(a.out); OUT.mkdir(parents=True, exist_ok=True); C = lib()
    dark(a.px); light(a.px)
    for th, tex, ring, mo, lt, night in (("dark", ["#5A2E3E", "#B5654C", "#E8B48A", "#F6E2C6", "#C98A6E"], ("#D9B48C", "#8E7FA8"), ("#5D6B88", "#C7D2E8"), 1.0, .02),
                                         ("light", ["#C98F86", "#EDBFA4", "#FBE3CC", "#FFF6EA", "#EBC9C6"], ("#E8C9A6", "#B9B2DA"), ("#9FAACB", "#EEF2FC"), 1.1, .22)):
        save(f"gas-{th}", srgb(planet_texture(720, 200, tex, 2.4)))
        b, fr = rings(520, .30, 1.28, 2.25, ring, 3.1, lt)
        save(f"ringb-{th}", b); save(f"ringf-{th}", fr); save(f"moon-{th}", moon(120, mo, 5.5, night))
