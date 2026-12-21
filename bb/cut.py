"""Layout of the finished (already cut) timeline - shared by fcpxml.py, mkedl.py and markimport.py.

  intro card (logos, names) -> tip-off, 1st period -> stats card of the period -> tip-off of the
  next period -> ... -> stats card of the last period -> stats of the whole game -> period overview

Times before the first green marker and between a red and the next green marker are cut out. The
cut lies in the middle of the stats card (opaque there), so the stinger hides it; the card starts
at the red marker, the next green marker is reached right when the card has swept out.
All positions in frames; g = frame in the rendered parts one after another, tl = frame in the timeline."""
import game

NF = 300          # stats / end card: 10 s
NI = 180          # intro card: 6 s (opaque from the first frame)
TIN = 24          # stinger in/out
MID = NF // 2     # the cut under the card


def starts(G):
    N = {p: G.frames(p) for p in G.parts}
    S, acc = {}, 0
    for p in G.parts:
        S[p] = acc; acc += N[p]
    return N, S, acc


def gframe(G, S, part, ts):
    return S[part] + round((ts - G.OFFS[part]) * game.FR)


def title(G):
    return f"{G.title} 2 Final"


def layout(G, P):
    """P: periods.json as dict {k: {...}}. Returns dict(segs=[(tl, g0, g1)], gaps=[(tl, n)],
    cards=[(tl, n, kind, k)], total). kind: intro / stat / game / end."""
    N, S, TOT = starts(G)
    per = sorted(P)
    gs = {k: gframe(G, S, P[k]["video"], P[k]["start"]) for k in per}
    ge = {k: gframe(G, S, P[k].get("end_video", P[k]["video"]), P[k]["end"]) for k in per}
    segs, gaps, cards = [], [], [(0, NI, "intro", 0)]
    pre = max(0, min(NI, gs[per[0]]))
    if pre < NI: gaps.append((0, NI - pre))
    tl_a, g_a = NI - pre, gs[per[0]] - pre
    for i, k in enumerate(per):
        tk = tl_a + ge[k] - g_a                       # card starts at the red marker
        cards.append((tk, NF, "stat", k))
        if i + 1 < len(per):
            nxt = gs[per[i + 1]]
            if nxt - ge[k] >= NF:                     # pause long enough: cut it out under the card
                g_end = ge[k] + MID
                segs.append((tl_a, g_a, g_end))
                tl_a, g_a = tl_a + g_end - g_a, nxt - (NF - MID)
            continue
        cards += [(tk + NF - TIN, NF, "game", 0), (tk + 2 * (NF - TIN), NF, "end", 0)]
        total = tk + 3 * NF - 3 * TIN                 # ends on the opaque period overview
        g_end = min(TOT, g_a + total - tl_a)
        segs.append((tl_a, g_a, g_end))
        tl_e = tl_a + g_end - g_a
        if tl_e < total: gaps.append((tl_e, total - tl_e))
    return dict(segs=segs, gaps=gaps, cards=cards, total=total, N=N, S=S, gs=gs)


def pieces(G, L):
    """the timeline's base track in order: [tl, n, "clip", part, src_frame, g0 of its segment, frame in
    the segment] - clips split at the part boundaries - and [tl, n, "gap", None, 0, None, 0]"""
    N, S, _ = starts(G)
    out = []
    for tl, g0, g1 in L["segs"]:
        g = g0
        while g < g1:
            part = max(p for p in G.parts if g >= S[p])
            e = min(g1, S[part] + N[part])
            out.append([tl + g - g0, e - g, "clip", part, g - S[part], g0, g - g0]); g = e
    out += [[tl, n, "gap", None, 0, None, 0] for tl, n in L["gaps"]]
    return sorted(out, key=lambda x: x[0])


def g2tl(L, g):
    for tl, g0, g1 in L["segs"]:
        if g0 <= g < g1:
            return tl + g - g0
    return None


def tl2g(L, tl):
    for t0, g0, g1 in L["segs"]:
        if t0 <= tl < t0 + g1 - g0:
            return g0 + tl - t0
    return None


def part_of(G, L, g):
    """global frame -> (part, source seconds)"""
    S = L["S"]
    part = max(p for p in G.parts if g >= S[p] or p == min(G.parts))
    return part, round((g - S[part]) / game.FR + G.OFFS[part], 2)


def overlay_file(G, L, g0):
    """scoreboard overlay of the timeline piece starting at global frame g0: named after the first
    period in it"""
    seg = next(s for s in L["segs"] if s[1] == g0)
    k = min((k for k, g in L["gs"].items() if seg[1] <= g < seg[2]), default=0)
    return f"Scoreboard_{G.pname}_{k}.mov"


def card_file(G, kind, k):
    return {"intro": "Statistik/Intro.mov", "game": "Statistik/Statistik_Spiel.mov",
            "end": "Statistik/Endstand.mov"}.get(kind, f"Statistik/Statistik_{G.pname}_{k}.mov")


def card_name(G, kind, k):
    return {"intro": "Intro", "game": "Statistik Spiel", "end": "Endstand"}.get(kind, f"Statistik {k}. {G.pname}")
