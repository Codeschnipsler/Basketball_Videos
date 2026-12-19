"""Cheer signal: sustained broadband (2-7 kHz) noise floor, impulses (ball bounces) suppressed.
Usage: python cheer.py RAW16k OUT.npz"""
import sys, numpy as np
from scipy.signal import stft
from scipy.ndimage import percentile_filter, median_filter
x = np.fromfile(sys.argv[1], np.int16).astype(np.float32) / 32768
out = []
B = 16000 * 60
for i in range(0, len(x), B):                       # chunked STFT, 512 hop = 32 ms
    seg = x[i:i + B + 512]
    f, t, Z = stft(seg, 16000, nperseg=1024, noverlap=512, boundary=None)
    P = np.abs(Z) ** 2
    band = (f > 2000) & (f < 7000)
    out.append(10 * np.log10(P[band].mean(0) + 1e-12)[: B // 512])
e = np.concatenate(out)                             # 31.25 Hz
floor = percentile_filter(e, 30, size=31)           # ~1 s 30th percentile: needs sustained sound
base = median_filter(floor, size=31 * 20)           # 20 s local background
c = floor - base
np.savez(sys.argv[2], cheer=c, fps=16000 / 512)
