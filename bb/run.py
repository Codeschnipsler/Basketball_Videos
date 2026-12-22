"""Run the whole pipeline for one game.

  python bb/run.py GAME                  2D videos + statistics + timeline for setting the markers
  python bb/run.py GAME --finish EDL     read the coloured marker EDL from Resolve (green/red = period
                                         start/end, yellow/blue = basket home/away), place the baskets,
                                         render overlays, timeline with overlays and stats + marker EDL
                                         (can be repeated with a corrected EDL)
  python bb/run.py GAME --preview PART T [DUR]   camera test clip (default 60 s) from source
                                         time T -> work/preview_<PART>.mp4
  options: --force (redo everything), --redo STAGE[,STAGE] (e.g. --redo cam1,render1),
           --only STAGE[,STAGE] (e.g. --only dbb: just read the screenshots), --list,
           --no-video (finish without rendering the final MP4)

Every stage is skipped if its outputs exist and nothing it depends on (input files, the
relevant part of game.json) has changed since the last run - so after an abort or a change
of e.g. the camera settings simply start it again.  Log: work/logs/.
"""
import hashlib, json, os, re, shutil, subprocess, sys, time
from pathlib import Path
import game, dbbread

BB = Path(__file__).resolve().parent
PY = sys.executable


class Stage:
    def __init__(self, name, label, args, outputs, inputs=(), key=None):
        self.name, self.label, self.args = name, label, [str(a) for a in args]
        self.outputs, self.inputs, self.key = [Path(o) for o in outputs], [Path(i) for i in inputs], key

    def stamp(self):
        ins = [(str(p), p.stat().st_size, int(p.stat().st_mtime)) if p.exists() else (str(p), None) for p in self.inputs]
        s = json.dumps([self.args, self.key, ins], sort_keys=True, default=str)
        return hashlib.sha256(s.encode()).hexdigest()


def stages(G, mode="check", edl=None, preview=None, video=True):
    S, w, o = [], G.w, G.o
    gd = G.dir
    parts = list(G.parts)
    team_key = [G.home, G.away, G.own_side, G.theme, G.footer, G.font, G.nper, G.plen, G.pname]
    common = [gd / "game.json"]
    if mode == "preview":
        p, t0, dur = preview
        return [Stage(f"det{p}", f"Personen erkennen, Teil {p} (GPU, lange)", ["detect.py", gd, p], [w(f"v{p}.npz")],
                      [G.parts[p]["video"]], [G.lens(p)[:2]]),
                Stage(f"cam{p}", f"Kamerapfad, Teil {p}", ["camera.py", gd, p], [w(f"v{p}_path.npz")],
                      [w(f"v{p}.npz")], [G.camera, G.court]),
                Stage(f"preview{p}", f"Probeclip Teil {p} ab {t0} s", ["render.py", gd, p, "--start", t0, "--dur", dur,
                      "--out", w(f"preview_{p}.mp4")], [w(f"preview_{p}.mp4")], [w(f"v{p}_path.npz")], [t0, dur, G.lens(p, native=True)[:2]])]
    if mode == "check":
        dbb = dbbread.needed(G)
        if dbb:
            shots = dbbread.screenshots(G)
            S.append(Stage("dbb", f"Spielbericht aus {len(shots)} Screenshots lesen (Claude API)", ["dbbread.py", gd],
                           [G.pbp], shots, ["subs"]))
        for p in parts:
            S.append(Stage(f"det{p}", f"Personen erkennen, Teil {p} (GPU, lange)", ["detect.py", gd, p], [w(f"v{p}.npz")],
                           [G.parts[p]["video"]], [G.lens(p)[:2]]))
            S.append(Stage(f"cam{p}", f"Kamerapfad, Teil {p}", ["camera.py", gd, p], [w(f"v{p}_path.npz")],
                           [w(f"v{p}.npz")], [G.camera, G.court]))
        for p in parts:
            S.append(Stage(f"render{p}", f"2D-Video rendern, Teil {p} (GPU, lange)", ["render.py", gd, p],
                           [o(f"Spiel_Teil{p}_2D.mp4")], [w(f"v{p}_path.npz"), G.parts[p]["video"]], [G.parts[p]["start"], G.lens(p, native=True)[:2]]))
    if mode == "finish":
        S.append(Stage("marks", "Marker einlesen, Körbe zuordnen", ["markimport.py", gd, edl],
                       [w("events_sync.csv"), w("periods.json")], [edl], [time.time()]))      # always
    ev = [w("events_sync.csv"), w("periods.json"), w("parts.json")]
    if mode == "finish":                           # inserts: statistics per period, whole game, end, intro
        for k in range(1, G.nper + 1):            # without achtel.json: score of the period only, no players
            S.append(Stage(f"stat{k}", f"Statistik {k}. {G.pname}", ["statcard.py", gd, k],
                           [o(f"Statistik/Statistik_{G.pname}_{k}.mov")], [G.achtel, G.pbp, G.kader_file], team_key + ["v4"]))
        S.append(Stage("stat0", "Statistik ganzes Spiel", ["statcard.py", gd, 0], [o("Statistik/Statistik_Spiel.mov")],
                       [G.achtel, G.pbp, G.kader_file], team_key + ["v4"]))
        S.append(Stage("end", f"Endstand ({G.pname}-Übersicht)", ["endcard.py", gd], [o("Statistik/Endstand.mov")],
                       [G.achtel, G.pbp], team_key + ["v5"]))
        S.append(Stage("intro", "Intro (Logos, Teams)", ["introcard.py", gd], [o("Statistik/Intro.mov")],
                       [Path(t["logo"]) for t in (G.home, G.away) if t.get("logo")],
                       team_key + [G.date, G.cfg.get("event")]))
    if mode == "finish":                           # overlays only for what is in the finished timeline
        S.append(Stage("ovl", f"Scoreboard-Overlays je {G.pname} (nur geänderte)", ["overlay.py", gd], [], ev,
                       team_key + [time.time()]))           # always - unchanged pieces are skipped inside
    if mode == "check":
        S.append(Stage("fcpxml", "Timeline zum Marker-Setzen (nur 2D-Videos)", ["fcpxml.py", gd, "--videos-only"],
                       [o(f"{G.title} 1 Marker setzen.fcpxml")], [o(f"Spiel_Teil{p}_2D.mp4") for p in parts],
                       [G.title, str(G.output), "v2"]))
        S[-1].args += ["--out", str(o(f"{G.title} 1 Marker setzen.fcpxml"))]
    if mode == "finish":
        S.append(Stage("edl", "Marker-EDL für Resolve (farbig)", ["mkedl.py", gd], [o(f"{G.title} 2 Final Kontroll-Marker.edl")], ev + [w("extra_marks.json")],
                       [G.title, G.pname, G.cfg.get("marker_colors"), "cut1"]))
        S.append(Stage("fcpxml", "Fertige Timeline (geschnitten, mit Overlays und Einblendungen)", ["fcpxml.py", gd],
                       [o(f"{G.title} 2 Final.fcpxml")], ev + sorted(G.output.glob("Scoreboard_*.mov"))
                       + sorted(G.output.glob("Statistik/*.mov")), [G.title, G.pname, str(G.output), time.time()]))      # always (quick)
        if video:
            S.append(Stage("video", "Fertiges Video rendern (MP4, H.264)", ["final.py", gd], [o(f"{G.title} Final.mp4")],
                           ev + [o(f"Spiel_Teil{p}_2D.mp4") for p in G.parts]
                           + sorted(f for f in G.output.glob("Scoreboard_*.mov") if "_in_Arbeit" not in f.name)
                           + sorted(G.output.glob("Statistik/*.mov")), [G.title, G.pname, G.gpu, "f1"]))
    return S


def preflight(G, mode):
    err, warn = [], []
    if G.shorts_note:
        warn.append(G.shorts_note)
    if G.periods_note():                           # ① may render on; the markers and ② need it right
        (err if mode == "finish" else warn).append(G.periods_note())
    if not shutil.which("ffmpeg"):
        err.append("ffmpeg nicht gefunden (PATH)")
    for p, pt in G.parts.items():
        if not Path(pt["video"]).exists():
            err.append(f"Video Teil {p} fehlt: {pt['video']}")
    if mode != "preview":
        shots = dbbread.screenshots(G)
        if not G.pbp.exists() and not shots:
            err.append(f"Spielbericht fehlt: {G.pbp} (oder Screenshots in {G.dir / 'screenshots'})")
        if G.pbp.exists() and shots and not dbbread.needed(G):
            warn.append("eigene Spielbericht-CSV vorhanden - Screenshots werden nicht ausgelesen")
        if dbbread.needed(G):
            try:
                import anthropic  # noqa: F401
            except ImportError:
                err.append("Paket 'anthropic' fehlt (pip install anthropic) - oder Spielbericht als CSV eintragen")
        elif not G.achtel.exists():
            warn.append(f"{G.achtel.name} fehlt: Spielerzahlen der Statistik-Einblendungen aus dem Spielbericht")
    if not G.court:
        err.append("Spielfeld-Polygon fehlt (Halle einrichten)")
    for t in (G.home, G.away):
        if not t.get("logo") or not Path(t["logo"]).exists():
            warn.append(f"Logo fehlt: {t.name}")
    if not Path(G.yolo).exists():
        warn.append(f"{G.yolo} fehlt - wird beim ersten Lauf heruntergeladen")
    kinds = {re.search(r"_(00|10)_", Path(pt["video"]).name).group(1) for pt in G.parts.values()
             if re.search(r"_(00|10)_", Path(pt["video"]).name)}
    if len(kinds) > 1:
        err.append("Die Videos mischen Linsen-Dateien (_00_ und _10_). Bei 5,7K/8K speichert Insta360 jede Linse "
                   "in einer eigenen Datei - für alle Teile die Dateien der Linse zum Spielfeld nehmen.")
    if G.gpu and mode in ("check", "preview"):
        r = subprocess.run([sys.executable, "-c", "import torch; print(torch.__version__, torch.cuda.is_available())"],
                           capture_output=True, text=True)
        out = (r.stdout or "").split()
        if len(out) < 2 or out[1] != "True":
            err.append(f"torch ohne Grafikkarte ({out[0] if out else 'nicht installiert'}). Installieren mit:\n"
                       "     venv\\Scripts\\pip uninstall -y torch torchvision\n"
                       "     venv\\Scripts\\pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128\n"
                       "   (oder im Reiter 'Spiel' die GPU abschalten - dann sehr langsam)")
    if not os.path.exists(G.font):
        warn.append(f"Schrift fehlt: {G.font}")
    return err, warn


def main(argv):
    argv = list(argv)
    edl = game.arg(argv, "--finish")
    redo = game.arg(argv, "--redo", "")
    only = game.arg(argv, "--only", "")
    pv = None
    if "--preview" in argv:
        j = argv.index("--preview"); rest = argv[j + 1:]
        pv = (int(rest[0]), float(rest[1]), float(rest[2]) if len(rest) > 2 and not rest[2].startswith("--") else 60.0)
        del argv[j:j + 1 + (3 if len(rest) > 2 and not rest[2].startswith("--") else 2)]
    force = "--force" in argv; argv = [a for a in argv if a != "--force"]
    only_list = "--list" in argv; argv = [a for a in argv if a != "--list"]
    video = "--no-video" not in argv; argv = [a for a in argv if a != "--no-video"]
    G = game.load(argv[0])
    mode = "finish" if edl else "preview" if pv else "check"
    if edl:
        edl = str(Path(edl).resolve())
    S = stages(G, mode, edl, pv, video)
    if only:
        S = [s for s in S if s.name in only.split(",")]
        if not S:
            if "dbb" in only.split(","):
                print("== Nichts auszulesen: Spielbericht ist schon aus diesen Screenshots gelesen (bzw. eigene oder "
                      "von Hand geänderte CSV, oder keine Screenshots). Für ein neues Auslesen pbp.csv umbenennen.",
                      flush=True); return 0
            print("FEHLER: kein passender Schritt für --only", only, flush=True); return 2
    if only_list:
        for s in S: print(f"{s.name:10s} {s.label}")
        return 0
    err, warn = preflight(G, mode)
    for x in warn: print("Hinweis:", x, flush=True)
    if err:
        for x in err: print("FEHLER:", x, flush=True)
        return 2
    stampd = G.w("stamps"); stampd.mkdir(exist_ok=True)
    logd = G.w("logs"); logd.mkdir(exist_ok=True)
    log = open(logd / time.strftime(f"{mode}_%Y%m%d_%H%M%S.log"), "w", encoding="utf-8")
    redo = set(filter(None, redo.split(",")))
    t_all = time.time()
    for i, s in enumerate(S, 1):
        sf = stampd / f"{s.name}.txt"
        st = s.stamp()
        fresh = all(p.exists() for p in s.outputs) and sf.exists() and sf.read_text() == st
        head = f"== [{i}/{len(S)}] {s.name}: {s.label}"
        if fresh and not force and s.name not in redo:
            print(head + " - aktuell, übersprungen", flush=True); log.write(head + " - skipped\n")
            continue
        print(head, flush=True); log.write(head + "\n"); log.flush()
        t0 = time.time()
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        pr = subprocess.Popen([PY, "-u", str(BB / s.args[0]), *s.args[1:]], cwd=BB, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env)
        for line in pr.stdout:
            print("   " + line.rstrip(), flush=True); log.write(line); log.flush()
        rc = pr.wait()
        if rc != 0:
            msg = f"== FEHLER in {s.name} (Code {rc}) - Details oben bzw. in {log.name}"
            print(msg, flush=True); log.write(msg + "\n")
            sf.unlink(missing_ok=True)
            return 1
        sf.write_text(s.stamp())                       # inputs may have been written by the stage itself
        print(f"   ({(time.time() - t0) / 60:.1f} min)", flush=True)
    if mode == "finish":
        shutil.copy(G.w("events_sync.csv"), G.o("Koerbe_Videozeiten.csv"))
    msg = {"check": f"== 2D-VIDEOS FERTIG ({(time.time() - t_all) / 60:.0f} min). In Resolve: '{G.title} 1 Marker setzen.fcpxml' "
                    f"importieren (Start-Timecode 00:00:00:00) und Marker setzen: grün = {G.pname} Beginn, "
                    f"rot = Ende, gelb = Korb {G.home.short}, blau = Korb {G.away.short} (jeder Freiwurf ein Marker). "
                    f"Dann Timeline-Marker als EDL exportieren und 'Marker übernehmen' wählen.",
           "finish": (f"== FERTIG: {G.o(G.title + ' Final.mp4')} (H.264, fertig zum Hochladen). Zur Kontrolle bzw. für "
                      f"Änderungen in Resolve: " if video else "== FERTIG. ") + f"In Resolve '{G.title} 2 Final.fcpxml' importieren (schon geschnitten: Intro, "
                     f"{G.pname}, Statistik, Endstand) und '{G.title} 2 Final Kontroll-Marker.edl' als Timeline-Marker dazu. Rosa = übrige "
                     f"Marker, 'PRÜFEN' = Korb ohne Marker (geschätzt). Korrektur: Marker verschieben/umfärben, als EDL "
                     f"exportieren und erneut 'Marker übernehmen' - sonst direkt rendern.",
           "preview": f"== PROBECLIP: {S[-1].outputs[0]}"}[mode]
    if only:
        msg = f"== FERTIG: {', '.join(s.label for s in S)}"
    print(msg, flush=True); log.write(msg + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
