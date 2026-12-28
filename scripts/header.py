#!/usr/bin/env python3
"""Place the header vortex in the same cosmos: python3 scripts/header.py SPACE_DIR  (header-v7 -> header-v8)"""
import random, re, sys
from pathlib import Path
import numpy as np
from PIL import Image
import space, stack

ROOT, OUT = Path(__file__).resolve().parent.parent, Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
space.C = space.lib(); space.SKY_W, space.SKY_H = 910, 260
PX, SEED = 2.0, 21.3


def sky(theme):
    f = OUT / f"head-{theme}.png"
    if f.exists():
        return Image.open(f)
    rng = np.random.default_rng(12)
    if theme == "dark":
        sun = [(-3.0, .5, -.5, .75, "#8FD0FF"), (3.1, .35, -.45, .75, "#FFB27A"), (0, -1.1, -.4, .35, "#9C8CFF"), (1.6, .9, -.4, .4, "#FF9A86")]
        n = space.nebula(PX, SEED, .60, 6.5, sun, ["#1F86D8", "#5E5BD6", "#FF7E52"], .05)
        T = 1 - n[..., 3]; img = n[..., :3] * 1.35 + space.rgb("#050914") * T[..., None]
        space.stars(img, .25 + .75 * T, PX, rng, 900, 1.0, [np.array(c) for c in ((1, 1, 1), (.75, .86, 1), (1, .88, .74))])
        img = 1 - np.exp(-img * 1.35)
    else:
        sun = [(-3.0, .8, -.9, .6, "#DDEBFF"), (3.0, .8, -.9, .62, "#FFE3C4"), (0, 1.2, -.9, .5, "#FFF6EA")]
        n = space.nebula(PX, SEED, .60, 5.5, sun, ["#A6CDFA", "#C9C6F6", "#FFD2BA"], .66)
        y = np.linspace(0, 1, n.shape[0])[:, None, None]
        img = (space.rgb("#C4D6F6") * (1 - y) + space.rgb("#F6EDEB") * y) * (1 - n[..., 3:]) + n[..., :3] * 1.12
        img = np.where(img > .8, .8 + .2 * (1 - np.exp(-(img - .8) / .2)), img)
    im = Image.fromarray((np.clip(space.srgb(img), 0, 1) * 255 + .5).astype(np.uint8)); im.save(f)
    return im


def sub(s, a, b, n=1):
    assert s.count(a) >= 1, a
    return s.replace(a, b) if n == 0 else s.replace(a, b, n)


for th in ("light", "dark"):
    s = (ROOT / f"assets/header-v7-{th}.svg").read_text()
    T = stack.THEMES[th]
    # the sky replaces the paper; the old edge fades and halo painted paper colour over the vortex
    for i in ("h_halo", "h_fade", "h_edge"):
        s = sub(s, f'<rect width="850" height="252" fill="url(#{i})"/>', "")
    rnd, tw = random.Random(3), []
    for k in range(22):
        x, y = rnd.choice((rnd.uniform(12, 240), rnd.uniform(610, 838))), rnd.uniform(10, 240)
        a = (f'<animate attributeName="opacity" dur="{rnd.uniform(2.6, 6.5):.2f}s" begin="-{rnd.uniform(0, 6):.2f}s" repeatCount="indefinite" calcMode="spline" '
             'keyTimes="0;.5;1" keySplines=".45 0 .55 1;.45 0 .55 1" values=".95;.12;.95"/>')
        r = rnd.uniform(4.5, 7.5); q = r * .07
        tw.append(f'<path transform="translate({x:.1f} {y:.1f})" d="M0 {-r:.1f}Q{q:.2f} {-q:.2f} {r:.1f} 0Q{q:.2f} {q:.2f} 0 {r:.1f}Q{-q:.2f} {q:.2f} {-r:.1f} 0Q{-q:.2f} {-q:.2f} 0 {-r:.1f}Z">{a}</path>'
                  if k % 4 == 0 else f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rnd.uniform(.55, 1):.2f}">{a}</circle>')
    s = sub(s, '<rect width="850" height="252" fill="url(#h_bg)"/>',
            f'<g>{stack.sway("translate", "-22 0", "22 0", 46, 8)}<image x="-30" y="-4" width="910" height="260" preserveAspectRatio="none" href="{stack.webp(sky(th), 84)}"/><g fill="#fff">{"".join(tw)}</g></g>')
    old = {"light": "#F5F0E7", "dark": "#0B0F17"}[th]
    s = sub(s, f'stop-color="{old}" stop-opacity="0.90"', f'stop-color="{"#F4F3FC" if th == "light" else "#04060E"}" stop-opacity="{.86 if th == "light" else .80}"')
    s = sub(s, f'stop-color="{old}" stop-opacity="0.62"', f'stop-color="{"#F4F3FC" if th == "light" else "#04060E"}" stop-opacity="{.60 if th == "light" else .55}"')
    s = s.replace(f'stop-color="{old}" stop-opacity="0"', f'stop-color="{"#F4F3FC" if th == "light" else "#04060E"}" stop-opacity="0"')
    if th == "light":
        for a, b in (("#292524", "#2B2F6B"), ("#44403C", "#3F4379"), ("#78716C", "#6A6FA8"), ("#E4E4E7", "#FFFFFF"), ("#1C1917", "#1B1B33"), ("#D9D2C5", "#CFCFE4"), ("#D4CCC0", "#CFCFE4"), ("#B8B0A2", "#8C8FB5"), ("#FFFDF9", "#FFFFFF")):
            s = s.replace(a, b)
    (ROOT / f"assets/header-v8-{th}.svg").write_text(s)
    print(th, len(s) // 1024, "KB")
