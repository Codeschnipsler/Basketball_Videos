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

URLS = [f"https://github.com/ultralytics/assets/releases/download/{v}/yolov8m.pt" for v in ("v8.4.0", "v8.3.0", "v0.0.0")]


def fetch_weights(dst, tries=8):
    """download yolov8m.pt to dst; resumes after an aborted connection (.part file)"""
    import time, urllib.request
    part_f = Path(str(dst) + ".part")
    for t in range(tries):
        url = URLS[(t // 3) % len(URLS)]
        try:
            have = part_f.stat().st_size if part_f.exists() else 0
            req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"} if have else {})
            with urllib.request.urlopen(req, timeout=60) as r:
                if have and r.status != 206:
                    have = 0                                     # server ignored the range: start over
                total = have + int(r.headers.get("Content-Length", 0))
                with open(part_f, "ab" if have else "wb") as f:
                    shown = -1
                    while True:
                        b = r.read(1 << 20)
                        if not b:
                            break
                        f.write(b); have += len(b)
                        pct = int(100 * have / total) if total else 0
                        if pct // 20 != shown:
                            shown = pct // 20; print(f"   yolov8m.pt: {have / 1e6:.0f} von {total / 1e6:.0f} MB", flush=True)
            if have >= 30e6:
                part_f.replace(dst); return
        except Exception as e:
            print(f"   Download unterbrochen ({type(e).__name__}), neuer Versuch {t + 2}/{tries} ...", flush=True)
            time.sleep(min(30, 5 * (t + 1)))
    sys.exit(f"yolov8m.pt konnte nicht geladen werden. Bitte von Hand herunterladen:\n  {URLS[0]}\n"
             f"und speichern als\n  {dst}")


if not Path(G.yolo).exists():
    print("Lade das Erkennungsmodell yolov8m.pt (einmalig, 50 MB) ...", flush=True)
    fetch_weights(G.yolo)
import logging
from ultralytics import YOLO
# newer ultralytics warns on every frame that 'half' is deprecated - harmless, keep the log readable
logging.getLogger("ultralytics").addFilter(lambda r: "'half' is deprecated" not in r.getMessage())
model = YOLO(G.yolo)

S = 1920
cmd = ["ffmpeg", "-v", "error", *game.ffmpeg_hw(G), "-i", str(video)]
if maxs:
    cmd += ["-t", str(maxs)]
lmap, lvf, _ = G.lens(part)
cmd += [*lmap, "-vf", game.vf(f"fps={fps}", lvf), "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=S * S * 3 * 2)

mx, my = geo.pan_maps()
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
