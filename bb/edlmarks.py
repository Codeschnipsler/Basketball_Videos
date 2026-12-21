"""Read the markers of an EDL exported from Resolve (Timelines > Export > Timeline Markers to EDL).
read(G, edl) -> [(part, source_seconds, name, colour)] in timeline order (colour e.g. "Blue").
A timeline starting at 01:00:00:00 is handled; the timeline is the parts one after another
(as fcpxml.py builds it, without the stats inserts)."""
import re, sys
import game


def frames(tc):
    h, m, s, f = map(int, re.split("[:;]", tc))
    return (h * 3600 + m * 60 + s) * 30 + f


def read(G, edl):
    raw = open(edl, "rb").read()
    try: txt = raw.decode("utf-8-sig")
    except UnicodeDecodeError: txt = raw.decode("cp1252")
    marks, last = [], None
    for line in txt.splitlines():
        m = re.match(r"^\d+\s+\S+\s+\S+\s+\S+\s+(\S+)\s+(\S+)\s+(\S+)\s+(\S+)", line)
        if m: last = frames(m.group(3)); continue
        m = re.search(r"\|M:(.*?)\s*\|D:", line)
        if m and last is not None:
            c = re.search(r"\|C:ResolveColor(\w+)", line)
            marks.append((last, m.group(1).strip(), c.group(1) if c else "")); last = None
    if not marks: sys.exit(f"keine Marker in {edl}")
    if min(m[0] for m in marks) >= 30 * 3600:          # timeline starting at 01:00:00:00
        marks = [(f - 30 * 3600, n, c) for f, n, c in marks]
    N = {p: G.frames(p) for p in G.parts}
    START, acc = {}, 0
    for p in G.parts:
        START[p] = acc; acc += N[p]
    out = []
    for f, name, col in sorted(marks):
        part = max(p for p in G.parts if f >= START[p] or p == min(G.parts))
        out.append((part, round((f - START[part]) / game.FR + G.OFFS[part], 1), name, col))
    return out


COLOURS = {"start": "Green", "end": "Red", "home": "Yellow", "away": "Blue"}


def colours(G):
    """marker colours: period start/end, basket home/away team (game.json "marker_colors" overrides)"""
    c = {**COLOURS, **G.cfg.get("marker_colors", {})}
    return {k: v[:1].upper() + v[1:].lower() for k, v in c.items()}
