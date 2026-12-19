import numpy as np, csv, json, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
O="C:/Users/volke/AppData/Local/Temp/claude/s/905600803688/scratchpad/"
ev=list(csv.DictReader(open(O+"ovl/events_sync.csv",encoding="utf-8-sig"),delimiter=";"))
P=json.load(open(O+"ovl/periods.json")); OFFS={1:70,2:0}
for v in (1,2):
    d=np.load(O+f"out/aud{v}.npz"); e,on=d["env"],d["onset"]; t=np.arange(len(e))/10/60
    pers=[k for k in P if P[k]["video"]==v]
    fig,ax=plt.subplots(len(pers),1,figsize=(26,4*len(pers)))
    for a,k in zip(ax,pers):
        s=max(0,P[k]["start"]-OFFS[v]-20)/60; en=(P[k]["end"]-OFFS[v]+20)/60
        m=(t>=s)&(t<=en)
        a.plot(t[m],e[m],lw=.5,c="gray"); a2=a.twinx(); a2.plot(t[m],on[m],lw=.7,c="k"); a2.set_ylim(-5,25)
        for r in ev:
            if r["video"]==str(v) and r["period"]==k:
                c={"scoreboard":"b","manuell":"c"}.get(r["source"],"orange")
                a.axvline(float(r["t_2d"])/60,c=c,lw=1.5)
        a.set_title(f"A{k}"); a.set_xticks(np.arange(np.floor(s),en,0.25)); a.grid(alpha=.3)
    plt.tight_layout(); plt.savefig(O+f"out/aud{v}.png",dpi=55)
