"""Pass 2: from detections + court polygon compute a smooth virtual camera path.
Usage: python camera.py GAME PART
Reads work/v<PART>.npz, writes work/v<PART>_path.npz.  Parameters: game.json "camera"
(defaults in game.CAMERA_DEFAULTS)."""
import sys
import numpy as np
from scipy.ndimage import gaussian_filter1d, maximum_filter1d, minimum_filter1d
from matplotlib.path import Path
import game, geo

G = game.load(sys.argv[1]); part = int(sys.argv[2])
C = G.camera
d = np.load(G.w(f"v{part}.npz"))
dets, fps, n = d["dets"], float(d["fps"]), int(d["nframes"])
court = Path(np.array(G.court, float))
outl = np.deg2rad(C["outlier_deg"])
persist = np.deg2rad(C.get("persist_deg") or 0)

# per frame: yaw of the feet of all players on court
fys = [None] * n
for i in range(n):
    b = dets[dets[:, 0] == i]
    if len(b) == 0:
        continue
    feet = np.c_[(b[:, 1] + b[:, 3]) / 2, b[:, 4]]
    b = b[court.contains_points(feet)]
    fy, fp = geo.pan_px_to_yawpitch((b[:, 1] + b[:, 3]) / 2, b[:, 4])
    fys[i] = (fy, fp)


def near(i, y):
    """is there a player close to yaw y in frame i?"""
    return 0 <= i < n and fys[i] is not None and len(fys[i][0]) and np.abs(fys[i][0] - y).min() < persist


yaw_lo = np.full(n, np.nan); yaw_hi = np.full(n, np.nan); pitch_t = np.full(n, np.nan)
cnt = np.zeros(n, int)
for i in range(n):
    if fys[i] is None:
        continue
    fy, fp = fys[i]
    cnt[i] = len(fy)
    if len(fy) < 2:
        continue
    # drop isolated outliers (far from the group) - unless seen in the neighbouring frames too
    # (persist_deg > 0): then it is a real player, e.g. on a fast break
    med = np.median(fy)
    keep = np.abs(fy - med) < outl
    if persist > 0:
        keep |= np.array([bool(near(i - 1, y) and near(i + 1, y)) for y in fy], bool)
    if keep.sum() >= 2:
        fy, fp = fy[keep], fp[keep]
    yaw_lo[i], yaw_hi[i] = fy.min(), fy.max()
    pitch_t[i] = fp.min()               # lowest foot in the image (nearest player)


if np.isnan(yaw_lo).all():                         # nothing usable: say why instead of a numpy error
    on = sum(len(f[0]) for f in fys if f is not None)
    fr = len(np.unique(dets[:, 0])) if len(dets) else 0
    why = ("das Video ist leer oder kaputt (z. B. Aussetzer der Speicherkarte) - Video im Player prüfen"
           if len(dets) == 0 else
           "keine Person steht im Spielfeld-Polygon - Halle einrichten prüfen: Spielfeld-Ecken und Linse "
           "(vorne/hinten) passen nicht zu diesem Video" if on == 0 else
           "nie zwei Spieler gleichzeitig auf dem Feld - Video sehr kurz oder Spielfeld-Polygon zu klein")
    sys.exit(f"FEHLER Teil {part}: {n} Bilder ({n / fps / 60:.1f} min), Personen in {fr} Bildern erkannt "
             f"({len(dets)} insgesamt, {on} davon im Spielfeld).\n  Vermutlich {why}.")


def fill(a):
    idx = np.arange(len(a)); ok = ~np.isnan(a)
    return np.interp(idx, idx[ok], a[ok])


lo, hi = fill(yaw_lo), fill(yaw_hi)
lead = int(round(C["lead_s"] * fps))
if lead > 0:
    # look ahead: the view already contains where the players will be in lead_s
    # (window [t, t + lead])
    lo = minimum_filter1d(lo, lead + 1, origin=-((lead + 1) // 2), mode="nearest")
    hi = maximum_filter1d(hi, lead + 1, origin=-((lead + 1) // 2), mode="nearest")
yaw_t, span_t = (lo + hi) / 2, hi - lo

yaw = gaussian_filter1d(yaw_t, sigma=C["yaw_sigma_s"] * fps, mode="nearest")
pitch = gaussian_filter1d(fill(pitch_t), sigma=C["pitch_sigma_s"] * fps, mode="nearest")
span = gaussian_filter1d(span_t, sigma=C["span_sigma_s"] * fps, mode="nearest")
# zoom: players' spread + margin, clamped
hfov = np.clip(span * C["span_factor"] + np.deg2rad(C["margin_deg"]),
               np.deg2rad(C["hfov_min_deg"]), np.deg2rad(C["hfov_max_deg"]))
if C.get("zoom_in_s"):
    # asymmetric: a wide moment is held for zoom_in_s (zooming in again only slowly),
    # and the zoom-out starts half of that earlier; then a short smoothing (zoom_out_s)
    hfov = maximum_filter1d(hfov, max(1, int(C["zoom_in_s"] * fps)), mode="nearest")
    hfov = gaussian_filter1d(hfov, sigma=(C.get("zoom_out_s") or 0.5) * fps, mode="nearest")
else:
    hfov = gaussian_filter1d(hfov, sigma=C["hfov_sigma_s"] * fps, mode="nearest")
# keep view inside lens FOV (+-98 deg)
lim = np.deg2rad(97) - hfov / 2
yaw = np.clip(yaw, -lim, lim)
# lowest foot at ~90% of frame height
vfov = 2 * np.arctan(np.tan(hfov / 2) * 9 / 16)
pitch = np.clip(pitch + C["foot_frac"] * vfov, np.deg2rad(-35), np.deg2rad(5))
np.savez(G.w(f"v{part}_path.npz"), yaw=yaw, pitch=pitch, hfov=hfov, fps=fps, cnt=cnt)
print("frames", n, "mean players on court", cnt.mean().round(2),
      "frames w/o players", int((cnt < 2).sum()))
