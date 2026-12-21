"""Read the markers of an EDL exported from Resolve (Timelines > Export > Timeline Markers to EDL).
read(G, edl) -> [(part, source_seconds, name)] in timeline order.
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
            marks.append((last, m.group(1).strip())); last = None
    if not marks: sys.exit(f"keine Marker in {edl}")
    if min(f for f, _ in marks) >= 30 * 3600:          # timeline starting at 01:00:00:00
        marks = [(f - 30 * 3600, n) for f, n in marks]
    N = {p: G.frames(p) for p in G.parts}
    START, acc = {}, 0
    for p in G.parts:
        START[p] = acc; acc += N[p]
    out = []
    for f, name in marks:
        part = max(p for p in G.parts if f >= START[p] or p == min(G.parts))
        out.append((part, round((f - START[part]) / game.FR + G.OFFS[part], 1), name))
    return out


def period_pattern(G):
    """'<k>. Achtel Beginn' / '<k>. Achtel Ende ...' -> (k, 'start'|'end')"""
    pat = re.compile(r"^(\d+)\.\s*" + re.escape(G.pname) + r"\s+(Beginn|Ende)", re.I)

    def match(name):
        m = pat.match(name)
        return (int(m.group(1)), "start" if m.group(2).lower() == "beginn" else "end") if m else None
    return match
