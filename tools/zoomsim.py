"""Zoom check without video: simulated fast breaks.
Usage: python tools/zoomsim.py ['{"margin_deg": 25}' ...]   (camera settings to compare with the defaults)

Fast-break simulation: 7 players around a slowly moving centre, every ~40 s one player
sprints to the other basket (~70 deg away) in 3 s and stays there 4 s, then the group follows.
Measures how often every on-court player is inside the virtual camera view."""
import sys, json, subprocess, os, shutil
import numpy as np
from pathlib import Path
BB = Path(__file__).resolve().parent.parent / "bb"
sys.path.insert(0, str(BB))
import tempfile
import geo
rng = np.random.default_rng(3)
D = tempfile.mkdtemp(prefix="zoomsim_"); os.makedirs(D + "/work")
fps, n = 5.0, 5 * 600
centre = np.zeros(n); runner = np.full(n, np.nan)
c = -35.0
for i in range(n):
    t = i / fps
    ph = t % 40
    if ph < 30: pass
    elif ph < 33: runner[i] = c + (ph - 30) / 3 * (-2 * c)    # sprint to the other basket
    elif ph < 37: runner[i] = -c
    if ph >= 37 and ph - 1 / fps < 37: c = -c                    # group arrives on the other side
    centre[i] = c if ph < 33 else (c + (min(ph, 37) - 33) / 4 * (-2 * c) if ph < 37 else c)
dets, truth = [], []
from scipy.ndimage import gaussian_filter1d
off = gaussian_filter1d(rng.normal(0, 1, (n, 7)), 10, axis=0)       # smooth individual movement
off = off / off.std() * 10
for i in range(n):
    ys = list(centre[i] + off[i] + rng.normal(0, 0.7, 7))
    if not np.isnan(runner[i]): ys.append(runner[i])
    truth.append(ys)
    for y in ys:
        u, v = geo.yawpitch_to_pan_px(np.deg2rad(y), np.deg2rad(-12 + rng.normal(0, 2)))
        dets.append([i, u - 20, v - 120, u + 20, v, .9])
np.savez(D + "/work/v1.npz", dets=np.array(dets, np.float32), fps=fps, nframes=n)
open(D + "/v.mp4", "w").close()


def run(cam):
    json.dump({"title": "sim", "hall": "kettwig", "home": {"club": "ksv"}, "away": {"club": "mtg"},
               "parts": [{"video": "v.mp4", "start": 0, "periods": [1]}], "camera": cam}, open(D + "/game.json", "w"))
    subprocess.run([sys.executable, str(BB / "camera.py"), D, "1"], check=True, capture_output=True)
    P = np.load(D + "/work/v1_path.npz")
    yaw, hfov = np.rad2deg(P["yaw"]), np.rad2deg(P["hfov"])
    inside = [all(abs(y - yaw[i]) < hfov[i] / 2 - 2 for y in truth[i]) for i in range(n)]
    rn = ~np.isnan(runner)
    rin = [abs(runner[i] - yaw[i]) < hfov[i] / 2 - 2 for i in np.where(rn)[0]]
    return np.mean(inside), np.mean(rin), hfov.mean(), np.abs(np.diff(hfov)).mean() * fps


FIRST = {"margin_deg": 12, "span_factor": 1.1, "persist_deg": 0, "lead_s": 0, "zoom_in_s": None}
cands = [("erstes Spiel", FIRST), ("Vorgabe", {})] + [(a, json.loads(a)) for a in sys.argv[1:]]
for name, cam in cands:
    a, r, h, z = run(cam)
    print(f"{name:30s} alle im Bild {a:4.0%}   Läufer im Bild {r:4.0%}   mittl. Bildwinkel {h:3.0f}°   Zoomunruhe {z:.1f}°/s")
shutil.rmtree(D, ignore_errors=True)
