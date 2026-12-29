#!/usr/bin/env python3
"""Place the header vortex in the same cosmos: python3 scripts/header.py SPACE_DIR  (header-v7 -> header-v18)"""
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
    if not f.exists():
        sun = [(-3.0, .5, -.5, .75, "#8FD0FF"), (3.1, .35, -.45, .75, "#FFB27A"), (0, -1.1, -.4, .35, "#9C8CFF"), (1.6, .9, -.4, .4, "#FF9A86")]
        a = space.sky(theme, PX, SEED, sun, (8.4, -.10, .60), (7000, 700), 12)
        Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8)).save(f)
    return Image.open(f)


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
    for k in range(34):
        x, y = rnd.choice((rnd.uniform(12, 240), rnd.uniform(610, 838))), rnd.uniform(10, 240)
        a = (f'<animate attributeName="opacity" dur="{rnd.uniform(2.6, 6.5):.2f}s" begin="-{rnd.uniform(0, 6):.2f}s" repeatCount="indefinite" calcMode="spline" '
             'keyTimes="0;.5;1" keySplines=".45 0 .55 1;.45 0 .55 1" values=".95;.12;.95"/>')
        tw.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{rnd.uniform(.55, 1):.2f}">{a}</circle>')
    # flares and a turning galaxy, on their own parallax layer
    pic = lambda n, q, z: stack.webp(Image.open(OUT / f"{n}.png").resize((z, z), Image.LANCZOS), q)
    near = "".join(f'<image x="{x - r}" y="{y - r}" width="{2 * r}" height="{2 * r}" href="{pic(f"flare{c}", 88, 200)}">'
                   f'<animate attributeName="opacity" dur="{u}s" begin="-{u / 3:.1f}s" repeatCount="indefinite" calcMode="spline" keyTimes="0;.5;1" keySplines=".45 0 .55 1;.45 0 .55 1" values="1;.45;1"/></image>'
                   for x, y, r, c, u in ((92, 186, 34, 0, 6.2), (206, 38, 22, 1, 4.7), (668, 214, 22, 2, 5.3), (806, 92, 28, 0, 7.1)))
    near = (f'<g>{stack.sway("translate", "736 178", "754 172", 44, 5)}<g transform="rotate(-24) scale(72 34)"><g><animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="150s" repeatCount="indefinite"/>'
            f'<image x="-1" y="-1" width="2" height="2" href="{pic(f"galaxy-{th}", 86, 320)}"/></g></g></g><g>{stack.sway("translate", "-34 0", "34 0", 40, 8)}{near}</g>')
    s = sub(s, '<rect width="850" height="252" fill="url(#h_bg)"/>',
            f'<g>{stack.sway("translate", "-22 0", "22 0", 46, 8)}<image x="-30" y="-4" width="910" height="260" preserveAspectRatio="none" href="{stack.webp(sky(th), 84)}"/><g fill="#fff">{"".join(tw)}</g></g>{near}')
    old = {"light": "#F5F0E7", "dark": "#0B0F17"}[th]
    s = sub(s, f'stop-color="{old}" stop-opacity="0.90"', f'stop-color="{"#F4F3FC" if th == "light" else "#04060E"}" stop-opacity="{.86 if th == "light" else .80}"')
    s = sub(s, f'stop-color="{old}" stop-opacity="0.62"', f'stop-color="{"#F4F3FC" if th == "light" else "#04060E"}" stop-opacity="{.60 if th == "light" else .55}"')
    s = s.replace(f'stop-color="{old}" stop-opacity="0"', f'stop-color="{"#F4F3FC" if th == "light" else "#04060E"}" stop-opacity="0"')
    if th == "light":
        for a, b in (("#292524", "#2B2F6B"), ("#44403C", "#3F4379"), ("#78716C", "#6A6FA8"), ("#E4E4E7", "#FFFFFF"), ("#1C1917", "#1B1B33"), ("#D9D2C5", "#CFCFE4"), ("#D4CCC0", "#CFCFE4"), ("#B8B0A2", "#8C8FB5"), ("#FFFDF9", "#FFFFFF")):
            s = s.replace(a, b)
    # no corner marks; the vortex steps back so the sky and the name lead
    s, k = re.subn(r'<g stroke="#\w+" stroke-width="1">\s*<path d="M22 26[^>]*/>\s*<path d="M818[^>]*/>\s*</g>', "", s); assert k == 1
    s = re.sub(r'(class="r\d+"[^>]*stroke-opacity=")([\d.]+)', lambda m: f"{m[1]}{float(m[2]) * .72:.2f}", s)
    (ROOT / f"assets/header-v18-{th}.svg").write_text(s)
    print(th, len(s) // 1024, "KB")
