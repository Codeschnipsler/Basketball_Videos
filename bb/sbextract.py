"""Extract the raw scoreboard pixels (fisheye crop) at N fps into a npy stack.
Usage: python sbextract.py GAME PART [--fps 2] [--margin 40]
Crop position: hall.json "scoreboard" (x, y, w, h in the court lens, 1920 px scale).
The camera can drift a little during a game: a larger area (box +- margin) is read at full lens
resolution and its shift against a reference frame (game.json "scoreboard_ref": the frame on which
the board was clicked in the hall editor) is measured per frame (phase correlation, smoothed);
the box follows that shift.
Writes work/sb<PART>.npy (box at 1920 px scale) and work/sb<PART>_shift.npy (dx, dy in px)."""
import subprocess, sys
import numpy as np, cv2
from scipy.ndimage import median_filter
import game

argv = sys.argv[1:]
fps = game.arg(argv, "--fps", "2")
G = game.load(argv[0]); part = int(argv[1])
M = game.arg(argv, "--margin", int(G.cfg.get("scoreboard_margin", 40)), int)   # search margin, 1920 px scale
sb = G.scoreboard
X, Y, W, H = sb["x"], sb["y"], sb["w"], sb["h"]
lmap, lvf, k = G.lens(part, native=True)
L = int(round(1920 * k))
# search area at native resolution, clipped to the lens image
x0, y0 = max(0, int((X - M) * k)), max(0, int((Y - M) * k))
x1, y1 = min(L, int((X + W + M) * k)), min(L, int((Y + H + M) * k))
RW, RH = x1 - x0, y1 - y0


def grab(video, extra_in, vf_pre, lens_map, lens_vf, extra_out=()):
    p = subprocess.run(["ffmpeg", "-v", "error", *game.ffmpeg_hw(G), *extra_in, "-i", str(video), *lens_map, *extra_out, "-vf",
                        game.vf(vf_pre, lens_vf, f"crop={RW}:{RH}:{x0}:{y0}"), "-f", "rawvideo",
                        "-pix_fmt", "rgb24", "-"], capture_output=True)
    if p.returncode != 0:
        sys.exit(p.stderr.decode(errors="replace"))
    return np.frombuffer(p.stdout, np.uint8).reshape(-1, RH, RW, 3)


ref = G.cfg.get("scoreboard_ref") or {}
rpart = int(ref.get("part", part)) if int(ref.get("part", part)) in G.parts else part
rt = float(ref.get("t", G.parts[rpart]["start"] + 60))
rmap, rlvf, rk = G.lens(rpart, native=True)
if abs(rk - k) > 1e-6:
    rpart, rmap, rlvf = part, lmap, lvf                       # different resolution: own reference
    rt = G.parts[part]["start"] + 60
a = grab(G.parts[part]["video"], [], f"fps={fps}", lmap, lvf)
r = grab(G.parts[rpart]["video"], ["-ss", f"{rt:.2f}"], "", rmap, rlvf, ["-frames:v", "1"])
if not len(r):
    r = a[len(a) // 2:len(a) // 2 + 1]

# shift of every frame against the reference (wall, board frame and surroundings move together)
win = cv2.createHanningWindow((RW, RH), cv2.CV_32F)
g0 = cv2.cvtColor(r[0], cv2.COLOR_RGB2GRAY).astype(np.float32)
sh = np.full((len(a), 2), np.nan)
for i, f in enumerate(a):
    (dx, dy), resp = cv2.phaseCorrelate(g0, cv2.cvtColor(f, cv2.COLOR_RGB2GRAY).astype(np.float32), win)
    if resp > 0.05 and abs(dx) <= M * k and abs(dy) <= M * k:
        sh[i] = dx, dy
ok = ~np.isnan(sh[:, 0])
if ok.sum() == 0:
    print("WARNUNG: Verschiebung nicht messbar - Kasten bleibt fest", flush=True)
    sh[:] = 0
else:
    idx = np.arange(len(a))
    for c in (0, 1):
        sh[:, c] = np.interp(idx, idx[ok], sh[ok, c])
    sh = median_filter(sh, size=(int(10 * float(fps)) | 1, 1), mode="nearest")   # ~10 s: people walking by

out = np.empty((len(a), H, W, 3), np.uint8)
bx, by, bw, bh = X * k - x0, Y * k - y0, W * k, H * k          # box inside the search area (native px)
for i, f in enumerate(a):
    cx, cy = bx + sh[i, 0], by + sh[i, 1]
    Mx = np.float32([[bw / W, 0, cx], [0, bh / H, cy]])          # box -> W x H (1920 scale), sub-pixel
    out[i] = cv2.warpAffine(f, Mx, (W, H), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP, borderMode=cv2.BORDER_REPLICATE)
np.save(G.w(f"sb{part}.npy"), out)
np.save(G.w(f"sb{part}_shift.npy"), sh / k)
d = np.abs(sh / k)
print(G.w(f"sb{part}.npy"), out.shape, flush=True)
print(f"Anzeigetafel verschoben um bis zu {d[:, 0].max():.1f} px waagerecht, {d[:, 1].max():.1f} px senkrecht "
      f"(Referenz: Teil {rpart}, Sekunde {rt:.0f}; {100 * ok.mean():.0f} % der Bilder messbar)", flush=True)
