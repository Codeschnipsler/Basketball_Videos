"""10 s end card: blue/white stinger in -> final score + result of every Achtel -> stinger out.
ProRes 4444 with alpha.  Usage: python endcard.py ACHTEL.json OUT.mov [--still OUT.png]"""
import sys, json, math, subprocess
from PIL import Image, ImageDraw, ImageFont

argv = sys.argv[1:]
still = None
if "--still" in argv:
    j = argv.index("--still"); still = argv[j + 1]; del argv[j:j + 2]
achf, out = argv[0], argv[1]
W, H, NF = 1920, 1080, 300
LOGO = "C:/Users/volke/AppData/Local/Temp/claude/s/905600803688/scratchpad/logos/"
BLUE, DBLUE, WHITE = (0, 87, 168), (0, 48, 110), (255, 255, 255)
GREY = (150, 165, 185)
F = "C:/Windows/Fonts/bahnschrift.ttf"


def font(sz, wt="SemiBold"):
    f = ImageFont.truetype(F, sz)
    try: f.set_variation_by_name(wt)
    except Exception: pass
    return f


f_tag, f_team, f_final, f_head, f_cell, f_tot, f_sum, f_foot = (font(32), font(56), font(150, "Bold"), font(30),
    font(58, "Bold"), font(64, "Bold"), font(34), font(22))
A = json.load(open(achf, encoding="utf-8"))
S = [A["score"][str(k)] for k in range(1, 9)]
TH, TA = sum(h for h, a in S), sum(a for h, a in S)
wins_h = sum(h > a for h, a in S); wins_a = sum(a > h for h, a in S); ties = 8 - wins_h - wins_a


def logo(path, h):
    im = Image.open(path).convert("RGBA")
    return im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)


LH, LA = logo(LOGO + "ksv.png", 150), logo(LOGO + "mtg.png", 150)

BG = Image.new("RGBA", (W, H), (10, 18, 34, 255))
_d = ImageDraw.Draw(BG)
for i in range(0, 700, 3):
    a = int(90 * (1 - i / 700) ** 1.5)
    _d.line([(i, 0), (i - 350, H)], fill=BLUE + (a,), width=3)
    _d.line([(W - i, 0), (W - i + 350, H)], fill=BLUE + (a,), width=3)
BG = Image.alpha_composite(Image.new("RGBA", (W, H), (10, 18, 34, 255)), BG)

X0, LABW, CW, GAP, TOTW = 200, 280, 130, 24, 196          # 200+280+8*130+24+196 = 1740 = W-180 -> centred
X0 = (W - (LABW + 8 * CW + GAP + TOTW)) // 2
Y0, RH = 520, 112


def fade(base, layer, a):
    if a <= 0: return
    if a < 1: layer.putalpha(layer.getchannel("A").point(lambda v: int(v * a)))
    base.alpha_composite(layer)


def card(col_alpha, tot_alpha, sum_alpha):
    im = BG.copy(); d = ImageDraw.Draw(im)
    d.text((W / 2, 70), "ENDSTAND", font=f_tag, fill=(160, 190, 230), anchor="mm")
    cy = 230
    sc = f"{TH} : {TA}"
    sw = d.textlength(sc, font=f_final)
    d.text((W / 2, cy), sc, font=f_final, fill=WHITE, anchor="mm")
    d.text((W / 2 - sw / 2 - 50, cy), "Kettwig", font=f_team, fill=WHITE, anchor="rm")
    d.text((W / 2 + sw / 2 + 50, cy), "Mülheim", font=f_team, fill=WHITE, anchor="lm")
    im.alpha_composite(LH, (int(W / 2 - sw / 2 - 80 - d.textlength("Kettwig", font=f_team) - LH.width), cy - LH.height // 2))
    im.alpha_composite(LA, (int(W / 2 + sw / 2 + 80 + d.textlength("Mülheim", font=f_team)), cy - LA.height // 2))
    # table: header + 2 rows
    yh = Y0 - 50
    d.text((X0 + 20, yh), "ACHTEL", font=f_head, fill=(160, 190, 230), anchor="lm")
    for r, name in enumerate(("Kettwig", "Mülheim")):
        y = Y0 + r * (RH + 14)
        Lb = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(Lb).rounded_rectangle((X0, y, X0 + LABW - 10, y + RH), 16, fill=(255, 255, 255, 30))
        im.alpha_composite(Lb); d = ImageDraw.Draw(im)
        d.text((X0 + 24, y + RH / 2), name, font=f_team, fill=WHITE, anchor="lm")
    for k in range(8):
        a = col_alpha(k)
        if a <= 0: continue
        L = Image.new("RGBA", (W, H), (0, 0, 0, 0)); g = ImageDraw.Draw(L)
        cx = X0 + LABW + k * CW + CW / 2
        g.text((cx, yh), str(k + 1), font=f_head, fill=(160, 190, 230), anchor="mm")
        h, aw = S[k]
        for r, v in enumerate((h, aw)):
            o = aw if r == 0 else h
            y = Y0 + r * (RH + 14)
            box = (cx - CW / 2 + 6, y, cx + CW / 2 - 6, y + RH)
            if v > o:
                g.rounded_rectangle(box, 16, fill=BLUE + (255,)); fc = WHITE
            else:
                g.rounded_rectangle(box, 16, fill=(255, 255, 255, 235)); fc = DBLUE if v == o else GREY
            g.text((cx, y + RH / 2), str(v), font=f_cell, fill=fc, anchor="mm")
        fade(im, L, a)
    if tot_alpha > 0:
        L = Image.new("RGBA", (W, H), (0, 0, 0, 0)); g = ImageDraw.Draw(L)
        tx = X0 + LABW + 8 * CW + GAP
        g.text((tx + TOTW / 2, yh), "GESAMT", font=f_head, fill=(160, 190, 230), anchor="mm")
        for r, v in enumerate((TH, TA)):
            y = Y0 + r * (RH + 14)
            win = v == max(TH, TA) and TH != TA
            g.rounded_rectangle((tx, y, tx + TOTW, y + RH), 16, fill=(WHITE if win else DBLUE) + (255,),
                                outline=WHITE, width=4)
            g.text((tx + TOTW / 2, y + RH / 2), str(v), font=f_tot, fill=BLUE if win else WHITE, anchor="mm")
        fade(im, L, tot_alpha)
    if sum_alpha > 0:
        L = Image.new("RGBA", (W, H), (0, 0, 0, 0)); g = ImageDraw.Draw(L)
        parts = [f"Kettwig {wins_h}", f"Mülheim {wins_a}"] + ([f"Unentschieden {ties}"] if ties else [])
        g.text((W / 2, Y0 + 2 * RH + 14 + 90), "Achtel gewonnen:  " + "   ·   ".join(parts), font=f_sum,
               fill=WHITE, anchor="mm")
        fade(im, L, sum_alpha)
    d = ImageDraw.Draw(im)
    d.text((W / 2, H - 36), "Mülheimer TG 56er Bären · Daten: DBB Scores", font=f_foot, fill=(120, 140, 170), anchor="mm")
    return im


TIN = 24
STRIPES = [(BLUE, 0.55), (WHITE, 0.18), (DBLUE, 0.25), (WHITE, 0.08), (BLUE, 0.54)]
SL = 0.4 * W
SWITCH = 0.441
EMPTY = Image.new("RGBA", (W, H), (0, 0, 0, 0))


def ease(x): return 0.5 - 0.5 * math.cos(math.pi * min(1, max(0, x)))


def bands(im, e):
    d = ImageDraw.Draw(im)
    x = -2.0 * W + 3.4 * W * e
    for col, w in STRIPES:
        d.polygon([(x + SL, 0), (x + SL + w * W, 0), (x + w * W, H), (x, H)], fill=col + (255,))
        x += w * W
    return im


def cl(v): return min(1.0, max(0.0, v))


ZERO = (lambda k: 0, 0, 0)
FULL = (lambda k: 1, 1, 1)
cache = {}


def frame(i):
    if i < TIN:
        e = ease(i / (TIN - 1))
        return bands(card(*ZERO) if e >= SWITCH else EMPTY.copy(), e)
    if i >= NF - TIN:
        e = ease((i - (NF - TIN)) / (TIN - 1))
        return bands(card(*FULL) if e < SWITCH else EMPTY.copy(), e)
    k = i - TIN - 6                                         # columns one by one (Achtel 1..8), then total, then summary
    if k > 8 * 6 + 40:
        if "full" not in cache: cache["full"] = card(*FULL)
        return cache["full"]
    return card(lambda c: cl((k - 6 * c) / 8), cl((k - 52) / 10), cl((k - 66) / 12))


if still:
    frame(200).save(still); print("still", still); sys.exit()
enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
                        "-r", "30000/1001", "-i", "-", "-c:v", "prores_aw", "-profile:v", "4",
                        "-pix_fmt", "yuva444p10le", "-vendor", "apl0", out], stdin=subprocess.PIPE)
for i in range(NF):
    enc.stdin.write(frame(i).tobytes())
enc.stdin.close(); enc.wait(); print("done", out)
