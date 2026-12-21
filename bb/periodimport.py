"""Take the period boundaries from the marker EDL of the first check (only the period markers count)
and fix them in overrides.json "periods" - sync.py then places the baskets inside these periods.
  Markers: "<k>. Achtel Beginn" / "<k>. Achtel Ende ..." (other markers are ignored)
Usage: python periodimport.py GAME MARKERS.edl      (backup: overrides_bak.json)"""
import sys, json, shutil
import game, edlmarks

G = game.load(sys.argv[1]); edl = sys.argv[2]
period_of = edlmarks.period_pattern(G)
found = {}
for part, ts, name in edlmarks.read(G, edl):
    pm = period_of(name)
    if pm:
        k, what = pm
        found.setdefault(k, {"video": part})[what] = ts
        if found[k]["video"] != part:
            print(f"WARNUNG: {k}. {G.pname}: Beginn und Ende liegen in verschiedenen Videos - Ende in Teil {part} gilt")
            found[k]["video"] = part
if not found:
    sys.exit(f"Keine {G.pname}-Marker in {edl} (Namen wie '3. {G.pname} Beginn' / '3. {G.pname} Ende')")

ov = G.overrides_data()
if G.overrides.exists():
    shutil.copy(G.overrides, G.overrides.with_name("overrides_bak.json"))
per = {int(k): v for k, v in ov.get("periods", {}).items()}
for k, v in found.items():
    per[k] = {**{x: y for x, y in per.get(k, {}).items() if x not in ("start", "end", "video")}, **v}
ov["periods"] = {str(k): per[k] for k in sorted(per)}
json.dump(ov, open(G.overrides, "w", encoding="utf-8"), indent=1, ensure_ascii=False)

print(f"{G.pname}-Grenzen aus {edl}:")
for k in range(1, G.nper + 1):
    v = found.get(k)
    if not v:
        print(f"  {k}. {G.pname}: kein Marker - bleibt wie bisher ({'festgelegt' if k in per else 'geschätzt'})"); continue
    o = G.OFFS[v["video"]]
    s = f"{(v['start'] - o) / 60:6.2f}" if "start" in v else "   ?  "
    e = f"{(v['end'] - o) / 60:6.2f}" if "end" in v else "   ?  "
    ln = f"  ({(v['end'] - v['start']) / 60:.1f} min)" if "start" in v and "end" in v else ""
    print(f"  {k}. {G.pname}: Teil {v['video']}  {s} -> {e} min{ln}")
    if "start" in v and "end" in v and not 0.6 * G.plen < v["end"] - v["start"] < 3.5 * G.plen:
        print(f"     WARNUNG: ungewöhnliche Länge - Marker prüfen")
