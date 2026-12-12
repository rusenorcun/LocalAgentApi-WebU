# ComfyUI'yi Windows oturum acilisinda PENCERESIZ baslatan zamanlanmis gorevi kurar.
# - Tetikleyici: oturum acilisi + her 5 dakikada bir (cokerse kendini toparlar; saglikliysa hicbir sey yapmaz).
# - Mevcut kullanici baglaminda calisir (GPU/CUDA icin); yonetici yetkisi gerekmez.
# - wscript + vbs: konsol/PowerShell penceresi hic acilmaz.
# Kaldirmak icin: scripts\uninstall_comfyui_autostart.ps1
$ErrorActionPreference = "Stop"
$taskName = "LocalAgent-ComfyUI"
$vbs = Join-Path $PSScriptRoot "start_comfyui_hidden.vbs"
if (-not (Test-Path $vbs)) { throw "Bulunamadi: $vbs" }

$action = New-ScheduledTaskAction -Execute "wscript.exe" -Argument "//B //Nologo `"$vbs`""
$logon = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$repeat = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)
$logon.Repetition = $repeat.Repetition
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
  -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $logon -Settings $settings `
  -Principal $principal -Description "LocalAgent: ComfyUI'yi gizli baslatir (yalniz 127.0.0.1:8188)" -Force | Out-Null
Write-Host "Gorev kuruldu: $taskName (oturum acilisinda ve 5 dk'da bir kontrol)."
