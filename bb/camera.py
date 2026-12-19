"""Pass 2: from detections + court polygon compute a smooth virtual camera path.
Usage: python camera.py DETS.npz court.json OUT_path.npz
"""
import sys, json
import numpy as np
from scipy.ndimage import gaussian_filter1d
from matplotlib.path import Path
import geo

d = np.load(sys.argv[1])
dets, fps, n = d["dets"], float(d["fps"]), int(d["nframes"])
court = Path(np.array(json.load(open(sys.argv[2], encoding="utf-8-sig"))["polygon"], float))

yaw_t = np.full(n, np.nan); pitch_t = np.full(n, np.nan); span_t = np.full(n, np.nan)
cnt = np.zeros(n, int)
for i in range(n):
    b = dets[dets[:, 0] == i]
    if len(b) == 0:
        continue
    feet = np.c_[(b[:, 1] + b[:, 3]) / 2, b[:, 4]]
    inside = court.contains_points(feet)
    b = b[inside]
    cnt[i] = len(b)
    if len(b) < 2:
        continue
    fy, fp = geo.pan_px_to_yawpitch((b[:, 1] + b[:, 3]) / 2, b[:, 4])
    _, hp = geo.pan_px_to_yawpitch(0, b[:, 2])
    # drop isolated outliers (far from the group)
    med = np.median(fy)
    keep = np.abs(fy - med) < np.deg2rad(45)
    if keep.sum() >= 2:
        fy, fp, hp = fy[keep], fp[keep], hp[keep]
    lo, hi = fy.min(), fy.max()
    yaw_t[i] = (lo + hi) / 2
    span_t[i] = hi - lo
    pitch_t[i] = fp.min()               # lowest foot in the image (nearest player)


def fill(a):
    idx = np.arange(len(a)); ok = ~np.isnan(a)
    return np.interp(idx, idx[ok], a[ok])


yaw = gaussian_filter1d(fill(yaw_t), sigma=1.2 * fps, mode="nearest")
pitch = gaussian_filter1d(fill(pitch_t), sigma=2.0 * fps, mode="nearest")
span = gaussian_filter1d(fill(span_t), sigma=2.0 * fps, mode="nearest")
# zoom: players' spread + margin, clamped
hfov = np.clip(span * 1.1 + np.deg2rad(12), np.deg2rad(50), np.deg2rad(95))
hfov = gaussian_filter1d(hfov, sigma=1.0 * fps, mode="nearest")
# keep view inside lens FOV (+-98 deg)
lim = np.deg2rad(97) - hfov / 2
yaw = np.clip(yaw, -lim, lim)
# lowest foot at ~90% of frame height
vfov = 2 * np.arctan(np.tan(hfov / 2) * 9 / 16)
pitch = np.clip(pitch + 0.38 * vfov, np.deg2rad(-35), np.deg2rad(5))
np.savez(sys.argv[3], yaw=yaw, pitch=pitch, hfov=hfov, fps=fps, cnt=cnt)
print("frames", n, "mean players on court", cnt.mean().round(2),
      "frames w/o players", int((cnt < 2).sum()))
