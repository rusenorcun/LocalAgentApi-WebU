# Strata ajanini Windows oturum acilisinda (pencere acmadan) baslatacak kisayolu kurar.
# Telemetri servisiyle (localagent_telemetry.vbs) ayni yontem.
$root = Split-Path -Parent $PSScriptRoot
$py = "C:\Users\rusen\AppData\Local\Programs\Python\Python312\pythonw.exe"
$agent = Join-Path $root "scripts\strata_agent.py"
$startup = [Environment]::GetFolderPath("Startup")
$vbs = Join-Path $startup "localagent_strata_agent.vbs"
$line = 'WshShell.Run """' + $py + '"" ""' + $agent + '""", 0, False'
Set-Content -Path $vbs -Encoding ASCII -Value @('Set WshShell = CreateObject("WScript.Shell")', $line)
Write-Host "Kuruldu: $vbs"
Get-Content $vbs
