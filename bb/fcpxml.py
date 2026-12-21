"""Build an FCPXML timeline for DaVinci Resolve: V1 = all parts, V2 = scoreboard overlays,
V3 = stats inserts; markers at period start/end and at every basket.
Usage: python fcpxml.py GAME [--events CSV] [--periods JSON] [--out FCPXML] [--periods-only]
Media are referenced in the output folder: Spiel_Teil<p>_2D.mp4, Scoreboard_Teil<p>.mov,
Statistik/Statistik_<Name>_<k>.mov, Statistik/Endstand.mov"""
import sys, csv, json
from urllib.parse import quote
from xml.sax.saxutils import quoteattr
import game

argv = sys.argv[1:]
evf = game.arg(argv, "--events"); perf = game.arg(argv, "--periods"); out = game.arg(argv, "--out")
ponly = "--periods-only" in argv          # first check: only the period boundaries (also estimated ones)
G = game.load(argv[0])
evf = evf or G.w("events_sync.csv"); perf = perf or G.w("periods.json")
out = out or G.o(f"{G.title} Timeline.fcpxml")
D = G.output.as_posix().rstrip("/") + "/"
FR = game.FR
OFFS = G.OFFS
N = {p: G.frames(p) for p in G.parts}          # frames usable per part
LAST = max(G.parts)


def t(frames):
    return f"{int(frames) * 1001}/30000s"


def have(name):
    """only media that exist go into the timeline (overlays come after the check, stats need achtel.json)"""
    return (G.output / name).exists()


def statname(k):
    return "Statistik/Endstand.mov" if k == 0 else f"Statistik/Statistik_{G.pname}_{k}.mov"


def url(name):
    return "file:///" + quote((D + name).lstrip("/"), safe="/:")


ev = list(csv.DictReader(open(evf, encoding="utf-8-sig"), delimiter=";"))
P = {int(k): v for k, v in json.load(open(perf)).items()}
sh, sa = (ev[-1]["score_home"], ev[-1]["score_away"]) if ev else (0, 0)

x = ['<?xml version="1.0" encoding="UTF-8"?>', "<!DOCTYPE fcpxml>", '<fcpxml version="1.10">', "<resources>",
     '<format id="r0" name="FFVideoFormat1080p2997" frameDuration="1001/30000s" width="1920" height="1080"/>']
for part in G.parts:
    for rid, name, aud in ((f"v{part}", f"Spiel_Teil{part}_2D.mp4", True), (f"o{part}", f"Scoreboard_Teil{part}.mov", False)):
        if not aud and not have(name): continue
        a = ' hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000"' if aud else ' hasAudio="0"'
        x.append(f'<asset id="{rid}" name={quoteattr(name.rsplit(".", 1)[0])} start="0s" duration="{t(N[part])}" '
                 f'hasVideo="1" format="r0"{a}><media-rep kind="original-media" src={quoteattr(url(name))}/></asset>')
SN = 300                                   # stats insert: 10 s
for k in [k for k in list(range(1, G.nper + 1)) if have(statname(k))]:
    x.append(f'<asset id="s{k}" name="Statistik_{G.pname}_{k}" start="0s" duration="{t(SN)}" hasVideo="1" format="r0" hasAudio="0">'
             f'<media-rep kind="original-media" src={quoteattr(url(f"Statistik/Statistik_{G.pname}_{k}.mov"))}/></asset>')
if have(statname(0)): x.append(f'<asset id="s0" name="Endstand" start="0s" duration="{t(SN)}" hasVideo="1" format="r0" hasAudio="0">'
         f'<media-rep kind="original-media" src={quoteattr(url("Statistik/Endstand.mov"))}/></asset>')
x.append("</resources>")
tail = [k for k, p in P.items() if p["video"] == LAST and (p.get("end_estimated") or round((p["end"] - OFFS[LAST]) * FR) + SN > N[LAST])]
after = [k for k in sorted(tail) + [0] if have(statname(k))]
total = sum(N.values()) + SN * len(after)
x += ['<library>', f'<event name={quoteattr(G.own.name)}>', f'<project name={quoteattr(f"{G.title} {sh}:{sa}")}>',
      f'<sequence format="r0" duration="{t(total)}" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">',
      "<spine>"]
offset = 0
for part in G.parts:
    x.append(f'<asset-clip ref="v{part}" offset="{t(offset)}" start="0s" duration="{t(N[part])}" '
             f'name="Teil {part}" format="r0" tcFormat="NDF" audioRole="dialogue">')
    if have(f"Scoreboard_Teil{part}.mov"): x.append(f'<asset-clip ref="o{part}" lane="1" offset="0s" start="0s" duration="{t(N[part])}" name="Scoreboard {part}" format="r0"/>')
    for k, p in sorted(P.items()):            # stats insert at each period end (in the pause)
        if p["video"] != part: continue
        f0 = round((p["end"] - OFFS[part]) * FR)
        if k in tail or not have(statname(k)): continue   # video ends before the period does -> after the video
        x.append(f'<asset-clip ref="s{k}" lane="2" offset="{t(f0)}" start="0s" duration="{t(SN)}" name="Statistik {k}. {G.pname}" format="r0"/>')
    marks = []
    for k, p in sorted(P.items()):
        if p["video"] != part: continue
        s2, e2 = p["start"] - OFFS[part], p["end"] - OFFS[part]
        if s2 > 0: marks.append((s2, f"{k}. {G.pname} Beginn"))
        if 0 < e2 < N[part] / FR and (ponly or not p.get("end_estimated")):
            marks.append((e2, f"{k}. {G.pname} Ende" + (" (geschätzt)" if p.get("end_estimated") else " - Pause")))
    for r in ([] if ponly else ev):
        if int(r["video"]) != part: continue
        tt = float(r["t_2d"])
        if 0 < tt < N[part] / FR:
            marks.append((tt, f"{r['team']} {r['event']} {r['score_home']}:{r['score_away']} {r['player']} "
                              f"(A{r['period']} {r['clock']}, {r['source']})"))
    for tt, txt in sorted(marks):
        x.append(f'<marker start="{t(round(tt * FR))}" duration="1001/30000s" value={quoteattr(txt)}/>')
    x.append("</asset-clip>")
    offset += N[part]
for k in after:                             # after the last frame: stats of the last period(s), then the end card
    x.append(f'<asset-clip ref="s{k}" offset="{t(offset)}" start="0s" duration="{t(SN)}" '
             f'name={quoteattr("Endstand" if k == 0 else f"Statistik {k}. {G.pname}")} format="r0"/>')
    offset += SN
x += ["</spine>", "</sequence>", "</project>", "</event>", "</library>", "</fcpxml>"]
open(out, "w", encoding="utf-8").write("\n".join(x))
print("written", out)
