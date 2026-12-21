"""Render transparent scoreboard overlay videos (ProRes 4444 with alpha).
  python overlay.py GAME          one file per piece of the finished timeline (cut.py), i.e. per period
                                  incl. the few seconds under the cards: output/Scoreboard_<Achtel>_<k>.mov;
                                  a piece whose picture does not change is not rendered again
  python overlay.py GAME PART [--from S] [--dur S] [--out MOV]   test: along the 2D video of one part
Reads work/events_sync.csv + work/periods.json"""
import sys, csv, json, subprocess, math, hashlib
import numpy as np
from PIL import Image, ImageDraw
import game, cut

argv = sys.argv[1:]
t_from = game.arg(argv, "--from", 0.0, float)
dur = game.arg(argv, "--dur", None, float)
evf = game.arg(argv, "--events"); perf = game.arg(argv, "--periods"); out = game.arg(argv, "--out")
G = game.load(argv[0]); vno = int(argv[1]) if len(argv) > 1 else None
evf = evf or G.w("events_sync.csv"); perf = perf or G.w("periods.json")
OFFS = G.OFFS
L = G.plen
W, H, FPS = 1920, 1080, game.FR
HOME, AWAY = G.home, G.away
big, mid, sml = game.font(G, 46, "Bold"), game.font(G, 30, "SemiBold"), game.font(G, 26, "SemiBold")

# all times as seconds on the parts one after another (a period may run on into the next file)
GS, acc = {}, 0.0
for q in G.parts:
    GS[q] = acc - OFFS[q]; acc += G.len2d(q)
ev = [r for r in csv.DictReader(open(evf, encoding="utf-8-sig"), delimiter=";")]
for r in ev:
    r["t"] = GS[int(r["video"])] + float(r["t_src"]); r["period"] = int(r["period"])
ev.sort(key=lambda r: r["t"])
P = {int(k): v for k, v in json.load(open(perf)).items()}
for p in P.values():
    p["start"] += GS[p["video"]]; p["end"] += GS[p.get("end_video", p["video"])]


def secs(c):
    m, s = c.split(":"); return int(m) * 60 + int(s)


# ---- game clock anchors per Achtel -----------------------------------------
anchors = {}
for per, p in P.items():
    a = [(p["start"], L)]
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
    if t <= a[0][0]: return L
    for (t0, c0), (t1, c1) in zip(a, a[1:]):
        if t0 <= t <= t1:
            hold = (t1 - t0) - (c0 - c1)
            if c0 >= L:                   # from the jump ball: clock runs at once
                return c0 + (c1 - c0) * (t - t0) / (t1 - t0)
            if hold > 0:                      # clock stopped right after the anchor
                return c0 if t < t0 + hold else c0 - (t - t0 - hold)
            return c0 + (c1 - c0) * (t - t0) / (t1 - t0)
    t0, c0 = a[-1]
    return max(0.0, c0 - (t - t0))


def state(ts):
    """everything shown at time ts"""
    per = None
    for k, p in sorted(P.items()):
        if ts >= p["start"] - 20: per = k
    if per is None:
        per = min(P)
    p = P[per]
    sh = sa = 0
    for r in ev:                                  # latest basket so far
        if r["t"] <= ts: sh, sa = int(r["score_home"]), int(r["score_away"])
    if "score_start" in p and ts >= p["start"] - 20:      # periods not recorded count too
        sh, sa = p["score_start"]
        for r in ev:
            if r["period"] == per and r["t"] <= ts: sh, sa = int(r["score_home"]), int(r["score_away"])
    if ts < p["start"]:
        clock = game.clock_str(L)
    elif ts > p["end"] and not p.get("end_estimated"):
        clock = "0:00"
    else:
        c = math.ceil(game_clock(per, ts) - 1e-6); clock = f"{c // 60}:{c % 60:02d}"
    pop = None
    for r in ev:
        if r["t"] <= ts < r["t"] + 6:
            pop = r
    return (per, sh, sa, clock, None if pop is None else (pop["team"], pop["event"], (pop.get("note") or "").strip() or pop["player"], pop["t_src"]))


def logo(path, h):
    im = Image.open(path).convert("RGBA")
    return im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS)


def nologo(h):
    return Image.new("RGBA", (1, h), (0, 0, 0, 0))


LH = logo(HOME["logo"], 62) if HOME.get("logo") else nologo(62)
LA = logo(AWAY["logo"], 62) if AWAY.get("logo") else nologo(62)


def draw(st):
    per, sh, sa, clock, pop = st
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    x0, y0, h = 40, 36, 76
    # layout: [logo KSV  sh] [sa  MTG logo] [Achtel | clock]
    wteam = 230; wscore = 84; wper = 210
    xs = x0
    d.rounded_rectangle((xs, y0, xs + 2 * wteam + 2 * wscore + wper + 12, y0 + h), 14, fill=(18, 18, 24, 225))
    # home
    d.rectangle((xs + 8, y0 + 8, xs + wteam, y0 + h - 8), fill=HOME["color"] + (255,))
    im.alpha_composite(LH, (xs + 14, y0 + 7))
    d.text((xs + 14 + LH.width + 14, y0 + h / 2), HOME["short"], font=big, fill="white", anchor="lm")
    xs += wteam
    d.text((xs + wscore / 2, y0 + h / 2), str(sh), font=big, fill="white", anchor="mm")
    xs += wscore
    d.text((xs + wscore / 2, y0 + h / 2), str(sa), font=big, fill="white", anchor="mm")
    xs += wscore
    d.rectangle((xs, y0 + 8, xs + wteam - 8, y0 + h - 8), fill=AWAY["color"] + (255,))
    d.text((xs + 14, y0 + h / 2), AWAY["short"], font=big, fill="white", anchor="lm")
    im.alpha_composite(LA, (xs + wteam - 14 - LA.width, y0 + 7))
    xs += wteam
    d.text((xs + wper / 2, y0 + 24), f"{per}. {G.pname.upper()}", font=sml, fill=(200, 200, 210), anchor="mm")
    d.text((xs + wper / 2, y0 + 54), clock, font=mid, fill=(255, 210, 60), anchor="mm")
    if pop:
        team, evt, player, _ = pop
        pts = {"2PT": "2 PUNKTE", "3PT": "3 PUNKTE", "FT": "FREIWURF"}.get(evt, evt)
        col = HOME["color"] if team == HOME["short"] else AWAY["color"]
        lg = LH if team == HOME["short"] else LA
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


def render(out, t0, n):
    """n frames from global time t0 (s, parts one after another)"""
    enc = subprocess.Popen(game.prores_cmd(out), stdin=subprocess.PIPE)
    last, buf = None, None
    for i in range(n):
        st = state(t0 + i / FPS)
        if st != last:
            buf = draw(st).tobytes(); last = st
        enc.stdin.write(buf)
        if i % 9000 == 0 and i:
            print(f"   {i / FPS / 60:.1f} min", flush=True)
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("ffmpeg failed")


def changes(t0, n):
    """fingerprint of everything shown: the frames where the picture changes, with the new state"""
    h, last = hashlib.sha256(), None
    for i in range(n):
        st = state(t0 + i / FPS)
        if st != last:
            h.update(repr((i, st)).encode()); last = st
    return h.hexdigest()


if vno is not None:                               # test mode along one part
    out = out or G.o(f"Scoreboard_Teil{vno}.mov")
    n = int((dur if dur else G.len2d(vno) - t_from) * FPS)
    print(f"{n} frames -> {out}", flush=True)
    render(out, GS[vno] + OFFS[vno] + t_from, n)
    print("done", n, "frames"); sys.exit()

Pr = {int(k): v for k, v in json.load(open(perf)).items()}
LAY = cut.layout(G, Pr)
kf = G.w("overlay_keys.json")
keys = json.load(open(kf)) if kf.exists() else {}
style = [list(HOME.items()), list(AWAY.items()), G.font, G.pname, "ovl1"]
want, total, locked = {}, 0, []
for tl, g0, g1 in LAY["segs"]:
    name = cut.overlay_file(G, LAY, g0)
    want[name] = (g0, g1)


def put(tmp, path, name, key):
    """move the finished temp file into place; on Windows this fails while Resolve has the file open"""
    try:
        tmp.replace(path)
    except PermissionError:
        locked.append(name); return
    keys.pop("~" + name, None); keys[name] = key; json.dump(keys, open(kf, "w"), indent=1)


for name, (g0, g1) in want.items():
    t0, n = g0 / FPS, g1 - g0
    key = hashlib.sha256((changes(t0, n) + repr(style) + str(n)).encode()).hexdigest()
    path = G.o(name)
    tmp = path.with_name(path.stem + "_in_Arbeit.mov")          # an aborted run leaves no half file behind
    if path.exists() and keys.get(name) == key:
        print(f"{name}: unverändert", flush=True); continue
    if tmp.exists() and keys.get("~" + name) == key:
        print(f"{name}: schon gerendert, wird nur eingesetzt", flush=True)
        put(tmp, path, name, key); continue
    print(f"{name}: {n / FPS / 60:.1f} min rendern", flush=True)
    keys.pop(name, None); keys.pop("~" + name, None); json.dump(keys, open(kf, "w"), indent=1)
    render(tmp, t0, n); total += n
    keys["~" + name] = key; json.dump(keys, open(kf, "w"), indent=1)
    put(tmp, path, name, key)
for old in G.output.glob(f"Scoreboard_{G.pname}_*.mov"):
    base = old.name.replace("_in_Arbeit", "")
    if base not in want:
        try:
            old.unlink(); keys.pop(base, None); keys.pop("~" + base, None)
            print("entfernt (nicht mehr gebraucht):", old.name)
        except PermissionError:
            print("nicht mehr gebraucht, aber gesperrt (in Resolve geöffnet?):", old.name)
json.dump(keys, open(kf, "w"), indent=1)
if locked:
    print(f"FEHLER: {', '.join(locked)} ist in einem anderen Programm geöffnet (vermutlich DaVinci Resolve) "
          f"und kann nicht ersetzt werden.\n  Resolve schließen (oder ein anderes Projekt öffnen) und ② erneut "
          f"starten - fertig Gerendertes ({len(locked)} Datei(en) *_in_Arbeit.mov) wird dann nur eingesetzt, "
          f"nicht neu gerendert.", flush=True)
    sys.exit(1)
print(f"fertig: {total / FPS / 60:.1f} min gerendert")
