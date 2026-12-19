#!/bin/bash
# waits for detections, then computes camera path and renders each video
S="C:/Users/volke/AppData/Local/Temp/claude/s/905600803688/scratchpad"
PY="$S/venv/Scripts/python.exe"
SRC="D:/Video temp/Bären"
render() { # name video start
  until [ -f "$S/out/$1.npz" ]; do sleep 20; done
  "$PY" "$S/bb/camera.py" "$S/out/$1.npz" "$S/bb/court.json" "$S/out/$1_path.npz" && \
  "$PY" "$S/bb/render.py" "$2" "$S/out/$1_path.npz" "$SRC/$3" "$4" > "$S/out/render_$1.log" 2>&1
  echo "rendered $1 exit=$?"
}
render v1 "$SRC/VID_20261206_120034_00_172.insv" "Spiel_Teil1_2D.mp4" 70
render v2 "$SRC/VID_20261206_124426_00_173.insv" "Spiel_Teil2_2D.mp4" 0
echo ALLDONE
