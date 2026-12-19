"""Render a transparent scoreboard overlay video (ProRes 4444 with alpha),
time-aligned to the 2D video of one part.
Usage: python overlay.py events_sync.csv periods.json VIDEO_NO OUT.mov [start_2d dur]"""
import sys, csv, json, subprocess, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont

evf, perf, vno, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
t_from = float(sys.argv[5]) if len(sys.argv) > 5 else 0.0
dur = float(sys.argv[6]) if len(sys.argv) > 6 else None
OFFS = {1: 70.0, 2: 0.0}
LEN2D = {1: 1670.9, 2: 1740.9}
W, H, FPS = 1920, 1080, 30000 / 1001
LOGO = "C:/Users/volke/AppData/Local/Temp/claude/s/905600803688/scratchpad/logos/"
HOME = dict(short="KSV", col=(200, 16, 46), logo=LOGO + "ksv.png")
AWAY = dict(short="MTG", col=(84, 45, 140), logo=LOGO + "mtg.png")
F = "C:/Windows/Fonts/"
fb = lambda s: ImageFont.truetype(F + "bahnschrift.ttf", s)
try:
    big = ImageFont.truetype(F + "bahnschrift.ttf", 46); big.set_variation_by_name("Bold")
    mid = ImageFont.truetype(F + "bahnschrift.ttf", 30); mid.set_variation_by_name("SemiBold")
    sml = ImageFont.truetype(F + "bahnschrift.ttf", 26); sml.set_variation_by_name("SemiBold")
except Exception:
    big, mid, sml = fb(46), fb(30), fb(26)

ev = [r for r in csv.DictReader(open(evf, encoding="utf-8-sig"), delimiter=";")]
for r in ev:
    r["t"] = float(r["t_src"]); r["period"] = int(r["period"])
P = {int(k): v for k, v in json.load(open(perf)).items()}


def secs(c):
    m, s = c.split(":"); return int(m) * 60 + int(s)


# ---- game clock anchors per Achtel -----------------------------------------
anchors = {}
for per, p in P.items():
    a = [(p["start"], 300.0)]
    clocks = [r["clock"] for r in ev if r["period"] == per]
    for r in ev:
        if r["period"] != per: continue
        c = secs(r["clock"])
        if clocks.count(r["clock"]) > 1 and r["event"] != "FT": continue   # unreliable entry
        if r["t"] > a[-1][0] and c < a[-1][1] and (r["t"] - a[-1][0]) >= (a[-1][1] - c) * 0.6:
            a.append((r["t"], float(c)))
    if not p.get("end_estimated"):
        a.append((p["end"], 0.0))
    anchors[per] = a


def game_clock(per, t):
    a = anchors[per]
    if t <= a[0][0]: return 300.0
    for (t0, c0), (t1, c1) in zip(a, a[1:]):
        if t0 <= t <= t1:
            hold = (t1 - t0) - (c0 - c1)
            if c0 >= 300.0:                   # from the jump ball: clock runs at once
                return c0 + (c1 - c0) * (t - t0) / (t1 - t0)
            if hold > 0:                      # clock stopped right after the anchor
                return c0 if t < t0 + hold else c0 - (t - t0 - hold)
            return c0 + (c1 - c0) * (t - t0) / (t1 - t0)
    t0, c0 = a[-1]
    return max(0.0, c0 - (t - t0))


def state(ts):
    """everything shown at source time ts"""
    per = None
    for k, p in sorted(P.items()):
        if p["video"] == vno and ts >= p["start"] - 20: per = k
    if per is None:
        per = min(k for k, p in P.items() if p["video"] == vno)
    p = P[per]
    sh = sa = 0
    for r in ev:
        rv = int(r["video"])
        if rv < vno or (rv == vno and r["t"] <= ts):
            sh, sa = int(r["score_home"]), int(r["score_away"])
    if ts < p["start"]:
        clock = "5:00"
    elif ts > p["end"] and not p.get("end_estimated"):
        clock = "0:00"
    else:
        c = math.ceil(game_clock(per, ts) - 1e-6); clock = f"{c // 60}:{c % 60:02d}"
    pop = None
    for r in ev:
        if r["t"] <= ts < r["t"] + 6 and r["video"] == str(vno):
            pop = r
    return (per, sh, sa, clock, None if pop is None else (pop["team"], pop["event"], (pop.get("note") or "").strip() or pop["player"], pop["t_src"]))


def logo(path, h):
    im = Image.open(path).convert("RGBA")
    return im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)


LH = logo(HOME["logo"], 62); LA = logo(AWAY["logo"], 62)


def draw(st):
    per, sh, sa, clock, pop = st
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    x0, y0, h = 40, 36, 76
    # layout: [logo KSV  sh] [sa  MTG logo] [Achtel | clock]
    wteam = 230; wscore = 84; wper = 210
    xs = x0
    d.rounded_rectangle((xs, y0, xs + 2 * wteam + 2 * wscore + wper + 12, y0 + h), 14, fill=(18, 18, 24, 225))
    # home
    d.rectangle((xs + 8, y0 + 8, xs + wteam, y0 + h - 8), fill=HOME["col"] + (255,))
    im.alpha_composite(LH, (xs + 14, y0 + 7))
    d.text((xs + 14 + LH.width + 14, y0 + h / 2), HOME["short"], font=big, fill="white", anchor="lm")
    xs += wteam
    d.text((xs + wscore / 2, y0 + h / 2), str(sh), font=big, fill="white", anchor="mm")
    xs += wscore
    d.text((xs + wscore / 2, y0 + h / 2), str(sa), font=big, fill="white", anchor="mm")
    xs += wscore
    d.rectangle((xs, y0 + 8, xs + wteam - 8, y0 + h - 8), fill=AWAY["col"] + (255,))
    d.text((xs + 14, y0 + h / 2), AWAY["short"], font=big, fill="white", anchor="lm")
    im.alpha_composite(LA, (xs + wteam - 14 - LA.width, y0 + 7))
    xs += wteam
    d.text((xs + wper / 2, y0 + 24), f"{per}. ACHTEL", font=sml, fill=(200, 200, 210), anchor="mm")
    d.text((xs + wper / 2, y0 + 54), clock, font=mid, fill=(255, 210, 60), anchor="mm")
    if pop:
        team, evt, player, _ = pop
        pts = {"2PT": "2 PUNKTE", "3PT": "3 PUNKTE", "FT": "FREIWURF"}.get(evt, evt)
        col = HOME["col"] if team == "KSV" else AWAY["col"]
        lg = LH if team == "KSV" else LA
        txt = player.strip()
        y1 = y0 + h + 10
        tw = d.textlength(txt, font=mid) + d.textlength(pts, font=sml) + 150
        d.rounded_rectangle((x0, y1, x0 + tw, y1 + 56), 12, fill=(18, 18, 24, 225))
        d.rectangle((x0, y1, x0 + 10, y1 + 56), fill=col + (255,))
        lg2 = lg.resize((round(lg.width * 44 / lg.height), 44), Image.LANCZOS)
        im.alpha_composite(lg2, (x0 + 22, y1 + 6))
        d.text((x0 + 34 + lg2.width, y1 + 28), pts, font=sml, fill=(255, 210, 60), anchor="lm")
        d.text((x0 + 50 + lg2.width + d.textlength(pts, font=sml), y1 + 28), txt, font=mid, fill="white", anchor="lm")
    return im


total = (dur if dur else LEN2D[vno] - t_from)
n = int(total * FPS)
enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
                        "-r", "30000/1001", "-i", "-", "-c:v", "prores_aw", "-profile:v", "4", "-pix_fmt", "yuva444p10le", "-vendor", "apl0", out], stdin=subprocess.PIPE)
last, buf = None, None
for i in range(n):
    ts = OFFS[vno] + t_from + i / FPS
    st = state(ts)
    if st != last:
        buf = draw(st).tobytes(); last = st
    enc.stdin.write(buf)
enc.stdin.close(); enc.wait()
print("done", n, "frames")
