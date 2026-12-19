"""Draw detections (+ optional court polygon) on a saved panorama frame.
Usage: python viz.py DETS.npz PAN.jpg FRAMEIDX OUT.jpg [court.json]"""
import sys, json
import numpy as np, cv2
d = np.load(sys.argv[1])["dets"]
img = cv2.imread(sys.argv[2]); i = int(sys.argv[3])
poly = None
if len(sys.argv) > 5:
    poly = np.array(json.load(open(sys.argv[5], encoding="utf-8-sig"))["polygon"], np.int32)
    cv2.polylines(img, [poly], True, (0, 255, 255), 2)
from matplotlib.path import Path
for _, x1, y1, x2, y2, c in d[d[:, 0] == i]:
    foot = ((x1 + x2) / 2, y2)
    ok = poly is None or Path(poly).contains_point(foot)
    col = (0, 0, 255) if ok else (255, 128, 0)
    cv2.rectangle(img, (int(x1), int(y1)), (int(x2), int(y2)), col, 2)
    cv2.circle(img, (int(foot[0]), int(foot[1])), 4, col, -1)
for x in range(0, img.shape[1], 100):
    cv2.putText(img, str(x), (x, 15), 0, 0.45, (255, 255, 255), 1)
for y in range(0, img.shape[0], 50):
    cv2.putText(img, str(y), (2, y), 0, 0.45, (255, 255, 255), 1)
cv2.imwrite(sys.argv[4], img)
