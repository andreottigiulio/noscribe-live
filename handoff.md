# Handoff — noScribe Live

Ultimo aggiornamento: 2026-12-01 20:25

Trascrizione realtime locale con UI minimale. Motore = stack di noScribe (Whisper via
faster-whisper / CTranslate2). Audio da periferica virtuale (VB-Audio CABLE Output,
la stessa usata da ShareX) oppure da audio di sistema (WASAPI loopback). Traduzione
opzionale frase-per-frase: offline con NLLB-200 (CTranslate2) o cloud con DeepL.

## Stato

v1 completa e testata su questa macchina (Windows 10 x64, Q6600 senza AVX, 4 GB RAM,
nessuna GPU, nessun dispositivo audio). Pronta per distribuzione su altri PC.
Traduzione: DeepL testato con mock HTTP e integrato nella UI; NLLB locale testato
con modello reale (EN→IT, DE→IT) su questa CPU.

## Struttura

| Percorso | Contenuto |
|---|---|
| `app/main.py` | UI Tkinter, thread UI/worker, sessioni, export, installazione/rimozione modello locale |
| `app/export.py` | builder puri SRT/WebVTT/testo con tempi (cue `start`/`end`/`text`/`translation`) |
| `app/engine.py` | wrapper faster-whisper, rilevamento CUDA/VRAM/RAM/core, modello consigliato, fallback compute |
| `app/audio.py` | input WASAPI via sounddevice + audio di sistema (loopback via `soundcard`), auto-selezione virtual cable, resample 16 kHz |
| `app/streaming.py` | Segmenter VAD a energia (pre-roll 0.25s, silenzio 0.55s, max 12s) |
| `app/config.py` | path, HF_HOME, config.json (impostazioni salvate) |
| `app/translate.py` | `DeepLTranslator`, `LocalTranslator` (NLLB CT2 int8 offline), mappe lingua, download/rimozione/dimensione modello locale |
| `app/diag.py` | diagnostica hardware/audio/modelli/traduzione locale |
| `setup.ps1` / `setup.cmd` | bootstrap: Python portatile, pip deps, VC++ runtime, CUDA se GPU, predownload modello (`-TranslateLocal` per NLLB) |
| `build.ps1` / `build.cmd` / `clean.cmd` | packaging in `dist/` (sorgenti o `-Full`) e pulizia artefatti |
| `start.cmd` / `start-debug.cmd` / `diagnostica.cmd` | launcher |
| `runtime/python/` | Python 3.12.16 portabile + DLL VC++ accanto a python.exe (no admin) |
| `runtime/vcredist/` | DLL ufficiali VC++ per ridistribuzione |
| `models/` | cache HF flat (`cache_dir`): tiny 78 MB, small 486 MB, NLLB CT2 int8 647 MB |
| `devtest/` | smoke_ui.py, pipeline.py, integration.py, translate_test.py, local_translate_test.py, model_manage_test.py, export_test.py, samples/jfk.wav |

## Sorgenti audio

Due modalità selezionabili in UI (salvate in `config.json` come `source_mode`):
- `device`: periferica di input classica (virtual cable VB-Audio/VoiceMeeter, microfono). `device_index`.
- `loopback`: audio di sistema via **WASAPI loopback** con la libreria `soundcard` (solo Windows),
  `loopback_index` = id WASAPI del dispositivo di riproduzione. Nessuna cable necessaria.
Il loopback gira su un thread dedicato con capture a blocchi da 100 ms e resample a 16 kHz.

## Traduzione (opzionale)

Provider scelti in UI (`translate_provider` in `config.json`): `none`, `local`, `deepl`.
Lingua di destinazione `translate_target` (IT, EN-US, DE, FR, ES, PT-PT, NL, RU, ZH, JA).
La traduzione usa la lingua rilevata da Whisper (`Engine.transcribe` ora restituisce
`(testo, lingua)`); il traduttore è creato nel worker di avvio (non blocca la UI).

- `local`: NLLB-200 distilled 600M con CTranslate2, **device = scelta Motore** (`cuda` se
  GPU selezionata, altrimenti `cpu`). Compute type GPU: `int8_float16` → `float16` →
  `int8_float32` → `float32`; CPU: `int8` → `float32`; se la GPU fallisce (driver/VRAM,
  es. Whisper la occupa) ripiega automaticamente sulla CPU con un log; `translator.device`
  riflette il device reale e l'header sessione mostra `Locale (NLLB) · CPU|GPU`.
  Repo `JustFrederik/nllb-200-distilled-600M-ct2-int8` (tokenizer incluso nel repo),
  `snapshot_download(cache_dir=MODELS_DIR)` → layout flat come i Whisper.
  **Installazione/rimozione dalla UI**: pulsante accanto al provider (`Scarica` se assente,
  `Rimuovi` se presente con conferma `askyesno`); download in thread con dimensione in
  tempo reale (da `local_model_size()`), messaggi `model_done`/`model_failed` su `ui_q`.
  Funzioni in `translate.py`: `download_local_model()`, `remove_local_model()` (rmtree delle
  dir `models--JustFrederik--…` in layout flat e legacy `hub/`), `local_model_size()`.
  Pulsante disabilitato durante una sessione o un download. Se il modello non è in cache:
  `TranslationError` "modello NLLB non scaricato".
  Misure su questa macchina (Q6600, CPU): load ~8 s, ~0,4–0,6 s per frase; download 15 s
  (connessione locale), 647 MB su disco. Test GPU non possibile qui (nessun dispositivo CUDA).
  Licenza modello: **CC-BY-NC-4.0** (uso non commerciale).
- `deepl`: POST `/v2/translate` form-urlencoded (stdlib urllib), endpoint free
  `api-free.deepl.com` se la chiave finisce con `:fx`, altrimenti pro. Chiave da
  `config.json` (`deepl_api_key`) o env `DEEPL_API_KEY`; errore 403 = chiave non
  valida, 456 = quota esaurita. Solo il testo trascritto lascia il PC.
- Un errore di traduzione per-segmento disattiva il traduttore e mostra un avviso,
  la trascrizione continua. Header sessione: `Traduzione: <provider> → <lingua>`.

## Esportazione con tempi e sottotitoli

Pulsante **Esporta…** accanto a Salva (filedialog: SRT/VTT/TXT; default
`sottotitoli-<data>.srt` in `transcripts/`). Formato scelto dall'estensione.

- `self.cues` accumula `{start, end, text, translation}` per sessione (reset in
  `_start_worker`); `_worker` invia un `line` a 8 campi con inizio =
  `max(0, fine - durata_audio)` e fine = timestamp di fine segmento (secondi relativi
  all'inizio sessione). I primi 0,25 s di pre-roll di Whisper possono anticipare la
  prima frase.
- **Offset di sincronizzazione**: prima del salvataggio `simpledialog` chiede il tempo
  del video in cui inizia la sessione (`HH:MM:SS.mmm`, accetta `MM:SS`, secondi, virgola
  e valori negativi; `export.parse_time`). Il valore è sommato a tutti i cue: start/end
  clampati a ≥0, cue interamente prima di 0 scartati, end ≥ start. Persistito in
  `config.json` come `export_offset`; lo status mostra l'offset applicato.
- `app/export.py` (puro, senza Tk): `fmt_srt` (`HH:MM:SS,mmm`), `fmt_vtt`
  (`HH:MM:SS.mmm`), `fmt_offset` (con segno), `parse_time`, `_shift`, `build_srt`
  (blocchi numerati), `build_vtt` (header `WEBVTT`), `build_text`
  (`[inizio → fine]  testo`, traduzione indentata con `→`), `BUILDERS`,
  `build(extension, cues, offset=0.0)`; `.srt` come fallback. Traduzione presente =
  seconda riga del cue (sottotitoli bilingui). Scrittura UTF-8, errori `OSError` in
  messagebox.
- Con ffmpeg: burn-in `ffmpeg -i video.mp4 -vf subtitles=sottotitoli.srt out.mp4`;
  traccia soft senza ricodifica `ffmpeg -i video.mp4 -i sottotitoli.srt -c copy
  -c:s mov_text out.mp4` (MKV: `-c:s srt`).

## Adattamento hardware (requisito permanente)

- GPU: `float16` (fallback `int8_float16`, `int8`), `beam_size=2`; se mancano le lib CUDA → ripiego automatico su CPU con avviso.
- CPU: `int8`, thread = core fisici (psutil), funziona anche senza AVX; AVX2/AVX512 usati se presenti.
- Modello auto: GPU ≥4 GB VRAM → `large-v3-turbo`; GPU <4 GB VRAM o RAM <7.5 GB → `small`; CPU ≥8 core fisici → `medium`; altrimenti `small`.
- `setup.ps1 -Model auto` replica la stessa scelta e predownloada il modello.
- Traduzione locale (NLLB): segue la scelta Motore (CPU/GPU); su GPU usa i compute type
  float16/int8 e ripiega sulla CPU se CUDA/VRAM non sono disponibili.
- Preferenza CPU/GPU salvata in `config.json`; `auto` risolve a GPU quando disponibile.

## Build e clean

- `build.cmd` → `dist\noscribe-live-<data>.zip` con app + script + README/handoff (senza runtime/modelli/devtest).
- `build.cmd -Full` → include anche `runtime\` e `models\` (pacchetto autonomo).
- Se `runtime\` manca (o `models\` con `-Full`) il build esegue `setup.ps1` e scarica il necessario.
- `clean.cmd` → rimuove `__pycache__`, file in `logs/`, `config.json`, `dist\` (non tocca `transcripts\`).
- Il build esegue `py_compile` su `app\*.py` prima di impacchettare.

## Test (ultima esecuzione: tutti OK)

- `runtime/python/python.exe -m py_compile app/*.py devtest/*.py`
- `app/diag.py` → CPU 4/4, RAM 4 GB, GPU assente, modello `small`, tiny+small+NLLB in cache, traduzione locale "presente"
- `devtest/smoke_ui.py` → UI OK; switch provider (Nessuna/Locale), label "modello pronto (647 MB)", btn chiave disabilitato; flusso Rimuovi→Scarica con funzioni simulate (stato, label e pulsante corretti); Esporta con 0 cue → "Niente da esportare", con 2 cue fake e offset 10 s (simpledialog mock) → VTT con tempi spostati, `export_offset` salvato, status con offset
- `devtest/pipeline.py` → small int8 CPU, 11s audio in ~3,8s, lingua rilevata `en`, testo corretto
- `devtest/translate_test.py` → endpoint DeepL free/pro, form, mappe NLLB
- `devtest/local_translate_test.py` → NLLB reale: load 8,3s; EN→IT "Ciao, come stai oggi?" 0,44s; DE→IT 0,39s; richiesta `device=cuda` → fallback CPU/int8 in 9,8s e traduzione OK
- `devtest/model_manage_test.py` → rimozione reale (−647 MB) → download completo in 15,1 s → traduzione dopo reinstall OK
- `devtest/integration.py` → due sessioni (DeepL fake + Locale fake): righe trascritte, traduzioni, header `Traduzione: Locale (NLLB) · CPU → Italiano`; `app.cues` popolati (start≤end, testo) e SRT generato con `-->` e testo atteso
- `devtest/export_test.py` → formato SRT/VTT/testo: arrotondamento ms, cue tradotto su seconda riga, >1 h, estensione case-insensitive e fallback `.srt`, input vuoto; `parse_time` (secondi, `MM:SS`, `HH:MM:SS.mmm`, virgola, segno, input invalidi → `ValueError`); offset positivo/negativo, clamp a 0, cue scartati
- `setup.ps1` → parsing PowerShell OK (parametri `-Cuda -NoGpu -TranslateLocal -Model`)
- `build.ps1` → build sorgenti OK (zip 20 KB con app/script), clean OK
- `build.ps1 -Full` → OK: zip 635,6 MB (956 MB decompressi) con `runtime/`, `runtime/vcredist/` e `models/`
- loopback con id inesistente → `RuntimeError: Uscita audio non disponibile` (percorso di errore OK)

## Problemi noti / limitazioni

- Su questa macchina 0 dispositivi audio: test audio solo via FakeSource/jfk.wav.
- Loopback WASAPI non provabile qui (nessuna uscita audio); verificare su un PC con audio attivo.
- Dipendenza aggiuntiva `soundcard==0.4.6` (solo per loopback; importata in modo lazy).
- PyAV 19 impacchettato va con faster-whisper 1.2.1 solo su input numpy (l'app fa così); `av.open()` su file dà `unexpected keyword argument 'metadata_errors'`.
- Traduzione locale: `transformers==4.57.6` + `sentencepiece==0.2.3` (transformers 4.57 richiede `huggingface-hub<1.0`, installato 0.36.2; faster-whisper continua a funzionare). La 5.x esiste ma API diversa: non aggiornare senza test.
- `AutoTokenizer` su NLLB emette un warning "incorrect regex pattern" (falso positivo per Metaspace); il flag `fix_mistral_regex=True` suggerito **va in errore** su questo tokenizer → warning filtrato in `translate.py`.
- NLLB-200 è CC-BY-NC-4.0: ok per uso non commerciale.
- Niente admin richiesto: VC++ runtime è copiato accanto a python.exe.
- `ffmpeg` non è incluso nel pacchetto: i comandi del README usano un'installazione esterna.
- Bash tool: exit code 2816 spurio ricorrente (ignorare se l'output è corretto).

## Prossimi passi suggeriti

- Prova su un PC con GPU NVIDIA reale (verifica CUDA/cuDNN via `setup.cmd` + `diagnostica.cmd`).
- Prova con virtual cable attiva su PC con periferiche audio.
- Prova DeepL con chiave reale (free `:fx`) e local su PC moderno (più veloce).
- Prova l'export SRT su un video registrato in contemporanea e l'embedding con ffmpeg.
- Eventuale pannello in-app che lancia ffmpeg (burn-in o traccia soft) con un ffmpeg portatile scaricato da setup.
- Eventuale icona/packaging (es. cartella zippata pronta).

## Git

Repository **pubblico**: https://github.com/andreottigiulio/noscribe-live (branch `main`, remote `origin`).
Autenticazione: GitHub CLI portatile in `C:\Users\User\.qoder\bin\gh_dl\bin\gh.exe`
(account `andreottigiulio`, token nel keyring, protocol https).
Ignorati: `runtime/`, `models/`, `transcripts/`, `logs/`, `config.json`, `dist/`, `__pycache__/`, `*.pyc`.
Tracciati: app, script, devtest (incluso `devtest/samples/jfk.wav`), README, handoff.
Ultimo commit pubblicato: `4c58345` (handoff con hash dell'export sincronizzato; funzionalità in `e6b24df`).

## Cronologia modifiche

- 2026-11-30/12-01: setup iniziale progetto, runtime portatile, fix DLL VC++, engine/audio/streaming/UI, bootstrap, test.
- 2026-12-01: modello auto con guard RAM/VRAM, turbo su GPU, diagnostica, README, cleanup artefatti, sample in `devtest/samples/`.
- 2026-12-01: inizializzato repository git (branch `main`), esteso `.gitignore` con `__pycache__/` e `*.pyc`.
- 2026-12-01: commit iniziale e pubblicazione su https://github.com/andreottigiulio/noscribe-live.
- 2026-12-01: aggiunto `build.ps1`/`build.cmd`/`clean.cmd` (pacchetto `dist/`, opzione `-Full`), README e `.gitignore` aggiornati.
- 2026-12-01: build con bootstrap automatico: se mancano runtime o modelli esegue `setup.ps1` per scaricarli.
- 2026-12-01: aggiunta sorgente "Audio di sistema (loopback)" via WASAPI (`soundcard`), con selettore in UI e diagnostica uscite.
- 2026-12-01: traduzione opzionale: DeepL (v2 REST) e motore locale NLLB-200 CT2 int8; UI provider/lingua/chiave, `Engine.transcribe` restituisce la lingua rilevata, setup `-TranslateLocal`, requirements `transformers`/`sentencepiece`, test e README aggiornati.
- 2026-12-01: modello locale installabile/rimovibile dalla UI (`Scarica`/`Rimuovi` con conferma, download in thread con dimensione live); funzioni `download_local_model`/`remove_local_model`/`local_model_size`, test `model_manage_test.py` e smoke UI aggiornati.
- 2026-12-01: traduzione locale su CPU **o GPU** come la scelta Motore (compute `int8_float16`/`float16` su GPU, fallback automatico su CPU), header sessione con device reale, test di fallback GPU→CPU.
- 2026-12-01: export con tempi e sottotitoli: `app/export.py` (SRT/WebVTT/testo, bilingue), cue per sessione dal worker, pulsante `Esporta…`, test unitari e integration/smoke aggiornati, README con esempio ffmpeg.
- 2026-12-01: offset di sincronizzazione nell'export (dialog `HH:MM:SS.mmm`, anche `MM:SS`/secondi/negativo, persistito); README con burn-in e traccia soft ffmpeg (`mov_text`/`srt`).
