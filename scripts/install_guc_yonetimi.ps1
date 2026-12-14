# Ana makine (LLM bilgisayari) guc yonetimi kurulumu. YONETICI olarak calistirin; tekrar calistirmak guvenlidir.
#  1. "LocalAgent Guc Bildirim" gorevi: oturum acilisinda guc_bildirim.ps1'i penceresiz baslatir
#     (kullanim nabzi + kullaniliyorsa iptal edilebilir kapatma penceresi).
#  2. "Strata Agent" gorevini yeniden baslatir: /power/* uclari (bosta kapatma) devreye girer.
#  3. Ajanin durumunu ve kapatma yetkisini (SeShutdownPrivilege) dogrular.
# Wake-on-LAN kart ayarlari, Hizli Baslatma ve guvenlik duvari icin bkz. llm-makinesi-ayarlari.ps1.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$vbs  = Join-Path $PSScriptRoot 'guc_bildirim.vbs'
$user = "$env:COMPUTERNAME\rusenorcun"

# --- 1. Oturum gorevi ---
$action  = New-ScheduledTaskAction -Execute 'wscript.exe' -Argument "//B //Nologo `"$vbs`""
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$princ   = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$set     = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
             -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName 'LocalAgent Guc Bildirim' -Action $action -Trigger $trigger -Principal $princ -Settings $set `
    -Description 'LocalAgent: bosta kapatma oncesi, makine kullaniliyorsa iptal edilebilir bildirim gosterir.' -Force | Out-Null
'OK gorev: LocalAgent Guc Bildirim'

# --- 2. Strata Agent'i yeniden baslat (yeni /power uclari) ---
Stop-ScheduledTask -TaskName 'Strata Agent' -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object CommandLine -match 'strata_agent\.py' |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep -Seconds 2
Start-ScheduledTask -TaskName 'Strata Agent'
'OK Strata Agent yeniden baslatildi'

# Bildirim gorevini oturum acmayi beklemeden simdi baslat (kullanici oturumundaysa)
if ($env:USERNAME -eq 'rusenorcun') { Start-ScheduledTask -TaskName 'LocalAgent Guc Bildirim' }

# --- 3. Dogrulama ---
$token = (Get-Content -Raw (Join-Path $root 'data\.strata_agent_token')).Trim()
$st = $null
foreach ($i in 1..15) {
    try { $st = Invoke-RestMethod -Uri 'http://127.0.0.1:11436/power/status' -Headers @{ 'X-Strata-Token' = $token } -TimeoutSec 3; break }
    catch { Start-Sleep -Seconds 1 }
}
if (-not $st) { 'HATA: ajan /power/status yanit vermedi (data\strata_agent.log)'; exit 1 }
"OK ajan: durum=$($st.state) kapatma_yetkisi=$($st.can_shutdown)"
if ($st.can_shutdown -ne $true) { 'UYARI: ajan kullanicisinda SeShutdownPrivilege gorunmuyor; kapatma basarisiz olabilir.' }
'TAMAM'
