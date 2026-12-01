param(
    [Parameter(Position = 0)]
    [ValidateSet("build", "clean")]
    [string]$Action = "build",
    [switch]$Full,
    [string]$Model = "",
    [string]$OutDir = "dist"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$py = Join-Path $root "runtime\python\python.exe"

function Clear-Pycache {
    Get-ChildItem -Path $root -Recurse -Directory -Filter "__pycache__" -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notlike (Join-Path $root $OutDir) + "*" } |
        Remove-Item -Recurse -Force
}

function Invoke-Clean {
    Clear-Pycache
    if (Test-Path "logs") {
        Get-ChildItem "logs" -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
    }
    if (Test-Path "config.json") {
        Remove-Item "config.json" -Force
    }
    if (Test-Path $OutDir) {
        Remove-Item $OutDir -Recurse -Force
    }
    Write-Host "Pulizia completata (log, config.json, __pycache__, $OutDir)."
}

function Invoke-Setup {
    Write-Host "==> Eseguo setup.ps1 (download Python portatile, dipendenze, runtime VC++, modello) ..."
    if ($Model) {
        & (Join-Path $root "setup.ps1") -Model $Model
    } else {
        & (Join-Path $root "setup.ps1")
    }
    if ($LASTEXITCODE -ne 0) {
        throw "setup.ps1 fallito"
    }
}

function Ensure-Runtime {
    if (Test-Path $py) {
        return
    }
    Invoke-Setup
    if (-not (Test-Path $py)) {
        throw "Runtime ancora assente dopo setup.ps1"
    }
}

function Ensure-Models {
    $cache = Join-Path $root "models"
    if (Get-ChildItem $cache -Recurse -Directory -Filter "models--*" -ErrorAction SilentlyContinue | Select-Object -First 1) {
        return
    }
    Invoke-Setup
    if (-not (Get-ChildItem $cache -Recurse -Directory -Filter "models--*" -ErrorAction SilentlyContinue | Select-Object -First 1)) {
        throw "Nessun modello scaricato dopo setup.ps1"
    }
}

function Invoke-Build {
    Ensure-Runtime
    if ($Full) {
        Ensure-Models
    }

    Write-Host "==> Controllo sintassi ..."
    $sources = Get-ChildItem "app\*.py" | ForEach-Object { $_.FullName }
    & $py -m py_compile $sources
    if ($LASTEXITCODE -ne 0) {
        throw "py_compile fallito"
    }

    Clear-Pycache
    $stamp = Get-Date -Format "yyyyMMdd-HHmm"
    $stage = Join-Path $OutDir ".stage"
    if (Test-Path $OutDir) {
        Remove-Item $OutDir -Recurse -Force
    }
    New-Item -ItemType Directory -Force $stage | Out-Null

    $items = @(
        "app", "vendor", "requirements.txt", "requirements-gpu.txt",
        "setup.ps1", "setup.cmd", "start.cmd", "start-debug.cmd", "diagnostica.cmd",
        "README.md", "handoff.md"
    )
    if ($Full) {
        $items += @("runtime", "models")
    }

    foreach ($item in $items) {
        if (-not (Test-Path $item)) {
            throw "File o cartella mancante: $item"
        }
        Copy-Item $item -Destination $stage -Recurse -Force
    }

    $zipBase = Join-Path $OutDir ("noscribe-live-" + $stamp)
    & $py -c "import shutil,sys; shutil.make_archive(sys.argv[1], 'zip', sys.argv[2])" $zipBase $stage
    if ($LASTEXITCODE -ne 0) {
        throw "Creazione archivio fallita"
    }
    Remove-Item $stage -Recurse -Force

    $zip = "$zipBase.zip"
    $info = Get-Item $zip
    $size = if ($info.Length -ge 1MB) { "{0:N1} MB" -f ($info.Length / 1MB) } else { "{0:N0} KB" -f ($info.Length / 1KB) }
    Write-Host ""
    Write-Host "Build completata: $zip ($size)"
    if (-not $Full) {
        Write-Host "  Pacchetto sorgenti: sul PC di destinazione avvia start.cmd (setup al primo avvio)."
    } else {
        Write-Host "  Pacchetto autonomo: runtime e modelli inclusi."
    }
}

switch ($Action) {
    "clean" { Invoke-Clean }
    "build" { Invoke-Build }
}
