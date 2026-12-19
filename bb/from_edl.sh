#!/bin/sh
# Corrected marker EDL (exported from Resolve) -> overlays + timeline in the Bären folder.
# Usage: sh bb/from_edl.sh "D:/Video temp/Bären/<exported>.edl"
set -e
S=C:/Users/volke/AppData/Local/Temp/claude/s/905600803688/scratchpad
D="D:/Video temp/Bären"
PY=$S/venv/Scripts/python.exe
cd $S
cp ovl/events_sync.csv ovl/events_sync_bak.csv; cp ovl/periods.json ovl/periods_bak.json
$PY bb/edlimport.py "$1" ovl/events_sync_bak.csv ovl/periods_bak.json ovl
$PY bb/overlay.py ovl/events_sync.csv ovl/periods.json 1 ovl/Scoreboard_Teil1_new.mov > ovl/render1.log 2>&1 &
$PY bb/overlay.py ovl/events_sync.csv ovl/periods.json 2 ovl/Scoreboard_Teil2_new.mov > ovl/render2.log 2>&1 &
wait
cat ovl/render1.log ovl/render2.log
cp -f ovl/Scoreboard_Teil1_new.mov "$D/Scoreboard_Teil1.mov"
cp -f ovl/Scoreboard_Teil2_new.mov "$D/Scoreboard_Teil2.mov"
cp -f ovl/events_sync.csv "$D/Koerbe_Videozeiten.csv"
$PY bb/fcpxml.py ovl/events_sync.csv ovl/periods.json "$D/Kettwig_MTG_Timeline.fcpxml"
$PY bb/mkedl.py ovl/events_sync.csv ovl/periods.json "$D/Kettwig_MTG_Marker.edl"
echo ALL DONE
