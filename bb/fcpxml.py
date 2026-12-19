"""Build an FCPXML timeline for DaVinci Resolve: V1 = both halves, V2 = overlays,
markers at Achtel start/end and at every basket.
Usage: python fcpxml.py events_sync.csv periods.json OUT.fcpxml"""
import sys, csv, json
from urllib.parse import quote
from xml.sax.saxutils import quoteattr

evf, perf, out = sys.argv[1:4]
D = "D:/Video temp/Bären/"
FR = 30000 / 1001
OFFS = {1: 70.0, 2: 0.0}
N = {1: 50076, 2: 52174}          # frames usable per part (min of video/overlay)


def t(frames):
    return f"{int(frames) * 1001}/30000s"


def url(name):
    return "file:///" + quote(D + name, safe="/:")


ev = list(csv.DictReader(open(evf, encoding="utf-8-sig"), delimiter=";"))
P = {int(k): v for k, v in json.load(open(perf)).items()}

assets = [("r1", "Spiel_Teil1_2D.mp4", 1, True), ("r2", "Spiel_Teil2_2D.mp4", 2, True),
          ("r3", "Scoreboard_Teil1.mov", 1, False), ("r4", "Scoreboard_Teil2.mov", 2, False)]
x = ['<?xml version="1.0" encoding="UTF-8"?>', "<!DOCTYPE fcpxml>", '<fcpxml version="1.10">', "<resources>",
     '<format id="r0" name="FFVideoFormat1080p2997" frameDuration="1001/30000s" width="1920" height="1080"/>']
for rid, name, part, aud in assets:
    a = ' hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000"' if aud else ' hasAudio="0"'
    x.append(f'<asset id="{rid}" name={quoteattr(name.rsplit(".", 1)[0])} start="0s" duration="{t(N[part])}" '
             f'hasVideo="1" format="r0"{a}><media-rep kind="original-media" src={quoteattr(url(name))}/></asset>')
SN = 300                                   # stats insert: 10 s
for k in range(1, 9):
    x.append(f'<asset id="s{k}" name="Statistik_Achtel_{k}" start="0s" duration="{t(SN)}" hasVideo="1" format="r0" hasAudio="0">'
             f'<media-rep kind="original-media" src={quoteattr(url(f"Statistik/Statistik_Achtel_{k}.mov"))}/></asset>')
x.append(f'<asset id="s9" name="Endstand" start="0s" duration="{t(SN)}" hasVideo="1" format="r0" hasAudio="0">'
         f'<media-rep kind="original-media" src={quoteattr(url("Statistik/Endstand.mov"))}/></asset>')
x.append("</resources>")
tail = [k for k, p in P.items() if p["video"] == 2 and (p.get("end_estimated") or round((p["end"] - OFFS[2]) * FR) + SN > N[2])]
total = N[1] + N[2] + SN * (len(tail) + 1)
x += ['<library>', '<event name="Bären">', '<project name="Kettwig - MTG 41:57">',
      f'<sequence format="r0" duration="{t(total)}" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">',
      "<spine>"]
offset = 0
for part, vid, ovl in ((1, "r1", "r3"), (2, "r2", "r4")):
    x.append(f'<asset-clip ref="{vid}" offset="{t(offset)}" start="0s" duration="{t(N[part])}" '
             f'name="Halbzeit {part}" format="r0" tcFormat="NDF" audioRole="dialogue">')
    x.append(f'<asset-clip ref="{ovl}" lane="1" offset="0s" start="0s" duration="{t(N[part])}" name="Scoreboard {part}" format="r0"/>')
    for k, p in sorted(P.items()):            # stats insert at each Achtel end (in the pause)
        if p["video"] != part: continue
        f0 = round((p["end"] - OFFS[part]) * FR)
        if k in tail: continue                # video ends before the Achtel does -> after the video
        x.append(f'<asset-clip ref="s{k}" lane="2" offset="{t(f0)}" start="0s" duration="{t(SN)}" name="Statistik {k}. Achtel" format="r0"/>')
    marks = []
    for k, p in sorted(P.items()):
        if p["video"] != part: continue
        s2, e2 = p["start"] - OFFS[part], p["end"] - OFFS[part]
        if s2 > 0: marks.append((s2, f"{k}. Achtel Beginn"))
        if 0 < e2 < N[part] / FR and not p.get("end_estimated"): marks.append((e2, f"{k}. Achtel Ende - Pause"))
    for r in ev:
        if int(r["video"]) != part: continue
        tt = float(r["t_2d"])
        if 0 < tt < N[part] / FR:
            marks.append((tt, f"{r['team']} {r['event']} {r['score_home']}:{r['score_away']} {r['player']} "
                              f"(A{r['period']} {r['clock']}, {r['source']})"))
    for tt, txt in sorted(marks):
        x.append(f'<marker start="{t(round(tt * FR))}" duration="1001/30000s" value={quoteattr(txt)}/>')
    x.append("</asset-clip>")
    offset += N[part]
for k in sorted(tail) + [9]:                # after the last frame: stats of the last Achtel, then the end card
    x.append(f'<asset-clip ref="s{k}" offset="{t(offset)}" start="0s" duration="{t(SN)}" '
             f'name={quoteattr("Endstand" if k == 9 else f"Statistik {k}. Achtel")} format="r0"/>')
    offset += SN
x += ["</spine>", "</sequence>", "</project>", "</event>", "</library>", "</fcpxml>"]
open(out, "w", encoding="utf-8").write("\n".join(x))
print("written", out)
