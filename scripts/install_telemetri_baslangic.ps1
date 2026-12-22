# Host telemetrisini Windows ACILISINDA, oturum acmadan (Wake-on-LAN sonrasi da) baslatan gorevi kurar.
# YONETICI olarak calistirin; tekrar calistirmak guvenlidir.
#  - Guvenlik duvari: 11435, rorcun-llm grubuna eklenir (yalniz sunucu 192.168.1.50 erisir;
#    telemetride kimlik dogrulamasi YOKTUR, baska hicbir adrese acmayin).
#  - "LocalAgent Telemetri" gorevi: acilista S4U (parola saklanmaz), 0.0.0.0:11435, pencere yok.
#    Coker ise 1 dk arayla 3 kez yeniden baslatilir. Log: data\host_telemetry.log
param([string]$User = "$env:COMPUTERNAME\rusenorcun")
$ErrorActionPreference = 'Stop'
$task = 'LocalAgent Telemetri'
$port = '11435'
$root = Split-Path -Parent $PSScriptRoot
$bat  = Join-Path $PSScriptRoot 'start_host_telemetry.bat'
$py   = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw "Python ortami yok: $py" }
& $py -c 'import psutil, win32pdh'
if ($LASTEXITCODE -ne 0) { throw 'psutil veya pywin32 .venv icinde kurulu degil' }

# --- Guvenlik duvari (servis baslamadan once) ---
$rules = @(Get-NetFirewallRule -Group 'rorcun-llm' -ErrorAction SilentlyContinue)
if (-not $rules) { throw 'rorcun-llm guvenlik duvari kurallari yok (once llm-makinesi-ayarlari.ps1)' }
# Once engelleme kurallari, sonra izin
foreach ($r in ($rules | Sort-Object { $_.Action -ne 'Block' })) {
  $ports = @(($r | Get-NetFirewallPortFilter).LocalPort) + $port | Select-Object -Unique
  $r | Set-NetFirewallRule -LocalPort $ports
}
foreach ($r in Get-NetFirewallRule -Group 'rorcun-llm') {
  "OK duvar: $($r.DisplayName) [$($r.Action)] " + (($r | Get-NetFirewallPortFilter).LocalPort -join ',') + ' <- ' + (($r | Get-NetFirewallAddressFilter).RemoteAddress -join ',')
}

# --- Calisan eski ornegi durdur ---
Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object CommandLine -match 'host_telemetry\.py' |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# --- Acilis gorevi ---
$profileDir = "C:\Users\$($User.Split('\')[-1])"
$models  = [Environment]::GetEnvironmentVariable('OLLAMA_MODELS', 'User')
$action  = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"`"$bat`" gorev `"$profileDir`" `"$models`"`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtStartup
$princ   = New-ScheduledTaskPrincipal -UserId $User -LogonType S4U -RunLevel Limited
$set     = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
             -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $task -Action $action -Trigger $trigger -Principal $princ -Settings $set `
  -Description 'LocalAgent: host telemetrisi (0.0.0.0:11435, yalniz 192.168.1.50). Wake-on-LAN ile acilinca oturum acmadan hizmet verir.' -Force | Out-Null
"OK gorev: $task"

# --- Baslat ve dogrula ---
Start-ScheduledTask -TaskName $task
foreach ($i in 1..15) {
  Start-Sleep -Seconds 2
  try { if ((Invoke-RestMethod -TimeoutSec 3 "http://127.0.0.1:$port/stats").ok) { "TAMAM: telemetri hazir (0.0.0.0:$port)"; exit 0 } } catch { }
}
"HATA: telemetri 30 sn icinde hazir olmadi; log: $(Join-Path $root 'data\host_telemetry.log')"
exit 1
