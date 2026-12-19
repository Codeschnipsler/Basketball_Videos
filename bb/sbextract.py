"""Extract the raw scoreboard pixels (fisheye crop) at N fps into a npy stack.
Usage: python sbextract.py GAME PART [--fps 2]
Crop position: hall.json "scoreboard" (x, y, w, h in the left-lens fisheye).
Writes work/sb<PART>.npy"""
import subprocess, sys
import numpy as np
import game

argv = sys.argv[1:]
fps = game.arg(argv, "--fps", "2")
G = game.load(argv[0]); part = int(argv[1])
sb = G.scoreboard
X, Y, W, H = sb["x"], sb["y"], sb["w"], sb["h"]
lmap, lvf, _ = G.lens(part)
p = subprocess.run(["ffmpeg", "-v", "error", *game.ffmpeg_hw(G), "-i", str(G.parts[part]["video"]), *lmap, "-vf",
                    game.vf(f"fps={fps}", lvf, f"crop={W}:{H}:{X}:{Y}"), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                   capture_output=True)
if p.returncode != 0:
    sys.exit(p.stderr.decode(errors="replace"))
a = np.frombuffer(p.stdout, np.uint8).reshape(-1, H, W, 3)
out = G.w(f"sb{part}.npy")
np.save(out, a)
print(out, a.shape)
