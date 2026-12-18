# Strata LLM portlari (8082 qwen4, 8083 qwen4-sansursuz): yalnizca Ubuntu sunucusuna (192.168.1.50) acik, diger herkese kapali.
# Yonetici olarak calistirin. Tekrar calistirmak guvenlidir: once ayni gruptaki eski kurallari siler.
$ErrorActionPreference = 'Stop'
$log = Join-Path $PSScriptRoot 'strata-guvenlik-duvari.log'
Start-Transcript -Path $log -Force | Out-Null
$ports  = '8082', '8083'
$server = '192.168.1.50'
$common = @{ Group = 'rorcun-llm'; Direction = 'Inbound'; Protocol = 'TCP'; LocalPort = $ports; Profile = 'Any' }

function Add-Rule([string]$name, [string]$action, [object[]]$variants) {
    foreach ($addr in $variants) {
        try {
            New-NetFirewallRule @common -DisplayName $name -Action $action -RemoteAddress $addr | Out-Null
            "EKLENDI: $name -> $($addr -join ',')"; return $true
        } catch { "denendi, olmadi ($($addr -join ',')): $($_.Exception.Message)" }
    }
    "HATA: $name eklenemedi"; return $false
}

try {
    Get-NetFirewallRule -Group 'rorcun-llm' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    Get-NetFirewallRule -DisplayName 'rorcun-llm*' -ErrorAction SilentlyContinue | Remove-NetFirewallRule

    $ok = $true
    # Engelleme kurallari izin kuralindan once gelir; .50 disindaki her adresi kapsarlar.
    $ok = (Add-Rule 'rorcun-llm engelle IPv4 (digerleri)' 'Block' @(
            ,@('0.0.0.0-192.168.1.49', '192.168.1.51-255.255.255.255')
            ,@('0.0.0.1-192.168.1.49', '192.168.1.51-255.255.255.254'))) -and $ok
    $ok = (Add-Rule 'rorcun-llm engelle IPv6 (hepsi)' 'Block' @(
            ,@('::-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
            ,@('::1-ffff:ffff:ffff:ffff:ffff:ffff:ffff:fffe')
            ,@('2000::/3', 'fc00::/7', 'fe80::/10'))) -and $ok
    $ok = (Add-Rule 'rorcun-llm izin (192.168.1.50)' 'Allow' @(,@($server))) -and $ok

    Get-NetFirewallRule -Group 'rorcun-llm' | ForEach-Object {
        $a = $_ | Get-NetFirewallAddressFilter; $p = $_ | Get-NetFirewallPortFilter
        'KURAL: {0} | {1} | port {2} | uzak {3}' -f $_.DisplayName, $_.Action, ($p.LocalPort -join ','), ($a.RemoteAddress -join ',')
    }
    if ($ok) { 'TAMAM' } else { 'EKSIK' }
}
catch { "HATA: $($_.Exception.Message)" }
finally { Stop-Transcript | Out-Null }
