"""Timeline markers as EDL for Resolve (Timeline > Import > Timeline Markers from EDL), in the
colours of the marker check, so the EDL can be exported again after a correction and read in with
markimport.py: green/red = period start/end, yellow/blue = basket home/away (names start with PRÜFEN
where the basket had no marker), pink = leftover markers, purple = estimated period end (ignored).
Usage: python mkedl.py GAME [--events CSV] [--periods JSON] [--out EDL]
Default: work/events_sync.csv + work/periods.json -> output/<title> Marker.edl"""
import sys, csv, json
import game, edlmarks

argv = sys.argv[1:]
evf = game.arg(argv, "--events"); perf = game.arg(argv, "--periods"); out = game.arg(argv, "--out")
G = game.load(argv[0])
evf = evf or G.w("events_sync.csv"); perf = perf or G.w("periods.json")
out = out or G.o(f"{G.title} Marker.edl")
C = edlmarks.colours(G)
FR = game.FR
N = {p: G.frames(p) for p in G.parts}
START, acc = {}, 0
for p in G.parts:
    START[p] = acc; acc += N[p]
OFFS = G.OFFS


def tc(f):
    s, ff = divmod(int(f), 30)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}:{ff:02d}"


ev = list(csv.DictReader(open(evf, encoding="utf-8-sig"), delimiter=";"))
P = {int(k): v for k, v in json.load(open(perf)).items()}
xf = G.w("extra_marks.json")
extra = json.load(open(xf, encoding="utf-8")) if xf.exists() else []
marks = []
for part in G.parts:
    lim = N[part] / FR
    for k, p in sorted(P.items()):
        if p["video"] != part: continue
        s2, e2 = p["start"] - OFFS[part], p["end"] - OFFS[part]
        if 0 <= s2 < lim: marks.append((part, s2, C["start"], f"{k}. {G.pname} Beginn"))
        if 0 < e2 < lim:
            if p.get("end_estimated"):
                marks.append((part, e2, "Purple", f"{k}. {G.pname} Ende geschätzt - rot färben, wenn es stimmt"))
            else:
                marks.append((part, e2, C["end"], f"{k}. {G.pname} Ende"))
    for r in ev:
        if int(r["video"]) != part: continue
        tt = float(r["t_2d"])
        if 0 <= tt < lim:
            col = C["home"] if r["team"] == G.home.short else C["away"]
            marks.append((part, tt, col, ("PRÜFEN - " if r["source"] == "fehlt" else "") +
                          f"{r['team']} {r['event']} {r['score_home']}:{r['score_away']} {r['player'].strip()} "
                          f"({r['period']}. {G.pname} {r['clock']})"))
    for x in extra:
        if int(x["video"]) == part:
            marks.append((part, x["t_src"] - OFFS[part], "Pink", f"übrig ({x['why']}) - wird ignoriert"))
marks.sort(key=lambda m: START[m[0]] + m[1] * FR)
L = [f"TITLE: {G.title} Marker", "FCM: NON-DROP FRAME", ""]
for i, (part, tt, col, txt) in enumerate(marks, 1):
    f = START[part] + round(tt * FR)
    L.append(f"{i:03d}  001      V     C        {tc(f)} {tc(f + 1)} {tc(f)} {tc(f + 1)}  ")
    L.append(f" |C:ResolveColor{col} |M:{txt} |D:1")
    L.append("")
open(out, "w", encoding="utf-8", newline="").write("\r\n".join(L))
print(len(marks), "Marker ->", out)
