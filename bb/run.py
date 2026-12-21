"""Run the whole pipeline for one game.

  python bb/run.py GAME                  everything up to the manual check in Resolve
  python bb/run.py GAME --periods EDL    after the period check: fix the period boundaries from
                                         the marker EDL, place the baskets, new markers for the basket check
  python bb/run.py GAME --finish EDL     after the basket check: read the corrected marker EDL,
                                         render overlays, rebuild timeline + markers
  python bb/run.py GAME --preview PART T [DUR]   camera test clip (default 60 s) from source
                                         time T -> work/preview_<PART>.mp4
  options: --force (redo everything), --redo STAGE[,STAGE] (e.g. --redo cam1,render1),
           --only STAGE[,STAGE] (e.g. --only dbb: just read the screenshots), --list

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


def stages(G, mode="check", edl=None, preview=None):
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
                           [G.pbp], shots, [G.home.short, G.away.short, G.nper]))
        for p in parts:
            S.append(Stage(f"sb{p}", f"Anzeigetafel ausschneiden, Teil {p}", ["sbextract.py", gd, p], [w(f"sb{p}.npy")],
                           [G.parts[p]["video"]],
                           [G.scoreboard, G.lens(p)[:2], G.cfg.get("scoreboard_ref"), G.cfg.get("scoreboard_margin", 40), "track1"]))
            S.append(Stage(f"sig{p}", f"Anzeigetafel auswerten, Teil {p}", ["sbanalyze.py", gd, p], [w(f"a{p}_sig.npz")],
                           [w(f"sb{p}.npy")], [G.scoreboard]))
        for p in parts:
            S.append(Stage(f"det{p}", f"Personen erkennen, Teil {p} (GPU, lange)", ["detect.py", gd, p], [w(f"v{p}.npz")],
                           [G.parts[p]["video"]], [G.lens(p)[:2]]))
            S.append(Stage(f"cam{p}", f"Kamerapfad, Teil {p}", ["camera.py", gd, p], [w(f"v{p}_path.npz")],
                           [w(f"v{p}.npz")], [G.camera, G.court]))
        S.append(sync_stage(G, gd, parts, w))
        if G.achtel.exists() or dbb:
            for k in range(1, G.nper + 1):
                S.append(Stage(f"stat{k}", f"Statistik {k}. {G.pname}", ["statcard.py", gd, k],
                               [o(f"Statistik/Statistik_{G.pname}_{k}.mov")], [G.achtel, G.pbp, G.kader_file], team_key))
        S.append(Stage("end", "Endstand", ["endcard.py", gd], [o("Statistik/Endstand.mov")],
                       [G.achtel, G.pbp], team_key))
        for p in parts:
            S.append(Stage(f"render{p}", f"2D-Video rendern, Teil {p} (GPU, lange)", ["render.py", gd, p],
                           [o(f"Spiel_Teil{p}_2D.mp4")], [w(f"v{p}_path.npz"), G.parts[p]["video"]], [G.parts[p]["start"], G.lens(p, native=True)[:2]]))
    if mode == "periods":                               # after the period check
        S.append(Stage("periods", f"{G.pname}-Grenzen aus der Marker-EDL übernehmen", ["periodimport.py", gd, edl],
                       [G.overrides], [edl], [time.time()]))                  # always
        S.append(sync_stage(G, gd, parts, w))
    if mode == "finish":
        S.append(Stage("edlimport", "Korrigierte Marker einlesen", ["edlimport.py", gd, edl],
                       [w("events_sync.csv")], [edl], [time.time()]))           # always
    ev = [w("events_sync.csv"), w("periods.json"), w("parts.json")]
    for p in (parts if mode == "finish" else []):      # overlays only after the check
        S.append(Stage(f"ovl{p}", f"Scoreboard-Overlay, Teil {p}", ["overlay.py", gd, p], [o(f"Scoreboard_Teil{p}.mov")],
                       ev, team_key))
    po = ["--periods-only"] if mode == "check" else []   # first check: only the period boundaries
    what = f"nur {G.pname}-Grenzen" if po else "alle Marker"
    S.append(Stage("edl", f"Marker-EDL für Resolve ({what})", ["mkedl.py", gd, *po], [o(f"{G.title} Marker.edl")], ev,
                   [G.title, G.pname]))
    S.append(Stage("fcpxml", "Timeline für Resolve", ["fcpxml.py", gd, *po], [o(f"{G.title} Timeline.fcpxml")], ev,
                   [G.title, G.pname, str(G.output)]))
    return S


def sync_stage(G, gd, parts, w):
    return Stage("sync", "Körbe aus dem Spielbericht zuordnen", ["sync.py", gd],
                 [w("events_sync.csv"), w("periods.json")],
                 [G.pbp, G.overrides] + [w(f"v{p}_path.npz") for p in parts] + [w(f"a{p}_sig.npz") for p in parts],
                 [G.cfg["parts"], G.nper, G.plen])


def preflight(G, mode):
    err, warn = [], []
    if not shutil.which("ffmpeg"):
        err.append("ffmpeg nicht gefunden (PATH)")
    for p, pt in G.parts.items():
        if not Path(pt["video"]).exists():
            err.append(f"Video Teil {p} fehlt: {pt['video']}")
        if not pt["periods"]:
            err.append(f"Teil {p}: keine {G.pname} zugeordnet")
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
            warn.append(f"{G.achtel.name} fehlt: keine Statistik-Einblendungen, Endstand aus dem Spielbericht")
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
    pedl = game.arg(argv, "--periods")
    redo = game.arg(argv, "--redo", "")
    only = game.arg(argv, "--only", "")
    pv = None
    if "--preview" in argv:
        j = argv.index("--preview"); rest = argv[j + 1:]
        pv = (int(rest[0]), float(rest[1]), float(rest[2]) if len(rest) > 2 and not rest[2].startswith("--") else 60.0)
        del argv[j:j + 1 + (3 if len(rest) > 2 and not rest[2].startswith("--") else 2)]
    force = "--force" in argv; argv = [a for a in argv if a != "--force"]
    only_list = "--list" in argv; argv = [a for a in argv if a != "--list"]
    G = game.load(argv[0])
    mode = "finish" if edl else "periods" if pedl else "preview" if pv else "check"
    edl = edl or pedl
    if edl:
        edl = str(Path(edl).resolve())
    S = stages(G, mode, edl, pv)
    if only:
        S = [s for s in S if s.name in only.split(",")]
        if not S:
            if "dbb" in only.split(","):
                print("== Eigene oder von Hand geänderte Spielbericht-CSV vorhanden (bzw. keine Screenshots) - "
                      "es wird nichts ausgelesen.", flush=True); return 0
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
    msg = {"check": f"== BEREIT ZUR KONTROLLE DER {G.pname.upper()} ({(time.time() - t_all) / 60:.0f} min). In Resolve: "
                    f"Timeline '{G.title} Timeline.fcpxml' importieren (Start-Timecode 00:00:00:00), "
                    f"'{G.title} Marker.edl' als Timeline-Marker importieren, nur die {G.pname}-Grenzen "
                    f"(grün Beginn, rot Ende) auf die richtige Stelle schieben, Marker als EDL exportieren und "
                    f"'{G.pname} übernehmen' wählen.",
           "periods": f"== BEREIT ZUR KONTROLLE DER KÖRBE. In Resolve: Timeline neu importieren und "
                      f"'{G.title} Marker.edl' als Timeline-Marker importieren, Körbe prüfen (gelb = nur geschätzt), "
                      f"Marker als EDL exportieren und 'Nach Kontrolle fertigstellen'.",
           "finish": f"== FERTIG. Overlays, Timeline und Marker im Ausgabeordner {G.output} sind aktualisiert.",
           "preview": f"== PROBECLIP: {S[-1].outputs[0]}"}[mode]
    if only:
        msg = f"== FERTIG: {', '.join(s.label for s in S)}"
    print(msg, flush=True); log.write(msg + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
