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
if G.shorts_note: print(G.shorts_note)
L = G.plen
HOME, AWAY = G.home.short, G.away.short
NOTES = G.overrides_data().get("notes", {})     # "home:away" (as in the report) -> text instead of the scorer
LEN = {p: G.len2d(p) for p in G.parts}


def where(part, ts):
    return f"Teil {part} {int((ts - G.OFFS[part]) // 60):02d}:{(ts - G.OFFS[part]) % 60:04.1f}"


def fromg(g):                                     # timeline position -> (part, source seconds)
    part = max(p for p in G.parts if g >= gt(p, G.OFFS[p]) or p == min(G.parts))
    return part, round(g - gt(part, G.OFFS[part]) + G.OFFS[part], 2)


def gt(part, ts):                                 # position on the timeline (parts one after another)
    return sum(LEN[p] for p in G.parts if p < part) + ts - G.OFFS[part]


def lcs(a, b):
    """longest common subsequence of two team sequences -> [(i, j)] matched positions"""
    n, m = len(a), len(b)
    D = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            D[i][j] = D[i + 1][j + 1] + 1 if a[i] == b[j] else max(D[i + 1][j], D[i][j + 1])
    out, i, j = [], 0, 0
    while i < n and j < m:
        if a[i] == b[j] and D[i][j] == D[i + 1][j + 1] + 1: out.append((i, j)); i += 1; j += 1
        elif D[i + 1][j] >= D[i][j + 1]: i += 1
        else: j += 1
    return out


marks = []
for part, ts, name, col in edlmarks.read(G, edl):
    if ts - G.OFFS[part] > LEN[part] + 0.5:
        continue                                  # behind the last video (stats inserts)
    marks.append(dict(part=part, t=ts, g=gt(part, ts), name=name, col=col))
gen = [m for m in marks if m["name"].startswith(("PRÜFEN - ", "übrig (")) or "Ende geschätzt" in m["name"]]
if gen:
    sys.exit(f"FEHLER: {len(gen)} Marker stammen aus der vom Tool erzeugten Kontroll-Marker-EDL "
             f"(z.B. '{gen[0]['name']}').\n  Diese Datei gehört nur in die fertige Timeline zur Kontrolle, "
             f"nicht in die Timeline '1 Marker setzen'.\n  Dort alle Marker löschen, deine eigenen Marker "
             f"(bzw. deine eigene EDL) neu setzen/importieren und erneut exportieren.")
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
P, PG, k, warn = {}, {}, 0, []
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
        p["end"] = e["t"]
        if e["part"] != s["part"]:                 # period runs on in the next video file
            p["end_video"] = e["part"]
        GE = e["g"]
    else:
        GE = min(s["g"] + L * 2, nxt - 30, sum(LEN.values()))
        part, ts = fromg(GE)
        p["end"] = ts; p["end_estimated"] = True
        if part != s["part"]: p["end_video"] = part
        warn.append(f"{k}. {G.pname}: kein Ende-Marker - Ende geschätzt")
    P[k] = p; PG[k] = (s["g"], GE)
for x in ends:
    if not any(s["g"] < x["g"] for s in starts):
        warn.append(f"Ende-Marker {where(x['part'], x['t'])} vor dem ersten Beginn - ignoriert")

# ---- baskets ---------------------------------------------------------------
rows = G.read_pbp()
norm = {HOME.casefold(): HOME, AWAY.casefold(): AWAY}
other_teams = sorted({r["team"] for r in rows if r["event"] in game.POINTS and r["team"].strip().casefold() not in norm})
known = {r["team"].strip().casefold() for r in rows if r["event"] in game.POINTS}
lonely = [t for t in (HOME, AWAY) if t.casefold() not in known]
if len(other_teams) == 1 and len(lonely) == 1:             # e.g. "CB" in the report, "CRO" in the Teams tab
    print(f"  WARNUNG: Team '{other_teams[0]}' im Spielbericht gibt es im Reiter 'Teams' nicht - als {lonely[0]} "
          f"({'Heim' if lonely[0] == HOME else 'Gast'}) gezählt. Kürzel im Reiter 'Teams' angleichen.")
    norm[other_teams[0].strip().casefold()] = lonely[0]; other_teams = []
if other_teams:
    sys.exit(f"Team im Spielbericht unbekannt: {other_teams} - erwartet '{HOME}' (Heim) und '{AWAY}' (Gast), "
             f"wie die Kürzel im Reiter 'Teams'. Kürzel anpassen oder Spielbericht neu auslesen.")
scoring, ph, pa, swapped = [], 0, 0, 0   # points from the event; an entry that changes no score = duplicate
for r in rows:
    r["team"] = norm.get(r["team"].strip().casefold(), r["team"])
    h, a = int(r["score_home"] or ph), int(r["score_away"] or pa)
    if r["event"] in game.POINTS:
        r["pts"] = game.POINTS[r["event"]]
        if (h, a) != (ph, pa):
            scoring.append(r)
            if (h == ph) != (r["team"] == AWAY): swapped += 1      # the other team's score went up
        else:
            print(f"  Hinweis: {r['period']}. {G.pname} {r['clock_remaining']} {r['team']} {r['event']} {r['player']} "
                  f"ändert den Spielstand nicht ({h}:{a}) - doppelter Eintrag? Kein Marker nötig.")
    ph, pa = h, a
if swapped > len(scoring) / 2:
    print(f"  WARNUNG: im Spielbericht steigt bei {swapped} von {len(scoring)} Körben der Stand der anderen "
          f"Mannschaft - Heim/Gast vertauscht? (Reiter 'Teams': Heim = {G.home.name}). Gezählt wird nach Team-Spalte.")
for t in (HOME, AWAY):
    n = sum(1 for r in scoring if r["team"] == t)
    print(f"  Spielbericht: {n} Punkte-Einträge {t} ({sum(r['pts'] for r in scoring if r['team'] == t)} Punkte)")
extra, out, swaps = [], [], []
for team, ck in ((HOME, "home"), (AWAY, "away")):
    for m in [m for m in marks if m["col"] == C[ck]]:
        best = None
        for kk, (a, b) in PG.items():
            d = max(a - m["g"], m["g"] - b, 0)
            if best is None or d < best[0]: best = (d, kk)
        if best is None or best[0] > 60:
            extra.append(dict(m, why="außerhalb der Achtel"))
            warn.append(f"Korb-Marker {team} {where(m['part'], m['t'])} liegt in keinem {G.pname} - fehlt ein "
                        f"grüner/roter Marker? (Marker wird ignoriert)"); continue
        if best[0] > 5:
            warn.append(f"Korb-Marker {team} {where(m['part'], m['t'])} liegt {best[0]:.0f} s außerhalb des "
                        f"{best[1]}. {G.pname}s - zugeordnet")
        m["per"] = best[1]
# The markers decide the time of every basket; the report only gives the order and the scorer.
# Per team the k-th entry of the report goes on the k-th marker of that team. Only if the numbers differ,
# the sequence of both teams (report vs. markers) shows which entry has no marker / which marker is extra.
for kk, p in sorted(P.items()):
    a, b = PG[kk]
    rep = [r for r in scoring if int(r["period"]) == kk]
    mks = sorted((m for m in marks if m.get("per") == kk), key=lambda m: m["g"])
    mteam = [HOME if m["col"] == C["home"] else AWAY for m in mks]
    pairs = None
    tm = {}                                         # id(report row) -> marker
    for team in (HOME, AWAY):
        ev = [r for r in rep if r["team"] == team]
        mk = [m for m, t in zip(mks, mteam) if t == team]
        if len(ev) == len(mk):
            tm.update({id(r): m for r, m in zip(ev, mk)}); continue
        warn.append(f"{kk}. {G.pname} {team}: {len(mk)} Marker, {len(ev)} Punkte-Einträge im Spielbericht"
                    + (" - übrige Marker rosa" if len(mk) > len(ev) else " - Korb ohne Marker: Name beginnt mit PRÜFEN"))
        if pairs is None:
            pairs = lcs([r["team"] for r in rep], mteam)
        used = set()
        for i, j in pairs:
            if rep[i]["team"] == team:
                tm[id(rep[i])] = mks[j]; used.add(id(mks[j]))
        for m in mk:
            if id(m) not in used:
                extra.append(dict(m, why=f"überzählig {team}"))
    # entries without a marker: between their neighbours in the order of the report
    times = [tm[id(r)]["g"] if id(r) in tm else None for r in rep]
    for i, r in enumerate(rep):
        if times[i] is None:
            prev = max([x for x in times[:i] if x is not None] or [a])
            nxt = min([x for x in times[i + 1:] if x is not None and x > prev] or [b])
            times[i] = prev + min(2.0, (nxt - prev) / 2)
        src = "marker" if id(r) in tm else "fehlt"
        t = times[i]
        part, ts = fromg(t)
        out.append(dict(video=part, t_src=round(ts, 1), t_2d=round(ts - G.OFFS[part], 1), g=t,
                        source=src, period=kk, clock=r["clock_remaining"], team=r["team"], event=r["event"],
                        player=r["player"], score_home=0, score_away=0,
                        note=NOTES.get(f"{r['score_home']}:{r['score_away']}", ""), _r=r))
    order = [o["_r"] for o in sorted((o for o in out if o["period"] == kk), key=lambda o: o["g"])]
    if [r["team"] for r in order] != [r["team"] for r in rep]:
        swaps.append(kk)

# ---- running score in the order of the markers (periods not recorded: order of the report) ----
pos = {id(o["_r"]): o for o in out}
sh = sa = 0
for kk in range(1, G.nper + 1):
    if kk in P:
        P[kk]["score_start"] = [sh, sa]
    evs = [r for r in scoring if int(r["period"]) == kk]
    evs.sort(key=lambda r: pos[id(r)]["g"] if id(r) in pos else 0)
    for r in evs:
        if r["team"] == HOME: sh += r["pts"]
        else: sa += r["pts"]
        if id(r) in pos:
            pos[id(r)]["score_home"], pos[id(r)]["score_away"] = sh, sa
last = rows[-1] if rows else None
if last and swapped <= len(scoring) / 2 and (sh, sa) != (int(last["score_home"] or 0), int(last["score_away"] or 0)):
    warn.append(f"Endstand aus den Punkte-Einträgen {sh}:{sa}, im Spielbericht {last['score_home']}:{last['score_away']}")
out.sort(key=lambda o: o["g"])
for o in out: o.pop("_r"); o.pop("g")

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
    ln = (PG[kk][1] - PG[kk][0])
    print(f"  {kk}. {G.pname}: {where(p['video'], p['start'])} -> {where(p.get('end_video', p['video']), p['end'])} "
          f"({ln / 60:.1f} min{', Ende geschätzt' if p.get('end_estimated') else ''})  "
          f"Körbe {HOME} {n[HOME]}, {AWAY} {n[AWAY]}")
    if not p.get("end_estimated") and not 0.6 * L < ln < 3.5 * L:
        warn.append(f"{kk}. {G.pname}: ungewöhnliche Länge {ln / 60:.1f} min - Marker prüfen")
miss = [k for k in range(1, G.nper + 1) if k not in P]
if miss:
    print(f"  nicht aufgenommen: {G.pname} {miss} (Spielstand und Statistik zählen sie trotzdem mit)")
if swaps:
    print(f"  Reihenfolge der Körbe anders als im Spielbericht in {G.pname} {swaps} - Spielstand nach den Markern berechnet")
for x in warn:
    print("  WARNUNG:", x)
print(f"{len(out)} Körbe -> {G.w('events_sync.csv')}")
