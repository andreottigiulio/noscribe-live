param(
    [switch]$Cuda,
    [switch]$NoGpu,
    [switch]$TranslateLocal,
    [switch]$Ffmpeg,
    [string]$Model = "auto",
    [switch]$Plan,
    [switch]$Gui
)

$ErrorActionPreference = "Stop"
if ($Gui) {
    try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
}
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$pyUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/20261124/cpython-3.12.16%2B20261124-x86_64-pc-windows-msvc-install_only.tar.gz"

$pyBytes = [long](48MB)
$depsBytes = [long](220MB)
$cudaBytes = [long](1200MB)
$nllbBytes = [long](650MB)
$ffmpegBytes = [long](160MB)
$modelSizes = @{
    "tiny"           = [long](80MB)
    "base"           = [long](150MB)
    "small"          = [long](500MB)
    "medium"         = [long](1550MB)
    "large-v3"       = [long](3100MB)
    "large-v3-turbo" = [long](1650MB)
}
$repoMap = @{
    "tiny"           = "Systran/faster-whisper-tiny"
    "base"           = "Systran/faster-whisper-base"
    "small"          = "Systran/faster-whisper-small"
    "medium"         = "Systran/faster-whisper-medium"
    "large-v3"       = "Systran/faster-whisper-large-v3"
    "large-v3-turbo" = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
}

function Emit([string]$Line) {
    [Console]::Out.WriteLine($Line)
    [Console]::Out.Flush()
}

function Size-Label([long]$Bytes) {
    if ($Bytes -ge 1GB) { return ("{0:N1} GB" -f ($Bytes / 1GB)) }
    return ("{0:N0} MB" -f ($Bytes / 1MB))
}

function Test-RepoReady([string]$Path) {
    if (-not (Test-Path $Path)) { return $false }
    if (Get-ChildItem $Path -Recurse -File -Filter "*.incomplete" -ErrorAction SilentlyContinue |
            Select-Object -First 1) {
        return $false
    }
    return (Test-Path (Join-Path $Path "refs\main")) -or (Test-Path (Join-Path $Path "snapshots"))
}

trap {
    $message = $_.Exception.Message
    if ($Gui) { Emit ("@@ERROR|" + ($message -replace "[\r\n]+", " ")) }
    Write-Host "ERRORE: $message" -ForegroundColor Red
    exit 1
}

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

function Invoke-Pip([string[]]$PipArgs, [string]$Label) {
    $fullArgs = @("-m", "pip") + $PipArgs + @("--no-warn-script-location", "--disable-pip-version-check", "--progress-bar", "off")
    if ($Gui) {
        $outLog = Join-Path $env:TEMP "noscribe-pip.out.log"
        $errLog = Join-Path $env:TEMP "noscribe-pip.err.log"
        Remove-Item $outLog, $errLog -Force -ErrorAction SilentlyContinue
        $p = Start-Process -FilePath $py -ArgumentList $fullArgs -WorkingDirectory $root -NoNewWindow -Wait -PassThru -RedirectStandardOutput $outLog -RedirectStandardError $errLog
        if ($p.ExitCode -ne 0) {
            $detail = ""
            if (Test-Path $errLog) { $detail = ((Get-Content $errLog -Tail 8) -join " ") }
            if (-not $detail -and (Test-Path $outLog)) { $detail = ((Get-Content $outLog -Tail 8) -join " ") }
            throw ("{0} non riuscito (codice {1}). {2}" -f $Label, $p.ExitCode, $detail)
        }
    } else {
        & $py @fullArgs
        if ($LASTEXITCODE -ne 0) {
            throw ("{0} non riuscito (codice {1})." -f $Label, $LASTEXITCODE)
        }
    }
}

function Invoke-Snapshot([string]$Repo) {
    $scriptPath = Join-Path $env:TEMP ("noscribe-dl-" + [guid]::NewGuid().ToString("N") + ".py")
    $scriptText = "import hf_download`r`nfrom huggingface_hub import snapshot_download`r`nsnapshot_download(r'$Repo', cache_dir=r'$modelsDir')`r`n"
    Set-Content -Path $scriptPath -Value $scriptText -Encoding ASCII
    $code = 0
    $detail = ""
    if ($Gui) {
        $outLog = Join-Path $env:TEMP "noscribe-download.out.log"
        $errLog = Join-Path $env:TEMP "noscribe-download.err.log"
        Remove-Item $outLog, $errLog -Force -ErrorAction SilentlyContinue
        $p = Start-Process -FilePath $py -ArgumentList @($scriptPath) -WorkingDirectory $root -NoNewWindow -Wait -PassThru -RedirectStandardOutput $outLog -RedirectStandardError $errLog
        $code = $p.ExitCode
        if ($code -ne 0) {
            if (Test-Path $errLog) { $detail = ((Get-Content $errLog -Tail 8) -join " ") }
            if (-not $detail -and (Test-Path $outLog)) { $detail = ((Get-Content $outLog -Tail 8) -join " ") }
        }
    } else {
        & $py $scriptPath
        $code = $LASTEXITCODE
    }
    Remove-Item $scriptPath -Force -ErrorAction SilentlyContinue
    if ($code -ne 0) {
        throw ("download di '$Repo' fallito (codice $code). " + $detail)
    }
}

$hasNvidia = $null -ne (Get-Command nvidia-smi -ErrorAction SilentlyContinue)
if ($Cuda -and -not $hasNvidia) {
    Write-Host "==> ATTENZIONE: -Cuda richiesto ma nvidia-smi non trovato (driver NVIDIA assente?)."
}
$gpuReady = $hasNvidia -and -not $NoGpu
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

$repoDir = "models\models--" + ($repoMap[$Model] -replace "/", "--")
$nllbDir = "models\models--JustFrederik--nllb-200-distilled-600M-ct2-int8"
$modelsDir = Join-Path $root "models"
$pythonPath = "runtime\python\python.exe"

if ($Plan) {
    if (-not (Test-Path $pythonPath)) {
        Emit ("@@PLAN|Python portatile 3.12|" + $pyBytes.ToString([System.Globalization.CultureInfo]::InvariantCulture))
    }
    Emit ("@@PLAN|Dipendenze Python|" + $depsBytes.ToString([System.Globalization.CultureInfo]::InvariantCulture))
    if ($gpuReady) {
        Emit ("@@PLAN|Librerie CUDA/cuDNN|" + $cudaBytes.ToString([System.Globalization.CultureInfo]::InvariantCulture))
    }
    if (-not (Test-RepoReady $repoDir)) {
        Emit ("@@PLAN|Modello Whisper " + $Model + "|" + $modelSizes[$Model].ToString([System.Globalization.CultureInfo]::InvariantCulture))
    }
    if ($TranslateLocal -and -not (Test-RepoReady $nllbDir)) {
        Emit ("@@PLAN|Modello di traduzione NLLB|" + $nllbBytes.ToString([System.Globalization.CultureInfo]::InvariantCulture))
    }
    if ($Ffmpeg -and -not (Test-Path "tools\ffmpeg\ffmpeg.exe")) {
        Emit ("@@PLAN|ffmpeg portatile|" + $ffmpegBytes.ToString([System.Globalization.CultureInfo]::InvariantCulture))
    }
    exit 0
}

$steps = @()
if (-not (Test-Path $pythonPath)) { $steps += "runtime" }
$steps += "deps"
if ($gpuReady) { $steps += "cuda" }
$steps += "model"
if ($TranslateLocal) { $steps += "nllb" }
if ($Ffmpeg) { $steps += "ffmpeg" }
$script:stepIndex = 0
$script:stepTotal = $steps.Count
if ($Gui) { Emit ("@@COUNT|" + $script:stepTotal) }

function Start-Step([string]$Id, [string]$Path, [long]$Expected, [string]$Message) {
    $script:stepIndex++
    if ($Gui) {
        $bytes = $Expected.ToString([System.Globalization.CultureInfo]::InvariantCulture)
        Emit ("@@STEP|" + $script:stepIndex + "|" + $script:stepTotal + "|" + $Id + "|" + $Path + "|" + $bytes + "|" + $Message)
    }
    Write-Host "==> $Message"
}

if (-not (Test-Path $pythonPath)) {
    Start-Step "runtime" "runtime\python.tar.gz" $pyBytes ("Scarico Python portatile 3.12 (circa " + (Size-Label $pyBytes) + ")")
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

$py = Join-Path $root $pythonPath
$env:PYTHONPATH = (Join-Path $root "app")

Start-Step "deps" "" 0 ("Installo dipendenze Python (fino a circa " + (Size-Label $depsBytes) + ")")
Invoke-Pip @("install", "--upgrade", "pip") "aggiornamento pip"
Invoke-Pip @("install", "-r", "requirements.txt") "installazione dipendenze"

if ($gpuReady) {
    Start-Step "cuda" "" 0 ("Installo librerie CUDA/cuDNN (circa " + (Size-Label $cudaBytes) + ")")
    Invoke-Pip @("install", "-r", "requirements-gpu.txt") "installazione librerie CUDA"
} else {
    Write-Host "==> Nessuna GPU NVIDIA utilizzabile: modalita CPU."
}

$env:HF_HOME = $modelsDir
$env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
Start-Step "model" $repoDir $modelSizes[$Model] ("Scarico il modello Whisper '" + $Model + "' (circa " + (Size-Label $modelSizes[$Model]) + ")")
Invoke-Snapshot $repoMap[$Model]

if ($TranslateLocal) {
    Start-Step "nllb" $nllbDir $nllbBytes ("Scarico il modello di traduzione locale NLLB-200 (circa " + (Size-Label $nllbBytes) + ")")
    Invoke-Snapshot "JustFrederik/nllb-200-distilled-600M-ct2-int8"
}

if ($Ffmpeg) {
    Start-Step "ffmpeg" "tools\ffmpeg" $ffmpegBytes ("Scarico ffmpeg portatile (circa " + (Size-Label $ffmpegBytes) + ")")
    $ffmpegScript = Join-Path $env:TEMP ("noscribe-ffmpeg-" + [guid]::NewGuid().ToString("N") + ".py")
    Set-Content -Path $ffmpegScript -Value "import ffmpeg`r`nffmpeg.download_ffmpeg()`r`n" -Encoding ASCII
    if ($Gui) {
        $outLog = Join-Path $env:TEMP "noscribe-ffmpeg.out.log"
        $errLog = Join-Path $env:TEMP "noscribe-ffmpeg.err.log"
        Remove-Item $outLog, $errLog -Force -ErrorAction SilentlyContinue
        $p = Start-Process -FilePath $py -ArgumentList @($ffmpegScript) -WorkingDirectory $root -NoNewWindow -Wait -PassThru -RedirectStandardOutput $outLog -RedirectStandardError $errLog
        $ffmpegCode = $p.ExitCode
        $ffmpegDetail = ""
        if ($ffmpegCode -ne 0 -and (Test-Path $errLog)) { $ffmpegDetail = ((Get-Content $errLog -Tail 8) -join " ") }
        if ($ffmpegCode -ne 0) { throw ("download di ffmpeg fallito (codice $ffmpegCode). " + $ffmpegDetail) }
    } else {
        & $py $ffmpegScript
        if ($LASTEXITCODE -ne 0) { throw "download di ffmpeg fallito" }
    }
    Remove-Item $ffmpegScript -Force -ErrorAction SilentlyContinue
}

if (Test-Path ".setup-failed") { Remove-Item ".setup-failed" -Force -ErrorAction SilentlyContinue }
if ($Gui) { Emit "@@DONE|Installazione completata" }
Write-Host ""
Write-Host "Installazione completata."
Write-Host ("  GPU: {0}" -f $(if ($gpuReady) { "librerie CUDA installate" } else { "non configurata (solo CPU)" }))
Write-Host "  Modello: $Model"
Write-Host ("  Traduzione locale: {0}" -f $(if ($TranslateLocal) { "NLLB scaricato" } else { "non scaricata (setup.ps1 -TranslateLocal)" }))
Write-Host ("  ffmpeg portatile: {0}" -f $(if ($Ffmpeg) { "scaricato in tools\ffmpeg" } else { "non scaricato (setup.ps1 -Ffmpeg o pulsante Video…)" }))
Write-Host "  Avvia con start.cmd; diagnostica con diagnostica.cmd"
