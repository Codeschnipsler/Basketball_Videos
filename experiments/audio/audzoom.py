import numpy as np, csv, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from scipy.signal import butter, sosfilt
from scipy.ndimage import median_filter, percentile_filter
O="C:/Users/volke/AppData/Local/Temp/claude/s/905600803688/scratchpad/"
ev=[r for r in csv.DictReader(open(O+"ovl/events_sync.csv",encoding="utf-8-sig"),delimiter=";") if r["source"]!="model"]
fig,ax=plt.subplots(6,4,figsize=(28,20)); ax=ax.ravel()
cache={}
for i,r in enumerate(ev[:24]):
    v=int(r["video"])
    if v not in cache:
        x=np.fromfile(O+f"out/aud{v}.raw",np.int16).astype(np.float32)/32768
        x=sosfilt(butter(4,[500,2500],"bandpass",fs=8000,output="sos"),x)
        H=400; n=len(x)//H
        e=10*np.log10((x[:n*H].reshape(n,H)**2).mean(1)+1e-10)   # 20 Hz
        cache[v]=(e, percentile_filter(e,20,size=21))              # 1 s, 20th pct: kills impulses
    e,s=cache[v]; t0=float(r["t_2d"]); a=np.arange(int((t0-40)*20),int((t0+20)*20))
    a=a[(a>=0)&(a<len(e))]
    ax[i].plot(a/20-t0,e[a],c="lightgray",lw=.4); ax[i].plot(a/20-t0,s[a],c="k",lw=1)
    ax[i].axvline(0,c="b"); ax[i].set_title(f"v{v} A{r['period']} {r['clock']} {r['team']} {r['event']}"); ax[i].grid(alpha=.3)
plt.tight_layout(); plt.savefig(O+"out/audzoom.png",dpi=45)
