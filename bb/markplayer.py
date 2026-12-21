"""Set the markers in the tool instead of DaVinci Resolve: plays the 2D videos one after another
(with VLC: picture and sound; without VLC: picture only) and sets markers by key.

  B or 1  period start (green)        E or 2  period end (red)
  H or 3  basket home team (yellow)   G or 4  basket away team (blue)
  Space play/pause, Left/Right -/+5 s (with Shift 1 s), Up/Down +/-30 s, + / - speed, 0 normal speed,
  Ctrl+Z or Backspace removes the last marker, Del the selected one, [ ] moves it by 0.5 s.

Next to the video: the scoring entries of the game report, per period, with the marker each one got
(k-th basket marker of a team in a period = k-th entry of that team in that period) - so a missing
or extra marker shows at once. Markers are saved continuously in work/marks_tool.json; "Übernehmen"
writes output/<title> Marker (Tool).edl (same format as the Resolve export) and starts step ②.
Usage: python markplayer.py GAME   (or from the GUI)."""
import sys, json, re, time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from pathlib import Path
import game, cut, edlmarks

try:
    import vlc
    vlc.Instance                                   # fails without the VLC program (libvlc) installed
    HAVE_VLC = True
except Exception:
    HAVE_VLC = False

KEYS = {"b": "start", "1": "start", "e": "end", "2": "end", "h": "home", "3": "home", "g": "away", "4": "away"}
TK_COL = {"start": "#2e9e44", "end": "#d23a3a", "home": "#e8c21c", "away": "#2f6fd6"}
SPEEDS = [0.5, 1, 1.5, 2, 3, 4, 8]
VLC_ARGS = []                                      # extra libvlc options (tests)


def mmss(s):
    s = max(0.0, s)
    return f"{int(s // 60)}:{s % 60:04.1f}"


# ---- playback backends --------------------------------------------------------------------------
class VlcBackend:
    sound = True

    def __init__(self, widget):
        self.inst = vlc.Instance(["--quiet", "--no-video-title-show", *VLC_ARGS])
        self.p = self.inst.media_player_new()
        wid = widget.winfo_id()
        if sys.platform.startswith("win"): self.p.set_hwnd(wid)
        elif sys.platform == "darwin": self.p.set_nsobject(wid)
        else: self.p.set_xwindow(wid)
        self.p.video_set_key_input(False); self.p.video_set_mouse_input(False)
        self.rate, self.pending, self.vt, self.wall = 1.0, None, 0.0, time.time()

    def load(self, path, t, playing):
        self.p.set_media(self.inst.media_new(str(path)))
        self.p.play(); self.p.set_rate(self.rate)
        self.pending = (t, playing); self.vt, self.wall = t, time.time()

    def poll(self):
        """apply a seek that had to wait until the new file plays"""
        if self.pending and self.p.get_state() in (vlc.State.Playing, vlc.State.Paused):
            t, playing = self.pending; self.pending = None
            self.p.set_time(int(t * 1000))
            if not playing: self.p.set_pause(1)
            self.p.set_rate(self.rate)
            self.vt, self.wall = t, time.time()

    def time(self):
        if self.pending: return self.pending[0]
        t = self.p.get_time() / 1000
        if t < 0: return self.vt
        if t != self.vt:
            self.vt, self.wall = t, time.time()
        elif self.playing():                          # VLC updates the time only every few frames
            return t + min(0.5, (time.time() - self.wall) * self.rate)
        return t

    def playing(self):
        return self.pending[1] if self.pending else bool(self.p.is_playing())

    def set_playing(self, on):
        if self.pending: self.pending = (self.pending[0], on)
        else: self.p.set_pause(0 if on else 1)
        self.wall = time.time()

    def seek(self, t):
        if self.pending: self.pending = (t, self.pending[1]); return
        self.p.set_time(int(t * 1000)); self.vt, self.wall = t, time.time()

    def set_rate(self, r):
        self.rate = r; self.p.set_rate(r)

    def ended(self):
        return self.p.get_state() == vlc.State.Ended

    def close(self):
        self.p.stop(); self.p.release(); self.inst.release()


class CvBackend:
    """picture only (OpenCV), for computers without VLC"""
    sound = False

    def __init__(self, widget):
        import cv2
        from PIL import Image, ImageTk
        self.cv2, self.Image, self.ImageTk = cv2, Image, ImageTk
        self.w = widget; self.lab = tk.Label(widget, bg="black"); self.lab.place(relwidth=1, relheight=1)
        self.cap, self.rate, self.on, self.t0, self.wall, self.pos, self.done = None, 1.0, False, 0.0, 0.0, -1, False

    def load(self, path, t, playing):
        if self.cap: self.cap.release()
        self.cap = self.cv2.VideoCapture(str(path)); self.fps = self.cap.get(self.cv2.CAP_PROP_FPS) or game.FR
        self.n = int(self.cap.get(self.cv2.CAP_PROP_FRAME_COUNT)); self.on = playing; self.seek(t)

    def poll(self):
        if not self.cap: return
        want = min(self.n - 1, int(self.time() * self.fps))
        self.done = self.on and want >= self.n - 1
        if want == self.pos: return
        if want < self.pos or want > self.pos + 30:
            self.cap.set(self.cv2.CAP_PROP_POS_FRAMES, want); self.pos = want - 1
        while self.pos < want - 1:
            self.cap.grab(); self.pos += 1
        ok, f = self.cap.read(); self.pos += 1
        if not ok: return
        w, h = max(2, self.w.winfo_width()), max(2, self.w.winfo_height())
        s = min(w / f.shape[1], h / f.shape[0])
        f = self.cv2.resize(f, (int(f.shape[1] * s), int(f.shape[0] * s)))
        self.img = self.ImageTk.PhotoImage(self.Image.fromarray(f[:, :, ::-1]))
        self.lab.configure(image=self.img)

    def time(self):
        return self.t0 + ((time.time() - self.wall) * self.rate if self.on else 0)

    def playing(self): return self.on

    def set_playing(self, on):
        self.t0, self.wall, self.on = self.time(), time.time(), on

    def seek(self, t):
        self.t0, self.wall, self.pos = max(0.0, t), time.time(), -9

    def set_rate(self, r):
        self.t0, self.wall, self.rate = self.time(), time.time(), r

    def ended(self): return self.done

    def close(self):
        if self.cap: self.cap.release()


# ---- the window ---------------------------------------------------------------------------------
class MarkPlayer:
    def __init__(self, master, gdir, on_finish=None):
        self.G = G = game.load(str(gdir))
        self.on_finish = on_finish
        self.N, self.S, self.TOT = cut.starts(G)
        self.files = {p: G.o(f"Spiel_Teil{p}_2D.mp4") for p in G.parts}
        miss = [f.name for f in self.files.values() if not f.exists()]
        if miss: raise FileNotFoundError("fehlt: " + ", ".join(miss) + " - erst ① laufen lassen")
        self.C = edlmarks.colours(G)
        self.store = G.w("marks_tool.json")
        self.marks = json.load(open(self.store, encoding="utf-8"))["marks"] if self.store.exists() else []
        self.report = self.read_report()

        self.win = w = tk.Toplevel(master) if master else tk.Tk()
        w.title(f"Marker setzen – {G.title}"); w.geometry("1600x900")
        w.protocol("WM_DELETE_WINDOW", self.close)
        pw = ttk.PanedWindow(w, orient="horizontal"); pw.pack(fill="both", expand=True)
        left = ttk.Frame(pw); right = ttk.Frame(pw, padding=(6, 4)); pw.add(left, weight=3); pw.add(right, weight=2)

        self.video = tk.Frame(left, bg="black", takefocus=1); self.video.pack(fill="both", expand=True)
        self.tl = tk.Canvas(left, height=46, bg="#1b1b1b", highlightthickness=0); self.tl.pack(fill="x")
        self.tl.bind("<Button-1>", lambda e: self.seek_g(e.x / max(1, self.tl.winfo_width()) * self.TOT / game.FR))
        self.tl.bind("<B1-Motion>", lambda e: self.seek_g(e.x / max(1, self.tl.winfo_width()) * self.TOT / game.FR))
        self.tl.bind("<Configure>", lambda e: self.draw_timeline())
        bar = ttk.Frame(left, padding=(6, 4)); bar.pack(fill="x")
        self.v_time = tk.StringVar(); self.v_score = tk.StringVar(); self.v_info = tk.StringVar()
        ttk.Label(bar, textvariable=self.v_time, font=("Consolas", 13)).pack(side="left")
        ttk.Label(bar, textvariable=self.v_score, font=("Segoe UI", 13, "bold")).pack(side="left", padx=20)
        ttk.Label(bar, textvariable=self.v_info, foreground="#a33").pack(side="left")
        hs, as_ = G.home.short, G.away.short
        ttk.Label(left, foreground="#555", padding=(6, 0, 6, 6), wraplength=880, text=(
            f"B/1 = Beginn (grün)   E/2 = Ende (rot)   H/3 = Korb {hs} (gelb)   G/4 = Korb {as_} (blau)   ·   "
            "Leertaste = Pause   ←/→ 5 s (Shift 1 s)   ↑/↓ 30 s   +/− Tempo, 0 normal   ·   "
            "Strg+Z/⌫ letzten Marker weg, Entf = markierten, [ ] verschiebt ihn um 0,5 s")).pack(anchor="w")

        self.v_next = tk.StringVar()
        ttk.Label(right, text="Spielbericht", font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(right, textvariable=self.v_next, foreground="#225", wraplength=560, justify="left").pack(anchor="w", pady=(0, 4))
        rf = ttk.Frame(right); rf.pack(fill="both", expand=True)
        self.rep = ttk.Treeview(rf, columns=("uhr", "team", "spieler", "pkt", "stand", "marker"), show="tree headings")
        for c, t, wd in (("#0", "", 95), ("uhr", "Uhr", 50), ("team", "Team", 50), ("spieler", "Spieler", 170),
                         ("pkt", "P", 26), ("stand", "Stand", 55), ("marker", "Marker", 100)):
            self.rep.heading(c, text=t); self.rep.column(c, width=wd, stretch=c in ("spieler", "#0"))
        for tag, bg in (("bad", "#f6d0d0"), ("ok", "#d8efd8"), ("none", "#eeeeee"), ("cur", "#fff1a8")):
            self.rep.tag_configure(tag, background=bg)
        sb = ttk.Scrollbar(rf, command=self.rep.yview); self.rep.configure(yscrollcommand=sb.set)
        self.rep.pack(side="left", fill="both", expand=True); sb.pack(side="left", fill="y")
        self.rep.bind("<<TreeviewSelect>>", self.rep_clicked)
        self.rep.bind("<Double-1>", lambda e: self.edit_scorer(self.rep_map.get(self.rep.identify_row(e.y), (None,))[0]))

        ttk.Label(right, text="Marker", font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(8, 0))
        mf = ttk.Frame(right); mf.pack(fill="both", expand=True)
        self.ml = ttk.Treeview(mf, columns=("zeit", "art"), show="headings", height=10)
        self.ml.heading("zeit", text="Zeit"); self.ml.heading("art", text="Marker")
        self.ml.column("zeit", width=120, stretch=False); self.ml.column("art", width=380)
        for k, c in TK_COL.items(): self.ml.tag_configure(k, foreground=c if k != "home" else "#9a7d00")
        self.ml.tag_configure("extra", background="#f6d0d0")
        sb = ttk.Scrollbar(mf, command=self.ml.yview); self.ml.configure(yscrollcommand=sb.set)
        self.ml.pack(side="left", fill="both", expand=True); sb.pack(side="left", fill="y")
        self.ml.bind("<<TreeviewSelect>>", self.ml_clicked)
        self.ml.bind("<Double-1>", lambda e: self.edit_scorer(
            self.assign.get(id(self.ml_map.get(self.ml.identify_row(e.y))), None)))
        bf = ttk.Frame(right); bf.pack(fill="x", pady=6)
        ttk.Button(bf, text="Marker aus EDL laden…", command=self.load_edl).pack(side="left")
        ttk.Button(bf, text=f"{G.pname}-Nr. ändern", command=self.renumber).pack(side="left", padx=6)
        ttk.Button(bf, text="Übernehmen → ②" if on_finish else "EDL schreiben", command=self.finish).pack(side="right")

        for seq, fn in (("<space>", lambda e: self.toggle()), ("<Left>", lambda e: self.skip(-5)),
                        ("<Right>", lambda e: self.skip(5)), ("<Shift-Left>", lambda e: self.skip(-1)),
                        ("<Shift-Right>", lambda e: self.skip(1)), ("<Up>", lambda e: self.skip(30)),
                        ("<Down>", lambda e: self.skip(-30)), ("<plus>", lambda e: self.speed(1)),
                        ("<KP_Add>", lambda e: self.speed(1)), ("<minus>", lambda e: self.speed(-1)),
                        ("<KP_Subtract>", lambda e: self.speed(-1)), ("<Key-0>", lambda e: self.speed(0)),
                        ("<Control-z>", lambda e: self.undo()), ("<BackSpace>", lambda e: self.undo()),
                        ("<Delete>", lambda e: self.delete_sel()), ("<bracketleft>", lambda e: self.nudge(-0.5)),
                        ("<bracketright>", lambda e: self.nudge(0.5))):
            w.bind(seq, lambda e, fn=fn: (fn(e), "break")[1])
        for k in KEYS:
            w.bind(f"<Key-{k}>", lambda e, k=k: self.add(KEYS[k]))
            if k.isalpha(): w.bind(f"<Key-{k.upper()}>", lambda e, k=k: self.add(KEYS[k]))
        for tv in (self.rep, self.ml):                 # the lists must not eat the hotkeys
            for seq in ("<Left>", "<Right>", "<Up>", "<Down>", "<space>", "<Delete>", "<BackSpace>"):
                tv.bind(seq, lambda e: w.event_generate(e.keysym and f"<{e.keysym}>") or "break")

        w.update_idletasks(); self.video.update()
        try: pw.sashpos(0, max(600, w.winfo_width() - 640))
        except tk.TclError: pass
        self.be = VlcBackend(self.video) if HAVE_VLC else CvBackend(self.video)
        if not HAVE_VLC:
            self.v_info.set("ohne Ton: VLC (64 Bit) nicht gefunden")
        self.cur = min(G.parts); self.cur_rep = None; self.quiet = False
        g0 = max((m["g"] for m in self.marks), default=0) / game.FR
        self.load_part(self.part_of(g0)[0], self.part_of(g0)[1], False)
        self.refresh(); self.video.focus_set()
        self.tick()

    # ---- data ------------------------------------------------------------------------------------
    def read_report(self):
        """scoring entries of the report: an entry that changes neither score is a duplicate"""
        G, out, ph, pa = self.G, [], 0, 0
        if not G.pbp.exists(): return out
        for i, r in enumerate(G.read_pbp()):
            try: h, a = int(r["score_home"] or ph), int(r["score_away"] or pa)
            except (ValueError, KeyError): h, a = ph, pa
            if r.get("event") in game.POINTS and (h, a) != (ph, pa):
                lab = (r.get("team") or "").strip().casefold()
                team = ("home" if lab == G.home.short.casefold() else "away" if lab == G.away.short.casefold()
                        else "home" if h > ph else "away")
                out.append(dict(k=int(r["period"]), clock=r.get("clock_remaining", ""), team=team,
                                player=(r.get("player") or "").strip(), pts=game.POINTS[r["event"]], score=(h, a),
                                row=i))
            ph, pa = h, a
        return out

    def save(self):
        self.marks.sort(key=lambda m: m["g"])
        json.dump({"marks": self.marks}, open(self.store, "w", encoding="utf-8"), indent=0)

    def match(self):
        """period of every marker (last green before it) and the report entry each basket marker stands for"""
        per, k, cnt = {}, None, {}
        assign, used = {}, set()
        for i, m in enumerate(sorted(self.marks, key=lambda m: m["g"])):
            if m["kind"] == "start": k = m["k"]
            per[id(m)] = k
            if m["kind"] in ("home", "away") and k is not None:
                j = cnt.get((k, m["kind"]), 0); cnt[(k, m["kind"])] = j + 1
                ents = [e for e in self.report if e["k"] == k and e["team"] == m["kind"]]
                if j < len(ents):
                    assign[id(m)] = ents[j]; used.add(id(ents[j]))
        return per, assign, used, cnt

    # ---- playback ----------------------------------------------------------------------------------
    def part_of(self, gs):
        f = max(0, min(self.TOT - 1, round(gs * game.FR)))
        p = max(p for p in self.G.parts if f >= self.S[p])
        return p, (f - self.S[p]) / game.FR

    def now(self):
        return self.S[self.cur] / game.FR + self.be.time()

    def load_part(self, p, t, playing):
        self.cur = p; self.be.load(self.files[p], t, playing)

    def seek_g(self, gs):
        p, t = self.part_of(gs)
        if p != self.cur: self.load_part(p, t, self.be.playing())
        else: self.be.seek(t)
        self.video.focus_set()

    def skip(self, d): self.seek_g(self.now() + d)

    def toggle(self): self.be.set_playing(not self.be.playing())

    def speed(self, d):
        r = self.be.rate
        i = SPEEDS.index(r) if r in SPEEDS else 1
        self.be.set_rate(1.0 if d == 0 else SPEEDS[max(0, min(len(SPEEDS) - 1, i + d))])

    def tick(self):
        try:
            self.be.poll()
            if self.be.ended():
                if self.cur < max(self.G.parts): self.load_part(self.cur + 1, 0.0, True)
                else: self.be.set_playing(False)
            self.update_now()
        except tk.TclError:
            return
        self.win.after(40, self.tick)

    # ---- markers -----------------------------------------------------------------------------------
    def add(self, kind):
        g = round(self.now() * game.FR)
        m = dict(g=g, kind=kind)
        if kind == "start":
            before = [x["k"] for x in self.marks if x["kind"] == "start" and x["g"] < g]
            m["k"] = (max(before) + 1) if before else 1
        self.marks.append(m); self.last = m
        self.save(); self.refresh(select=m)

    def undo(self):
        m = getattr(self, "last", None)
        if m in self.marks: self.marks.remove(m)
        elif self.marks: self.marks.remove(max(self.marks, key=lambda x: x["g"]))
        self.last = None; self.save(); self.refresh()

    def selected(self):
        s = self.ml.selection()
        return self.ml_map.get(s[0]) if s else None

    def delete_sel(self):
        m = self.selected()
        if m: self.marks.remove(m); self.save(); self.refresh()

    def nudge(self, d):
        m = self.selected()
        if m:
            m["g"] = max(0, m["g"] + round(d * game.FR)); self.save(); self.refresh(select=m)

    def renumber(self):
        m = self.selected()
        if not m or m["kind"] != "start":
            messagebox.showinfo(f"{self.G.pname}-Nr.", "Erst einen grünen Beginn-Marker in der Liste auswählen.", parent=self.win); return
        k = simpledialog.askinteger(f"{self.G.pname}-Nr.", f"Welches {self.G.pname} beginnt hier?", parent=self.win,
                                    initialvalue=m["k"], minvalue=1, maxvalue=self.G.nper)
        if k:
            m["k"] = k
            for x in sorted(self.marks, key=lambda x: x["g"]):   # following starts count on from there
                if x["kind"] == "start" and x["g"] > m["g"]:
                    k += 1; x["k"] = k
            self.save(); self.refresh(select=m)
        self.video.focus_set()

    def load_edl(self):
        f = filedialog.askopenfilename(parent=self.win, title="Marker-EDL (Resolve-Export)", initialdir=str(self.G.output),
                                       filetypes=[("EDL", "*.edl"), ("Alle", "*.*")])
        if not f: return
        if self.marks and not messagebox.askyesno("EDL laden", "Die bisherigen Marker hier ersetzen?", parent=self.win): return
        kind = {v: k for k, v in self.C.items()}
        new, k = [], 0
        for part, ts, name, col in edlmarks.read(self.G, f):
            if col not in kind: continue
            m = dict(g=cut.gframe(self.G, self.S, part, ts), kind=kind[col])
            if m["kind"] == "start":
                n = re.match(r"\s*(\d+)", name)
                k = int(n.group(1)) if n else k + 1; m["k"] = k
            new.append(m)
        self.marks = new; self.save(); self.refresh(); self.video.focus_set()

    def finish(self):
        G = self.G
        def tc(f):
            s, ff = divmod(int(f), 30); m, s = divmod(s, 60); h, m = divmod(m, 60)
            return f"{h:02d}:{m:02d}:{s:02d}:{ff:02d}"
        name = {"end": "Ende", "home": f"Korb {G.home.short}", "away": f"Korb {G.away.short}"}
        L = [f"TITLE: {G.title} 1 Marker setzen", "FCM: NON-DROP FRAME", ""]
        for i, m in enumerate(sorted(self.marks, key=lambda m: m["g"]), 1):
            f = m["g"]
            L += [f"{i:03d}  001      V     C        {tc(f)} {tc(f + 1)} {tc(f)} {tc(f + 1)}  ",
                  f" |C:ResolveColor{self.C[m['kind']]} |M:"
                  + (f"{m['k']}. {G.pname} Beginn" if m["kind"] == "start" else name[m["kind"]]) + " |D:1", ""]
        out = G.o(f"{G.title} Marker (Tool).edl")
        open(out, "w", encoding="utf-8", newline="").write("\r\n".join(L))
        if self.on_finish:
            self.be.set_playing(False); self.on_finish(str(out)); self.close()
        else:
            messagebox.showinfo("EDL", f"geschrieben: {out}", parent=self.win)

    def close(self):
        try: self.be.close()
        except Exception: pass
        self.win.destroy()

    # ---- display -----------------------------------------------------------------------------------
    def label(self, m, per, assign):
        G = self.G
        if m["kind"] == "start": return f"▶ {m['k']}. {G.pname} Beginn"
        if m["kind"] == "end": return f"■ Ende {per.get(id(m)) or '?'}. {G.pname}"
        team = G.home.short if m["kind"] == "home" else G.away.short
        e = assign.get(id(m))
        if per.get(id(m)) is None: return f"Korb {team} – vor dem ersten Beginn-Marker"
        if not e: return f"Korb {team} – mehr Marker als Einträge im Spielbericht"
        return f"Korb {team}  {e['player']}  {e['pts']}P  → {e['score'][0]}:{e['score'][1]}"

    def refresh(self, select=None):
        self.quiet = True                                 # selections made here must not seek
        self.win.after(100, lambda: setattr(self, "quiet", False))
        per, assign, used, cnt = self.match()
        self.per, self.assign = per, assign
        self.ml.delete(*self.ml.get_children()); self.ml_map = {}
        for i, m in enumerate(self.marks):
            p, t = self.part_of(m["g"] / game.FR)
            extra = m["kind"] in ("home", "away") and id(m) not in assign
            iid = str(i); self.ml_map[iid] = m
            self.ml.insert("", "end", iid=iid, values=(f"Teil {p}  {mmss(t)}", self.label(m, per, assign)),
                           tags=(m["kind"],) + (("extra",) if extra else ()))
            if m is select: self.ml.selection_set(iid); self.ml.see(iid)
        mk = {id(e): m for m in self.marks if id(m) in assign for e in [assign[id(m)]]}
        self.rep.delete(*self.rep.get_children()); self.rep_map = {}
        G = self.G
        starts = {m["k"] for m in self.marks if m["kind"] == "start"}
        for k in sorted({e["k"] for e in self.report} | starts):
            ents = [e for e in self.report if e["k"] == k]
            nh, na = (sum(e["team"] == t for e in ents) for t in ("home", "away"))
            mh, ma = cnt.get((k, "home"), 0), cnt.get((k, "away"), 0)
            ok = (mh, ma) == (nh, na)
            tag = "none" if k not in starts else "ok" if ok else "bad"
            txt = (f"{G.home.short} {mh}/{nh}  {G.away.short} {ma}/{na}" if k in starts else "kein Beginn-Marker")
            pid = f"p{k}"
            self.rep.insert("", "end", iid=pid, text=f"{k}. {G.pname}", values=("", "", txt, "", "", ""),
                            tags=(tag,), open=True)
            for j, e in enumerate(ents):
                m = mk.get(id(e)); iid = f"e{k}_{j}"; self.rep_map[iid] = (e, m)
                t = f"Teil {self.part_of(m['g'] / game.FR)[0]} {mmss(self.part_of(m['g'] / game.FR)[1])}" if m else "–"
                self.rep.insert(pid, "end", iid=iid, text="", values=(
                    e["clock"], G.home.short if e["team"] == "home" else G.away.short, e["player"], e["pts"],
                    f"{e['score'][0]}:{e['score'][1]}", t), tags=("ok" if m else "none",))
        self.cur_rep = None
        self.draw_timeline(); self.update_now(force=True)

    def draw_timeline(self):
        c = self.tl; c.delete("all")
        W = max(1, c.winfo_width()); X = lambda g: g / self.TOT * W
        for p in self.G.parts:
            c.create_line(X(self.S[p]), 0, X(self.S[p]), 46, fill="#555")
            c.create_text(X(self.S[p]) + 4, 4, text=f"Teil {p}", anchor="nw", fill="#888", font=("Segoe UI", 8))
        ms = sorted(self.marks, key=lambda m: m["g"])
        for i, m in enumerate(ms):                       # period spans
            if m["kind"] == "start":
                e = next((x for x in ms[i + 1:] if x["kind"] in ("end", "start")), None)
                if e and e["kind"] == "end":
                    c.create_rectangle(X(m["g"]), 16, X(e["g"]), 30, fill="#2d4a33", outline="")
        for m in ms:
            y0, y1 = (14, 46) if m["kind"] in ("start", "end") else (30, 46)
            c.create_line(X(m["g"]), y0, X(m["g"]), y1, fill=TK_COL[m["kind"]], width=2)
        self.cursor = c.create_line(0, 0, 0, 46, fill="white", width=2)

    def update_now(self, force=False):
        g = self.now(); f = g * game.FR
        p, t = self.cur, self.be.time()
        r = self.be.rate
        self.v_time.set(f"Teil {p}  {mmss(t)}   ·   gesamt {mmss(g)}" + ("" if r == 1 else f"   ·   {r:g}x")
                        + ("" if self.be.playing() else "   ·   Pause"))
        W = max(1, self.tl.winfo_width())
        self.tl.coords(self.cursor, f / self.TOT * W, 0, f / self.TOT * W, 46)
        # score so far and the report entries around the current time
        done = [m for m in self.marks if m["g"] <= f and id(m) in self.assign]
        last = max(done, key=lambda m: m["g"]) if done else None
        sc = self.assign[id(last)]["score"] if last else (0, 0)
        G = self.G
        self.v_score.set(f"{G.home.short} {sc[0]} : {sc[1]} {G.away.short}")
        k = None
        for m in sorted(self.marks, key=lambda m: m["g"]):
            if m["g"] > f: break
            if m["kind"] == "start": k = m["k"]
        if k is not None:
            used = {id(self.assign[id(m)]) for m in self.marks if id(m) in self.assign}
            nxt = []
            for team, short in (("home", G.home.short), ("away", G.away.short)):
                e = next((e for e in self.report if e["k"] == k and e["team"] == team and id(e) not in used), None)
                nxt.append(f"{short}: {e['player']} {e['pts']}P → {e['score'][0]}:{e['score'][1]} (Uhr {e['clock']})"
                           if e else f"{short}: keine weiteren Einträge im {k}. {G.pname}")
            self.v_next.set(f"Nächster Korb laut Bericht im {k}. {G.pname}:\n  " + "\n  ".join(nxt))
        else:
            self.v_next.set(f"Noch kein Beginn-Marker vor dieser Stelle – zum Anwurf B drücken.")
        cur = next((iid for iid, (e, m) in self.rep_map.items() if m is last), None) if last else None
        if cur != self.cur_rep or force:
            if self.cur_rep and self.rep.exists(self.cur_rep):
                self.rep.item(self.cur_rep, tags=("ok",))
            if cur:
                self.rep.item(cur, tags=("cur",)); self.rep.see(cur)
            self.cur_rep = cur

    def rep_clicked(self, e):
        if self.quiet: return
        s = self.rep.selection()
        if s and s[0] in self.rep_map and self.rep_map[s[0]][1]:
            self.seek_g(self.rep_map[s[0]][1]["g"] / game.FR - 3)
        self.video.focus_set()

    def ml_clicked(self, e):
        if self.quiet: return
        m = self.selected()
        if m: self.seek_g(m["g"] / game.FR - 3)
        self.video.focus_set()

    # ---- correcting the scorer ---------------------------------------------------------------------
    def edit_scorer(self, e):
        """double click on a basket: enter the right player - written into pbp.csv, so the overlay,
        the stats cards and step ② all use it (a pbp.csv changed by hand is never read again from the
        screenshots)"""
        if e is None:
            messagebox.showinfo("Schütze ändern", "Doppelklick auf einen Korb-Marker, der einem Eintrag im "
                                "Spielbericht zugeordnet ist (oder direkt auf den Eintrag).", parent=self.win)
            self.video.focus_set(); return
        was = self.be.playing(); self.be.set_playing(False)
        G = self.G
        short = G.home.short if e["team"] == "home" else G.away.short
        names = sorted({x["player"] for x in self.report if x["team"] == e["team"] and x["player"]},
                       key=lambda n: int(re.match(r"#?(\d+)", n).group(1)) if re.match(r"#?(\d+)", n) else 999)
        d = tk.Toplevel(self.win); d.title("Schütze ändern"); d.transient(self.win); d.resizable(False, False)
        ttk.Label(d, padding=(12, 10, 12, 4), text=(
            f"{e['k']}. {G.pname}, Uhr {e['clock']}, {short}, {e['pts']} Punkt{'e' if e['pts'] > 1 else ''} "
            f"→ {e['score'][0]}:{e['score'][1]}\nim Spielbericht: {e['player'] or '(kein Name)'}")).pack(anchor="w")
        v = tk.StringVar(value=e["player"])
        cb = ttk.Combobox(d, textvariable=v, values=names, width=36); cb.pack(padx=12, pady=4)
        ttk.Label(d, foreground="#666", padding=(12, 0), text='Auswählen oder schreiben, z. B. "#7 Max Muster" oder "#7"').pack(anchor="w")
        res = {}
        def ok(*_):
            res["v"] = v.get().strip(); d.destroy()
        bf = ttk.Frame(d, padding=10); bf.pack(fill="x")
        ttk.Button(bf, text="Abbrechen", command=d.destroy).pack(side="right")
        ttk.Button(bf, text="Übernehmen", command=ok).pack(side="right", padx=6)
        d.bind("<Return>", ok); d.bind("<Escape>", lambda *_: d.destroy())
        cb.focus_set(); cb.select_range(0, "end"); d.grab_set(); self.win.wait_window(d)
        new = res.get("v")
        if new is not None and new != e["player"]:
            if not re.match(r"#?\d+", new):
                messagebox.showerror("Schütze ändern", "Bitte mit der Trikotnummer beginnen, z. B. \"#7 Max Muster\".",
                                     parent=self.win)
            else:
                self.write_player(e, new if new.startswith("#") else "#" + new)
        self.be.set_playing(was); self.video.focus_set()

    def write_player(self, e, player):
        import csv
        f = self.G.pbp
        raw = open(f, "rb").read()
        bom = raw.startswith(b"\xef\xbb\xbf")
        rows = list(csv.DictReader(open(f, encoding="utf-8-sig")))
        cols = list(rows[0].keys()) if rows else []
        r = rows[e["row"]]
        if r.get("player", "").strip() != e["player"] or r.get("event") not in game.POINTS:
            messagebox.showerror("Schütze ändern", "pbp.csv hat sich geändert - Player neu öffnen.", parent=self.win); return
        bak = f.with_name("pbp_vor_Korrektur.csv")
        if not bak.exists(): bak.write_bytes(raw)
        r["player"] = player
        with open(f, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, lineterminator="\r\n" if b"\r\n" in raw else "\n")
            w.writeheader(); w.writerows(rows)
        self.report = self.read_report()
        self.v_info.set(f"Schütze geändert: {e['player'] or '–'} → {player} (pbp.csv)")
        self.refresh()


if __name__ == "__main__":
    MarkPlayer(None, sys.argv[1]); tk.mainloop()
