"""Map play-by-play events to video time.
- Achtel boundaries from on-court activity (breaks) per video
- expected event time: piecewise-linear game clock between Achtel start/end
- snap to scoreboard-change peaks (ordered DP), else keep model time
Writes events_sync.csv (editable) + periods.json
Usage: python sync.py PBP.csv OUTDIR
"""
import sys, csv, json
import numpy as np
from scipy.signal import find_peaks
from scipy.ndimage import uniform_filter1d

pbp, outd = sys.argv[1], sys.argv[2]
OUT = "C:/Users/volke/AppData/Local/Temp/claude/s/905600803688/scratchpad/out"
OFFS = {1: 70.0, 2: 0.0}               # start of the 2D videos in source time
VID_LEN = {1: 1740.9, 2: 1740.9}


def breaks(v):
    c = uniform_filter1d(np.load(f"{OUT}/v{v}_path.npz")["cnt"].astype(float), 75)
    low = np.where(c < 5)[0]
    segs = np.split(low, np.where(np.diff(low) > 1)[0] + 1)
    return [(s[0] / 5.0, s[-1] / 5.0) for s in segs if len(s)]


def peaks(v):
    g = np.load(f"{OUT}/a{v}_sig.npz")["score_step"]
    p, _ = find_peaks(g, height=4.5, distance=10, prominence=2.5)
    p = p[(g[p] < 25)]                  # very large steps = person in front of board
    return p / 2.0


# ---- Achtel boundaries (source seconds) --------------------------------------
b1, b2 = breaks(1), breaks(2)
print("breaks v1", [(round(a), round(b)) for a, b in b1]); print("breaks v2", [(round(a), round(b)) for a, b in b2])
ends1 = [a - 3 for a, b in b1][:4]          # A1..A4 end = start of break
starts1 = [None] + [b + 5 for a, b in b1][:3]
ends2 = [a - 3 for a, b in b2][:3]          # A5..A7
starts2 = [None] + [b + 5 for a, b in b2][:3]
P = {}
P[1] = dict(video=1, start=ends1[0] - 300, end=ends1[0])
for k in range(1, 4):
    P[k + 1] = dict(video=1, start=starts1[k], end=ends1[k])
P[5] = dict(video=2, start=max(0.0, ends2[0] - 310), end=ends2[0])
for k in range(1, 3):
    P[k + 5] = dict(video=2, start=starts2[k], end=ends2[k])
scale = np.mean([(P[k]["end"] - P[k]["start"]) / 300 for k in (2, 3, 4, 6, 7)])
P[8] = dict(video=2, start=starts2[3], end=starts2[3] + 300 * scale, end_estimated=True)
import os
_ov = f"{outd}/overrides.json"          # manual corrections, source seconds: {"2": {"start": 462}}
OV = json.load(open(_ov, encoding="utf-8-sig")) if os.path.exists(_ov) else {}
for k, v in OV.get("periods", {}).items():
    P[int(k)].update(v)
PINS = OV.get("pins", {})
NOTES = OV.get("notes", {})               # "home:away" -> text shown instead of the scorer
LAG = 3.0                                 # scorer enters points ~3 s after the basket
for k, p in P.items():
    print(f"A{k}: video {p['video']}  {p['start']/60:6.2f} -> {p['end']/60:6.2f} min  ({(p['end']-p['start'])/60:.1f} min)")

rows = list(csv.DictReader(open(pbp, encoding="utf-8-sig")))
def secs(c):
    m, s = c.split(":"); return int(m) * 60 + int(s)

out = []
for per in range(1, 9):
    p = P[per]; v = p["video"]
    ev = [r for r in rows if int(r["period"]) == per and r["event"] in ("2PT", "3PT", "FT")]
    model = np.array([p["start"] + (300 - secs(r["clock_remaining"])) / 300 * (p["end"] - p["start"]) for r in ev])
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

with open(f"{outd}/events_sync.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0].keys()), delimiter=";"); w.writeheader(); w.writerows(out)
json.dump({str(k): v for k, v in P.items()}, open(f"{outd}/periods.json", "w"), indent=1)
for o in out:
    print(f"v{o['video']} {int(o['t_2d']//60):02d}:{o['t_2d']%60:04.1f}  A{o['period']} {o['clock']}  {o['team']} {o['event']:3s} {o['score_home']:>2}:{o['score_away']:<2} {o['source']:10s} {o['player']}")
