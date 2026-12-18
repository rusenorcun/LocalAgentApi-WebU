# "Ollama Sunucu" zamanlanmis gorevi: Windows acilisinda, oturum acilmadan, SYSTEM olarak C:\AI\ollama\ollama-sunucu.cmd'yi calistirir.
# Yonetici olarak calistirin. Tekrar calistirmak guvenlidir.
$ErrorActionPreference = 'Stop'
$log = Join-Path $PSScriptRoot 'ollama-gorev.log'
Start-Transcript -Path $log -Force | Out-Null
try {
    New-Item -ItemType Directory -Force 'D:\Ai\ollama\models', 'D:\Ai\ollama\logs' | Out-Null
    $action    = New-ScheduledTaskAction -Execute 'C:\AI\ollama\ollama-sunucu.cmd' -WorkingDirectory 'C:\AI\ollama'
    $trigger   = New-ScheduledTaskTrigger -AtStartup
    $principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    $settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
                   -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName 'Ollama Sunucu' -Action $action -Trigger $trigger -Principal $principal -Settings $settings `
        -Description 'Ollama LLM sunucusu (0.0.0.0:11434, modeller D:\Ai\ollama\models). Wake-on-LAN ile acilinca oturum acmadan hizmet verir.' -Force | Out-Null
    Start-ScheduledTask -TaskName 'Ollama Sunucu'
    'OK gorev kuruldu ve baslatildi'
} catch { "HATA: $($_.Exception.Message)" }
finally { Stop-Transcript | Out-Null }
