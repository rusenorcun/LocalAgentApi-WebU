# 127.0.0.1:8188'i dinleyen ComfyUI surecini durdurur (yalniz ComfyUI'ye ait oldugu dogrulanirsa).
$ErrorActionPreference = "Stop"
$port = 8188
$conns = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
if (-not $conns) { Write-Host "ComfyUI calismiyor."; exit 0 }
foreach ($procId in ($conns | Select-Object -ExpandProperty OwningProcess -Unique)) {
  $p = Get-CimInstance Win32_Process -Filter "ProcessId = $procId"
  if ($p -and $p.CommandLine -match 'ComfyUI\\main\.py') {
    Stop-Process -Id $procId -Force
    Write-Host "ComfyUI durduruldu (PID $procId)."
  } else {
    Write-Warning "Port $port'u dinleyen islem (PID $procId) ComfyUI gibi gorunmuyor; dokunulmadi."
  }
}
