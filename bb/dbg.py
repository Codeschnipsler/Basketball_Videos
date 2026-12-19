"""Debug: panorama at source time T with detections, court and the virtual camera box.
Usage: python dbg.py GAME PART T OUT.jpg
Yellow = court polygon, red = player on court, orange = ignored, magenta = camera view."""
import sys, json, subprocess
import numpy as np, cv2
from matplotlib.path import Path
import game, geo
G = game.load(sys.argv[1]); part = int(sys.argv[2]); T = float(sys.argv[3]); out = sys.argv[4]
video, detf, pathf = str(G.parts[part]["video"]), G.w(f"v{part}.npz"), G.w(f"v{part}_path.npz")
S = 1920
lmap, lvf, _ = G.lens(part)
raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(T), "-i", video, "-frames:v", "1", *lmap, "-vf",
                      lvf, "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True).stdout
img = np.frombuffer(raw, np.uint8).reshape(S, S, 3)
mx, my = geo.pan_maps(); pan = cv2.remap(img, mx, my, cv2.INTER_LINEAR)
d = np.load(detf); dets = d["dets"]; fps = float(d["fps"]); i = int(round(T * fps))
poly = np.array(G.court, np.int32)
cv2.polylines(pan, [poly], True, (0, 255, 255), 2)
for _, x1, y1, x2, y2, c in dets[dets[:, 0] == i]:
    ok = Path(poly).contains_point(((x1 + x2) / 2, y2))
    cv2.rectangle(pan, (int(x1), int(y1)), (int(x2), int(y2)), (0, 0, 255) if ok else (255, 128, 0), 2)
P = np.load(pathf)
yaw, pitch, hfov = P["yaw"][i], P["pitch"][i], P["hfov"][i]
# outline of virtual camera
W, H = 1920, 1080; f = (W / 2) / np.tan(hfov / 2)
pts = []
for (u, v) in [(x, -H / 2) for x in np.linspace(-W / 2, W / 2, 20)] + [(W / 2, y) for y in np.linspace(-H / 2, H / 2, 10)] + \
              [(x, H / 2) for x in np.linspace(W / 2, -W / 2, 20)] + [(-W / 2, y) for y in np.linspace(H / 2, -H / 2, 10)]:
    cp, sp = np.cos(pitch), np.sin(pitch)
    y2 = v * cp - f * sp; z2 = v * sp + f * cp
    x3 = u * np.cos(yaw) + z2 * np.sin(yaw); z3 = -u * np.sin(yaw) + z2 * np.cos(yaw)
    yw = np.arctan2(x3, z3); pt = np.arcsin(-y2 / np.sqrt(x3**2 + y2**2 + z3**2))
    pts.append(geo.yawpitch_to_pan_px(yw, pt))
cv2.polylines(pan, [np.array(pts, np.int32)], True, (255, 0, 255), 3)
cv2.imwrite(out, pan)
print("yaw", np.rad2deg(yaw).round(1), "pitch", np.rad2deg(pitch).round(1), "hfov", np.rad2deg(hfov).round(1))
