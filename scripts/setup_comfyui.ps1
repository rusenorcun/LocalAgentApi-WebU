# ComfyUI portable + custom node'lar + modeller (~76 GB; LTX-2.5 video modeli haric). Kullanim:
#   powershell -ExecutionPolicy Bypass -File scripts\setup_comfyui.ps1 [-Root C:\AI]
# Yeniden calistirmak guvenlidir: var olan arsiv/klasor/model dosyalari atlanir.
param([string]$Root = "C:\AI")
$ErrorActionPreference = "Stop"
# PS 5.1'de ilerleme cubugu cok GB'lik indirmeleri cok yavaslatir.
$ProgressPreference = 'SilentlyContinue'
try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }

# Native komutlar stderr'e yazinca (git/pip/tar ilerleme-uyari satirlari) PS 5.1,
# "Stop" altinda NativeCommandError ile betigi oldurebilir. Bu yardimci stderr'i
# metne cevirip ekrana basar; yalnizca cikis kodu 0 degilse hata firlatir.
function Run-Native {
  param([string]$Exe, [string[]]$ArgList)
  $old = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  $global:LASTEXITCODE = 0
  try {
    & $Exe @ArgList 2>&1 | ForEach-Object { "$_" | Write-Host }
    $code = $LASTEXITCODE
  } finally {
    $ErrorActionPreference = $old
  }
  if ($code -ne 0) { throw "$Exe basarisiz (cikis kodu $code)" }
}

# --- 0) Erken kontrol: indirme baslamadan once model indiricisi calisabilmeli ---
$repoRoot = Split-Path -Parent $PSScriptRoot
$venvPy = Join-Path $repoRoot ".venv\Scripts\python.exe"
$fixHint = ".venv\Scripts\python.exe -m pip install -r requirements-dev.txt"
if (-not (Test-Path $venvPy)) {
  throw "Sanal ortam bulunamadi ($venvPy). Once su komutla kurun: $fixHint (gerekirse once: python -m venv .venv)"
}
try { Run-Native $venvPy @("-c", "import huggingface_hub") }
catch { throw "huggingface_hub yuklu degil. Su komutu calistirip tekrar deneyin: $fixHint" }

$portable = Join-Path $Root "ComfyUI_windows_portable"
$py = Join-Path $portable "python_embeded\python.exe"

# --- 1) ComfyUI portable: gomulu python yoksa indir/ac (yarim kalmis acmayi da onarir) ---
if (-not (Test-Path $py)) {
  New-Item -ItemType Directory -Force $Root | Out-Null
  if (Test-Path $portable) {
    Write-Host "Uyari: $portable var ama python_embeded\python.exe yok (yarim kalmis kurulum). Arsivden yeniden acilacak; mevcut dosyalar silinmez."
  }
  $archive = Join-Path $Root "ComfyUI_windows_portable_nvidia.7z"
  if (Test-Path $archive) {
    Write-Host "Mevcut arsiv kullaniliyor: $archive"
  } else {
    $rel = Invoke-RestMethod "https://api.github.com/repos/comfyanonymous/ComfyUI/releases/latest"
    $asset = $rel.assets | Where-Object { $_.name -eq "ComfyUI_windows_portable_nvidia.7z" } | Select-Object -First 1
    if (-not $asset) { throw "Portable surum bulunamadi (release: $($rel.tag_name))" }
    $archive = Join-Path $Root $asset.name
    $part = "$archive.part"
    Write-Host "Indiriliyor: $($asset.browser_download_url)"
    Invoke-WebRequest $asset.browser_download_url -OutFile $part
    # Yalniz tam inen dosya .7z adini alir (yarim arsiv bir sonraki calistirmada kullanilmasin).
    Move-Item -Force $part $archive
  }
  $sevenZip = "C:\Program Files\7-Zip\7z.exe"
  if (Test-Path $sevenZip) { Run-Native $sevenZip @("x", $archive, "-o$Root", "-y", "-bso0", "-bsp0") }
  else { Run-Native "tar" @("-xf", $archive, "-C", $Root) }
  if (-not (Test-Path $py)) { throw "Arsiv acilamadi (python_embeded bulunamadi); 7-Zip kurun (winget install 7zip.7zip) ve tekrar deneyin. Arsiv korundu: $archive" }
  # Arsiv ancak gomulu python dogrulandiktan sonra silinir.
  Remove-Item $archive
}

# --- 2) Custom node'lar ---
$nodes = Join-Path $portable "ComfyUI\custom_nodes"
foreach ($repo in @("city96/ComfyUI-GGUF", "ltdrdata/ComfyUI-Impact-Pack", "ltdrdata/ComfyUI-Impact-Subpack")) {
  $dir = Join-Path $nodes ($repo.Split("/")[1])
  if (-not (Test-Path $dir)) { Run-Native "git" @("clone", "--depth", "1", "https://github.com/$repo.git", $dir) }
  $req = Join-Path $dir "requirements.txt"
  if (Test-Path $req) { Run-Native $py @("-s", "-m", "pip", "install", "-r", $req) }
}

# --- 3) Modeller (var olan dosyalar atlanir) ---
Write-Host "Modeller indiriliyor..."
Run-Native $venvPy @((Join-Path $PSScriptRoot "download_comfy_models.py"), "--comfy-root", (Join-Path $portable "ComfyUI"))
Write-Host "Tamam. Baslatmak icin: scripts\start_comfyui.bat"
