param(
    [switch]$Cuda,
    [switch]$NoGpu,
    [switch]$TranslateLocal,
    [switch]$Ffmpeg,
    [string]$Model = "auto"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$pyUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/20261124/cpython-3.12.16%2B20261124-x86_64-pc-windows-msvc-install_only.tar.gz"

function Download-File([string]$Url, [string]$OutFile) {
    $folder = Split-Path -Parent $OutFile
    if ($folder -and -not (Test-Path $folder)) { New-Item -ItemType Directory -Force $folder | Out-Null }
    $wget = Get-Command wget -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($wget) {
        Write-Host "==> Scarico con wget: $Url"
        & $wget.Source -c -q --tries=3 --timeout=30 -O $OutFile $Url
        if ($LASTEXITCODE -eq 0 -and (Test-Path $OutFile) -and (Get-Item $OutFile).Length -gt 0) { return }
        Write-Host "wget non riuscito (codice $LASTEXITCODE), provo curl ..."
        if (Test-Path $OutFile) { Remove-Item $OutFile -Force }
    }
    $curl = Get-Command curl.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($curl) {
        Write-Host "==> Scarico con curl: $Url"
        & $curl.Source -L -sS -C - --retry 3 --retry-delay 2 --connect-timeout 30 -o $OutFile $Url
        if ($LASTEXITCODE -eq 0 -and (Test-Path $OutFile) -and (Get-Item $OutFile).Length -gt 0) { return }
        Write-Host "curl non riuscito (codice $LASTEXITCODE), provo PowerShell ..."
        if (Test-Path $OutFile) { Remove-Item $OutFile -Force }
    }
    Write-Host "==> Scarico con PowerShell: $Url"
    $ProgressPreference = "SilentlyContinue"
    Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing
    if (-not (Test-Path $OutFile) -or (Get-Item $OutFile).Length -eq 0) { throw "download fallito: $Url" }
}

if (-not (Test-Path "runtime\python\python.exe")) {
    Write-Host "==> Scarico Python portatile 3.12 ..."
    New-Item -ItemType Directory -Force "runtime" | Out-Null
    Download-File $pyUrl "runtime\python.tar.gz"
    tar -xzf "runtime\python.tar.gz" -C "runtime"
    Remove-Item "runtime\python.tar.gz"
}

# Runtime Visual C++ portabile (necessario a CTranslate2, nessuna installazione di sistema)
$vcNeeded = @("msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "concrt140.dll",
              "msvcp140_atomic_wait.dll", "msvcp140_codecvt_ids.dll",
              "vcruntime140.dll", "vcruntime140_1.dll", "vcruntime140_threads.dll")
$sys32 = Join-Path $env:SystemRoot "System32"
$systemMissing = @($vcNeeded | Where-Object { -not (Test-Path (Join-Path $sys32 $_)) })
if ($systemMissing.Count -eq 0) {
    $vcVer = (Get-Item (Join-Path $sys32 "msvcp140.dll")).VersionInfo.FileVersion
    Write-Host "==> Runtime VC++ di sistema presente ($vcVer): nessun download necessario."
} else {
    Write-Host ("==> Runtime VC++ di sistema incompleto ({0}): uso copie portabili ..." -f ($systemMissing -join ", "))
    $vendor = Join-Path $root "vendor\vcredist"
    $legacy = Join-Path $root "runtime\vcredist"
    $stillMissing = @()
    foreach ($dll in $vcNeeded) {
        $dst = Join-Path $root ("runtime\python\" + $dll)
        if (-not (Test-Path $dst)) {
            foreach ($srcDir in @($vendor, $legacy)) {
                $src = Join-Path $srcDir $dll
                if (Test-Path $src) { Copy-Item $src $dst; break }
            }
        }
        if (-not (Test-Path $dst)) { $stillMissing += $dll }
    }
    if ($stillMissing.Count -gt 0) {
        throw ("Runtime VC++ mancante e non disponibile in vendor\vcredist: {0}. Installa 'Visual C++ Redistributable 2015-2022 x64'." -f ($stillMissing -join ", "))
    }
    Write-Host "==> Copie portabili VC++ installate accanto a python.exe."
}

$py = Join-Path $root "runtime\python\python.exe"
$env:PYTHONPATH = (Join-Path $root "app")
Write-Host "==> Installo dipendenze base ..."
& $py -m pip install --upgrade pip --no-warn-script-location --disable-pip-version-check | Out-Null
if ($LASTEXITCODE -ne 0) { throw "aggiornamento pip fallito" }
& $py -m pip install --no-warn-script-location --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "installazione dipendenze fallita (requirements.txt)" }

$hasNvidia = $null -ne (Get-Command nvidia-smi -ErrorAction SilentlyContinue)
if ($Cuda -and -not $hasNvidia) {
    Write-Host "==> ATTENZIONE: -Cuda richiesto ma nvidia-smi non trovato (driver NVIDIA assente?)."
}
$gpuReady = $hasNvidia -and -not $NoGpu
if ($gpuReady) {
    Write-Host "==> GPU NVIDIA rilevata: installo librerie CUDA/cuDNN ..."
    & $py -m pip install --no-warn-script-location --disable-pip-version-check -r requirements-gpu.txt
    if ($LASTEXITCODE -ne 0) { throw "installazione librerie CUDA fallita (requirements-gpu.txt)" }
} else {
    Write-Host "==> Nessuna GPU NVIDIA utilizzabile: modalita CPU."
}

$repoMap = @{
    "tiny"           = "Systran/faster-whisper-tiny"
    "base"           = "Systran/faster-whisper-base"
    "small"          = "Systran/faster-whisper-small"
    "medium"         = "Systran/faster-whisper-medium"
    "large-v3"       = "Systran/faster-whisper-large-v3"
    "large-v3-turbo" = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
}
if ($Model -eq "auto") {
    $Model = "small"
    if ($gpuReady) {
        $vram = 0
        try { $vram = [int](& nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits | Select-Object -First 1) } catch {}
        if ($vram -ge 4096 -or $vram -eq 0) { $Model = "large-v3-turbo" }
    }
}
if (-not $repoMap.ContainsKey($Model)) {
    throw "Modello non valido: $Model (usa: $($repoMap.Keys -join ', ') oppure auto)"
}

Write-Host "==> Scarico il modello Whisper '$Model' ($($repoMap[$Model])) ..."
$modelsDir = Join-Path $root "models"
$env:HF_HOME = $modelsDir
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
& $py -c "import hf_download; from huggingface_hub import snapshot_download; snapshot_download('$($repoMap[$Model])', cache_dir=r'$modelsDir')"
if ($LASTEXITCODE -ne 0) { throw "download del modello Whisper '$Model' fallito" }

if ($TranslateLocal) {
    Write-Host "==> Scarico il modello di traduzione locale NLLB-200 (CT2 int8, ~640 MB) ..."
    & $py -c "import hf_download; from huggingface_hub import snapshot_download; snapshot_download('JustFrederik/nllb-200-distilled-600M-ct2-int8', cache_dir=r'$modelsDir')"
    if ($LASTEXITCODE -ne 0) { throw "download del modello NLLB fallito" }
}

if ($Ffmpeg) {
    Write-Host "==> Scarico ffmpeg portatile (~150 MB) in tools\ffmpeg ..."
    & $py -c "import ffmpeg; ffmpeg.download_ffmpeg()"
    if ($LASTEXITCODE -ne 0) { throw "download di ffmpeg fallito" }
}

Write-Host ""
Write-Host "Installazione completata."
Write-Host ("  GPU: {0}" -f $(if ($gpuReady) { "librerie CUDA installate" } else { "non configurata (solo CPU)" }))
Write-Host "  Modello: $Model"
Write-Host ("  Traduzione locale: {0}" -f $(if ($TranslateLocal) { "NLLB scaricato" } else { "non scaricata (setup.ps1 -TranslateLocal)" }))
Write-Host ("  ffmpeg portatile: {0}" -f $(if ($Ffmpeg) { "scaricato in tools\ffmpeg" } else { "non scaricato (setup.ps1 -Ffmpeg o pulsante Video…)" }))
Write-Host "  Avvia con start.cmd; diagnostica con diagnostica.cmd"
