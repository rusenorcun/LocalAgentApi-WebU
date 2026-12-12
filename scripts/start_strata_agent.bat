@echo off
rem LocalAgent Strata ajani: Docker'daki uygulamanin Strata modellerini (qwen4 vb.)
rem baslatip durdurabilmesi icin 127.0.0.1:11436'da dinler (token: data\.strata_agent_token).
cd /d "%~dp0\.."
rem 11436 portunu dinleyen eski ornegi kapat
for /f "tokens=5" %%a in ('netstat -ano ^| findstr "127.0.0.1:11436 " ^| findstr LISTENING') do taskkill /F /PID %%a >nul 2>&1
start "LocalAgentStrata" /B "C:\Users\rusen\AppData\Local\Programs\Python\Python312\pythonw.exe" "scripts\strata_agent.py"
