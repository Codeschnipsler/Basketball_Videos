"""Pass 1: decode at low fps, dewarp to panorama, detect persons with YOLO.
Usage: python detect.py GAME PART [--fps 5] [--max-seconds S]
Writes work/v<PART>.npz (+ one panorama jpg per minute in work/pan/)."""
import subprocess, sys
import numpy as np, cv2
from pathlib import Path
import game, geo

argv = sys.argv[1:]
fps = game.arg(argv, "--fps", 5.0, float)
maxs = game.arg(argv, "--max-seconds", None, float)
G = game.load(argv[0]); part = int(argv[1])
video, out = G.parts[part]["video"], G.w(f"v{part}.npz")
pandir = G.w("pan"); pandir.mkdir(exist_ok=True)

S = 1920
cmd = ["ffmpeg", "-v", "error", *game.ffmpeg_hw(G), "-i", str(video)]
if maxs:
    cmd += ["-t", str(maxs)]
lmap, lvf, _ = G.lens(part)
cmd += [*lmap, "-vf", game.vf(f"fps={fps}", lvf), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=S * S * 3 * 2)

from ultralytics import YOLO
mx, my = geo.pan_maps()
model = YOLO(G.yolo if Path(G.yolo).exists() else "yolov8m.pt")     # downloads if missing
rows = []          # frame, x1, y1, x2, y2, conf
i = 0
while True:
    buf = p.stdout.read(S * S * 3)
    if len(buf) < S * S * 3:
        break
    img = np.frombuffer(buf, np.uint8).reshape(S, S, 3)
    pan = cv2.remap(img, mx, my, cv2.INTER_LINEAR)
    if i % int(fps * 60) == 0:
        cv2.imwrite(str(pandir / f"v{part}_pan{i:06d}.jpg"), pan)
    r = model.predict(pan, imgsz=2400, classes=[0], conf=0.25, verbose=False, half=G.gpu,
                      device=0 if G.gpu else "cpu")[0]
    for b, c in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy()):
        rows.append([i, *b, c])
    i += 1
    if i % 100 == 0:
        print(f"{i} frames ({i / fps / 60:.1f} min), {len(rows)} dets", flush=True)
if p.wait() != 0 or i == 0:
    sys.exit(f"ffmpeg could not decode {video}")
np.savez(out, dets=np.array(rows, np.float32).reshape(-1, 6), fps=fps, nframes=i)
print("done", i)
