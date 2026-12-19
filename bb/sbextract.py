"""Extract the raw scoreboard pixels (fisheye crop) at N fps into a npy stack.
Usage: python sbextract.py VIDEO OUT.npy [fps]"""
import subprocess, sys
import numpy as np
video, out = sys.argv[1], sys.argv[2]
fps = sys.argv[3] if len(sys.argv) > 3 else "2"
X, Y, W, H = 846, 906, 48, 36
p = subprocess.run(["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-i", video, "-vf",
                    f"fps={fps},crop={W}:{H}:{X}:{Y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                   capture_output=True)
a = np.frombuffer(p.stdout, np.uint8).reshape(-1, H, W, 3)
np.save(out, a)
print(out, a.shape)
