"""Analyse scoreboard crops: clock-running signal (top row) and score-change
points (bottom row).  Usage: python sbanalyze.py GAME PART
Reads work/sb<PART>.npy, writes work/a<PART>_sig.npz + _sig.png"""
import sys
import numpy as np
from scipy.ndimage import uniform_filter1d
import game

G = game.load(sys.argv[1]); part = int(sys.argv[2])
sb = G.scoreboard
a = np.load(G.w(f"sb{part}.npy")).astype(np.float32)          # (N,h,w,3) at 2 fps
pre = str(G.w(f"a{part}"))
FPS = 2.0
red = a[..., 0]                                     # LEDs are red/yellow -> R channel
c0, c1 = sb["cols"]
top = red[:, sb["clock_rows"][0]:sb["clock_rows"][1], c0:c1].reshape(len(a), -1)
bot = red[:, sb["score_rows"][0]:sb["score_rows"][1], c0:c1].reshape(len(a), -1)

# clock: difference to frame 2 steps earlier (1 s), relative to noise
dtop = np.r_[0, 0, np.abs(top[2:] - top[:-2]).mean(1)]
# score: compare median of 8 s before vs 8 s after each point (robust to occlusion)
W = int(8 * FPS)
score_step = np.zeros(len(a))
for i in range(W, len(a) - W):
    score_step[i] = np.abs(np.median(bot[i - W:i], 0) - np.median(bot[i:i + W], 0)).mean()
np.savez(pre + "_sig.npz", dtop=dtop, score_step=score_step, bot=bot, top=top, fps=FPS)

import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
t = np.arange(len(a)) / FPS / 60
fig, ax = plt.subplots(2, 1, figsize=(30, 8), sharex=True)
ax[0].plot(t, uniform_filter1d(dtop, 5), lw=0.6); ax[0].set_ylabel("clock change")
ax[1].plot(t, score_step, lw=0.6); ax[1].set_ylabel("score step")
for x in ax: x.grid(True); x.set_xticks(np.arange(0, t[-1], 1))
plt.tight_layout(); plt.savefig(pre + "_sig.png", dpi=60)
