"""Read DBB Scores app screenshots with Claude (vision) -> pbp.csv, achtel.json, kader.json.
The squad (kader.json: who played, names) is derived from the report (game.Game.kader).
Usage: python dbbread.py GAME [--model claude-opus-5-5] [--check-only]

Only used when there is no play-by-play CSV of your own: run.py calls this step only if
the game folder has screenshots/ and pbp.csv is missing or was written by this script
(and not edited since - see pbp.csv.from_screenshots).  Credentials: ANTHROPIC_API_KEY
or an `ant auth login` profile.  Cost: roughly a few cents to ~0.30 EUR per game.
Afterwards the result is checked (score sequence, sums per period); problems are listed
in dbb_check.txt in the game folder - please look at them before the check in Resolve."""
import base64, csv, hashlib, io, json, sys
from pathlib import Path
import game

MODEL = "claude-opus-5-5"
EVENTS = ["2PT", "3PT", "FT", "FOUL", "SUB_IN", "SUB_OUT"]
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def sidecar(G):
    return G.pbp.with_name(G.pbp.name + ".from_screenshots")


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def screenshots(G):
    d = G.dir / "screenshots"
    return sorted(p for p in d.iterdir() if p.suffix.lower() in IMG_EXT) if d.exists() else []


def needed(G):
    """True if the play-by-play has to come from the screenshots: pbp.csv is missing, or it was read
    by this script, not edited since, and screenshots were added or changed after that reading.
    (Changing the settings - periods, team codes - does not cause a new, paid reading.)"""
    shots = screenshots(G)
    if not shots:
        return False
    if not G.pbp.exists():
        return True
    s = sidecar(G)
    if not s.exists() or json.loads(s.read_text()).get("pbp_sha256") != digest(G.pbp):
        return False                              # own CSV or edited by hand
    old = json.loads(s.read_text()).get("shots")
    if old is not None:                           # Windows keeps the mtime when copying: compare names/sizes
        return old != shot_key(shots)
    return max(p.stat().st_mtime for p in shots) > s.stat().st_mtime


def shot_key(shots):
    return [[p.name, p.stat().st_size] for p in shots]


def schema(G):
    teams = [G.home.short, G.away.short]
    nper = G.nper
    return {
        "type": "object",
        "properties": {
            "events": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "period": {"type": "integer", "description": f"1..{nper}"},
                    "clock_remaining": {"type": "string", "description": "remaining time in the period, mm:ss"},
                    "team": {"type": "string", "enum": teams},
                    "event": {"type": "string", "enum": EVENTS},
                    "player": {"type": "string", "description": "'#<number> <name as shown>'"},
                    "score_home": {"type": "integer"},
                    "score_away": {"type": "integer"},
                },
                "required": ["period", "clock_remaining", "team", "event", "player", "score_home", "score_away"],
                "additionalProperties": False}},
            "periods": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "period": {"type": "integer"},
                    "score_home": {"type": "integer"},
                    "score_away": {"type": "integer"},
                    "players": {"type": "array", "items": {
                        "type": "object",
                        "properties": {"number": {"type": "string"},
                                       "name": {"type": "string", "description": "as shown, may be empty"},
                                       "minutes": {"type": "string", "description": "m:ss played in this period"},
                                       "points": {"type": "integer"}},
                        "required": ["number", "name", "minutes", "points"], "additionalProperties": False}},
                },
                "required": ["period", "score_home", "score_away", "players"], "additionalProperties": False}},
            "uncertain": {"type": "array", "items": {"type": "string"},
                          "description": "anything that could not be read reliably"},
        },
        "required": ["events", "periods", "uncertain"],
        "additionalProperties": False,
    }


def prompt(G, n):
    own = G.own
    return f"""These {n} screenshots come from the DBB Scores app (German basketball federation) for the game
{G.home.full or G.home.name} ({G.home.short}, home) vs {G.away.full or G.away.name} ({G.away.short}, away),
{G.nper} periods ("{G.pname}") of {G.plen / 60:g} minutes. They are in the order the user took them and may
overlap (scrolled lists) - include every event exactly once.

Extract:
1. events: the complete play-by-play ("Spielverlauf"/"Liveticker"), in chronological order (first event
   of period 1 first). One entry per made field goal (2PT, 3PT), per made free throw (FT - each made free
   throw is its own entry, two made free throws = two entries), per foul (FOUL) and per substitution of
   either team: SUB_IN for a player coming on ("Einwechslung", also the line-up entries at the start of a
   period if the app lists them), SUB_OUT for a player going off ("Auswechslung"); a substitution of two
   players = one SUB_OUT and one SUB_IN. Missed shots and timeouts are not included. clock_remaining is the remaining time in the period as mm:ss,
   as shown. team is "{G.home.short}" or "{G.away.short}" (map the team names/logos shown in the app).
   player as "#<number> <name>" as shown (name may be empty). score_home/score_away is the score after the
   event (for fouls and substitutions: the unchanged score).
2. periods: for every period the points of both teams scored in that period (not cumulative), and - if a
   statistics screenshot per period exists - the players of {own.full or own.name} ({own.short}) who played
   in that period (minutes > 0) with number, name, minutes played (m:ss) and points; otherwise an empty
   players list. Players who did not play are left out.
3. uncertain: short notes (German) on everything you could not read reliably or had to infer, e.g.
   overlapping screenshots, cut-off rows, an implausible score.

Do not invent events. If the screenshots do not cover the whole game, extract what is there and say in
uncertain which part is missing."""


def image_block(p):
    from PIL import Image
    im = Image.open(p)
    im = im.convert("RGB")
    if max(im.size) > 2000:                       # phone screenshots: keep the request small
        im.thumbnail((2000, 2000))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=88)
    return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                        "data": base64.standard_b64encode(buf.getvalue()).decode()}}


def ask_claude(G, shots, model):
    import anthropic
    client = anthropic.Anthropic()
    content = []
    for i, p in enumerate(shots, 1):
        content += [{"type": "text", "text": f"Screenshot {i}: {p.name}"}, image_block(p)]
    content.append({"type": "text", "text": prompt(G, len(shots))})
    print(f"{len(shots)} Screenshots an {model} ...", flush=True)
    with client.beta.messages.stream(
        model=model,
        max_tokens=64000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",                      # on a (false-positive) safety decline: rerun on a fallback model
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": schema(G)}},
        messages=[{"role": "user", "content": content}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        sys.exit("Claude hat die Anfrage abgelehnt - bitte den Spielbericht als CSV eintragen.")
    if msg.stop_reason == "max_tokens":
        sys.exit("Antwort abgeschnitten (max_tokens) - Screenshots auf mehrere Läufe aufteilen.")
    u = msg.usage
    print(f"Antwort von {msg.model}: {u.input_tokens} Eingabe-, {u.output_tokens} Ausgabe-Tokens", flush=True)
    text = next(b.text for b in msg.content if b.type == "text")
    return json.loads(text)


def check(G, data):
    """plausibility checks -> list of German messages"""
    P = game.POINTS
    out = []
    note = G.periods_note(data["events"])
    if note: out.append(note)
    ev = sorted(data["events"], key=lambda r: (r["period"], -game.secs(r["clock_remaining"])))
    if ev != data["events"]:
        out.append("Reihenfolge der Ereignisse war nicht chronologisch (sortiert nach Abschnitt und Uhr).")
    sh = sa = 0
    for i, r in enumerate(ev, 1):
        pts = P.get(r["event"], 0)
        eh, ea = sh + (pts if r["team"] == G.home.short else 0), sa + (pts if r["team"] == G.away.short else 0)
        if (r["score_home"], r["score_away"]) != (eh, ea):
            out.append(f"Ereignis {i} ({r['period']}. {G.pname} {r['clock_remaining']} {r['team']} {r['event']} "
                       f"{r['player']}): Stand {r['score_home']}:{r['score_away']}, erwartet {eh}:{ea}")
        sh, sa = r["score_home"], r["score_away"]
        if not 1 <= r["period"] <= G.nper:
            out.append(f"Ereignis {i}: Abschnitt {r['period']} gibt es nicht")
    per = {p["period"]: p for p in data["periods"]}
    for k in range(1, G.nper + 1):
        h = sum(P.get(r["event"], 0) for r in ev if r["period"] == k and r["team"] == G.home.short)
        a = sum(P.get(r["event"], 0) for r in ev if r["period"] == k and r["team"] == G.away.short)
        if k not in per:
            out.append(f"{k}. {G.pname}: kein Ergebnis gelesen (aus dem Spielverlauf: {h}:{a})")
        elif (per[k]["score_home"], per[k]["score_away"]) != (h, a):
            out.append(f"{k}. {G.pname}: Ergebnis {per[k]['score_home']}:{per[k]['score_away']}, "
                       f"Summe im Spielverlauf {h}:{a}")
        elif per[k]["players"]:
            pp = sum(p["points"] for p in per[k]["players"])
            own = h if G.own_side == "home" else a
            if pp != own:
                out.append(f"{k}. {G.pname}: Spielerpunkte {G.own.short} {pp}, Ergebnis {own}")
    return ev, out


def _json_load(p):
    return json.loads(p.read_text(encoding="utf-8"))


def write(G, data):
    ev, problems = check(G, data)
    if G.pbp.exists():
        G.pbp.replace(G.pbp.with_name("pbp_bak.csv"))
    with open(G.pbp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["period", "clock_remaining", "team", "event", "player", "score_home", "score_away"])
        w.writeheader(); w.writerows(ev)
    sidecar(G).write_text(json.dumps({"pbp_sha256": digest(G.pbp), "shots": shot_key(screenshots(G))}))
    A = {"_quelle": "DBB Scores App, Screenshots, ausgelesen mit Claude (dbbread.py)",
         "score": {str(p["period"]): [p["score_home"], p["score_away"]] for p in sorted(data["periods"], key=lambda p: p["period"])},
         "players": {str(p["period"]): [[x["number"].lstrip("#"), x["minutes"], x["points"]]
                                    for x in p["players"] if x["minutes"] not in ("", "0:00", "00:00")]
                     for p in data["periods"] if p["players"]}}
    if G.achtel.exists() and G.achtel.name == "achtel.json":
        G.achtel.replace(G.achtel.with_name("achtel_bak.json"))
    json.dump(A, open(G.achtel, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    # names from the statistics screenshots go to kader.json (local only, never into the repo);
    # G.kader() then keeps only who actually played
    names = {G.own.short: {x["number"].lstrip("#"): x["name"].strip() for p in data["periods"] for x in p["players"]
                           if x["minutes"] not in ("", "0:00", "00:00") and x["name"].strip()}}
    G.kader_file.write_text(json.dumps(names, ensure_ascii=False))
    G.write_kader()
    rep = G.dir / "dbb_check.txt"
    lines = [f"Ausgelesen: {len(ev)} Ereignisse, Endstand "
             f"{ev[-1]['score_home'] if ev else 0}:{ev[-1]['score_away'] if ev else 0}", ""]
    lines += ["Prüfung:"] + ([f"  - {p}" for p in problems] or ["  keine Auffälligkeiten"])
    K = _json_load(G.kader_file)
    lines += ["", "Kader (nur wer gespielt hat):"] + [f"  {t}: " + ", ".join(f"#{n} {v}".strip() for n, v in d.items())
                                                     for t, d in K.items()]
    lines += ["", "Unsicher laut Claude:"] + ([f"  - {u}" for u in data["uncertain"]] or ["  nichts"])
    lines += ["", "Korrekturen direkt in pbp.csv / achtel.json möglich - von Hand bearbeitete Dateien werden",
              "nicht mehr überschrieben."]
    rep.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines), flush=True)
    return problems


def main(argv):
    model = game.arg(argv, "--model", MODEL)
    G = game.load(argv[0])
    shots = screenshots(G)
    if not shots:
        sys.exit("keine Screenshots in " + str(G.dir / "screenshots"))
    raw = G.w("dbb_raw.json")
    data = ask_claude(G, shots, model)
    raw.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    write(G, data)


if __name__ == "__main__":
    main(sys.argv[1:])
