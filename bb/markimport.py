"""Read the coloured markers set in Resolve and put the baskets of the game report on them.
  Resolve: right-click the timeline in the Media Pool > Timelines > Export > Timeline Markers to EDL
Colours (game.json "marker_colors" can change them):
  green  = period start          red  = period end
  yellow = basket home team      blue = basket away team
One marker per scoring entry of the report (every made free throw its own marker); names do not
matter. Other colours are ignored. The k-th green marker is period k - unless its name starts with
a number ("3" or "3. Achtel"): then that period (e.g. when the first periods were not recorded).
Within a period the baskets of a team are taken in the order of the report and put on that team's
markers in time order; the running score follows the order of the markers (so a mix-up at the
scorer's table is corrected).
Usage: python markimport.py GAME MARKERS.edl
writes work/events_sync.csv, work/periods.json, work/extra_marks.json"""
import sys, re, csv, json, io
import game, edlmarks

G = game.load(sys.argv[1]); edl = sys.argv[2]
C = edlmarks.colours(G)
L = G.plen
HOME, AWAY = G.home.short, G.away.short
NOTES = G.overrides_data().get("notes", {})     # "home:away" (as in the report) -> text instead of the scorer
LEN = {p: G.len2d(p) for p in G.parts}


def where(part, ts):
    return f"Teil {part} {int((ts - G.OFFS[part]) // 60):02d}:{(ts - G.OFFS[part]) % 60:04.1f}"


def gt(part, ts):                                 # position on the timeline (parts one after another)
    return sum(LEN[p] for p in G.parts if p < part) + ts - G.OFFS[part]


def align(model, mt):
    """markers (times mt) to events (expected times model), both in order; the smaller list is used
    completely, the rest is left out where it fits worst -> list per event: marker index or None"""
    n, m = len(model), len(mt)
    if n == m:
        return list(range(n))
    INF = float("inf")
    D = [[INF] * (m + 1) for _ in range(n + 1)]; D[0] = [0.0] * (m + 1) if n < m else [0.0] + [INF] * m
    for i in range(1, n + 1):
        D[i][0] = 0.0 if n > m else INF
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            D[i][j] = min(D[i - 1][j - 1] + abs(model[i - 1] - mt[j - 1]),
                          D[i - 1][j] if n > m else INF,       # event without marker
                          D[i][j - 1] if n < m else INF)       # marker left over
    hit, i, j = [None] * n, n, m
    while i > 0 and j > 0:
        if D[i][j] == D[i - 1][j - 1] + abs(model[i - 1] - mt[j - 1]):
            hit[i - 1] = j - 1; i -= 1; j -= 1
        elif n > m and D[i][j] == D[i - 1][j]:
            i -= 1
        else:
            j -= 1
    return hit


marks = []
for part, ts, name, col in edlmarks.read(G, edl):
    if ts - G.OFFS[part] > LEN[part] + 0.5:
        continue                                  # behind the last video (stats inserts)
    marks.append(dict(part=part, t=ts, g=gt(part, ts), name=name, col=col))
kinds = {v: k for k, v in C.items()}
used = {k: sum(1 for m in marks if m["col"] == v) for k, v in C.items()}
print(f"{len(marks)} Marker: {used['start']} Beginn ({C['start']}), {used['end']} Ende ({C['end']}), "
      f"{used['home']} Körbe {HOME} ({C['home']}), {used['away']} Körbe {AWAY} ({C['away']})")
other = sorted({m["col"] for m in marks} - set(C.values()))
if other:
    print(f"  ignoriert: {sum(1 for m in marks if m['col'] in other)} Marker in {', '.join(other)}")

# ---- periods ---------------------------------------------------------------
starts = [m for m in marks if m["col"] == C["start"]]
ends = [m for m in marks if m["col"] == C["end"]]
if not starts:
    sys.exit(f"Keine {C['start']}-farbigen Marker ({G.pname} Beginn) in {edl}")
P, k, warn = {}, 0, []
for i, s in enumerate(starts):
    m = re.match(r"\s*(\d+)", s["name"])
    k = int(m.group(1)) if m else k + 1
    if k in P or not 1 <= k <= G.nper:
        sys.exit(f"{G.pname}-Nummer {k} am Beginn-Marker {where(s['part'], s['t'])} doppelt oder ungültig "
                 f"(Name des Markers: '{s['name']}')")
    nxt = starts[i + 1]["g"] if i + 1 < len(starts) else 1e12
    e = [x for x in ends if s["g"] < x["g"] < nxt]
    p = dict(video=s["part"], start=s["t"])
    if e:
        if len(e) > 1:
            warn.append(f"{k}. {G.pname}: {len(e)} Ende-Marker - der letzte gilt")
        e = e[-1]
        if e["part"] != s["part"]:
            warn.append(f"{k}. {G.pname}: Ende liegt in Teil {e['part']}, Beginn in Teil {s['part']} - "
                        f"Ende = Ende von Teil {s['part']}")
            p["end"] = G.OFFS[s["part"]] + LEN[s["part"]]; p["end_estimated"] = True
        else:
            p["end"] = e["t"]
    else:
        nx = starts[i + 1] if i + 1 < len(starts) else None
        p["end"] = min(s["t"] + L * 2, nx["t"] - 30 if nx and nx["part"] == s["part"] else 1e12,
                       G.OFFS[s["part"]] + LEN[s["part"]])
        p["end_estimated"] = True
        warn.append(f"{k}. {G.pname}: kein Ende-Marker - Ende geschätzt")
    P[k] = p
for x in ends:
    if not any(s["g"] < x["g"] for s in starts):
        warn.append(f"Ende-Marker {where(x['part'], x['t'])} vor dem ersten Beginn - ignoriert")

# ---- baskets ---------------------------------------------------------------
rows = G.read_pbp()
scoring, ph, pa = [], 0, 0              # points = change of the team's score in the report (duplicates count 0)
for r in rows:
    h, a = int(r["score_home"] or ph), int(r["score_away"] or pa)
    if r["event"] in game.POINTS:
        r["pts"] = h - ph if r["team"] == HOME else a - pa
        if r["pts"] > 0:
            scoring.append(r)
        else:
            print(f"  Hinweis: {r['period']}. {G.pname} {r['clock_remaining']} {r['team']} {r['event']} {r['player']} "
                  f"ändert den Spielstand nicht ({h}:{a}) - doppelter Eintrag? Kein Marker nötig.")
    ph, pa = h, a
extra, out, swaps = [], [], []
for team, ck in ((HOME, "home"), (AWAY, "away")):
    for m in [m for m in marks if m["col"] == C[ck]]:
        best = None
        for kk, p in P.items():
            if p["video"] != m["part"]: continue
            d = max(p["start"] - m["t"], m["t"] - p["end"], 0)
            if best is None or d < best[0]: best = (d, kk)
        if best is None or best[0] > 60:
            extra.append(dict(m, why="außerhalb der Achtel")); continue
        if best[0] > 5:
            warn.append(f"Korb-Marker {team} {where(m['part'], m['t'])} liegt {best[0]:.0f} s außerhalb des "
                        f"{best[1]}. {G.pname}s - zugeordnet")
        m["per"] = best[1]
for kk, p in sorted(P.items()):
    for team, ck in ((HOME, "home"), (AWAY, "away")):
        ev = [r for r in scoring if int(r["period"]) == kk and r["team"] == team]
        mk = sorted((m for m in marks if m["col"] == C[ck] and m.get("per") == kk), key=lambda m: m["g"])
        if len(ev) != len(mk):
            warn.append(f"{kk}. {G.pname} {team}: {len(mk)} Marker, {len(ev)} Punkte-Einträge im Spielbericht"
                        + (" - übrige Marker rosa" if len(mk) > len(ev) else
                           " - fehlende Körbe geschätzt (Name beginnt mit PRÜFEN)"))
        model = [p["start"] + (L - game.secs(r["clock_remaining"])) / L * (p["end"] - p["start"]) for r in ev]
        hit = align(model, [m["t"] for m in mk])
        for j, m in enumerate(mk):
            if j not in hit:
                extra.append(dict(m, why=f"überzählig {team}"))
        last = p["start"]
        for i, r in enumerate(ev):
            if hit[i] is not None:
                t, src = mk[hit[i]]["t"], "marker"
            else:                                   # no marker: between the neighbours, by the game clock
                nxt = next((mk[hit[q]]["t"] for q in range(i + 1, len(ev)) if hit[q] is not None), p["end"])
                t, src = min(max(model[i], last + 1.0), max(nxt - 1.0, last + 1.0)), "fehlt"
            last = t
            out.append(dict(video=p["video"], t_src=round(t, 1), t_2d=round(t - G.OFFS[p["video"]], 1),
                            source=src, period=kk, clock=r["clock_remaining"], team=team, event=r["event"],
                            player=r["player"], score_home=0, score_away=0,
                            note=NOTES.get(f"{r['score_home']}:{r['score_away']}", ""), _r=r))
    order = [o["_r"] for o in sorted((o for o in out if o["period"] == kk), key=lambda o: o["t_src"])]
    report = [r for r in scoring if int(r["period"]) == kk]
    if [r["team"] for r in order] != [r["team"] for r in report]:
        swaps.append(kk)

# ---- running score in the order of the markers (periods not recorded: order of the report) ----
pos = {id(o["_r"]): o for o in out}
sh = sa = 0
for kk in range(1, G.nper + 1):
    if kk in P:
        P[kk]["score_start"] = [sh, sa]
    evs = [r for r in scoring if int(r["period"]) == kk]
    evs.sort(key=lambda r: pos[id(r)]["t_src"] if id(r) in pos else 0)
    for r in evs:
        if r["team"] == HOME: sh += r["pts"]
        else: sa += r["pts"]
        if id(r) in pos:
            pos[id(r)]["score_home"], pos[id(r)]["score_away"] = sh, sa
last = scoring[-1] if scoring else None
if last and (sh, sa) != (int(last["score_home"]), int(last["score_away"])):
    warn.append(f"Endstand aus den Punkte-Einträgen {sh}:{sa}, im Spielbericht {last['score_home']}:{last['score_away']}")
out.sort(key=lambda o: (o["video"], o["t_src"]))
for o in out: o.pop("_r")

fields = ["video", "t_src", "t_2d", "source", "period", "clock", "team", "event", "player", "score_home", "score_away", "note"]


def save(path, text):                             # unchanged files keep their date -> overlays are not rendered again
    b = text.encode("utf-8")
    if not path.exists() or path.read_bytes() != b:
        path.write_bytes(b)


buf = io.StringIO(newline="")
w = csv.DictWriter(buf, fieldnames=fields, delimiter=";", lineterminator="\r\n"); w.writeheader(); w.writerows(out)
save(G.w("events_sync.csv"), "\ufeff" + buf.getvalue())
save(G.w("periods.json"), json.dumps({str(k): v for k, v in sorted(P.items())}, indent=1))
save(G.w("extra_marks.json"), json.dumps([dict(video=m["part"], t_src=m["t"], why=m["why"]) for m in extra],
                                         indent=1, ensure_ascii=False))
G.write_kader()

for kk, p in sorted(P.items()):
    n = {t: sum(1 for o in out if o["period"] == kk and o["team"] == t) for t in (HOME, AWAY)}
    print(f"  {kk}. {G.pname}: {where(p['video'], p['start'])} -> {(p['end'] - G.OFFS[p['video']]) / 60:5.2f} min "
          f"({(p['end'] - p['start']) / 60:.1f} min{', Ende geschätzt' if p.get('end_estimated') else ''})  "
          f"Körbe {HOME} {n[HOME]}, {AWAY} {n[AWAY]}")
    if not p.get("end_estimated") and not 0.6 * L < p["end"] - p["start"] < 3.5 * L:
        warn.append(f"{kk}. {G.pname}: ungewöhnliche Länge {(p['end'] - p['start']) / 60:.1f} min - Marker prüfen")
miss = [k for k in range(1, G.nper + 1) if k not in P]
if miss:
    print(f"  nicht aufgenommen: {G.pname} {miss} (Spielstand und Statistik zählen sie trotzdem mit)")
if swaps:
    print(f"  Reihenfolge der Körbe anders als im Spielbericht in {G.pname} {swaps} - Spielstand nach den Markern berechnet")
for x in warn:
    print("  WARNUNG:", x)
print(f"{len(out)} Körbe -> {G.w('events_sync.csv')}")
