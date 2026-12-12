@echo off
REM ComfyUI'yi YALNIZ loopback'te baslatir. Kimlik dogrulamasi yoktur: DISARI ACMAYIN.
if "%COMFY_ROOT%"=="" set COMFY_ROOT=C:\AI\ComfyUI_windows_portable
cd /d "%COMFY_ROOT%"
.\python_embeded\python.exe -s ComfyUI\main.py --windows-standalone-build --listen 127.0.0.1 --port 8188 --disable-auto-launch
