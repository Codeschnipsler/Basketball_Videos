@echo off
rem Startet die Oberflaeche. Nutzt venv\ im Repo, falls vorhanden, sonst python aus dem PATH.
cd /d "%~dp0"
if exist venv\Scripts\pythonw.exe (
  start "" venv\Scripts\pythonw.exe bb\gui.py %*
) else (
  start "" pythonw bb\gui.py %*
)
