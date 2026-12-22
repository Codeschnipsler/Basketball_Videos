"""Game configuration shared by all scripts.

One folder per game with a game.json (see games/2026-12-06_kettwig-mtg/game.json).
Relative paths in game.json are relative to that folder.  Halls (court polygon,
scoreboard position) live in halls/<id>/hall.json, clubs (name, colours, logo)
in clubs/<id>/club.json; game.json references them by id and may override fields.

Usage in a script:  import game; G = game.load(sys.argv[1])
"""
import csv, json, math, os, re, subprocess, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FR = 30000 / 1001                      # output frame rate (29.97)
POINTS = {"2PT": 2, "3PT": 3, "FT": 1}

CAMERA_DEFAULTS = {
    # tuned 12/2026 against fast breaks (runner left the frame): wider margin, look ahead,
    # keep a runner far from the group, zoom out fast / in slowly.  Values of the first game
    # (6.12.2026): margin_deg 12, span_factor 1.1, persist_deg 0, lead_s 0, zoom_in_s None
    "margin_deg": 20.0,        # added to the players' spread
    "span_factor": 1.25,       # players' spread is multiplied by this
    "hfov_min_deg": 50.0, "hfov_max_deg": 95.0,
    "outlier_deg": 45.0,       # players further than this from the median yaw are ignored ...
    "persist_deg": 8.0,        # ... unless also seen (within this) in the frames before and after
    "lead_s": 1.5,             # look ahead: the view contains where the players are in the next lead_s
    "zoom_in_s": 4.0,          # a wide view is held this long before zooming in again (None = symmetric)
    "zoom_out_s": 0.8,         # smoothing of the zoom (with zoom_in_s)
    "yaw_sigma_s": 1.2, "pitch_sigma_s": 2.0, "span_sigma_s": 2.0,
    "hfov_sigma_s": 1.0,       # smoothing of the zoom without zoom_in_s
    "foot_frac": 0.38,         # lowest foot at 0.5 + foot_frac of the frame height
}
SCOREBOARD_DEFAULTS = {"x": 846, "y": 906, "w": 48, "h": 36,
                       "clock_rows": [12, 21], "score_rows": [21, 29], "cols": [12, 36]}
THEME_DEFAULT = {"primary": [0, 87, 168], "dark": [0, 48, 110]}
FONT_CANDIDATES = ["C:/Windows/Fonts/bahnschrift.ttf",
                   "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                   "/Library/Fonts/Arial.ttf"]


def _json(path):
    return json.load(open(path, encoding="utf-8-sig"))


def secs(clock):
    """'04:23' -> 263"""
    m, s = clock.split(":")
    return int(m) * 60 + int(s)


def clock_str(sec):
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


class Team(dict):
    """name (short display name, e.g. 'Kettwig'), short ('KSV'), full, color, logo, theme"""

    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError:
            raise AttributeError(k)


class Game:
    def __init__(self, gdir):
        self.dir = Path(gdir).resolve()
        if self.dir.is_file():
            self.dir = self.dir.parent
        self.cfg = c = _json(self.dir / "game.json")
        self.title = c.get("title", self.dir.name)
        self.date = c.get("date", "")
        # periods
        p = c.get("periods", {})
        self.nper = int(p.get("count", 8))
        self.plen = float(p.get("minutes", 5)) * 60
        self.pname = p.get("name", "Achtel")
        # parts (= source video files)
        self.parts = {}
        for i, pt in enumerate(c["parts"], 1):
            self.parts[i] = dict(video=self.path(pt["video"]), start=float(pt.get("start", 0)),
                                 periods=[int(k) for k in pt.get("periods", [])],
                                 **{k: pt[k] for k in ("lens", "lens_flip") if k in pt})
        self.OFFS = {i: pt["start"] for i, pt in self.parts.items()}
        # teams
        self.home = self._team(c["home"])
        self.away = self._team(c["away"])
        self.own_side = c.get("own", "away")
        self.own = self.home if self.own_side == "home" else self.away
        self.theme = {k: tuple(v) for k, v in {**THEME_DEFAULT, **self.own.get("theme", {}), **c.get("theme", {})}.items()}
        self.footer = c.get("footer", f"{self.own.get('full', self.own.name)} · Daten: DBB Scores")
        # hall
        self.hall_id = c.get("hall")
        h = _json(REPO / "halls" / self.hall_id / "hall.json") if self.hall_id else {}
        h.update(c.get("hall_override", {}))
        self.court = h.get("court")
        self.scoreboard = {**SCOREBOARD_DEFAULTS, **h.get("scoreboard", {})}
        self.camera = {**CAMERA_DEFAULTS, **c.get("camera", {})}
        # files
        self.work = self.path(c.get("work", "work"))
        self.output = self.path(c.get("output", "output"))
        self.pbp = self.path(c.get("pbp", "pbp.csv"))
        self.achtel = self.path(c.get("achtel", "achtel.json"))
        self.kader_file = self.dir / "kader.json"   # generated from the report, local only (names)
        self.overrides = self.path(c.get("overrides", "overrides.json"))
        self.gpu = bool(c.get("gpu", True))
        self.font = c.get("font") or next((f for f in FONT_CANDIDATES if os.path.exists(f)), FONT_CANDIDATES[0])
        self.yolo = c.get("yolo_model") or str(REPO / "bb" / "yolov8m.pt")
        self.tab_shorts = (self.home.get("short"), self.away.get("short"))   # as entered in the Teams tab
        self.shorts_note = self._shorts_from_report()

    # ---- helpers --------------------------------------------------------
    def path(self, p):
        p = Path(os.path.expandvars(str(p)))
        return p if p.is_absolute() else self.dir / p

    def _team(self, t):
        d = {}
        if t.get("club"):
            cdir = REPO / "clubs" / t["club"]
            d = _json(cdir / "club.json")
            if d.get("logo"):
                d["logo"] = str(cdir / d["logo"])
        d.update({k: v for k, v in t.items() if k != "club"})
        if d.get("logo") and not Path(d["logo"]).is_absolute():
            d["logo"] = str(self.path(d["logo"]))
        d["color"] = tuple(d.get("color", (80, 80, 80)))
        d.setdefault("name", d.get("short", "?"))
        return Team(d)

    def w(self, name):
        """path in the work folder"""
        self.work.mkdir(parents=True, exist_ok=True)
        return self.work / name

    def o(self, name):
        """path in the output folder"""
        p = self.output / name
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def part_of_period(self, k):
        for i, pt in self.parts.items():
            if k in pt["periods"]:
                return i
        raise KeyError(f"{self.pname} {k} is in no part (game.json parts[].periods)")

    # rendered 2D videos: number of frames per part (written by render.py)
    def lens(self, part, native=False):
        """ffmpeg args for the lens facing the court (game.json "lens": 1/2, "lens_flip"; per part too)"""
        p = self.parts[part]
        return lens_args(p["video"], p.get("lens", self.cfg.get("lens", 1)),
                         p.get("lens_flip", self.cfg.get("lens_flip", False)), native)

    def frames(self, part):
        f = self.work / "parts.json"
        if f.exists():
            d = _json(f)
            if str(part) in d:
                return int(d[str(part)]["frames"])
        v = self.output / f"Spiel_Teil{part}_2D.mp4"
        if v.exists():
            dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                        "csv=p=0", str(v)], capture_output=True, text=True).stdout.strip())
            return int(dur * FR)
        raise FileNotFoundError(f"length of part {part} unknown: render it first ({v})")

    def len2d(self, part):
        return self.frames(part) / FR

    def set_frames(self, part, n):
        f = self.w("parts.json")
        d = _json(f) if f.exists() else {}
        d[str(part)] = {"frames": int(n), "len2d": round(n / FR, 3)}
        json.dump(d, open(f, "w"), indent=1)

    def _shorts_from_report(self):
        """the team codes (Kürzel) come from the game report: its two team labels replace the ones from
        the Teams tab; home = the label whose baskets raise score_home. Returns a note or None."""
        if not self.pbp.exists():
            return None
        try:
            rows = self.read_pbp()
        except Exception:
            return None
        labels = []
        for r in rows:
            t = (r.get("team") or "").strip()
            if t and t not in labels: labels.append(t)
        cur = [self.home.short, self.away.short] if "short" in self.home and "short" in self.away else []
        if len(labels) != 2 or set(labels) == set(cur):
            return None
        vote, ph, pa = {t: 0 for t in labels}, 0, 0
        for r in rows:
            try: h, a = int(r["score_home"] or ph), int(r["score_away"] or pa)
            except ValueError: continue
            t = (r.get("team") or "").strip()
            if t in vote and (h, a) != (ph, pa):
                vote[t] += (h > ph) - (a > pa)
            ph, pa = h, a
        low = {x.casefold(): i for i, x in enumerate(cur)}
        m = [t for t in labels if t.casefold() in low]
        if m:                                    # one label matches the Teams tab: that one fixes the sides
            hl = m[0] if low[m[0].casefold()] == 0 else next(t for t in labels if t != m[0])
        elif vote[labels[0]] != vote[labels[1]]:
            hl = max(labels, key=lambda t: vote[t])
        else:
            return None
        al = next(t for t in labels if t != hl)
        old = cur
        if set(labels) == {x for x in cur}: return None
        self.home["short"], self.away["short"] = hl, al
        return f"Kürzel aus dem Spielbericht: Heim {hl}, Gast {al}" + (f" (Reiter 'Teams': {old[0]}, {old[1]})" if old else "")

    # play-by-play / per-period data
    def read_pbp(self):
        return list(csv.DictReader(open(self.pbp, encoding="utf-8-sig")))

    def periods_note(self, rows=None):
        """the report's periods against game.json: message if they differ (e.g. U14 with 4 x 10 min quarters
        but the default 8 x 5 min), else None"""
        rows = rows if rows is not None else (self.read_pbp() if self.pbp.exists() else [])
        ks, top = set(), 0
        for r in rows:
            try:
                ks.add(int(r["period"])); top = max(top, secs(r["clock_remaining"]))
            except (ValueError, KeyError, TypeError):
                pass
        if not ks: return None
        n = max(ks); mins = round(top / 60)
        if n <= self.nper and top <= self.plen + 1: return None
        return (f"Der Spielbericht hat {n} Abschnitte mit bis zu {mins} min auf der Uhr, eingestellt sind "
                f"{self.nper} x {self.plen / 60:g} min {self.pname}. Bitte im Reiter Spiel unter 'Spielabschnitte' "
                f"anpassen (z. B. U14: 4 x 10 min Viertel) und speichern - die Daten selbst sind in Ordnung, "
                f"neu auslesen ist nicht nötig.")

    def scoring(self):
        """scoring entries of the report: (period, team, player number, points); an entry that changes
        neither score is a duplicate and left out"""
        out, ph, pa = [], 0, 0
        norm = {self.home.short.casefold(): self.home.short, self.away.short.casefold(): self.away.short}
        for r in self.read_pbp():
            try: h, a = int(r["score_home"] or ph), int(r["score_away"] or pa)
            except (ValueError, KeyError): h, a = ph, pa
            t = norm.get((r.get("team") or "").strip().casefold())
            if r["event"] in POINTS and t and (h, a) != (ph, pa):
                m = re.match(r"#?(\d+)", (r.get("player") or "").strip())
                out.append((str(r["period"]), t, m.group(1) if m else "?", POINTS[r["event"]]))
            ph, pa = h, a
        return out

    def achtel_data(self):
        """{'score': {'1': [h, a]}, 'players': {'1': [[no, 'm:ss' or None, pts], ...]}}; from achtel.json -
        what is missing comes from the report: score per period, and the own team's points per player
        (then without minutes)"""
        A = _json(self.achtel) if self.achtel.exists() else {}
        sc = self.scoring() if self.pbp.exists() else []
        if "score" not in A:
            S = {str(k): [0, 0] for k in range(1, self.nper + 1)}
            for k, t, no, pts in sc:
                if k in S: S[k][0 if t == self.home.short else 1] += pts
            A["score"] = S
        A.setdefault("players", {})
        fouls = {}
        if self.pbp.exists():
            for r in self.read_pbp():
                if r["event"] == "FOUL" and (r.get("team") or "").strip().casefold() == self.own.short.casefold():
                    m = re.match(r"#?(\d+)", (r.get("player") or "").strip())
                    if m: fouls.setdefault(str(r["period"]), set()).add(m.group(1))
        mins = self.minutes() if self.pbp.exists() else {}
        for k in range(1, self.nper + 1):
            k = str(k)
            if A["players"].get(k): continue
            pp = {no: 0 for no, v in mins.get(k, {}).items() if v > 0}   # off at 5:00 = did not play
            for kk, t, no, pts in sc:
                if kk == k and t == self.own.short: pp[no] = pp.get(no, 0) + pts
            for no in fouls.get(k, ()): pp.setdefault(no, 0)
            m = mins.get(k)
            if pp: A["players"][k] = [[no, None if m is None else clock_str(m.get(no, self.plen)), pts]
                                      for no, pts in pp.items()]
        return A

    def minutes(self):
        """playing time of the own team's players per period from the substitutions in the report:
        on from SUB_IN (or the period start) until SUB_OUT (or the period end) - in U12 games a player
        stays on for the whole period unless injured. {period: {number: seconds}}, only periods with
        substitution entries of the own team"""
        IN = {"sub_in", "in", "ein", "einwechslung"}; OUT = {"sub_out", "out", "aus", "auswechslung"}
        own = self.own.short.casefold()
        on, res = {}, {}
        for r in self.read_pbp():
            ev = (r.get("event") or "").strip().casefold()
            if ev not in IN | OUT or (r.get("team") or "").strip().casefold() != own: continue
            m = re.match(r"#?(\d+)", (r.get("player") or "").strip())
            if not m: continue
            k, no = str(r["period"]), m.group(1)
            try: c = secs(r["clock_remaining"])
            except Exception: continue
            per, P = on.setdefault(k, {}), res.setdefault(k, {})
            if ev in IN:
                per[no] = c
            else:
                P[no] = P.get(no, 0) + per.pop(no, self.plen) - c
        for k, per in on.items():
            for no, c in per.items():
                res[k][no] = res[k].get(no, 0) + c
        return {k: {no: round(v) for no, v in P.items() if round(v) > 0} for k, P in res.items()}

    def kader(self):
        """squad per team, derived from the game report - only players who played:
        everyone in the play-by-play, plus the own team's players with minutes in achtel.json;
        names from the play-by-play, else from an earlier kader.json.
        {"MTG": {"7": "Max Muster", ...}, "KSV": {...}}"""
        K = {self.home.short: {}, self.away.short: {}}
        if self.pbp.exists():
            for r in self.read_pbp():
                m = re.match(r"#?(\d+)\s*(.*)", r.get("player", "").strip())
                if m and r["team"] in K:
                    no, name = m.group(1), m.group(2).strip()
                    if name or no not in K[r["team"]]:
                        K[r["team"]][no] = name
        if self.achtel.exists():
            for plist in _json(self.achtel).get("players", {}).values():
                for p in plist:
                    no = str(p[0]).lstrip("#")
                    if len(p) > 1 and p[1] not in ("", "0:00", "00:00"):
                        K[self.own.short].setdefault(no, "")
        if self.kader_file.exists():   # names read earlier (statistics screenshots); numbers stay as derived
            for t, d in _json(self.kader_file).items():
                for no, name in d.items():
                    if t in K and no in K[t] and not K[t][no]:
                        K[t][no] = name
        return {t: dict(sorted(d.items(), key=lambda x: int(x[0]) if x[0].isdigit() else 999)) for t, d in K.items()}

    def write_kader(self):
        K = self.kader()
        txt = json.dumps(K, ensure_ascii=False, indent=1)
        if not self.kader_file.exists() or self.kader_file.read_text(encoding="utf-8") != txt:   # keep mtime
            self.kader_file.write_text(txt, encoding="utf-8")
        return K

    def read_roster(self):
        """names of the own team (number -> name)"""
        return self.kader()[self.own.short]

    def overrides_data(self):
        return _json(self.overrides) if self.overrides.exists() else {}


def load(gdir):
    return Game(gdir)


def font(G, size, weight=None):
    from PIL import ImageFont
    try:
        f = ImageFont.truetype(G.font, size)
    except OSError:
        f = ImageFont.load_default(size)
    if weight:
        try:
            f.set_variation_by_name(weight)
        except Exception:
            pass
    return f


LENS_PX = 1920   # analysis coordinates (hall.json, detections): one lens scaled to 1920x1920
_LAYOUT = {}


def lens_layout(video):
    """how the lenses are stored: ("sbs", size) both side by side in one stream (4K: 3840x1920),
    ("streams", size) one stream per lens (5.7K/8K), ("single", size) only one square image"""
    video = str(video)
    if video not in _LAYOUT:
        lay = ("sbs", LENS_PX)
        try:
            r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
                                "stream=width,height", "-of", "json", video], capture_output=True, text=True,
                               creationflags=0x08000000 if os.name == "nt" else 0)
            vs = [(int(x["width"]), int(x["height"])) for x in json.loads(r.stdout).get("streams", [])
                  if x.get("width") and min(int(x["width"]), int(x["height"])) >= 960]
            if len(vs) >= 2 and all(abs(w - h) < 8 for w, h in vs[:2]):
                lay = ("streams", vs[0][1])
            elif vs and vs[0][0] >= 1.9 * vs[0][1]:
                lay = ("sbs", vs[0][1])
            elif vs:
                lay = ("single", min(vs[0]))
        except Exception:
            pass
        _LAYOUT[video] = lay
    return _LAYOUT[video]


def lens_args(video, lens=1, flip=False, native=False):
    """ffmpeg output args selecting one lens: (["-map", ...], "crop=...,scale=...", k)
    k = lens size / LENS_PX (native=True keeps the full resolution, else scaled to LENS_PX)"""
    mode, L = lens_layout(video)
    lens = 2 if str(lens) == "2" else 1
    if mode == "sbs":
        m, f = ["-map", "0:v:0"], [f"crop={L}:{L}:{(lens - 1) * L}:0"]
    elif mode == "streams":
        m, f = ["-map", f"0:v:{lens - 1}"], [f"crop={L}:{L}"]
    else:
        m, f = ["-map", "0:v:0"], [f"crop={L}:{L}"]
    if flip:
        f.append("hflip,vflip")
    if not native and L != LENS_PX:
        f.append(f"scale={LENS_PX}:{LENS_PX}:flags=area")
    return m, ",".join(f), (L / LENS_PX if native else 1.0)


def vf(*parts):
    return ",".join(p for p in parts if p)


def ffmpeg_hw(G):
    return ["-hwaccel", "cuda"] if G.gpu else []


def prores_cmd(out, W=1920, H=1080):
    return ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
            "-r", "30000/1001", "-i", "-", "-c:v", "prores_aw", "-profile:v", "4",
            "-pix_fmt", "yuva444p10le", "-vendor", "apl0", str(out)]


def arg(argv, name, default=None, conv=str):
    """tiny option parser: --name value"""
    if name in argv:
        j = argv.index(name)
        v = argv[j + 1]
        del argv[j:j + 2]
        return conv(v)
    return default
