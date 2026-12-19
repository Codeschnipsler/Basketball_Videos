"""10 s insert after an Achtel: blue/white stinger in -> "in diesem Achtel" card -> stinger out.
Stats are for that Achtel only (not cumulative). ProRes 4444 with alpha.
Usage: python statcard.py ACHTEL.json ROSTER.json PBP.csv PERIOD OUT.mov [--still OUT.png]
ACHTEL.json: {"score": {"1": [home, away]}, "players": {"1": [[no, "m:ss", pts], ...]}}
Fouls are counted from PBP.csv (event FOUL) for that Achtel."""
import sys, csv, json, math, subprocess
from PIL import Image, ImageDraw, ImageFont

argv = sys.argv[1:]
still = None
if "--still" in argv:
    j = argv.index("--still"); still = argv[j + 1]; del argv[j:j + 2]
achf, rosterf, pbp, per, out = argv[0], argv[1], argv[2], int(argv[3]), argv[4]
W, H, NF = 1920, 1080, 300
LOGO = "C:/Users/volke/AppData/Local/Temp/claude/s/905600803688/scratchpad/logos/"
BLUE, DBLUE, WHITE = (0, 87, 168), (0, 48, 110), (255, 255, 255)
F = "C:/Windows/Fonts/bahnschrift.ttf"


def font(sz, wt="SemiBold"):
    f = ImageFont.truetype(F, sz)
    try: f.set_variation_by_name(wt)
    except Exception: pass
    return f


f_tag, f_title, f_score, f_no, f_name, f_val, f_unit, f_foot = (font(30), font(56, "Bold"), font(96, "Bold"),
    font(54, "Bold"), font(50), font(54, "Bold"), font(26), font(22))

A = json.load(open(achf, encoding="utf-8"))
roster = json.load(open(rosterf, encoding="utf-8"))["MTG"]
sh, sa = A["score"][str(per)]
fouls = {}
for r in csv.DictReader(open(pbp, encoding="utf-8-sig")):
    if r["period"] == str(per) and r["team"] == "MTG" and r["event"] == "FOUL":
        no = r["player"].split()[0].lstrip("#"); fouls[no] = fouls.get(no, 0) + 1
players = A["players"][str(per)]


def logo(path, h):
    im = Image.open(path).convert("RGBA")
    return im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)


LH, LA = logo(LOGO + "ksv.png", 120), logo(LOGO + "mtg.png", 120)

# background (static)
BG = Image.new("RGBA", (W, H), (10, 18, 34, 255))
_d = ImageDraw.Draw(BG)
for i in range(0, 700, 3):                                   # diagonal blue glow from both sides
    a = int(90 * (1 - i / 700) ** 1.5)
    _d.line([(i, 0), (i - 350, H)], fill=BLUE + (a,), width=3)
    _d.line([(W - i, 0), (W - i + 350, H)], fill=BLUE + (a,), width=3)
BG = Image.alpha_composite(Image.new("RGBA", (W, H), (10, 18, 34, 255)), BG)


def card(row_alpha):
    im = BG.copy(); d = ImageDraw.Draw(im)
    d.text((W / 2, 70), "IN DIESEM ACHTEL", font=f_tag, fill=(160, 190, 230), anchor="mm")
    d.text((W / 2, 125), f"{per}. ACHTEL", font=f_title, fill=WHITE, anchor="mm")
    cy = 255
    tw = d.textlength("Kettwig", font=f_name)
    d.text((W // 2 - 190, cy), "Kettwig", font=f_name, fill=WHITE, anchor="rm")
    d.text((W // 2 + 190, cy), "Mülheim", font=f_name, fill=WHITE, anchor="lm")
    im.alpha_composite(LH, (int(W // 2 - 220 - tw - LH.width), cy - 60))
    im.alpha_composite(LA, (int(W // 2 + 220 + d.textlength("Mülheim", font=f_name)), cy - 60))
    d.text((W / 2, cy), f"{sh} : {sa}", font=f_score, fill=WHITE, anchor="mm")
    # player rows: MTG line-up of this Achtel
    x0, x1, y0, rh = 260, W - 260, 400, 128
    for i, (no, mins, pts) in enumerate(sorted(players, key=lambda p: -p[2])):
        a = row_alpha(i)
        if a <= 0: continue
        y = y0 + i * (rh + 18)
        L = Image.new("RGBA", (W, H), (0, 0, 0, 0)); g = ImageDraw.Draw(L)
        g.rounded_rectangle((x0, y, x1, y + rh), 18, fill=(255, 255, 255, 235))
        g.rounded_rectangle((x0, y, x0 + 130, y + rh), 18, fill=BLUE + (255,))
        g.rectangle((x0 + 100, y, x0 + 130, y + rh), fill=BLUE + (255,))
        g.text((x0 + 65, y + rh / 2), no, font=f_no, fill=WHITE, anchor="mm")
        name = roster.get(no, "").split()[0] if roster.get(no) else ""
        g.text((x0 + 170, y + rh / 2), name, font=f_name, fill=DBLUE, anchor="lm")
        nf = fouls.get(no, 0)
        vals = [(mins.split(":")[0] if mins.endswith(":00") else mins, "Minuten"),
                (str(pts), "Punkt" if pts == 1 else "Punkte"),
                (str(nf), "Foul" if nf == 1 else "Fouls")]
        for j, (v, u) in enumerate(vals):
            cx = x0 + 760 + j * 230
            g.text((cx, y + 52), v, font=f_val, fill=DBLUE if v != "0" else (150, 165, 185), anchor="mm")
            g.text((cx, y + 98), u, font=f_unit, fill=(90, 110, 140), anchor="mm")
        if a < 1: L.putalpha(L.getchannel("A").point(lambda v: int(v * a)))
        im.alpha_composite(L)
    d.text((W / 2, H - 36), "Mülheimer TG 56er Bären · Daten: DBB Scores", font=f_foot, fill=(120, 140, 170), anchor="mm")
    return im


# ---- stinger: blue / white / blue diagonal bands --------------------------------------
TIN = 24
STRIPES = [(BLUE, 0.55), (WHITE, 0.18), (DBLUE, 0.25), (WHITE, 0.08), (BLUE, 0.54)]   # total 1.6 W
SL = 0.4 * W


def ease(x): return 0.5 - 0.5 * math.cos(math.pi * min(1, max(0, x)))


def bands(im, e):
    d = ImageDraw.Draw(im)
    x = -2.0 * W + 3.4 * W * e
    for col, w in STRIPES:
        d.polygon([(x + SL, 0), (x + SL + w * W, 0), (x + w * W, H), (x, H)], fill=col + (255,))
        x += w * W
    return im


SWITCH = 0.441
EMPTY = Image.new("RGBA", (W, H), (0, 0, 0, 0))
cache = {}


def frame(i):
    if i < TIN:
        e = ease(i / (TIN - 1))
        return bands(card(lambda r: 0) if e >= SWITCH else EMPTY.copy(), e)
    if i >= NF - TIN:
        e = ease((i - (NF - TIN)) / (TIN - 1))
        return bands(card(lambda r: 1) if e < SWITCH else EMPTY.copy(), e)
    k = i - TIN
    if k > 4 * 4 + 10:
        if "full" not in cache: cache["full"] = card(lambda r: 1)
        return cache["full"]
    return card(lambda r: min(1.0, max(0.0, (k - 4 * r) / 10)))


if still:
    frame(150).save(still); print("still", still); sys.exit()
enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
                        "-r", "30000/1001", "-i", "-", "-c:v", "prores_aw", "-profile:v", "4",
                        "-pix_fmt", "yuva444p10le", "-vendor", "apl0", out], stdin=subprocess.PIPE)
for i in range(NF):
    enc.stdin.write(frame(i).tobytes())
enc.stdin.close(); enc.wait(); print("done", out)
