"""Read the markers of an EDL exported from Resolve (Timelines > Export > Timeline Markers to EDL).
read(G, edl) -> [(part, source_seconds, name, colour)] in timeline order (colour e.g. "Blue").
Works for both timelines: "<title> 1 Marker setzen" (all 2D videos one after another) and the finished,
cut timeline "<title> 2 Final ..." (recognised by its name in the EDL; mapped back with cut.py and the
current work/periods.json). A timeline starting at 01:00:00:00 is handled."""
import re, sys, json
import game, cut


def frames(tc):
    h, m, s, f = map(int, re.split("[:;]", tc))
    return (h * 3600 + m * 60 + s) * 30 + f


def read(G, edl):
    raw = open(edl, "rb").read()
    try: txt = raw.decode("utf-8-sig")
    except UnicodeDecodeError: txt = raw.decode("cp1252")
    marks, last, title = [], None, ""
    for line in txt.splitlines():
        if line.startswith("TITLE:"): title = line[6:].strip()
        m = re.match(r"^\d+\s+\S+\s+\S+\s+\S+\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", line)
        if m: last = frames(m.group(3)); continue
        m = re.search(r"\|M:(.*?)\s*\|D:", line)
        if m and last is not None:
            c = re.search(r"\|C:ResolveColor(\w+)", line)
            marks.append((last, m.group(1).strip(), c.group(1) if c else "")); last = None
    if not marks: sys.exit(f"keine Marker in {edl}")
    if min(m[0] for m in marks) >= 30 * 3600:          # timeline starting at 01:00:00:00
        marks = [(f - 30 * 3600, n, c) for f, n, c in marks]
    final = title.startswith((cut.title(G), f"{G.title} Final")) and G.w("periods.json").exists()
    if final:
        L = cut.layout(G, {int(k): v for k, v in json.load(open(G.w("periods.json"))).items()})
        print(f"EDL aus der fertigen Timeline '{title}' (geschnitten)")
    else:
        N, S, TOT = cut.starts(G)
        L = dict(segs=[(0, 0, TOT)], S=S)
        print(f"EDL aus der Timeline '{title}' (alle Videos ungeschnitten)")
        if not title.startswith((f"{G.title} 1 Marker setzen", f"{G.title} Marker setzen")):
            print(f"  ACHTUNG: unbekannter Timeline-Name. Erwartet '{G.title} 1 Marker setzen' oder "
                  f"'{cut.title(G)} …'. Stammt die EDL aus einer umbenannten Kopie der fertigen "
                  f"Timeline, landen alle Marker an falschen Stellen.")
    out, lost = [], 0
    for f, name, col in sorted(marks):
        g = cut.tl2g(L, f)
        if g is None:
            lost += 1; continue
        part, ts = cut.part_of(G, L, g)
        out.append((part, round(ts, 1), name, col))
    if lost:
        print(f"  {lost} Marker auf Einblendungen bzw. hinter dem letzten Video - ignoriert")
    return out


COLOURS = {"start": "Green", "end": "Red", "home": "Yellow", "away": "Blue"}


def colours(G):
    """marker colours: period start/end, basket home/away team (game.json "marker_colors" overrides)"""
    c = {**COLOURS, **G.cfg.get("marker_colors", {})}
    return {k: v[:1].upper() + v[1:].lower() for k, v in c.items()}
