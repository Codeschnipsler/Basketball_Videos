"""Loudness envelope + cheer-onset score from the 2D video's audio.
Usage: python audio.py RAW(8k s16 mono) OUT.npz"""
import sys, numpy as np
from scipy.signal import butter, sosfilt
from scipy.ndimage import median_filter
x = np.fromfile(sys.argv[1], np.int16).astype(np.float32) / 32768
x = sosfilt(butter(4, [300, 3000], "bandpass", fs=8000, output="sos"), x)
H = 800                                              # 10 Hz envelope
n = len(x) // H
e = 10 * np.log10((x[:n * H].reshape(n, H) ** 2).mean(1) + 1e-10)
pre = median_filter(e, size=41, origin=20)           # median of previous ~4 s
post = median_filter(e, size=15, origin=-7)          # median of next ~1.5 s
onset = post - pre
np.savez(sys.argv[2], env=e, onset=onset, fps=10.0)
print(n / 10, "s")
