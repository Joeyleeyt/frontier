@echo off
rem Starts Frontier and opens it in Firefox (not the default browser).
cd /d "%~dp0"
start "Frontier" cmd /k py app.py
timeout /t 10 /nobreak >nul
start "" "C:\Program Files\Mozilla Firefox\firefox.exe" http://127.0.0.1:7860
