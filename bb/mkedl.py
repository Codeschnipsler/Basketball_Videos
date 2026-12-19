"""Timeline markers as EDL for Resolve (Timeline > Import > Timeline Markers from EDL).
Usage: python mkedl.py events_sync.csv periods.json OUT.edl"""
import sys, csv, json

evf, perf, out = sys.argv[1:4]
FR = 30000 / 1001
OFFS = {1: 70.0, 2: 0.0}
N = {1: 50076, 2: 52174}
START = {1: 0, 2: N[1]}


def tc(f):
    s, ff = divmod(int(f), 30)
    m, s = divmod(s, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}:{ff:02d}"


ev = list(csv.DictReader(open(evf, encoding="utf-8-sig"), delimiter=";"))
P = {int(k): v for k, v in json.load(open(perf)).items()}
marks = []
for part in (1, 2):
    lim = N[part] / FR
    for k, p in sorted(P.items()):
        if p["video"] != part: continue
        s2, e2 = p["start"] - OFFS[part], p["end"] - OFFS[part]
        if 0 < s2 < lim: marks.append((part, s2, "Green", f"{k}. Achtel Beginn"))
        if 0 < e2 < lim and not p.get("end_estimated"): marks.append((part, e2, "Red", f"{k}. Achtel Ende - Pause"))
    for r in ev:
        if int(r["video"]) != part: continue
        tt = float(r["t_2d"])
        if 0 < tt < lim:
            col = {"scoreboard": "Blue", "manuell": "Cyan"}.get(r["source"], "Yellow")
            marks.append((part, tt, col, f"{r['team']} {r['event']} {r['score_home']}:{r['score_away']} {r['player'].strip()} "
                                         f"(A{r['period']} {r['clock']}, {r['source']})"))
marks.sort(key=lambda m: START[m[0]] + m[1] * FR)
L = ["TITLE: Kettwig MTG Marker", "FCM: NON-DROP FRAME", ""]
for i, (part, tt, col, txt) in enumerate(marks, 1):
    f = START[part] + round(tt * FR)
    L.append(f"{i:03d}  001      V     C        {tc(f)} {tc(f + 1)} {tc(f)} {tc(f + 1)}  ")
    L.append(f" |C:ResolveColor{col} |M:{txt} |D:1")
    L.append("")
open(out, "w", encoding="utf-8", newline="").write("\r\n".join(L))
print(len(marks), "markers ->", out)
