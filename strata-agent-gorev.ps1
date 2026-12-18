# Strata agent: sunucunun (192.168.1.50) Strata modellerini açıp kapatabilmesi için.
# Yönetici olarak çalıştırılır. Oturum açılmadan (WoL sonrası) da başlar (S4U, parola saklanmaz).
$ErrorActionPreference = 'Stop'
$cmd = 'C:\AI\strata-tools\strata-agent.cmd'
Set-Content -Path $cmd -Encoding ASCII -Value @(
  '@echo off',
  'rem LocalAgent Strata ajani: 0.0.0.0:11436, guvenlik duvari yalniz 192.168.1.50''ye acik (rorcun-llm).',
  'set STRATA_AGENT_HOST=0.0.0.0',
  'set STRATA_AGENT_PORT=11436',
  'set LOCALAPPDATA=C:\Users\rusenorcun\AppData\Local',
  'set APPDATA=C:\Users\rusenorcun\AppData\Roaming',
  'cd /d "C:\Project\LocalAgentApi-WebU - OpenCode"',
  '"C:\Users\rusenorcun\AppData\Local\Strata\terminal\current\python\python.exe" "scripts\strata_agent.py"'
)

$user = "$env:COMPUTERNAME\rusenorcun"
$action  = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$cmd`""
$trigger = New-ScheduledTaskTrigger -AtStartup
$princ   = New-ScheduledTaskPrincipal -UserId $user -LogonType S4U -RunLevel Limited
$set     = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'Strata Agent' -Action $action -Trigger $trigger -Principal $princ -Settings $set -Force | Out-Null

foreach ($r in Get-NetFirewallRule -Group 'rorcun-llm') {
  $f = $r | Get-NetFirewallPortFilter
  $ports = @($f.LocalPort) + '11436' | Select-Object -Unique
  $r | Set-NetFirewallRule -LocalPort $ports
}
Start-ScheduledTask -TaskName 'Strata Agent'
"tamam"
