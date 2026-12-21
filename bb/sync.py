"""Map play-by-play events to video time.
- period boundaries from on-court activity (breaks) per video part
- expected event time: piecewise-linear game clock between period start/end
- snap to scoreboard-change peaks (ordered DP), else keep model time
Usage: python sync.py GAME
Reads pbp.csv, overrides.json (game folder), work/v<p>_path.npz, work/a<p>_sig.npz;
writes work/events_sync.csv (editable) + work/periods.json

overrides.json (all optional, source seconds of the part's video):
  {"periods": {"2": {"start": 462}},            period boundaries
   "pins": {"2|04:23|MTG": 515.0},              "period|clock|team" -> time of that basket
   "notes": {"26:45": "fälschlicherweise gezählt"}}   score -> text shown instead of the scorer
"""
import sys, csv, json
import numpy as np
from scipy.signal import find_peaks
from scipy.ndimage import uniform_filter1d
import game

G = game.load(sys.argv[1])
OFFS = G.OFFS
L = G.plen                                # period length in s (300 for an Achtel)
LAG = 3.0                                 # scorer enters points ~3 s after the basket


def breaks(v):
    d = np.load(G.w(f"v{v}_path.npz"))
    fps = float(d["fps"]) if "fps" in d else 5.0
    c = uniform_filter1d(d["cnt"].astype(float), int(15 * fps))
    # threshold between "break" and "play": small halls have benches/spectators right at the line,
    # so the count never drops below a fixed value - take the middle between the low (breaks,
    # ~10 % of the time) and the usual level during play; game.json "break_players" overrides
    c0 = c[int(OFFS[v] * fps):] if int(OFFS[v] * fps) < len(c) else c
    lo, hi = np.percentile(c0, 5), np.percentile(c0, 75)
    thr = float(G.cfg.get("break_players") or max(5.0, (lo + hi) / 2))
    print(f"Teil {v}: Personen im Feld - Pausen ~{lo:.0f}, Spiel ~{hi:.0f}, Pause unter {thr:.1f}")
    low = np.where(c < thr)[0]
    segs = np.split(low, np.where(np.diff(low) > 1)[0] + 1)
    b = [(s[0] / fps, s[-1] / fps) for s in segs if len(s)]
    return [(a, e) for a, e in b if a >= OFFS[v]]       # before the 2D video starts: set-up


def peaks(v):
    d = np.load(G.w(f"a{v}_sig.npz"))
    g = d["score_step"]
    fps = float(d["fps"]) if "fps" in d else 2.0
    p, _ = find_peaks(g, height=4.5, distance=10, prominence=2.5)
    p = p[(g[p] < 25)]                  # very large steps = person in front of board
    return p / fps


# ---- period boundaries (source seconds) --------------------------------------
# in each part: period i ends at the start of break i and period i+1 starts after it;
# the first period of a part starts one period length before its end; a period without
# a following break gets an estimated end (average measured period length).
P = {}
order = []
for v, pt in G.parts.items():
    B = breaks(v)
    print(f"breaks v{v}", [(round(a), round(b)) for a, b in B])
    for i, k in enumerate(pt["periods"]):
        end = B[i][0] - 3 if i < len(B) else None
        start = B[i - 1][1] + 5 if 0 < i <= len(B) else None
        P[k] = dict(video=v, start=start, end=end, first=i == 0); order.append(k)
full = [p for p in P.values() if p["start"] is not None and p["end"] is not None]
scale = np.mean([(p["end"] - p["start"]) / L for p in full]) if full else 1.0
for j, k in enumerate(order):
    p = P[k]
    first = p.pop("first")
    if p["end"] is None and p["start"] is None:
        if first:                                       # whole part without a break
            p["start"] = OFFS[p["video"]]
        else:                                           # no break found: follow the previous period
            q = P[order[j - 1]]
            p["start"] = q["end"] + 60.0; p["start_estimated"] = True
    if p["start"] is None:
        p["start"] = max(0.0, p["end"] - L) if first else p["end"] - L * scale
    if p["end"] is None:
        p["end"] = p["start"] + L * scale; p["end_estimated"] = True
P = dict(sorted(P.items()))
OV = G.overrides_data()
for k, v in OV.get("periods", {}).items():      # fixed boundaries (from the period check or by hand)
    k = int(k)
    if k not in P:
        if "video" not in v or "start" not in v: continue
        P[k] = {"video": int(v["video"]), "start": float(v["start"]), "end": None}
    P[k].update(v); P[k]["video"] = int(P[k]["video"])
    if "start" in v: P[k].pop("start_estimated", None)
    if "end" in v: P[k].pop("end_estimated", None)
    elif P[k].get("end") is None or P[k].get("end_estimated"):
        P[k]["end"] = P[k]["start"] + L * scale; P[k]["end_estimated"] = True
P = dict(sorted(P.items()))
missing = [k for k in range(1, G.nper + 1) if k not in P]
if missing:      # not recorded: no markers for them; score, statistics and final score still use the full report
    print(f"Hinweis: {G.pname} {missing} keinem Video zugeordnet - gelten als nicht aufgenommen", flush=True)
if not P:
    sys.exit(f"Kein {G.pname} einem Video zugeordnet (Reiter 'Videos', Abschnitte)")
PINS = OV.get("pins", {})
NOTES = OV.get("notes", {})               # "home:away" -> text shown instead of the scorer
for k, p in P.items():
    print(f"A{k}: video {p['video']}  {p['start']/60:6.2f} -> {p['end']/60:6.2f} min  ({(p['end']-p['start'])/60:.1f} min)")

rows = G.read_pbp()
secs = game.secs

out = []
for per in P:
    p = P[per]; v = p["video"]
    ev = [r for r in rows if int(r["period"]) == per and r["event"] in ("2PT", "3PT", "FT")]
    if not ev:
        continue
    model = np.array([p["start"] + (L - secs(r["clock_remaining"])) / L * (p["end"] - p["start"]) for r in ev])
    # repeated clock values that are not a free-throw pair: clock entry unreliable ->
    # spread these events evenly towards the next event with a different clock
    k = 1
    while k < len(ev):
        isft = ev[k]["event"] == "FT" and ev[k - 1]["event"] == "FT"
        if ev[k]["clock_remaining"] == ev[k - 1]["clock_remaining"] and not isft:
            j = k
            while j < len(ev) and ev[j]["clock_remaining"] == ev[k - 1]["clock_remaining"]:
                j += 1
            t0 = model[k - 1]; t1 = model[j] if j < len(ev) else p["end"]
            for q in range(k, j):
                model[q] = t0 + (q - k + 1) / (j - k + 1) * (t1 - t0)
            k = j
        else:
            k += 1
    pk = peaks(v); pk = pk[(pk > p["start"] - 5) & (pk < p["end"] + 8)]
    # ordered assignment: DP over events x (peak or none)
    n, m = len(ev), len(pk)
    TOL, MISS = 40.0, 30.0
    INF = 1e9
    # dp[i][j]: best cost for first i events using peaks < j
    dp = np.full((n + 1, m + 1), INF); dp[0, :] = 0; bt = {}
    for i in range(1, n + 1):
        for j in range(0, m + 1):
            best, arg = dp[i - 1, j] + MISS, ("none", j)       # event i unmatched
            if j > 0:
                if dp[i, j - 1] < best:
                    best, arg = dp[i, j - 1], ("skip", j - 1)   # peak j-1 unused
                d = abs(pk[j - 1] - model[i - 1])
                same = i >= 2 and ev[i - 1]["event"] == "FT" and ev[i - 2]["event"] == "FT" and ev[i - 1]["clock_remaining"] == ev[i - 2]["clock_remaining"]
                if d < TOL and not same and dp[i - 1, j - 1] + d < best:
                    best, arg = dp[i - 1, j - 1] + d, ("match", j - 1)
            dp[i, j] = best; bt[(i, j)] = arg
    i, j = n, m; match = [None] * n
    while i > 0:
        kind, jj = bt[(i, j)]
        if kind == "skip": j = jj; continue
        if kind == "match": match[i - 1] = pk[jj]; j = jj
        i -= 1
    times = []
    for k, r in enumerate(ev):
        pin = PINS.get(f"{per}|{r['clock_remaining']}|{r['team']}")
        if pin is not None:
            t = float(pin)
        elif match[k] is not None:
            t = float(match[k]) - LAG
        elif k > 0 and r["event"] == "FT" and ev[k - 1]["event"] == "FT" and r["clock_remaining"] == ev[k - 1]["clock_remaining"]:
            t = times[-1] + 1.0                                  # 2nd free throw etc.
        else:
            t = float(model[k])
        if times and t < times[-1]: t = times[-1] + 1.0
        times.append(t)
        out.append(dict(video=v, t_src=round(t, 1), t_2d=round(t - OFFS[v], 1),
                        source="manuell" if pin is not None else "scoreboard" if match[k] is not None else "model",
                        period=per, clock=r["clock_remaining"], team=r["team"], event=r["event"],
                        player=r["player"], score_home=r["score_home"], score_away=r["score_away"],
                        note=NOTES.get(f"{r['score_home']}:{r['score_away']}", "")))

with open(G.w("events_sync.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0].keys()), delimiter=";"); w.writeheader(); w.writerows(out)
json.dump({str(k): v for k, v in P.items()}, open(G.w("periods.json"), "w"), indent=1)
G.write_kader()   # kader.json im Spielordner: wer gespielt hat (aus dem Spielbericht)
for o in out:
    print(f"v{o['video']} {int(o['t_2d']//60):02d}:{o['t_2d']%60:04.1f}  A{o['period']} {o['clock']}  {o['team']} {o['event']:3s} {o['score_home']:>2}:{o['score_away']:<2} {o['source']:10s} {o['player']}")
