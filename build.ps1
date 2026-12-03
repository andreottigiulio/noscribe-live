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

function Publish-Launcher($Stage) {
    $script:exeBuilt = $false
    $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    if (-not (Test-Path $csc)) {
        $csc = Join-Path $env:WINDIR "Microsoft.NET\Framework\v4.0.30319\csc.exe"
    }
    $src = Join-Path $root "launcher\launcher.cs"
    if (-not (Test-Path $csc) -or -not (Test-Path $src)) {
        Write-Host "==> noScribeLive.exe non creato (csc.exe .NET Framework assente): avvio con start.cmd."
        return
    }
    Write-Host "==> Creo l'eseguibile di avvio noScribeLive.exe ..."
    & $csc /nologo /target:winexe /optimize+ /codepage:65001 /r:System.Windows.Forms.dll /r:System.Drawing.dll "/out:$Stage\noScribeLive.exe" $src
    if ($LASTEXITCODE -ne 0) {
        throw "compilazione di noScribeLive.exe fallita"
    }
    $script:exeBuilt = $true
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

    # gli script dev (setup.cmd, start-debug.cmd, diagnostica.cmd) e handoff.md restano
    # nel repo ma non nello zip: sull'PC di destinazione serve solo l'exe, start.cmd
    # (fallback dell'updater) e setup.ps1 (bootstrap del primo avvio)
    $items = @(
        "app", "launcher", "vendor", "requirements.txt", "requirements-gpu.txt",
        "setup.ps1", "start.cmd", "README.md", "timeline.md"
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

    Publish-Launcher $stage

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
    if ($script:exeBuilt) {
        Write-Host "  Avvio sul PC di destinazione: noScribeLive.exe (oppure start.cmd)."
    } else {
        Write-Host "  Avvio sul PC di destinazione: start.cmd."
    }
    if (-not $Full) {
        Write-Host "  Pacchetto sorgenti: il primo avvio scarica runtime, dipendenze e modello."
    } else {
        Write-Host "  Pacchetto autonomo: runtime e modelli inclusi."
    }
}

switch ($Action) {
    "clean" { Invoke-Clean }
    "build" { Invoke-Build }
}
