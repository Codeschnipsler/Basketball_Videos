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
beim ersten Lauf herunter). Für den Marker-Player mit Ton: **VLC (64 Bit)** von videolan.org
installieren (`python-vlc` steuert es; ohne VLC läuft der Player stumm). Start: **`Basketball.bat`** doppelklicken.

## Ablauf mit der Oberfläche

1. **Neues Spiel…** – Ordner anlegen (z. B. neben den Videos). Dort landen `game.json`, Spielbericht,
   Screenshots, Korrekturen; Arbeits- und Ausgabeordner sind einstellbar.
2. **Spiel** – Titel, Halle, Spielabschnitte (U12: 8 × 5 min Achtel), eigenes Team.
3. **Teams** – Verein auswählen oder neu eintragen (Name, Kürzel, Farbe, Logo). Das Kürzel im Spiel kommt
   aus dem Spielbericht (Heim = die Mannschaft, deren Körbe die Heim-Spalte erhöhen); das Log zeigt
   „Kürzel aus dem Spielbericht: …“, wenn es vom Reiter abweicht.
   und „Als Verein speichern“ → beim nächsten Spiel nur noch auswählen.
4. **Videos** – die `.insv`-Dateien in Reihenfolge; *Start* = Sekunde, ab der die Kamera fest steht.
   (*Abschnitte* werden nicht mehr gebraucht – die Achtel kommen aus den Markern.)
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
7. **① 2D-Videos erzeugen.** Läuft unbeaufsichtigt (Erkennung + Rendern dauern lange), dazu die
   Statistik-Einblendungen und `<Titel> 1 Marker setzen.fcpxml` (nur die 2D-Videos).
   Abbrechen und erneut starten ist jederzeit möglich – fertige Schritte werden übersprungen.
8. **Marker setzen – im Tool:** Reiter Ausführen → **„Marker setzen…“**. Der Player spielt die 2D-Videos
   hintereinander; Tasten **B**/1 = Beginn, **E**/2 = Ende, **H**/3 = Korb Heim, **G**/4 = Korb Gast,
   Leertaste = Pause, ←/→ 5 s (Shift 1 s), ↑/↓ 30 s, +/− Tempo, Strg+Z/⌫ = letzten Marker weg,
   Entf = markierten weg, [ ] = markierten um 0,5 s verschieben. Rechts der Spielbericht je Achtel:
   jeder Eintrag zeigt seinen Marker (k-ter Korb-Marker eines Teams im Achtel = k-ter Eintrag), oben
   der nächste erwartete Korb je Team, unten der Stand laut Markern. Achtel-Kopf grün = Anzahl passt,
   rot = Marker fehlen/zu viele. Klick auf einen Eintrag/Marker springt hin. **Doppelklick** auf einen
   Korb-Marker oder Eintrag: Schützen korrigieren (geht in `pbp.csv` – gilt für Overlay, Statistik
   und ②; das Original bleibt als `pbp_vor_Korrektur.csv`). Gespeichert wird laufend
   (`work/marks_tool.json`); „Marker aus EDL laden…“ übernimmt in Resolve gesetzte Marker.
   **„Übernehmen → ②“** schreibt `<Titel> Marker (Tool).edl` und startet ②.

   **Oder in Resolve:** `<Titel> 1 Marker setzen.fcpxml` importieren (Start-Timecode
   `00:00:00:00`) und Marker setzen – die **Farbe** zählt, der Name ist egal:

   | Farbe | Bedeutung |
   |---|---|
   | grün | Beginn eines Achtels |
   | rot | Ende eines Achtels |
   | gelb | Korb Heim-Team |
   | blau | Korb Gast-Team |

   Die Timelines in Resolve **nicht umbenennen**: An ihrem Namen erkennt das Tool, ob die EDL aus
   „1 Marker setzen“ (ungeschnitten) oder „2 Final“ (geschnitten) stammt. Die vom Tool erzeugte
   `2 Final Kontroll-Marker.edl` gehört nur in die fertige Timeline, **nie** in „1 Marker setzen“.

   Jeder Punkte-Eintrag im Spielbericht bekommt einen Marker, also auch **jeder getroffene Freiwurf**.
   Der k-te grüne Marker ist das k-te Achtel; fehlen vorne Achtel, den grünen Marker mit der Nummer
   beginnen lassen („3“). Nicht aufgenommene Achtel einfach weglassen – Spielstand und Statistik zählen
   sie trotzdem mit. Andere Farben werden ignoriert (Farben änderbar: `"marker_colors": {"home": "Yellow",
   "away": "Blue", "start": "Green", "end": "Red"}` in `game.json`).
   Dann Mediathek: Rechtsklick auf die Timeline → Timelines → Exportieren → Timeline-Marker als EDL.
9. **② Marker übernehmen…** → diese EDL wählen. Die Körbe des Spielberichts werden je Achtel und Team
   der Reihe nach auf die Marker gelegt; der Spielstand wird in der Reihenfolge der Marker berechnet
   (vertauschte Einträge am Anschreibetisch werden so korrigiert). Im Log: Körbe je Achtel, Warnungen
   bei abweichender Anzahl. **Die Marker bestimmen die Zeit** – aus dem Spielbericht kommen nur Reihenfolge,
   Punkte und Schütze, keine Uhrzeiten. Weicht die Anzahl ab, zeigt die Abfolge beider Teams, welcher
   Eintrag keinen Marker hat; er wird zwischen seine Nachbarn gelegt (Name beginnt mit **PRÜFEN**); übrige Marker werden **rosa**. Einträge, die den Spielstand nicht ändern
   (doppelt erfasst), brauchen keinen Marker. Ein Achtel darf in der nächsten Videodatei enden.
   Danach entstehen die Scoreboard-Overlays – nur für das, was in die fertige Timeline kommt, ein Stück je
   Achtel (`Scoreboard_Achtel_<k>.mov`); bei einem erneuten ② werden nur Stücke neu gerendert, deren Bild
   sich ändert – und die **fertig geschnittene** `<Titel> 2 Final.fcpxml`:

   Intro (Logos, Teamnamen) → Anwurf und 1. Achtel → Statistik des Achtels → Anwurf 2. Achtel → … →
   Statistik des letzten Achtels → Statistik des ganzen Spiels → Achtel-Übersicht (Endstand)

   Alles vor dem ersten grünen Marker und zwischen rotem und nächstem grünen Marker ist herausgeschnitten;
   der Schnitt liegt verdeckt unter der Statistik-Einblendung (sie beginnt am roten Marker, das nächste
   Achtel erscheint genau am grünen Marker). Dazu `<Titel> 2 Final Kontroll-Marker.edl` in denselben Farben.
   Ohne `achtel.json` kommen Punkte und Fouls der Spieler aus dem Spielbericht, die Spielminuten aus den
   Wechseln (`SUB_IN`/`SUB_OUT`, U12: wer eingewechselt und nicht ausgewechselt wird, spielt das ganze Achtel).
   Fehlen Wechsel im Spielbericht, entfällt die Spalte Minuten.
   Die Einblendungen entstehen in ②; gelöschte oder veraltete werden dort neu erzeugt.
   Intro: Datum (`"date"`) und Wettbewerb (`"event"`, z. B. „U12 Kreisliga“) aus `game.json`, wenn gesetzt.
   Zum Schluss rendert ② dieselbe Timeline direkt als **`<Titel> Final.mp4`** (H.264/AAC, mit GPU
   `h264_nvenc`, sonst `libx264`) – fertig zum Hochladen, ohne Resolve. Ausschalten: Häkchen
   „② rendert gleich das fertige Video“ im Reiter Ausführen bzw. `--no-video`. Unverändert = kein neues Rendern.
10. **Endkontrolle** im fertigen MP4 – oder in Resolve: `<Titel> 2 Final.fcpxml` importieren, Marker-EDL als Timeline-Marker
   dazu (Rechtsklick → Timelines → Importieren → Timeline-Marker aus EDL). Passt alles: direkt rendern.
   Sonst Marker in dieser Timeline verschieben/umfärben, als EDL exportieren und ② erneut – die EDL der
   fertigen Timeline wird an ihrem Namen („<Titel> 2 Final …“) erkannt und richtig zurückgerechnet. Ein
   Achtel-Beginn, der **früher** liegen soll, geht nur in der Timeline „1 Marker setzen“ (die Bilder davor
   sind in der fertigen Timeline herausgeschnitten).

**Probeclip…** rendert einen kurzen Ausschnitt mit den aktuellen Kamera-Einstellungen
(`work/preview_<Teil>.mp4`), z. B. um den Zoom an einem Fast Break zu prüfen.

## Ohne Oberfläche

```
python bb/run.py games/<spiel>                    # 2D-Videos + Timeline zum Marker-Setzen
python bb/run.py games/<spiel> --finish marker.edl  # farbige Marker übernehmen, Overlays, Timeline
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

- Zugang einmalig auf dem Rechner einrichten. Unter Windows am einfachsten mit einem API-Schlüssel:
  auf console.anthropic.com unter „API Keys" einen Schlüssel anlegen (das Konto braucht Guthaben)
  und in PowerShell `setx ANTHROPIC_API_KEY "sk-ant-…"` ausführen. Danach ein **neues** Fenster
  öffnen bzw. `Basketball.bat` neu starten. (`pip install anthropic` bringt den Befehl `ant` nicht
  mit; `ant auth login` geht nur, wenn die `ant`-CLI separat installiert ist.)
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
- **Automatische Korb-Zuordnung** (`sync.py`, Anzeigetafel + Pausen aus der Spielerzahl) war zu
  ungenau: geschätzte Körbe lagen bis 55 s daneben, in kleinen Hallen fehlten die Pausen. Seit 12/2026
  werden Achtel und Körbe in Resolve als farbige Marker gesetzt (`markimport.py`); `sync.py`,
  `sbextract.py`, `sbanalyze.py` laufen nicht mehr mit.
- **Ton** taugt nicht zur Korberkennung (getestet, AUC ≈ 0,5).
