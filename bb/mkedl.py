"""Timeline markers as EDL for Resolve (Timeline > Import > Timeline Markers from EDL).
Usage: python mkedl.py GAME [--events CSV] [--periods JSON] [--out EDL] [--periods-only]
Default: work/events_sync.csv + work/periods.json -> output/<title> Marker.edl
Colours: green/red = period start/end, blue = scoreboard, cyan = manual, yellow = model (check!)"""
import sys, csv, json
import game

argv = sys.argv[1:]
evf = game.arg(argv, "--events"); perf = game.arg(argv, "--periods"); out = game.arg(argv, "--out")
ponly = "--periods-only" in argv          # first check: only the period boundaries (also estimated ones)
G = game.load(argv[0])
evf = evf or G.w("events_sync.csv"); perf = perf or G.w("periods.json")
out = out or G.o(f"{G.title} Marker.edl")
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
marks = []
for part in G.parts:
    lim = N[part] / FR
    for k, p in sorted(P.items()):
        if p["video"] != part: continue
        s2, e2 = p["start"] - OFFS[part], p["end"] - OFFS[part]
        if 0 < s2 < lim: marks.append((part, s2, "Green", f"{k}. {G.pname} Beginn"))
        if 0 < e2 < lim and (ponly or not p.get("end_estimated")):
            marks.append((part, e2, "Red", f"{k}. {G.pname} Ende" + (" (geschätzt)" if p.get("end_estimated") else " - Pause")))
    for r in ([] if ponly else ev):
        if int(r["video"]) != part: continue
        tt = float(r["t_2d"])
        if 0 < tt < lim:
            col = {"scoreboard": "Blue", "manuell": "Cyan"}.get(r["source"], "Yellow")
            marks.append((part, tt, col, f"{r['team']} {r['event']} {r['score_home']}:{r['score_away']} {r['player'].strip()} "
                                         f"(A{r['period']} {r['clock']}, {r['source']})"))
marks.sort(key=lambda m: START[m[0]] + m[1] * FR)
L = [f"TITLE: {G.title} Marker", "FCM: NON-DROP FRAME", ""]
for i, (part, tt, col, txt) in enumerate(marks, 1):
    f = START[part] + round(tt * FR)
    L.append(f"{i:03d}  001      V     C        {tc(f)} {tc(f + 1)} {tc(f)} {tc(f + 1)}  ")
    L.append(f" |C:ResolveColor{col} |M:{txt} |D:1")
    L.append("")
open(out, "w", encoding="utf-8", newline="").write("\r\n".join(L))
print(len(marks), "markers ->", out)
