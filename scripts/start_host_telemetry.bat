@echo off
rem LocalAgent host telemetrisi: Windows'taki Ollama sureclerinin CPU/RAM/Disk/GPU
rem metriklerini data\host_stats.json ve http://0.0.0.0:11435/stats uzerinden sunar.
rem   Parametresiz : "LocalAgent Telemetri" gorevi kuruluysa onu, degilse servisi arka planda baslatir.
rem   gorev <profil> [modeller]: gorevin kullandigi kip; on planda calisir (bkz. install_telemetri_baslangic.ps1).
setlocal
cd /d "%~dp0\.."
set "PYDIR=%CD%\.venv\Scripts"
if not exist "%PYDIR%\python.exe" (
  echo HATA: %PYDIR%\python.exe yok. Once .venv kurulmali.
  exit /b 1
)

if /i "%~1"=="gorev" (
  rem S4U oturumunda kullanici ortam degiskenleri bos gelir
  set "USERPROFILE=%~2"
  if not "%~3"=="" set "OLLAMA_MODELS=%~3"
  "%PYDIR%\python.exe" "scripts\host_telemetry.py" > "data\host_telemetry.log" 2>&1
  exit /b
)

schtasks /query /tn "LocalAgent Telemetri" >nul 2>&1
if not errorlevel 1 (
  schtasks /run /tn "LocalAgent Telemetri"
  exit /b
)

rem 11435 portunu dinleyen eski ornegi kapat
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":11435 " ^| findstr LISTENING') do taskkill /F /PID %%a >nul 2>&1
start "LocalAgentTelemetry" /B "%PYDIR%\pythonw.exe" "scripts\host_telemetry.py"
