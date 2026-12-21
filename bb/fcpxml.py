"""Build an FCPXML timeline for DaVinci Resolve.
  default: the finished, already cut timeline (cut.py): intro card -> periods (without the time
           before the tip-off and the pauses) with the scoreboard overlay, stats card after every
           period (hides the cut), stats of the whole game and the period overview at the end
  --videos-only: all 2D videos one after another, uncut (for setting the markers)
The markers come separately as EDL (mkedl.py), with colours.
Usage: python fcpxml.py GAME [--periods JSON] [--out FCPXML] [--videos-only]
Media in the output folder: Spiel_Teil<p>_2D.mp4, Scoreboard_<Achtel>_<k>.mov, Statistik/*.mov"""
import sys, json
from urllib.parse import quote
from xml.sax.saxutils import quoteattr
import game, cut

argv = sys.argv[1:]
perf = game.arg(argv, "--periods"); out = game.arg(argv, "--out"); game.arg(argv, "--events")
vonly = "--videos-only" in argv
G = game.load(argv[0])
perf = perf or G.w("periods.json")
out = out or G.o(f"{G.title} 2 Final.fcpxml")
D = G.output.as_posix().rstrip("/") + "/"


def t(frames):
    return f"{int(frames) * 1001}/30000s"


def have(name):
    return (G.output / name).exists()


def url(name):
    return "file:///" + quote((D + name).lstrip("/"), safe="/:")


N, S, TOT = cut.starts(G)
sc = [r for r in G.read_pbp() if r["event"] in game.POINTS] if G.pbp.exists() else []
sh, sa = (sc[-1]["score_home"], sc[-1]["score_away"]) if sc else (0, 0)       # final score from the report
if vonly:
    L = dict(segs=[(S[p], S[p], S[p] + N[p]) for p in G.parts], gaps=[], cards=[], total=TOT)
    name = f"{G.title} 1 Marker setzen"
else:
    L = cut.layout(G, {int(k): v for k, v in json.load(open(perf)).items()})
    name = f"{cut.title(G)} {sh}:{sa}"

x = ['<?xml version="1.0" encoding="UTF-8"?>', "<!DOCTYPE fcpxml>", '<fcpxml version="1.10">', "<resources>",
     '<format id="r0" name="FFVideoFormat1080p2997" frameDuration="1001/30000s" width="1920" height="1080"/>']
for part in G.parts:
    nm = f"Spiel_Teil{part}_2D.mp4"
    x.append(f'<asset id="v{part}" name={quoteattr(nm[:-4])} start="0s" duration="{t(N[part])}" hasVideo="1" format="r0" '
             f'hasAudio="1" audioSources="1" audioChannels="2" audioRate="48000">'
             f'<media-rep kind="original-media" src={quoteattr(url(nm))}/></asset>')
ovl = {}                                          # scoreboard overlay per timeline piece (overlay.py)
for i, (tl, g0, g1) in enumerate([] if vonly else L["segs"]):
    nm = cut.overlay_file(G, L, g0)
    if not have(nm): continue
    ovl[g0] = (f"o{i}", nm)
    x.append(f'<asset id="o{i}" name={quoteattr(nm[:-4])} start="0s" duration="{t(g1 - g0)}" hasVideo="1" format="r0" '
             f'hasAudio="0"><media-rep kind="original-media" src={quoteattr(url(nm))}/></asset>')
cards = [c for c in L["cards"] if have(cut.card_file(G, c[2], c[3]))]
missing = [cut.card_file(G, c[2], c[3]) for c in L["cards"] if c not in cards]
for i, (tl, n, kind, k) in enumerate(cards):
    f = cut.card_file(G, kind, k)
    x.append(f'<asset id="c{i}" name={quoteattr(f.rsplit("/", 1)[-1][:-4])} start="0s" duration="{t(n)}" hasVideo="1" '
             f'format="r0" hasAudio="0"><media-rep kind="original-media" src={quoteattr(url(f))}/></asset>')
x.append("</resources>")

# spine: video clips (split at the part boundaries) and gaps, each with its connected clips
spine = []                                        # [tl, n, kind, part, src_frame, overlay, overlay_frame]
for tl, g0, g1 in L["segs"]:
    g = g0
    while g < g1:
        part = max(p for p in G.parts if g >= S[p])
        e = min(g1, S[part] + N[part])
        spine.append([tl + g - g0, e - g, "clip", part, g - S[part], ovl.get(g0), g - g0]); g = e
for tl, n in L["gaps"]:
    spine.append([tl, n, "gap", None, 0, None, 0])
spine.sort()
kids = {i: [] for i in range(len(spine))}
for i, (tl, n, kind, part, src, ov, of) in enumerate(spine):
    if ov:
        kids[i].append(f'<asset-clip ref="{ov[0]}" lane="1" offset="{t(src)}" start="{t(of)}" duration="{t(n)}" '
                       f'name={quoteattr(ov[1][:-4].replace("_", " "))} format="r0"/>')
for j, (tl, n, kind, k) in enumerate(cards):
    i = max((i for i, s in enumerate(spine) if s[0] <= tl), default=0)
    s = spine[i]
    lane = 2 + (kind in ("game", "end")) + (kind == "end")      # end sequence: later cards on top
    kids[i].append(f'<asset-clip ref="c{j}" lane="{lane}" offset="{t(s[4] + tl - s[0])}" start="0s" duration="{t(n)}" '
                   f'name={quoteattr(cut.card_name(G, kind, k))} format="r0"/>')

x += ['<library>', f'<event name={quoteattr(G.own.name)}>', f'<project name={quoteattr(name)}>',
      f'<sequence format="r0" duration="{t(L["total"])}" tcStart="0s" tcFormat="NDF" audioLayout="stereo" audioRate="48k">',
      "<spine>"]
for i, (tl, n, kind, part, src, ov, of) in enumerate(spine):
    if kind == "gap":
        x.append(f'<gap name="Gap" offset="{t(tl)}" start="0s" duration="{t(n)}">')
        x += kids[i]; x.append("</gap>")
    else:
        x.append(f'<asset-clip ref="v{part}" offset="{t(tl)}" start="{t(src)}" duration="{t(n)}" '
                 f'name="Teil {part}" format="r0" tcFormat="NDF" audioRole="dialogue">')
        x += kids[i]; x.append("</asset-clip>")
x += ["</spine>", "</sequence>", "</project>", "</event>", "</library>", "</fcpxml>"]
open(out, "w", encoding="utf-8").write("\n".join(x))
print(f"{name}: {L['total'] / game.FR / 60:.1f} min ({len(spine)} Clips, {len(cards)} Einblendungen) -> {out}")
for m in missing:
    print("  fehlt (nicht in der Timeline):", m)
