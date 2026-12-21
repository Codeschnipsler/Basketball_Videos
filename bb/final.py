"""Render the finished timeline (the same layout as the "2 Final" FCPXML, cut.py) straight to an MP4
(H.264 + AAC), without DaVinci Resolve: 2D videos without the pauses, scoreboard overlay per period,
intro, stats cards, end cards on top.
Usage: python final.py GAME [--out MP4] [--periods JSON] [--from S --dur S]   (--from/--dur: test excerpt)
GPU (game.json "gpu"): h264_nvenc, else libx264."""
import sys, json, re, subprocess, time
import game, cut

argv = sys.argv[1:]
out = game.arg(argv, "--out"); perf = game.arg(argv, "--periods")
t_from = game.arg(argv, "--from", 0.0, float); t_dur = game.arg(argv, "--dur", None, float)
G = game.load(argv[0])
perf = perf or G.w("periods.json")
L = cut.layout(G, {int(k): v for k, v in json.load(open(perf)).items()})
out = out or G.o(f"{G.title} Final.mp4")
FR = game.FR
fr = lambda n: f"{n / FR:.6f}"

inp, flt, base = [], [], []


def add_input(args):
    inp.extend(args); return sum(a == "-i" for a in inp) - 1


missing = []
for tl, n, kind, part, src, g0, of in cut.pieces(G, L):                # base track: clips and black gaps
    if kind == "clip":
        i = add_input(["-ss", fr(src), "-t", fr(n + 2), "-i", str(G.o(f"Spiel_Teil{part}_2D.mp4"))])
        v, a = f"{i}:v", f"{i}:a"
    else:
        i = add_input(["-f", "lavfi", "-t", fr(n + 2), "-i", "color=c=black:s=1920x1080:r=30000/1001"])
        j = add_input(["-f", "lavfi", "-t", fr(n + 2), "-i", "anullsrc=r=48000:cl=stereo"])
        v, a = f"{i}:v", f"{j}:a"
    k = len(base)
    flt.append(f"[{v}]fps=30000/1001,scale=1920:1080,setsar=1,format=yuv420p,trim=end_frame={n},"
               f"setpts=PTS-STARTPTS[v{k}]")
    flt.append(f"[{a}]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
               f"atrim=end_sample={round(n / FR * 48000)},asetpts=PTS-STARTPTS[a{k}]")
    base.append(k)
flt.append("".join(f"[v{k}][a{k}]" for k in base) + f"concat=n={len(base)}:v=1:a=1[bv][ba]")

layers = []                                       # (lane, tl, n, file): overlays below the cards
for tl, g0, g1 in L["segs"]:
    layers.append((1, tl, g1 - g0, cut.overlay_file(G, L, g0)))
for tl, n, kind, k in L["cards"]:
    layers.append((2 + (kind in ("game", "end")) + (kind == "end"), tl, n, cut.card_file(G, kind, k)))
cur = "bv"
for m, (lane, tl, n, f) in enumerate(sorted(layers)):
    if not (G.output / f).exists():
        missing.append(f); continue
    i = add_input(["-i", str(G.output / f)])
    flt.append(f"[{i}:v]trim=end_frame={n},setpts=PTS-STARTPTS+{fr(tl)}/TB[l{m}]")
    flt.append(f"[{cur}][l{m}]overlay=eof_action=pass:repeatlast=0:format=auto[o{m}]")
    cur = f"o{m}"
if missing:
    sys.exit("fehlt: " + ", ".join(missing) + " - erst die Schritte davor laufen lassen (②)")

total = L["total"]
if t_dur:                                         # test excerpt
    flt.append(f"[{cur}]trim=start={t_from}:duration={t_dur},setpts=PTS-STARTPTS[fv]")
    flt.append(f"[ba]atrim=start={t_from}:duration={t_dur},asetpts=PTS-STARTPTS[fa]")
    cur, aud, total = "fv", "fa", round(t_dur * FR)
else:
    aud = "ba"
venc = (["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-b:v", "0"] if G.gpu
        else ["-c:v", "libx264", "-preset", "medium", "-crf", "20"])
tmp = out.with_name(out.stem + "_in_Arbeit.mp4")
cmd = ["ffmpeg", "-v", "error", "-y", "-nostdin", *inp, "-filter_complex", ";\n".join(flt),
       "-map", f"[{cur}]", "-map", f"[{aud}]", "-frames:v", str(total), *venc, "-pix_fmt", "yuv420p",
       "-r", "30000/1001", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
       "-progress", "pipe:1", "-nostats", str(tmp)]
print(f"{out.name}: {total / FR / 60:.1f} min, {len(base)} Stücke, {len(layers)} Einblendungen", flush=True)
t0, last = time.time(), 0
p = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)
for line in p.stdout:
    m = re.match(r"frame=(\d+)", line)
    if m and time.time() - last > 30:
        last = time.time(); f = int(m.group(1))
        print(f"   {f / total * 100:3.0f} %  ({f / FR / 60:.1f} von {total / FR / 60:.1f} min, "
              f"{f / FR / max(1, time.time() - t0):.1f}x Echtzeit)", flush=True)
if p.wait() != 0:
    sys.exit("ffmpeg fehlgeschlagen")
try:
    tmp.replace(out)
except PermissionError:
    sys.exit(f"FEHLER: {out.name} ist in einem anderen Programm geöffnet (Player/Resolve) - schließen und "
             f"die fertige Datei {tmp.name} von Hand umbenennen oder ② erneut starten")
print(f"fertig: {out} ({(time.time() - t0) / 60:.0f} min)")
