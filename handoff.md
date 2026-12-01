# Handoff — noScribe Live

Ultimo aggiornamento: 2026-12-01 17:50

Trascrizione realtime locale con UI minimale. Motore = stack di noScribe (Whisper via
faster-whisper / CTranslate2). Audio da periferica virtuale (VB-Audio CABLE Output,
la stessa usata da ShareX).

## Stato

v1 completa e testata su questa macchina (Windows 10 x64, Q6600 senza AVX, 4 GB RAM,
nessuna GPU, nessun dispositivo audio). Pronta per distribuzione su altri PC.

## Struttura

| Percorso | Contenuto |
|---|---|
| `app/main.py` | UI Tkinter, thread UI/worker, sessioni, export |
| `app/engine.py` | wrapper faster-whisper, rilevamento CUDA/VRAM/RAM/core, modello consigliato, fallback compute |
| `app/audio.py` | input WASAPI via sounddevice + audio di sistema (loopback via `soundcard`), auto-selezione virtual cable, resample 16 kHz |
| `app/streaming.py` | Segmenter VAD a energia (pre-roll 0.25s, silenzio 0.55s, max 12s) |
| `app/config.py` | path, HF_HOME, config.json (impostazioni salvate) |
| `app/diag.py` | diagnostica hardware/audio/modelli |
| `setup.ps1` / `setup.cmd` | bootstrap: Python portatile, pip deps, VC++ runtime, CUDA se GPU, predownload modello |
| `build.ps1` / `build.cmd` / `clean.cmd` | packaging in `dist/` (sorgenti o `-Full`) e pulizia artefatti |
| `start.cmd` / `start-debug.cmd` / `diagnostica.cmd` | launcher |
| `runtime/python/` | Python 3.12.16 portabile + DLL VC++ accanto a python.exe (no admin) |
| `runtime/vcredist/` | DLL ufficiali VC++ per ridistribuzione |
| `models/` | cache HF (tiny 78 MB, small 486 MB già scaricati) |
| `devtest/` | smoke_ui.py, pipeline.py, integration.py, samples/jfk.wav |

## Sorgenti audio

Due modalità selezionabili in UI (salvate in `config.json` come `source_mode`):
- `device`: periferica di input classica (virtual cable VB-Audio/VoiceMeeter, microfono). `device_index`.
- `loopback`: audio di sistema via **WASAPI loopback** con la libreria `soundcard` (solo Windows),
  `loopback_index` = id WASAPI del dispositivo di riproduzione. Nessuna cable necessaria.
Il loopback gira su un thread dedicato con capture a blocchi da 100 ms e resample a 16 kHz.

## Adattamento hardware (requisito permanente)

- GPU: `float16` (fallback `int8_float16`, `int8`), `beam_size=2`; se mancano le lib CUDA → ripiego automatico su CPU con avviso.
- CPU: `int8`, thread = core fisici (psutil), funziona anche senza AVX; AVX2/AVX512 usati se presenti.
- Modello auto: GPU ≥4 GB VRAM → `large-v3-turbo`; GPU <4 GB VRAM o RAM <7.5 GB → `small`; CPU ≥8 core fisici → `medium`; altrimenti `small`.
- `setup.ps1 -Model auto` replica la stessa scelta e predownloada il modello.
- Preferenza CPU/GPU salvata in `config.json`; `auto` risolve a GPU quando disponibile.

## Build e clean

- `build.cmd` → `dist\noscribe-live-<data>.zip` con app + script + README/handoff (senza runtime/modelli/devtest).
- `build.cmd -Full` → include anche `runtime\` e `models\` (pacchetto autonomo).
- Se `runtime\` manca (o `models\` con `-Full`) il build esegue `setup.ps1` e scarica il necessario.
- `clean.cmd` → rimuove `__pycache__`, file in `logs/`, `config.json`, `dist\` (non tocca `transcripts\`).
- Il build esegue `py_compile` su `app\*.py` prima di impacchettare.

## Test (ultima esecuzione: tutti OK)

- `runtime/python/python.exe -m py_compile app/*.py devtest/*.py`
- `app/diag.py` → CPU 4/4, RAM 4 GB, GPU assente, modello `small`, tiny+small in cache
- `devtest/smoke_ui.py` → UI OK, hint "nessuna periferica" corretto
- `devtest/pipeline.py` → small int8 CPU, 11s audio in ~3s, testo corretto
- `devtest/integration.py` → riga trascritta in UI + file sessione scritto
- `setup.ps1` → parsing PowerShell OK
- `build.ps1` → build sorgenti OK (zip 20 KB con app/script), clean OK
- `build.ps1 -Full` → OK: zip 635,6 MB (956 MB decompressi) con `runtime/`, `runtime/vcredist/` e `models/`
- smoke UI con switch modalità sorgente OK (loopback senza dispositivi → hint corretto)
- integration OK con la nuova firma audio (device + loopback kwarg)
- loopback con id inesistente → `RuntimeError: Uscita audio non disponibile` (percorso di errore OK)
- `app/diag.py` mostra anche le uscite per loopback

## Problemi noti / limitazioni

- Su questa macchina 0 dispositivi audio: test audio solo via FakeSource/jfk.wav.
- Loopback WASAPI non provabile qui (nessuna uscita audio); verificare su un PC con audio attivo.
- Dipendenza aggiuntiva `soundcard==0.4.6` (solo per loopback; importata in modo lazy).
- PyAV 19 impacchettato va con faster-whisper 1.2.1 solo su input numpy (l'app fa così); `av.open()` su file dà `unexpected keyword argument 'metadata_errors'`.
- Niente admin richiesto: VC++ runtime è copiato accanto a python.exe.
- Bash tool: exit code 2816 spurio ricorrente (ignorare se l'output è corretto).

## Prossimi passi suggeriti

- Prova su un PC con GPU NVIDIA reale (verifica CUDA/cuDNN via `setup.cmd` + `diagnostica.cmd`).
- Prova con virtual cable attiva su PC con periferiche audio.
- Eventuale icona/packaging (es. cartella zippata pronta).

## Git

Repository **pubblico**: https://github.com/andreottigiulio/noscribe-live (branch `main`, remote `origin`).
Autenticazione: GitHub CLI portatile in `C:\Users\User\.qoder\bin\gh_dl\bin\gh.exe`
(account `andreottigiulio`, token nel keyring, protocol https).
Ignorati: `runtime/`, `models/`, `transcripts/`, `logs/`, `config.json`, `__pycache__/`, `*.pyc`.
Tracciati: app, script, devtest (incluso `devtest/samples/jfk.wav`), README, handoff.

## Cronologia modifiche

- 2026-11-30/12-01: setup iniziale progetto, runtime portatile, fix DLL VC++, engine/audio/streaming/UI, bootstrap, test.
- 2026-12-01: modello auto con guard RAM/VRAM, turbo su GPU, diagnostica, README, cleanup artefatti, sample in `devtest/samples/`.
- 2026-12-01: inizializzato repository git (branch `main`), esteso `.gitignore` con `__pycache__/` e `*.pyc`.
- 2026-12-01: commit iniziale e pubblicazione su https://github.com/andreottigiulio/noscribe-live.
- 2026-12-01: aggiunto `build.ps1`/`build.cmd`/`clean.cmd` (pacchetto `dist/`, opzione `-Full`), README e `.gitignore` aggiornati.
- 2026-12-01: build con bootstrap automatico: se mancano runtime o modelli esegue `setup.ps1` per scaricarli.
- 2026-12-01: aggiunta sorgente "Audio di sistema (loopback)" via WASAPI (`soundcard`), con selettore in UI e diagnostica uscite.
