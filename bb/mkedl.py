"""Timeline markers as EDL for Resolve (Timeline > Import > Timeline Markers from EDL) for the
finished, cut timeline (positions from cut.py), in the colours of the marker check, so the EDL can be exported again after a correction and read in with
markimport.py: green/red = period start/end, yellow/blue = basket home/away (names start with PRÜFEN
where the basket had no marker), pink = leftover markers, purple = estimated period end (ignored).
Usage: python mkedl.py GAME [--events CSV] [--periods JSON] [--out EDL]
Default: work/events_sync.csv + work/periods.json -> output/<title> 2 Final Kontroll-Marker.edl"""
import sys, csv, json
import game, edlmarks, cut

argv = sys.argv[1:]
evf = game.arg(argv, "--events"); perf = game.arg(argv, "--periods"); out = game.arg(argv, "--out")
G = game.load(argv[0])
evf = evf or G.w("events_sync.csv"); perf = perf or G.w("periods.json")
out = out or G.o(f"{G.title} 2 Final Kontroll-Marker.edl")
C = edlmarks.colours(G)
FR = game.FR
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
LAY = cut.layout(G, P)
S = LAY["S"]
marks = []                                         # (timeline frame, colour, text)


def add(part, ts, col, txt):
    tl = cut.g2tl(LAY, cut.gframe(G, S, part, ts))
    if tl is not None: marks.append((tl, col, txt))


for k, p in sorted(P.items()):
    add(p["video"], p["start"], C["start"], f"{k}. {G.pname} Beginn")
    ev_ = p.get("end_video", p["video"])
    if p.get("end_estimated"):
        add(ev_, p["end"], "Purple", f"{k}. {G.pname} Ende geschätzt - rot färben, wenn es stimmt")
    else:
        add(ev_, p["end"], C["end"], f"{k}. {G.pname} Ende")
for r in ev:
    col = C["home"] if r["team"] == G.home.short else C["away"]
    add(int(r["video"]), float(r["t_src"]), col, ("PRÜFEN - " if r["source"] == "fehlt" else "") +
        f"{r['team']} {r['event']} {r['score_home']}:{r['score_away']} {r['player'].strip()} "
        f"({r['period']}. {G.pname} {r['clock']})")
for x in extra:
    add(int(x["video"]), float(x["t_src"]), "Pink", f"übrig ({x['why']}) - wird ignoriert")
marks.sort(key=lambda m: m[0])
L = [f"TITLE: {cut.title(G)} Kontroll-Marker", "FCM: NON-DROP FRAME", ""]
for i, (f, col, txt) in enumerate(marks, 1):
    L.append(f"{i:03d}  001      V     C        {tc(f)} {tc(f + 1)} {tc(f)} {tc(f + 1)}  ")
    L.append(f" |C:ResolveColor{col} |M:{txt} |D:1")
    L.append("")
open(out, "w", encoding="utf-8", newline="").write("\r\n".join(L))
print(len(marks), "Marker ->", out)
