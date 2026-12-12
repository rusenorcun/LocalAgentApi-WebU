# Ollama'nin icindeki llama-server.exe ile qwen4'u --n-cpu-moe ayariyla baslatir.
# Ollama'yi kapatmaya gerek yok: sadece yuklu modelleri bosaltir (VRAM'i serbest birakir).
# Model dosyasi indirilmez; Ollama'nin blob'u dogrudan kullanilir.
#
# Kullanim:
#   .\scripts\bench\llama_server_baslat.ps1                 # varsayilan: NCpuMoe=22, Batch=2048, Ctx=32768 (4070 Ti SUPER icin olculdu)
#   .\scripts\bench\llama_server_baslat.ps1 -NCpuMoe 24 -Ctx 65536
# Durdurmak: bu pencerede Ctrl+C. Sonra Ollama normal calismaya devam eder.
param(
    [int]$NCpuMoe = 22,      # ilk N katmanin uzman agirliklari RAM'de kalir (toplam 41 katman). Kucuk = daha cok VRAM.
    [int]$Ctx = 32768,       # baglam uzunlugu; Ollama testindekiyle ayni tutarsan karsilastirma adil olur
    [int]$Threads = 8,       # 14700F: 8 P-cekirdek. E-cekirdekleri katmak genelde yavaslatir.
    [int]$Port = 8091,      # 8080 Docker tarafindan kullaniliyor
    [string]$Model = "qwen4",
    [int]$Batch = 2048,     # prompt isleme batch boyutu (-b/-ub); buyuk = hizli prompt, daha cok VRAM
    [string]$Draft = "",    # MTP dosyasi (orn. C:\AI\gguf\qwen4\mtp-Qwen4-35B-A3B-Q8_0.gguf); bos = spekulatif kapali
    [int]$DraftMax = 3      # her adimda tahmin edilecek token sayisi
)
$ErrorActionPreference = "Stop"
$server = Join-Path $env:LOCALAPPDATA "Programs\Ollama\lib\ollama\llama-server.exe"
# CUDA backend'i alt klasorde: yuklenmezse sunucu sessizce SADECE CPU ile calisir
$cudaDir = Join-Path $env:LOCALAPPDATA "Programs\Ollama\lib\ollama\cuda_v13"
$env:PATH = "$cudaDir;$env:PATH"
$env:GGML_BACKEND_PATH = Join-Path $cudaDir "ggml-cuda.dll"

# Ollama manifestinden model blob'unu bul
$tag = "latest"; $name = $Model
if ($Model -match ":") { $name, $tag = $Model.Split(":", 2) }
$modelsDir = if ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { Join-Path $HOME ".ollama\models" }
$manifest = Get-Content (Join-Path $modelsDir "manifests\registry.ollama.ai\library\$name\$tag") -Raw | ConvertFrom-Json
$digest = ($manifest.layers | Where-Object mediaType -eq "application/vnd.ollama.image.model").digest
$blob = Join-Path $modelsDir ("blobs\" + $digest.Replace(":", "-"))

# Ollama'daki yuklu modelleri bosalt (VRAM bos olmali)
$loaded = ollama ps | Select-Object -Skip 1 | ForEach-Object { ($_ -split "\s+")[0] } | Where-Object { $_ }
foreach ($m in $loaded) { Write-Host "Ollama'dan bosaltiliyor: $m"; ollama stop $m }
Start-Sleep -Seconds 2

Write-Host "llama-server: n-cpu-moe=$NCpuMoe ctx=$Ctx threads=$Threads port=$Port"
Write-Host "Model: $blob"
$spec = @()
if ($Draft) {
    Write-Host "MTP: $Draft (draft-max=$DraftMax)"
    $spec = @("--spec-type", "draft-mtp", "-md", $Draft, "-ngld", "999", "--spec-draft-n-max", $DraftMax)
}
& $server -m $blob --jinja -ngl 999 --n-cpu-moe $NCpuMoe -c $Ctx -fa on `
    -t $Threads -b $Batch -ub $Batch --port $Port --host 127.0.0.1 --no-webui @spec
