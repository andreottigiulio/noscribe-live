# Timeline delle versioni

Novità per versione, dalla prima release a quella corrente. Le release sono su
<https://github.com/andreottigiulio/noscribe-live/releases>: ogni tag ha lo zip leggero
(`app`, `launcher`, `vendor`, `setup.ps1`, `start.cmd`, `README.md` + `noScribeLive.exe`),
che al primo avvio scarica da solo runtime Python portatile, dipendenze, runtime VC++ se
serve e il modello Whisper adatto alla macchina.

## Prima della 1.0.0 — la base (30/11–01/12)

- Trascrizione **realtime locale**: motore faster-whisper/CTranslate2, interfaccia Tkinter,
  runtime Python **portatile** in `runtime\` (nessuna installazione di sistema, niente PATH).
- Sorgenti audio: microfono e **Audio di sistema (loopback)** via WASAPI.
- Traduzione opzionale **DeepL** (REST v2) e **locale NLLB-200** su CPU o GPU con fallback
  automatico; modello di traduzione installabile/rimovibile dalla UI.
- Export con tempi **SRT / WebVTT / testo** (anche bilingue) con offset di sincronizzazione,
  e pannello **Video…** per sottotitolare un file con ffmpeg portatile (burn-in o traccia soft).
- Scelta modello **auto** con guardia RAM/VRAM (turbo su GPU), finestra **Diagnostica**,
  `build.ps1`/`clean.cmd` con bootstrap automatico e VC++ installato solo se manca.

## v1.0.0 — 2026-12-01

`noscribe-live-20261201-1856.zip` (651.001 byte)

- Prima release pubblica: zip **sorgenti self-bootstrap** — `start.cmd` scarica tutto alla
  prima esecuzione, quindi il pacchetto resta leggero e funziona su qualunque PC Windows.

## v1.0.1 — 2026-12-01

`noscribe-live-20261201-1904.zip` (656.135 byte)

- **noScribeLive.exe**: launcher C# (.NET Framework, compilato da `build.ps1`) incluso nello
  zip; al primo avvio esegue il setup e apre l'app **senza console**.
- README riscritto: requisiti, privacy, uso dell'exe, nota SmartScreen.

## v1.0.2 — 2026-12-02

`noscribe-live-20261202-0011.zip` (664.646 byte)

- **Testo sovrapposto**: finestra topmost con il testo che scorre, opacità 30–100%
  (menu destro o Ctrl+rotella), dimensione e posizione salvate in `config.json`.
- **Statistiche**: finestra `app/stats.py` (psutil + `nvidia-smi`) aggiornata ogni 1 s con
  CPU, RAM, GPU/VRAM, stato sessione, latenza e frasi scartate.
- **Chiudi in tray** (`app/tray.py`, pystray + Pillow): la X nasconde la finestra e la
  trascrizione continua.
- Fix layout: barra di stato non più tagliata al 125% di DPI.

## v1.0.3 — 2026-12-02

`noscribe-live-20261202-0021.zip` (667.392 byte)

- Download robusti con `app/download.py`: **wget** (resume + retry) → `curl.exe` → urllib,
  con avanzamento; stessa catena in `setup.ps1` per il runtime Python.

## v1.0.4 — 2026-12-02

`noscribe-live-20261202-0048.zip` (668.848 byte)

- **Issue #1 (avvio audio)**: inizializzazione COM prima di ogni chiamata a `soundcard`
  (l'errore `0x800401f0` sul thread worker), ordine backend WASAPI→MME con esclusione
  WDM-KS e ripiego sulla stessa periferica per nome quando PortAudio non apre il device.

## v1.0.5 — 2026-12-02

`noscribe-live-20261202-0107.zip` (670.313 byte)

- **Pulisci** (pulsante + Ctrl+L): svuota testo, cue e contatori senza interrompere la
  sessione; il file audio di sessione resta intatto.
- **Issue #2 (download NLLB)**: `sys.stdout/stderr` ricostruiti quando mancano (pythonw),
  barre di avanzamento HF disattivate, errore non più duplicato in UI.

## v1.0.6 — 2026-12-02

`noscribe-live-20261202-0201.zip` (671.743 byte)

- **Download del modello Whisper al primo uso**: se il modello scelto non è presente viene
  scaricato prima di avviare il motore, con avanzamento in MB nella barra di stato.

## v1.0.7 — 2026-12-02

`noscribe-live-20261202-1207.zip` (693.416 byte)

- **Setup iniziale in GUI**: finestra di consenso con elenco componenti, dimensioni e
  totale, due barre di avanzamento, Annulla e retry automatico (`noScribeLive.exe`).
- Pannello **Modelli…**: stato/dimensione, Scarica, Usa, Rimuovi.
- Nuove opzioni **Blocchi** (2–15 s), **Filtro voce** e **Soglia** VAD.
- **Meno latenza, più niente scartato**: segmenter a blocchi brevi, coda audio senza limite
  con indicatore `coda`/`ritardo` e avviso oltre 15 s, fallback GPU→CPU con modello consigliato.

## v1.0.8 — 2026-12-02

`noscribe-live-20261202-1501.zip` (698.271 byte)

- **Avviso di nuova versione e aggiornamento in-app** (`app/update.py`): controllo
  `releases/latest` in background, pulsante **Aggiorna a vX**, scaricamento e verifica
  dell'archivio, `apply_update.cmd` che attende la chiusura, copia con robocopy **escludendo
  i dati dell'utente** (`runtime`, `models`, `transcripts`, `logs`, `config.json`) e riavvio.

## v1.0.9 — 2026-12-02

`noscribe-live-20261202-1621.zip` (707.030 byte)

- **File…**: trascrizione di un file video/audio (`app/media.py` con decode PyAV a 16 kHz
  mono, stesso VAD del motore) con avanzamento, traduzione e uso pieno di export/Video.
- **Audio di sessione**: ogni sessione salva `sessione-*.ogg` (Opus mono) citato nell'header.
- **Blocchi guidati dalla pausa**: opzione **Pausa** (0,2–2,0 s) chiude il blocco, `Blocchi`
  diventa il tetto rigido.
- **Overlay senza bordo**: nessuna cornice né voce in taskbar/Alt-Tab, si sposta trascinando
  il testo e si ridimensiona dai bordi.

## v1.0.10 — 2026-12-02

`noscribe-live-20261202-2235.zip` (707.763 byte)

- **Issue #3 (aggiornamento in-app)**: gli argomenti (radice, cartella di staging, PID) non
  venivano passati allo script e il riavvio falliva; ora `apply_update.cmd` riceve i percorsi
  e esce con errore chiaro se mancano.

## v1.0.11 — 2026-12-02

`noscribe-live-20261202-2329.zip` (711.081 byte)

- **Issue #4 (stuttering e ripetizioni)**: il segmenter non duplica più il blocco all'inizio
  del parlato né rimette pre-roll già emesso; prompt di continuità tagliato a parola intera;
  `collapse_repeats` elimina i loop di ≥3 parole.
- **Trasparenza e salvataggi espliciti**: slider **Opacità testo** nella finestra principale;
  caselle **Salva log testo** e **Salva audio OGG 128 kbps**, ora **spente di default**.
- Riavvio dell'updater senza finestra console residua.

## v1.0.12 — 2026-12-03

`noscribe-live-20261203-0009.zip` (716.454 byte)

- **Diagnostica dei campioni per stadio** (`app/audio_diag.py`): contatori di cattura,
  segmenter, motore e OGG con identità dei totali; casella **Log audio** che scrive
  `logs/audio-<data>.txt` e riepilogo `diag audio:` ogni 15 s; `persi_driver` per le
  interruzioni WASAPI e gli stalli di cattura.

## v1.0.13 — 2026-12-03

`noscribe-live-20261203-0049.zip` (720.482 byte)

- **Rilevamento dei blocchi ripetuti**: `capture_repeats` in cattura e `feed_repeats`
  all'ingresso del motore, campo `ripetuti` nella diagnostica e avviso in UI dopo 5 blocchi
  identici (il sintomo del driver che si inceppa).

## v1.0.14 — 2026-12-03

`noscribe-live-20261203-0057.zip` (719.326 byte)

- **Priorità alla cattura**: il motore usa `core fisici − 1`, i thread di cattura passano a
  priorità HIGHEST e `OMP_WAIT_POLICY=PASSIVE` evita che OpenMP tenga i core occupati.

## v1.0.15 — 2026-12-03

`noscribe-live-20261203-0134.zip` (724.942 byte)

- **Fine delle parole perse dopo 30–60 s**: ring WASAPI da 1 s invece di 100 ms (i blocchi
  consegnati restano da 100 ms).
- Nuova sorgente **Audio di sistema (DirectShow)** (`app/dshow.py`): elenco dispositivi e
  cattura via ffmpeg con buffer da 64 MB, download di ffmpeg proposto all'avvio.

## v1.0.16 — 2026-12-03

`noscribe-live-20261203-0146.zip` (728.557 byte)

- L'avviso DirectShow passa da grigio ad **ambra con il motivo**; al cambio sorgente l'app
  propone il download e l'**installazione guidata di screen-capture-recorder** (URL pinnato,
  SHA-256 verificato, UAC, un solo riavvio). Nessun download senza conferma.

## v1.0.17 — 2026-12-03

`noscribe-live-20261203-0158.zip` (731.291 byte)

- Il setup del driver re-registra `audio_sniffer.dll` anche a **64 bit** (prima solo 32: il
  ffmpeg a 64 bit non vedeva `virtual-audio-capturer`).
- Il motivo dell'elenco vuoto resta visibile nell'hint e i prompt di installazione non si
  ripresentano a ogni **Ricarica**.

## v1.0.18 — 2026-12-03

`noscribe-live-20261203-0222.zip` (734.065 byte)

- L'esito dell'installazione è **verificabile**: lo script elevato esce `3` se le DLL non
  sono in Program Files (tipico blocco dell'antivirus) e `4` se `regsvr32` fallisce, e l'app
  mostra messaggi diversi.
- **Ricarica** propone la sola ri-registrazione dei filtri quando le DLL ci sono ma il
  dispositivo non è elencato; corretto il motivo mostrato (`error opening input file dummy`).

## v1.0.19 — 2026-12-03

`noscribe-live-20261203-1346.zip` (745.072 byte)

- **Loopback WASAPI nativo** in ctypes puro (`app/wasapi.py`): nessun anello in user-space,
  buffer kernel da 3 s, mix float32 a 16 kHz, gestione di `SILENT`/`DATA_DISCONTINUITY` e
  sintesi di zero quando il driver tace. `soundcard` resta come fallback.
- Catena sorgenti: **nativo → soundcard → microfono PortAudio → DirectShow**, con l'elenco
  dispositivi ffmpeg nel formato "piatto" dei ffmpeg 7.x e i nomi senza virgolette.
- Fix di thread trovati sotto carico: `SetThreadPriority` che falliva in silenzio, blocchi
  emessi solo a coda vuota (quindi fermi sotto stress) e clock del loopback stirato.
- Validato con audio reale su macchina con scheda audio (0 discontinuità, restart pulito).

## v1.0.20 — 2026-12-03

`noscribe-live-20261203-1539.zip` (750.415 byte)

- **Isola voce** (`app/voice_isolator.py`): separazione sorgenti **MDX-Net**
  (`UVR-MDX-NET-Voc_FT` su onnxruntime) con l'algoritmo `demix` di UVR ricalcato esattamente
  in numpy (finestre da 261120 campioni, sovrapposizione media, compensazione 1.021), in
  streaming e con flush della coda all'arresto. Al motore e all'OGG arriva **solo la voce**.
  Misurato su CPU (i7-5820K): RTF ≈ **0,62x**, musica −**60,6 dB**, correlazione voce **0,997**.
- Rimosso il vecchio **Filtro voce** (casella + slider **Soglia**): il VAD scarta la musica
  *da sola*, non quella sovrapposta alla voce. Resta il VAD interno di faster-whisper.
- Modello ~64 MB scaricato **solo se spunti la casella**, con verifica SHA-256 e percentuale
  in barra di stato; se manca, la sessione parte comunque senza isolamento con un avviso.
- Documentato il comportamento di Whisper: la voce del menu **Lingua** è la lingua di
  *decodifica*, quindi con lingua fissa il modello può tradurre da sé (scelta: invariato).

## v1.0.23 — 2026-12-05

Pubblicata su GitHub:
[release v1.0.23](https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.23) (lo zip
di questa release è quello che stai leggendo).

- **Profilo auto** (`app/preanalysis.py`, casella nuova **spenta di default**): nei primi
  12 s di una sessione live misura il flusso dell'audio **senza toccare il motore** (quota di
  voce, sequenze continue da ≥4 s, banda 60-150 Hz, pause vere) e sistema **Blocchi**, **Pausa**
  e lingua a sessione già avviata. Costa **0,03 s** di CPU e non tocca `config.json`: i valori
  scelti da te restano quelli della sessione successiva.
- **Perché**: misurato su un brano reale (184 s, modello `small`, stesso PC, stesso percorso
  *File…* come riferimento) il divario live/file è il **tetto dei blocchi**, non le frequenze.
  A **4 s** chiudevano sul tempo 42 blocchi su 48, 39 con la voce ancora in corso: 20 blocchi
  vuoti e **66,5%** di sovrapposizione col testo del file. A **6 s** con pausa **0,6** e lingua
  rilevata: **84,0%**, 33 blocchi, 13 vuoti e **53,6 s** di CPU invece di 79,2. Sul parlato il
  tetto non si usa (chiude la pausa), quindi il profilo **non lo cambia**.
- **Prova col motore** (~20-30 s di CPU una sola volta, attorno ai 24 s): confronta i tetti
  4/6/8 **conferma** il tetto del profilo e lo muove solo se un candidato lo batte per un blocco
  vuoto in meno o per 1,5× le parole. Serve perché la scelta secca sbagliava: sui 24 s iniziali
  l'8 s sembrava migliore (23 parole contro 20) ma sulla sessione intera valeva 70,6% contro
  l'84,0% del 6 s. Con **Lingua = Auto** fissa anche la lingua rilevata (+4,8 punti su Essence).
- **Avviso su brano + Isolatore voce**: se il profilo riconosce musica e **Isola voce** è
  accesa, lo dice — su un brano l'isolamento peggiora la trascrizione (56,6% contro 61,7%).
- **Corretti i consigli obsoleti del README**: «porta Blocchi a 10-15 s sulla musica» era
  peggio del 4 s (a 12 s: 47,6%); ora il riferimento misurato è **6 s**.

## v1.0.22 — 2026-12-04

Pubblicata su GitHub: [release v1.0.22](https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.22) (lo zip di questa release è quello che stai leggendo).

- **Banda più fedele al motore** (`app/resample.py`): quando la periferica non accetta i
  16 kHz e la cattura ripiega sul formato nativo 44,1/48 kHz, ora il passa-basso lavora
  **prima** del ricampionamento. Prima si interpolava e poi si filtrava con una media mobile
  da 3 tap, il cui primo null cade a 5,33 kHz: 5 kHz a −22 dB, 5,33 kHz a −49,8 dB,
  6 kHz a −17 dB, e un tono a 14 kHz si ripiegava a 2 kHz a −1,9 dB. Dopo: entro 1 dB
  fino a 6 kHz (−3,2 dB a 7 kHz) e oltre 35 dB di rigetto sopra 8 kHz, a 0,22 ms per
  blocco da 100 ms. Dove la periferica accetta già i 16 kHz il comportamento non cambia.
- **Casella e finestra Statistiche tolte**, insieme a `app/stats.py`: duplicavano CPU/RAM/GPU
  già presenti nel pannello Prestazioni. I quattro contatori che il pannello non avevano
  — **Sessione**, **Ultima frase**, **Media latenza**, **Frasi · scartati** — sono ora il
  gruppo **Sessione** del pannello Prestazioni. La chiave `stats_enabled` non viene più
  scritta in `config.json`.

## v1.0.21 — 2026-12-03

Pubblicata su GitHub: [release v1.0.21](https://github.com/andreottigiulio/noscribe-live/releases/tag/v1.0.21) (lo zip di questa release è quello che stai leggendo).

- **Avviso di lingua parlata**: se scegli un `Lingua` fissa e il parlato è un'altra lingua,
  l'app lo dice una volta per sessione (`Engine.detect_language`, confidenza ≥ 0,6, sui primi
  6 s). Il comportamento di `Lingua` non cambia.
- **Livella voce** (`app/volume_level.py`): compressore/limiter a frame da 20 ms in cascata
  dopo Isola voce (target −20 dBFS, tetto 0,95, gain 0,25–12x), spento di default. Serve
  perché sotto ≈ −73 dBFS la trascrizione esce vuota.
- **Pannello Prestazioni** opzionale (default spento): indicatori a segmenti LED per CPU,
  CPU app, RAM app, RAM, GPU e VRAM più il carico dei 7 moduli della filiera (cattura,
  segmenter, isola, livella, motore, traduttore, ogg) in `s/s` e `x rt` (`app/perf.py`,
  `app/meters.py`, `app/gpu.py`). GPU senza nuove dipendenze: NVML → contatori Windows
  per-PID → `nvidia-smi`, e `n/d` quando non c'è nulla da leggere (nessuno zero inventato).
- **Forma d'onda** nel pannello (`app/waveview.py`): tre corsie — Ingresso, Isola voce,
  Al motore — su asse a tempo reale (destra = adesso), con rms/picco e tacche di clipping.
- L'avviso **«stesso buffer a loop»** distingue ora il silenzio reale da un driver
  inceppato: con l'uscita di Windows muta non parla più di guasto (`SILENT_RMS`,
  contatori `silenziosi` nella diagnostica).
- **Pulizia della distribuzione**: lo zip contiene solo ciò che serve sul PC di destinazione
  (`app`, `launcher`, `vendor`, `setup.ps1`, `start.cmd`, `README.md`, `noScribeLive.exe`);
  `setup.cmd`, `diagnostica.cmd`, `start-debug.cmd` e `handoff.md` restano nel repository
  per lo sviluppo. I messaggi che citavano `setup.cmd` ora rimandano a `setup.ps1` o ai
  pulsanti della UI.

## v1.0.24 — 2026-12-06

- **Traduzione DeepL sistemata**: DeepL ha dismesso l'autenticazione con `auth_key` nel corpo
  della richiesta (risponde `403 — Missing Authorization header`), quindi **ogni** frase usciva
  con «chiave API DeepL non valida» anche con la chiave corretta. La chiave passa nell'header
  `Authorization: DeepL-Auth-Key <chiave>`; endpoint invariato (`api-free.deepl.com` per le
  chiavi `…:fx`, `api.deepl.com` per le altre).
- **Motivo negli avvisi**: negli errori di traduzione compare ora anche il testo restituito da
  DeepL (troncato), così chiavi errate, quota esaurita (HTTP 456) e problemi di rete si
  distinguono a colpo d'occhio.

## v1.0.25 — 2026-12-06

- **Live senza prompt di contenuto**: le ultime 120 battute del blocco precedente, passate
  come `initial_prompt`, facevano ripetere la stessa frase ai blocchi successivi su
  materiale cantato — due blocchi da 12 s con audio pieno (rms 0,13-0,15) uscivano identici.
  Rimosso in `app/main.py` e nell'API di `app/engine.py`. Su *Nekron* (213 s, riferimento =
  percorso file): 6 s **28,2% → 40,3%**, 12 s **40,9% → 54,4%**. Su parlato (jfk 11 s) non
  regredisce: 4 s **77,3% → 86,4%**, 6 s invariato.
- **Profilo auto acceso di default**: sui blocchi è la leva che chiude il divario col file,
  e sul parlato non tocca il tetto scelto dall'utente.
- **Prova dei tetti fino a 12 s**: `CAPS` 4-6-8-12 e finestra della prova 24 → 36 s, perché la
  finestra deve contenere almeno 3 blocchi del tetto più largo (con 24 s il 12 s veniva scartato
  e restava il 6).
- **Isolatore voce saltato sulla sessione giudicata musica** (con la casella attiva): 56,6% e
  25/48 blocchi vuoti contro 61,7% senza separazione. L'avviso resta, ma ora il blocco va al
  motore com'è; la casella non cambia e vale dalla sessione successiva.
- **Rifinisci alla fine (pulsante nuovo)**: a sessione fermata l'audio catturato viene
  riascoltato tutto insieme con lo stesso codice del pulsante **File…**, così il testo finale
  non può più essere «peggio del file». Parte da solo quando il Profilo auto giudica
  *musica*/*continuo* (≥ 45 s di audio), e **chiede il permesso prima di sostituire**: con
  **No** resta il testo dal vivo, con **Sì** il testo dal vivo viene salvato in
  `sessione-<orario>-dal-vivo.txt`.
- **Costo misurato**: 213 s di *Nekron* → 29,3 s di muro / 93,2 s di CPU (`small` · int8 ·
  CPU ×5, PC di sviluppo). Finché dura, **Avvia** e **File…** sono bloccati e la barra mostra
  la percentuale; il pulsante diventa **Annulla** e annullare non cambia nulla.
- **Buffer della sessione**: l'audio grezzo (int16, 16 kHz) viene tenuto in memoria per gli
  ultimi **20 minuti** (~38 MB). Se la sessione è più lunga la rifinitura copre la coda e
  mantiene il testo scritto prima, come dice la riga finale.
- **Niente guai nascosti**: ogni problema interno ora si vede in finestra — riga `⚠` ambra o
  `✕` rossa, barra di stato colorata con l'avviso ancora aperto, e **Resoconto di questa
  sessione** a fermo con il conteggio delle ripetizioni. Coperti: filo di trascrizione morto
  (prima la finestra restava «In ascolto» col testo fermo), sorgente muta da 8 s, motore zitto
  da 60 s, blocchi non lavorati, perdite segnalate dal driver, file di sessione o audio OGG non
  scrivibili (disco pieno / permessi / cartella sparita, col motivo in parole), `config.json` non
  salvato, isolatore o livella falliti, traduzione ferma, prova del Profilo auto saltata,
  recupero finale perso, errore di un pulsante (con `pythonw` finiva su un stderr invisibile) e
  l'eccezione che chiude l'app (ora apre una finestra con i dettagli in `logs\crash.log`). Il
  battito dell'interfaccia non può più fermarsi in silenzio, e una sessione che non produce
  righe viene dichiarata lo stesso.
- **La rifinitura non tocca il testo se non ha copiato**: se `-dal-vivo.txt` non si scrive, lo
  scambio viene rifiutato e in finestra resta quello dal vivo.
- **Righe timbrate per sessione**: i blocchi in coda di una sessione fermata mentre ne partiva
  un'altra non finiscono più nel testo (e nel file) della nuova sessione.

## v1.0.26 — 2026-12-06

- **Palloncini d'aiuto**: il puntatore fermo mezzo secondo su un controllo (casella, menu, pulsante,
  slider, riga di stato) ne spiega uso, convenienza e costo. 39 controlli coperti, testi in italiano
  ripresi dal manuale, funzionamento anche sui controlli spenti durante una sessione e testo che segue
  lo stato (**Avvia** e **Ferma** dicono cose diverse). Nessuna dipendenza nuova: finestra senza bordi
  accanto al puntatore, che si chiude da sola quando il mouse si muove o si clicca.
- **Durate leggibili negli avvisi**: gli avvisi di stallo espongono la durata in forma umana
  («da 8 s», «da 3,5 min», «da 1 h 5 min») invece di secondi greggi, e senza una sessione in corso
  lo stallo non viene proprio dichiarato: prima, con il filo mai partito, comparivano righe tipo
  «Nessun campione dalla sorgente da 1796577674 s».

## v1.0.27 — 2026-12-07

- **Il volume di riproduzione non decide più se l'audio arriva al motore**. Il rilevatore di pause
  apriva la soglia a `pavimento × 3`: con l'audio tenuto basso (rms sotto ~0,05) la soglia finiva
  sopra ogni blocco, restava chiusa e scartava minuti di cattura come "attesa prima della voce" — si
  vedeva nel log come `pre 69,4 s` a fronte di `95,6 s catturati`. Ora la soglia è relativa
  all'escursione del materiale (pavimento al 10° percentile + 35% della distanza dal 90°) e, se resta
  chiusa per 20 s su un segnale presente, i secondi passano comunque al motore invece di essere
  buttati. Misurato sullo stesso segnale simulato: **25% → 98-100% al motore** a volumi 0,2×,
  1×, 3×; il silenzio vero continua a produrre zero blocchi.
- **Un registro per sessione**: `logs\sessione-<timbro>.log`, con lo stesso timbro dei file in
  `transcripts\`. Dentro: PC e scelte al momento dell'Avvia, ogni messaggio di motore/sorgente/
  profilo/chunk, gli avvisi e in fondo i conteggi (durata, righe, secondi al segmenter, secondi
  scartati, secondi al motore, tempi per stadio). Percorsi ridotti al nome file e chiavi API
  mascherate: il file si può mandare così com'è. Si tengono gli ultimi 20.
- **Tempi per stadio sempre misurati** (cattura, isolatore, livella, motore, traduzione, OGG) anche
  senza aprire la finestra **Prestazioni**: finiscono nel registro. Riaprire il pannello a sessione in
  corso non azzera più i contatori.
