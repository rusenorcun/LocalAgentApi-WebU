@echo off
rem LocalAgent host telemetrisi: Windows'taki Ollama sureclerinin CPU/RAM/Disk/GPU
rem metriklerini data\host_stats.json ve http://0.0.0.0:11435/stats uzerinden sunar.
cd /d "%~dp0\.."
rem 11435 portunu dinleyen eski ornegi kapat
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":11435 " ^| findstr LISTENING') do taskkill /F /PID %%a >nul 2>&1
start "LocalAgentTelemetry" /B "C:\Users\rusen\AppData\Local\Programs\Python\Python312\pythonw.exe" "scripts\host_telemetry.py"
