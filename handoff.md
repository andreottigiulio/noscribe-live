# Handoff — noScribe Live

Ultimo aggiornamento: 2026-12-07 20:55 (v1.0.27 rilasciata)

Trascrizione realtime e su file locali con UI minimale. Motore = stack di noScribe (Whisper via
faster-whisper / CTranslate2). Audio da periferica virtuale (VB-Audio CABLE Output,
la stessa usata da ShareX) oppure da audio di sistema (WASAPI loopback o DirectShow via
ffmpeg/`virtual-audio-capturer`). Traduzione
opzionale frase-per-frase: offline con NLLB-200 (CTranslate2) o cloud con DeepL.

## Stato

v1 completa e testata su questa macchina (Windows 10 x64, Q6600 senza AVX, 4 GB RAM,
nessuna GPU, nessun dispositivo audio). Pronta per distribuzione su altri PC.
Traduzione: DeepL testato con mock HTTP e integrato nella UI; NLLB locale testato
con modello reale (EN→IT, DE→IT) su questa CPU.
Distribuzione: clone + `build.cmd` (bootstrap automatico) e release con zip leggero che
al primo avvio si scarica runtime, dipendenze e modello; il pacchetto include
**`noScribeLive.exe`** (launcher C# compilato da `build.ps1`, alternativa al doppio clic
su `start.cmd`); runtime VC++ controllato prima sul sistema, poi copie portabili da
`vendor\vcredist`. Pannello **Video…** con ffmpeg portatile scaricato su richiesta
(burn-in o traccia soft).
Release **v1.0.10** pubblicata su GitHub: fix dell'aggiornamento in-app (issue #3), che non
riceveva root/stage/PID e non riusciva né a copiare i file né a riavviare l'app.
Release **v1.0.11** pubblicata su GitHub (`noscribe-live-20261202-2329.zip`, 694 KB):
- issue #4 (stuttering/ripetizioni): `Segmenter` non duplica più il blocco che rileva
  l'inizio del parlato (erano 100 ms di audio ripetuti all'inizio di ogni chunk, visibili
  anche nell'OGG: 12 blocchi duplicati nella sessione allegata) e non riporta nel chunk
  successivo audio già emesso; prompt ridotto a 120 caratteri e non usato sotto 1 s;
  `collapse_repeats` elimina i loop di parole consecutive. Verificato sulla sessione
  dell'issue: 12 → 0 blocchi duplicati, 0 sovrapposizioni tra chunk.
- UI: slider **Opacità testo** (30–100%) nella finestra principale, sincronizzato con
  Ctrl+rotella e col menu dell'overlay; valore salvato in `overlay_alpha`.
- Sessione su disco opzionale: caselle **Salva log testo** (`save_session_text`) e
  **Salva audio OGG 128 kbps** (`save_session_audio`), entrambe **spente di default**
  (scelta esplicita dell'utente, salvata in `config.json`); `OggRecorder` usa libopus
  a 128 kbps.
- updater: il riavvio senza `noScribeLive.exe` ora usa
  `start "" /D "%ROOT%" cmd /c start.cmd`; prima `start "" start.cmd` (START su un file
  .cmd) lasciava una finestra cmd aperta al prompt dopo il riavvio.
Release **v1.0.12** pubblicata su GitHub (`noscribe-live-20261203-0009.zip`, 700 KB):
diagnostica dei campioni per stadio, per capire dove si perdono parti di parlato.
L'utente segnala che lo stuttering è sparito ma "mancano totalmente parti di discorso". Aggiunta la **diagnostica dei campioni** per
stadio (cattura loopback → VAD → motore → OGG), con riepilogo in `logs/app.log` e file
opzionale `logs/audio-<data>.txt` (casella **Log audio**, `save_audio_diag`, default off):
serve a stabilire se la perdita è nella cattura (`persi_driver`/`buchi`) o nel filtro
voce/segmenter (`vad -`, `pre`, `coda`).
Nota ambiente: il PC di sviluppo **non ha scheda audio**, quindi i contatori della
cattura reale si possono leggere solo sulla macchina dell'utente (con il cavo virtuale);
in locale la diagnostica è validata con `FakeSource`/probe sintetici.
Release **v1.0.13** pubblicata su GitHub (`noscribe-live-20261203-0049.zip`, 704 KB):
rilevamento dei **blocchi ripetuti**. Il nuovo
commento della issue #4 allega due OGG da microfono in cui l'audio (e quindi il testo) è
un unico blocco da 100 ms ripetuto in loop (autocorrelazione 0,95 a 0,100 s; la sessione
loopback del 21:40 invece è pulita, 0 duplicati). Aggiunti i contatori `capture_repeats`/
`capture_repeat_samples` (stesso blocco consecutivo in cattura) e `feed_repeats` (stesso
chunk all'ingresso del motore), mostrati come `ripetuti` nella diagnostica, più un avviso
in UI dopo 5 blocchi identici: la prossima sessione dice se il loop nasce dal
dispositivo/driver o a valle.
Release **v1.0.14** pubblicata su GitHub (`noscribe-live-20261203-0057.zip`, 702 KB):
più priorità alla cattura audio — motore con un core riservato su CPU, thread di cattura
(callback PortAudio e loop del loopback) a priorità HIGHEST, `OMP_WAIT_POLICY=PASSIVE`;
nessun effetto su GPU.
**v1.0.15** pubblicata su GitHub (`noscribe-live-20261203-0134.zip`, 724.942 byte,
https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.15) — fix dello stallo
parole + alternativa DirectShow:
l'utente segnala che dopo 30–60 s mancano parole/parti di parole (salti non silenziosi,
fedeli nell'OGG). Causa probabile: il ring WASAPI di `soundcard` era grande **100 ms**
(uguale al blocksize) e andava in overflow quando il thread Python si fermava, con
`data discontinuity` e campioni scartati. Ora il loopback alloca un **ring da 1 s** e
continua a consegnare blocchi da 100 ms (stessi contatori/identità). In più è stata
implementata la terza sorgente **Audio di sistema (DirectShow)** (`app/dshow.py`): elenco
dispositivi con `ffmpeg -list_devices true -f dshow -i dummy` (sezione audio), cattura da
`ffmpeg -f dshow -i audio="…" -ac 1 -ar 16000 -f s16le pipe:1` con buffer DirectShow/
`rtbufsize` da 64 MB e lettura a blocchi da 100 ms in un thread dedicato; ffmpeg viene
scaricato su richiesta come per l'export. `source_mode=dshow`, `dshow_device` in
`config.json`; test `devtest/dshow_test.py` (parse, guess, cattura con processo simulato,
errore di avvio, stop idempotente) e integrazione con ffmpeg reale OK, audio fallback,
smoke UI e integration OK.
**v1.0.16** pubblicata su GitHub (`noscribe-live-20261203-0146.zip`, 728.557 byte,
https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.16) —
DirectShow: avviso visibile e installazione guidata:
l'avviso sotto il selettore non è più grigio/invisibile: con lista vuota diventa ambra
grassetto (`HintWarn.TLabel`). In modalità DirectShow con lista vuota l'app propone un
dialogo: se ffmpeg manca propone di scaricarlo, poi altrimenti propone il download e
l'installazione di **screen-capture-recorder v0.13.3** (installer di 58.130.654 byte,
URL GitHub pinnato, verificato con SHA-256 `263e1bfd…`), eseguito elevated (UAC) in
modalità silenziosa Inno (`/SILENT /SUPPRESSMSGBOXES /NORESTART`); al termine rileva
`virtual-audio-capturer`, lo annota nel log e chiede il riavvio dell'app
(`_restart_app`: `noScribeLive.exe` oppure `pythonw app/main.py`). Nessun download parte
senza conferma esplicita; il prompt compare al cambio sorgente e su **Ricarica** (non
all'avvio). `APP_VERSION` = 1.0.16.
**v1.0.17** — DirectShow: filtro 64-bit, causa visibile e stop ai prompt ripetuti:
l'utente segnala che dopo l'installazione l'app continua a dire «nessun dispositivo audio
directshow rilevato» e a proporre download/installazione a ogni Ricarica. Causa trovata:
il setup vendor registra i filtri solo con il regsvr32 **32-bit** (Inno in modalità 32-bit,
`{pf}` → Program Files (x86)) e il ffmpeg 64-bit dell'app non può vedere
`virtual-audio-capturer`. Ora `run_installer` genera un `.cmd` ed esegue **un solo**
comando elevato (un solo UAC) che dopo `setup /SILENT` re-registra `audio_sniffer.dll`
con il regsvr32 32-bit e `audio_sniffer-x64.dll` con quello 64-bit, provando
`%ProgramFiles(x86)%` e `%ProgramFiles%` (`install_script`, `filter_dlls`). Inoltre
`list_devices` conserva la riga di ffmpeg che spiega la lista vuota (`last_list_error`),
mostrata nel hint ambra (es. «Could not enumerate audio only devices»). L'installazione
viene proposta **una volta sola** (`scrcap_attempted` in `config.json`): se il dispositivo
resta assente compare un avviso informativo con i controlli (uscita audio attiva, riavvio,
loopback come alternativa) e il download non viene riproposto a ogni Ricarica; il flag si
azzera da solo quando un dispositivo DirectShow viene trovato. `APP_VERSION` = 1.0.17.
Release **v1.0.17** pubblicata su GitHub (`noscribe-live-20261203-0158.zip`, 731.291 byte,
https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.17).
**v1.0.18** — DirectShow: esito dell'installazione verificabile e riparazione:
l'utente segnala che il hint mostra come motivo «error opening input file dummy» (errore
atteso dell'input fittizio di `-list_devices`) e che il filtro resta assente. Ora
`list_error_text` ignora le righe su `dummy`/`Immediate exit` e preferisce «Could not
enumerate audio only devices»; `list_output_tail` annota nel log le ultime righe ffmpeg.
Lo script elevato esce con **3** se il setup termina ma le DLL `audio_sniffer` non sono in
Program Files/(x86) (tipico con antivirus che blocca l'installer) e con **4** se `regsvr32`
fallisce, così l'app distingue i casi con messaggi dedicati. Quando le DLL esistono ma
`virtual-audio-capturer` non è elencato, **Ricarica** propone `register_filters` (sola
registrazione 32/64 bit, un UAC) e riporta l'esito (0/3/4); `filter_dlls()` viene annotato
dopo il setup. `APP_VERSION` = 1.0.18.
Release **v1.0.18** pubblicata su GitHub (`noscribe-live-20261203-0222.zip`, 734.065 byte,
https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.18).
Release **v1.0.20** pubblicata su GitHub (`noscribe-live-20261203-1539.zip`, tag `v1.0.20`) —
**Isola voce** (MDX-Net via onnxruntime) e via il vecchio
"Filtro voce":
- L'utente chiarisce che per "filtro voce" intende togliere musica/rumori e lasciare solo la
  voce. Il vecchio filtro era Silero VAD con soglia in UI: scarta i pezzi di **sola** musica o
  rumore, ma non può rimuovere la musica **sovrapposta** alla voce → rimosso (casella + slider
  Soglia, chiavi `vad_filter`/`vad_threshold`, `speech_only` in `app/media.py`). Resta il
  **VAD interno di faster-whisper** (`vad_filter=True` di default) che pulisce silenzio/musica
  pura. Diagnostica: contatori `vad_*` sostituiti da `engine_in` (identità
  `seg_out = worker_short + engine_in`).
- Al posto dell'opzione arriva la casella **Isola voce** (riga *Opacità testo*, **spenta di
  default**, chiave `voice_isolation`): separazione sorgenti **MDX-Net** con
  `UVR-MDX-NET-Voc_FT` via onnxruntime — alla trascrizione e all'eventuale OGG arriva solo la
  voce. Implementazione in `app/voice_isolator.py`: STFT/ISTFT numpy equivalenti a torch
  (hann periodico, center=True), algoritmo di UVR (`demix` overlap 0) ricalcato esattamente:
  finestre da 261120 campioni a 44,1 kHz, passo 253440, media della cucitura tra finestre,
  primi 3 bin azzerati, compensazione 1.021; ingresso/uscita 16 kHz mono con antialias FIR
  (511 campioni) prima del decampamento; sessione ONNX condivisa tra istanze; flushing della
  coda alla stop (l'ultima finestra parziale viene comunque trascritta).
- Modello: `models/mdx/UVR-MDX-NET-Voc_FT.onnx` (~64 MB), download lazy alla spunta della
  casella (dialogo di conferma + percentuale in status bar) con verifica SHA256
  (`534b2070…ce111`, 66.762.490 byte), da
  https://huggingface.co/aaatmy/uvr-mdx-net-onnx/resolve/main/UVR-MDX-NET-Voc_FT.onnx
  (licenza MIT; crediti: kuielab/Woosung Choi per l'architettura MDX-Net, Anjok07/aufr33 per
  UVR). Se il modello manca all'avvio sessione si trascrive senza isolamento con avviso.
- Prestazioni misurate su questo PC (i7-5820K, solo CPU): **RTF ≈ 0,62x** (tempo reale con
  margine), soppressione musica sintetica **60,6 dB**, retention voce (correlazione) **0,997**,
  uscita streaming **identica al blocco unico** (errore 0). Su GPU (onnxruntime-gpu) andrebbe
  ancora più veloce ma il runtime portabile è CPU-only: si usa CUDA solo se il provider è
  disponibile. I primi ~6 s di sessione non producono output (riempimento finestra) e il
  ritardo compare in coda come gli altri carichi.
- Test: nuovo `devtest/voice_isolator_test.py` (roundtrip STFT/ISTFT, streaming vs blocco,
  qualità, RTF); `integration` aggiunto di una **sessione con isolamento attivo** (riga
  trascritta dal flush di coda); smoke_ui/media/engine_flags/file_mode/perf/export/
  download/segmenter tutti OK; rimossi gli scratch `devtest/uvr_*_ref.py`.
- UI: casella **Isola voce** in `row2c`, download dedicato con messaggi
  `voice_model_progress`/`voice_model_done` nella pompa UI; `_transcribe_feed` estratto da
  `_worker` (stesso comportamento, riusato anche per il flush).
- **Comportamento noto di Whisper** (segnalato dall'utente, NON è un bug dell'app): la voce del
  menu **Lingua** viene passata a faster-whisper come lingua di **decodifica**
  (`app/engine.py`, `kwargs["language"]`), quindi con Lingua=`Italiano` e parlato inglese il
  modello **traduce da sé** anche con Traduzione=`Nessuna`. Decisione dell'utente: comportamento
  invariato, solo documentazione (README: punto 4 dell'uso + bullet *Il testo arriva nella lingua
  sbagliata*). `Auto` rimane l'unico modo per avere il testo nella lingua originale.

**v1.0.27 (RILASCIATA 2026-12-07 20:55 — `noscribe-live-20261207-2051.zip`, 770.144 byte, 46 file, tag `v1.0.27` oggetto `70dbbba` su commit `e2f4edc`, sha256 `f07e3ae58ee851c0a51e62b3dc25741f1350445b39efd207b1854c802cb76cd8` riverificato ridownloadando l'asset, release https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.27)** — **il volume di riproduzione non decide più se l'audio arriva al motore, e ogni sessione ha il suo registro**. Lamentela dell'utente: «ho cercato di trascrivere un pezzo, l'audio è arrivato al motore 10 secondi su 3 minuti. non ha trascritto una ceppa. devi farmi una modalità tipo log con le statistiche da inviarti».
- **Diagnosi dal suo `logs/app.log`** (sessione 19:48:09→19:49:45, large-v3 · cuda, loopback nativo):
  `95.8s catturati 95.6s (956 blocchi) · buchi 0 · persi dal driver 0 · segmenter out 22.8s
  (pre 69.4s) · al motore 22.8s · motore 12 chunk (6 senza testo)`. **La cattura è perfetta**: i
  70 s li butta il `Segmenter` nel ramo `seg_drop_pre`. Nelle altre tre sessioni della stessa sera:
  `pre 59,8` su 82,7 e `pre 60,7` su 90,2. Il `preanalysis` misurava sullo stesso audio `voiced 82-88%`,
  quindi i due moduli erano in disaccordo sul medesimo segnale.
- **Causa (`app/streaming.py`)**: la soglia di voce era `thr = min(max_thr, max(min_thr, noise*3))`
  con `noise = 0.97*noise + 0.03*min(rms, max_thr)` aggiornata **solo mentre è fuori dalla voce**, cioè
  sui blocchi che ha già giudicato silenzio. Su materiale continuo il `noise` sale al livello del
  materiale stesso, `noise*3` si schianta sul tetto 0,05 e la porta — che chiede `speech_hits >= 2`,
  due blocchi da 100 ms consecutivi sopra 0,05 — non si riapre più. **Dipendeva dal volume di
  Windows**, non dall'audio: sotto ~0,05 rms di blocco il flusso veniva cancellato intero.
- **Fix**: `noise` = **10° percentile** e `loud` = **90° percentile** della finestra scorrevole di 30 s
  di **tutti** i blocchi (`floor_window_s`), soglia = `noise + range_fraction*(loud-noise)` con
  `range_fraction` **0,35**, sempre stretta tra `min_threshold` (il silenzio vero resta silenzio) e
  `max_threshold`. Ricalcolo ogni ~1 s (10 blocchi), costo ~2.500 confronti al secondo.
- **Rete di sicurezza**: se la soglia resta chiusa per `idle_flush_s` (**20 s**) **e il segnale c'è**
  (`noise >= min_threshold/2`) il buffer viene mandato al motore (`seg_out`, `seg_chunks`, nuovi
  `seg_idle_flush`/`seg_idle_flush_samples`) invece di essere buttato: il VAD del motore sbaglia meno
  di una soglia sul livello. Il silenzio puro non la innesca (`noise` sotto la metà di 0,0035).
- **Identità dei contatori preservata**: `capture_samples = seg_out + seg_drop_pre + seg_drop_tail +
  seg_drop_short`, con `seg_out` che ora include i secondi salvati dalla rete (verificato nel test).
- **Numeri (stesso segnale simulato, 120 s, pause da 60 ms come `gap_p50=0.06` misurato sul suo PC)**:
  rms **0,004/0,01/0,02/0,03/0,04/0,05/0,08/0,15 → 99/99/99/99/99/95/100/100%** al motore **prima
  erano 25% sotto 0,05**; 0 s passati dalla rete di sicurezza (è la soglia che apre, non il forcing);
  **silenzio 120 s → 0 chunk, 0 flush**; **tono continuo senza dinamica → 4 flush, 80 s su 90 passati**
  (prima andavano persi).
- **Registro per sessione (`app/session_log.py`, nuovo)**: ogni Avvia apre
  `logs\sessione-<timbro>.log` (stesso timbro di `transcripts\sessione-<timbro>.*`) e ci scrive **i
  messaggi di tutti i moduli** (aggancio al logger root: `app`, `engine`, `wasapi`, `preanalysis`,
  `faster_whisper`), con intestazione (versione, OS, core/RAM/GPU, modello, sorgente, tagli, opzioni,
  traduzione) e pie' di pagina (durata, righe, secondi al segmenter/scartati/al motore, tempi per
  stadio, avvisi ancora aperti). `SessionLogHandler.emit` non solleva mai: un registro rotto non ferma
  la trascrizione, e `_begin_session_log` segnala **`registro spento`** se la cartella non si può
  scrivere. `prune()` tiene **20** registri. Il resoconto in finestra nomina il file
  (`· registro completo: logs\sessione-….log`), `_quit()` e `_finish_file_ui()` lo chiudono, e il
  `finally` del worker lo chiude **dopo** la riga `diag audio:` così il riepilogo c'è sempre.
- **`redact()`** prima di scrivere: i percorsi con ≥2 cartelle diventano `…\nome.ext` (niente
  `C:\Users\<utente>\…`) e le chiavi spariscono (`auth_key=`, `api key`, `token`, `secret`,
  `Authorization: …` → tutto il resto della riga, `DeepL-Auth-Key`/`Bearer`, uuid `…:fx`, `ghp_…`).
- **Tempi per stadio sempre raccolti**: `self.perf = Perf()` nasce con la sessione (prima esisteva solo
  col pannello **Prestazioni** aperto, ~1 µs a chiamata), `_open_perf` **riusa** il contatore della
  sessione (`self.perf = self.perf or Perf()`) e `_close_perf` lo azzera **solo** a sessione ferma —
  prima aprire il pannello a metà sessione cancellava i numeri già misurati.
- **`app/audio_diag.py`**: due campi nuovi `seg_idle_flush` / `seg_idle_flush_samples` (**devono**
  essere in `FIELDS`, `add()` non crea chiavi al volo), `summary()` aggiunge
  `· soglia chiusa per X s, mandati al motore lo stesso`, `line()` la colonna
  `%d silenzio_forzato`, e `quiet()` per il conteggio in secondi.
- **Test**: nuovo `devtest/session_log_test.py` (**11 casi**, App vera, `config.LOGS_DIR` puntato a
  `devtest/out/logs-test` + pulizia a fine corsa via `atexit`): intestazione, messaggi degli altri
  moduli nello stesso file, **privacy** (`Paperino`/chiavi/token assenti, `auth_key=••••` presente,
  nome file conservato), pie' di pagina coi conteggi e i tempi per stadio, chiusura idempotente e
  **handler staccato** (una riga dopo non finisce nel file vecchio), seconda sessione su file nuovo,
  resoconto che nomina il registro, cartella bloccata → `session_log` in `_problems` e nessun handler
  agganciato, rotazione a 20, `redact()` da sola, contatori sempre attivi col pannello chiuso.
  `devtest/segmenter_test.py` **+4 casi**: scansione di 8 livelli (assert ≥85% passato, chunk ≤6,3 s,
  identità dei contatori), silenzio 120 s → 0 chunk e 0 flush, tono continuo → flush di sicurezza,
  stesso materiale a 0,2×/1×/3×. Suite **25/25 rc=0** 20:39-20:49 (`segmenter_test` · `session_log_test`
  · `tooltip_test` · `problems_test` · `refine_test` · `smoke_ui` · `integration` · `pipeline` ·
  `profile_live_test` · `preanalysis_test` · `export_test` · `file_mode_test` · `translate_test` ·
  `stdio_test` · `audio_fallback_test` · `dshow_test` · `wave_test` · `volume_level_test` ·
  `resample_test` · `media_test` · `perf_test` · `tray_test` · `update_test` · `engine_flags_test` ·
  `voice_isolator_test`), config reale intatto (30 chiavi, `deepl`, `auto_profile` vero, coda `436:fx`).
- **Documentato**: README (**Novità v1.0.27** + sezione **Il registro di ogni sessione**, con l'esempio
  del file e la nota che 20 registri restano e che è il file da allegare alle segnalazioni) e
  `timeline.md` v1.0.27.
- **Rilascio**: HEAD `e2f4edc` (albero pulito, già spinto) → `dist\noscribe-live-20261207-2051.zip`
  (770.144 byte, **46 file**, `app/session_log.py` presente, `main`/`streaming`/`session_log`/
  `audio_diag`/`update` nel zip **identici a HEAD**) → `zip_scan` **SCAN OK** → tag `v1.0.27`
  (`70dbbba`) → release id **472806633** + asset id **847118907** (`--http1.1`, 201, `uploaded`) →
  ridownload sha256 **identico** e `zip_scan` **SCAN OK** anche sul file scaricato;
  `GET /releases/latest` senza token → `v1.0.27`.
- **Caveat da dire all'utente**: la correzione è misurata su materiale **simulato** (stesso livello e
  stesse pause del suo log), non sul suo brano; e ora il motore vede **più** audio, quindi su un PC
  senza GPU la coda può crescere (il `RITARDO` in barra lo dice). Il prossimo passo naturale è il
  pulsante **Diagnostica…** (fascicolo + issue GitHub) che era già stato concordato.

**v1.0.26 (RILASCIATA 2026-12-06 19:27 — `noscribe-live-20261206-1926.zip`, 762.719 byte, 45 file, tag `v1.0.26` oggetto `c10f611` su commit `d177d12`, sha256 `57f78c7c8c2edb33d75a3563936033f1d1d28e1d6fda30d22da1f2d13bcb1301` riverificato ridownloadando l'asset, release https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.26)** — **i controlli si spiegano da soli**. Richiesta dell'utente: «aggiungimi i palloncini di help come una volta: se vado col mouse su un flag e mi fermo dovrebbe apparire un palloncino che dice cosa fa quel controllo».
- **`app/tooltip.py` (nuovo, Tkinter puro, nessuna dipendenza)**: `ToolTip(widget, testo)` lega
  `<Enter>` (parte un `after` da **420 ms**), `<Leave>`, `ButtonPress` e rotella (piu` `<Button-4/5>`
  per il Linux) → il palloncino compare vicino al puntatore e sparisce appena il mouse si muove o si
  clicca; `Toplevel` `overrideredirect` + `topmost`, cornice `#d0b054` su fondo `#fffbe6`,
  `wraplength` **340 px**, `_place()` **tiene il palloncino dentro lo schermo** (a destra se non c'e'
  spazio si ribalta sopra il puntatore). `_visible` garantisce **un palloncino alla volta**;
  `attach(widget, testo)` registra in `_tips`, `tip_for(widget)` lo ride, `hide_all()` va chiamato
  prima di chiudere la finestra (una `Toplevel` orfana resterebbe come rettangolino grigio).
- **Testo vivo**: se `text` e' una `callable` viene chiamato a ogni comparsa, cosi' **Avvia/Ferma**
  spiega sempre quello che il pulsante fa *adesso* (Avvia: motore, lingua, traduzione, salvataggi;
  Ferma: chiusura in anticipo, testo e audio gia' salvati, poi rifinitura).
- **`App._attach_help()` (`app/main.py`, in coda a `_build_ui`)**: **39 agganci** dichiarati come
  lista `(widget, testo)` — sorgente, dispositivo, **Ricarica**, modello, lingua, **CPU/GPU**,
  **Modelli…**, **Aggiorna**, **Blocchi**, **Pausa**, **Profilo auto**, **Rifinisci alla fine**,
  **Opacità testo**, **Salva log testo**, **Salva audio**, **Log audio**, **Isola voce**,
  **Livella voce**, traduzione, lingua di destinazione, **Chiave API…**, **Scarica**, **Rimuovi**,
  **File…**, **Annulla**, **Rifinisci**, **Copia**, **Salva**, **Pulisci**, **Esporta…**, **Video…**,
  **In primo piano**, **Testo sovrapposto**, **Prestazioni**, **Chiudi in tray**, la **riga di stato**
  (dice che li restano gli avvisi aperti e il `RITARDO`) e la riga di suggerimento. I testi sono
  ripresi dal README (una riga ciascuno, con i valori di default e i costi).
- Per agganciarli è stato necessario **dare un nome ai widget anonimi** (`self.on_top_check`,
  `self.overlay_check`, `self.perf_check`, `self.tray_check`, `self.engine_lbl_widget`,
  `self.session_lbl_widget`) e registrare tutto in `self._help_widgets`; `_quit()` chiama
  `tooltip_mod.hide_all()` e **annulla il pump** (`after_cancel(self._pump_after)`, ora memorizzato),
  perche' un `after` in volo su una finestra distrutta solleva `TclError`.
- **Funziona gia' sui controlli spenti**: il palloncino e' legato al mouse, non allo stato del
  controllo, quindi e' leggibile *durante* una sessione — il momento in cui serve sapere perche' una
  casella e' grigia e quando si sblocca.
- **Durate leggibili negli avvisi** (`_dur_text(secs)` in `app/main.py`, usato da `capture_stall` e
  `engine_stall`): `< 90 s` → «42 s», `< 5400 s` → «**3,5 min**», oltre → «1 h 5 min». Il decimale e'
  calcolato a mano (`secs // 60`, `(secs % 60) * 10 // 60`) perche' `%.1f` a 3599 s stampa «60.0 min»:
  cosi' i minuti restano leggibili con la virgola italiana e la soglia dell'ora scatta **prima** dei
  60 minuti.
- **Bug reale trovato dal test**: `capture_stall` **partiva a riposo**. `_cap_last_t` vale `0.0` fin
  che non arriva un campione, quindi con `self.state = "running"` senza un filo vivo (il caso testato,
  ma anche un `state` incoerente dopo un errore) l'avviso usciva come
  «Nessun campione dalla sorgente da **1796577674 s**». Ora la guardia
  `if self.worker is None or not self._cap_last_t: return` (main.py:2376) **non dichiara stalli senza
  un filo e un campione reale**; `problems_test` ha il caso 12b che lo verifica.
- **Test `devtest/tooltip_test.py` (nuovo, 15 casi, App vera)**: 39 palloncini agganciati e **copertura
  di tutti i controlli della finestra** (ogni `ttk` figlio di `root` e' agganciato o e' il genitore di
  un agganciato), testi senza percorsi ne' chiavi, ritardo di 420 ms e posizione dentro lo schermo,
  chiusura su `Leave`/clic, due passaggi rapidi senza sovrapposizioni, **uno solo alla volta**, testo
  dinamico su Avvia/Ferma, palloncini attivi **con i controlli bloccati**, riga di stato con il suo
  aiuto, **battito vivo con il palloncino aperto** (10 giri), `hide_all()` senza orfani, uscita pulita
  (`after_cancel(self._pump_after)` + palloncini chiusi, verificato sul sorgente di `_quit`).
- **Documentato**: README **Novità v1.0.26** + sezione **Aiuto sui controlli (palloncini)** (con
  l'elenco dei controlli coperti), `timeline.md` v1.0.26 (palloncini + durate).
- **Rilascio**: HEAD `d177d12` → `build.ps1` → `dist\noscribe-live-20261206-1926.zip` (762.719 byte,
  **45 file**, `app/tooltip.py` presente, `app/main.py`/`app/tooltip.py`/`app/update.py` nel zip
  **identici a HEAD**) → `zip_scan` **SCAN OK** → tag `v1.0.26` (`c10f611`) spinto → release
  id 471430191 + asset id 842060800 (`--http1.1`, `201`, stato `uploaded` al primo colpo) →
  ridownload: sha256 `57f78c7c…1301` **identico**, `zip_scan` sul file scaricato **SCAN OK**.
- **Limite dei test dei palloncini**: `Enter`/`Leave` sintetici lavorano sul **puntatore reale**
  (`winfo_pointerx/y`), quindi `tooltip_test` **non va eseguito insieme** ad altri test che aprono una
  finestra (con due app Tk aperte il caso «Leave -> palloncino chiuso» ha fallito una volta e passa
  da solo). La suite resta **in fila**.
- **Da verificare sul suo PC dopo l'installazione**: mouse fermo su **Profilo auto**, su un controllo
  grigio **durante** una sessione, su **Avvia/Ferma**; e che chiudendo l'app non resti nessun
  rettangolino sullo schermo (`hide_all()` in `_quit`).

**v1.0.25 (RILASCIATA 2026-12-06 17:48 — `noscribe-live-20261206-1748.zip`, 755.777 byte, 44 file, tag `v1.0.25` oggetto `740c404` su commit `1dc19ee`, sha256 `5b1f27a5bffb0ea418c0c740a968c58422c35639411b782260b2b704107a6493` riverificato ridownloadando l'asset, release https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.25)** — **il live non insegue più il prompt, il tetto lo decide la prova fino a 12 s, e nessun guaio resta silenzioso**. Lamentela dell'utente: «da file quasi perfetto, in live PESSIMO» su `Nekron (feat. Bigg Jus).mp4` (213 s):
- **Causa numero uno: il prompt di contenuto sul filo.** `app/main.py` `_transcribe_feed` passava
  le ultime 120 battute del blocco precedente come `initial_prompt`. Su un brano cantato il motore
  ripeteva la frase: blocchi 12-24 s e 24-36 s → entrambi «I'm gonna be a great guy.» con audio
  pieno (rms 0,13-0,15, quindi parole vere buttate via). Con il prompt **0/10 blocchi vuoti**, senza
  **2/10** e testo diverso blocco per blocco — il prompt inventava dove non c'era nulla. È l'anti-pattern
  documentato di Whisper (prompt di contenuto → loop), non un difetto dell'app.
- **Rimosso**: `PROMPT_CHARS`, `PROMPT_MIN_DURATION`, `trim_prompt`, `self.prompt_tail` da
  `app/main.py`; il parametro `prompt` (morto) da `Engine.transcribe`/`transcribe_file` in
  `app/engine.py`. Brano intero, riferimento = percorso file: **6 s 28,2% → 40,3%**,
  **12 s 40,9% → 54,4%**. Parlato (`devtest/samples/jfk.wav`, 11 s): 4 s **77,3% → 86,4%**,
  6 s 90,9% invariato — togliere il prompt non costa nulla sul parlato.
- **Causa numero due: il tetto dei blocchi**, che sul cantato denso vale più di 6 s (senza prompt:
  4 s 30,6% · 6 s 40,3% · 8 s 37,4% · 12 s 54,4%). `app/preanalysis.py`: `CAPS` **(4, 6, 8, 12)**
  e `TRIAL_S` **24 → 36 s**, perché con 24 s il 12 s produce 2 blocchi < `MIN_BLOCKS` 3 e la prova
  **rientrava senza decidere** (misurato con `devtest/out/trial_12.py`: con la lista vecchia resta
  6 s; con 12 s in lista sceglie 12, `cambiato True`, punteggi 4 s 9 blocchi/4 vuoti, 12 s 3/1).
- **`auto_profile` acceso di default** (`app/config.py`): sul parlato il tetto dell'utente resta
  quello scelto, quindi la casella non tocca niente; è il cantato che ne guadagna.
- **Isolatore voce saltato sulla sessione *musica*** (`self.iso_bypass`, `app/main.py`): prima
  compariva solo l'avviso, ora il blocco va al motore com'è (56,6% e 25/48 vuoti con MDX-Net contro
  61,7% senza). La casella **non** viene modificata e vale dalla sessione successiva.
- **`Blocchi` arriva a 20 s e il profilo non abbassa il tuo tetto** (`SEGMENT_CHOICES` +
  `App._apply_profile`/`_start_trial`): se il tetto dell'utente e' sopra la proposta dell'auto,
  `segment_seconds` diventa `None` (riga «tetto tuo») e la prova col motore non parte proprio,
  perche' con 36 s di finestra il 20 s avrebbe 1 blocco su `MIN_BLOCKS` 3 e la prova lo porterebbe
  giu' per sbaglio. Su Nekron e' la scelta che vale piu' punti: 20 s 71,8% contro 54,4% di 12 s.
- **Replica su un altro tratto** (`… small 60 153 --sweep=6,12,20 --var=np:prompt=0`, riferimento
  proprio 286 parole, `devtest/out/nekron_slice.log`): 6 s 15,0% con prompt → **29,7%** senza ·
  12 s 32,5% → **25,9%** · 20 s 28,3% → **38,8%**. Quindi togliere il prompt è una vittoria su
  2 tetti su 3 su entrambi i tratti, ma **il 12 s non replica**: sulla media dei due tratti
  6 s 35,0% · 12 s 40,2% · **20 s 55,3%**. Il 20 s è l'unico tetto che vince in entrambe, e resta
  fuori dall'auto per la finestra di prova: allargarla a 60 s costerebbe ~180 s di CPU all'inizio
  della sessione e regalerebbe 20 s di ritardo. **Da rivedere con un secondo brano**, non con la
  testa di questo.
- **Curva completa dei tetti, senza prompt** (brano intero, riferimento = file): 4 s 30,6% ·
  6 s 40,3% · 8 s 37,4% · **12 s 54,4%** · 15 s 42,1% · **20 s 71,8%** (352 parole contro 340 del
  file; `devtest/out/nekron_big.log`, rieseguito dopo la rimozione del prompt e il 12 s riprodotto
  identico a 54,4%). Il 20 s resta **fuori** da `CAPS`: con `TRIAL_S` 36 dà 1 blocco (< `MIN_BLOCKS`
  3), quindi la prova non può confrontarlo, e sono 20 s di testo in ritardo.
- **Asse scartati con i numeri** (213 s, senza prompt): lingua fissata `en` = 54,4% come auto;
  anteporre il blocco precedente come **contesto audio** peggiora (6 s: 0 s di contesto 36,5% ·
  6 s 32,4% · 12 s 27,9%); `min_segment_s` nel `Segmenter` non cambia il punteggio ed è stato
  **revertito**.
- **Rifinitura a fine sessione (`Rifinisci`) — la risposta strutturale al «poi faccio File ed è
  perfetto»**: il divario live/file non viene più inseguito blocchetto per blocchetto, viene chiuso
  quando la CPU è libera. `app/main.py` tiene un **buffer grezzo della cattura** (int16 16 kHz,
  prelevato in `_on_audio`, non dai blocchi del `Segmenter`) e a sessione fermata lo passa a
  `Engine.transcribe_file` — **lo stesso codice del pulsante File…** — quindi il testo finale non
  può essere «peggio del file» per costruzione.
  - **Innesco**: automatico solo se il verdetto del Profilo auto è `musica`/`continuo` e ci sono
    ≥ `REFINE_MIN_S` 45 s di audio (`_maybe_auto_refine` in `_stop`); sul parlato non parte (il filo
    coincide già: jfk 86,4% contro 84,0%). Il pulsante **Rifinisci** (riga azioni, dopo `File…`) lo
    fa partire a comando in ogni caso; la casella **Rifinisci alla fine** (`refine_final`, default
    **True`) spegne solo l'innesco automatico.
  - **Mai di nascosto** (richiesta esplicita dell'utente: «quantomeno non senza avvisarmi»): prima
    di spendere CPU compare la riga «Rifinisco il testo dall'audio di …», la barra mostra la
    percentuale, e **alla fine `messagebox.askyesno` chiede il permesso**. Con **No** non cambia
    nulla (testo, file di sessione, copia); con **Sì** il testo dal vivo viene prima salvato in
    `transcripts\sessione-<stamp>-dal-vivo.txt` (`_save_live_copy`) e il file di sessione viene
    riscritto con la riga `Rifinitura: testo rigenerato dall'audio della sessione.`
    (`_rewrite_session` + `_write_session_header(refined=True)`). Annullando (`Annulla`) il testo
    resta com'era e la domanda non compare.
  - **Buffer**: `REFINE_KEEP_S` = **20 minuti** (~38 MB); oltre, deque a scalare → la rifinitura
    copre la coda e `_apply_refine` **mantiene le righe vive precedenti** (`keep` sui `cues` con
    `start < _raw_start_s`, offset applicato alle righe rifinite).
  - **Mutua esclusione**: durante la rifinitura `Avvia` e `File…` sono disabilitati (un solo
    `Engine`, e due trascrizioni si pesterebbero i campioni); `btn_refine` diventa `Annulla`.
  - **Costo misurato** (`devtest/refine_cost.py`, Nekron 213 s, `small` · int8 · CPU ×5 su questo
    PC): **29,3 s di muro / 93,2 s di CPU**, 49 righe / 339 parole, lingua `en` — contro il filo a
    6 s che di quelle 340 parole ne sovrappone 40,3%.
- **Niente guai nascosti (`app/main.py`, blocco `# ---------- guai del programma ----------`,
  ~2077-2245)** — seconda correzione dell'utente: *«"la rifinitura non deve toccare niente di
  nascosto" no intendo dire che il programma non può avere problemi senza avvisare l'utente»*.
  Prima ogni fallimento interno finiva in `log.warning`/`log.exception` e la finestra restava
  «In ascolto» col testo fermo. Ora **ogni percorso di errore produce tre cose**: riga in finestra
  (`⚠` ambra con tag `warn`, `✕` rossa con tag `err`), **etichetta fissa colorata** nella barra di
  stato finché la condizione è aperta (stile `StatusBad.TLabel`, `#b45309` bold), e una voce col
  **conteggio** nel **Resoconto di questa sessione** a fermo.
  - **Meccanismo**: i fili non toccano mai i widget — `_problem()`/`_drop_problem()` spingono
    `("problem", key, text, short, level)` / `("problem_clear", key)` su `ui_q`; la lavorazione
    avviene in `_handle_ui_msg` (main thread), quindi **nessun lock** per `_problems`/`_bad`.
    `_show_problem` deduplica: stessa `key` = una riga, e se ricompare entro
    `PROBLEM_REPEAT_S` 60 s conta in silenzio (`(di nuovo: N volte in tutto)` oltre).
  - **Segnali attivi** (`_watch_problem_signals`, chiamata da `_pump_ui` **1 volta/s** quando
    `state == "running"`): filo di lavoro morto → `worker_dead` (`trascrizione ferma`); nessun
    campione da `CAPTURE_STALL_S` **8 s** → `capture_stall` (`sorgente muta`), con
    `_drop_problem` quando la cattura riprende; audio che arriva e coda scarica ma nessun blocco
    concluso da `TEXT_STALL_S` **60 s** → `engine_stall` (`motore fermo`) — guardato **solo con
    coda < 1 s** per non confondere il recupero del ritardo con uno stallo; perdite del driver ≥
    `LOST_NOTE_MIN` **3** blocchi dall'inizio della sessione → `lost_audio` (`audio perso`).
  - **Siti convertiti da silenti a visibili**: eccezione che esce dal ciclo di `_worker`
    (`worker_dead`), apertura/scrittura/chiusura dell'OGG (`audio non salvato`), `probe` del
    Profilo auto (`prova saltata`), isolatore (`isolatore spento`), livella (`livello spento`),
    `Engine.transcribe` che solleva su un blocco (`blocchi persi`, con la durata del blocco perso),
    `_check_spoken_language` (`lingua non rilevata`), traduttore (`traduzione ferma`), coda finale
    dopo il fermo (`finale perso`), scrittura dell'header/append del file di sessione (`testo non
    salvato`), `config.save` (`settaggi non salvati`), `_save_live_copy`/`_rewrite_session` della
    rifinitura (`copia non riuscita`/`diagnostica spenta`), `audio_error` della sorgente
    (`audio_dead`).
  - **`_reason(exc)`** (`app/main.py`, sopra `_size_text`): trasforma l'`errno` in parole
    dell'utente **senza percorsi** — disco pieno, permessi, unità in sola lettura, nome troppo
    lungo, cartella sparita. `config.save()` **restituisce l'`OSError`** invece di
    `return None` e `except: pass` (prima un config non salvato era invisibile per sempre).
  - **Il battito non muore**: `_pump_ui` ha un `try/except` **per singolo messaggio** più uno
    esterno, e riprogramma **sempre** `after(100, self._pump_ui)`; un'eccezione in un gestore
    diventa `_ui_fault(...)` → riga `finestra` invece della finestra congelata.
    `report_callback_exception = _on_callback_error` cattura le eccezioni dei comandi Tk (con
    `pythonw` finirebbero su uno stderr che nessuno vede); l'handler in `__main__` ora apre anche
    un `messagebox` oltre a `logs\crash.log`.
  - **Resoconto** (`_session_problem_summary`, chiamato da `_watch_worker_end` quando il filo è
    chiuso o da `_stop` se era già morto): elenca i guai con le ripetizioni, dichiara
    «nessuna riga» se una sessione > 30 s non ha prodotto testo, e **non** compare se la sessione
    è pulita. Con il filo ancora vivo dopo `Ferma` la barra dice «Fermato · recupero del testo in
    coda» e il resoconto arriva a filo chiuso.
- **Due bug reali trovati mentre si scriveva la visibilità**:
  - **`_apply_refine` scambiava anche senza copia**: `_save_live_copy` restituiva `None` su
    `OSError` e il chiamante lo ignorava → il testo dal vivo andava **perso** se
    `-dal-vivo.txt` non si scriveva. Ora lo scambio viene **rifiutato** (riga `err` + barra
    «Rifinitura non applicata: testo dal vivo non copiato»). Coperto da `refine_test` caso 9.
  - **Le righe in coda finivano nella sessione sbagliata**: `("line", …)` non portava con sé a
    quale sessione apparteneva, quindi una sessione fermata con la coda ancora da smaltire
    scriveva il suo testo nella finestra **e nel file** di quella successiva. Ora il messaggio
    porta `session_stamp` e `_handle_ui_msg` scarta le righe con timbro diverso (conteggiate in
    `self.dropped`).
- **Test**: `devtest/smoke_ui.py` asserisce che il motore **non riceve** un kwarg `prompt` e copre
  casella + pulsante + guardia «senza sessione» della rifinitura;
  `devtest/preanalysis_test.py` prova la finestra da 36 s e il margine con motori finti;
  `devtest/profile_live_test.py` asserisce `iso_bypass` False sul parlato e True sulla musica;
  `devtest/refine_test.py` (nuovo, motore finto) verifica buffer fedele, innesco dal verdetto,
  **domanda prima dello scambio** e copia `-dal-vivo.txt`, risposta **No** = nulla toccato, pulsante
  manuale, casella spenta, sessione corta, finestra a 20 minuti con splice delle righe, annullamento
  (testo e `asked == []`), eccezione del motore e **copia `-dal-vivo.txt` che fallisce → scambio
  rifiutato**;
  `devtest/problems_test.py` (**nuovo, 17 casi, App vera**) verifica per ogni guaio riga + etichetta
  fissa + colore, deduplica col conteggio (`7 volte, 1 righe`), apertura e **chiusura** dell'avviso
  (la sorgente che riprende spegne `sorgente muta` ma il conto resta), stallo del motore, coda piena
  ≠ stallo (il rosso `RITARDO` non viene sovrascritto), filo morto, perdite del driver, file di
  sessione non scrivibile, **resoconto di fine sessione** (`Sessione conclusa · 2 avvisi in finestra`),
  sessione pulita = nessun resoconto, sessione senza righe = resoconto, eccezione nel pump che
  **non ferma il battito** (13 tick successivi), `report_callback_exception`, allagamento di messaggi
  = 1 riga, `_reason()` (`il disco e' pieno`) e la riga tardiva scartata col timbro vecchio.
- **Config dell'utente al sicuro dai test**: `smoke_ui`, `problems_test`, `refine_test` e
  `integration` ripristinano `config.json` **a fine processo via `atexit`**, quindi nemmeno un
  assert che fallisce lascia in disco il provider/la chiave finti che i test usano (rilevato
  perché il config reale era rimasto a `translate_provider=none`, `auto_profile=False`: ripristi-
  nati `deepl` / `True`, chiave `…436:fx` intatta, 30 chiavi).

**v1.0.24 (RILASCIATA 2026-12-06 11:42 — `noscribe-live-20261206-1140.zip`, 740.759 byte, tag `v1.0.24`/`f9827d0` su `b3a0b02`, asset riverificato sha256 `5f12aad001f81a98…`)** — **DeepL di nuovo vivo**: la chiave non va più nel corpo della richiesta:
- **Causa**: `app/translate.py` mandava `auth_key` nei campi POST. DeepL ora risponde
  `403 {"message":"Missing Authorization header, expected 'Authorization: DeepL-Auth-Key <API key>'"}`
  → **tutte** le frasi uscivano con «Traduzione non riuscita: chiave API DeepL non valida», anche
  con la chiave corretta. Verificato sullo stesso PC, stessa chiave, stessa ora: corpo → `403`,
  header → `200` + «Ciao mondo».
- **Fix**: header `Authorization: DeepL-Auth-Key <chiave>`; nel corpo restano solo `text` e
  `target_lang`. Endpoint invariato (`api-free.deepl.com` per le chiavi `…:fx`, `api.deepl.com`
  per le altre) e la chiave non compare più nell'URL/corpo, quindi non può finire nei log.
- **Diagnosi**: `_http_message()` aggiunge il testo che DeepL manda (troncato a 140 caratteri)
  nell'avviso, così chiave errata / quota esaurita (456) / rete rotta si distinguono senza log.
- **Test irrobustito**: `devtest/translate_test.py` (mock HTTP) **asseriva il comportamento
  vecchio** (`assert "auth_key=abc%3Afx" in body`) e restava verde mentre l'API reale dava 403.
  Ora verifica l'header `DeepL-Auth-Key` su entrambi gli endpoint, che la chiave **non** sia nel
  corpo, e i percorsi `403`/`456` → `TranslationError` con il motivo del server.
- **Prova dal vivo con la chiave dell'utente** (piano gratuito, 0/1.000.000 caratteri usati):
  EN→IT «E così, miei concittadini americani, non chiedetevi cosa il vostro Paese possa fare per
  voi.» · IT→EN «Excuse me, where's the station?» · stringa vuota → `""` senza richiesta.
- Nessun cambiamento al Profilo auto (v1.0.23): release solo di fix.

**v1.0.23 (RILASCIATA 2026-12-05 01:05)** — **Profilo auto**: i tagli li decide l'audio dei primi secondi, non la finestra di avvio:
- `app/preanalysis.py` (nuovo): `features()` misura il flusso su 12 s **senza motore**
  (voce %, sequenze continue da ≥4 s = `over4`, banda bassi 60-150 Hz, quota di silenzi ≥0,4 s,
  rms/picco) in **0,03 s**; `verdict()` ne ricava `parlato` / `continuo` / `musica` / `silenzio`;
  `cut_blocks()` ripetere il taglio del `Segmenter` per provarlo sul motore; `Probe` accumula
  12 s per il verdetto e 24 s per la prova; `trial()` confronta i tetti 4/6/8.
- **Tetto dell'utente sul parlato**: `verdict` restituisce `segment_seconds = None` quando il
  materiale non è continuo (lì chiude la `Pausa`, il tetto non viene mai usato). Alzata a 6 s
  sarebbe solo latenza, e forzarla a 4 avrebbe rotto una sessione impostata a 10 s.
- **La prova col motore conferma, non decide**: su Essence la finestra di 24 s dava 23 parole
  a 8 s contro 20 a 6 s, ma sulla sessione intera 8 s = **70,6%** e 6 s = **84,0%**. `trial()`
  quindi tiene il tetto del profilo a meno che un candidato non lo batta per **un blocco vuoto
  in meno** o per **1,5× le parole** (`prefer`/`margin`), e scarta il confronto se un tetto
  produce meno di 3 blocchi.
- Lingua: con `Lingua = Auto` il profilo fissa quella rilevata sul buffer da 24 s
  (`Engine.detect_language`, confidenza ≥ `LANG_CHECK_CONFIDENCE`), +4,8 punti di
  sovrapposizione su Essence (`en` 78%).
- `App._apply_profile` / `_start_trial` / `_set_cuts` (`app/main.py`): applicati al
  **`Segmenter` vivo** (`max_segment`, `pause_limit`), **senza toccare `config.json`**; riga
  `audio_info` in UI e, su brano con **Isola voce** attiva, avviso che l'isolamento peggiora.
- Casella **Profilo auto** (`auto_profile`, `app/config.py` default **False**) nella riga
  *Blocchi / Pausa*; `devtest/live_vs_file.py … --auto` ricalca il filo di lavoro e stampa il
  confronto con lo stesso processo; `devtest/preanalysis_test.py` verifica soglie, costi e la
  regola del margine con due motori finti (`FlatEng`/`CutEng`), quindi senza modello.
- `APP_VERSION` = **1.0.23**; README con *Novità v1.0.23* e la sezione *Profilo auto
  (opzionale)*; corretti i vecchi suggerimenti di portare **Blocchi a 10-15 s** sulla musica
  (misurato: a 12 s si scende al 47,6%).

**v1.0.22 (RILASCIATA 2026-12-04 22:09)** — FIR passa-basso nel decimatore di fallback, finestra Statistiche tolta:
- `app/resample.py` è l'unico implemento di `_resample` per `app/audio.py` e `app/wasapi.py`;
  cutoff 0,45*dst, 96 tap, filtraggio prima dell'interpolazione («citofono» diagnosticato e
  misurato con `devtest/band_audit.py`). Numeri nella Cronologia 2026-12-04.
- Casella **Statistiche**, finestra e `app/stats.py` rimossi; i quattro contatori di sessione
  vivono nel gruppo **Sessione** del pannello Prestazioni (commit `2c89fa2`).
- `APP_VERSION` = **1.0.22**; README con la sezione *Novità v1.0.22*; `timeline.md` aggiornato.

**v1.0.21 (RILASCIATA 2026-12-03 20:12)** — avviso di lingua parlata, **Livella voce**, **pannello Prestazioni** con forma d'onda, avviso buffer distinto dal silenzio, zip di release alleggerito:
- L'utente chiede un avviso del tipo «hai scelto italiano ma sto rilevando francese». Il
  comportamento di `Lingua` **non cambia** (decisione presa per v1.0.20): si aggiunge solo la
  segnalazione.
- `Engine.detect_language(audio)` (nuovo, `app/engine.py`): invoca
  `WhisperModel.detect_language` di faster-whisper 1.2.1, che **ignora** il token lingua forzato
  in `transcribe()` e quindi riporta la lingua realmente parlata. Firma
  `detect_language(audio, vad_filter=False, language_detection_segments=1, ...)` →
  `(lingua, confidenza, per-segmento)`. Errore → `("", 0.0)` con `log.warning`, l'avviso non
  deve mai bloccare la trascrizione. Verificato su `devtest/samples/jfk.wav` con modello small
  CPU: `transcribe(x, language="it")[1] == "it"` (falso, è il token forzato) contro
  `detect_language(x) == ("en", 0,94)`.
- `App._check_spoken_language(eng, feed)` (`app/main.py`), chiamato in testa a
  `_transcribe_feed`: con `Lingua` fissa accumula i blocchi finché non ha
  `LANG_CHECK_SECONDS` = 6 s di audio, fa **una sola** rilevazione per sessione
  (`self._lang_checked`, azzzerato in `__init__` e in `_start`) e, se la lingua differisce da
  quella scelta con confidenza ≥ `LANG_CHECK_CONFIDENCE` = 0,6, emette
  `("warn", "Attenzione: hai scelto italiano ma il parlato rilevato sembra francese, quindi il
  modello sta traducendo. Usa Lingua = Auto per il testo originale.")` nel log. Con `Auto` non
  viene fatto nulla (niente costo, niente falso allarme).
- Etichette italiane in una frase italiana: `LANG_NAMES_IT` + `lang_label(code)` (fallback
  sull'etichetta del menu, poi sul codice ISO — Whisper può restituire ~99 lingue).
- Costo: la rilevazione su 6 s di audio richiede ~2,2 s su questo PC (small int8, CPU) e resta
  **nel worker**, quindi una volta per sessione allunga la coda di ~2 s (nessuna perdita: i
  chunk restano in coda). Non eseguita in trascrizione **File…**.
- Test: sezione «avviso lingua» in `devtest/smoke_ui.py` con `FakeLangEngine` (soglia 6 s,
  nessuna ripetizione, stessa lingua e bassa confidenza → nessun avviso, `Auto` → nessuna
  chiamata, lingua non mappata → usa il codice/etichetta); `integration` OK.
- **Livella voce** (`app/volume_level.py`, `VolumeLeveler`, default spento) in cascata dopo
  **Isola voce**: compressore/limiter a frame da 20 ms (target −20 dBFS, gain 0,25–12x, attacco
  0,5 / rilascio 0,08, tetto 0,95, floor −76 dBFS per il solo silenzio digitale). Nasce dalla
  richiesta di non rischiare che l'audio arrivi troppo basso al motore; motivazione misurata su
  `jfk.wav` + `small` CPU: a −73 dBFS senza livellamento la trascrizione è **vuota**, con il
  livellatore esce la frase completa (a −63 dBFS il testo grezzo perde l'attacco «And so»).
- UI: casella **Livella voce** accanto a **Isola voce** (`auto_level_var`/`auto_level_check`, in
  `_input_widgets`), `_on_auto_level_changed` salva la chiave e scrive una riga meta. Nel
  worker: `lvl` creato all'avvio se attivo (con `describe()` nel log), `feed = lvl.process(feed)`
  dopo l'isolamento e prima di `engine_in`, fallback con avviso se solleva eccezioni, stessa
  applicazione sulla coda di flush, `| livello Nx` nella diagnostica ogni 15 s e riepilogo
  finale con gain medio/min/max e frame su limiter.
- Test: nuovo `devtest/volume_level_test.py` (lunghezza conservata anche su ingressi irregolari,
  livello raggiunto, silenzio non amplificato, debolissimo −73 dBFS sollevato, segnale forte
  compresso sotto il tetto, divario dinamico ridotto, streaming identico al blocco su chunk
  multipli di FRAME, nessun NaN); sezione «livella voce» in `smoke_ui`; `integration` con
  **quattro** sessioni, l'ultima con cascata isolamento+livella su sorgente attenuata
  `FakeSource.scale = 0.08` (escono 2 frasi complete contro 1 della sessione senza livellamento).

- **Pannello Prestazioni (opzionale, default spento)** — richiesta: «un viewport per rendermi
  conto del carico CPU/GPU/RAM di tutti i moduli (rimozione musica, trascrizione, isola voce,
  compressore, traduttore…)», indicatori «con questo stile» (foto di VU-meter a segmenti LED),
  vincolo ribadito: **l'app è pubblica**, deve andare su qualunque PC.
  - `app/perf.py` — contabilità per fase: `Perf.add(stage, secondi, audio_secondi)`,
    `snapshot()`, e il context manager `perf.stage(perf, nome)`. 7 fasi fisse
    `STAGES = ("cattura","segmenter","isola","livella","motore","traduci","ogg")` con etichette
    italiane `LABELS`. `perf.stage()` è il contesto usato nel worker e in
    `_transcribe_feed` (isola/livella/ogg/motore/traduci); in `_on_audio` restano due `add()`
    espliciti perché lì lo span della cattura finisce prima di `seg.push`. Con pannello chiuso
    (`perf is None`) `__exit__` non cronometra nulla: **1,0 µs** per chiamata (2,7 µs quando il
    pannello è aperto).
  - `app/meters.py` — `SegmentMeter(tk.Canvas)`: parallelogrammi inclati (20 segmenti),
    verde <62%, ambra <85%, rosso oltre; ridisegna solo i segmenti che cambiano; il testo **non**
    va nel canvas (sovrapponeva i segmenti accesi) ma nella colonna a destra della riga.
  - `app/gpu.py` — sampler GPU/VRAM **multi-vendor senza nuove dipendenze** (solo ctypes):
    `Nvml` (`nvml.dll`/`libnvidia-ml.so.1`) → `Pdh` (contatori Windows **per-PID**, percorsi in
    inglese quindi indipendenti dalla lingua di Windows) → `NvidiaSmi` (`shutil.which` +
    subprocess senza finestra). `RETRY_AFTER = 60 s`, tiene le `notes` e restituisce **None**
    quando non rileva niente: mai zeri inventati in UI.
    - PDH: `restype = c_uint32` su tutte le funzioni (altrimenti 0x800007D2/0x800007D5 vengono
      confrontati come negativi); l'array di `PdhGetFormattedCounterArrayW` va letto con le
      **strutture ctypes** (`_PdhItem` = 40 byte, `_PdhValue` = 32 su x64) e mai con offset a
      mano: la prima versione sommarva `CStatus`/`DoubleValue` a 16/24 byte, che sulla x64 cadono
      dentro il `DoubleValue` e il `LongValue` → numeri falsi **non visibili su questa macchina**,
      che non ha GPU e riceve sempre `PDH_NO_DATA`. Copertura con buffer sintetico in
      `perf_test.py`. Dimensione chiesta due volte (buffer nullo) e istanze limitate a
      `PDH_MAX_ITEMS = 256`. I percorsi con wildcard `(*)` **non sono usabili** (dichiara items
      58986 / size 386, non si popola e può mandare in AV il processo) → si usano solo i path
      `pid_<pid>_luid_*eng_*`.
  - `app/main.py` — checkbox **Prestazioni** nell'header (`perf_var`, chiave `perf_panel`),
    ripristino all'avvio, Toplevel sempre in primo piano con righe *Sistema* (CPU, CPU app,
    RAM app, RAM, GPU, VRAM) + una riga per fase + footer «modelli caricati» (pesi whisper +
    mdx da disco) e fonte dei contatori GPU. Campionamento in thread separato
    (`_perf_sampler`, intervallo 1 s), UI aggiornata con `after`; `_perf_set` formatta anche
    `s/s` e `x rt` per fase (media mobile α=0,25 ≈ 4 s: senza, le barre degli stage a raffiche
    resterebbero a zero tra un blocco e l'altro). Fasi cronometrate: `_on_audio` (cattura/segmenter), `_worker`
    (isola/livella/ogg), `_transcribe_feed` (motore/traduci).
  - **Fix duplicazione log**: `ogg_samples` era `len(feed)` = stesso numero di `engine_in`, quindi
    «log audio» e «log ogg» sembravano la stessa cosa. Rimosso da `FIELDS`;
    `AudioDiag.summary/line` prendono `recorded` (secondi reali dell'`OggRecorder`) e stampano la
    colonna **audio file** → ora è l'audio scritto nel `.ogg` (0 se *Salva audio* è spento),
    distinta da `motore`. Legenda aggiornata di conseguenza. README: paragrafo *Log audio*
    riscritto + nuova sezione **Pannello prestazioni (opzionale)**.
  - Test: nuovo `devtest/perf_test.py` (fasi, conteggi, audio per fase, stage sconosciuti/negativi
    ignorati, 7 etichette, costo 1,0 µs a pannello chiuso, 8000 `add` concorrenti esatti,
    `SegmentMeter` colori/clamp, ordine e failover dei sampler GPU con `RETRY_AFTER`, chiamata
    reale che non deve mai sollevare). `devtest/perf_live.py` = sessione reale 45 s con isolamento
    + livella + traduzione e screenshot del pannello (`devtest/perf_panel.png`).
    - **Bug del clock nella sorgente finta del probe** (non dell'app): `perf_live.py` poneva
      `t0` una volta sola *fuori* dal loop, quindi dal secondo giro del campione il «target» era
      già nel passato e consegnava **~8200 blocchi/s invece di 100** (8x realtime). Le prime
      letture del pannello (`cattura 0,31 s/s`, `rilevatore di pausa 0,62 s/s`, `x rt` a 0,00)
      erano il costo di un flusso saturo, non di uno realtime: l'hanno dimostrato i contatori
      cumulati (`n=328394`, `audio=32839 s` in 40 s). Corretto riportando `t0` dentro il `while`.

- **Forma d'onda nel pannello Prestazioni** (richiesta: «sempre nel pannello dove sono gli
  indicatori si potrebbe avere un viewport con la waveform?»).
  - `app/waveview.py` (nuovo) — `WaveTap` + `WaveLane(tk.Canvas)`. Il tap riduce ogni blocco
    audio a barre da 100 ms (min/max/RMS): blocchi più corti vengono **uniti** (min/max esatti,
    RMS media pesata delle potenze), più lunghi **spezzati**, quindi la somma delle durate a
    schermo è il tempo di audio reale (l'avanzo < 100 ms resta nella barra in riempimento).
    Anello limitato (`window/bucket + 4` barre) e **scadenza per tempo**, non per numero: se un
    modulo si ferma la sua corsia si svuota invece di restare ferma al vecchio burst.
    Tre corsie: **Ingresso** (cattura), **Isola voce** (uscita separatore), **Al motore**
    (feed finale, già livellato). La corsia *Livella voce* è stata tolta di proposito: il suo
    output è esattamente ciò che vede il motore, una quarta riga sarebbe una copia.
  - `WaveLane`: asse orizzontale = **tempo reale** (destra = adesso), inviluppo disegnato come
    **un solo poligono** per ridisegno (10 item/s per corsia), tacche rosse sopra e sotto quando
    il campione tocca il fondo scala, griglia dei secondi, nome corsia + `rms dB · picco` +
    `CLIPPING` dentro il canvas su riquadri scuro (`_labels_on_top`, altrimenti l'onda li copre).
    Larghezza 460 in `columnspan=3`: il pannello non si allarga.
  - L'ultimo blocco di un `add()` grande (la finestra da ~5 s dell'isolamento) viene spalmato
    **all'indietro** sull'asse (`end = now - (n-head)/rate`): senza questo i 50 bucket di una
    finestra intera arriverebbero tutti con lo stesso timestamp e si accartoccerebbero in 1 px
    sul bordo destro.
  - `app/main.py` — `self.wave` creato in `_open_perf` e azzerato in `_close_perf`; i tap sono
    `if wave is not None:` in `_on_audio` (cattura) e in `_worker` (isola, motore). **16-21 µs**
    per blocco da 100 ms a pannello aperto, zero chiamate da chiuso. Disegno in `_update_perf`.
  - `_update_perf` ora, se la finestra è stata distrutta dall'esterno, chiama `_close_perf`
    invece di fermarsi: prima i cronometri (e sarebbe valso anche per la forma d'onda)
    continuavano a accumulare senza più nessuno a leggere.
  - Test: nuovo `devtest/wave_test.py` (10 barre per 1 s con min/max/RMS giusti, nessuna perdita
    di audio su blocchi disparati, finestra da 5 s distribuita sull'asse, anello limitato,
    scadenza con orologio finto, corsia sconosciuta/audio vuoto/int16, 800 aggiunte da 4 thread,
    costo, `WaveLane` poligono unico + tacche + readout e barre scadute). Sezione forma d'onda in
    `smoke_ui` (corsie create, `—` finché non c'è audio, `rms` dopo un `add`, smontate alla
    chiusura). `perf_live.py` rigenera `devtest/perf_panel.png` con le tre corsie.
  - README: terzo gruppo **Forma d'onda · ultimi 8 secondi** nella sezione *Pannello prestazioni*.

- **Avviso «buffer a loop» ≠ silenzio** (segnalazione dell'utente: «l'avvertimento che c'è un
  buffer a loop non distingue tra un buffer a loop e il silenzio di quando non ho ancora messo
  niente in play»). Il rilevamento era solo `np.array_equal(prev, block)`: con l'uscita di Windows
  muta il loopback riconsegna lo stesso buffer di zeri → avviso da cavo guasto su una cosa normale.
  - `_on_audio` ora classifica il blocco ripetuto con `self.level < SILENT_RMS` (**1e-4 ≈ −80 dBFS**,
    costante in `app/main.py`): sotto quella soglia è silenzio digitale.
  - Contatori separati in `app/audio_diag.py` (`capture_silent_repeats`,
    `capture_silent_repeat_samples` in `FIELDS`): i `ripetuti` del log crescono **solo** con audio
    dentro il buffer; la riga e il riepilogo stampano anche `silenziosi %d (%.1fs)`. Legenda del
    file `logs/audio-*.txt` aggiornata (ripetuti = driver inceppato, silenziosi = nulla in play).
  - Due avvisi indipendenti, ciascuno una volta per sessione: `("audio_info", "Nessun audio in
    riproduzione…")` su riga **meta** + `log.info` con i dBFS misurati, e il vecchio
    `("warn", …)` riscritto in «…lo stesso buffer **con audio**…» + `log.warning`. Flag separati
    (`_silent_noted` e `_repeat_warned`, azzerati in `__init__` e in `_start`): prima un avvio a
    sorgente muta avrebbe **consumato** `_repeat_warned` e zittito il vero inceppamento successivo.
  - Nuovo canale `audio_info` in `_pump_ui` (riga «meta» + barra di stato, nessun popup).
  - Test: sezione «rilevamento blocchi ripetuti» in `smoke_ui.py` — 6 blocchi di zeri →
    `capture_repeats` invariato, `capture_silent_repeats=5`, solo messaggio info, nessun warn;
    poi 6 blocchi identici **con** audio → `capture_repeats=6` e warn regolare.

- **Livelli di rimozione musica: misurati, non aggiunti** (domanda: «si possono mettere diversi
  livelli?» + file reale `GRISELDA - DR BIRDS.mp3`). Judge = `UVR-MDX-NET-Inst_HQ_4` (nota: il suo
  `dim_f` è **2560**, gli altri MDX 3072 → tagliare dalle dimensioni lette nell'ONNX e passare
  `np.ascontiguousarray`). Musica residua sotto la voce, dB sotto il mix:
  L1 attuale **−35,6** · Wiener-gate α=1 **−38,7** · α=2 **−40,5** · α=4 **−43,7** ·
  Voc_FT×2 in cascata −35,7 (1,52x RTF) · Kim solo −34,8 · min(Voc,Kim) −36,5 (1,44x) ·
  **mask crociata contro il modello strumenti α=1 −49,5 (1,28x RTF)**, α=2 −52,4 (1,29x).
  Trascrizione (`small`, stesse condizioni con `VolumeLeveler` applicato a tutte le varianti,
  altrimenti il confronto è falsato dal gating che abbassa il livello): nessun isolamento → vuoto
  o allucinazione; L1 → riga parziale; **α=1 → miglior testo**; **α=2 e α=4 → loop di ripetizione**
  («ho un'altra cosa» ×40, «stato» ×200). Conclusa onestà: più gating = più musica tolta ma **meno
  parole utili**; α≥2 e i raddoppi di modello/cascata **non** valgono una modalità «livello 2/3»
  (costo 1,3–1,5x RTF per ~1–5 dB e ASR peggiore). L'unica variante con senso reale è la
  **mask crociata α=1** (−14 dB di musica in più, stesso RTF ~1,28x) ma **non è realtime su CPU**
  (i test di isolamento erano a 1,28–1,52x, sopra 1x = la coda cresce) e con `language="it"` forzato
  ha restituito testo vuoto → **non integrata** nell'app di default; da valutare solo come opzione
  esplicita per PC con GPU. Verifiche in `devtest/_song_asr.py`, `_song_asr2.py`, `_song_mask.py`
  (log `_song_asr.log`, `_song_asr2.log`, `_song_mask.log`) — **probe temporanei, non commitati**.

### Probe temporanei: rimossi il 2026-12-03

Erano `devtest/_real_probe.py` + `.log`, `_gpu_probe.py`, `_song_asr*.py` + `.log`,
`_song_mask.py` + `.log`, `_levels_probe.py`, `_perf_shot.py` + `.png`, `_integ_base.log`:
strumenti di misura di questa sessione, **già eliminati** (i numeri restano qui sopra, che è
il posto giusto: contenevano il percorso del mp3 sul Desktop, quindi non committabili in un
repo pubblico). Promosso invece `devtest/perf_live.py` + `perf_panel.png`.
Regola che resta: **non** committire mai `models/mdx/*.onnx` extra, file audio dell'utente o
percorsi assoluti del PC di sviluppo (utenza inclusa) nei test.

Release **v1.0.19** pubblicata su GitHub (`noscribe-live-20261203-1346.zip`, 745.072 byte,
https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.19) — loopback WASAPI
**nativo** + validazione su
macchina **con scheda audio**:
- Nuovo `app/wasapi.py`: cattura loopback in **ctypes puro** (zero dipendenze esterne) —
  IMMDeviceEnumerator/IAudioClient/IAudioCaptureClient via slot di vtable verificati
  sperimentalmente e confrontati con gli header cffi di `soundcard`. Inizializza il
  mix format come float32 a 16 kHz con `LOOPBACK|NOPERSIST|AUTOCONVERTPCM|SRC_QUALITY|
  RATEADJUST` e **buffer kernel da 3 s** (il ring `soundcard` da 1 s in user-space era
  la causa dei `data discontinuity`); se il driver rifiuta il rewrite ripiega sul formato
  nativo con resample interno. Gestione fedele a `soundcard`: primo pacchetto con
  `DATA_DISCONTINUITY` azzerato, flag `SILENT` → blocchi di zero, inattività >0,25 s →
  zeros sintetizzati (i contatori `catturati` restano ancorati al tempo reale), interruzione
  a sessione avviata → `on_error(..., fatal=True)`.
- `app/audio.py`: **nativo primario**, `soundcard` mantenuta come fallback (enumerazione
  uscite:
  `wasapi.list_render_devices()`/`default_render_id()` prima di `sc.all_speakers()`; gli
  endpoint id coincidono → `loopback_index` in `config.json` resta valido). `on_lost` del
  nativo incrementa `capture_losses()` come prima.
- DirectShow: i ffmpeg recenti (7.x, portable BtbN) stampano l'elenco **piatto**
  `"nome" (audio)` senza le intestazioni «DirectShow audio/video devices» → `parse_devices`
  ora riconosce il suffisso `(audio)`; rimosse le **virgolette** da `audio="<nome>"`
  (senza shell restavano dentro il nome e ffmpeg non trovava il dispositivo).
- Validato dal vivo su macchina con audio reale (2 render endpoint + mic USB): loopback
  nativo ~16k campioni/s continui, RMS tono 440 Hz corretto, **0 discontinuità**, restart
  pulito (`devtest/live_loopback_check.py`); fallback `soundcard` alla stessa RMS; periferica
  mic WASAPI 48k → blocchi 16k; `dshow.list_devices()` + cattura dal microfono via ffmpeg
  portable (24 blocchi da 100 ms in 2 s). `virtual-audio-capturer` assente qui (screen-capture-
  recorder non installato): flusso guidato intatto, testato in simulazione.
- **Fix thread scoperti dal test sotto carico** (`live_tone_intermittent.py --load`:
  2 burner Python + GIL holder + motore finto lento, 3 min):
  - `SetThreadPriority` **falliva in silenzio ovunque** (wasapi/audio/dshow): ctypes con
    `windll` restituisce `GetCurrentThread()` come int a 32 bit (−2) e rinviandolo dentro
    l'handle viene troncato → HANDLE invalido. Ora `SetThreadPriority(ctypes.c_void_p(-2), 2)`
    con verifica del ritorno e `log.warning` se non applicato.
  - `app/wasapi.py`: i blocchi uscivano **solo a coda driver vuota** (`size==0`), che sotto
    carico non avviene mai → callback ferma a 2 blocchi in 22 s. Emissione spostata **durante
    il drain**, pacchetto per pacchetto: ~10 blocchi/s costanti anche sotto carico estremo.
  - `app/wasapi.py`: `last_data` (clock della sintesi zero) avanzava a `now` all'arrivo dei
    pacchetti, raddoppiando il tempo speso nel drain → copertura 138% e timeline stirata. Ora
    avanza di `audio_consumato/src_rate` (cap a `now`).
  - Contatore `self._dbg` opzionale (`lb._debug = True`): pacchetti letti, frame, blocchi
    emessi — per diagnostica da remoto senza logging verboso.
- Test dell'acqua (tono intermittente unico) reso immune allo stiramento di timeline: ogni
  frequenza codifica l'indice della raffica, quindi il giudizio è **global_seen 90/90 +
  ordine temporale crescente** (niente buchi, niente loop, a prescindere dal drift di
  avvio winsound); sotto `--load` la finestra rigida è solo diagnostica.
- UI: quando la coda cresce oltre **10 s** la riga di stato diventa **rossa**
  (`StatusLag.TLabel`, `● In ascolto · RITARDO ~N s (coda … · buffer ~… MB) — il PC non
  tiene il passo, niente audio scartato`); la coda è sempre stata illimitata, nessun drop.
- `APP_VERSION` = **1.0.19**.
Release **v1.0.9** pubblicata su GitHub: **trascrizione file** (`File…`), **audio di sessione
in OGG** (dopo il filtro voce), **blocchi variabili guidati dalla pausa** (`Pausa` 0,2–2,0 s,
`Blocchi` come tetto) e **overlay senza bordo** (spostamento dal testo, resize dai bordi).
Release precedente v1.0.8: avviso di nuova versione basato sulle release GitHub e pulsante
**Aggiorna a vX** che scarica lo zip, sostituisce i file e riavvia l'app, preservando
runtime, modelli, impostazioni e trascrizioni.
Release precedente v1.0.7 (`noscribe-live-20261202-1207.zip`, 677 KB):
primo avvio senza console PowerShell ma con pannello GUI (elenco
componenti con dimensioni e totale, consenso «Procedi?», due barre di avanzamento), e
pannello **Modelli…** nell'app (stato, dimensione, download, Usa, Rimuovi) con consenso
prima di scaricare un modello mancante.
Release precedente v1.0.6: zip leggero self-bootstrap con il download dei
modelli Whisper non pre-scaricati al primo uso (avanzamento in MB).
Release precedente v1.0.5: Pulisci (Ctrl+L) e fix del download NLLB (issue #2).
Release precedente v1.0.4: fix audio della issue #1 (COM loopback + fallback WASAPI/MME).
Issue #1 (avvio audio) corretta e **verificata dall'utente dalla v1.0.4**: COM del loopback
e fallback WASAPI/MME per l'input (vedi "Sorgenti audio"); issue GitHub chiusa come completata.
Issue #2 (download modello NLLB da UI) corretta: sotto `pythonw` mancava la console
(`sys.stdout/stderr = None`) e `tqdm` di huggingface_hub andava in crash; ora gli stream
sono ricostruiti su `nul` e le progress bar HF sono disattivate nell'app. Fix pubblicato
nella v1.0.5; issue ancora aperta in attesa di conferma dell'utente.
Issue #3 (Errore in update) corretta nella v1.0.10: il processo batch dell'aggiornamento
riceveva `root`, `stage` e PID come argomenti solo nei test, non dall'app; ora `update_ready`
li passa e lo script si ferma (exit 2) se mancano. Issue #2 resta aperta per la conferma,
la #3 attende la verifica su un'installazione reale.
Aggiunto **Pulisci** (Ctrl+L) per svuotare la finestra del testo (chiede conferma).
Modelli Whisper non pre-scaricati (tutti tranne quello scelto da `setup.ps1`): prima restavano
su «Caricamento» perché faster-whisper li scaricava in silenzio; ora l'app controlla la cache,
scarica il modello mancante prima di creare il motore e mostra l'avanzamento in MB nella barra
di stato. Pubblicato nella v1.0.6.
Latenza e dialoghi mancanti segnalati dall'utente con i modelli pesanti: la pipeline ora emette
blocchi brevi (~4 s, max 6 s, taglio alla prima pausa), **non scarta più l'audio** quando la
coda è piena (la barra mostra `coda N · ritardo ~Xs` e un avviso oltre 15 s), segnala overflow
del microfono e interruzioni del loopback, e se la GPU non parte ripiega su un **modello adatto
alla CPU** invece di usare quello scelto per la GPU. Incluso nella v1.0.7.
Il limite dei blocchi è ora scegliibile in UI (**Blocchi**, 2–20 s, default 4) e il VAD di
Whisper era disattivabile con **Filtro voce** + slider **Soglia** (v1.0.7; **rimossi in
v1.0.20** perché il VAD non separa la voce dalla musica: al loro posto **Isola voce**).
**Blocchi variabili guidati dalla pausa** (incluso nella v1.0.9): il
segmenter chiude il blocco quando la pausa nel parlato raggiunge **Pausa** (0,2–2,0 s,
default 0,4, salvata in `pause_seconds`) e altrimenti al limite massimo **Blocchi**
(2–20 s, ora tetto rigido, niente più 1,5×); niente tagli sui cali di energia a metà frase.
Primo avvio e modelli: il launcher non apre più una console PowerShell; mostra una finestra
WinForms con l'elenco dei componenti da scaricare (Python, dipendenze, CUDA, modello Whisper,
NLLB, ffmpeg) con dimensioni e totale, e chiede «Procedi?». `setup.ps1` emette marker di
avanzamento (`@@PLAN`, `@@COUNT`, `@@STEP`, `@@DONE`, `@@ERROR`) e il launcher mostra due barre
(generale e del passo) con dettaglio in MB; se il setup fallisce scrive `.setup-failed` e lo
riprova al prossimo avvio. Nell'app il pulsante **Modelli…** elenca i sei modelli Whisper con
stato (installato/in uso/non installato) e dimensione, permette Scarica con avanzamento, Usa e
Rimuovi; avviare con un modello assente chiede conferma con la dimensione prima di scaricarlo,
così non parte mai senza modello. Incluso nella v1.0.7.
**Aggiornamenti**: all'avvio l'app interroga `api.github.com/.../releases/latest` in un
thread separato (errori di rete silenziosi) e, se la release è più recente della costante
`APP_VERSION` in `app/update.py`, mostra la versione nell'intestazione e il pulsante
**Aggiorna a vX** accanto a Modelli…; il click scarica lo zip con avanzamento, valida
l'archivio (percorsi sicuri, `app/main.py`, `setup.ps1`, versione interna), lo estrae in
`updates\staging-X` e avvia `updates\apply_update.cmd`, che attende l'uscita del processo,
copia i file con robocopy escludendo `runtime`, `models`, `transcripts`, `logs`, `tools`,
`dist`, `updates`, `.git`, `config.json`, `.setup-failed`, riapre l'app e lascia
`updates\update.log`. Pubblicato inizialmente nella v1.0.8; **fix issue #3 nella v1.0.10**:
`_handle_ui_msg("update_ready")` avvia `cmd.exe /c apply_update.cmd <root> <stage> <pid>`
con gli argomenti che lo script legge (`%~1/%~2/%~3`), mentre prima mancavano e il riavvio
tentava `\start.cmd` (errore "Impossibile trovare il file"); lo script esce con codice 2 se
gli argomenti mancano. `APP_VERSION` in `app/update.py`: al prossimo rilascio va incrementata
lì e nel tag.
**Aggiornamento dalla v1.0.8/v1.0.9**: l'updater di quelle versioni è rotto, quindi il primo
passaggio alla v1.0.10 va fatto a mano (zip della release estratto sopra la cartella, senza
toccare `runtime\`, `models\`, `config.json`); dalla v1.0.10 in poi il pulsante funziona.
**Trascrizione su file** (inclusa nella v1.0.9): pulsante **File…**
accanto ad Avvia che apre un file audio/video, lo decodifica in locale con PyAV
(16 kHz mono float32) e lo trascrive con segmenti timestampati
(`Engine.transcribe_file`, `condition_on_previous_text=True`), con avanzamento
percentuale, Annulla, traduzione e integrazione con sessione/Esporta/Video.
**Audio delle sessioni**: ogni sessione realtime salva accanto a
`sessione-<data>.txt` un `sessione-<data>.ogg` (Opus mono) con i blocchi PCM
effettivamente inviati al motore — cioè dopo il filtro voce quando attivo; il nome
è riportato nell'header del `.txt`. Errori di registrazione non fermano la trascrizione.
Build da clone pulito e primo avvio del launcher verificati in v1.0.1; da v1.0.2 `setup.cmd`
installa anche `pystray`/`pillow`.
Finestre opzionali: **testo sovrapposto** senza bordo (opacità/dimensione), **pannello
Prestazioni** (CPU/RAM/GPU/VRAM, contatori per fase, forma d'onda, numeri di sessione) e
**chiusura nella tray** (l'app resta in ascolto con
l'icona di Windows), stato salvato in `config.json`.

## Struttura

| Percorso | Contenuto |
|---|---|
| `launcher/launcher.cs` | launcher C# WinForms (.NET Framework, `System.Windows.Forms` + `System.Drawing`): al primo avvio (o se esiste `.setup-failed`) esegue `setup.ps1 -Plan -Gui` e mostra la lista dei download con dimensione/totale e conferma; poi `setup.ps1 -Gui` con barra generale + barra del passo, log e Annulla; a fine setup avvia `pythonw app\main.py` senza console; messagebox su errore |
| `app/main.py` | UI Tkinter, thread UI/worker, sessioni, export, pannello Video (ffmpeg), Pulisci (Ctrl+L), **pannello Modelli…** (stato/dimensione, Scarica con avanzamento, Usa, Rimuovi) e consenso con dimensione se si avvia con un modello mancante, **avviso nuova versione** con pulsante Aggiorna e applicazione a caldo, coda audio senza scarti con `coda`/`ritardo` e avviso, fallback CPU con modello consigliato, **Blocchi** 2–20 s (massimo) e **Pausa** 0,2–2,0 s configurabili, **Isola voce** (separazione MDX-Net, default spenta) e **Livella voce** (compressore/limiter, default spento) configurabili, **trascrizione file** (`File…`, avanzamento e Annulla), **audio di sessione in OGG**, finestra sovrapposta opzionale, pannello Prestazioni opzionale (contatori per fase + forma d'onda), chiusura in tray opzionale, installazione/rimozione modello locale |
| `app/media.py` | decodifica file audio/video con PyAV in PCM float32 mono 16 kHz (`decode_media`, cancellabile) e `speech_only` che replica il VAD Silero di faster-whisper (stessi parametri: threshold, min_silence 300 ms, pad 80 ms) per salvare l'audio effettivamente trascritto |
| `app/session_audio.py` | `OggRecorder`: OGG/Opus mono con i chunk PCM inviati al motore (frame `fltp` 16 kHz, pts cumulativi, flush alla chiusura) |
| `app/export.py` | builder puri SRT/WebVTT/testo con tempi (cue `start`/`end`/`text`/`translation`) |
| `app/download.py` | download file con catena `wget` (ripresa `-c`, retry) → `curl.exe` (`-C -`, `--retry 3`) → `urllib`; progresso via polling della dimensione del file |
| `app/update.py` | `APP_VERSION`, controllo `releases/latest` (asset `noscribe-live-*.zip`), confronto versioni, validazione/estrazione zip in `updates\staging-X`, script `apply_update.cmd` (attende il PID, robocopy con esclusioni, riavvio), pulizia zip/staging |
| `app/tray.py` | icona tray opzionale (pystray + Pillow): icona generata, menu Mostra/Esci, thread demone, `available()` per degradare senza la dipendenza |
| `app/tooltip.py` | palloncini d'aiuto sui controlli (Tkinter puro): `ToolTip` senza dipendenze — `<Enter>`/`<Leave>`/clic/rotella, ritardo 420 ms, `Toplevel` senza bordi topmost accanto al puntatore con testo wrapped a 340 px e clamp ai bordi schermo; `attach(widget, testo)` con testo anche **dinamico** (funzione, per i pulsanti che cambiano stato), `tip_for(widget)`, `hide_all()` prima di chiudere la finestra; una sola finestra alla volta (`_visible`) |
| `app/ffmpeg.py` | ffmpeg portatile: `ffmpeg_path`, download `BtbN/FFmpeg-Builds` in `tools\ffmpeg`, rimozione, `build_command` (burn/soft), `render` con progresso |
| `app/engine.py` | wrapper faster-whisper, rilevamento CUDA/VRAM/RAM/core, modello consigliato, fallback compute; `transcribe(..., vad_filter=..., vad_threshold=...)` per attivare/disattivare e regolare il VAD; `transcribe_file(...)` per file interi con segmenti `(start, end, text)`, `condition_on_previous_text=True`, progresso e stop; `model_cache_dir`/`model_downloaded`/`ensure_model`/`remove_model` per gestire i modelli Whisper in cache |
| `app/resample.py` | decimatore con FIR passa-basso (sinc di Hann, 96 tap, cutoff 0,45 * dst) applicato **prima** del ricampionamento: banda 0-6 kHz piatta entro 1 dB, >8 kHz respinta oltre 35 dB, 0,22 ms per blocco da 100 ms a 48 kHz; kernel in cache, bordi replicati (nessuna latenza aggiunta) |
| `app/audio.py` | input WASAPI via sounddevice (fallback WASAPI/MME se il driver WDM-KS non apre), audio di sistema (loopback: primario `app/wasapi.py` nativo, fallback `soundcard` con COM inizializzato sul thread chiamante e ring da 1 s), audio di sistema DirectShow (`dshow=True`, delega a `app/dshow.py`), auto-selezione virtual cable, resample 16 kHz; overload dell'ingresso, interruzioni del loopback e della cattura DirectShow riportati all'app (`on_error`) |
| `app/wasapi.py` | loopback WASAPI in ctypes puro (zero dipendenze): enumerazione uscite (`list_render_devices`/`default_render_id`, nomi da PKEY_Device_FriendlyName), `WasapiLoopback` (buffer kernel 3 s, AUTOCONVERTPCM a 16 kHz float32, retry su formato nativo con `app/resample.py` (FIR prima del decimatore), flag SILENT/DATA_DISCONTINUITY come `soundcard`, thread dedicato a priorità HIGHEST, `on_error`/`on_lost`) |
| `app/dshow.py` | cattura audio di sistema via DirectShow/ffmpeg: `parse_devices`/`list_devices` (sezione "DirectShow audio devices" **e** formato piatto `"nome" (audio)` dei ffmpeg recenti; `last_list_error`/`list_error_text`/`list_output_tail` per il motivo della lista vuota, ignorando l'input fittizio `dummy`), `guess_device` (preferisce `virtual-audio-capturer`/Stereo Mix), `DShowCapture` (processo ffmpeg `-f dshow -ac 1 -ar 16000 -f s16le`, `rtbufsize` 64 MB, lettura 100 ms in thread a priorità alta, stop con terminate/kill, errori con coda stderr); installer del filtro: `installer_path`/`installer_ready` (SHA-256 pinnato), `ensure_installer` (download verificato in `tools/`), `filter_dlls`, `install_script` (exit 3 = DLL non trovate, 4 = regsvr32 fallito), `register_script`/`register_filters` (sola registrazione, esiti 3/4), `run_installer` (un solo comando elevato UAC: setup Inno `/SILENT` + re-registrazione `audio_sniffer`/`audio_sniffer-x64` con regsvr32 SysWOW64/System32) |
| `app/preanalysis.py` | profilo automatico dai primi secondi, **senza motore**: `features()` (voce %, `over4` = quota di voce in sequenze ≥4 s, banda 60-150 Hz, pause ≥0,4 s, rms/picco; 0,03 s su 12 s), `verdict()` (parlato/continuo/musica/silenzio → tetto 6 s o **nessuno** sul parlato, pausa 0,4/0,6), `Probe` (12 s di verdetto, 24 s di buffer per la prova), `trial()` che **conferma** il tetto: 4/6/8 a confronto, cambio solo con un blocco vuoto in meno o 1,5x le parole, e niente confronto se un tetto dà <3 blocchi |
| `app/streaming.py` | Segmenter VAD a energia per blocchi variabili: chiude alla pausa configurata (default 0,4 s, opzione `Pausa`), altrimenti al limite massimo scelto in UI (`Blocchi`, 2–20 s, default 4); nessun taglio sui cali di energia; pre-roll 0,5 s. **Soglia relativa al materiale** (10° percentile + 35% dell'escursione sul 90°, finestra 30 s, sempre tra `min_threshold` e `max_threshold`): non dipende più dal volume di riproduzione. Se resta chiusa per `idle_flush_s` (20 s) su segnale presente il buffer va al motore invece di essere scartato (`seg_idle_flush`) |
| `app/session_log.py` | un registro per sessione: `start(logs_dir, timbro, header)` apre `logs\sessione-<timbro>.log`, aggancia un `SessionLogHandler` al logger root (quindi cattura anche `engine`/`wasapi`/`preanalysis`/`faster_whisper`) e `stop(handler, footer)` scrive il pie' di pagina e stacca; `redact()` toglie percorsi (resta il nome file) e chiavi (`auth_key=`/`api key`/`token`/`secret`/`Authorization:`/uuid `…:fx`/`ghp_…`); `prune()` tiene 20 file; `emit()` non solleva mai eccezioni |
| `app/voice_isolator.py` | separazione voce **MDX-Net** streaming (`UVR-MDX-NET-Voc_FT` via onnxruntime, sessione condivisa): STFT/ISTFT numpy, finestre 261120/passaggio 253440 a 44,1 kHz, cucitura mediata, up/down-sample 16k↔44,1k con FIR antialias, `ensure_model` con SHA256, `rtf()` |
| `app/volume_level.py` | `VolumeLeveler`: compressore/limiter streaming a frame da 20 ms (target −20 dBFS, gain 0,25–12x, attacco 0,5 / rilascio 0,08, tetto 0,95) senza look-ahead né perdita di campioni; `describe()` e contatori gain/limiter per il log |
| `app/perf.py` | contabilità del tempo per fase (`cattura`/`segmenter`/`isola`/`livella`/`motore`/`traduci`/`ogg`) con l'audio elaborato per fase, snapshot thread-safe e context manager `stage()` che non cronometra quando il pannello è chiuso |
| `app/meters.py` | `SegmentMeter`: indicatore Canvas a segmenti LED inclinati (verde/ambra/rosso), ridisegna solo i segmenti che cambiano, nessuna dipendenza |
| `app/gpu.py` | sampler GPU/VRAM multi-vendor in ctypes puro: NVML (`nvml.dll`/`libnvidia-ml.so.1`) → contatori PDH per-PID (percorsi inglesi, indipendenti dalla lingua di Windows) → `nvidia-smi`; retry dopo 60 s, note diagnostiche e `None` quando non rileva nulla (mai zeri inventati) |
| `app/waveview.py` | `WaveTap` (barre min/max/RMS da 100 ms su anello limitato, unione/spezzamento dei blocchi, scadenza per tempo) e `WaveLane` (inviluppo Canvas a asse temporale reale, un poligono per ridisegno, tacche di clipping e readout rms/picco) |
| `app/config.py` | path, HF_HOME, config.json (impostazioni salvate); ricostruisce `sys.stdout/stderr` quando mancano (pythonw) e disattiva le progress bar HF nell'app |
| `app/translate.py` | `DeepLTranslator`, `LocalTranslator` (NLLB CT2 int8 offline), mappe lingua, download/rimozione/dimensione modello locale |
| `app/hf_download.py` | patch di `huggingface_hub`: se il sistema non consente symlink (WinError 1314) il download della cache usa copia/spostamento dei blob |
| `app/diag.py` | diagnostica hardware/audio/modelli/traduzione locale/ffmpeg |
| `setup.ps1` (+ `setup.cmd`, solo dev) | bootstrap: Python portatile, pip deps, VC++ (controllo sistema poi `vendor\vcredist`), CUDA se GPU, predownload modello (`-TranslateLocal` NLLB, `-Ffmpeg` ffmpeg); `-Plan` elenca i download, `-Gui` emette marker `@@COUNT/@@STEP/@@DONE/@@ERROR` per le barre del launcher (pipe pip/download su log separati per evitare il `NativeCommandError` di PowerShell 5.1 con `*>` e `ErrorActionPreference=Stop`) |
| `build.ps1` / `build.cmd` / `clean.cmd` | packaging in `dist/` (sorgenti o `-Full`, `-Model` passthrough a setup); su clone pulito esegue setup da solo; compila `noScribeLive.exe` con `csc.exe` di .NET Framework (se presente), referenziando `System.Windows.Forms` e `System.Drawing` |
| `start.cmd` | launcher: avvia `noScribeLive.exe` se presente, altrimenti (o se manca `runtime\`) esegue `setup.ps1` da solo; resta nello zip perché è il fallback di `apply_update.cmd`. `start-debug.cmd` e `diagnostica.cmd` (console/dev) non sono distribuiti |
| `timeline.md` | Novità per versione dalla v1.0.0 (date, asset e dimensioni di ogni release) — distribuito nello zip, linkato dal README |
| `vendor/vcredist/` | 9 DLL VC++ 2015-2022 14.44.35211.0 (fallback portabile, ~1,4 MB) |
| `.gitattributes` | CRLF per `.cmd`/`.ps1`, LF per `.py`/`.md` (clone uniforme su altri PC) |
| `tools/ffmpeg/` | ffmpeg statico portatile (ignorato da git, scaricato su richiesta) |
| `runtime/python/` | Python 3.12.16 portabile + DLL VC++ accanto a python.exe (no admin) |
| `runtime/vcredist/` | DLL ufficiali VC++ per ridistribuzione (legacy, su questa macchina) |
| `models/` | cache HF flat (`cache_dir`): tiny 78 MB, base 148 MB, small 486 MB, NLLB CT2 int8 647 MB |
| `devtest/` | smoke_ui.py, pipeline.py, integration.py, file_mode_test.py, media_test.py, translate_test.py, local_translate_test.py, model_manage_test.py, model_download_test.py, model_fetch_test.py, segmenter_test.py, engine_flags_test.py, update_test.py, export_test.py, ffmpeg_test.py, tray_test.py, download_test.py, audio_fallback_test.py, wasapi_test.py, live_loopback_check.py, dshow_test.py, stdio_test.py, volume_level_test.py, perf_test.py, resample_test.py, wave_test.py, perf_live.py (screenshot pannello in sessione reale → `perf_panel.png`, usata dal README), samples/jfk.wav |

## Sorgenti audio

Tre modalità selezionabili in UI (salvate in `config.json` come `source_mode`):
- `device`: periferica di input classica (virtual cable VB-Audio/VoiceMeeter, microfono). `device_index`.
- `loopback`: audio di sistema via **WASAPI loopback**, backend primario **nativo** in
  ctypes puro (`app/wasapi.py`, nessuna dipendenza) con buffer kernel da 3 s; fallback
  automatico sulla libreria `soundcard` (ring da 1 s) se il nativo fallisce. Solo Windows,
  `loopback_index` = id endpoint WASAPI del dispositivo di riproduzione (stesso formato per
  entrambi i backend, la configurazione resta valida). Nessuna cable necessaria.
- `dshow`: audio di sistema via **DirectShow/ffmpeg** (`app/dshow.py`), `dshow_device` = nome del
  dispositivo (di solito `virtual-audio-capturer` del driver screen-capture-recorder, lo stesso
  usato da ShareX, oppure *Stereo Mix*). Richiede ffmpeg: se manca, `_start` (premendo Avvia)
  propone il download portatile; `list_devices` viene richiamato da **Ricarica**/cambio
  sorgente (ffmpeg non installato → hint dedicato). Se la lista è vuota, dopo il cambio
  sorgente o **Ricarica** parte `_offer_dshow_setup`: dialogo per ffmpeg e/o per installare
  screen-capture-recorder (download verificato SHA-256, UAC, `/SILENT`; lo script elevato
  registra anche il filtro x64) e al termine richiesta di riavvio dell'app. L'installazione
  è proposta una volta sola (`scrcap_attempted`): se il dispositivo resta assente il hint
  e un avviso mostrano il motivo ffmpeg (`last_list_error`) e i controlli da fare, senza
  riproporre il download. Se le DLL sono installate ma il filtro non è elencato,
  **Ricarica** propone `register_filters` (sola registrazione, UAC) e riporta l'esito
  (0 ok, 3 DLL mancanti, 4 regsvr32 fallito). Cattura: `ffmpeg -f dshow -i audio=<nome> -ac 1 -ar 16000
  -f s16le pipe:1` con `-rtbufsize 64M` (senza virgolette: il nome arriva a ffmpeg via
  subprocess, non via shell); un thread legge blocchi da 100 ms (s16 → float32) e
  chiama la callback. Se ffmpeg muore la sessione si ferma con l'errore (coda stderr); se
  l'avvio non produce audio entro 6 s `start()` solleva `DShowError` con il motivo.
Il loopback gira su un thread dedicato e consegna blocchi da 100 ms resamplati a 16 kHz:
il nativo legge i pacchetti da `IAudioCaptureClient` (buffer kernel da 3 s, l'OS resample a
16 kHz float32 grazie ad `AUTOCONVERTPCM`), il fallback `soundcard` usa un ring da 1 s; la
cattura DirectShow non ha bisogno di resample (ffmpeg esce già a 16 kHz).
`list_output_devices()`/`default_output_index()` enumerano prima in nativo
(`wasapi.list_render_devices`/`default_render_id`), poi con `soundcard`.
`soundcard` inizializza COM solo sul thread di import: `_ensure_com()` (CoInitializeEx) viene
chiamato prima di ogni uso su un thread diverso (enumerazione uscite, `get_microphone`).
Per l'input, se il device selezionato è WDM-KS e PortAudio non riesce ad aprirlo
(`WdmSyncIoctl`), `start()` riprova la stessa periferica per nome su WASAPI/MME.
`AudioSource.start(on_error=...)` riporta all'app l'overflow dell'ingresso (avviso, una volta
per sessione) e l'interruzione del loopback (errore fatale: la sessione viene fermata).

## Latenza e blocchi di trascrizione

Il segmenter emette un blocco quando rileva una pausa nel parlato lunga `pause_seconds`
(**Pausa**, 0,2–2,0 s, default 0,4) e, se il parlato non si ferma, al raggiungimento del
limite **Blocchi** (2–20 s, default 4, tetto rigido). Una pausa più lunga raggruppa frasi
più complete ma ritarda l'uscita; valori bassi sono più reattivi. I cali di energia a metà
frase non tagliano più il blocco (prima c'era un taglio morbido dopo il target). La coda di
silenzio oltre 0,12 s viene tagliata; il blocco conserva fino a 0,5 s di audio *precedente
all'inizio del parlato* (onset detection) ma **non ripete audio già emesso**: il chunk
successivo non si sovrappone al precedente e il blocco che rileva la voce non viene più
duplicato (era il bug all'origine dello stuttering dell'issue #4, blocchi da 100 ms ripetuti
all'inizio di ogni chunk e presenti anche nell'OGG). Il `prompt_tail` dà continuità tra
blocchi: ultimi 120 caratteri tagliati a parola intera (`trim_prompt`), passato solo ai
blocchi ≥1 s (i blocchi brevissimi con prompt tendevano a ripetere/inventare frasi).
Inoltre `collapse_repeats` elimina in `_clean_text` le sequenze di ≥3 parole ripetute
subito (loop tipici di Whisper, es. «queste due caselle queste due caselle»). Il worker
trascrive in ordine FIFO e aggiorna la UI appena il blocco è pronto (con la traduzione, se
attiva).

**Isola voce** (`voice_isolation` in `config.json`, default **false**) separa la voce con
MDX-Net (`app/voice_isolator.py`, modello `UVR-MDX-NET-Voc_FT` via onnxruntime) prima di
passare l'audio al motore: toglie musica e rumori sovrapposti, cosa che il VAD non può fare.
Costo: ~0,6x del tempo reale su CPU (i7-5820K misurato), finestra da 5,92 s (i primi ~6 s di
sessione non producono output) e ~64 MB di modello scaricato al primo uso con SHA256. La coda
finale viene scaricata e trascritta alla stop (`flush`). Non si applica alla trascrizione
**File…**, che usa l'audio del file com'è. Il **VAD interno di faster-whisper** resta sempre
attivo (`vad_filter=True` di default nel motore) e scarta silenzio/brani puri. Per un brano:
**Isola voce** + lingua parlata invece di `Auto`, `Pausa` 1,0 s e `Blocchi` 10–15 s.

**Livella voce** (`auto_level` in `config.json`, default **false**) è il compressore/limiter di
`app/volume_level.py`, applicato **dopo** l'isolamento (cascata: isolamento → livellamento →
motore/OGG) e solo in tempo reale. Regola il guadagno a frame da 20 ms verso −20 dBFS, con
attacco rapido (0,5) e rilascio lento (0,08) per evitare l'effetto "pompa", tetto a 0,95 che
impedisce la saturazione e MAX_GAIN 12x (+21,6 dB); sotto −76 dBFS (silenzio digitale) il
guadagno resta congelato. Zero look-ahead, zero campioni persi (lunghezza in/out identica,
verificata) e costo ~0. Perché esiste: **sotto ~−70 dBFS il VAD di faster-whisper scarta tutto e
non esce testo** — misurato su `jfk.wav` con `small` in CPU, a −73 dBFS l'audio grezzo dà
risultato vuoto, con il livellatore esce la frase completa (a −63 dBFS il grezzo perde
l'attacco). Nel log di sessione compaiono `livello voce attivo` all'avvio, `| livello Nx` nella
diagnostica ogni 15 s e il riepilogo finale (gain medio/min/max, frame su limiter).

La coda non ha più limite e l'audio non viene mai scartato: se il modello è più lento del
parlato la coda cresce e la barra mostra `coda N · ritardo ~Xs`; oltre 15 s compare un avviso
("il PC non tiene il passo…"). Da ~10 s di backlog la riga di stato diventa **rossa grossetta**
(`StatusLag.TLabel`, persistente finché il ritardo scende) con
`RITARDO ~Xs (coda N · buffer ~Y MB) — il PC non tiene il passo, niente audio scartato`:
il buffer float32 16 kHz costa ~64 MB/ora di ritardo, quindi nessuna ragione di limitarlo;
l'utente capisce che il realtime non regge ma l'audio esce tutto, recuperato quando la CPU
respira. Ripristinata a `Status.TLabel` allo stop (verificato in `smoke_ui.py`). Ogni blocco scrive in `logs/app.log`
`chunk Xs: infer Ys (Zx) coda Ws`. Se la GPU non si inizializza, il motore ripiega su CPU con
il modello consigliato per la macchina (`recommended_model`) e lo segnala, invece di usare il
modello scelto per la GPU (es. turbo) che su CPU sarebbe molto più lento del tempo reale.
Su CPU i modelli `medium`/`large-v3`/`large-v3-turbo` mostrano un avviso all'avvio.

**Diagnosi delle perdite** (dopo la v1.0.11): la riga di log per blocco ora include
`vad -Xs` (campioni tolti dal filtro) e ogni 15 s compare `diag audio:` con i totali:
catturati, buchi di cattura stimati, `persi_driver` (data discontinuity WASAPI), scarti del
segmenter (pre-roll, coda, blocchi corti), VAD in/out e chunk senza voce/testo. Con **Log
audio** attivo le stesse misure sono una riga al secondo in `logs/audio-<data>.txt`.
Interpretazione: catturati < tempo trascorso o `persi_driver` > 0 → si perde nella cattura;
`vad -` quasi pari al blocco → è il filtro voce; `pre`/`coda` → silenzio scartato dal
segmenter (normale, ma valori alti su parlato piano indicano soglia energia troppo alta).

## Trascrizione di file

Pulsante **File…** accanto ad Avvia (`_transcribe_file`, stato `file`). Fasi:

1. filedialog audio/video (mp3, wav, m4a, aac, flac, ogg, opus, wma, mp4, mkv, mov,
   avi, webm); se il modello manca chiede conferma e lo scarica come all'avvio.
2. Se la finestra contiene già testo, `askyesnocancel`: Sì = `_reset_content()`, No =
   aggiunge in coda, Annulla = abortisce.
3. `state="file"`, input disabilitati, `btn_toggle` diventa **Annulla** (bg rosso)
   e `file_stop` (Event) è anche
   `active_stop` (la X lo segnala). Sessione: `transcripts/sessione-file-<data>.txt`.
4. `_file_worker` (thread): `_ensure_model_ui`, `_create_engine` (fallback GPU→CPU
   condiviso con la sessione realtime), `_build_translator`, header
   (`Sorgente: File: <nome>`), `media.decode_media(path, stop=stop_event)`.
5. `Engine.transcribe_file` con `condition_on_previous_text=True`,
   `without_timestamps=False`, VAD di faster-whisper, callback di avanzamento
   (max ~3 aggiornamenti/s) e stop tra un segmento e l'altro.
6. Messaggi `file_line` (start, end, text, translation) → GUI: riga con
   `_fmt_ts(start)`, `transcript`, `cues`, file sessione, overlay. `file_done`
   (righe, durata, cancellato) o `file_error` ripristinano `idle`, pulsante Avvia e
   input; `_finish_file_ui()` azzera `file_stop`/`active_stop`.
7. Il testo prodotto è normale trascrizione: Copia/Salva/Esporta/Video funzionano come
   per una sessione dal vivo. La decodifica tiene tutto l'audio in RAM
   (~110 MB/ora a 16 kHz float32), limite accettato per file molto lunghi.

## Audio delle sessioni (debug)

- **Opzionale**: in `_start_worker` il `.txt` si crea solo con `save_session_text`
  e l'OGG solo con `save_session_audio`; **entrambi spenti di default** (scelta
  esplicita, persistita). Caselle **Salva log testo** e **Salva audio OGG 128 kbps**
  nella riga *Opacità testo*, disabilitate durante una sessione. Con entrambe spente
  nessun file viene creato (restano Copia/Salva/Esporta). Anche la trascrizione di un
  file rispetta il toggle del log testo.
- `OggRecorder` (`app/session_audio.py`) creato in `_start_worker` prima dell'header,
  accanto al `.txt`: stesso stem, estensione `.ogg`; **bitrate libopus 128 kbps**, il
  nome è scritto nell'header
  (`Audio: … (Opus mono 128 kbps, chunk inviati al motore)`).
- Nel worker, per ogni blocco con ≥4000 campioni, `feed` è il blocco intero, o l'uscita di
  `VoiceIsolator.process(feed)` se **Isola voce** è attivo; lo stesso `feed` va a
  `eng.transcribe(...)` e a `recorder.write(...)`: il modello riceve esattamente il PCM
  salvato in OGG. Blocchi troppo corti (`worker_short`) non arrivano al motore e non vengono
  scritti; con l'isolamento attivo i blocchi in riempimento della finestra non producono
  output e vengono saltati (nessun campione perso).
- L'OGG è Opus mono (container 48 kHz, sorgente 16 kHz); dura quanto il parlato
  effettivamente trascritto, non quanto la cattura. Scrittura e chiusura sono nel
  `finally` del worker; errori di registrazione sono loggati e non fermano la sessione;
  se l'avvio audio fallisce il recorder viene chiuso prima del messaggio `failed`.
- I file restano in `transcripts/` (ignorata da git): utili per riascoltare ciò che il
  motore ha effettivamente ricevuto (VAD compreso). I "salti" nell'OGG sono quindi in parte
  attesi (il VAD toglie i silenzi), non sono prova di perdita nella cattura.
- **Diagnostica campioni** (dopo la v1.0.11): `app/audio_diag.py` conta la pipeline per
  stadio con l'identità
  `capture_samples = seg_out + seg_drop_pre + seg_drop_tail + seg_drop_short`,
  `seg_out = worker_short + vad_in`, `vad_in = vad_out + vad_removed`.
  `_on_audio` conta i campioni ricevuti e stima gli stalli della cattura (>0,5 s sull'orologio);
  `audio.py` intercetta `warnings.showwarning` e conta i `data discontinuity` di soundcard
  (campioni persi dal driver WASAPI); il `Segmenter` conta pre-roll/coda/blocchi corti
  scartati; il worker conta VAD in/out, chunk senza voce, chunk senza testo e campioni OGG.
  Riepilogo `diag audio:` ogni 15 s e a fine sessione in `logs/app.log`; con la casella
  **Log audio** (`save_audio_diag`, default off) anche una riga al secondo in
  `logs/audio-<data>.txt`. Utile per capire se il parlato manca per cattura (buchi/persi_driver),
  filtro voce (`vad -Xs`) o segmentazione (`pre`/`coda`).
- **Blocchi ripetuti** (v1.0.13): `capture_repeats`/`capture_repeat_samples` contano i blocchi
  identici consecutivi in cattura e `feed_repeats` i chunk identici all'ingresso del motore;
  in `AudioDiag.line`/`summary` compaiono come `ripetuti N (Xs)` (cattura) e `N ripetuti`
  (motore). Dopo 5 blocchi identici l'app avvisa in UI. Origine della issue #4-bis: gli OGG
  "da microfono" del 2026-12-02 23:32/23:33 sono un blocco da 100 ms ripetuto per tutta la
  sessione (corr 0,95 a 0,100 s, quasi silenzioso, picco −33 dBFS), quindi il motore
  trascrive sempre la stessa cosa; la sessione loopback del 21:40 è invece pulita.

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

## Finestra sovrapposta (opzionale)

Casella **Testo sovrapposto** nella barra in alto (`overlay_var`): apre un `Toplevel`
sempre in primo piano, **senza bordo** (`overrideredirect(True)`), con la trascrizione che
scorre (traduzione in blu corsivo). Non compare nella barra delle applicazioni/Alt-Tab.

- Trasparenza: slider **Opacità testo** (30–100%) nella riga *Opacità testo* della
  finestra principale (usabile anche a sessione avviata, `_on_overlay_alpha` con salvataggio
  debounce 300 ms), tasto destro → *Opacità 100–30%*, oppure `Ctrl+rotella` (±0,05);
  clamp 0,3–1,0, applicata con `attributes("-alpha")`; slider ed etichetta percentuale
  restano sincronizzati con tutte le vie (già in `_overlay_set_alpha`).
- Spostamento/ridimensionamento senza cornice: trascinando il testo si sposta la finestra;
  sui bordi (7 px, cursore `size_*`) si ridimensiona da qualsiasi lato/angolo, minimo 320×90
  applicato anche nel codice; geometria salvata con debounce 600 ms (`overlay_geometry`),
  *Ripristina* torna a `720x230+120+520`.
- Stato (`overlay_enabled`), geometria e opacità (`overlay_alpha`) in `config.json`;
  alla riapertura la finestra ricompare com'era (apertura ritardata di 400 ms all'avvio).
- Contenuto: testo del widget nero senza timestamp, auto-scroll, trim a 300 righe;
  all'apertura ripopola le ultime 60 frasi di `self.transcript`. Aggiornata dal messaggio
  `line` insieme alla UI principale (solo per la sessione in corso, errore/metadati esclusi).
- Chiusura solo dal menu destro (*Chiudi finestra*) o deselezionando la casella (niente X,
  il bordo non c'è) → `overlay_enabled=False` salvato.

## Pannello prestazioni (opzionale)

Casella **Prestazioni** nella barra in alto (`perf_var`, chiave `perf_panel`, default
`false`): `Toplevel` con indicatori a segmenti LED (`app/meters.py`) aggiornati ogni secondo
(`PERF_INTERVAL_MS = 1000`), diviso in quattro gruppi.

- **Sistema**: CPU/RAM di sistema e del solo processo, GPU/VRAM con l'etichetta della fonte
  (`NVML` / `contatori Windows` / `nvidia-smi`) — sampler in `app/gpu.py`, thread separato,
  riga vuota con il motivo se la GPU non è rilevabile (mai zeri inventati).
- **Moduli**: un indicatore per fase `app/perf.py` (`cattura`/`segmenter`/`isola`/`livella`/
  `motore`/`traduci`/`ogg`) in `s/s` con media mobile ~4 s (`PERF_EMA_ALPHA = 0.25`) e fattore
  realtime `x rt` sui totali di sessione; sotto, i pesi dei modelli caricati.
- **Sessione**: le quattro righe di solo testo (`_perf_text_row`) che stavano nella vecchia
  finestra Statistiche — stato (`ferma`/`caricamento`/`attiva · MM:SS`), ultima frase
  (`elapsed`/`durata`/`x realtime` da `self.last_perf`), media latenza (ultime N di
  `self.latencies`), frasi · scartati (`len(self.transcript)` · `self.dropped`).
- **Forma d'onda**: `app/waveview.py` (3 corsie, 8 s, bucket da 100 ms), tap inseriti solo con
  il pannello aperto.
- Stato in `config.json` (`perf_panel`); la finestra Statistiche e `stats_enabled` non esistono
  più (rimosse il 2026-12-03: duplicavano il gruppo Sistema). Le prestazioni per frase continue
  a essere registrate nel handler `line` (`elapsed`, `duration`).

## Chiusura in tray (opzionale)

Casella **Chiudi in tray** nella barra di stato (`tray_var`, in basso a destra): con
l'opzione attiva la X nasconde la finestra principale (`withdraw`) e l'app resta in
ascolto; la finestra sovrapposta, se attiva, resta visibile.

- `app/tray.py`: `Tray` crea un `pystray.Icon` (immagine 64×64 generata con Pillow,
  "nS" + pallino blu) con menu *Mostra* (default, doppio clic) ed *Esci*; `icon.run()`
  in thread demone, `stop()` ferma e joina. `available()` verifica pystray/Pillow.
- I callback del tray girano nel thread dell'icona: mettono solo `("tray_show")`/
  `("tray_quit")` in `self.ui_q`, gestiti sul thread Tk da `_handle_ui_msg`
  (`_show_from_tray`/`_quit`); `_pump_ui` si ferma se `_closing`.
- `_on_close` → se l'opzione è attiva crea l'icona (`_ensure_tray`, con avviso se la
  dipendenza manca) e nasconde; altrimenti `_quit` (stop sessione, stop icona, save,
  destroy). Attivando la casella l'icona compare subito; disattivandola viene rimossa.
- Stato in `config.json` (`close_to_tray`, default `False`); nessuna icona all'avvio
  finché non si attiva l'opzione o si chiude.
- Dependency: `pystray==0.19.5` + `pillow==13.0.0` in `requirements.txt` (installate da
  `setup.ps1`); su installazioni esistenti serve `setup.cmd` per aggiornarle.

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

### Pannello Video… (ffmpeg integrato)

Pulsante `Video…` accanto a Esporta… (solo a sessione ferma e con cue presenti):

1. ffmpeg assente → `askyesno` per download portatile (~170 MB) in `tools\ffmpeg`
   (BtbN `ffmpeg-master-latest-win64-gpl.zip`; si copia solo `ffmpeg.exe` + eventuali
   DLL del `bin`); progresso in stato; in alternativa `setup.cmd -Ffmpeg`.
2. `askopenfilename` video → `askyesnocancel`: Sì = burn-in (ricodifica, audio copy),
   No = traccia soft (`-map 0 -map 1 -c copy`, `mov_text` per MP4/`srt` per MKV).
3. `_ask_export_offset()` (stesso offset memorizzato dell'export) e SRT generato con
   `export.build(".srt", cues, offset)`.
4. `ffmpeg.render` in thread: SRT in dir temporanea (`subs.srt`, cwd=dir così il filtro
   `subtitles=subs.srt` non richiede escaping), `-progress pipe:1`, parsing `out_time`/
   `speed` ogni 0,5 s verso lo stato; output default `<video>_sottotitolato.mp4|mkv`,
   errori con ultime righe di log in messagebox. `CREATE_NO_WINDOW` per niente console.
5. Pulsante disabilitato durante il render (`_rendering`); messaggi `render_*` su `ui_q`.

## Finestra del testo (Pulisci)

Pulsante **Pulisci** (scorciatoia **Ctrl+L**) accanto a Salva: chiede conferma e svuota il
testo a schermo, `self.transcript` (usato da Copia/Salva/sovrapposta), i cue di export,
`prompt_tail`, contatori/latenze e il contenuto della finestra sovrapposta. La sessione in
corso continua: le nuove frasi ricompaiono da zero. Il file di sessione in `transcripts/`
resta com'è (log completo della sessione). A finestra già vuota mostra "Niente da pulire".

## Adattamento hardware (requisito permanente)

- GPU: `float16` (fallback `int8_float16`, `int8`), `beam_size=2`; se mancano le lib CUDA → ripiego automatico su CPU con avviso.
- CPU: `int8`, thread = core fisici − 1 (un core resta alla cattura/UI, così il motore non
  affama il thread audio), funziona anche senza AVX; AVX2/AVX512 usati se presenti.
  All'avvio `config.py` imposta `OMP_WAIT_POLICY=PASSIVE` (OpenMP non fa spin-wait e non
  tiene occupati i core tra le chiamate CT2); i thread di cattura (callback PortAudio e
  loop del loopback) vengono portati a `THREAD_PRIORITY_HIGHEST`.
- Modello auto: GPU ≥4 GB VRAM → `large-v3-turbo`; GPU <4 GB VRAM o RAM <7.5 GB → `small`; CPU ≥8 core fisici → `medium`; altrimenti `small`.
- `setup.ps1 -Model auto` replica la stessa scelta e predownloada il modello.
- Traduzione locale (NLLB): segue la scelta Motore (CPU/GPU); su GPU usa i compute type
  float16/int8 e ripiega sulla CPU se CUDA/VRAM non sono disponibili.
- Preferenza CPU/GPU salvata in `config.json`; `auto` risolve a GPU quando disponibile.

## Distribuzione (clone, build, release)

- **Clone + build**: `git clone` → `build.cmd`. `build.ps1` esegue `setup.ps1` se manca
  `runtime\` (o i modelli con `-Full`), poi `py_compile` e zip in `dist\`; `-Model` viene
  passato a setup (es. `build.cmd -Model tiny` per un test veloce). Compila anche
  `noScribeLive.exe` da `launcher\launcher.cs` con `csc.exe` (.NET Framework 4, presente
  su Windows 10/11); se manca, il build prosegue senza exe (solo `start.cmd`).
- **Release**: zip leggero allegato a una GitHub Release con **solo** `app/`, `launcher/`,
  `vendor/`, `setup.ps1`, `start.cmd`, `README.md`, `timeline.md` e `noScribeLive.exe`
  compilato dal launcher. Gli script dev (`setup.cmd`, `start-debug.cmd`, `diagnostica.cmd`)
  e `handoff.md` **non sono più distribuiti** (restano nel repo): sull'PC di destinazione
  basta doppio clic su `noScribeLive.exe` (o `start.cmd`), che esegue `setup.ps1` al primo
  avvio (Internet necessario solo la prima volta). I messaggi dell'app che citavano
  `setup.cmd` rimandano a `setup.ps1` (tasto destro → Esegui con PowerShell) o ai pulsanti
  della UI: `app/audio.py`, `app/translate.py`, `app/main.py` (tray), `app/diag.py`,
  `setup.ps1` (riga finale), README.
  `clean.cmd`/`build.cmd` non includono `runtime`, `models`, `tools`.
- **Launcher**: exe .NET (PE32, gira su x64) `winexe` senza console; se `runtime\python\pythonw.exe`
  manca (o esiste `.setup-failed`) esegue prima `setup.ps1 -Plan -Gui` nascosto per leggere i
  componenti/dimensioni, mostra una finestra di conferma, poi `setup.ps1 -Gui` nascosto con
  barra generale, barra del passo (dimensione file/cartella via polling), log e Annulla; al
  successo cancella `.setup-failed` e avvia `pythonw app\main.py` con `HF_HOME=models`,
  `HF_HUB_DISABLE_SYMLINKS_WARNING=1`, `PYTHONNOUSERSITE=1` e working dir della cartella.
  Errori in MessageBox con il dettaglio; un setup fallito viene riproposto all'avvio successivo.
  Non firmato: possibile avviso SmartScreen (documentato nel README).
- **VC++**: `setup.ps1` controlla prima le 9 DLL in `System32` (se tutte presenti non fa
  nulla); altrimenti copia il set completo da `vendor\vcredist` accanto a `python.exe`
  (versione coerente, nessun admin); se mancano anche lì → errore con istruzioni.
- **Line endings**: `.gitattributes` forza CRLF per `.cmd`/`.ps1` e LF per `.py`/`.md`,
  così il clone su altri PC produce script eseguibili senza sorprese.
- **ffmpeg**: non è nel pacchetto; download on demand (pannello o `setup.cmd -Ffmpeg`).
- **Symlink HF**: su Windows senza privilegio symlink (o senza Developer Mode) `huggingface_hub`
  può fallire con `WinError 1314`; `app/hf_download.py` sostituisce `_create_symlink` con
  copia/spostamento dei blob (importato da `translate.py` e dai comandi di `setup.ps1`), così
  clone/build e download dalla UI funzionano ovunque. `setup.ps1` controlla `$LASTEXITCODE`
  dopo pip e ogni download: un errore ora interrompe il setup invece di stampare "completato".

## Download (wget/curl/PowerShell)

I file grossi (Python portatile, ffmpeg) passano da `app/download.py` (`download(url, dest,
progress=None)`), che prova in ordine:

1. **wget** (`-c -q --tries=3 --timeout=30 -O dest url`): ripresa da file parziale e retry;
   usato se presente nel PATH (es. Git for Windows/MSYS). Nota: in PowerShell `wget` è un
   alias di `Invoke-WebRequest`, per questo `setup.ps1` cerca solo `-CommandType Application`.
2. **curl.exe** (`-L -sS -C - --retry 3 --retry-delay 2 --connect-timeout 30 -o dest url`):
   presente di default su Windows 10 1803+/11; riprende il parziale lasciato da wget.
3. **urllib** (fallback puro Python, riparte da zero).

Il progresso è letto dalla dimensione del file (polling ogni ~0,3 s), così funziona anche
con wget/curl silenziosi. `ffmpeg.download_ffmpeg` usa l'helper (errori come `FFmpegError`);
`setup.ps1` ha la stessa catena nella funzione `Download-File` per il runtime Python.
`pip` e `huggingface_hub` gestiscono da soli i propri download (retry/resume interni).

## Build e clean

- `build.cmd` → `dist\noscribe-live-<data>.zip` con app + launcher + script + README/handoff
  (senza runtime/modelli/devtest) e `noScribeLive.exe` compilato quando c'è `csc.exe`.
- `build.cmd -Full` → include anche `runtime\` e `models\` (pacchetto autonomo).
- Se `runtime\` manca (o `models\` con `-Full`) il build esegue `setup.ps1` e scarica il necessario.
- `clean.cmd` → rimuove `__pycache__`, file in `logs/`, `config.json`, `dist\` (non tocca `transcripts\`).
- Il build esegue `py_compile` su `app\*.py` prima di impacchettare.

## Test (ultima esecuzione: tutti OK)

- **2026-12-07 20:55, release v1.0.27**: build da HEAD `e2f4edc` →
  `dist\noscribe-live-20261207-2051.zip` (**770.144 byte**, 46 file). Gate privacy
  `./runtime/python/python.exe devtest/zip_scan.py dist/noscribe-live-20261207-2051.zip` →
  `elementi vietati: nessuno`, `occorrenze sporche: nessuna`, **SCAN OK**. Contenuto confrontato col
  git: `app/main.py`, `app/streaming.py`, `app/session_log.py`, `app/audio_diag.py`, `app/update.py`
  **byte-identici a HEAD**. Tag `v1.0.27` (oggetto `70dbbba` → commit `e2f4edc`) spinto. Release via
  REST (token da `git credential fill`, mai stampato; id **472806633**), asset con `--http1.1` al
  primo colpo → `201`, stato `uploaded`, id **847118907**, `size` 770144 = file locale.
  **Riverifica**: ridownload → sha256 `f07e3ae58ee851c0a51e62b3dc25741f1350445b39efd207b1854c802cb76cd8`
  **identico** alla build, `zip_scan` sul file scaricato = **SCAN OK** (46 file),
  `GET /releases/latest` **senza token** → `v1.0.27`, `draft False`, asset `uploaded`. Suite verde la
  stessa sera (25/25 rc=0, voce qui sotto).

- **2026-12-07 20:39-20:49, soglia del segmenter + registro per sessione (v1.0.27)**: suite
  **25/25 rc=0** (le 24 della v1.0.26 + il nuovo `session_log_test`) eseguita **in fila** con
  `./runtime/python/python.exe -u` (`OMP_NUM_THREADS=4`), log in `devtest/out/`. Sensibili al
  cambiamento e verdi: `segmenter_test` (**+4 casi**: 8 livelli → ≥85% passato, chunk ≤6,3 s,
  identità `seg_samples = out+pre+tail+short`, silenzio 120 s → 0 chunk **e** 0 flush, tono continuo →
  flush di sicurezza, stesso materiale a 0,2×/1×/3×), `pipeline`, `integration`, `profile_live_test`
  (la prova dei tetti col motore vero usa il `Segmenter`: stessi verdetti `parlato/musica`),
  `preanalysis_test`, `perf_test`, `smoke_ui`, `problems_test`. `session_log_test` **nuovo, 11 casi**
  (script di test in `devtest/out/` rimosso a fine corsa, `LOGS_DIR` deviato su
  `devtest/out/logs-test`).
  Prima/dopo sul bug, misurato (`speech_like` = 120 s, rms target, picchi 0,15, pause da 60 ms):
  `rms 0.004/0.01/0.02/0.03/0.04 → 25% al motore prima, 98-99% adesso · rms 0.08/0.15 invariati al
  100% · silenzio 0.0005 per 120 s → 0 chunk (non 6 flush da 20 s: la rete si sveglia solo se il
  segnale c'è)`.
  Verifica rapida della formattazione: `_perf_line()` →
  `tempi per stadio: cattura audio 0.2s (0.00x rt, 1) · motore di trascrizione 3.5s (0.17x rt, 1)`.

- **2026-12-06 19:27, release v1.0.26**: HEAD `d177d12` (albero pulito, già spinto) →
  `powershell -File build.ps1` → sintassi OK, `noScribeLive.exe` compilato,
  `dist\noscribe-live-20261206-1926.zip` (**762.719 byte**). Gate privacy
  `./runtime/python/python.exe devtest/zip_scan.py dist/noscribe-live-20261206-1926.zip` → `45 file`
  (il 45° è `app/tooltip.py`), radici `README.md app launcher noScribeLive.exe requirements*.txt
  setup.ps1 start.cmd timeline.md vendor`, `elementi vietati: nessuno`, `occorrenze sporche: nessuna`,
  **SCAN OK**. Contenuto confrontato con git: `app/main.py`, `app/tooltip.py` e `app/update.py`
  dentro lo zip sono **byte-identici a HEAD**. Tag `v1.0.26` (oggetto `c10f611` → commit `d177d12`)
  spinto. Release via REST (token da `git credential fill`, mai stampato; id **471430191**) e asset
  caricato con `--http1.1` al primo tentativo → `201`, stato `uploaded`, id **842060800**,
  `size` 762719 = dimensione locale. **Riverifica**: ridownload da
  `github.com/.../releases/download/v1.0.26/noscribe-live-20261206-1926.zip` → sha256
  `57f78c7c8c2edb33d75a3563936033f1d1d28e1d6fda30d22da1f2d13bcb1301` **identico** allo zip di build,
  `zip_scan` sul file scaricato = **SCAN OK**, 45 file. `GET /releases/latest` **senza token** →
  `v1.0.26`, `draft False`, asset `uploaded`. Suite verde la stessa sera (24/24 rc=0, voce sotto).

- **2026-12-06 18:38-18:52, palloncini d'aiuto (v1.0.26)**: suite **24/24 rc=0** (i 23 della v1.0.25 +
  il nuovo `tooltip_test`) con `./runtime/python/python.exe -u`, log in `devtest/out/`;
  `problems_test` rieseguito dopo l'aggiunta del caso 12b (**18 casi**, rc=0 alle 18:52).
  `devtest/tooltip_test.py` **nuovo, 15 casi**: `palloncini agganciati: 39`, **copertura** (ogni
  `ttk` della finestra e' agganciato o suo genitore), **testi puliti** (nessun percorso
  locale e nessuna chiave nei 39 testi), comparsa dopo 420 ms con posizione dentro lo schermo
  (`1564,22 348x153`), chiusura su `Leave` e su clic, due passaggi rapidi = nessun palloncino residuo,
  **uno solo alla volta**, **testo dinamico** Avvia/Ferma, palloncini attivi con i controlli bloccati
  (`_set_inputs_enabled(False)`), riga di stato con aiuto, **battito vivo col palloncino aperto**
  (10 giri, dal log), `hide_all()` = nessuna finestra orfana, uscita = palloncini chiusi +
  `after_cancel(self._pump_after)` (verificato sul testo di `_quit`). **Attenzione a lanciarlo in
  parallelo con un altro test con finestra**: `Enter`/`Leave` sintetici fanno capo al **puntatore reale**
  (`winfo_pointerx/y`), quindi con due app Tk aperte sullo stesso desktop il caso 6 ha fallito una
  volta («il palloncino resta dopo il Leave») e passa da solo (riverificato 18:52). Da qui in poi la
  suite va eseguita **in fila**, come sempre.
  Dopo il fix di `_dur_text` e della guardia `capture_stall`: `grep -c "Nessun campione"
  devtest/out/tooltip_test.log` = **0** (prima, con `state="running"` senza filo, la riga compariva in
  finestra con secondi da epoch).
  `./runtime/python/python.exe -c` su `main._dur_text`:
  `0 s · 8 s · 89 s · 1,5 min · 3,5 min · 59,9 min · 1 h 30 min` (il `%.1f` iniziale dava
  «60.0 min» a 3599 s, ora l'ora scatta prima dei 60 minuti).

- **2026-12-06 17:48, release v1.0.25**: HEAD `1dc19ee` (albero pulito, già spinto) →
  `powershell -File build.ps1` → sintassi OK, `noScribeLive.exe` compilato,
  `dist\noscribe-live-20261206-1748.zip` (**755.777 byte**). Gate privacy
  `./runtime/python/python.exe devtest/zip_scan.py dist/noscribe-live-20261206-1748.zip` →
  `44 file`, radici `README.md app launcher noScribeLive.exe requirements*.txt setup.ps1
  start.cmd timeline.md vendor`, `elementi vietati: nessuno`, `occorrenze sporche: nessuna`,
  **SCAN OK**. Tag `v1.0.25` (oggetto `740c404` → commit `1dc19ee`) spinto. Release creata via
  REST (token da `git credential fill`, mai stampato; id 471360741) e asset caricato: il primo
  `POST` su `uploads.github.com` è caduto con `curl` exit 56 lasciando un asset in stato
  `starter`, **cancellato** (`DELETE /releases/assets/<id>` → 204) e ricaricato con `--http1.1`
  → `201`, stato `uploaded`, id 841745905. **Riverifica**: ridownload da
  `github.com/.../releases/download/v1.0.25/noscribe-live-20261206-1748.zip` → sha256
  `5b1f27a5bffb0ea418c0c740a968c58422c35639411b782260b2b704107a6493` **identico** allo zip di
  build, `zip_scan` sul file scaricato = **SCAN OK**, 44 file. Suite verde la stessa ora
  (23/23 rc=0, vedi la voce 16:00-16:20 qui sotto).

- **2026-12-06 16:00-16:20, «il programma non può avere problemi senza avvisare»**: suite completa
  **23/23 OK** eseguita di seguito con `./runtime/python/python.exe -u` (log in `devtest/out/`):
  `problems_test` · `refine_test` · `smoke_ui` · `integration` · `pipeline` · `profile_live_test` ·
  `segmenter_test` · `preanalysis_test` · `export_test` · `file_mode_test` · `translate_test` ·
  `stdio_test` · `audio_fallback_test` · `dshow_test` · `wave_test` · `volume_level_test` ·
  `resample_test` · `media_test` · `perf_test` · `tray_test` · `update_test` · `engine_flags_test` ·
  `voice_isolator_test` — tutti **rc=0**. `problems_test` **OK** (17 casi: riga + etichetta fissa +
  colore per guaio, deduplica con conteggio, spegnimento dell'avviso quando la condizione finisce,
  `RITARDO` non schiacciato, filo morto, perdite driver, file di sessione non scrivibile, resoconto
  `Sessione conclusa · 2 avvisi in finestra`, sessione pulita = niente resoconto, sessione muta =
  «nessuna riga», pump che sopravvive all'eccezione, `report_callback_exception`, `_reason` →
  «il disco e' pieno», riga col timbro vecchio scartata). `refine_test` **OK** col caso nuovo 9
  («copia non riuscita: testo dal vivo intatto»). `integration` **OK** dopo la correzione della
  race di test (aspetta anche `ui_q` vuota: l'ultima riga di una sessione finiva nella finestra e
  nel file della successiva) — **già verificato rotto anche su `HEAD`** (`git show HEAD:app/main.py`),
  quindi non è una regressione di questo lavoro.
  **`config.json` dell'utente**: i quattro test che lo toccano ora lo ripristinano via `atexit`;
  file reale verificato a fine suite — 30 chiavi, `translate_provider=deepl`, `auto_profile=True`,
  `refine_final=True`, chiave DeepL `…436:fx` (prima della correzione era rimasto `none`/`False`,
  ripristinato).

- **2026-12-06 15:14-15:25, rifinitura a fine sessione** (`Rifinisci` + casella
  **Rifinisci alla fine**): `refine_test` **OK** — buffer int16 fedele alla cattura
  (960.000 campioni per 60 s, picco 0,200), innesco solo su `musica`/`continuo`, **domanda
  `Rifinitura` prima dello scambio** («SÌ = sostituisco» / «NO = tieni»), copia
  `-dal-vivo.txt` scritta solo con il Sì, risposta **No** = testo e file intatti, pulsante
  manuale, casella spenta = niente automatico, sessione corta (< 45 s) = niente, finestra a
  20 minuti = 13 righe vive mantenute + 1 rifinita con offset 50 s, annullamento = testo
  invariato e nessuna domanda, motore che solleva = niente scambio. `smoke_ui` **OK** (casella
  in `_input_widgets`, default True, `Rifinisci` disabilitato durante una sessione, guardia
  «Niente da rifinire» senza sessione) **e ora ripristina `config.json` com'era all'ingresso**
  (verificato: provider `deepl`, chiave `…436:fx`, `auto_profile` True, 30 chiavi).
  `file_mode_test` · `engine_flags_test` · `segmenter_test` · `preanalysis_test` · `integration`
  · `pipeline` · `profile_live_test` tutti **OK**. Costo rifinitura misurato con
  `devtest/refine_cost.py`: 213 s di Nekron → 29,3 s muro / 93,2 s CPU. Log in `devtest/out/rf_*.log`.


- **2026-12-06 15:10, dopo `Blocchi` a 20 s e il tetto dell'utente che non viene abbassato**:
  `profile_live_test` **OK** con la sessione nuova (musica con `Blocchi`=20 → Segmenter
  `max 320000` = 20 s, riga «musica, tetto tuo · blocco 20s», **nessuna prova motore**), e
  `smoke_ui` · `segmenter_test` · `engine_flags_test` · `file_mode_test` · `preanalysis_test`
  tutti **OK** (log in `devtest/out/`).

- **2026-12-06 14:20, su `2feeb76` + modifiche ai soli commenti/documenti** (profilo auto,
  tetti a 12 s, isolatore bypass): rieseguiti uno per uno con output su file, tutti **OK** —
  `profile_live_test` (parlato: `iso_bypass` False; musica: tetto in `pre.CAPS` e `iso_bypass`
  True), `smoke_ui` (**nessun kwarg `prompt`** arriva al motore), `preanalysis_test`
  (`preanalysis OK`, finestre e margine del trial su 36 s), `engine_flags_test`,
  `segmenter_test`, `file_mode_test`, `integration`, `pipeline`. Log in `devtest/out/`.


- **2026-12-06 12:02, su HEAD `902a892`** (nessun cambiamento da rilasciare: `git diff
  --name-only v1.0.24..HEAD` → **solo `handoff.md`**, `app/` identico alla zip pubblicata):
  `translate_test` · `preanalysis_test` · `segmenter_test` · `engine_flags_test` · `smoke_ui` = **OK**;
  `devtest/zip_scan.py dist/noscribe-live-20261206-1140.zip` = **SCAN OK**.

- **Gate di rilascio**: `./runtime/python/python.exe devtest/zip_scan.py dist/<zip>` →
  `radici`, `elementi vietati` (config.json, handoff, devtest, runtime/models, `*.pyc`, `__pycache__`),
  e ricerca di `Users\`, percorsi `C:/Users`, share `\\`, **più i valori del `config.json` locale**
  (chiave DeepL, `loopback_index`, `dshow_device`) e il nome utente **a parola isolata** — la prima
  versione dava 2 falsi positivi perché «labor» è dentro «elaborazione»/«collaborato».
  Esito 2026-12-06 su `noscribe-live-20261206-1140.zip`: `44 file`, `nessuno` vietato,
  `occorrenze sporche: nessuna`, `SCAN OK`.

- **2026-12-06 11:40 (v1.0.24, DeepL)** → `devtest/translate_test.py` verde: header
  `authorization == "DeepL-Auth-Key abc:fx"` su `api-free.deepl.com` e `DeepL-Auth-Key plain-key`
  su `api.deepl.com`, **`auth_key` assente nel corpo**, `403` → `TranslationError` con il messaggio
  del server («bad or missing key») e `456` → «quota DeepL esaurita».
  **Prova con l'API reale** (chiave gratuita `…:fx` dell'utente, endpoint `api-free`):
  `POST` con la chiave **nel corpo** → `HTTP 403` + «Missing Authorization header»; **nell'header**
  → `HTTP 200` «Ciao mondo», `/v2/usage` → `character_count 0 / limit 1000000`. Chamata la classe:
  EN→IT e IT→EN corretti, testo vuoto → `""`, chiave inventata →
  «chiave API DeepL non valida (Forbidden. You can find more info in our docs…)».
  ⚠️ Lezione: il mock HTTP era verde con l'assert vecchio, quindi dimostrava solo che il codice
  faceva ciò che l'assert diceva. I contratti con servizi esterni vanno ri-provati dal vivo, non
  solo col mock.

- **2026-12-05 09:07 (riesame post-rilascio, stesso HEAD di `b4b5986`)**: `integration.py` verde
  (`integration OK`, 4 sessioni, `errori dialog: []`) e `profile_live_test.py` verde con **output
  identico** a quello delle 01:12 (parlato `max 128000` + 0 prove motore, musica `max 96000` +
  trial `(6.0, False)`); `config.json` confrontato byte per byte prima/dopo il run → **invariato**
  (il test lo ripristina davvero). Verificato anche che fra il tag `v1.0.23` (`65c799f`) e HEAD
  `app/` **non è cambiato nulla** (`git diff --name-only 65c799f..HEAD -- app` vuoto): i 4 commit
  successivi toccano solo `devtest/` e `handoff.md`, quindi **nessuna nuova release necessaria**.

- `runtime/python/python.exe -m py_compile app/*.py devtest/*.py`
  - **2026-12-05 01:20**: rieseguito, verde. La prima volta (00:55) il claim era **falso**:
    `devtest/band_audit.py` aveva un `if f == 5333.0:` senza corpo (stub di misura lasciato a
    metà) e `py_compile` falliva con `IndentationError` → rimosso in `4565782`, script rieseguito
    completo (isolatore + mel + resample + A/B tiny) con gli stessi numeri del 2026-12-04.
- `app/diag.py` → CPU 4/4, RAM 4 GB, GPU assente, modello `small`, tiny+small+NLLB in cache, traduzione locale "presente"
- `devtest/smoke_ui.py` → UI OK; **pannello Modelli…**: 6 righe, stato "in uso · 2 MB" e "non installato · ~1.5 GB", passaggio a `tiny`, pulsanti disabilitati durante `loading`, chiusura; **consenso modello mancante**: con modello non installato e risposta «No» lo stato resta `idle` e il messaggio contiene "non è ancora"
- **launcher WinForms** → compilato con `csc` (`/r:System.Windows.Forms.dll /r:System.Drawing.dll`) senza errori; `setup.ps1 -Plan -Gui` → `@@PLAN|Dipendenze Python|230686720` (runtime e modello `small` già presenti su questa macchina); con `-Model large-v3-turbo` aggiunge `@@PLAN|Modello Whisper large-v3-turbo|1730150400` (nuovo `Test-RepoReady`: considera non pronti i modelli con `*.incomplete` o senza `refs\main`/`snapshots`); `setup.ps1 -Gui -NoGpu` → `@@COUNT|2`, due `@@STEP` (deps/model) e `@@DONE`; corretto il `NativeCommandError` vuoto di PowerShell 5.1 usando `Start-Process` con log separati per pip e download
- `devtest/smoke_ui.py` (dettaglio) → switch provider (Nessuna/Locale), label "modello pronto (647 MB)", btn chiave disabilitato; flusso Rimuovi→Scarica con funzioni simulate (stato, label e pulsante corretti); Esporta con 0 cue → "Niente da esportare", con 2 cue fake e offset 10 s (simpledialog mock) → VTT con tempi spostati, `export_offset` salvato, status con offset; Video… con render mockato (soft, offset 5 s) → SRT spostato passato a ffmpeg, output creato, status e pulsante ripristinati; **overlay**: toggle on → Toplevel creato e `overlay_enabled=True`, `overrideredirect()` attivo, riga+traduzione presenti, alpha 0,65 applicata, **slider Opacità** sincronizzato (var 0,65, label "65%"), set 0,55 via slider → alpha 0,55 e cfg aggiornato, ritorno a 0,65, drag simulato (+30,+20) e resize dall'angolo `se` (+20,+15) con `_overlay_press/_overlay_drag_move/_overlay_release`, geometria `500x150+200+300` salvata dopo il debounce, chiusura → widget distrutto e flag False; **opzioni sessione**: `collapse_repeats`/`trim_prompt` verificati, default `save_session_text`/`save_session_audio` = false, toggle on/off persistito, `OggRecorder` con bitrate 128 kbps e file OGG non vuoto; **tray** (Tray finto): toggle on → icona creata e `close_to_tray=True`, chiusura → finestra `withdrawn` e app viva, `tray_show` → `normal`, `tray_quit` → app distrutta e icona fermata; **Pulisci**: con testo+cue+overlay presenti → tutto svuotato (testo, `transcript`, cue, overlay) e status "Finestra pulita", secondo click → "Niente da pulire"; **download modello**: `model_dl` → status "Scarico modello medium…" e `_pump_ui` con dimensione reale (MB), `model_ready` → "Carico modello medium…" e `_model_dl_dir` azzerato; **coda**: 16 blocchi da 1 s accodati → `backlog_s=16`, nessuno scartato e avviso "ritardo" emesso una volta; **Blocchi/Filtro voce/Soglia/Pausa**: combo popolata (default 4 s), cambio a 10 s persistito, checkbox VAD salvato in `config.json`, slider abilitato solo col filtro attivo e soglia 0,30 persistita (label `0,30`), combo **Pausa** con default da `pause_seconds` e cambio a 1,0 s persistito (poi ripristinato a 0,4)
- `devtest/segmenter_test.py` → tono continuo 10 s → blocchi da 4,0/4,0/2,3 s (tetto `Blocchi` rispettato, somma ≥ 9,5 s); pause → blocchi separati (1,7 s e 1,1 s); pausa breve 0,2 s con soglia 0,4 → nessun taglio (un solo blocco ≥ 4,3 s); `pause_s=1,0` → stessa resa ma emissione ≥ 0,5 s più tardi; cali di energia → taglio solo al massimo (4,0 s); solo rumore → nessun blocco; max 3 s → blocchi da 3,0/3,0/2,3 s; **regressione issue #4**: rumore continuo 10 s → nessun blocco da 100 ms duplicato all'interno dei chunk e nessuna sovrapposizione con la coda del chunk precedente
- `devtest/engine_flags_test.py` → `Engine.transcribe` inoltra `vad_filter=False/True`, `vad_threshold` (default 0,5 e valore 0,3) e `language` solo se richiesta; `transcribe_file` restituisce segmenti con timestamp, salta i testi vuoti, imposta `without_timestamps=False`, `condition_on_previous_text=True`, avanza il progresso fino a 1,0 e rispetta lo stop; `remove_model` cancella la cartella del modello (con `model_cache_dir` monkeypatchato su temp)
- `devtest/media_test.py` → `OggRecorder` produce Opus mono con durata corretta (3,0 s, 144000 campioni @48k); `decode_media` riporta l'OGG a 16 kHz/3,00 s e ricampiona un WAV 48 kHz a 0,5 s; stop → `MediaCancelled`; `speech_only` su jfk.wav tiene 128.512/176.000 campioni e scarta 2 s di silenzio
- `devtest/file_mode_test.py` → decodifica jfk.wav (11,00 s), `Engine("small","cpu").transcribe_file` produce 1 segmento 0,24–10,54 s con "country", progresso 0,96, timestamp validi; stop preimpostato → nessun segmento
- `devtest/smoke_ui.py` (**File…**, engine/media finti) → trascrizione con 2 righe in `transcript`/`cues`, sessione `Sorgente: File: fake_file.wav` + righe scritte, status "File trascritto: 2 righe", pulsante ripristinato; seconda esecuzione con motore lento + Annulla → stato `idle`, "Trascrizione annullata", finestra svuotata
- `devtest/update_test.py` → confronto versioni (`v1.0.8` > `1.0.7`), release finta con asset zip scelto, zip valido estratto in `updates/staging-1.0.8`, rifiuto di percorsi `../` e di versione interna diversa, script con robocopy/esclusioni, guardia argomenti (senza argomenti esce con codice 2 e non riavvia) e riavvio senza console residua (`start "" /D "%ROOT%" cmd /c start.cmd`, niente `start "" "…start.cmd"`), esecuzione reale con root/stage/PID e verifica del riavvio, pulizia di zip/staging (nessuna rete); smoke UI verifica che `update_ready` avvii `cmd.exe /c apply_update.cmd <BASE_DIR> <stage> <pid>`
- **controllo aggiornamenti reale** → `latest_release()` legge l'ultima release con asset `noscribe-live-*.zip`; `check()` restituisce `None` quando la versione installata non è più vecchia della latest
- **release v1.0.8** → tag e asset `noscribe-live-20261202-1501.zip` (698.271 byte) `uploaded`; `latest_release()` = 1.0.8, `check("1.0.7")` = 1.0.8, `check()` = `None`
- `devtest/smoke_ui.py` (aggiornamenti) → `update_checked` mostra il pulsante "Aggiorna a v9.9.9" (packed) e la status; con `state=running` il click mostra "Ferma la trascrizione"; `update_error` ripristina il pulsante e lo stato "non riuscito"; `update_ready` avvia `cmd.exe /c <script> <BASE_DIR> <stage> <pid>` (Popen simulato) e la status dice "Riavvio"
- `devtest/model_download_test.py` → `model_cache_dir` per tiny/turbo (repo HF corretti) e `None` per nome ignoto; `model_downloaded` usa `local_files_only=True` con `cache_dir=MODELS_DIR`; `ensure_model` scarica senza `local_files_only`
- `devtest/model_fetch_test.py` → download reale di un modello non pre-scaricato (`base`, 147,9 MB) in cache flat, `model_downloaded` True e `Engine("base","cpu")` carica (`base · int8 · CPU ×4`)
- `devtest/tray_test.py` → icona 64×64 RGBA generata, icona reale pystray visibile dopo `start()` e rimossa dopo `stop()` (idempotente); aggiunto il `sys.path` per `app/` che mancava (il test falliva da repo root)
- `devtest/download_test.py` → download reale (README del repo) con la catena disponibile (qui `curl`, wget assente), progresso finale = dimensione file; fallback forzato a `urllib` produce file identico; URL 404 → `DownloadError`
- `devtest/audio_fallback_test.py` → `list_input_devices` preferisce WASAPI, poi MME, ed esclude WDM-KS (ultima spiaggia se è l'unico); `start()` sul device WDM-KS che fallisce con `WdmSyncIoctl` ripiega sul device omonimo WASAPI (16000 Hz); errore finale elenca tutti i tentativi; nomi MME troncati riconosciuti; overflow dell'ingresso riportato una sola volta via `on_error` (non fatale); loopback: con nativo funzionante `soundcard` **non** viene invocato e `on_lost()` incrementa `capture_losses()`; senza nativo, `_ensure_com` chiamato prima di `get_microphone` ed errore `0x800401f0` riportato come "Uscita audio non disponibile"
- `devtest/wasapi_test.py` → `_format_info` (float/PCM/EXTENSIBLE, rifiuto di subformat e int24 con messaggi chiari — richiede `_pack_=2` su WAVEFORMATEX), `GUID.from_string`, `_resample`, guardie di `start` (device_id vuoto, `stop` idempotente) + **live**: enumerazione reale (2 uscite, canali corretti), `default_render_id` nell'elenco, id inesistente → `WasapiError` con HRESULT, 1 s di cattura reale → blocchi da 1600 float32 a ritmo, 0 discontinuità
  `devtest/resample_test.py` **nuovo e verde** — banda passante 100 Hz-6 kHz entro **1 dB**
  (−3,2 dB a 7 kHz) sia a 48 kHz sia a 44,1 kHz, nessuna riga sotto i 35 dB sopra Nyquist
  (peggiore −47,6 dB a 9 kHz), scarto max −17,5 dB sotto il picco tra elaborazione a blocco
  unico e a blocchi da 100 ms, 4800→1600 float32 con DC unitaria e input 0/1 campione gestiti,
  costo **0,215 ms** per blocco da 100 ms a 48 kHz (0,22% di un core)
- `devtest/live_loopback_check.py` (macchina con scheda audio) → tono 440 Hz riprodotto via `winsound`, loopback nativo: ≥15 blocchi in ~2 s, RMS del tono > 0,1, velocità di consegna entro il 10% da 16 k, 0 errori; secondo `start()`/`stop()` → riavvio pulito
- `devtest/live_tone_intermittent.py` → **3 min di tono intermittente a frequenze uniche** (raffiche 1 s on / 1 s off, 320+22·i Hz: la frequenza decodificata identifica il secondo di provenienza, quindi buchi anche da ~30 s, loop di blocchi e audio estraneo sono rilevati senza ambiguità — un pattern ripetuto li maschererebbe). Esito su questa macchina: 90/90 raffiche alla frequenza attesa, 0 blocchi fuori raffica, copertura 100,1% del tempo reale, max intervallo tra blocchi 0,27 s, 0 discontinuità, 0 `capture_losses`. Il WAV generato è verificato offline prima della riproduzione (attendere ~3,5 min)
- `devtest/audio_fallback_test.py` (dshow) → `AudioSource.start(dshow=True)` delega a `DShowCapture` con nome dispositivo e blocksize 1600, imposta `sample_rate` 16000 e `stop()` ferma la cattura
- `devtest/dshow_test.py` → parse dell'output ffmpeg (sezione "DirectShow audio devices" **e** formato piatto dei ffmpeg recenti `"nome" (audio)`, "Alternative name" ignorate, duplicati rimossi, dispositivi video esclusi, input vuoto → lista vuota), `guess_device` (preferisce `virtual-audio-capturer`, poi Stereo Mix, `None` senza dispositivi), cattura con processo simulato (2 blocchi float32 da 1600 campioni, EOF → avviso fatale con motivo `Device unplugged`, e verifica che l'argomento sia `audio=<nome>` **senza virgolette**), avvio fallito (ffmpeg chiude senza audio → `DShowError` con "Could not run graph" entro il timeout ridotto), `stop()` idempotente; installer: URL GitHub https, SHA-256 di 64 hex e dimensione pinnati, `installer_ready` falso e `run_installer` che rifiuta un file non valido senza elevare, `install_script` che genera un `.cmd` con `/SILENT`, le righe regsvr32 SysWOW64/System32 per `audio_sniffer(-x64).dll` e gli exit code 3 (DLL mancanti)/4 (regsvr32 fallito), `register_script` che distingue gli stessi esiti, `list_error_text` che estrae «Could not enumerate audio only devices» ignorando l'input fittizio `dummy`; smoke UI: terza voce in `SOURCE_MODES`, passaggio alla modalità DirectShow con lista vuota → dialogo `DirectShow — dispositivo mancante` (rifiutato nel test, nessun download) e hint in stile `HintWarn.TLabel` (ambra grassetto) con la motivazione ffmpeg; batch di sola registrazione eseguito da qui senza DLL → exit 3
- **dshow con ffmpeg reale** (macchina con scheda audio, ffmpeg portable 7.x BtbN) → `list_devices()` = `["Microfono (USBAudio2.0)"]` (formato piatto `"nome" (audio)`); `DShowCapture.start` consegna 24 blocchi da 100 ms in 2 s a ritmo; `virtual-audio-capturer` assente (screen-capture-recorder non installato qui: flusso guidato invariato, coperto dai test simulati)
- `devtest/stdio_test.py` → `config` imposta `HF_HUB_DISABLE_PROGRESS_BARS=1`; con `sys.stdout/stderr = None` (pythonw) `_ensure_standard_streams` li sostituisce con stream scrivibili; stream esistenti non toccati
- **download NLLB sotto pythonw reale** (Start-Process, nessuna console): rimozione modello → `download_local_model()` completa (647,4 MB) senza l'errore `'NoneType' object has no attribute 'write'`; `local_translate_test.py` poi traduce EN/DE→IT
- **ffmpeg download mock** → `download_ffmpeg` chiama l'helper URL BtbN e `_extract` installa solo `ffmpeg.exe`+DLL in `tools\ffmpeg`, zip temporaneo rimosso
- **setup.ps1 Download-File** → parsing PowerShell OK; funzione estratta dall'AST ed eseguita: scarica il README (13.883 byte) via curl con fallback funzionante
- **tray reale end-to-end** (demo script): toggle → icona creata, X → `withdrawn` con processo vivo, *Mostra* → `normal`, *Esci* → mainloop terminato e icona rimossa; screenshot UI con barra di stato e casella "Chiudi in tray" visibili
- `devtest/pipeline.py` → small int8 CPU, 11 s audio in 3 blocchi (4,0 / 4,0 / 3,3 s), infer 2,7–2,9 s ciascuno, lingua `en`, testo completo ("…ask not what your country can do for you. ask what you can do for your country.")
- `devtest/translate_test.py` → endpoint DeepL free/pro, form, mappe NLLB
- `devtest/local_translate_test.py` → NLLB reale: load 8,3s; EN→IT "Ciao, come stai oggi?" 0,44s; DE→IT 0,39s; richiesta `device=cuda` → fallback CPU/int8 in 9,8s e traduzione OK
- `devtest/model_manage_test.py` → rimozione reale (−647 MB) → download completo in 15,1 s → traduzione dopo reinstall OK
- `devtest/integration.py` → due sessioni (DeepL fake + Locale fake): righe trascritte, traduzioni, header `Traduzione: Locale (NLLB) · CPU → Italiano`; `app.cues` popolati (start≤end, testo) e SRT generato con `-->` e testo atteso; per ogni sessione verifica che `sessione-*.ogg` esista, sia Opus mono e contenga >0,5 s di audio (qui 414.144 campioni @48k dal campione jfk filtrato dal VAD). Rilanciato dopo le modifiche v1.0.15 (nuovo parametro `source_mode` in `_start_worker`, `dshow` accettato da `FakeSource`): "integration OK".
- `devtest/export_test.py` → formato SRT/VTT/testo: arrotondamento ms, cue tradotto su seconda riga, >1 h, estensione case-insensitive e fallback `.srt`, input vuoto; `parse_time` (secondi, `MM:SS`, `HH:MM:SS.mmm`, virgola, segno, input invalidi → `ValueError`); offset positivo/negativo, clamp a 0, cue scartati
- `devtest/ffmpeg_test.py` → `build_command` burn/soft (mov_text MP4, srt MKV), `parse_progress`, estrazione zip (solo `ffmpeg.exe`+DLL, niente ffprobe), zip-slip rifiutato, remove; `ffmpeg.render` reale: download BtbN 173 MB in 17 s, video lavfi 3 s → burn-in OK (progresso "velocità 18.7x") e traccia soft OK
- `devtest/hf_download_test.py` → fallback symlink: con `os.symlink` forzato a `OSError 1314`, il file viene copiato (blob conservato) o spostato (`new_blob`), patch attiva nel modulo hub
- **clone pulito** (`git clone` + `build.cmd -Model tiny`, senza runtime/modelli): setup scarica Python 3.12, dipendenze e modello tiny (6 file, fallback symlink usato) → import ctranslate2/faster-whisper OK, trascrizione jfk.wav OK (`en`, testo corretto), `dist\noscribe-live-*.zip` (635 KB) creato → "Build completata"
- `build.ps1` con launcher → `noScribeLive.exe` 6 KB dentro lo zip (`launcher/launcher.cs` incluso); avvio con runtime presente: lancia `runtime\python\pythonw.exe app\main.py` (verificato con `Get-CimInstance`), UI visibile (screenshot)
- **primo avvio da release** (zip estratto in cartella vuota, doppio clic su exe): il launcher esegue `setup.ps1` (finestra PowerShell), scarica runtime/dipendenze/modello `small`, poi avvia l'app senza console
- `setup.ps1`/`build.ps1` → parsing PowerShell OK dopo le modifiche (VC++ check, `-Ffmpeg`, `-Model`, vendor)
- `setup.ps1` → parsing PowerShell OK (parametri `-Cuda -NoGpu -TranslateLocal -Model`)
- `build.ps1` → build sorgenti OK (zip 20 KB con app/script), clean OK
- `build.ps1 -Full` → OK: zip 635,6 MB (956 MB decompressi) con `runtime/`, `runtime/vcredist/` e `models/`
- loopback con id inesistente → `RuntimeError: Uscita audio non disponibile` (percorso di errore OK)
- **diagnostica campioni** (`segmenter_test.py` + `smoke_ui.py`, dopo la v1.0.11) → ogni scenario del segmenter verifica l'identità dei contatori `AudioDiag` (`seg_samples = seg_out + pre + coda + corti`, `seg_out` = campioni emessi); smoke UI: default `save_audio_diag` false, toggle persistito in `config.json`, `AudioDiag.line` con "catturati 2.00s", file `logs/audio-smoke.txt` scritto con righe e riepilogo `diag audio:`; `integration.py` rilanciato OK con i contatori attivi
- **blocchi ripetuti** (v1.0.13, `smoke_ui.py`) → con `AudioDiag` isolato, due blocchi identici da 1600 campioni danno `capture_blocks` 2, `capture_repeats` 1 e `capture_repeat_samples` 1600; `AudioDiag.line` contiene `ripetuti`. smoke UI, segmenter e audio fallback tutti OK.
- **v1.0.21** (`volume_level_test.py` + `smoke_ui.py` + `integration.py`, 2026-12-03) →
  `devtest/volume_level_test.py` **nuovo e verde**: lunghezza conservata (anche con ingressi da
  1, 7, FRAME±1, 12345 campioni), rms 0,0141 → 0,1000 con gain 7,07x, silenzio invariato
  (gain 1,0x), −73 dBFS sollevato 11,3x, segnale forte compresso 0,601 → 0,154 rms con picco
  0,531, divario dinamico 0,02x → 0,64x, streaming identico al blocco (errore **0**) su chunk da
  25 frame, nessun NaN/inf. `smoke_ui.py`: sezione «avviso lingua» (FakeLangEngine: soglia 6 s,
  una sola emissione, stessa lingua/bassa confidenza/Auto → nessun avviso) e sezione «livella
  voce» (casella + cfg, riga meta, disabilitata durante la trascrizione). `integration.py`:
  **quattro** sessioni, l'ultima in cascata isolamento+livella con `FakeSource.scale=0,08` →
  2 frasi complete, `errori dialog: []`. A/B motore su `jfk.wav`/`small` CPU: −63 dBFS grezzo
  perde l'attacco, livellato completo; −73 dBFS grezzo **vuoto**, livellato completo.
- **v1.0.21 (pannello prestazioni)** → `devtest/perf_test.py` **nuovo e verde**: `Perf.add`/`snapshot`
  con audio per fase, stage sconosciuti e durate negative ignorati, 7 etichette italiane,
  **1,5 µs** per chiamata a pannello chiuso, 8000 `add` concorrenti contati tutti, `SegmentMeter`
  (20 segmenti, 0,5 → 10 accesi, clamp, colori verde/ambra/rosso), `GpuSampler` (salta le vie
  assenti, retry dopo 60 s, failover, `None` senza nessuna via), **parsing dell'array PDH su
  buffer sintetico** (item da 40 byte, `CStatus` non valido escluso, `sizeof` verificato) e
  chiamata reale che non deve
  mai sollevare (su questa macchina: contatori Windows, ~1,2 s il primo colpo).
  `devtest/smoke_ui.py`: nuova sezione **pannello prestazioni** — default `perf_panel=false`,
  toggle on → Toplevel + `perf` attivo + 6 righe di sistema a `—` finché il sampler non risponde,
  7 righe di fase, `cpu_sys` che finisce con `core`, `ram_app` in MB, fase mai eseguita →
  `inattivo`, `perf.add("motore", 0.25, 1.0)` → snapshot e riga `s/s` + `x rt`, toggle off →
  finestra distrutta, `perf=None`, `_perf_after=None`, `perf_session={}`, cfg False; gruppo **Sessione**
  con le 4 righe di testo (`state`="ferma" da vuoto, dopo `last_perf`/`latencies`/`transcript`/`dropped`
  → `4.0x realtime`, `1.00 s (ultime 1)`, `1 · 2`).
  `devtest/wave_test.py`: **nuovo e verde** — 10 barre per 1 s di sinusoide con min/max/RMS corretti, durata totale = audio reale su blocchi disparati (400/700/1600/4800/8500 campioni), finestra da 5 s distribuita sull'asse, anello a 84 barre, scadenza con orologio finto, corsia sconosciuta/None/vuoto/int16, 800 aggiunte da 4 thread letti mentre si ridisegna, 16-21 µs per blocco, `WaveLane` con 1 solo poligono + tacche di clipping + readout e barre scadute.
  `devtest/integration.py`: **quattro** sessioni OK anche con le chiamate di cronometraggio
  inserite nel worker (nessuna variazione del percorso audio).
  - **Asserzione resa stabile in `integration.py`**: falliva da prima di queste modifiche
    (verificato rieseguendo l'integration con `app/main.py`, `audio_diag.py` e `config.py`
    riportati a HEAD → stesso identico esito). La sorgente finta gira a **4x** e il segmenter
    timestampa in **tempo reale**, quindi il primo blocco taglia una parola a metà
    («fellow America, ask not…») a seconda di quanto è carica la macchina: l'assert
    `«And so my fellow Americans» in srt` dipendeva dal modello, non dal codice. Ora verifica
    l'**esportazione** (ogni `cue["text"]` presente nell'SRT + `-->` + la parola stabile
    `country`).

- `devtest/profile_live_test.py` **nuovo e verde** (2026-12-05 01:12): guida `App._worker` con
  `FakeSource` (6x) e verifica il filo vero, non le soglie. **parlato** (jfk, 30 s, utente a
  8 s): `max_segment` resta **128000** (8 s), `pause_limit` 9600 (0,6 s), riga
  «Audio: Profilo auto: parlato, tetto tuo · blocco 8s · pausa 0.6s» e **zero** prove col motore;
  **musica** (toni continui, 40 s): `max_segment` **96000** (6 s), riga
  «Profilo auto: musica · blocco 6s · pausa 0.6s» e il **trial eseguito** restituisce
  `(6.0, cambiato=False)` → la conferma funziona dentro la sessione. Il test spia
  `main.preanalysis_mod.trial` (perché il worker lo chiama dopo 24 s di buffer) e
  **ripristina `config.json`** a fine run.
- **v1.0.23 (profilo auto)** → `devtest/preanalysis_test.py` **nuovo e verde** (2026-12-05):
  soglie del verdetto su `silenzio`/`parlato`/`musica` sintetici + `devtest/samples/jfk.wav`,
  costo `features()` su 12 s = **0,026-0,050 s**, `cut_blocks` non perde campioni
  (320.000/320.000 su 20 s) e rispetta il tetto, `Probe` dà il verdetto a 6 s di finestra e
  l'audio della prova solo a buffer pieno (12 s), e la regola del margine è verificata con due
  **motori finti** (`FlatEng`: prove equivalenti → tiene il tetto del profilo, `changed=False`;
  `CutEng`: blocchi corti vuoti → passa a 6 s, `changed=True`), quindi senza modello e senza
  fortuna. Con il motore reale `small`/CPU: trial musica 6 s (confermato), trial parlato
  4 s (nessun cambio).
- `devtest/live_vs_file.py …Essence.mp4 small 0 184 --auto` (2026-12-05, stesso processo,
  riferimento *File…* = 313 parole): **default** (Blocchi 4, lingua auto) **66,5%**, 48 blocchi,
  20 vuoti, 79 s di CPU nella misura pulita; **auto** (profilo *musica* → 6 s, pausa 0,6,
  lingua `en` 78%, prova motore che conferma 6) **84,0%**, 33 blocchi, 13 vuoti,
  **53,6 s** di CPU. La prova con la scelta secca (prima della regola del margine) portava a
  8 s e a **70,6%**: per questo il trial conferma e non decide.
- `devtest/segmenter_test.py` e `devtest/smoke_ui.py` rilanciati dopo il filo del profilo
  (verdi); la sezione smoke verifica la casella **Profilo auto** nel config (default
  **False**), la riga *meta* di spiegazione e il riassetto del config a fine test.

## Problemi noti / limitazioni

- **Profilo auto (v1.0.23): soglie tarate su due materiali.** Le costanti di `app/preanalysis.py`
  (`OVER4_CONTINUOUS=20`, `BASS_MUSIC=3`, `VOICED_SILENT=5`, `GAP_KEEP=25`, tetti 4/6/8) vengono
  da `devtest/samples/jfk.wav` (parlato) e da `Essence.mp4` (cantato), più i toni sintetici dei
  test. Un intervista con musica sotto, o un parlato molto continuo (lecture senza pause),
  ricadono in *continuo* e prendono 6 s: è la scelta comunque migliore misurata, ma non è una
  classificazione affidabile del tipo di contenuto. La prova col motore **conferma** il tetto e
  lo muove solo con margine, quindi non è un secondo parere indipendente: sui 24 s le differenze
  tra 6 e 8 s sono nell'ordine di poche parole.
- **La prova col motore gira in un thread accanto al worker**: stesso modello, due chiamate
  concorrenti per ~20-30 s di CPU dall'inizio della sessione. Su CPU va a competere con la
  trascrizione live (coda più lunga nei primi 30 s); su GPU l'affollamento di thread è più
  pesante e non è mai stato misurato qui.
- **Mancano parti di parlato dopo 30–60 s (segnalazione post-v1.0.14)**: parole e parti di
  parole assenti, salti istantanei senza silenzio, OGG fedele all'audio ricevuto. Causa
  identificata: ring WASAPI di `soundcard` da 100 ms in overflow quando il thread Python si
  ferma (`data discontinuity`). Nella v1.0.15 il ring passa a **1 s** e la
  UI offre la sorgente **DirectShow** come alternativa con buffer ffmpeg. Dalla v1.0.19 il
  backend primario è il **loopback nativo** `app/wasapi.py` con buffer kernel da **3 s**:
  su una macchina con scheda audio il `live_loopback_check` ha dato 0 discontinuità e
  consegna a ritmo; resta la conferma da una sessione dell'utente con **Log audio** attivo: `persi_driver` e `buchi`
  devono restare a zero (o quasi) e `catturati` seguire il tempo trascorso. I "salti"
  nell'OGG da soli non provano una perdita: l'OGG è registrato dopo il VAD.
- **DirectShow: solo dispositivi nativi provati**: su questa macchina l'elenco ffmpeg contiene
  solo `Microfono (USBAudio2.0)` e la cattura da esso funziona; `virtual-audio-capturer` non
  è mai stato provato dal vivo qui perché screen-capture-recorder richiede installazione
  di terze parti con UAC (non inclusa: fuori dalla regola "nessuna installazione di sistema"
  del progetto) — il flusso guidato è coperto dai test simulati.
- **Audio a loop / testo ripetuto (commento issue #4 del 2026-12-02)**: due OGG da microfono
  (9,2 s e 5,8 s) sono un unico blocco da 100 ms (1600 campioni) ripetuto per tutta la
  sessione, quasi silenzioso (picco −33 dBFS): il motore riceve sempre lo stesso frammento e
  ripete lo stesso testo. La sessione loopback precedente è pulita (0 duplicati, livelli
  normali), quindi il loop nasce dalla cattura del dispositivo selezionato, non dal
  segmenter. Dalla v1.0.13 `capture_repeats`/`feed_repeats` + avviso UI localizzano il
  punto; non c'è ancora una correzione automatica (da decidere se scartare i blocchi
  identici o forzare la riapertura dello stream).
- Macchina di sviluppo aggiornata: **con scheda audio** (2 uscite + mic USB, 2026-12-03) —
  device, loopback nativo, fallback `soundcard` e dshow sono stati validati dal vivo
  (`devtest/live_loopback_check.py`, `wasapi_test.py` parte live, capture ffmpeg).
- Loopback nativo `app/wasapi.py`: slot di vtable e flag verificati contro gli header cffi
  di `soundcard` e dal vivo; `WAVEFORMATEX`/`WAVEFORMATEXTENSIBLE` **devono** restare
  `_pack_=2` (altrimenti il subformat WAVE_FORMAT_EXTENSIBLE cade fuori offset e ogni
  formato sembra "non supportato").
- Issue #1 ("ERRORE premendo il pulsante avvio", 2026-12-01): `0x800401f0` = COM non inizializzato
  sul thread del loopback (`soundcard` inizializza COM solo all'import); `WdmSyncIoctl` = apertura
  WDM-KS fallita. Corretto in `audio.py` (COM init + fallback WASAPI/MME), **risolta nella v1.0.4
  e verificata dall'utente**; issue chiusa con commento.
- Issue #2 ("Error downloading Local Translation Model", 2026-12-01): l'app parte con `pythonw`
  (nessuna console) e `sys.stdout/stderr` sono `None`; `tqdm` di huggingface_hub va in crash
  (`'NoneType' object has no attribute 'write'`) durante il download NLLB. Corretto in `config.py`
  (stream su `nul` + `HF_HUB_DISABLE_PROGRESS_BARS=1`), verificato con pythonw reale.
- Modelli Whisper diversi da quello predownloadato restavano su «Caricamento»: faster-whisper
  scaricava la cache in silenzio (`tqdm_class=disabled_tqdm`) e solo `setup.ps1` predownloada
  il modello auto. Corretto: `_start_worker` verifica `model_downloaded` e chiama `ensure_model`
  prima del motore, con messaggi `model_dl`/`model_ready` e dimensione in MB via `_pump_ui`.
  Il primo uso di un modello nuovo richiede quindi Internet e qualche minuto (una tantum).
- Primo avvio GUI e pannello modelli: verificati compilazione, marker `-Plan`/`-Gui` e smoke UI,
  ma **non ancora con un doppio clic su un PC completamente pulito con GPU NVIDIA**. Le
  dimensioni mostrate sono stime (dipendenze/CUDA/modelli) e pip viene rieseguito a ogni setup,
  quindi il passo "Dipendenze" compare anche se sono già installate. Il launcher richiede
  `powershell.exe` e .NET Framework 4/5.1 (presenti su Windows 10/11).
- Latenza: con modelli pesanti (`medium`, `large-v3`, `large-v3-turbo`) su CPU la trascrizione
  non può restare in tempo reale. L'app non scarta più l'audio: la coda cresce, la barra mostra
  `ritardo ~Ns` e oltre 15 s compare un avviso; rimedio: `small` su CPU o la GPU. Se la GPU non
  si inizializza il fallback usa il modello consigliato per la CPU, non quello scelto per la GPU.
- Whisper non produce ipotesi parziali: la UI mostra blocchi variabili (fine alla pausa
  configurata 0,2–2,0 s, default 0,4; tetto `Blocchi` 2–20 s, default 4). Con pause più lunghe
  il blocco è più completo ma arriva più tardi; un taglio al tetto `Blocchi` (parlato senza
  pause) può spezzare una parola: il blocco conserva fino a 0,5 s di audio precedente
  all'inizio del parlato ma non ripete audio già trascritto, e il `prompt_tail` dà continuità.
- Musica: con **Isola voce** (v1.0.20) la separazione MDX-Net rimuove lo strumentale (musica
  sintetica −60 dB nei test) prima della trascrizione; senza, il VAD di Whisper scarta solo il
  silenzio e i passaggi di sola musica. Un servizio online con `large-v3` su GPU e file intero
  può restare superiore: qui il vincolo è il tempo reale e i PC senza GPU.
  **Su musica reale** (`GRISELDA - DR BIRDS`, 30 s, judge Inst_HQ_4) L1 lascia ~−35 dB di
  strumentale: è il limite del modello a singolo passaggio su CPU, non un'opzione mal calibrata.
  **Non esistono «livelli» intermedi onesti**: il gating più aggressivo (α≥2) toglie 3–8 dB in
  più ma distrugge la trascrizione (loop di ripetizioni), e le cascate di modelli costano
  1,4–1,5x RTF per ~1 dB. Vedi i numeri completi nella sezione Stato (v1.0.21).
- Pannello Prestazioni: i contatori GPU sono **per-processo** (PDH `pid_<pid>_luid_*eng_*`),
  quindi su AMD/Intel senza NVML il valore è corretto solo se il processo usa davvero la GPU;
  `0%` con contatore presente significa «la GPU c'è ma questo processo non la sta usando».
  I percorsi con wildcard `(*)`, che sommerebbero tutte le GPU, **non sono usabili** da ctypes
  (dichiarano un array enorme che non si popola e possono terminare il processo) → su PC con più
  GPU il pannello mostra il carico del processo, non quello globale della scheda.
- Dipendenza aggiuntiva `soundcard==0.4.6` (solo come fallback del loopback, non serve più
  per il percorso primario; importata in modo lazy).
- Dipendenze `pystray==0.19.5` + `pillow==13.0.0` per la chiusura in tray (import lazy in
  `app/tray.py`); se mancano l'opzione mostra un avviso e resta disattivata, il resto funziona.
- PyAV 19 impacchettato va con faster-whisper 1.2.1 solo su input numpy (l'app fa così); `av.open()` su file dà `unexpected keyword argument 'metadata_errors'`.
- Traduzione locale: `transformers==4.57.6` + `sentencepiece==0.2.3` (transformers 4.57 richiede `huggingface-hub<1.0`, installato 0.36.2; faster-whisper continua a funzionare). La 5.x esiste ma API diversa: non aggiornare senza test.
- `AutoTokenizer` su NLLB emette un warning "incorrect regex pattern" (falso positivo per Metaspace); il flag `fix_mistral_regex=True` suggerito **va in errore** su questo tokenizer → warning filtrato in `translate.py`.
- NLLB-200 è CC-BY-NC-4.0: ok per uso non commerciale.
- Niente admin richiesto: VC++ runtime è copiato accanto a python.exe.
- `ffmpeg` non è incluso nel pacchetto: i comandi del README usano un'installazione esterna.
- Pannello Video: ffmpeg statico GPL (BtbN) scaricato su richiesta (~173 MB solo `ffmpeg.exe`); il primo download non ha ripresa/checksum (ritenta da zero in caso di errore).
- VC++: il controllo è per presenza dei file in `System32` (non versione); se manca anche un solo file si copia il set portabile completo (versione coerente 14.44).
- Bash tool: exit code 2816 spurio ricorrente (ignorare se l'output è corretto).
- `integration.py` è sensibile ai tempi del feeder finto: occasionalmente una sessione può risultare vuota/corta per scheduling; rilanciare il test (le esecuzioni buone stampano "integration OK"). Dal 2026-12-06 il loop di attesa pretende anche `app.ui_q.empty()`, perché l'ultima riga di una sessione poteva finire nella finestra (e nel file) della sessione successiva: l'assert falliva **anche su `HEAD`**, quindi era un difetto di test e non dell'app.
- Trascrizione file: tutta la traccia decodificata resta in RAM (~110 MB/ora a 16 kHz
  float32) più il modello; file di molte ore possono esaurire la memoria su PC con 4 GB.
  La decodifica non è interrompibile all'istante: l'Annulla agisce tra un frame PyAV e
  l'altro e tra un segmento e l'altro.
- L'OGG di sessione contiene solo i blocchi inviati al motore (dopo il VAD), quindi è
  più corto della cattura e non è un backup dell'audio originale; il container Opus è
  48 kHz anche se la sorgente è 16 kHz.
- `noScribeLive.exe` non è firmato: SmartScreen/antivirus possono avvisare; è solo un launcher
  (non un bundle autonomo) e richiede .NET Framework 4 per essere compilato in fase di build.
  Su un PC di build senza `csc.exe` il pacchetto viene creato senza exe (resta `start.cmd`).
- `gh` 2.106 (Go 1.27.4) in questo ambiente va in crash (`fatal error: unsafe.Slice: len out of range`)
  sui comandi autenticati (`release`, `auth status`); la v1.0.2 è stata pubblicata via REST API
  usando il token dal Credential Manager (`gh:github.com:andreottigiulio`). Se ricapita, usare
  lo stesso approccio; `git push` continua a funzionare tramite `gh auth git-credential`.

## Prossimi passi suggeriti

- **v1.0.27 (RILASCIATA 2026-12-07 20:55) — verificare la soglia sul suo brano**: è il fix del «10 s su
  3 minuti». Dopo l'installazione, la stessa prova di prima (riproduci lo stesso pezzo, **Ferma**) e
  guardare **l'ultimo `logs\sessione-*.log`**: nel pie' di pagina i campi da confrontare sono
  `secondi al segmenter` vs `scartati come pre-roll` vs `dati al motore` — prima era
  `42.0 / 31.0 / 11.0`, adesso il pre-roll deve restare sotto ~15% e i secondi al motore vicini a
  quelli catturati. Attesa secondaria: più audio al motore = più coda su CPU (il `RITARDO` in barra);
  se compare, non è un regresso del fix. Da chiedere se il testo ora arriva.
- **prossimo modulo concordato: pulsante Diagnostica…**: apre il fascicolo (versione, hardware,
  sorgente, config senza chiavi, **scala dei secondi per stadio**, contatori, guai aperti, tempi per
  stadio, coda di `app.log`) con **Copia** / **Salva** / **Segnala su GitHub** — copia negli appunti e
  apre la pagina «nuova issue» già titolata, senza mettere token nell'app (l'utente non ha risposto al
  secondo punto: conferma la scelta dell'invio prima di scrivere codice).
- **v1.0.26 (RILASCIATA 2026-12-06 19:27) — prova a occhio dei palloncini sul suo PC**: `app/tooltip.py`
  + 39 agganci + `devtest/tooltip_test.py`, suite **24/24 rc=0** 18:38-18:52, zip `20261206-1926`
  (762.719 byte, 45 file, sha256 `57f78c7c…1301` riverificato dal ridownload, `zip_scan` **SCAN OK**
  anche sul file scaricato). Verifiche attese dopo l'installazione: mezzo secondo di mouse fermo su
  **Profilo auto** fa comparire il testo; un controllo grigio **durante** una sessione spiegava lo
  stesso; **Avvia/Ferma** cambiano frase; chiudendo l'app non resta nessun rettangolino. Se un
  palloncino resta appeso o il testo non corrisponde al controllo, è la cosa da riportare.
- **v1.0.25 (RILASCIATA 2026-12-06 17:48) — validare gli avvisi sul suo PC**: la macchina di sviluppo
  **non ha scheda audio**, quindi `sorgente muta`, `audio perso` e `trascrizione ferma` qui sono
  validati solo con fili e sorgenti finti (`devtest/problems_test.py`). Serve **un artifact vero**
  dalla sua sessione: una sessione di 1-2 minuti con musica in play, poi **Ferma**, e leggere
  (a) la barra di stato: se esce un `⚠ …` resta ambra finché la condizione è aperta; (b) il
  **Resoconto di questa sessione** in fondo al testo; (c) `logs/app.log`, che per ogni avviso ha la
  riga `problema [<key>]:`. Attesa su un PC che tiene il passo: **nessun resoconto** (sessione
  pulita = nessuna riga, di design). Se invece il resoconto dice «nessuna riga» con audio in play,
  il problema è a monte della cattura e va segnalato con `Log audio` acceso.
- **v1.0.24 (RILASCIATA 2026-12-06 11:42)**: da provare su un altro PC con la **sua** chiave DeepL
  (già salvata nel `config.json` locale di questa macchina, non in git): Traduzione=**DeepL**,
  una sessione con frasi brevi → la colonna traduzione deve popolarsi e **non** deve comparire
  «chiave API DeepL non valida». Se compare, l'avviso ora dice anche il motivo del server:
  «quota DeepL esaurita» = HTTP 456 (la sua chiave gratuita risulta `0 / 1.000.000` caratteri
  usati al `/v2/usage`), «chiave non valida» + testo del server = chiave o piano sbagliato.
  Nota: la chiave **gratuita** finisce con `:fx` e l'app usa da sola `api-free.deepl.com`;
  una chiave PRO senza `:fx` va su `api.deepl.com`.

- **v1.0.23 (RILASCIATA 2026-12-05 01:05, da validare sul PC principale)**: il profilo è stato
  misurato **solo nel percorso file** (`devtest/live_vs_file.py --auto`), non con cattura reale;
  il **filo** invece è verificato (`devtest/profile_live_test.py`: valori nel `Segmenter` vivo,
  righe in finestra, nessun trial sul parlato) → quello che resta da vedere dal vivo è solo se le
  **soglie** indovinano il materiale con l'audio vero.
  Da verificare: (a) con **Profilo auto** attivo e musica in play devono comparire le righe
  «Profilo auto: musica · blocco 6s · pausa 0.6s» e (se Lingua=Auto) «Profilo auto: lingua en
  (78%)»; (b) `logs/app.log` deve riportare `profilo: finestra 12.0s, {...}` e `trial tetti:`
  con i punteggi, e **il trial non deve cambiare** il 6 s su un brano (lo cambia solo con un
  blocco vuoto in meno o 1,5x le parole); (c) con **parlato** il messaggio deve dire
  «tetto tuo» e i valori scelti da lui non devono muoversi; (d) nei primi ~30 s con la prova
  col motore il ritardo può salire di 20-30 s di CPU: se la coda diventa pesante su un PC lento,
  spegnere la casella è la soluzione (il profilo acustico da solo costa 0,03 s e porta già il
  grosso del guadagno); (e) con **Isola voce** su un brano deve comparire l'avviso che
  l'isolamento peggiora la trascrizione.
- **v1.0.21 (RILASCIATA 2026-12-03 20:12, da validare su altri PC)**: avviso di lingua
  parlata ≠ lingua scelta +
  **Livella voce** + **pannello Prestazioni** (con forma d'onda) + fix colonna `audio file`
  nei log + zip senza script dev. Da provare su
  un altro PC: (a) sessione con `Lingua=Italiano` e parlato
  inglese → deve comparire **una sola volta** la riga «Attenzione: hai scelto italiano ma il
  parlato rilevato sembra francese/inglese…» e `logs/app.log` deve riportare
  «lingua parlata rilevata»; (b) sessione con **Livella voce** attivo e volume dell'uscita
  molto basso → frasi comunque trascritte e riga finale «livello voce: gain medio …x»;
  (c) **Prestazioni** spuntata su un PC **con GPU** (NVIDIA e, se possibile, AMD/Intel): le righe
  GPU/VRAM devono popolarsi e l'etichetta in basso deve dire da quale via arrivano i valori
  (`NVML` / `contatori Windows` / `nvidia-smi`); su PC senza GPU devono restare `n/d`, mai `0`
  inventati; (d) **forma d'onda**: con **Isola voce** attivo la corsia *Isola voce* va a
  raffiche (~6 s di finestra) e *Al motore* deve restare continua; a uscita Windows muta la
  corsia *Ingresso* è piatta e **non** deve comparire l'avviso sul buffer; (e) rimettendo
  musica in play l'avviso «nessun audio in riproduzione» non si ripresenta e, se il driver si
  inceppa davvero, arriva quello di guasto (`ripetuti` nei log cresce, `silenziosi` no).
- **Isolamento più forte (solo se serve, non ora)**: la **mask crociata α=1** contro
  `UVR-MDX-NET-Inst_HQ_4` toglie ~14 dB di musica in più rispetto a L1 allo stesso costo
  (~1,28x RTF) ma **non è realtime su CPU** → ha senso solo come opzione esplicita per PC con
  GPU, e va prima riverificata con `language="it"` (qui ha restituito testo vuoto).
- ~~**Finestra Statistiche**: legge ancora la GPU solo da `nvidia-smi`; si può uniformare al
  sampler multi-vendor `app/gpu.py`~~ **RISOLTO TOLLERANDO L'OPZIONE**: la finestra è stata tolta
  (2026-12-03 22:40): duplicava CPU/RAM/GPU del pannello Prestazioni, che usa già il sampler
  multi-vendor `app/gpu.py`. Le quattro righe di sola testo (stato sessione, ultima frase, media
  latenza, frasi·scartati) sono passate nel gruppo **Sessione** del pannello.
  - **Percorso di cattura in produzione**: il nuovo FIR interviene solo quando il formato
    nativo 44,1/48 kHz viene usato davvero. Su questo PC il loopback ottiene 16 kHz
    dall'SRC di Windows; sul PC principale leggere `logs/app.log` (righe `loopback nativo
    open: device=… sr=`) e, se `sr` != 16000, rieseguire `devtest/band_audit.py` per
    confermare che il guadagno in banda si vede anche sul segnale reale.
- ~~Rilascio v1.0.19~~ **PUBBLICATO 2026-12-03 13:48** (tag `v1.0.19`, zip
  `noscribe-live-20261203-1346.zip`, 745.072 byte): loopback nativo ctypes, fallback
  soundcard, fix DirectShow per ffmpeg 7.x, fix priorità/emissione thread, stato rosso
  ritardo. Da verificare **su un altro PC** (obiettivo della pubblicazione).
- **Verifica v1.0.18 con l'utente** (esito installazione + riparazione): dopo il setup
  leggere in `logs/app.log` «DLL audio_sniffer installate: [...]» e il codice dello script
  (3 = DLL non trovate, 4 = regsvr32 fallito, 0 = ok). Se le DLL mancano è probabile un
  blocco dell'antivirus; se ci sono, **Ricarica** propone la sola registrazione e il
  messaggio riporta il codice. Infine riprovare DirectShow con un'uscita audio attiva.
- **Verifica v1.0.17 con l'utente** (DirectShow): dopo l'installazione guidata il filtro
  deve comparire anche con ffmpeg 64-bit (re-registrazione automatica). Se resta assente,
  il hint/avviso mostra la risposta di ffmpeg e non viene riproposto il download: verificare
  che Windows abbia un'uscita audio attiva (il filtro registra ciò che viene riprodotto) e
  riavviare. Poi due sessioni (loopback, DirectShow) con **Log audio** attivo.
- **Verifica v1.0.16 con l'utente** (DirectShow guidato + ring 1 s): su un PC con audio
  scegliere **Audio di sistema (DirectShow)**: se la lista è vuota deve comparire il dialogo
  con il download di screen-capture-recorder, l'UAC dell'installer, il rilevamento di
  `virtual-audio-capturer` e la richiesta di riavvio. Poi due sessioni (loopback, DirectShow)
  con **Log audio** attivo. Confrontare `logs/audio-<data>.txt`: `persi_driver`/`buchi`
  devono restare a zero e `catturati` seguire il tempo; se con DirectShow restano salti, il
  problema è a valle (VAD/segmenter) e va guardato `vad -`.
- **Loop di 100 ms (v1.0.13)**: far girare una sessione sul dispositivo che ripete e
  leggere `ripetuti` in `logs/audio-<data>.txt`. Se cresce in cattura, provare un altro
  device / ricaricare; se resta 0 in cattura ma cresce accanto a `motore`, indagare
  segmenter/VAD. Possibile rimedio da valutare: scartare i blocchi identici consecutivi
  (o riaprire lo stream dopo N ripetizioni) e annotare i campioni scartati come
  `capture_dropped_repeat` mantenendo l'identità dei contatori.
- Chiedere conferma all'utente sulla **issue #4** (fix nella v1.0.11): riprovare la
  sessione allegata e chiudere la issue se lo stuttering/le ripetizioni sono spariti.
- Prova su un PC con GPU NVIDIA reale (verifica CUDA/cuDNN via `setup.cmd` + `diagnostica.cmd`,
  e **primo avvio con la nuova GUI**: elenco ~3 GB, barre, Annulla/ripresa, `.setup-failed`).
- Provare il pannello **Modelli…** su un PC pulito: download di un modello non presente,
  avanzamento, rimozione e nuovo download; avvio con modello mancante e conferma.
- Provare l'**aggiornamento end-to-end** su un'installazione reale (v1.0.9 → v1.0.10):
  click Aggiorna, chiusura automatica, robocopy, riavvio; verificare che `runtime\`,
  `models\`, `config.json` e `transcripts\` restino intatti e controllare `updates\update.log`.
  La v1.0.10 corregge l'avvio dello script senza argomenti (issue #3); da v1.0.8/v1.0.9 il
  primo passaggio va fatto a mano. La v1.0.11 è pubblicata; `APP_VERSION` in
  `app/update.py` è `1.0.11`.
- Prova DeepL con chiave reale (free `:fx`) e local su PC moderno (più veloce).
- Prova l'export SRT su un video registrato in contemporanea e l'embedding con ffmpeg.
- Pannello Video già presente: provarlo su un video reale lungo (AVI/MOV/HEVC) e su un PC con GPU.
- Eventuale icona/packaging (es. cartella zippata pronta).
- Valutare una separazione vocale opzionale (Demucs) solo su GPU, per i brani musicali.

## Git

Repository **pubblico**: https://github.com/andreottigiulio/noscribe-live (branch `main`, remote `origin`).
Autenticazione: GitHub CLI portatile in `C:\Users\User\.qoder\bin\gh_dl\bin\gh.exe`
(account `andreottigiulio`, token nel keyring, protocol https).
Ignorati: `runtime/`, `models/`, `transcripts/`, `logs/`, `config.json`, `dist/`, `updates/`, `__pycache__/`, `*.pyc`.
Tracciati: app, launcher, script, devtest (incluso `devtest/samples/jfk.wav`), README, handoff.
Ultimo commit pubblicato: `b3a0b02` (head di `main`, tag **`v1.0.24`** = oggetto `f9827d0`).
Sotto il tag: `35cbd52` fix DeepL + README/timeline/handoff, `b3a0b02` `devtest/zip_scan.py`.
Prima ancora (dopo il tag `v1.0.23`, solo `devtest/` + `handoff.md`, `app/` invariato):
`77a56df` `devtest/profile_live_test.py`, `269eaf7`/`b4b5986`/`c5116d2` handoff,
`4565782` fix `band_audit.py`.
Ultimo commit **con tag**: `b3a0b02` (tag `v1.0.24`, release con asset
`noscribe-live-20261206-1140.zip`, 740.759 byte, sha256 `5f12aad001f81a98…` verificato
ridownloadando da `browser_download_url` → identico alla zip locale) e, precedente, `65c799f` (tag `v1.0.23`, release con asset
`noscribe-live-20261205-0104.zip`, 739.795 byte, sha256 `a5f9de1d11881d59…` verificato
ridownloadando da `releases/latest`; commit `4dcc535` modulo + UI del profilo,
`db454f5` trial che conferma il tetto e cap `None` sul parlato,
`c24dee7`/`4130ca8`/`c780d88` arnesi devtest). Precedente: `96a2639` (tag `v1.0.22`, release con asset
`noscribe-live-20261204-2207.zip`, 732.066 byte; commit `2c89fa2` rimozione Statistiche,
`11c943b` FIR nel decimatore). Precedente: `69de313` (tag `v1.0.21`, release con asset `noscribe-live-20261203-2213.zip`, 731.610 byte: distribuzione alleggerita + `timeline.md`; commit della release `7066994`, handoff `01a086d`; prima `2fd682d` avviso buffer/silenzio, `6c58c56` forma d'onda, `cb67b9f` pannello Prestazioni, `daf29f8` Livella voce, `e78cc25` avviso lingua parlata; `d7bc612` release v1.0.20 Isola voce). Precedente: `903c57c` (release v1.0.18: esito dell'installazione DirectShow verificato, motivo ffmpeg corretto e riparazione della registrazione, `APP_VERSION` = 1.0.18; `2b90412` release v1.0.17: re-registrazione del filtro audio DirectShow a 64-bit dopo l'installazione, motivo ffmpeg nel hint e stop ai prompt ripetuti; `b8d7576` release v1.0.16: avviso DirectShow visibile e installazione guidata di screen-capture-recorder, `APP_VERSION` = 1.0.16; `6a30081` release v1.0.15: sorgente DirectShow ffmpeg e ring WASAPI da 1 s; `600572e` release v1.0.14: priorità alla cattura; `e5934d4` release v1.0.13: rilevamento blocchi ripetuti; `abea550` release v1.0.12: diagnostica campioni per stadio; `056e180` release v1.0.11: fix issue #4, slider opacità, log sessione opzionali, updater senza console; fix updater issue #3 in `c200a80`; trascrizione file, audio di sessione, blocchi a pausa e overlay senza bordo in `d59346f`; avviso nuova versione in `7b37a03`; primo avvio GUI e gestore modelli in `5ee24a7`; download modelli Whisper mancanti in `44cb577`; Pulisci + fix NLLB in `ec5df02`; fix audio in `1114876`; download wget/curl in `5c2c951`, tray in `9a667b8`, statistiche in `41d8f16`, overlay in `1f2a007`).
Blocchi/Filtro voce/Soglia, launcher GUI di primo avvio, pannello Modelli… e consenso sul
modello mancante sono nella v1.0.7. L'avviso nuova versione e l'aggiornamento in-app sono
nella v1.0.8. `File…`, OGG di sessione, blocchi a pausa e overlay senza bordo sono nella
v1.0.9. La v1.0.10 corregge l'aggiornamento in-app (issue #3). La v1.0.11 corregge lo
stuttering/le ripetizioni (issue #4), aggiunge lo slider **Opacità testo**, rende
opzionali i log di sessione (spenti di default, OGG 128 kbps) e toglie la console
residua dopo l'aggiornamento.
La v1.0.12 aggiunge la diagnostica dei campioni per stadio (**Log audio** opzionale,
`logs/audio-<data>.txt`, righe `diag audio:` in `logs/app.log`, conteggio `persi_driver`
delle interruzioni WASAPI) per individuare dove si perdono pezzi di parlato.
La v1.0.13 aggiunge il rilevamento dei blocchi ripetuti (`ripetuti` in cattura e al
motore) e l'avviso UI dopo 5 blocchi identici, per il loop di 100 ms della issue #4.
La v1.0.14 dà più priorità alla cattura: motore CPU con un core riservato, thread di
cattura ad alta priorità, OpenMP in attesa passiva.
La v1.0.15 corregge le parole perse dopo 30–60 s (ring WASAPI da 1 s) e aggiunge la
sorgente **Audio di sistema (DirectShow)** via ffmpeg.
La v1.0.16 rende visibile l'avviso DirectShow (ambra grassetto) e propone download +
installazione di screen-capture-recorder (installer verificato SHA-256, UAC) con riavvio
automatico dell'app.
La v1.0.17 registra anche il filtro audio **64-bit** dopo l'installazione (il setup vendor
usa solo il regsvr32 32-bit), mostra nel hint il motivo ffmpeg della lista vuota e propone
l'installazione una sola volta, senza più riproporre il download a ogni Ricarica.
La v1.0.18 corregge il motivo mostrato (ignora l'input fittizio `dummy`), fa verificare
all'app l'esito reale dell'installazione (DLL mancanti / regsvr32 fallito) e propone da
Ricarica la sola registrazione quando le DLL ci sono ma il filtro non viene elencato.
`APP_VERSION` in `app/update.py` è `1.0.22`.
Release **v1.0.22**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.22
con asset `noscribe-live-20261204-2207.zip` (732.066 byte, 47 file) — FIR passa-basso nel
decimatore di fallback e finestra Statistiche tolta. Verificata dopo la pubblicazione
scaricando l'asset di `releases/latest`: `app/resample.py` presente, `app/stats.py` assente,
`text="Statistiche"` scomparso dalla UI, `APP_VERSION = "1.0.22"`.
Release **v1.0.21**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.21
con asset `noscribe-live-20261203-2213.zip` (731.610 byte) — pannello Prestazioni + forma
d'onda, Livella voce, avviso lingua parlata, avviso buffer distinto dal silenzio, zip senza
gli script dev e `handoff.md`. `releases/latest` verificato dopo la pubblicazione (l'updater
in-app la offre).
Release **v1.0.18**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.18
con asset `noscribe-live-20261203-0222.zip` (717 KB, 734.065 byte).
Release **v1.0.17**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.17
con asset `noscribe-live-20261203-0158.zip` (714 KB, 731.291 byte).
Release **v1.0.16**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.16
con asset `noscribe-live-20261203-0146.zip` (711 KB, 728.557 byte).
Release **v1.0.15**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.15
con asset `noscribe-live-20261203-0134.zip` (708 KB, 724.942 byte).
Release **v1.0.14**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.14
con asset `noscribe-live-20261203-0057.zip` (702 KB).
Release **v1.0.13**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.13
con asset `noscribe-live-20261203-0049.zip` (704 KB).
Release **v1.0.12**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.12
con asset `noscribe-live-20261203-0009.zip` (700 KB).
Release **v1.0.11**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.11
con asset `noscribe-live-20261202-2329.zip` (694 KB).
Release **v1.0.10**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.10
con asset `noscribe-live-20261202-2235.zip` (691 KB, fix aggiornamento in-app: root/stage/PID allo script).
Release **v1.0.9**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.9
con asset `noscribe-live-20261202-1621.zip` (690 KB, trascrizione file, audio di sessione OGG, blocchi a pausa e overlay senza bordo).
Release **v1.0.8**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.8
con asset `noscribe-live-20261202-1501.zip` (682 KB, avviso nuova versione e aggiornamento in-app).
Release **v1.0.7**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.7
con asset `noscribe-live-20261202-1207.zip` (677 KB, primo avvio GUI e gestore modelli).
Release **v1.0.6**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.6
con asset `noscribe-live-20261202-0201.zip` (656 KB, download modelli Whisper al primo uso).
Release **v1.0.5**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.5
con asset `noscribe-live-20261202-0107.zip` (655 KB, Pulisci + fix download NLLB).
Release **v1.0.4**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.4
con asset `noscribe-live-20261202-0048.zip` (653 KB, fix COM loopback + fallback WASAPI/MME).
Release **v1.0.3**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.3
con asset `noscribe-live-20261202-0021.zip` (652 KB, download wget/curl + overlay/statistiche/tray).
Release **v1.0.2**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.2
con asset `noscribe-live-20261202-0011.zip` (649 KB, senza download wget/curl).
Release **v1.0.1**: https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.1
con asset `noscribe-live-20261201-1904.zip` (641 KB, senza overlay/statistiche/tray).
Resta pubblicata anche la v1.0.0 (senza exe): https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.0

- 2026-12-05 01:05: pubblicata release **v1.0.23** (`noscribe-live-20261205-0104.zip`,
  739.795 byte, 48 entry, tag annotata `v1.0.23` su `65c799f`) con il **Profilo auto**
  (`app/preanalysis.py` + casella `auto_profile`, default spenta). Misure citate nel
  changelog, tutte con `small`/CPU sullo stesso brano di 184 s: default 4 s **66,5%**
  (48 blocchi, 20 vuoti, 79,2 s CPU) → auto **84,0%** (33 blocchi, 13 vuoti, 53,6 s CPU);
  la prova col motore con scelta secca dava 8 s e **70,6%**, da qui la regola del margine.
  `build.ps1` → scansione privacy dello zip (48 entry: `app`, `launcher`, `vendor`,
  `setup.ps1`, `start.cmd`, `README.md`, `timeline.md`, `requirements*.txt`, exe; nessun
  `config.json`, `logs/`, `runtime/`, `models/`, `devtest/`, `handoff.md`, `.pdb`, `.pyc`; le
  uniche corrispondenze "labor" sono "collaborato"/"elaborazione" e "andreottigiulio" è il
  repository pubblico) → release + asset via REST su `uploads.github.com` (gh CLI assente) →
  **verifica**: riottenuto da `releases/latest`, 739.795 byte e sha256 identico al locale
  (`a5f9de1d11881d59…`), dentro `app/preanalysis.py`, README con *Novità v1.0.23* e
  `APP_VERSION = "1.0.23"`. Verdi anche `segmenter_test`, `preanalysis_test`, `media_test`,
  `resample_test`, `volume_level_test`, `voice_isolator_test`, `export_test`, `integration`,
  `stdio_test`, `wave_test`, `engine_flags_test`, `smoke_ui`. **Da validare sul PC
  principale**: il profilo non è mai stato provato con cattura reale (loopback/microfono),
  solo con `devtest/live_vs_file.py --auto`.
- 2026-12-04 22:09: pubblicata release **v1.0.22** (`noscribe-live-20261204-2207.zip`,
  732.066 byte, 47 file, tag annotata su `96a2639`) con il FIR passa-basso nel decimatore e
  la finestra Statistiche tolta. `build.ps1` → scansione privacy dello zip (nessun
  `config.json`, `logs/`, `models/`, `runtime/`, `devtest/`, `handoff.md`, `.ogg`/`.wav`/
  `.onnx`/`.pyc`; le uniche corrispondenze "labor"/"andreotti" sono "elaborazione",
  "collaborato" e il nome del repository pubblico) → release + asset via REST su
  `uploads.github.com` (gh CLI assente) → verifica scaricando l'asset di
  `releases/latest`. Da provare su un altro PC: la tabella prima/dopo è misura su toni, non
  su una sessione reale con periferica a 48 kHz.
## Cronologia modifiche

- 2026-12-07 20:55: **rilasciata la v1.0.27** — `noscribe-live-20261207-2051.zip` (770.144 byte,
  46 file, sha256 `f07e3ae5…b76cd8` riverificato dal ridownload), tag `v1.0.27` (`70dbbba` su
  `e2f4edc`), release <https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.27>.
  Dentro: la **soglia del segmenter relativa al materiale** (il volume di riproduzione non chiude più
  la porta: 25% → 98-99% di audio al motore sui livelli bassi) con la **rete di sicurezza** che manda
  al motore i secondi non capiti invece di cancellarli, il **registro `logs\sessione-<timbro>.log`**
  uno per sessione (intestazione PC/scelte, ogni chunk, pie' di pagina coi conteggi e i tempi per
  stadio, percorsi e chiavi mascherati, ultimi 20), e i **tempi per stadio sempre raccolti**.
  `zip_scan` **SCAN OK** su zip di build e sul ridownload; suite **25/25 rc=0** (nuovo
  `session_log_test` 11 casi, `segmenter_test` +4). Caveat scritti nella release: correzione misurata
  su materiale simulato, e su PC senza GPU ora il motore vede più audio (`RITARDO` in barra).

- 2026-12-06 19:27: **rilasciata la v1.0.26** — `noscribe-live-20261206-1926.zip` (762.719 byte,
  45 file, sha256 `57f78c7c…1301` riverificato dal ridownload), tag `v1.0.26` (`c10f611` su
  `d177d12`), release <https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.26>.
  Dentro: i **palloncini d'aiuto** su 39 controlli (anche su quelli spenti durante una sessione, con
  testo che segue lo stato su **Avvia/Ferma**) e le **durate leggibili** negli avvisi di stallo, più il
  fix dell'avviso `sorgente muta` che partiva a riposo con secondi da epoch. `zip_scan` **SCAN OK** su
  zip di build e sul ridownload; suite **24/24 rc=0**. Caveat dichiarati nella release: i palloncini
  sono verificati con eventi sintetici (il gesto del mouse vero resta a lui) e gli avvisi di stallo
  restano validati solo con fili/sorgenti finti, perché qui non c'è scheda audio.

- 2026-12-06 18:52: **palloncini d'aiuto su tutta la finestra (poi rilasciata come v1.0.26 alle 19:27)**.
  L'utente: «aggiungimi i palloncini di help come una volta: se vado col mouse su un flag e mi fermo
  deve apparire un palloncino che dice cosa fa quel controllo». Nuovo `app/tooltip.py` (Tkinter puro:
  `after` da 420 ms su `<Enter>`, chiusura su `<Leave>`/clic/rotella, `Toplevel` senza bordi topmost,
  `wraplength` 340 px, clamp ai bordi schermo, `_visible` = uno alla volta, `hide_all()`); testo anche
  **dinamico** (funzione) così **Avvia/Ferma** spiegano quello che fanno adesso; `App._attach_help()`
  aggancia **39 controlli** (compresi modello, lingua, **CPU/GPU**, **Modelli…**, **Aggiorna**,
  **Blocchi**, **Pausa**, **Profilo auto**, **Rifinisci alla fine**, **Opacità testo**, **Salva log
  testo**, traduzioni, **File…**, **Rifinisci**, **Copia/Salva/Pulisci**, **Esporta…**, **Video…**,
  **In primo piano**, **Testo sovrapposto**, **Prestazioni**, **Chiudi in tray**, la **riga di stato**)
  e per questo i widget anonimi hanno ricevuto un nome; `_quit()` chiude i palloncini e **annulla il
  pump**. Nome di famiglia trovato dal test: `capture_stall` partiva **a riposo** (`_cap_last_t` a 0.0
  → «Nessun campione dalla sorgente da 1796577674 s») — ora la guardia `worker is None or not
  _cap_last_t` blocca il conteggio, e `_dur_text()` rende le durate in «42 s / 3,5 min / 1 h 5 min».
  Nuovo `devtest/tooltip_test.py` (15 casi, **39 agganci**, copertura, 420 ms, uno-solo-alla-volta,
  controlli bloccati, battito vivo, uscita pulita), `problems_test` sale a **18 casi** (12b = nessuno
  stallo inventato). Suite **24/24 rc=0** 18:38-18:52, config reale intatto (30 chiavi, `deepl`,
  `auto_profile` vero). README (**Novità v1.0.26** + **Aiuto sui controlli (palloncini)**), `timeline.md`
  v1.0.26 e blocco v1.0.26 in **Stato**. `APP_VERSION` già `1.0.26`: al via per la build.

- 2026-12-06 17:48: **rilasciata la v1.0.25** — `noscribe-live-20261206-1748.zip` (755.777 byte,
  44 file, sha256 `5b1f27a5…6493` riverificato dal download), tag `v1.0.25` (`740c404` su
  `1dc19ee`), release <https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.25>.
  Dentro: la **rifinitura a fine sessione** (domanda prima dello scambio, copia `-dal-vivo.txt`,
  rifiuto dello scambio se la copia fallisce), **nessun guaio nascosto** (riga `⚠`/`✕`, barra
  ambra, **Resoconto di questa sessione**, pump che sopravvive alle eccezioni, dialog di crash,
  `_reason()` del filesystem), il live **senza `initial_prompt`**, `Blocchi` fino a 20 s col tetto
  dell'utente rispettato, Profilo auto di default con prova fino a 12 s, isolatore saltato sulla
  sessione giudicata musica, righe timbrate per sessione. `zip_scan` **SCAN OK** su zip di build e
  sul ridownload; suite **23/23 rc=0**. Caveat dichiarati nella release: stalli e perdite validati
  con sorgenti/fili finti (qui non c'è scheda audio) e rifinitura provata con motore finto + un
  passaggio reale timed su file.

- 2026-12-06 16:20: **nessun problema può restare nascosto (non ancora rilasciato, è la v1.0.25)**.
  Seconda correzione dell'utente al lavoro sulla rifinitura: *«"la rifinitura non deve toccare
  niente di nascosto" no intendo dire che il programma non può avere problemi senza avvisare
  l'utente»*. `app/main.py`: blocco `# ---------- guai del programma ----------`
  (`_problem`/`_drop_problem`/`_show_problem`/`_bad_line`/`_watch_worker_end`/
  `_watch_problem_signals`/`_session_problem_summary`/`_ui_fault`/`_on_callback_error`/`_save_cfg`)
  con soglie `CAPTURE_STALL_S` 8 s, `TEXT_STALL_S` 60 s, `LOST_NOTE_MIN` 3, `PROBLEM_REPEAT_S` 60 s
  e stile `StatusBad.TLabel`; `_pump_ui` reso un battito che un'eccezione non ferma;
  `report_callback_exception` e dialog di crash in `__main__` (con `pythonw` non c'è console);
  `_reason(exc)` per dire *perché* il filesystem ha detto no senza percorsi; `config.save()`
  restituisce l'`OSError`. Ogni sito silente convertito: filo morto, OGG, header/append del file di
  sessione, probe, isolatore, livella, motore per blocco, controllo lingua, traduttore, coda finale,
  perdite del driver, config non salvato, copia della rifinitura. Due bug reali trovati: lo scambio
  della rifinitura **avveniva anche se la copia `-dal-vivo.txt` falliva** (testo dal vivo perso) e
  le righe in coda di una sessione fermata **finivano nel testo/file di quella successiva** (ora
  `("line", session_stamp, …)` e scarto + `dropped`). Nuovo `devtest/problems_test.py` (17 casi),
  caso 9 in `refine_test`, corsa di `integration.py` stabilizzata; suite **23/23 rc=0** e
  `config.json` reale ripristinato + protetto da `atexit` nei test che lo scrivono. Documentato in
  README (**Se qualcosa non va: gli avvisi in finestra**), `timeline.md` e nella sezione v1.0.25.


- 2026-12-06 15:25: **rifinitura a fine sessione (non ancora rilasciata, sarà la v1.0.25)**.
  L'utente: «io non voglio più che succeda che il programma funziona male live, poi faccio
  *file* ed esce una trascrizione perfetta» e, dopo la prima versione automatica, «quantomeno non
  senza avvisarmi». Implementato in `app/main.py`: buffer grezzo della sessione (`_tap_audio` in
  `_on_audio`, int16 16 kHz, ultimi 20 minuti), un passaggio `Engine.transcribe_file` a `_stop`
  quando il Profilo auto dice *musica*/*continuo*, scambio del testo **solo dopo la domanda**
  dell'utente, copia `sessione-<stamp>-dal-vivo.txt` e file di sessione riscritto; pulsante
  **Rifinisci**, casella **Rifinisci alla fine** (`refine_final`, default True), `Avvia`/`File…`
  bloccati durante. Misurato: 213 s di brano = 29,3 s di muro. `devtest/refine_test.py` nuovo,
  `devtest/refine_cost.py` nuovo, `devtest/smoke_ui.py` copre la UI e ripristina `config.json`.


- 2026-12-06 14:25: **v1.0.25 preparata (non pubblicata) — il divario live/file sul cantato**. L'utente: «da file
  risultati quasi perfetti, in live PESSIMI» su `Nekron (feat. Bigg Jus).mp4` sul Desktop.
  Riprodotto con `devtest/live_vs_file.py` (213 s, riferimento = percorso file proprio dell'app):
  live a 6 s **28,2%**, a 12 s **40,9%**, contro 100% del file. Due leve, entrambe misurate:
  (1) il **prompt di contenuto** del filo — rimosso (dettagli e numeri in *Stato*); (2) il
  **tetto dei blocchi** — la prova del profilo ora arriva a 12 s su una finestra di 36 s.
  Aggiunta la rete sull'**Isolatore voce** (saltato quando il verdetto è *musica*).
  `APP_VERSION` = **1.0.25**.

- 2026-12-06 11:42: **release v1.0.24 — DeepL**. L'utente riporta «ho la apikey di deepl … ma non
  funziona». Riprodotto: la sua chiave, chiamata dal client dell'app → `TranslationError chiave API
  DeepL non valida`; la stessa chiave con curl → `200` + `{"character_count":0,"character_limit":1000000}`.
  Diff esatto: chiave **nel corpo** → `HTTP 403` «Missing Authorization header, expected
  'Authorization: DeepL-Auth-Key <API key>'»; chiave **nell'header** → `HTTP 200` «Ciao mondo».
  Fix in `app/translate.py` (header `Authorization: DeepL-Auth-Key`, nel corpo solo `text`/
  `target_lang`) + `_http_message()` che porta il motivo del server nell'avviso.
  `devtest/translate_test.py` **asseriva la richiesta vecchia** (`auth_key` nel corpo) ed era verde
  contro un'API che rispondeva 403 → ora asserisce header, assenza di `auth_key` dal corpo, 403 e 456.
  Prove dal vivo con la sua chiave: EN→IT «E così, miei concittadini americani…», IT→EN «Excuse me,
  where's the station?», vuoto → `""`, chiave inventata → «chiave API DeepL non valida (Forbidden…)».
  `integration OK` + `UI smoke OK` + `translate OK` rieseguiti dopo il fix. Zip
  `noscribe-live-20261206-1140.zip` (740.759 byte, 44 file, sha256 `5f12aad001f81a98…`) scansionata
  con il nuovo `devtest/zip_scan.py` (nessun percorso/nome utente/chiave) e **riverificata
  ridownloadandola**: identica. Release <https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.24>.

- 2026-12-05 09:07: **riesame post-rilascio, nessuna nuova release**. `app/` è identico al tag
  `v1.0.23` (`git diff --name-only 65c799f..HEAD -- app` vuoto: i 4 commit dopo il tag sono
  `devtest/` + `handoff.md`), quindi rilasciare di nuovo significherebbe far installare a due PC lo
  stesso programma con un numero diverso e perdere la traccia di **quale** build valida il profilo.
  Fatto: `integration.py` e `profile_live_test.py` rieseguiti verdi con output identico alla notte,
  `config.json` confrontato byte per byte prima/dopo (invariato), e corretto in `4565782` l'`if`
  senza corpo che rende `devtest/band_audit.py` non compilabile (il claim «py_compile OK» delle
  00:55 era **falso**, ora la riga Test dice come stanno le cose).

- 2026-12-04 22:02: **decimatore con FIR passa-basso** (`app/resample.py`, richiesta: «il
  segnale voce filtrato che va al motore è troppo povero di frequenze»). Misurato con
  `devtest/band_audit.py`: il filtro voce NON è il problema (0/80 bande mel perdono >3 dB,
  peggiore −1,55 dB, A/B tiny identico a una parola) e sopra 8 kHz Whisper non ha orecchie
  (bin 0-8000 Hz, centro banda 80 = 7680 Hz). Lo era il `_resample` di fallback, identico in
  `app/audio.py` e `app/wasapi.py`: interpolava e poi applicava una media mobile da 3 tap a
  16 kHz, il cui null cade a 16000/3 = 5333 Hz. Prima/dopo (toni a 48 kHz, dB sulla RMS del
  seno): 4 kHz −9,5 → 0,0; 5 kHz −22,1 → 0,0; **5,33 kHz −49,8 → 0,0**; 6 kHz −17,2 → 0,0;
  7 kHz −11,0 → −3,2; 14 kHz (si piega a 2 kHz) −1,9 → −54,2. Ora il passa-basso (sinc Hann
  96 tap, cutoff 7,2 kHz) lavora sul segnale a 48 kHz **prima** dell'interpolazione, e
  `audio.py`/`wasapi.py` puntano entrambi a `resample.resample` (l'implementazione duplicata
  è stata unificata).
  Vale solo sui percorsi che ripiegano sul formato nativo: qui il loopback ottiene 16 kHz
  dall'SRC di Windows (test live: sr=16000) e dshow esce già a 16 kHz. Non ancora rilasciato.
- 2026-12-03 22:40: **rimossa la finestra Statistiche** (richiesta: «puoi togliere la casella e
  il pannello statistiche allora»). `app/stats.py` e `devtest/stats_test.py` eliminati; via
  la casella **Statistiche** (`stats_var`), i metodi `STATS_INTERVAL_MS`/`_toggle_stats`/
  `_stats_row`/`_open_stats`/`_close_stats`/`_update_stats` (112 righe) e la chiave
  `stats_enabled` da `app/config.py`. Ciò che la finestra mostrava e il pannello no — i quattro
  contatori di sessione — è passato nel nuovo gruppo **Sessione**
  (`_perf_text_row`, `self.perf_session`, `_update_perf_session()` chiamato da `_update_perf`).
  smoke_ui verificato anche lì; suite verdi (smoke_ui, perf_test, wave_test, integration,
  segmenter, volume_level). Non ancora rilasciata. Lo screenshot `devtest/perf_panel.png` del
  README precede il gruppo **Sessione**: da rigenerare in una sessione reale.
- 2026-12-03 22:13: ripubblicato l'asset di **v1.0.21** come
  `noscribe-live-20261203-2213.zip` (731.610 byte): stesso codice, `timeline.md` dentro il
  pacchetto che cita la tag invece del proprio nome di file (così resta vera). Sostituito via
  REST (`DELETE /releases/assets/828621926` + upload su `uploads.github.com`); l'asset
  precedente `noscribe-live-20261203-2008.zip` (731.551 byte) aveva già 2 download.
- 2026-12-03 20:12: pubblicata release **v1.0.21** (`noscribe-live-20261203-2008.zip`,
  731.551 byte, tag `v1.0.21`, commit `7066994`) con pannello Prestazioni + forma d'onda,
  Livella voce, avviso lingua parlata, avviso buffer/silenzio e zip alleggerito;
  pubblicazione via REST API (gh CLI assente su questo PC), `releases/latest` verificato.
- 2026-12-03 20:07: **distribuzione più pulita + `timeline.md`** (richiesta dell'utente,
  guardando il contenuto di `D:\noscribe-live-20261203-1539`): `build.ps1` non include più
  `setup.cmd`, `start-debug.cmd`, `diagnostica.cmd` e `handoff.md` nello zip; restano
  `setup.ps1` (lo esegue il launcher al primo avvio) e `start.cmd` (fallback dell'updater e
  avvio senza exe). Messaggi UI/diag e README riscritti di conseguenza; nuova
  `timeline.md` con le novità dalla v1.0.0 alla v1.0.21 (date, nome e byte di ogni asset,
  letti dall'API releases di GitHub) linkata dal README. `APP_VERSION` → **1.0.21**
  (release in corso). Test: `update_test`, `wave_test`, `perf_test`, `audio_fallback_test`,
  `smoke_ui` OK.

- 2026-12-03: **working tree (non rilasciato)** — **pannello Prestazioni opzionale** + **forma d'onda a 3 corsie**
  (`app/perf.py`, `app/meters.py`, `app/gpu.py`, checkbox **Prestazioni** / `perf_panel`, default
  spento): indicatori a segmenti LED per CPU/CPU app/RAM app/RAM/GPU/VRAM e per i 7 moduli della
  filiera (cattura, segmenter, isola, livella, motore, traduttore, ogg) con `s/s` in media mobile
  e `x rt`; GPU via NVML → contatori PDH per-PID → `nvidia-smi`, `None` (mai zeri inventati) se
  nessuna via funziona; campionamento in thread separato, costo ≈0 a pannello chiuso. Fix
  duplicazione nei log: tolto `ogg_samples` (= `len(feed)`, identico a `motore`), la colonna
  **audio file** ora viene dal contatore reale dell'`OggRecorder`. Misurati i **livelli di
  rimozione musica** sul brano reale dell'utente: nessun livello aggiuntivo integrato (α≥2 e
  cascate peggiorano la trascrizione e costano 1,3–1,5x RTF); numeri completi in Stato/limitazioni.
  Nuovi `devtest/perf_test.py` e `perf_live.py`, sezione prestazioni in `smoke_ui.py`,
  asserzione SRT di `integration.py` resa stabile (dipendeva dal carico della macchina, non dal
  codice). README: sezione **Pannello prestazioni** e paragrafo *Log audio* riscritto.
  Nel pannello anche il viewport della forma d'onda (`app/waveview.py` + `devtest/wave_test.py`):
  Ingresso / Isola voce / Al motore, asse a tempo reale, ~16 µs per blocco solo a pannello aperto.
  L'avviso «stesso buffer» distingue ora il silenzio reale da un driver inceppato
  (`SILENT_RMS`, contatori `capture_silent_*`, messaggio info separato): con l'uscita di
  Windows muta non parla più di guasto.
- 2026-12-02: **diagnostica campioni** (dopo la v1.0.11, non pubblicata): nuovo `app/audio_diag.py` (contatori per stadio + riga/riepilogo), `_on_audio` conta i campioni catturati e stima gli stalli >0,5 s, `audio.py` intercetta i `data discontinuity` di soundcard, `Segmenter` conta pre-roll/coda/blocchi corti, il worker conta VAD in/out, chunk vuoti e campioni OGG; casella **Log audio** (`save_audio_diag`, default off) → `logs/audio-<data>.txt`, riepilogo ogni 15 s in `logs/app.log`; `chunk … vad -Xs` nel log; test segmenter/smoke aggiornati.
- 2026-12-02: pubblicata release **v1.0.11** (`noscribe-live-20261202-2329.zip`, 694 KB, commit `056e180`): fix issue #4, slider Opacità testo, log/OGG di sessione opzionali (default off), updater senza console residua; `APP_VERSION` = 1.0.11.
- 2026-12-03: pubblicata release **v1.0.12** (`noscribe-live-20261203-0009.zip`, 700 KB): diagnostica dei campioni per stadio (`app/audio_diag.py`, casella **Log audio**, `logs/audio-<data>.txt`, riepiloghi `diag audio:` in `logs/app.log`, conteggio `persi_driver` delle interruzioni WASAPI, stalli di cattura, contatori VAD/motore/OGG); test del segmenter con identità dei contatori, smoke UI e integration aggiornati; `APP_VERSION` = 1.0.12.
- 2026-12-03: pubblicata release **v1.0.13** (`noscribe-live-20261203-0049.zip`, 704 KB): rilevamento dei blocchi identici consecutivi in cattura (`capture_repeats`) e all'ingresso del motore (`feed_repeats`), campo `ripetuti` nella diagnostica e avviso UI dopo 5 blocchi uguali; analisi della issue #4: gli OGG da microfono sono un blocco da 100 ms ripetuto (corr 0,95) e quasi silenzioso, la sessione loopback è pulita; test smoke/segmenter/fallback OK; `APP_VERSION` = 1.0.13.
- 2026-12-03: pubblicata release **v1.0.14** (`noscribe-live-20261203-0057.zip`, 702 KB): più priorità alla cattura audio — `Engine` usa `core fisici − 1` su CPU, i thread di cattura (callback PortAudio del device e thread del loopback soundcard) passano a priorità HIGHEST, `config.py` imposta `OMP_WAIT_POLICY=PASSIVE`; smoke UI, segmenter e audio fallback OK; `APP_VERSION` = 1.0.14.
- 2026-12-03: pubblicata release **v1.0.18** (`noscribe-live-20261203-0222.zip`, 717 KB / 734.065 byte, commit `903c57c`): l'utente vedeva nel hint «ffmpeg: error opening input file dummy», errore atteso dell'input fittizio di `-list_devices`. `list_error_text` ora ignora `dummy`/`Immediate exit` e preferisce «Could not enumerate audio only devices»; `list_output_tail` scrive nel log le ultime righe ffmpeg. Lo script elevato esce con **3** se il setup non lascia le DLL in Program Files/(x86) (tipico blocco antivirus) e **4** se `regsvr32` fallisce; l'app mostra messaggi dedicati. Se le DLL esistono ma `virtual-audio-capturer` non è elencato, Ricarica propone `register_filters` (sola registrazione 32/64, un UAC) e riporta l'esito; `filter_dlls()` annotato dopo il setup. Test: dshow (script con exit 3/4, estrazione motivo), batch di registrazione eseguito senza DLL → exit 3, smoke/audio fallback/integration OK; `APP_VERSION` = 1.0.18.
- 2026-12-03: pubblicata release **v1.0.17** (`noscribe-live-20261203-0158.zip`, 714 KB / 731.291 byte, commit `2b90412`): l'utente segnalava che dopo l'installazione l'app continuava a dire «nessun dispositivo audio directshow rilevato» e a proporre il download. Causa: il setup vendor registra `audio_sniffer.dll` solo con il regsvr32 32-bit (Inno in modalità 32-bit, Program Files (x86)), quindi il ffmpeg 64-bit non vede `virtual-audio-capturer`. `run_installer` ora esegue un solo comando elevato che dopo `setup /SILENT` re-registra `audio_sniffer.dll`/`audio_sniffer-x64.dll` con regsvr32 SysWOW64/System32 provando entrambe le cartelle Program Files; `list_devices` conserva la riga ffmpeg della lista vuota (`last_list_error`) e il hint ambra la mostra; `scrcap_attempted` in `config.json` evita di riproporre l'installazione a ogni Ricarica (avviso informativo una volta per sessione) e si azzera quando un dispositivo viene trovato. Test: `install_script` (righe regsvr32 32/64), `list_error_text`, dshow/audio fallback/smoke/integration OK, sintassi PowerShell dello script elevato verificata; `APP_VERSION` = 1.0.17.
- 2026-12-03: pubblicata release **v1.0.16** (`noscribe-live-20261203-0146.zip`, 711 KB / 728.557 byte, commit `b8d7576`): in modalità DirectShow con lista vuota l'avviso non è più grigio: stile `HintWarn.TLabel` (ambra grassetto) e dialogo `_offer_dshow_setup` al cambio sorgente/Ricarica. Se ffmpeg manca propone il download; altrimenti propone di scaricare e installare **screen-capture-recorder v0.13.3** (URL GitHub pinnato, 58.130.654 byte, SHA-256 verificato prima dell'esecuzione) con elevazione UAC e Inno `/SILENT /SUPPRESSMSGBOXES /NORESTART`; al termine rileva `virtual-audio-capturer`, aggiorna la lista e chiede il riavvio (`_restart_app`); nessun download senza conferma. Test: dshow installer guard/checksum, smoke UI con prompt rifiutato e hint ambra, dshow/audio fallback/smoke/integration OK; `APP_VERSION` = 1.0.16.
- 2026-12-03: pubblicata release **v1.0.15** (`noscribe-live-20261203-0134.zip`, 708 KB / 724.942 byte, commit `6a30081`): loopback `soundcard` con ring WASAPI da 1 s invece di 100 ms (il ring da 100 ms andava in overflow quando il thread Python si fermava, con `data discontinuity` e parole mancanti dopo 30–60 s); blocchi consegnati restano da 100 ms. Nuova sorgente **Audio di sistema (DirectShow)** (`app/dshow.py`, terza voce in `SOURCE_MODES`): elenco dispositivi via ffmpeg (`-list_devices true -f dshow`), cattura `-f dshow -ac 1 -ar 16000 -f s16le` con `rtbufsize` 64 MB letta a blocchi da 100 ms, download di ffmpeg proposto all'avvio, `dshow_device` in `config.json`, hint per ffmpeg/driver mancanti, errori di avvio/cattura riportati con la coda di stderr; README aggiornato; `APP_VERSION` = 1.0.15; nuovi test `devtest/dshow_test.py`, smoke UI esteso alla modalità DirectShow, audio fallback e smoke OK.
- 2026-12-02: **issue #4 (stuttering/ripetizioni)**: `streaming.Segmenter` non duplica più il blocco che rileva l'inizio del parlato (`cur = list(pending)`) e non riporta audio già emesso nel chunk successivo (niente pre-roll sovrapposto, 12→0 blocchi duplicati sulla sessione dell'issue); prompt di continuità a 120 caratteri tagliati a parola intera e non usato sotto 1 s; `collapse_repeats` elimina i loop di ≥3 parole in `_clean_text`; regressione in `segmenter_test.py`.
- 2026-12-02: **trasparenza e salvataggi opzionali**: slider **Opacità testo** 30–100% nella finestra principale (sincronizzato con Ctrl+rotella e menu overlay, salvataggio debounce 300 ms), caselle **Salva log testo** e **Salva audio OGG 128 kbps** (`save_session_text`/`save_session_audio`, **default false**: il salvataggio è una scelta esplicita), `OggRecorder` a 128 kbps; smoke UI esteso e README aggiornato.
- 2026-12-02: **updater senza console residua**: il riavvio senza `noScribeLive.exe` usa `start "" /D "%ROOT%" cmd /c start.cmd` (START su un .cmd lasciava il prompt aperto); test `update_test.py` aggiornato.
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
- 2026-12-01: distribuibilità: `start.cmd`/`start-debug.cmd`/`diagnostica.cmd` eseguono il setup al primo avvio; `setup.ps1` controlla prima il VC++ di sistema e usa `vendor\vcredist` solo se serve; `.gitattributes`; `build.ps1 -Model`; zip con `vendor/`; release GitHub con pacchetto leggero.
- 2026-12-01: pannello **Video…**: `app/ffmpeg.py` (download portatile BtbN, burn-in/soft, progresso, zip-slip guard), UI con thread e stati, `setup.cmd -Ffmpeg`, diagnostica ffmpeg, test unitari e render reale.
- 2026-12-01: fix distribuzione: `app/hf_download.py` (fallback copia/spostamento se i symlink non sono consentiti, WinError 1314) usato da UI e setup; `setup.ps1` verifica `$LASTEXITCODE` dopo pip e download; test `hf_download_test.py`; build da clone pulito verificata.
- 2026-12-01: pubblicata release **v1.0.0** con zip sorgenti self-bootstrap (`start.cmd` scarica tutto al primo avvio); README con link release.
- 2026-12-01: avvio con **noScribeLive.exe**: launcher C# (`launcher/launcher.cs`, .NET Framework) compilato da `build.ps1` con `csc.exe` e incluso nello zip; al primo avvio esegue `setup.ps1` e poi apre l'app senza console; README riscritto (requisiti, privacy, exe, SmartScreen); release **v1.0.1**.
- 2026-12-01: **finestra sovrapposta** opzionale (`Testo sovrapposto`): testo che scorre in Toplevel topmost, opacità 30–100% (menu destro/Ctrl+rotella), dimensione libera con geometria e alpha salvati in `config.json`, ripristino default; smoke UI esteso; README aggiornato.
- 2026-12-01/02: **finestra statistiche** opzionale (`Statistiche`): `app/stats.py` (psutil + `nvidia-smi` per GPU/VRAM), Toplevel topmost aggiornata ogni 1 s (CPU, RAM, processo, GPU, stato sessione, latenza/ultima frase, media, frasi scartate), `stats_enabled` in `config.json`; test `stats_test.py` e smoke UI; README aggiornato.
- 2026-12-02: **chiusura in tray** opzionale (`Chiudi in tray` nella barra di stato): `app/tray.py` (pystray + Pillow, icona generata, menu Mostra/Esci), X nasconde la finestra e la trascrizione continua, callback verso `ui_q`, `_quit` con stop sessione/icona, `close_to_tray` in `config.json`; dipendenze `pystray`/`pillow`; test `tray_test.py`, smoke UI e prova reale end-to-end; fix layout: `Text` con `height=8` (la barra di stato non viene più tagliata a 125% DPI); README aggiornato.
- 2026-12-02: pubblicata release **v1.0.2** (`noscribe-live-20261202-0011.zip`, 649 KB) con overlay, statistiche e tray; launcher compilato (`noScribeLive.exe`); pubblicazione via REST API per crash di `gh`.
- 2026-12-02: **download con wget**: `app/download.py` (wget `-c`/retry → curl.exe → urllib, progresso via polling), usato da `ffmpeg.download_ffmpeg`; stessa catena in `setup.ps1` (`Download-File`) per il runtime Python; test `download_test.py`, mock ffmpeg e verifica PowerShell; README/handoff aggiornati.
- 2026-12-02: pubblicata release **v1.0.3** (`noscribe-live-20261202-0021.zip`, 652 KB) con download wget/curl e launcher; pubblicazione via REST API (gh in crash).
- 2026-12-02: **fix issue #1 (avvio audio)**: `_ensure_com()` in `audio.py` prima di ogni chiamata a `soundcard` (loopback su thread worker: `0x800401f0`); `list_input_devices` preferisce WASAPI→MME ed esclude WDM-KS; `AudioSource.start` ripiega sulla stessa periferica per nome su WASAPI/MME quando PortAudio non apre il device WDM-KS (`WdmSyncIoctl`), errore finale con tutti i tentativi; test `audio_fallback_test.py`, README/handoff aggiornati.
- 2026-12-02: pubblicata release **v1.0.4** (`noscribe-live-20261202-0048.zip`, 653 KB) con il fix audio della issue #1; pubblicazione via REST API (gh in crash).
- 2026-12-02: **fix issue #2 (download NLLB)**: `config._ensure_standard_streams()` ricostruisce `sys.stdout/stderr` su `nul` quando mancano (pythonw) e imposta `HF_HUB_DISABLE_PROGRESS_BARS=1`; messaggio d'errore non più duplicato in UI; test `stdio_test.py` e download reale NLLB sotto pythonw (647,4 MB) OK; handoff aggiornato.
- 2026-12-02: **Pulisci** (pulsante + Ctrl+L): conferma, svuota testo/`transcript`/cue/overlay/contatori, la sessione in corso continua; file di sessione intatto; smoke UI esteso e screenshot verificato.
- 2026-12-02: issue **#1 chiusa** come completata (fix nella v1.0.4, conferma dell'utente) con commento pubblico e link alla release.
- 2026-12-02: pubblicata release **v1.0.5** (`noscribe-live-20261202-0107.zip`, 655 KB) con Pulisci (Ctrl+L) e fix download NLLB; pubblicazione via REST API (gh in crash).
- 2026-12-02: **download modelli Whisper al primo uso**: `engine.model_cache_dir/model_downloaded/ensure_model`; `_start_worker` scarica il modello mancante prima di creare il motore, messaggi `model_dl`/`model_ready` e avanzamento in MB nella barra di stato (`_pump_ui`, `_dir_size`); test `model_download_test.py`, `model_fetch_test.py` (base reale 147,9 MB + load) e smoke UI esteso; README aggiornato.
- 2026-12-02: pubblicata release **v1.0.6** (`noscribe-live-20261202-0201.zip`, 656 KB) con il download dei modelli Whisper non pre-scaricati; pubblicazione via REST API (gh in crash).
- 2026-12-02: **latenza e dialoghi mancanti**: segmenter a blocchi brevi (pausa 0,4 s, target 4 s, max 6 s, pre-roll 0,5 s); coda audio senza limite (nessuno scarto) con `coda`/`ritardo` nella barra e avviso oltre 15 s; log `chunk … infer … coda`; overflow dell'input e interruzioni del loopback segnalati; fallback GPU→CPU con modello consigliato e avviso per modelli pesanti su CPU; test `segmenter_test.py`, smoke backlog e audio overflow; README aggiornato.
- 2026-12-02: **Blocchi configurabili, filtro voce e soglia VAD**: selettore `Blocchi` 2–15 s (default 4, max 1,5×) salvato in `segment_seconds`; checkbox `Filtro voce` per attivare/disattivare il VAD (`vad_filter`); slider `Soglia` 0,10–0,90 (`vad_threshold`, default 0,50, attivo solo col filtro) passato a Silero via `vad_parameters`; `Engine.transcribe` accetta `vad_filter`/`vad_threshold`; test `engine_flags_test.py`, segmenter con target 2 s e smoke UI esteso; README aggiornato.
- 2026-12-02: **setup iniziale GUI e pannello modelli**: `setup.ps1` con `-Plan` (elenco componenti e dimensioni) e `-Gui` (marker `@@COUNT/@@STEP/@@DONE/@@ERROR`), pip/download con log separati; `launcher/launcher.cs` riscritto con finestra di consenso (ListView componenti/dimensioni/totale) e avanzamento (barra generale + passo, dettaglio MB, Annulla), marker `.setup-failed` per riprovare; `build.ps1` referenzia `System.Drawing`; `start.cmd` usa l'exe; in `main.py` pulsante **Modelli…** (stato/dimensione, Scarica con avanzamento, Usa, Rimuovi) e conferma con dimensione se si avvia con modello mancante; `engine.remove_model`; smoke UI e README/handoff aggiornati.
- 2026-12-02: pubblicata release **v1.0.7** (`noscribe-live-20261202-1207.zip`, 677 KB) con pannello GUI di primo avvio, gestore Modelli…, consenso sul modello mancante, Blocchi/Filtro voce/Soglia e fix latenza/coda; `Test-RepoReady` evita di riproporre modelli già completi nel piano; pubblicazione via REST API (gh in crash).
- 2026-12-02: pubblicata release **v1.0.8** (`noscribe-live-20261202-1501.zip`, 682 KB) con **avviso nuova versione e aggiornamento in-app**: `app/update.py` (controllo `releases/latest` in background, confronto versioni, validazione ed estrazione zip in `updates\staging-X`, `apply_update.cmd` che attende il PID, copia con robocopy escludendo dati utente e riavvia), versione nell'intestazione e pulsante **Aggiorna a vX**, avanzamento nella status, blocco durante trascrizione/download, gestione errori; `updates/` in `.gitignore`; test `update_test.py` (incluso robocopy/riavvio reale su cartella temporanea) e smoke UI; README aggiornato; pubblicazione via REST API (gh in crash).
- 2026-12-02: **trascrizione file e audio di sessione**: pulsante **File…** (`state="file"`,
  Annulla, avanzamento, traduzione, sessione/export/video) con `app/media.py`
  (decode PyAV → 16 kHz mono, `speech_only` con lo stesso VAD Silero del motore) e
  `Engine.transcribe_file` (segmenti con timestamp, `condition_on_previous_text`, stop);
  ogni sessione realtime salva `sessione-*.ogg` (Opus mono, `app/session_audio.py`) con i
  blocchi PCM inviati al motore dopo il filtro voce e lo cita nell'header; worker
  pre-filtra con `speech_only` e chiama `transcribe(..., vad_filter=False)` per non
  eseguire il VAD due volte; test `media_test.py`, `file_mode_test.py`, `engine_flags_test.py`,
  smoke UI e integration aggiornati; README/handoff aggiornati; incluso nella v1.0.9.
- 2026-12-02: **blocchi variabili guidati dalla pausa**: `app/streaming.py` chiude il blocco quando la pausa nel parlato raggiunge `pause_s` (opzione **Pausa**, 0,2–2,0 s, default 0,4, `pause_seconds` in `config.json`), altrimenti al tetto `Blocchi` (2–15 s, ora massimo rigido, niente più 1,5×); rimossi il taglio sul calo di energia dopo il target e le relative variabili; coda di silenzio oltre 0,12 s tagliata, pre-roll 0,5 s invariato; UI con combo **Pausa** accanto a Blocchi (persistita, inclusa nei widget disabilitati durante la trascrizione); test `segmenter_test.py` riscritto (pausa breve non taglia, pausa più lunga ritarda l'emissione) e smoke UI esteso; README/handoff aggiornati; incluso nella v1.0.9.
- 2026-12-02: **overlay senza bordo**: `overrideredirect(True)` sulla finestra sovrapposta (niente cornice/titolo, non appare in taskbar/Alt-Tab); spostamento trascinando il testo e ridimensionamento trascinando i bordi (zona 7 px, cursore `size_*`, qualsiasi lato/angolo, minimo 320×90 applicato nel codice); chiusura dal menu destro o dalla casella; `_overlay_press/_overlay_drag_move/_overlay_release/_overlay_hit/_overlay_hover`, stato drag azzerato alla chiusura; smoke UI esteso (overrideredirect, drag +30/+20, resize +20/+15 da `se`); README/handoff aggiornati; incluso nella v1.0.9.
- 2026-12-02: pubblicata release **v1.0.9** (`noscribe-live-20261202-1621.zip`, 690 KB) con trascrizione file (`File…`, `app/media.py`, `Engine.transcribe_file`), audio di sessione OGG, blocchi variabili a pausa (`Pausa` 0,2–2,0 s, `Blocchi` come tetto) e overlay senza bordo; `APP_VERSION = 1.0.9`; pubblicazione via REST API con token dal Credential Manager (blob UTF-8; `gh` in crash).
- 2026-12-02: **fix issue #3 (aggiornamento in-app)**: `_handle_ui_msg("update_ready")` avvia `cmd.exe /c apply_update.cmd <BASE_DIR> <stage> <pid>`; prima gli argomenti non venivano passati e lo script tentava `\start.cmd` (screenshot dell'issue); aggiunta guardia `exit /b 2` se root/stage mancano; smoke UI verifica la riga di comando e `update_test.py` lancia lo script senza argomenti (exit 2); incluso nella v1.0.10.
- 2026-12-02: pubblicata release **v1.0.10** (`noscribe-live-20261202-2235.zip`, 691 KB) con il fix dell'updater; nota: da v1.0.8/v1.0.9 il primo passaggio va fatto a mano (updater rotto), dalla v1.0.10 il pulsante Aggiorna funziona; `APP_VERSION = 1.0.10`.
