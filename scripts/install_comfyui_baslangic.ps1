# ComfyUI'yi Windows ACILISINDA, oturum acmadan (Wake-on-LAN sonrasi da) baslatan gorevi kurar.
# YONETICI olarak calistirin; tekrar calistirmak guvenlidir.
#  - "LocalAgent ComfyUI" gorevi: acilista S4U (parola saklanmaz), 0.0.0.0:8188, pencere yok.
#    Coker ise 1 dk arayla 3 kez yeniden baslatilir. Log: <Root>\comfyui.log
#  - Eski oturum-acilisi gorevi (LocalAgent-ComfyUI, 127.0.0.1) kaldirilir: ayni porta iki surec binmesin.
#  - Guvenlik duvari: 8188, rorcun-llm grubuna eklenir (yalniz sunucu 192.168.1.50 erisir;
#    ComfyUI'de kimlik dogrulamasi YOKTUR, baska hicbir adrese acmayin).
param([string]$Root = "C:\AI\ComfyUI_windows_portable", [string]$User = "$env:COMPUTERNAME\rusenorcun")
$ErrorActionPreference = 'Stop'
$py = Join-Path $Root 'python_embeded\python.exe'
if (-not (Test-Path $py)) { throw "ComfyUI bulunamadi: $py (once scripts\setup_comfyui.ps1)" }

# --- Baslatici .cmd (S4U oturumunda kullanici ortam degiskenleri bos gelir) ---
$cmd = Join-Path $Root 'comfyui-sunucu.cmd'
$profileDir = "C:\Users\$($User.Split('\')[-1])"
Set-Content -Path $cmd -Encoding ASCII -Value @(
  '@echo off',
  'rem LocalAgent ComfyUI: 0.0.0.0:8188, guvenlik duvari yalniz 192.168.1.50''ye acik (rorcun-llm).',
  "set USERPROFILE=$profileDir",
  "set LOCALAPPDATA=$profileDir\AppData\Local",
  "set APPDATA=$profileDir\AppData\Roaming",
  "cd /d `"$Root`"",
  'for %%F in (comfyui.log) do if %%~zF GTR 20971520 move /y comfyui.log comfyui.log.old >nul',
  '".\python_embeded\python.exe" -s ComfyUI\main.py --windows-standalone-build --listen 0.0.0.0 --port 8188 --disable-auto-launch >> comfyui.log 2>&1'
)
"OK baslatici: $cmd"

# --- Eski gorevi kaldir, calisan ComfyUI'yi durdur ---
if (Get-ScheduledTask -TaskName 'LocalAgent-ComfyUI' -ErrorAction SilentlyContinue) {
  Unregister-ScheduledTask -TaskName 'LocalAgent-ComfyUI' -Confirm:$false
  'OK eski oturum gorevi kaldirildi (LocalAgent-ComfyUI)'
}
Stop-ScheduledTask -TaskName 'LocalAgent ComfyUI' -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object CommandLine -match 'ComfyUI\\main\.py' |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }

# --- Acilis gorevi ---
$action  = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$cmd`"" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtStartup
$princ   = New-ScheduledTaskPrincipal -UserId $User -LogonType S4U -RunLevel Limited
$set     = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
             -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName 'LocalAgent ComfyUI' -Action $action -Trigger $trigger -Principal $princ -Settings $set `
  -Description 'LocalAgent: ComfyUI (0.0.0.0:8188, yalniz 192.168.1.50). Wake-on-LAN ile acilinca oturum acmadan hizmet verir.' -Force | Out-Null
'OK gorev: LocalAgent ComfyUI'

# --- Guvenlik duvari: 8188'i rorcun-llm kurallarina ekle ---
$rules = @(Get-NetFirewallRule -Group 'rorcun-llm' -ErrorAction SilentlyContinue)
if (-not $rules) { throw 'rorcun-llm guvenlik duvari kurallari yok (once llm-makinesi-ayarlari.ps1)' }
foreach ($r in $rules) {
  $ports = @(($r | Get-NetFirewallPortFilter).LocalPort) + '8188' | Select-Object -Unique
  $r | Set-NetFirewallRule -LocalPort $ports
}
'OK guvenlik duvari: ' + (($rules[0] | Get-NetFirewallPortFilter).LocalPort -join ',')

# --- Baslat ve dogrula ---
Start-ScheduledTask -TaskName 'LocalAgent ComfyUI'
foreach ($i in 1..90) {
  Start-Sleep -Seconds 2
  try { if ((Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 'http://127.0.0.1:8188/system_stats').StatusCode -eq 200) { 'TAMAM: ComfyUI hazir (0.0.0.0:8188)'; exit 0 } } catch { }
}
"HATA: ComfyUI 180 sn icinde hazir olmadi; log: $(Join-Path $Root 'comfyui.log')"
exit 1
