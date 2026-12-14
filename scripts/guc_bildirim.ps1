# LocalAgent guc bildirimi: oturum acik kullanicinin masaustunde, pencere acmadan calisir.
#  - 2 sn'de bir strata_agent'a (127.0.0.1:11436) nabiz yollar: bosta sure + ekran kilidi.
#    Ajan bundan "makine kullaniliyor mu" kararini verir.
#  - Sunucu bosta kapatma istediginde ve makine kullaniliyorsa geri sayimli bir pencere
#    gosterir; "Kapatmayi iptal et" ile kapatma iptal edilir. Makine kullanilmiyorsa
#    pencere hic cikmaz ve ajan sessizce kapatir.
# Baslatma: guc_bildirim.vbs (oturum acilisinda zamanlanmis gorev; install_guc_yonetimi.ps1 kurar).
$ErrorActionPreference = 'Continue'

$mutex = New-Object System.Threading.Mutex($false, 'Local\LocalAgentGucBildirim')
if (-not $mutex.WaitOne(0)) { exit 0 }      # zaten calisiyor

Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class GucBosta {
    [StructLayout(LayoutKind.Sequential)]
    struct LASTINPUTINFO { public uint cbSize; public uint dwTime; }
    [DllImport("user32.dll")]
    static extern bool GetLastInputInfo(ref LASTINPUTINFO plii);
    public static double Saniye() {
        LASTINPUTINFO i = new LASTINPUTINFO();
        i.cbSize = (uint)Marshal.SizeOf(i);
        if (!GetLastInputInfo(ref i)) return -1;
        return unchecked((uint)Environment.TickCount - i.dwTime) / 1000.0;
    }
    [DllImport("user32.dll", SetLastError = true)]
    static extern IntPtr OpenInputDesktop(uint dwFlags, bool fInherit, uint dwDesiredAccess);
    [DllImport("user32.dll")]
    static extern bool SwitchDesktop(IntPtr hDesktop);
    [DllImport("user32.dll")]
    static extern bool CloseDesktop(IntPtr hDesktop);
    // Ekran kilitliyken giris masaustu Winlogon'dur: oturum ona gecemez.
    public static bool Kilitli() {
        IntPtr d = OpenInputDesktop(0, false, 0x0100);   // DESKTOP_SWITCHDESKTOP
        if (d == IntPtr.Zero) return true;
        bool ok = SwitchDesktop(d);
        CloseDesktop(d);
        return !ok;
    }
}
'@

Add-Type -Path (Join-Path $PSScriptRoot 'guc_pencere.cs') -ReferencedAssemblies System.Windows.Forms, System.Drawing
[GucPencere]::DpiAyarla()
[System.Windows.Forms.Application]::EnableVisualStyles()

$root      = Split-Path -Parent $PSScriptRoot
$tokenFile = Join-Path $root 'data\.strata_agent_token'
$base      = if ($env:GUC_AJAN_URL) { $env:GUC_AJAN_URL } else { 'http://127.0.0.1:11436' }
$script:dismissedAt = $null                 # "Kapansin" denen geri sayimin kimligi (at)
$script:form = $null

function Get-Token {
    try { (Get-Content -Raw -LiteralPath $tokenFile).Trim() } catch { '' }
}

function Invoke-Ajan([string]$method, [string]$path, $body) {
    $h = @{ 'X-Strata-Token' = (Get-Token) }
    $p = @{ Method = $method; Uri = "$base$path"; Headers = $h; TimeoutSec = 3; UseBasicParsing = $true }
    if ($null -ne $body) { $p.Body = ($body | ConvertTo-Json -Compress); $p.ContentType = 'application/json' }
    try { Invoke-RestMethod @p } catch { $null }
}

function Test-Kilitli { [GucBosta]::Kilitli() }

function Close-Pencere {
    if ($script:form) { $f = $script:form; $script:form = $null; $f.Close() }   # Close() modeless formu dispose eder
}

function Show-Pencere {
    if ($script:form) { return }
    $f = New-Object GucPencere
    $f.Add_Iptal({
        Invoke-Ajan 'POST' '/power/cancel' @{ reason = 'user' } | Out-Null
        Close-Pencere
    })
    $f.Add_Kapansin({
        $script:dismissedAt = $script:pendingAt
        Close-Pencere
    })
    # Alt+F4 vb. ile kapatilirsa "Kapansin" sayilir (kapatma iptal edilmez).
    $f.Add_FormClosed({ if ($script:form) { $script:dismissedAt = $script:pendingAt; $script:form = $null } })
    $script:form = $f
    $f.Show()
    $f.Activate()
}

function Update-Durum {
    $body = @{ idle_s = [math]::Round([GucBosta]::Saniye(), 1); locked = (Test-Kilitli); user = $env:USERNAME }
    $st = Invoke-Ajan 'POST' '/power/session' $body
    if (-not $st -or $st.state -ne 'pending' -or -not $st.notify) { Close-Pencere; return }
    $script:pendingAt = $st.at
    if ($script:dismissedAt -eq $st.at) { return }
    Show-Pencere
    $script:form.KalanAyarla([int]$st.remaining_s)
}

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 2000
$timer.Add_Tick({ try { Update-Durum } catch { } })
$timer.Start()
try { Update-Durum } catch { }
[System.Windows.Forms.Application]::Run()
