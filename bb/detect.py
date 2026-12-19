"""Pass 1: decode at low fps, dewarp to panorama, detect persons with YOLO.
Usage: python detect.py VIDEO OUT.npz [fps] [max_seconds]
"""
import subprocess, sys, json
import numpy as np, cv2
from ultralytics import YOLO
import geo

video, out = sys.argv[1], sys.argv[2]
fps = float(sys.argv[3]) if len(sys.argv) > 3 else 5.0
maxs = float(sys.argv[4]) if len(sys.argv) > 4 else None

S = 1920
cmd = ["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", video]
if maxs:
    cmd += ["-t", str(maxs)]
cmd += ["-vf", f"fps={fps},crop={S}:{S}:0:0", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
p = subprocess.Popen(cmd, stdout=subprocess.PIPE, bufsize=S * S * 3 * 2)

mx, my = geo.pan_maps()
model = YOLO(str(__import__("pathlib").Path(__file__).with_name("yolov8m.pt")))
rows = []          # frame, x1, y1, x2, y2, conf
i = 0
while True:
    buf = p.stdout.read(S * S * 3)
    if len(buf) < S * S * 3:
        break
    img = np.frombuffer(buf, np.uint8).reshape(S, S, 3)
    pan = cv2.remap(img, mx, my, cv2.INTER_LINEAR)
    if i % int(fps * 60) == 0:
        cv2.imwrite(out.replace(".npz", f"_pan{i:06d}.jpg"), pan)
    r = model.predict(pan, imgsz=2400, classes=[0], conf=0.25, verbose=False, half=True)[0]
    for b, c in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy()):
        rows.append([i, *b, c])
    i += 1
    if i % 100 == 0:
        print(f"{i} frames ({i / fps / 60:.1f} min), {len(rows)} dets", flush=True)
np.savez(out, dets=np.array(rows, np.float32), fps=fps, nframes=i)
print("done", i)
