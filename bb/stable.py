"""Find seconds where the camera is in its final (static) position.
Compares the left-lens LRV preview (1 fps) against a reference frame from the
middle of the video, using only the upper half (ceiling/walls, no players).
Usage: python stable.py LRV OUT.npy"""
import subprocess, sys
import numpy as np, cv2
lrv, out = sys.argv[1], sys.argv[2]
p = subprocess.run(["ffmpeg", "-v", "error", "-i", lrv, "-vf", "fps=1,crop=512:256:0:0,format=gray",
                    "-f", "rawvideo", "-"], capture_output=True)
fr = np.frombuffer(p.stdout, np.uint8).reshape(-1, 256, 512).astype(np.float32)
ref = np.median(fr[len(fr) // 3: 2 * len(fr) // 3: 10], axis=0)
err = np.array([np.mean(np.abs(cv2.GaussianBlur(f, (5, 5), 0) - cv2.GaussianBlur(ref, (5, 5), 0))) for f in fr])
np.save(out, err)
bad = np.where(err > 12)[0]
print("seconds:", len(err), "median err", np.median(err).round(1), "max", err.max().round(1))
print("unstable seconds:", bad[:50], "..." if len(bad) > 50 else "", "count", len(bad))
