"""Graphical front end: enter a game (videos, teams, DBB data, hall) and run the pipeline.
Start:  python bb/gui.py [GAME_FOLDER]      (Windows: Basketball.bat)"""
import json, os, queue, re, shutil, subprocess, sys, threading, time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, colorchooser
from pathlib import Path

BB = Path(__file__).resolve().parent
REPO = BB.parent
sys.path.insert(0, str(BB))
import game  # noqa: E402

PREFS = Path.home() / ".basketball_gui.json"
# console python for the pipeline (pythonw has no stdout to show in the log)
PY = sys.executable[:-5] + ".exe" if sys.executable.lower().endswith("pythonw.exe") else sys.executable
PNAMES = ["Achtel", "Viertel", "Halbzeit"]
NOWIN = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if sys.platform.startswith("win") else {}
TEAM_FIELDS = ("name", "short", "full", "color", "logo", "theme")


def prefs():
    try:
        return json.load(open(PREFS, encoding="utf-8"))
    except Exception:
        return {}


def save_prefs(**kw):
    p = prefs(); p.update(kw)
    json.dump(p, open(PREFS, "w", encoding="utf-8"), indent=1)


def ids(sub):
    d = REPO / sub
    return sorted(p.name for p in d.iterdir() if (p / f"{sub[:-1]}.json").exists()) if d.exists() else []


def hexcol(c):
    return "#%02x%02x%02x" % tuple(int(v) for v in c)


def parse_periods(s):
    out = []
    for part in re.split(r"[,\s]+", s.strip()):
        if not part: continue
        if "-" in part:
            a, b = part.split("-"); out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def fmt_periods(lst):
    if lst and lst == list(range(lst[0], lst[-1] + 1)) and len(lst) > 2:
        return f"{lst[0]}-{lst[-1]}"
    return ",".join(map(str, lst))


def open_path(p):
    p = str(p)
    if sys.platform.startswith("win"): os.startfile(p)          # noqa
    elif sys.platform == "darwin": subprocess.Popen(["open", p])
    else: subprocess.Popen(["xdg-open", p])


def rel(p, base):
    """store paths inside the game folder relative to it"""
    try:
        return Path(p).resolve().relative_to(Path(base).resolve()).as_posix()
    except ValueError:
        return Path(p).as_posix()


# ============================================================================
class TeamFrame(ttk.LabelFrame):
    def __init__(self, master, title, app):
        super().__init__(master, text=title, padding=8)
        self.app = app
        self.v = {k: tk.StringVar() for k in ("club", "name", "short", "full", "logo")}
        self.color = (80, 80, 80); self.theme = None
        r = 0
        ttk.Label(self, text="Verein").grid(row=r, column=0, sticky="w")
        cf = ttk.Frame(self); cf.grid(row=r, column=1, columnspan=2, sticky="w")
        self.cb = ttk.Combobox(cf, textvariable=self.v["club"], values=["(neu)"] + ids("clubs"), state="readonly", width=12)
        self.cb.pack(side="left"); self.cb.bind("<<ComboboxSelected>>", lambda e: self.load_club())
        ttk.Button(cf, text="Als Verein speichern", command=self.save_club).pack(side="left", padx=8)
        for label, k, w in (("Name (Anzeige)", "name", 22), ("Kürzel", "short", 8), ("Voller Name", "full", 30)):
            r += 1
            ttk.Label(self, text=label).grid(row=r, column=0, sticky="w")
            ttk.Entry(self, textvariable=self.v[k], width=w).grid(row=r, column=1, columnspan=2, sticky="w")
        r += 1
        ttk.Label(self, text="Farbe").grid(row=r, column=0, sticky="w")
        self.colbtn = tk.Button(self, width=6, command=self.pick_color, relief="groove")
        self.colbtn.grid(row=r, column=1, sticky="w")
        r += 1
        ttk.Label(self, text="Logo (PNG)").grid(row=r, column=0, sticky="w")
        ttk.Entry(self, textvariable=self.v["logo"], width=30).grid(row=r, column=1, sticky="we")
        ttk.Button(self, text="…", width=3, command=self.pick_logo).grid(row=r, column=2, sticky="w", padx=6)
        r += 1
        self.preview = ttk.Label(self); self.preview.grid(row=r, column=1, sticky="w", pady=4)
        self.v["logo"].trace_add("write", lambda *a: self.show_logo())
        self.set_color(self.color)

    def set_color(self, c):
        self.color = tuple(int(x) for x in c)
        self.colbtn.configure(bg=hexcol(self.color), activebackground=hexcol(self.color))

    def pick_color(self):
        c = colorchooser.askcolor(hexcol(self.color), parent=self)
        if c and c[0]: self.set_color(c[0])

    def pick_logo(self):
        f = filedialog.askopenfilename(parent=self, filetypes=[("Bilder", "*.png *.jpg *.jpeg"), ("Alle", "*.*")])
        if f: self.v["logo"].set(f)

    def show_logo(self):
        try:
            from PIL import Image, ImageTk
            im = Image.open(self.v["logo"].get()).convert("RGBA")
            im.thumbnail((80, 80))
            self._img = ImageTk.PhotoImage(im)
            self.preview.configure(image=self._img, text="")
        except Exception:
            self.preview.configure(image="", text="(kein Logo)")

    def club_data(self, cid):
        d = json.load(open(REPO / "clubs" / cid / "club.json", encoding="utf-8-sig"))
        if d.get("logo"): d["logo"] = str(REPO / "clubs" / cid / d["logo"])
        return d

    def load_club(self):
        cid = self.v["club"].get()
        if cid in ("", "(neu)"): return
        self.fill(self.club_data(cid))

    def fill(self, d):
        for k in ("name", "short", "full", "logo"):
            self.v[k].set(d.get(k, ""))
        self.set_color(d.get("color", (80, 80, 80)))
        self.theme = d.get("theme")

    def values(self):
        d = {k: self.v[k].get().strip() for k in ("name", "short", "full", "logo")}
        d["color"] = list(self.color)
        if self.theme: d["theme"] = self.theme
        return {k: v for k, v in d.items() if v not in ("", None)}

    def to_cfg(self, gdir):
        """game.json entry: club id + fields that differ from the club"""
        d = self.values()
        cid = self.v["club"].get()
        if cid and cid != "(neu)":
            c = self.club_data(cid)
            out = {"club": cid}
            for k, v in d.items():
                cv = c.get(k)
                if k == "logo":
                    if Path(v).resolve() != Path(cv or "").resolve(): out[k] = rel(v, gdir)
                elif (list(cv) if isinstance(cv, (list, tuple)) else cv) != v:
                    out[k] = v
            return out
        if "logo" in d: d["logo"] = rel(d["logo"], gdir)
        return d

    def from_cfg(self, t, gdir):
        d = {}
        cid = t.get("club")
        if cid and (REPO / "clubs" / cid / "club.json").exists():
            d = self.club_data(cid); self.v["club"].set(cid)
        else:
            self.v["club"].set("(neu)")
        d.update({k: v for k, v in t.items() if k != "club"})
        if d.get("logo") and not Path(d["logo"]).is_absolute():
            d["logo"] = str(Path(gdir) / d["logo"])
        self.fill(d)

    def save_club(self):
        d = self.values()
        if not d.get("short"):
            messagebox.showerror("Verein", "Bitte mindestens das Kürzel eintragen.", parent=self); return
        cid = re.sub(r"[^a-z0-9_-]", "", d["short"].lower())
        cdir = REPO / "clubs" / cid
        if (cdir / "club.json").exists() and not messagebox.askyesno("Verein", f"Verein '{cid}' überschreiben?", parent=self):
            return
        cdir.mkdir(parents=True, exist_ok=True)
        if d.get("logo") and Path(d["logo"]).exists():
            src = Path(d["logo"]); dst = cdir / ("logo" + src.suffix.lower())
            if src.resolve() != dst.resolve(): shutil.copy(src, dst)
            d["logo"] = dst.name
        json.dump(d, open(cdir / "club.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        self.app.refresh_lists(); self.v["club"].set(cid); self.load_club()
        messagebox.showinfo("Verein", f"Gespeichert in clubs/{cid}/ (für alle Spiele verfügbar).", parent=self)


# ============================================================================
class HallEditor(tk.Toplevel):
    """Mark the playing floor in the panorama and the scoreboard in the fisheye."""
    PS = 0.45       # panorama display scale (2400x760 -> 1080x342)
    FS = 0.3        # fisheye display scale (1920 -> 576)

    def __init__(self, app, hall_id=None):
        super().__init__(app.root)
        self.app = app
        self.title("Halle einrichten")
        self.poly, self.sb = [], dict(game.SCOREBOARD_DEFAULTS)
        self.name = tk.StringVar(value=hall_id or "")
        self.part = tk.StringVar(value="1"); self.t = tk.StringVar(value="120")
        self.lens = tk.StringVar(); self.flip = tk.BooleanVar()
        self.part_lens()
        if hall_id and (REPO / "halls" / hall_id / "hall.json").exists():
            h = json.load(open(REPO / "halls" / hall_id / "hall.json", encoding="utf-8-sig"))
            self.poly = [tuple(p) for p in h.get("court", [])]
            self.sb.update(h.get("scoreboard", {}))
        top = ttk.Frame(self, padding=6); top.pack(fill="x")
        ttk.Label(top, text="Hallen-Name").pack(side="left")
        ttk.Entry(top, textvariable=self.name, width=16).pack(side="left", padx=4)
        ttk.Label(top, text="   Bild aus Video Teil").pack(side="left")
        pc = ttk.Combobox(top, textvariable=self.part, values=[str(i + 1) for i in range(len(app.parts))] or ["1"],
                          width=3, state="readonly"); pc.pack(side="left")
        pc.bind("<<ComboboxSelected>>", lambda e: (self.part_lens(), self.load()))
        ttk.Label(top, text="bei Sekunde").pack(side="left", padx=(6, 0))
        ttk.Entry(top, textvariable=self.t, width=6).pack(side="left", padx=4)
        ttk.Label(top, text="   Linse").pack(side="left")
        cb = ttk.Combobox(top, textvariable=self.lens, values=["1", "2"], width=3, state="readonly"); cb.pack(side="left", padx=4)
        cb.bind("<<ComboboxSelected>>", lambda e: self.set_lens())
        ttk.Checkbutton(top, text="180° drehen", variable=self.flip, command=self.set_lens).pack(side="left", padx=4)
        ttk.Button(top, text="Bild laden", command=self.load).pack(side="left", padx=4)
        ttk.Button(top, text="Polygon löschen", command=self.clear).pack(side="left", padx=4)
        ttk.Button(top, text="Speichern", command=self.save).pack(side="right")
        ttk.Label(self, padding=(6, 0), foreground="#555", wraplength=1060, justify="left", text=(
            "Panorama: Klick = Eckpunkt hinzufügen, Punkt ziehen = verschieben, Rechtsklick = Punkt löschen. "
            "Nur das Spielfeld einschließen (keine Zuschauer/Bänke).  Fisheye unten: Klick auf die Mitte der Anzeigetafel.  "
            "Für jeden Teil die Linse wählen, die aufs Spielfeld schaut (steht das Bild Kopf: 180° drehen).")
        ).pack(fill="x")
        self.shown = tk.StringVar(value="")
        ttk.Label(self, textvariable=self.shown, padding=(6, 2), foreground="#06c").pack(fill="x")
        self.cpan = tk.Canvas(self, width=int(2400 * self.PS), height=int(760 * self.PS), bg="#222", highlightthickness=0)
        self.cpan.pack(padx=6, pady=6)
        bot = ttk.Frame(self); bot.pack(fill="x", padx=6, pady=(0, 6))
        self.cfish = tk.Canvas(bot, width=int(1920 * self.FS), height=int(1920 * self.FS * 0.75), bg="#222", highlightthickness=0)
        self.cfish.pack(side="left")
        right = ttk.Frame(bot, padding=(10, 0)); right.pack(side="left", fill="y")
        mf = ttk.Frame(right); mf.pack(anchor="w", pady=(0, 4))
        ttk.Label(mf, text="Suchbereich ± (px)").pack(side="left")
        self.margin = tk.StringVar(value=str(app.cfg.get("scoreboard_margin", 40)))
        sp = ttk.Spinbox(mf, from_=10, to=150, increment=10, width=5, textvariable=self.margin, command=self.redraw)
        sp.pack(side="left", padx=4); sp.bind("<Return>", lambda e: self.redraw())
        ttk.Label(right, text="Anzeigetafel (vergrößert)").pack(anchor="w")
        self.czoom = tk.Canvas(right, width=48 * 7, height=36 * 7, bg="#222", highlightthickness=0)
        self.czoom.pack(anchor="w")
        ttk.Label(right, foreground="#555", wraplength=380, justify="left", text=(
            "Gelb = Bereich der Spieluhr, Cyan = Bereich des Spielstands. Mit den Pfeiltasten verschieben "
            "(1 px), mit Umschalt+Pfeil 10 px. Das Bild, auf dem die Anzeige markiert wird, ist die Referenz: "
            "wackelt die Kamera, sucht das Programm die Anzeige im gestrichelten Bereich.")).pack(anchor="w", pady=6)
        self.cpan.bind("<Button-1>", self.pan_down); self.cpan.bind("<B1-Motion>", self.pan_drag)
        self.cpan.bind("<Button-3>", self.pan_del); self.cpan.bind("<Button-2>", self.pan_del)
        self.cfish.bind("<Button-1>", self.fish_click)
        for k, (dx, dy) in {"Left": (-1, 0), "Right": (1, 0), "Up": (0, -1), "Down": (0, 1)}.items():
            self.bind(f"<{k}>", lambda e, dx=dx, dy=dy: self.nudge(dx, dy))
            self.bind(f"<Shift-{k}>", lambda e, dx=dx, dy=dy: self.nudge(10 * dx, 10 * dy))
        self.drag = None; self.fish = None; self.pan = None; self.fish_n = None; self.kn = 1.0
        self.sb_ref = None                    # (part, second) of the frame the board was marked on
        self.after(100, self.load)

    def part_lens(self):
        """show the lens stored for the selected part (default: game setting, else 1)"""
        c, i = self.app.cfg, int(self.part.get()) - 1
        p = self.app.parts[i] if i < len(self.app.parts) else {}
        self.lens.set(str(p.get("lens", c.get("lens", 1))))
        self.flip.set(bool(p.get("lens_flip", c.get("lens_flip", False))))

    def set_lens(self):
        """lens choice applies to the selected part"""
        i = int(self.part.get()) - 1
        if i < len(self.app.parts):
            self.app.parts[i]["lens"] = int(self.lens.get())
            if self.flip.get(): self.app.parts[i]["lens_flip"] = True
            else: self.app.parts[i].pop("lens_flip", None)
        self.load()

    def load(self):
        import numpy as np, cv2, geo
        from PIL import Image, ImageTk
        parts = self.app.parts
        if not parts:
            messagebox.showinfo("Halle", "Erst im Reiter 'Videos' ein Video eintragen.", parent=self); return
        video = self.app.abs(parts[int(self.part.get()) - 1]["video"])
        S = 1920
        self.shown.set(f"lädt … Teil {self.part.get()}, Linse {self.lens.get()}, Sekunde {self.t.get()}")
        self.config(cursor="watch"); self.update()
        try:
            self._load(video, S)
        finally:
            self.config(cursor="")

    def _load(self, video, S):
        import numpy as np, cv2, geo
        from PIL import Image, ImageTk
        lmap, lvf, kn = game.lens_args(video, self.lens.get(), self.flip.get(), native=True)
        N = int(round(S * kn))
        p = subprocess.run(["ffmpeg", "-v", "error", "-ss", self.t.get(), "-i", str(video), "-frames:v", "1", *lmap, "-vf",
                            lvf, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, **NOWIN)
        if len(p.stdout) < N * N * 3:
            msg = p.stderr.decode(errors="replace")[-500:].strip()
            if not msg:
                try:
                    d = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                              str(video)], capture_output=True, text=True, **NOWIN).stdout.strip())
                    msg = f"Sekunde {self.t.get()} liegt hinter dem Videoende - Teil {self.part.get()} ist {d:.0f} s lang."
                except ValueError:
                    msg = "kein Bild zu dieser Sekunde"
            self.shown.set("Kein Bild geladen - angezeigt wird noch das vorherige.")
            messagebox.showerror("Halle", "Bild konnte nicht gelesen werden:\n" + msg, parent=self)
            return
        self.fish_n = np.frombuffer(p.stdout[:N * N * 3], np.uint8).reshape(N, N, 3); self.kn = kn
        img = self.fish_n if N == S else cv2.resize(self.fish_n, (S, S), interpolation=cv2.INTER_AREA)
        mx, my = geo.pan_maps()
        self.pan = cv2.remap(img, mx, my, cv2.INTER_LINEAR)
        self.fish = img
        pim = Image.fromarray(self.pan).resize((int(2400 * self.PS), int(760 * self.PS)))
        self._pimg = ImageTk.PhotoImage(pim)
        h = int(1920 * self.FS * 0.75)
        fim = Image.fromarray(img).resize((int(1920 * self.FS), int(1920 * self.FS))).crop((0, int(1920 * self.FS) - h, int(1920 * self.FS), int(1920 * self.FS)))
        self._fy0 = 1920 - h / self.FS          # top of the shown part of the fisheye (source px)
        self._fimg = ImageTk.PhotoImage(fim)
        mode, L = game.lens_layout(video)
        how = {"sbs": f"beide Linsen in einer Datei ({2 * L}x{L})", "streams": f"eine Spur je Linse ({L}x{L})",
               "single": f"nur EINE Linse in dieser Datei ({L}x{L}) - Linsenwahl wirkt hier nicht"}[mode]
        self.shown.set(f"Angezeigt: Teil {self.part.get()} ({Path(video).name}), Linse {self.lens.get()}"
                       f"{', gedreht' if self.flip.get() else ''}, Sekunde {self.t.get()}  –  {how}")
        self.redraw()

    def redraw(self):
        c = self.cpan; c.delete("all")
        if self.pan is not None: c.create_image(0, 0, image=self._pimg, anchor="nw")
        pts = [(x * self.PS, y * self.PS) for x, y in self.poly]
        if len(pts) >= 2:
            c.create_line(*sum(pts + [pts[0]], ()), fill="yellow", width=2)
        for x, y in pts:
            c.create_oval(x - 4, y - 4, x + 4, y + 4, fill="yellow", outline="black")
        f = self.cfish; f.delete("all")
        if self.fish is not None:
            f.create_image(0, 0, image=self._fimg, anchor="nw")
            sb = self.sb; y0 = self._fy0
            f.create_rectangle(sb["x"] * self.FS, (sb["y"] - y0) * self.FS, (sb["x"] + sb["w"]) * self.FS,
                               (sb["y"] + sb["h"] - y0) * self.FS, outline="red", width=2)
            m = self.marg()
            f.create_rectangle((sb["x"] - m) * self.FS, (sb["y"] - m - y0) * self.FS, (sb["x"] + sb["w"] + m) * self.FS,
                               (sb["y"] + sb["h"] + m - y0) * self.FS, outline="orange", dash=(4, 3))
            self.draw_zoom()

    def draw_zoom(self):
        from PIL import Image, ImageTk
        sb = self.sb; z = 7
        k = self.kn                            # crop from the full-resolution lens image, smooth enlargement
        crop = self.fish_n[int(sb["y"] * k):int((sb["y"] + sb["h"]) * k), int(sb["x"] * k):int((sb["x"] + sb["w"]) * k)]
        if crop.size == 0: return
        self._zimg = ImageTk.PhotoImage(Image.fromarray(crop).resize((sb["w"] * z, sb["h"] * z), Image.LANCZOS))
        c = self.czoom; c.delete("all"); c.configure(width=sb["w"] * z, height=sb["h"] * z)
        c.create_image(0, 0, image=self._zimg, anchor="nw")
        c0, c1 = sb["cols"]
        for (r0, r1), col in ((sb["clock_rows"], "yellow"), (sb["score_rows"], "cyan")):
            c.create_rectangle(c0 * z, r0 * z, c1 * z, r1 * z, outline=col, width=2)

    def near(self, e):
        for i, (x, y) in enumerate(self.poly):
            if abs(x * self.PS - e.x) < 8 and abs(y * self.PS - e.y) < 8: return i
        return None

    def pan_down(self, e):
        i = self.near(e)
        if i is None:
            # insert into the closest edge (or append)
            p = (round(e.x / self.PS), round(e.y / self.PS))
            if len(self.poly) >= 3:
                import numpy as np
                P = np.array(self.poly + [self.poly[0]], float); q = np.array(p, float)
                d = []
                for a, b in zip(P[:-1], P[1:]):
                    t = np.clip(np.dot(q - a, b - a) / max(1e-9, np.dot(b - a, b - a)), 0, 1)
                    d.append(np.linalg.norm(a + t * (b - a) - q))
                i = int(np.argmin(d)) + 1
                self.poly.insert(i, p)
            else:
                self.poly.append(p); i = len(self.poly) - 1
        self.drag = i; self.redraw()

    def pan_drag(self, e):
        if self.drag is not None:
            self.poly[self.drag] = (round(e.x / self.PS), round(e.y / self.PS)); self.redraw()

    def pan_del(self, e):
        i = self.near(e)
        if i is not None: del self.poly[i]; self.redraw()

    def clear(self):
        self.poly = []; self.redraw()

    def fish_click(self, e):
        if self.fish is None: return
        self.sb["x"] = int(e.x / self.FS - self.sb["w"] / 2)
        self.sb["y"] = int(e.y / self.FS + self._fy0 - self.sb["h"] / 2)
        self.sb_ref = (int(self.part.get()), float(self.t.get())); self.redraw()

    def nudge(self, dx, dy):
        self.sb["x"] += dx; self.sb["y"] += dy
        if self.fish is not None: self.sb_ref = (int(self.part.get()), float(self.t.get()))
        self.redraw()

    def marg(self):
        try: return max(10, min(150, int(float(self.margin.get()))))
        except ValueError: return 40

    def save(self):
        hid = re.sub(r"[^a-z0-9_-]", "", self.name.get().strip().lower().replace(" ", "-"))
        if not hid:
            messagebox.showerror("Halle", "Bitte einen Namen eingeben.", parent=self); return
        if len(self.poly) < 3:
            messagebox.showerror("Halle", "Das Spielfeld braucht mindestens 3 Eckpunkte.", parent=self); return
        d = REPO / "halls" / hid; d.mkdir(parents=True, exist_ok=True)
        f = d / "hall.json"
        h = json.load(open(f, encoding="utf-8-sig")) if f.exists() else {"name": self.name.get().strip()}
        h["court"] = [list(map(int, p)) for p in self.poly]; h["scoreboard"] = self.sb
        json.dump(h, open(f, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        self.app.refresh_lists(); self.app.v["hall"].set(hid)
        c = self.app.cfg
        for p in self.app.parts:            # lens per part (game default for parts not looked at)
            p.setdefault("lens", int(c.get("lens", 1)))
            if c.get("lens_flip") and "lens_flip" not in p: p["lens_flip"] = True
        c.pop("lens", None); c.pop("lens_flip", None)
        if self.sb_ref: c["scoreboard_ref"] = {"part": self.sb_ref[0], "t": self.sb_ref[1]}
        c["scoreboard_margin"] = self.marg()
        if self.app.gdir and self.app.parts: self.app.save(quiet=True)
        info = ", ".join(f"Teil {i + 1}: Linse {p['lens']}{' gedreht' if p.get('lens_flip') else ''}"
                         for i, p in enumerate(self.app.parts))
        messagebox.showinfo("Halle", f"Gespeichert: halls/{hid}/hall.json\n{info}", parent=self)


# ============================================================================
class App:
    def __init__(self, root, gdir=None):
        self.root = root
        root.title("Basketball 360° → 2D")
        root.geometry("1100x780")
        self.gdir = None; self.cfg = {}; self.parts = []
        self.proc = None; self.q = queue.Queue()
        self.v = {k: tk.StringVar() for k in ("gdir", "title", "date", "hall", "pcount", "pmin", "pname", "own",
                                              "footer", "work", "output", "pbp", "achtel")}
        self.gpu = tk.BooleanVar(value=True)
        self.force = tk.BooleanVar(value=False)
        self.video = tk.BooleanVar(value=True)

        bar = ttk.Frame(root, padding=6); bar.pack(fill="x")
        ttk.Label(bar, text="Spiel-Ordner").pack(side="left")
        ttk.Entry(bar, textvariable=self.v["gdir"], state="readonly").pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(bar, text="Neues Spiel…", command=self.new_game).pack(side="left")
        ttk.Button(bar, text="Öffnen…", command=self.open_game).pack(side="left", padx=4)
        ttk.Button(bar, text="Speichern", command=self.save).pack(side="left")

        nb = ttk.Notebook(root); nb.pack(fill="both", expand=True, padx=6, pady=(0, 6)); self.nb = nb
        self.tab_game(nb); self.tab_teams(nb); self.tab_videos(nb); self.tab_data(nb); self.tab_run(nb)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        gdir = gdir or prefs().get("last")
        if gdir and (Path(gdir) / "game.json").exists():
            self.load(gdir)
        else:
            self.defaults()
        self.root.after(200, self.poll)

    # ---- tabs --------------------------------------------------------------
    def row(self, f, r, label, widget, hint=None):
        ttk.Label(f, text=label).grid(row=r, column=0, sticky="w", pady=3)
        widget.grid(row=r, column=1, sticky="w", pady=3)
        if hint: ttk.Label(f, text=hint, foreground="#666").grid(row=r, column=2, sticky="w", padx=8)

    def path_row(self, f, r, label, key, kind="dir", hint=None, types=None):
        fr = ttk.Frame(f)
        ttk.Entry(fr, textvariable=self.v[key], width=60).pack(side="left")

        def pick():
            if kind == "dir":
                p = filedialog.askdirectory(parent=self.root)
            else:
                p = filedialog.askopenfilename(parent=self.root, filetypes=types or [("Alle", "*.*")])
            if p: self.v[key].set(p)
        ttk.Button(fr, text="…", width=3, command=pick).pack(side="left", padx=4)
        self.row(f, r, label, fr, hint)

    def tab_game(self, nb):
        f = ttk.Frame(nb, padding=12); nb.add(f, text="Spiel")
        self.row(f, 0, "Titel", ttk.Entry(f, textvariable=self.v["title"], width=40), "z. B. Kettwig - MTG")
        self.row(f, 1, "Datum", ttk.Entry(f, textvariable=self.v["date"], width=12), "JJJJ-MM-TT")
        hf = ttk.Frame(f)
        self.hall_cb = ttk.Combobox(hf, textvariable=self.v["hall"], values=ids("halls"), width=18)
        self.hall_cb.pack(side="left")
        ttk.Button(hf, text="Halle einrichten…", command=lambda: HallEditor(self, self.v["hall"].get() or None)).pack(side="left", padx=6)
        self.row(f, 2, "Halle", hf, "Spielfeld + Anzeigetafel; je Kameraposition einmal einrichten")
        pf = ttk.Frame(f)
        ttk.Spinbox(pf, from_=1, to=16, textvariable=self.v["pcount"], width=4).pack(side="left")
        ttk.Label(pf, text=" × ").pack(side="left")
        ttk.Spinbox(pf, from_=1, to=20, textvariable=self.v["pmin"], width=4).pack(side="left")
        ttk.Label(pf, text=" min, Name ").pack(side="left")
        ttk.Combobox(pf, textvariable=self.v["pname"], values=PNAMES, width=10).pack(side="left")
        self.row(f, 3, "Spielabschnitte", pf, "U12: 8 × 5 min Achtel")
        of = ttk.Frame(f)
        ttk.Radiobutton(of, text="Heim", variable=self.v["own"], value="home").pack(side="left")
        ttk.Radiobutton(of, text="Gast", variable=self.v["own"], value="away").pack(side="left", padx=8)
        self.row(f, 4, "Eigenes Team", of, "Statistik-Einblendungen und Kartenfarben")
        self.row(f, 5, "Fußzeile", ttk.Entry(f, textvariable=self.v["footer"], width=60), "leer = '<Verein> · Daten: DBB Scores'")
        self.path_row(f, 6, "Arbeitsordner", "work", hint="Zwischenergebnisse (groß); leer = <Spiel>/work")
        self.path_row(f, 7, "Ausgabeordner", "output", hint="Videos, Overlays, Timeline; leer = <Spiel>/output")
        self.row(f, 8, "NVIDIA-GPU", ttk.Checkbutton(f, variable=self.gpu), "aus = CPU (sehr langsam)")

    def tab_teams(self, nb):
        f = ttk.Frame(nb, padding=12); nb.add(f, text="Teams")
        self.home = TeamFrame(f, "Heim", self); self.home.grid(row=0, column=0, sticky="nw", padx=(0, 12))
        self.away = TeamFrame(f, "Gast", self); self.away.grid(row=0, column=1, sticky="nw")
        ttk.Label(f, foreground="#666", wraplength=900, justify="left", text=(
            "Das Kürzel muss genau so geschrieben sein wie die Teamspalte im Spielbericht (z. B. KSV, MTG). "
            "'Als Verein speichern' legt den Verein unter clubs/ ab, damit er beim nächsten Spiel nur noch ausgewählt "
            "werden muss.")).grid(row=1, column=0, columnspan=2, sticky="w", pady=12)

    def tab_videos(self, nb):
        f = ttk.Frame(nb, padding=12); nb.add(f, text="Videos")
        ttk.Label(f, foreground="#666", wraplength=950, justify="left", text=(
            "Die .insv-Dateien der Kamera in der richtigen Reihenfolge. Start = Sekunde im Video, ab der die "
            "Kamera fest steht (davor wird nichts gerendert). Abschnitte = welche Achtel/Viertel in diesem Video "
            "liegen, z. B. 1-4.")).pack(anchor="w")
        cols = ("nr", "video", "start", "periods")
        self.tv = ttk.Treeview(f, columns=cols, show="headings", height=6)
        for c, t, w in zip(cols, ("#", "Datei", "Start (s)", "Abschnitte"), (40, 620, 90, 120)):
            self.tv.heading(c, text=t); self.tv.column(c, width=w, anchor="w")
        self.tv.pack(fill="x", pady=8)
        self.tv.bind("<<TreeviewSelect>>", lambda e: self.sel_part())
        bf = ttk.Frame(f); bf.pack(fill="x")
        ttk.Button(bf, text="Videos hinzufügen…", command=self.add_videos).pack(side="left")
        ttk.Button(bf, text="Entfernen", command=self.del_part).pack(side="left", padx=4)
        ttk.Button(bf, text="↑", width=3, command=lambda: self.move_part(-1)).pack(side="left")
        ttk.Button(bf, text="↓", width=3, command=lambda: self.move_part(1)).pack(side="left", padx=4)
        ttk.Button(bf, text="Abschnitte gleichmäßig verteilen", command=self.spread).pack(side="left", padx=12)
        ef = ttk.LabelFrame(f, text="Ausgewähltes Video", padding=8); ef.pack(fill="x", pady=10)
        self.pv_start = tk.StringVar(); self.pv_per = tk.StringVar()
        ttk.Label(ef, text="Start (s)").pack(side="left")
        ttk.Entry(ef, textvariable=self.pv_start, width=8).pack(side="left", padx=4)
        ttk.Label(ef, text="Abschnitte").pack(side="left", padx=(12, 0))
        ttk.Entry(ef, textvariable=self.pv_per, width=12).pack(side="left", padx=4)
        ttk.Button(ef, text="Übernehmen", command=self.set_part).pack(side="left", padx=8)
        ttk.Button(ef, text="Vorschaubild", command=self.preview_frame).pack(side="left")

    def tab_data(self, nb):
        f = ttk.Frame(nb, padding=12); nb.add(f, text="Spieldaten")
        ttk.Label(f, foreground="#666", wraplength=950, justify="left", text=(
            "Daten aus der DBB-App. Dateien außerhalb des Spiel-Ordners werden beim Speichern hineinkopiert.")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        self.path_row(f, 1, "Spielbericht (CSV)", "pbp", "file", "period, clock_remaining, team, event, player, score_home, score_away",
                      [("CSV", "*.csv"), ("Alle", "*.*")])
        self.path_row(f, 2, "Statistik je Abschnitt", "achtel", "file", "achtel.json: Spielminuten/Punkte je Spieler (optional)",
                      [("JSON", "*.json"), ("Alle", "*.*")])
        self.kader = tk.StringVar(value="")
        ttk.Label(f, text="Kader").grid(row=3, column=0, sticky="nw", pady=3)
        ttk.Label(f, textvariable=self.kader, foreground="#333", wraplength=760, justify="left").grid(
            row=3, column=1, columnspan=2, sticky="w", pady=3)
        sf = ttk.LabelFrame(f, text="Screenshots aus der DBB-App", padding=8)
        sf.grid(row=4, column=0, columnspan=3, sticky="we", pady=10)
        ttk.Label(sf, foreground="#666", wraplength=900, justify="left", text=(
            "Ohne eigene Spielbericht-CSV werden die Screenshots beim Ausführen per Claude API ausgelesen "
            "(API-Schlüssel nötig: ANTHROPIC_API_KEY oder 'ant auth login'). Ergebnis: pbp.csv, achtel.json. "
            "Auffälligkeiten stehen in dbb_check.txt. Eine selbst eingetragene oder von Hand "
            "geänderte CSV wird nie überschrieben.")).pack(side="bottom", anchor="w", pady=(6, 0))
        self.shots = tk.Listbox(sf, height=6, width=100); self.shots.pack(side="left", fill="x", expand=True)
        sb = ttk.Frame(sf); sb.pack(side="left", padx=6)
        ttk.Button(sb, text="Hinzufügen…", command=self.add_shots).pack(fill="x")
        ttk.Button(sb, text="Ordner öffnen", command=lambda: self.gdir and open_path(self.shot_dir())).pack(fill="x", pady=4)
        ttk.Button(sb, text="Jetzt auslesen", command=self.read_shots).pack(fill="x")
        of = ttk.LabelFrame(f, text="Hinweise zu Körben (overrides.json)", padding=8)
        of.grid(row=5, column=0, columnspan=3, sticky="nsew")
        f.rowconfigure(5, weight=1); f.columnconfigure(2, weight=1)
        self.ov = tk.Text(of, height=10, font=("Consolas", 10)); self.ov.pack(fill="both", expand=True)
        ttk.Label(of, foreground="#666", text='Beispiel: {"notes": {"26:45": "fälschlicherweise gezählt"}}  – Spielstand laut Spielbericht -> '
                  'Text statt des Spielernamens').pack(anchor="w")

    def tab_run(self, nb):
        f = ttk.Frame(nb, padding=12); nb.add(f, text="Ausführen"); self.run_tab = f
        bf = ttk.Frame(f); bf.pack(fill="x")
        self.b_check = ttk.Button(bf, text="① 2D-Videos erzeugen", command=self.run_check)
        self.b_check.pack(side="left")
        self.b_finish = ttk.Button(bf, text="② Marker übernehmen…", command=self.run_finish)
        self.b_finish.pack(side="left", padx=6)
        self.b_marks = ttk.Button(bf, text="Marker setzen…", command=self.run_marks)
        self.b_marks.pack(side="left", padx=(6, 0), before=self.b_finish)
        self.b_prev = ttk.Button(bf, text="Probeclip…", command=self.run_preview); self.b_prev.pack(side="left")
        self.b_stop = ttk.Button(bf, text="■ Abbrechen", command=self.stop, state="disabled"); self.b_stop.pack(side="left", padx=6)
        ttk.Checkbutton(bf, text="Alles neu berechnen", variable=self.force).pack(side="left", padx=12)
        ttk.Checkbutton(bf, text="② rendert gleich das fertige Video (MP4)", variable=self.video).pack(side="left")
        ttk.Button(bf, text="Ausgabeordner öffnen", command=lambda: self.gdir and open_path(self.cur_output())).pack(side="right")
        pw = ttk.PanedWindow(f, orient="vertical"); pw.pack(fill="both", expand=True, pady=8)
        self.st = ttk.Treeview(pw, columns=("s", "t"), show="tree headings", height=10)
        self.st.heading("#0", text="Schritt"); self.st.heading("s", text="Status"); self.st.heading("t", text="Dauer")
        self.st.column("#0", width=520); self.st.column("s", width=160); self.st.column("t", width=80)
        pw.add(self.st, weight=1)
        lf = ttk.Frame(pw); pw.add(lf, weight=2)
        self.log = tk.Text(lf, height=14, font=("Consolas", 9), wrap="none", bg="#111", fg="#ddd", insertbackground="#ddd")
        ys = ttk.Scrollbar(lf, command=self.log.yview); self.log.configure(yscrollcommand=ys.set)
        self.log.pack(side="left", fill="both", expand=True); ys.pack(side="left", fill="y")
        self.status = tk.StringVar(value="Bereit.")
        ttk.Label(f, textvariable=self.status, font=("", 10, "bold")).pack(anchor="w")

    # ---- game load/save --------------------------------------------------
    def defaults(self):
        self.gdir = None; self.cfg = {}; self.parts = []
        for k, v in dict(gdir="", title="", date=time.strftime("%Y-%m-%d"), hall="", pcount="8", pmin="5",
                         pname="Achtel", own="away", footer="", work="", output="", pbp="", achtel="").items():
            self.v[k].set(v)
        p = prefs()
        self.home.fill({}); self.away.fill({})
        self.home.v["club"].set("(neu)"); self.away.v["club"].set("(neu)")
        if p.get("own_club") in ids("clubs"):
            side = self.away if p.get("own", "away") == "away" else self.home
            side.v["club"].set(p["own_club"]); side.load_club(); self.v["own"].set(p.get("own", "away"))
        if p.get("hall") in ids("halls"): self.v["hall"].set(p["hall"])
        self.ov.delete("1.0", "end"); self.ov.insert("1.0", '{\n "periods": {},\n "pins": {},\n "notes": {}\n}\n')
        self.refresh_parts(); self.refresh_shots()

    def abs(self, p):
        p = Path(os.path.expandvars(str(p)))
        return p if p.is_absolute() or not self.gdir else Path(self.gdir) / p

    def load(self, gdir):
        self.gdir = Path(gdir).resolve()
        c = self.cfg = json.load(open(self.gdir / "game.json", encoding="utf-8-sig"))
        self.v["gdir"].set(str(self.gdir))
        per = c.get("periods", {})
        for k, v in dict(title=c.get("title", ""), date=c.get("date", ""), hall=c.get("hall", ""),
                         pcount=str(per.get("count", 8)), pmin=str(per.get("minutes", 5)), pname=per.get("name", "Achtel"),
                         own=c.get("own", "away"), footer=c.get("footer", ""), work=c.get("work", ""), output=c.get("output", ""),
                         pbp=c.get("pbp", "pbp.csv"), achtel=c.get("achtel", "achtel.json")).items():
            self.v[k].set(v)
        for key in ("pbp", "achtel"):
            if not self.abs(self.v[key].get()).exists(): self.v[key].set("")
        self.gpu.set(bool(c.get("gpu", True)))
        self.home.from_cfg(c.get("home", {}), self.gdir); self.away.from_cfg(c.get("away", {}), self.gdir)
        self.parts = [dict(p) for p in c.get("parts", [])]
        ovf = self.gdir / c.get("overrides", "overrides.json")
        self.ov.delete("1.0", "end")
        txt = '{\n "periods": {},\n "pins": {},\n "notes": {}\n}\n'
        if ovf.exists():
            txt = ovf.read_text(encoding="utf-8-sig")
            try: txt = json.dumps(json.loads(txt), indent=1, ensure_ascii=False) + "\n"
            except json.JSONDecodeError: pass
        self.ov.insert("1.0", txt)
        self.refresh_parts(); self.refresh_shots(); self.show_kader()
        self.root.title(f"Basketball 360° → 2D – {c.get('title', self.gdir.name)}")
        save_prefs(last=str(self.gdir))
        self.show_stages()

    def new_game(self):
        base = filedialog.askdirectory(parent=self.root, title="Ordner wählen, in dem der Spiel-Ordner angelegt wird",
                                       initialdir=prefs().get("games_base", str(REPO / "games")))
        if not base: return
        self.defaults()
        self.nb.select(0)
        name = tk.simpledialog.askstring("Neues Spiel", "Name des Spiel-Ordners (z. B. 2027-01-10_mtg-ssv):",
                                         parent=self.root, initialvalue=time.strftime("%Y-%m-%d_"))
        if not name: return
        d = Path(base) / name
        if (d / "game.json").exists():
            messagebox.showerror("Neues Spiel", "Dort gibt es schon ein Spiel."); return
        d.mkdir(parents=True, exist_ok=True)
        self.gdir = d.resolve(); self.v["gdir"].set(str(self.gdir))
        save_prefs(games_base=str(base))
        self.status.set("Neues Spiel – Felder ausfüllen und speichern.")

    def open_game(self):
        d = filedialog.askdirectory(parent=self.root, title="Spiel-Ordner (mit game.json) wählen",
                                    initialdir=prefs().get("games_base", str(REPO / "games")))
        if not d: return
        if not (Path(d) / "game.json").exists():
            messagebox.showerror("Öffnen", "In diesem Ordner liegt keine game.json."); return
        self.load(d)

    def take_file(self, key, name):
        """copy an input file into the game folder (fixed name), return the name stored in game.json"""
        src = self.v[key].get().strip()
        if not src: return name
        p = self.abs(src)
        dst = self.gdir / name
        if p.exists() and p.resolve() != dst.resolve():
            shutil.copy(p, dst)
        self.v[key].set(name)
        return name

    def save(self, quiet=False):
        if not self.gdir:
            messagebox.showinfo("Speichern", "Erst 'Neues Spiel…' oder 'Öffnen…'."); return False
        try:
            ov = json.loads(self.ov.get("1.0", "end").strip() or "{}")
        except json.JSONDecodeError as e:
            messagebox.showerror("Korrekturen", f"overrides.json ist kein gültiges JSON:\n{e}"); return False
        if not self.parts:
            messagebox.showerror("Speichern", "Mindestens ein Video eintragen (Reiter 'Videos')."); return False
        c = dict(self.cfg)
        c.update(title=self.v["title"].get().strip() or self.gdir.name, date=self.v["date"].get().strip(),
                 hall=self.v["hall"].get().strip(), own=self.v["own"].get(),
                 periods={"count": int(self.v["pcount"].get()), "minutes": float(self.v["pmin"].get()),
                          "name": self.v["pname"].get().strip() or "Achtel"},
                 home=self.home.to_cfg(self.gdir), away=self.away.to_cfg(self.gdir), parts=self.parts, gpu=self.gpu.get(),
                 pbp=self.take_file("pbp", "pbp.csv"), achtel=self.take_file("achtel", "achtel.json"),
                 overrides="overrides.json")
        c.pop("roster", None)
        if c["periods"]["minutes"] == int(c["periods"]["minutes"]): c["periods"]["minutes"] = int(c["periods"]["minutes"])
        for k in ("footer", "work", "output"):
            v = self.v[k].get().strip()
            if v: c[k] = rel(v, self.gdir) if k != "footer" else v
            else: c.pop(k, None)
        if not c["hall"]: c.pop("hall")
        json.dump(c, open(self.gdir / "game.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        json.dump(ov, open(self.gdir / "overrides.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        self.cfg = c
        own = self.away if c["own"] == "away" else self.home
        save_prefs(last=str(self.gdir), own=c["own"], own_club=own.v["club"].get(), hall=c.get("hall"))
        try:
            game.load(self.gdir)
        except Exception as e:
            messagebox.showerror("Speichern", f"Gespeichert, aber die Konfiguration ist unvollständig:\n{e}"); return False
        if not quiet: self.status.set(f"Gespeichert: {self.gdir / 'game.json'}")
        self.show_kader()
        self.show_stages()
        return True

    def refresh_lists(self):
        self.hall_cb.configure(values=ids("halls"))
        for t in (self.home, self.away): t.cb.configure(values=["(neu)"] + ids("clubs"))

    def cur_output(self):
        o = self.v["output"].get().strip()
        return self.abs(o) if o else self.gdir / "output"

    # ---- videos ------------------------------------------------------------
    def refresh_parts(self):
        self.tv.delete(*self.tv.get_children())
        for i, p in enumerate(self.parts, 1):
            self.tv.insert("", "end", iid=str(i - 1), values=(i, p["video"], p.get("start", 0), fmt_periods(p.get("periods", []))))

    def sel(self):
        s = self.tv.selection()
        return int(s[0]) if s else None

    def sel_part(self):
        i = self.sel()
        if i is None: return
        p = self.parts[i]; self.pv_start.set(str(p.get("start", 0))); self.pv_per.set(fmt_periods(p.get("periods", [])))

    def set_part(self):
        i = self.sel()
        if i is None: return
        try:
            self.parts[i]["start"] = float(self.pv_start.get().replace(",", "."))
            if self.parts[i]["start"] == int(self.parts[i]["start"]): self.parts[i]["start"] = int(self.parts[i]["start"])
            self.parts[i]["periods"] = parse_periods(self.pv_per.get())
        except ValueError:
            messagebox.showerror("Video", "Start: Zahl in Sekunden; Abschnitte z. B. 1-4 oder 5,6,7,8"); return
        self.refresh_parts(); self.tv.selection_set(str(i))

    def add_videos(self):
        fs = filedialog.askopenfilenames(parent=self.root, title="Videos der 360°-Kamera",
                                         filetypes=[("Insta360 / Video", "*.insv *.mp4 *.mov"), ("Alle", "*.*")])
        for f in sorted(fs):
            self.parts.append({"video": Path(f).as_posix(), "start": 0, "periods": []})
        self.spread(only_empty=True); self.refresh_parts()

    def del_part(self):
        i = self.sel()
        if i is not None: del self.parts[i]; self.refresh_parts()

    def move_part(self, d):
        i = self.sel()
        if i is None or not 0 <= i + d < len(self.parts): return
        self.parts[i], self.parts[i + d] = self.parts[i + d], self.parts[i]
        self.refresh_parts(); self.tv.selection_set(str(i + d))

    def spread(self, only_empty=False):
        if not self.parts: return
        if only_empty and all(p.get("periods") for p in self.parts): return
        n = int(self.v["pcount"].get() or 8); m = len(self.parts)
        for i, p in enumerate(self.parts):
            p["periods"] = list(range(i * n // m + 1, (i + 1) * n // m + 1))
        self.refresh_parts()

    def preview_frame(self):
        i = self.sel()
        if i is None: return
        p = self.parts[i]
        out = Path(os.environ.get("TEMP", "/tmp")) / f"bb_preview_{i + 1}.jpg"
        lmap, lvf, _ = game.lens_args(self.abs(p["video"]), p.get("lens", self.cfg.get("lens", 1)),
                                      p.get("lens_flip", self.cfg.get("lens_flip", False)))
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(self.pv_start.get() or 0), "-i", str(self.abs(p["video"])),
                            "-frames:v", "1", *lmap, "-vf", game.vf(lvf, "scale=960:-1"), str(out)], capture_output=True, **NOWIN)
        if r.returncode == 0: open_path(out)
        else: messagebox.showerror("Vorschau", r.stderr.decode(errors="replace")[-500:])

    # ---- screenshots -------------------------------------------------------
    def shot_dir(self):
        d = self.gdir / "screenshots"; d.mkdir(exist_ok=True); return d

    def refresh_shots(self):
        self.shots.delete(0, "end")
        if self.gdir and (self.gdir / "screenshots").exists():
            for p in sorted((self.gdir / "screenshots").iterdir()): self.shots.insert("end", p.name)

    def read_shots(self):
        if not self.gdir or not (self.gdir / "screenshots").exists():
            messagebox.showinfo("Screenshots", "Erst Screenshots hinzufügen."); return
        if self.v["pbp"].get().strip() and not messagebox.askyesno(
                "Screenshots", "Es ist bereits ein Spielbericht eingetragen. Eine eigene oder von Hand geänderte CSV "
                "wird nicht überschrieben - dann passiert nichts. Trotzdem starten?"):
            return
        self.after_run = self.shots_done
        self.start(["--only", "dbb"], "check")

    def show_kader(self):
        try:
            K = game.load(self.gdir).kader()
            txt = "\n".join(f"{t}: " + (", ".join(f"#{n} {v}".strip() for n, v in d.items()) or "–") for t, d in K.items())
            self.kader.set(txt + "\n(aus dem Spielbericht; nur wer gespielt hat)")
        except Exception:
            self.kader.set("wird aus dem Spielbericht erstellt (nur wer gespielt hat)")

    def shots_done(self, rc):
        self.show_kader()
        for key, name in (("pbp", "pbp.csv"), ("achtel", "achtel.json")):
            if (self.gdir / name).exists(): self.v[key].set(name)
        rep = self.gdir / "dbb_check.txt"
        if rc == 0 and rep.exists():
            messagebox.showinfo("Screenshots ausgelesen", rep.read_text(encoding="utf-8")[:3000])

    def add_shots(self):
        if not self.gdir:
            messagebox.showinfo("Screenshots", "Erst 'Neues Spiel…' oder 'Öffnen…'."); return
        for f in filedialog.askopenfilenames(parent=self.root, filetypes=[("Bilder", "*.png *.jpg *.jpeg"), ("Alle", "*.*")]):
            shutil.copy(f, self.shot_dir())
        self.refresh_shots()

    # ---- running -----------------------------------------------------------
    def show_stages(self, mode=None):
        self.st.delete(*self.st.get_children())
        if not self.gdir or not (self.gdir / "game.json").exists() or mode == "preview": return
        try:
            args = [str(self.gdir), "--list"]
            if mode == "finish": args += ["--finish", "x.edl"] + ([] if self.video.get() else ["--no-video"])
            r = subprocess.run([PY, str(BB / "run.py"), *args], capture_output=True, text=True, encoding="utf-8",
                               errors="replace", cwd=BB, env=dict(os.environ, PYTHONIOENCODING="utf-8"), **NOWIN)
            for line in r.stdout.splitlines():
                name, _, label = line.partition(" ")
                self.st.insert("", "end", iid=name.strip(), text=label.strip(), values=("", ""))
        except Exception:
            pass

    def start(self, args, mode):
        if self.proc: return
        if not self.save(quiet=True): return
        self.nb.select(self.run_tab)
        self.show_stages(mode)
        self.log.delete("1.0", "end")
        if self.force.get(): args = args + ["--force"]
        cmd = [PY, "-u", str(BB / "run.py"), str(self.gdir), *args]
        kw = {}
        if sys.platform.startswith("win"):
            kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        else:
            kw["start_new_session"] = True
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        self.proc = subprocess.Popen(cmd, cwd=BB, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", env=env, **kw)
        self.cur = None; self.t0 = time.time(); self.t_stage = time.time()
        threading.Thread(target=self.reader, args=(self.proc,), daemon=True).start()
        for b in (self.b_check, self.b_marks, self.b_finish, self.b_prev): b.configure(state="disabled")
        self.b_stop.configure(state="normal")
        self.status.set("Läuft …")

    def reader(self, proc):
        for line in proc.stdout:
            self.q.put(line.rstrip("\n"))
        self.q.put(("EXIT", proc.wait()))

    def poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                if isinstance(item, tuple):
                    self.finished(item[1]); continue
                self.on_line(item)
        except queue.Empty:
            pass
        if self.proc and self.cur and self.st.exists(self.cur):
            self.st.set(self.cur, "t", f"{(time.time() - self.t_stage) / 60:.1f} min")
        self.root.after(200, self.poll)

    def on_line(self, line):
        self.log.insert("end", line + "\n"); self.log.see("end")
        m = re.match(r"^== \[(\d+)/(\d+)\] (\S+): (.*)$", line)
        if m:
            if self.cur and self.st.exists(self.cur) and self.st.set(self.cur, "s") == "läuft …":
                self.st.set(self.cur, "s", "✓ fertig")
            name, rest = m.group(3), m.group(4)
            if not self.st.exists(name): self.st.insert("", "end", iid=name, text=rest, values=("", ""))
            if rest.endswith("übersprungen"):
                self.st.set(name, "s", "✓ schon erledigt")
            else:
                self.st.set(name, "s", "läuft …"); self.cur = name; self.t_stage = time.time()
                self.st.see(name)
            self.status.set(f"Schritt {m.group(1)}/{m.group(2)}: {rest}")
        elif line.startswith("== FEHLER"):
            if self.cur: self.st.set(self.cur, "s", "✗ Fehler")
            self.status.set(line[3:])
        elif line.startswith("== "):
            if self.cur and self.st.set(self.cur, "s") == "läuft …": self.st.set(self.cur, "s", "✓ fertig")
            self.status.set(line[3:])
        elif line.startswith("FEHLER:"):
            self.status.set(line)

    def finished(self, rc):
        self.proc = None
        cb, self.after_run = getattr(self, "after_run", None), None
        if cb:
            for b in (self.b_check, self.b_marks, self.b_finish, self.b_prev): b.configure(state="normal")
            self.b_stop.configure(state="disabled")
            cb(rc); return
        for b in (self.b_check, self.b_marks, self.b_finish, self.b_prev): b.configure(state="normal")
        self.b_stop.configure(state="disabled")
        if rc == 0 and "BEREIT ZUR KONTROLLE" in self.status.get():
            messagebox.showinfo("Bereit zur Kontrolle", self.status.get().split(". ", 1)[-1])
        elif rc not in (0, None) and not self.status.get().startswith(("FEHLER", "Abgebrochen")):
            self.status.set(f"Beendet mit Fehler (Code {rc}) – siehe Log")

    def stop(self):
        if not self.proc: return
        if not messagebox.askyesno("Abbrechen", "Laufenden Schritt abbrechen? Bereits fertige Schritte bleiben erhalten."):
            return
        pid = self.proc.pid
        if sys.platform.startswith("win"):
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, **NOWIN)
        else:
            import signal
            try: os.killpg(pid, signal.SIGTERM)
            except ProcessLookupError: pass
        if self.cur: self.st.set(self.cur, "s", "abgebrochen")
        self.status.set("Abgebrochen.")

    def run_check(self):
        self.start([], "check")

    def run_finish(self):
        if not self.gdir: return
        f = filedialog.askopenfilename(parent=self.root, title="Marker-EDL aus Resolve (grün/rot = Achtel, gelb/blau = Körbe Heim/Gast)",
                                       initialdir=str(self.cur_output()), filetypes=[("EDL", "*.edl"), ("Alle", "*.*")])
        if f: self.start(["--finish", f] + ([] if self.video.get() else ["--no-video"]), "finish")

    def run_marks(self):
        """marker player: the 2D videos with hotkeys, the game report alongside; 'Übernehmen' starts ②"""
        if not self.gdir: return
        import markplayer
        try:
            markplayer.MarkPlayer(self.root, self.gdir, on_finish=lambda edl: self.start(
                ["--finish", edl] + ([] if self.video.get() else ["--no-video"]), "finish"))
        except Exception as e:
            messagebox.showerror("Marker setzen", str(e), parent=self.root)

    def run_preview(self):
        if not self.parts: return
        d = tk.Toplevel(self.root); d.title("Probeclip"); d.transient(self.root)
        part, t, dur = tk.StringVar(value="1"), tk.StringVar(value="600"), tk.StringVar(value="60")
        fr = ttk.Frame(d, padding=12); fr.pack()
        ttk.Label(fr, text="Video-Teil").grid(row=0, column=0, sticky="w")
        ttk.Combobox(fr, textvariable=part, values=[str(i + 1) for i in range(len(self.parts))], width=4,
                     state="readonly").grid(row=0, column=1, sticky="w")
        ttk.Label(fr, text="ab Sekunde (Quellvideo)").grid(row=1, column=0, sticky="w")
        ttk.Entry(fr, textvariable=t, width=8).grid(row=1, column=1, sticky="w")
        ttk.Label(fr, text="Länge (s)").grid(row=2, column=0, sticky="w")
        ttk.Entry(fr, textvariable=dur, width=8).grid(row=2, column=1, sticky="w")
        ttk.Label(fr, foreground="#666", wraplength=320, justify="left", text=(
            "Rendert einen kurzen Ausschnitt mit den aktuellen Kamera-Einstellungen (work/preview_<Teil>.mp4), "
            "um den Zoom zu prüfen. Beim ersten Mal läuft vorher die Personenerkennung für das ganze Video.")
        ).grid(row=3, column=0, columnspan=2, pady=8)

        def go():
            d.destroy(); self.start(["--preview", part.get(), t.get(), dur.get()], "preview")
        ttk.Button(fr, text="Rendern", command=go).grid(row=4, column=0, columnspan=2)

    def quit(self):
        if self.proc and not messagebox.askyesno("Beenden", "Es läuft noch ein Vorgang. Trotzdem beenden (wird abgebrochen)?"):
            return
        if self.proc:
            pid = self.proc.pid
            if sys.platform.startswith("win"):
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, **NOWIN)
            else:
                import signal
                try: os.killpg(pid, signal.SIGTERM)
                except ProcessLookupError: pass
        self.root.destroy()


def main():
    import tkinter.simpledialog  # noqa: F401  (tk.simpledialog)
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", root.winfo_fpixels("1i") / 72)
    except Exception:
        pass
    App(root, sys.argv[1] if len(sys.argv) > 1 else None)
    root.mainloop()


if __name__ == "__main__":
    main()
