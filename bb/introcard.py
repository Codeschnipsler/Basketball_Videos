"""6 s intro card before the tip-off: both logos, team names, date; opaque from the first frame,
then the stinger reveals the tip-off. ProRes 4444 with alpha.
Usage: python introcard.py GAME [--out MOV] [--still PNG]
Default output: output/Statistik/Intro.mov"""
import sys, math, subprocess
from PIL import Image, ImageDraw
import game, cut

argv = sys.argv[1:]
still = game.arg(argv, "--still"); out = game.arg(argv, "--out")
G = game.load(argv[0])
out = out or G.o("Statistik/Intro.mov")
W, H, NF = 1920, 1080, cut.NI
BLUE, DBLUE, WHITE = G.theme["primary"], G.theme["dark"], (255, 255, 255)


def font(sz, wt="SemiBold"):
    return game.font(G, sz, wt)


f_tag, f_team, f_vs, f_full, f_foot = font(34), font(72, "Bold"), font(64, "Bold"), font(30), font(22)


def logo(path, h):
    im = Image.open(path).convert("RGBA")
    return im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)


def nologo(h):
    return Image.new("RGBA", (1, h), (0, 0, 0, 0))


LS = 300
LH = logo(G.home.logo, LS) if G.home.get("logo") else nologo(LS)
LA = logo(G.away.logo, LS) if G.away.get("logo") else nologo(LS)

BG = Image.new("RGBA", (W, H), (10, 18, 34, 255))
_d = ImageDraw.Draw(BG)
for i in range(0, 700, 3):
    a = int(90 * (1 - i / 700) ** 1.5)
    _d.line([(i, 0), (i - 350, H)], fill=BLUE + (a,), width=3)
    _d.line([(W - i, 0), (W - i + 350, H)], fill=BLUE + (a,), width=3)
BG = Image.alpha_composite(Image.new("RGBA", (W, H), (10, 18, 34, 255)), BG)


def ease(x): return 0.5 - 0.5 * math.cos(math.pi * min(1, max(0, x)))


def card(a):
    """a: 0..1 - logos slide in from the sides"""
    im = BG.copy(); d = ImageDraw.Draw(im)
    tag = " · ".join(x for x in (G.cfg.get("event", ""), G.date) if x)
    if tag:
        d.text((W / 2, 110), tag.upper(), font=f_tag, fill=(160, 190, 230), anchor="mm")
    cy = 470
    for t, lg, side in ((G.home, LH, -1), (G.away, LA, 1)):
        cx = W / 2 + side * 520 + side * (1 - a) * 300
        L = Image.new("RGBA", (W, H), (0, 0, 0, 0)); g = ImageDraw.Draw(L)
        L.alpha_composite(lg, (int(cx - lg.width / 2), int(cy - LS / 2)))
        g.rounded_rectangle((cx - 300, cy + LS / 2 + 40, cx + 300, cy + LS / 2 + 44), 2, fill=t["color"] + (255,))
        g.text((cx, cy + LS / 2 + 110), t.name, font=f_team, fill=WHITE, anchor="mm")
        full = t.get("full", "")
        if full and full != t.name:
            g.text((cx, cy + LS / 2 + 180), full, font=f_full, fill=(160, 190, 230), anchor="mm")
        if a < 1: L.putalpha(L.getchannel("A").point(lambda v: int(v * a)))
        im.alpha_composite(L)
    d.text((W / 2, cy), "VS", font=f_vs, fill=WHITE, anchor="mm")
    d.text((W / 2, H - 36), G.footer, font=f_foot, fill=(120, 140, 170), anchor="mm")
    return im


TIN = cut.TIN
STRIPES = [(BLUE, 0.55), (WHITE, 0.18), (DBLUE, 0.25), (WHITE, 0.08), (BLUE, 0.54)]
SL = 0.4 * W
SWITCH = 0.441
EMPTY = Image.new("RGBA", (W, H), (0, 0, 0, 0))


def bands(im, e):
    d = ImageDraw.Draw(im)
    x = -2.0 * W + 3.4 * W * e
    for col, w in STRIPES:
        d.polygon([(x + SL, 0), (x + SL + w * W, 0), (x + w * W, H), (x, H)], fill=col + (255,))
        x += w * W
    return im


cache = {}


def frame(i):
    if i >= NF - TIN:
        e = ease((i - (NF - TIN)) / (TIN - 1))
        if "full" not in cache: cache["full"] = card(1)
        return bands(cache["full"].copy() if e < SWITCH else EMPTY.copy(), e)
    a = ease(i / 30)
    if a >= 1:
        if "full" not in cache: cache["full"] = card(1)
        return cache["full"]
    return card(a)


if still:
    frame(100).save(still); print("still", still); sys.exit()
enc = subprocess.Popen(game.prores_cmd(out), stdin=subprocess.PIPE)
for i in range(NF):
    enc.stdin.write(frame(i).tobytes())
enc.stdin.close()
if enc.wait() != 0:
    sys.exit("ffmpeg failed")
print("done", out)
