import numpy as np, csv, json, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
O="C:/Users/volke/AppData/Local/Temp/claude/s/905600803688/scratchpad/"
ev=list(csv.DictReader(open(O+"ovl/events_sync.csv",encoding="utf-8-sig"),delimiter=";"))
P=json.load(open(O+"ovl/periods.json")); OFFS={1:70,2:0}
fig,ax=plt.subplots(8,1,figsize=(28,30))
for a,k in zip(ax,sorted(P,key=int)):
    v=P[k]["video"]; d=np.load(O+f"out/cheer{v}.npz"); c=d["cheer"]; fps=float(d["fps"])
    s=max(0,P[k]["start"]-OFFS[v]-15); en=min(len(c)/fps,P[k]["end"]-OFFS[v]+15)
    i=np.arange(int(s*fps),int(en*fps)); a.plot(i/fps/60,c[i],lw=.6,c="k")
    for r in ev:
        if r["period"]==k:
            a.axvline(float(r["t_2d"])/60,c={"scoreboard":"b","manuell":"c"}.get(r["source"],"orange"),lw=2,alpha=.7)
    n=sum(r["period"]==k for r in ev)
    a.set_title(f"A{k} ({n} events)"); a.set_xticks(np.arange(np.floor(s/60*4)/4,en/60,0.25)); a.grid(alpha=.3); a.set_ylim(-8,15)
plt.tight_layout(); plt.savefig(O+"out/cheer.png",dpi=42)
