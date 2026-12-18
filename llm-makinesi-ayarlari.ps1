# LLM makinesi ayarlari: guvenlik duvari (Strata 8082/8083 + Ollama 11434 yalnizca 192.168.1.50'ye), Hizli Baslatma kapali, Wake-on-LAN.
# Yonetici olarak calistirin. Tekrar calistirmak guvenlidir.
$ErrorActionPreference = 'Stop'
$log = Join-Path $PSScriptRoot 'llm-makinesi-ayarlari.log'
Start-Transcript -Path $log -Force | Out-Null

# --- 1. Guvenlik duvari ---
try {
    $ports  = '8082', '8083', '11434'
    $common = @{ Group = 'rorcun-llm'; Direction = 'Inbound'; Protocol = 'TCP'; LocalPort = $ports; Profile = 'Any' }
    Get-NetFirewallRule -Group 'rorcun-llm' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule @common -DisplayName 'rorcun-llm engelle IPv4 (digerleri)' -Action Block -RemoteAddress '0.0.0.0-192.168.1.49', '192.168.1.51-255.255.255.255' | Out-Null
    New-NetFirewallRule @common -DisplayName 'rorcun-llm engelle IPv6 (hepsi)' -Action Block -RemoteAddress '::-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff' | Out-Null
    New-NetFirewallRule @common -DisplayName 'rorcun-llm izin (192.168.1.50)' -Action Allow -RemoteAddress '192.168.1.50' | Out-Null
    'OK guvenlik duvari'
} catch { "HATA guvenlik duvari: $($_.Exception.Message)" }

# --- 2. Hizli Baslatma kapali (hazirda bekletme yerinde kalir) ---
try {
    Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Power' -Name HiberbootEnabled -Value 0 -Type DWord
    'OK hizli baslatma kapali'
} catch { "HATA hizli baslatma: $($_.Exception.Message)" }

# --- 3. Wake-on-LAN (kablolu Realtek kart); kart bir kac saniye yeniden baslar ---
try {
    $nic = Get-NetAdapter -Physical | Where-Object InterfaceDescription -match 'Realtek PCIe GbE' | Select-Object -First 1
    if (-not $nic) { throw 'Realtek ethernet karti bulunamadi' }
    $want = [ordered]@{ '*WakeOnMagicPacket' = '1'; 'S5WakeOnLan' = '1'; 'PowerSavingMode' = '0'; '*EEE' = '0' }
    foreach ($k in $want.Keys) {
        $cur = (Get-NetAdapterAdvancedProperty -Name $nic.Name -RegistryKeyword $k -ErrorAction SilentlyContinue).RegistryValue
        if ($null -eq $cur) { "atlandi (kartta yok): $k"; continue }
        if ("$cur" -ne $want[$k]) { Set-NetAdapterAdvancedProperty -Name $nic.Name -RegistryKeyword $k -RegistryValue $want[$k] -NoRestart }
        "OK $k = $($want[$k])"
    }
    Set-NetAdapterPowerManagement -Name $nic.Name -WakeOnMagicPacket Enabled -NoRestart -ErrorAction SilentlyContinue
    powercfg /deviceenablewake "$($nic.InterfaceDescription)" | Out-Null
    Restart-NetAdapter -Name $nic.Name
    'OK wake-on-lan'
} catch { "HATA wake-on-lan: $($_.Exception.Message)" }

Stop-Transcript | Out-Null
