# Basketball 360° → 2D Pipeline

Aus einer Insta360-Aufnahme (Dual-Fisheye, nur linke Linse) wird ein 2D-Video im TV-Stil
mit virtueller Kamera, Scoreboard-Overlay, Statistik-Einblendungen und Resolve-Timeline.
Erstes Spiel: Kettwig – MTG, U12, 6.12.2026.

## Einrichten (einmalig, Windows)

```
cd Basketball_Videos
python -m venv venv
venv\Scripts\pip install -r requirements.txt
venv\Scripts\pip uninstall -y torch torchvision
venv\Scripts\pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128
```

torch zuletzt und mit CUDA installieren (ultralytics bringt sonst die CPU-Version mit); der Ablauf
prüft das vorab. ffmpeg (mit NVENC) muss im PATH sein. `yolov8m.pt` nach `bb/` legen (sonst lädt ultralytics es
beim ersten Lauf herunter). Start: **`Basketball.bat`** doppelklicken.

## Ablauf mit der Oberfläche

1. **Neues Spiel…** – Ordner anlegen (z. B. neben den Videos). Dort landen `game.json`, Spielbericht,
   Screenshots, Korrekturen; Arbeits- und Ausgabeordner sind einstellbar.
2. **Spiel** – Titel, Halle, Spielabschnitte (U12: 8 × 5 min Achtel), eigenes Team.
3. **Teams** – Verein auswählen oder neu eintragen (Name, Kürzel wie im Spielbericht, Farbe, Logo)
   und „Als Verein speichern“ → beim nächsten Spiel nur noch auswählen.
4. **Videos** – die `.insv`-Dateien in Reihenfolge; *Start* = Sekunde, ab der die Kamera fest steht;
   *Abschnitte* = welche Achtel im Video liegen (z. B. 1-4 / 5-8).
   Nicht aufgenommene Achtel einfach weglassen: Sie bekommen keine Marker, Spielstand und Statistik
   rechnen trotzdem mit dem vollständigen Spielbericht.
5. **Spieldaten** – Screenshots aus der DBB-App **oder** eine fertige Spielbericht-CSV
   (+ optional `achtel.json`), Korrekturen. Der Kader wird nicht eingegeben, sondern aus dem
   Spielbericht erzeugt (siehe unten).
6. **Neue Halle?** „Halle einrichten…“: zuerst die **Linse** wählen, die aufs Spielfeld schaut (1 oder 2,
   ggf. „180° drehen“ – gilt fürs Spiel, `"lens"` in `game.json`), dann Spielfeld im Panorama umklicken und
   Anzeigetafel im Fisheye anklicken. 4K-Dateien (beide Linsen nebeneinander) und 5,7K/8K-Dateien (eine
   Spur je Linse) werden erkannt; gerendert wird in voller Auflösung der Linse.
   Anzeigetafel: auf einem gut erkennbaren Bild genau markieren – dieses Bild ist die Referenz. Wackelt
   die Kamera im Lauf des Spiels, sucht das Programm die Anzeige im Suchbereich (± px, gestrichelt) und
   führt den Kasten nach; im Log steht, wie weit sie gewandert ist.
   Bei 5,7K legt die Kamera **jede Linse als eigene Datei** ab (`VID_…_00_….insv` / `VID_…_10_….insv`,
   gleiche Uhrzeit): dann im Reiter „Videos“ für alle Teile die Dateien der Linse zum Spielfeld eintragen,
   die Linsenwahl im Editor wirkt dort nicht.
7. **① Bis zur Kontrolle ausführen.** Läuft unbeaufsichtigt (Erkennung + Rendern dauern lange).
   Abbrechen und erneut starten ist jederzeit möglich – fertige Schritte werden übersprungen.
8. **Kontrolle der Achtel in Resolve:** `<Titel> Timeline.fcpxml` importieren (Start-Timecode
   `00:00:00:00`), `<Titel> Marker.edl` als Timeline-Marker importieren (Mediathek: Rechtsklick auf die
   Timeline → Timelines → Importieren → Timeline-Marker aus EDL). Sie enthält nur die Achtel-Grenzen
   (grün „k. Achtel Beginn“, rot „k. Achtel Ende“, auch geschätzte) → auf die richtige Stelle schieben,
   fehlende als Marker mit genau diesem Namen anlegen. Dann Timeline-Marker als EDL exportieren.
9. **② Achtel übernehmen…** → diese EDL wählen: die Grenzen werden festgelegt (`overrides.json`), die
   Körbe mit Anzeigetafel und Spielbericht in die Achtel verteilt, neue Timeline und Marker-EDL mit allen
   Markern.
10. **Kontrolle der Körbe in Resolve:** Timeline neu importieren, Marker-EDL importieren, Körbe prüfen –
   besonders gelbe Marker (nur geschätzt) – und verschieben. Timeline-Marker als EDL exportieren.
11. **③ Nach Kontrolle fertigstellen…** → EDL wählen: Scoreboard-Overlays, Timeline und Marker werden
   neu erzeugt.

**Probeclip…** rendert einen kurzen Ausschnitt mit den aktuellen Kamera-Einstellungen
(`work/preview_<Teil>.mp4`), z. B. um den Zoom an einem Fast Break zu prüfen.

## Ohne Oberfläche

```
python bb/run.py games/<spiel>                    # bis zur Kontrolle
python bb/run.py games/<spiel> --finish korr.edl  # nach der Kontrolle
python bb/run.py games/<spiel> --preview 1 600 60 # Probeclip Teil 1 ab 600 s, 60 s lang
python bb/run.py games/<spiel> --list             # Schritte anzeigen; --redo cam1,render1 / --force
```

Jeder Schritt läuft nur, wenn seine Ergebnisse fehlen oder sich etwas geändert hat, von dem er abhängt
(Eingabedateien, betroffener Teil der `game.json`). Logs: `work/logs/`.

## Ordner

| Ordner | Inhalt |
|---|---|
| `bb/` | Skripte: `gui.py` (Oberfläche), `run.py` (Ablauf), `game.py` (Konfiguration), Pipeline-Schritte |
| `games/<spiel>/` | pro Spiel: `game.json`, `overrides.json`, `achtel.json`; lokal (nicht im Repo): `pbp.csv`, `kader.json`, `dbb_check.txt`, `screenshots/`, `work/`, `output/` |
| `clubs/<id>/` | Vereine: `club.json` (Name, Kürzel, Farbe, Kartenfarben) + Logo |
| `halls/<id>/` | Hallen: `hall.json` (Spielfeld-Polygon im Panorama, Ausschnitt der Anzeigetafel) |
| `experiments/audio/` | Versuche zur Korberkennung per Ton – Ergebnis: taugt nicht (AUC ≈ 0,5) |

### game.json

```json
{
 "title": "Kettwig - MTG", "date": "2026-12-06", "hall": "kettwig",
 "home": {"club": "ksv"}, "away": {"club": "mtg"}, "own": "away",
 "periods": {"count": 8, "minutes": 5, "name": "Achtel"},
 "parts": [
  {"video": "D:/Video temp/Bären/VID_..._172.insv", "start": 70, "periods": [1, 2, 3, 4]},
  {"video": "D:/Video temp/Bären/VID_..._173.insv", "start": 0,  "periods": [5, 6, 7, 8]}
 ],
 "work": "work", "output": "output"
}
```

Optional: `"camera": {...}` (Zoom-Parameter, Vorgaben in `bb/game.py` → `CAMERA_DEFAULTS`),
`"footer"`, `"font"`, `"gpu": false`, `"break_players": 10` (Pausenschwelle: Personen im Feld; sonst automatisch), `"hall_override": {"court": [...]}`; Teamfelder
(`name`, `short`, `color`, `logo`, …) überschreiben die Vereinsdaten.

### Eingabedaten

- **`pbp.csv`** (Spielbericht): Spalten `period, clock_remaining (mm:ss), team (Kürzel), event
  (2PT/3PT/FT/FOUL), player ("#7 Name"), score_home, score_away`
- **`achtel.json`**: `{"score": {"1": [heim, gast], …}, "players": {"1": [["19", "5:00", 4], …]}}` –
  Nummer, Spielzeit, Punkte des eigenen Teams je Achtel; `score` wird sonst aus dem Spielbericht berechnet
- **`kader.json`** wird erzeugt, nicht hochgeladen: alle, die laut Spielbericht gespielt haben (im
  Spielverlauf vorkommen oder Spielminuten in `achtel.json` haben), mit Namen aus dem Spielbericht.
  Wer nicht gespielt hat, steht nicht drin. Bleibt lokal (Namen von Kindern, Repo ist öffentlich).
- **`overrides.json`**: `{"periods": {"2": {"start": 462}}, "pins": {"2|04:23|MTG": 515.0},
  "notes": {"26:45": "fälschlicherweise gezählt"}}` – Zeiten in Sekunden des Quellvideos

### Screenshots aus der DBB-App (Claude API)

Liegen Screenshots in `screenshots/` und keine eigene `pbp.csv`, liest der erste Schritt (`dbb`) sie
per Claude API aus (`bb/dbbread.py`, Modell `claude-opus-5-5` mit serverseitigem Fallback bei
Ablehnung) und schreibt `pbp.csv`, `achtel.json` und `kader.json`. Dazu `dbb_check.txt`: Prüfung des
Punkteverlaufs gegen die Achtel-Ergebnisse und die Spielerpunkte, der abgeleitete Kader und die Stellen,
bei denen Claude unsicher war. **Diese Datei vor der Kontrolle lesen.**

- Zugang einmalig auf dem Rechner einrichten:
  `ant auth login` (Anmeldung im Browser, Claude-Console-Konto) – oder die Umgebungsvariable
  `ANTHROPIC_API_KEY` setzen.
- Eine selbst eingetragene CSV hat Vorrang: dann wird nichts ausgelesen.
- Eine ausgelesene CSV, die von Hand korrigiert wurde, wird nie überschrieben. Neue Screenshots
  lösen nur ein erneutes Auslesen aus, solange die CSV unverändert ist; vorher wird
  `pbp_bak.csv` / `achtel_bak.json` angelegt.
- Rohantwort: `work/dbb_raw.json`. Von Hand: `python bb/run.py SPIEL --only dbb`.

## Erkenntnisse aus dem ersten Spiel

- **Zoom:** bei Fast Breaks lief der Ballführende aus dem Bild. Seit 12/2026: Rand 20° statt 12°,
  Spreizung × 1,25 statt 1,1, Läufer weit vor der Gruppe werden nicht mehr als Ausreißer verworfen,
  1,5 s Vorausschau, schnell raus- und langsam (4 s) reinzoomen. In der Simulation
  (`python tools/zoomsim.py`) ist der Läufer damit in 98 % statt 30 % der Bilder zu sehen – am echten
  Video mit **Probeclip** prüfen. Werte des ersten Spiels: `"camera": {"margin_deg": 12, "span_factor": 1.1,
  "persist_deg": 0, "lead_s": 0, "zoom_in_s": null}`.
- **Scoreboard-Verzug:** Punkte erscheinen ~3–4 s nach dem Korb (Median 3,4 s) → `LAG = 3.0` in `sync.py`.
- **Prüfung:** Mit korrekten Achtelgrenzen lagen 23 von 33 scoreboard-zugeordneten Körben
  innerhalb 5 s; die rein geschätzten („model“, gelb) lagen bis 55 s daneben → gelbe Marker mitprüfen.
- **Ton** taugt nicht zur Korberkennung (getestet, AUC ≈ 0,5).
