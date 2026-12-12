# ComfyUI'yi PENCERE ACMADAN (gizli) ve YALNIZ 127.0.0.1'de baslatir.
# Cikti: <Root>\comfyui.log (append; 20 MB'i asinca comfyui.log.old'a doner).
# Zaten calisiyorsa hicbir sey yapmaz. Kimlik dogrulamasi yoktur: DISARI ACMAYIN.
param([string]$Root = $(if ($env:COMFY_ROOT) { $env:COMFY_ROOT } else { "C:\AI\ComfyUI_windows_portable" }))
$ErrorActionPreference = "Stop"
$port = 8188

function Test-Comfy {
  try { return ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 "http://127.0.0.1:$port/system_stats").StatusCode -eq 200) }
  catch { return $false }
}

if (Test-Comfy) { exit 0 }

$listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if ($listener) { throw "Port $port baska bir islem tarafindan kullaniliyor (PID $($listener[0].OwningProcess))" }

$py = Join-Path $Root "python_embeded\python.exe"
if (-not (Test-Path $py)) { throw "ComfyUI bulunamadi: $py" }

$log = Join-Path $Root "comfyui.log"
if ((Test-Path $log) -and ((Get-Item $log).Length -gt 20MB)) { Move-Item -Force $log "$log.old" }

# cmd /c: stdout+stderr tek log dosyasina; pencere gizli
$cmdArgs = '/c ""{0}" -s ComfyUI\main.py --windows-standalone-build --listen 127.0.0.1 --port {1} --disable-auto-launch >> "{2}" 2>&1"' -f $py, $port, $log
Start-Process -FilePath "cmd.exe" -ArgumentList $cmdArgs -WorkingDirectory $Root -WindowStyle Hidden

for ($i = 0; $i -lt 60; $i++) {
  Start-Sleep -Seconds 2
  if (Test-Comfy) { exit 0 }
}
throw "ComfyUI 120 sn icinde hazir olmadi; log: $log"
