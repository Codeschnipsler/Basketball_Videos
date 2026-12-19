# Basketball 360° → 2D Pipeline

Aus einer Insta360-Aufnahme (Dual-Fisheye, nur linke Linse) wird ein 2D-Video im TV-Stil
mit virtueller Kamera, Scoreboard-Overlay, Statistik-Einblendungen und Resolve-Timeline.
Erstes Spiel: Kettwig – MTG, U12, 6.12.2026.

## Ordner

| Ordner | Inhalt |
|---|---|
| `bb/` | Pipeline-Skripte (alle importieren ggf. `geo.py` aus demselben Ordner) + `court.json` der Halle Kettwig |
| `games/<datum>_<heim>-<gast>/` | Daten pro Spiel: `overrides.json` (Korrekturen für `sync.py`), `achtel.json` (Ergebnis/Einsatzzeiten pro Achtel), `roster.json` (lokal, **nicht** im Repo) |
| `assets/logos/` | Vereinslogos (PNG mit Alpha) |
| `experiments/audio/` | Versuche zur Korberkennung per Ton – Ergebnis: taugt nicht (AUC ≈ 0,5) |

Nicht im Repo (siehe `.gitignore`): Videos (`.insv`, `.mp4`, `.mov`), Zwischenergebnisse
(`.npz`, `.npy`, `out/`, `ovl/`), Modellgewichte (`yolov8m.pt` liegt lokal neben `bb/detect.py`),
`roster.json` mit Namen der Kinder.

## Umgebung

Python mit torch (CUDA), ultralytics, opencv, scipy, matplotlib, pillow (`requirements.txt`);
ffmpeg mit NVENC/CUDA. Schrift: Bahnschrift (Windows).

## Ablauf

1. `detect.py` – Personen im Panorama (5 fps) → `camera.py` – Kamerapfad → `render.py` – 2D-Video
   (zusammen in `pipeline.sh`; Debug-Bilder mit `dbg.py` / `viz.py`)
2. `sbextract.py` + `sbanalyze.py` – Scoreboard-Änderungen; `sync.py` – Körbe aus Spielbericht zuordnen
3. `mkedl.py` – Marker-EDL für Resolve, `fcpxml.py` – Timeline
4. In Resolve Achtel-/Viertel-Marker prüfen, Marker-EDL exportieren
5. `edlimport.py` – korrigierte EDL einlesen → `overlay.py` – Scoreboard rendern (`from_edl.sh`)
6. `statcard.py` (Statistik nach jedem Achtel), `endcard.py` (Endstand)

## Für das nächste Spiel ändern

- **Mehr Sicherheitsrahmen beim Zoom** (`camera.py`): bei Fast Breaks läuft der Ballführende
  aus dem Bild, Korb nicht sichtbar. Ideen: hfov-Rand 12° → ~20°, `span * 1.1` → ~1.25,
  min/max-Yaw nicht nur über die 8 Spieler, sondern Ausreißer (schnellster Spieler) mitnehmen,
  Glättung asymmetrisch (Rauszoomen schnell, Reinzoomen langsam).
- **Scoreboard-Verzug:** Punkte erscheinen ~3–4 s nach dem Korb (Median 3,4 s) → `LAG = 3.0` in `sync.py`.
- **Prüfung:** Mit korrekten Achtelgrenzen lagen 23 von 33 scoreboard-zugeordneten Körben
  innerhalb 5 s; die rein geschätzten („model“, gelb) lagen bis 55 s daneben → gelbe Marker mitprüfen.
- **Ton** taugt nicht zur Korberkennung (getestet, AUC ≈ 0,5).
- **Hart kodiert** (pro Spiel anpassen): Spielfeld-Polygon `court.json` (pro Halle), Startversatz
  `OFFS`, Längen `N`/`LEN2D`/`VID_LEN`, Teams/Farben/Logos, 8 Achtel à 5 min, Scoreboard-Crop in
  `sbextract.py`, absolute Windows-Pfade (Scratchpad, `D:/Video temp/Bären/`, Fonts).
- Falsch gezählte Körbe: in overrides `"notes": {"26:45": "fälschlicherweise gezählt"}`.
