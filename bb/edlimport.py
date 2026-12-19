"""Read a (corrected) marker EDL exported from Resolve and update event times and
Achtel boundaries.
  Resolve: right-click timeline in Media Pool > Timelines > Export > Timeline Markers to EDL
Markers are identified by their name, not by position:
  "<k>. Achtel Beginn" / "<k>. Achtel Ende ..."   -> Achtel boundaries
  "... <home>:<away> ..."  (the score after the basket) -> that basket
Markers that are missing keep their old time; extra markers are reported and ignored.
Usage: python edlimport.py MARKERS.edl events_sync.csv periods.json OUTDIR"""
import sys, re, csv, json

edl, evf, perf, outd = sys.argv[1:5]
FR = 30000 / 1001
OFFS = {1: 70.0, 2: 0.0}
N = {1: 50076, 2: 52174}


def frames(tc):
    h, m, s, f = map(int, re.split("[:;]", tc))
    return (h * 3600 + m * 60 + s) * 30 + f


raw = open(edl, "rb").read()
try: txt = raw.decode("utf-8-sig")
except UnicodeDecodeError: txt = raw.decode("cp1252")
marks, last = [], None
for line in txt.splitlines():
    m = re.match(r"^\d+\s+\S+\s+\S+\s+\S+\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", line)
    if m: last = frames(m.group(3)); continue
    m = re.search(r"\|M:(.*?)\s*\|D:", line)
    if m and last is not None:
        marks.append((last, m.group(1).strip())); last = None
if not marks: sys.exit("no markers found in " + edl)
start_tc = min(f for f, _ in marks)
if start_tc >= 30 * 3600:                     # timeline starting at 01:00:00:00
    marks = [(f - 30 * 3600, n) for f, n in marks]


def to_src(f):
    part = 1 if f < N[1] else 2
    fl = f if part == 1 else f - N[1]
    return part, round(fl / FR + OFFS[part], 1)


ev = list(csv.DictReader(open(evf, encoding="utf-8-sig"), delimiter=";"))
P = {int(k): v for k, v in json.load(open(perf)).items()}
byscore = {f"{r['score_home']}:{r['score_away']}": r for r in ev}
used, changed, unknown = set(), [], []
for f, name in marks:
    part, ts = to_src(f)
    m = re.match(r"^(\d+)\.\s*Achtel\s+(Beginn|Ende)", name, re.I)
    if m:
        k, what = int(m.group(1)), "start" if m.group(2).lower() == "beginn" else "end"
        if abs(P[k][what] - ts) > 0.5 or (what == "end" and P[k].get("end_estimated")):
            changed.append(f"A{k} {what}: {P[k][what] - OFFS[part]:.1f} -> {ts - OFFS[part]:.1f}")
        P[k][what] = ts; P[k]["video"] = part
        if what == "end": P[k].pop("end_estimated", None)
        continue
    m = re.search(r"\b(\d+):(\d+)\b", name)
    r = byscore.get(f"{m.group(1)}:{m.group(2)}") if m else None
    if r is None:
        unknown.append(name); continue
    used.add(id(r))
    if abs(float(r["t_src"]) - ts) > 0.5 or int(r["video"]) != part:
        changed.append(f"{r['team']} {r['score_home']}:{r['score_away']}: {float(r['t_2d']):.1f} -> {ts - OFFS[part]:.1f}")
        r["source"] = "manuell"
    r["video"], r["t_src"], r["t_2d"] = part, ts, round(ts - OFFS[part], 1)
for per in sorted(P):
    tt = [float(r["t_src"]) for r in ev if int(r["period"]) == per]
    if any(b < a for a, b in zip(tt, tt[1:])):
        print(f"  WARNING: baskets of Achtel {per} are out of order (score would jump back)")
missing = [f"{r['team']} {r['score_home']}:{r['score_away']}" for r in ev if id(r) not in used]

with open(f"{outd}/events_sync.csv", "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.DictWriter(fh, fieldnames=list(ev[0].keys()), delimiter=";"); w.writeheader(); w.writerows(ev)
json.dump({str(k): v for k, v in sorted(P.items())}, open(f"{outd}/periods.json", "w"), indent=1)
print(f"{len(marks)} markers, {len(changed)} changed")
for c in changed: print("  changed:", c)
for u in unknown: print("  ignored (not recognised):", u)
for x in missing: print("  no marker, kept old time:", x)
