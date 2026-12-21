"""Read a (corrected) marker EDL exported from Resolve and update event times and
period boundaries.
  Resolve: right-click timeline in Media Pool > Timelines > Export > Timeline Markers to EDL
Markers are identified by their name, not by position:
  "<k>. Achtel Beginn" / "<k>. Achtel Ende ..."   -> period boundaries
  "... <home>:<away> ..."  (the score after the basket) -> that basket
Markers that are missing keep their old time; extra markers are reported and ignored.
Usage: python edlimport.py GAME MARKERS.edl [--events CSV] [--periods JSON] [--outdir DIR]
Default: updates work/events_sync.csv + work/periods.json in place (backup: *_bak.*)"""
import sys, re, csv, json, shutil
import game, edlmarks

argv = sys.argv[1:]
evf = game.arg(argv, "--events"); perf = game.arg(argv, "--periods"); outd = game.arg(argv, "--outdir")
G = game.load(argv[0]); edl = argv[1]
if not (evf or perf or outd):
    evf, perf = G.w("events_sync_bak.csv"), G.w("periods_bak.json")
    shutil.copy(G.w("events_sync.csv"), evf); shutil.copy(G.w("periods.json"), perf)
outd = outd or str(G.work)
OFFS = G.OFFS
marks = edlmarks.read(G, edl)          # (part, source seconds, name)
period_of = edlmarks.period_pattern(G)

ev = list(csv.DictReader(open(evf, encoding="utf-8-sig"), delimiter=";"))
P = {int(k): v for k, v in json.load(open(perf)).items()}
byscore = {f"{r['score_home']}:{r['score_away']}": r for r in ev}
used, changed, unknown = set(), [], []
for part, ts, name in marks:
    pm = period_of(name)
    if pm:
        k, what = pm
        if k not in P: P[k] = {"video": part, "start": ts, "end": ts}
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
        print(f"  WARNING: baskets of {G.pname} {per} are out of order (score would jump back)")
missing = [f"{r['team']} {r['score_home']}:{r['score_away']}" for r in ev if id(r) not in used]

with open(f"{outd}/events_sync.csv", "w", newline="", encoding="utf-8-sig") as fh:
    w = csv.DictWriter(fh, fieldnames=list(ev[0].keys()), delimiter=";"); w.writeheader(); w.writerows(ev)
json.dump({str(k): v for k, v in sorted(P.items())}, open(f"{outd}/periods.json", "w"), indent=1)
print(f"{len(marks)} markers, {len(changed)} changed")
for c in changed: print("  changed:", c)
for u in unknown: print("  ignored (not recognised):", u)
for x in missing: print("  no marker, kept old time:", x)
