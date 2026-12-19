import numpy as np, csv, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from scipy.signal import spectrogram
O="C:/Users/volke/AppData/Local/Temp/claude/s/905600803688/scratchpad/"
ev=[r for r in csv.DictReader(open(O+"ovl/events_sync.csv",encoding="utf-8-sig"),delimiter=";") if r["source"]!="model" and r["video"]=="1"]
x=np.fromfile(O+"out/aud1_16k.raw",np.int16).astype(np.float32)/32768
fig,ax=plt.subplots(len(ev),1,figsize=(24,3*len(ev)))
for a,r in zip(ax,ev):
    t0=float(r["t_2d"]); s=x[int((t0-40)*16000):int((t0+15)*16000)]
    f,t,S=spectrogram(s,16000,nperseg=1024,noverlap=768)
    S=10*np.log10(S+1e-12); S-=np.median(S,1,keepdims=True)
    a.pcolormesh(t-40,f,S,vmin=-5,vmax=20,cmap="magma",shading="auto"); a.axvline(0,c="c")
    a.set_title(f"A{r['period']} {r['clock']} {r['team']} {r['event']}",fontsize=9); a.set_xticks(range(-40,16,5))
plt.tight_layout(); plt.savefig(O+"out/audspec.png",dpi=40)
