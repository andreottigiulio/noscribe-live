# noScribe Live

Trascrizione **in tempo reale e su file** (audio/video), completamente locale, con
interfaccia minimale.
Il motore è lo stesso di [noScribe](https://github.com/kaixxx/noScribe): Whisper via
**faster-whisper / CTranslate2**, con modelli Whisper ufficiali.

## Requisiti

- Windows 10/11 64-bit, nessun privilegio di amministratore.
- CPU x64 anche vecchia (funziona senza AVX); GPU NVIDIA sfruttata automaticamente se
  disponibile (CUDA installata da `setup.ps1` via pip, senza toccare il sistema).
- Internet **solo al primo avvio** per scaricare runtime, dipendenze e modello.
  L'ordine di grandezza va da **~1 GB** (solo CPU, modello `small`) a **~3 GB**
  (GPU NVIDIA con CUDA ~1,2 GB e `large-v3-turbo` ~1,6 GB). Prima di scaricare,
  il launcher mostra l'elenco dei componenti con le dimensioni e il totale, e chiede
  conferma. Lo spazio occupato resta nella cartella dell'app (`runtime\`, `models\`),
  eliminabile cancellando la cartella.

## Privacy

L'audio non lascia mai il PC. Con traduzione **Locale (NLLB)** o disattivata l'app è
completamente offline; con **DeepL** viene inviato solo il testo trascritto, mai l'audio.
Le chiavi API restano in `config.json` (o nella variabile `DEEPL_API_KEY`).

## Avvio

- **noScribeLive.exe** — doppio clic per avviare l'app (incluso nel pacchetto di build/release).
  È un launcher leggero: al **primo avvio** mostra una finestra con l'elenco dei componenti
  da scaricare (Python portatile, dipendenze, runtime VC++ se il PC non lo ha già, CUDA se
  c'è una GPU, modello Whisper adatto all'hardware) con **dimensioni e totale**, e chiede
  «Procedi?». Durante il download mostra due **barre di avanzamento** (generale e del singolo
  passo) e i dettagli in MB; si può annullare e riprendere al prossimo avvio. Se il setup
  fallisce mostra il motivo e riprova automaticamente all'avvio successivo.
- **start.cmd** — avvia `noScribeLive.exe` se presente; altrimenti funziona come fallback
  batch (setup in console visibile, poi l'app). Utile per diagnostica.
- **setup.ps1** — è lo script che `noScribeLive.exe` esegue al primo avvio; puoi lanciarlo
  a mano (tasto destro → *Esegui con PowerShell*) se sul PC mancano dipendenze o vuoi
  opzioni diverse. Opzioni: `-Model tiny|base|small|medium|large-v3|large-v3-turbo|auto`
  (default `auto`), `-NoGpu` per escludere la GPU, `-TranslateLocal` per il modello di
  traduzione locale (~640 MB, si può anche installare dalla UI), `-Ffmpeg` per ffmpeg
  portatile (~170 MB, si può anche scaricare dalla UI col pulsante **Video…**), `-Cuda`
  per le librerie CUDA. Con `-Plan` elenca soltanto i download previsti (usato dal
  launcher), senza scaricare nulla.
- l'audio entra a **16 kHz mono**, la frequenza che Whisper legge davvero (le sue 80 bande mel
  finiscono a 7.680 Hz): quando la periferica non accetta i 16 kHz e la cattura ripiega sul
  formato nativo 44,1/48 kHz, la riduzione passa da un filtro passa-basso che lascia piatta la
  banda 0–6 kHz (±1 dB) e respinge oltre 8 kHz di più di 35 dB, così niente si ripiega dentro la
  voce;
- Diagnostica senza file di script: il pannello **Prestazioni** (CPU/RAM/GPU, carico di ogni
  modulo, forma d'onda e contatori di sessione) e `logs/app.log`, che raccoglie quello che è
  successo.

## Installazione rapida (release)

Dalla pagina **Releases** di GitHub (`https://github.com/andreottigiulio/noscribe-live/releases`)
scarica `noscribe-live-<data>.zip`, estrailo dove vuoi
(non serve admin) e avvia **noScribeLive.exe** (oppure `start.cmd`): al primo avvio compare
una finestra con l'elenco dei componenti da scaricare (Python portatile, dipendenze, runtime
VC++ solo se il PC non lo ha già, CUDA se c'è una GPU NVIDIA, modello Whisper adatto alla
macchina) con dimensioni e totale; premi **Procedi** per scaricarli, con barre di avanzamento.
Serve una connessione a Internet solo per questa prima fase. L'exe non è un bundle autonomo:
è il launcher che prepara e avvia l'app.

In alternativa, con git installato:

```
git clone https://github.com/andreottigiulio/noscribe-live.git
cd noscribe-live
build.cmd
```

`build.cmd` su un clone pulito scarica da solo runtime, dipendenze e modello
(`-Model tiny` per un test veloce con poco spazio) e crea il pacchetto in `dist\`.

## Novità v1.0.27

- **L'audio non si perde più per colpa del volume**: il rilevatore di pause decideva quando inizia la
  voce con una soglia legata al **livello assoluto** dell'ingresso (`pavimento × 3`), quindi con la
  riproduzione bassa — rms sotto ~0,05, cioè volume di Windows tenuto basso come con molte
  playlist/brani —
  la porta non si apriva più e **minuti di audio venivano buttati via come "attesa"**, con il motore
  che vedeva dieci secondi su tre minuti. Ora la soglia è **relativa al materiale** (pavimento +
  frazione dell'escursione, come già fa il Profilo auto) e in più, se resta chiusa per 20 secondi su
  un segnale che comunque c'è, i secondi **vanno al motore** invece di essere cancellati: il suo
  rilevatore di voce sbaglia meno di una soglia sul volume. Misurato: stesso brano simulato a
  volume 0,2× / 1× / 3× → **98-100% dell'audio arriva al motore** prima era il 25%; il silenzio vero
  (nessun audio in riproduzione) continua a non produrre nemmeno un blocco.
- **Un file di log per sessione**: ogni Avvia scrive `logs\sessione-<timbro>.log` con il timbro degli
  stessi file di `transcripts\`, l'intestazione del PC e delle scelte, ogni blocco lavorato, gli avvisi
  e il riepilogo finale con i conteggi (vedi **Il registro di ogni sessione**). È il file da allegare
  quando riporti un problema. Percorsi e chiavi API non ci finiscono.
- **Tempi per stadio sempre raccolti**: cattura, isolatore, livella, motore, traduzione e OGG vengono
  misurati a ogni sessione anche se la finestra **Prestazioni** è chiusa (costo ~1 microsecondo per
  chiamata); i numeri compaiono nel registro di sessione. Aprire il pannello a metà sessione non
  azzera più quello che ha già misurato.

## Novità v1.0.26

- **Palloncini d'aiuto su tutti i controlli**: il mouse fermo mezzo secondo sopra una casella, un menu,
  un pulsante o lo slider spiega cosa fa, quando conviene e quanto costa (vedi **Aiuto sui controlli
  (palloncini)**). Funzionano anche sui controlli spenti durante una sessione, che è il punto in cui
  serve di più, e il testo segue lo stato: **Avvia** e **Ferma** dicono cose diverse.
- **Tutti i numeri di durata si leggono**: gli avvisi di stallo scrivevano «da 42 s», ma con un valore
  non ancora partito usciva fuori «da 1796577674 s». Ora le durate vanno a minuti/ore («da 3,5 min»,
  «da 1 h 5 min») e un controllo senza sessione in corso non può per niente dichiarare stalli.

## Novità v1.0.25

- **Il live non riceve più le parole precedenti come prompt**: l'ultimo pezzo di testo del
  blocco scorso veniva reiniettato come `initial_prompt`, e su un brano cantato il motore
  ripeteva la stessa frase per blocchi successivi (blocchi 12-24 s e 24-36 s → entrambi
  «I'm gonna be a great guy.» su audio pieno). È il pattern che Whisper documenta come
  anti-pattern. Misurato su *Nekron (feat. Bigg Jus)*, brano intero, percorso file come
  riferimento: **tetto 6 s 28,2% → 40,3%** e **tetto 12 s 40,9% → 54,4%** di sovrapposizione
  col file. Sul parlato non costa nulla, semmai migliora (jfk, 4 s: **77,3% → 86,4%**).
- **Menu Blocchi fino a 20 s** e **il Profilo auto non abbassa mai il tetto che hai scelto**:
  se metti 20 s l'auto lascia 20 s (e salta la prova, che tanto non avrebbe i blocchi per
  confrontarlo). Su *Nekron* 20 s vale **71,8%** di sovrapposizione col file contro il 54,4% di
  12 s e il 30,6% di 4 s — è il prezzo in latenza (fino a 20 s di ritardo) che l'auto non decide
  per te.
- **Profilo auto acceso di default** (casella *Blocchi / Pausa*): prima era spento e sul
  cantato restava il tetto dell'utente, cioè il taglio che fa più danno. La prova col motore
  ora considera anche **12 s** (finestra di ascolto 24 → 36 s), perché sul cantato denso è il
  tetto che recupera il divario col percorso file; il 4 s resta in lista per non sbagliare
  quando un talk show viene scambiato per musica.
- **Su musica l'Isolatore voce viene saltato** per la sessione giudicata, non solo sconsigliato:
  misurato 56,6% con separazione contro 61,7% senza, e 25/48 blocchi vuoti contro 0. La casella
  resta dove l'hai messa e vale dalla sessione successiva.
- **Rifinisci alla fine (pulsante nuovo)**: quando fermi una sessione che il Profilo auto ha
  giudicato *musica* o *continuo*, l'audio di quegli istanti viene riascoltato **tutto insieme**
  con lo stesso codice del pulsante **File…**. È il modo con cui il live smette di finire «peggio
  del file»: il divario non viene inseguito blocchetto per blocchetto, viene chiuso alla fine,
  quando la CPU è libera. **Niente si sostituisce di nascosto**: l'avviso compare in finestra prima
  ancora che la CPU parta, e alla fine compare una finestra che chiede *sostituisco?* — con **No**
  il testo resta quello scritto dal vivo, con **Sì** il testo dal vivo viene prima salvato in
  `transcripts\sessione-<orario>-dal-vivo.txt`. Costa tempo **dopo** (10 minuti di brano ≈ metà del
  loro tempo in CPU sul tuo PC), non ruba nulla alla diretta, e si può annullare. Vedi
  **Rifinire una sessione**.
- **Niente più guai nascosti**: qualunque cosa si rompa — il filo di trascrizione che muore, la
  sorgente che smette di consegnare audio, il motore che resta zitto 60 s, il disco pieno che
  non fa scrivere il file di sessione, la traduzione che non risponde, l'isolatore che non parte,
  le impostazioni che non si salvano — ora **si vede in finestra**: riga `⚠`/`✕`, barra di stato
  colorata finché il guaio è aperto e un **Resoconto di questa sessione** quando fermi, con il
  numero di volte per ciascun problema. Prima tutto questo finiva solo in `logs\app.log`, e il
  sintomo era una finestra che diceva «In ascolto» con il testo fermo. Vedi
  **Se qualcosa non va: gli avvisi in finestra**.
- **La rifinitura non sostituisce se non ha copiato**: se il testo dal vivo non si riesce a
  salvare in `-dal-vivo.txt`, lo scambio **non avviene** e in finestra resta quello scritto durante
  la sessione (prima, nel raro caso, andava perso).
- **Una sessione non contamina la successiva**: le righe in coda da una sessione fermata mentre
  ne partiva un'altra vengono scartate (e contate) invece di finire nel testo e nel file sbagliati.
- **Costo**: la prova costa una trascrizione per tetto su 36 s di audio, ~20-30 s di CPU una
  volta sola all'inizio di una sessione *continuo*/*musica*. Se il PC è lento, in quei secondi
  la coda si allunga e compare l'avviso di ritardo come per gli altri carichi.

## Novità v1.0.24

- **Traduzione DeepL di nuovo funzionante**: DeepL non accetta più la chiave nel corpo della
  richiesta e risponde `403` con «Missing Authorization header». La chiave viene ora inviata
  nell'header `Authorization: DeepL-Auth-Key <chiave>`, come richiesto dalla documentazione
  attuale. Sintomo precedente: ogni frase usciva con «Traduzione non riuscita: chiave API DeepL
  non valida», **anche con la chiave giusta**. Verificato con una chiave reale (piano gratuito,
  suffisso `:fx`, endpoint `api-free.deepl.com`): EN→IT «E così, miei concittadini americani, non
  chiedetevi cosa il vostro Paese possa fare per voi.» e IT→EN «Excuse me, where's the station?».
- **Il motivo vero negli avvisi**: quando DeepL rifiuta una richiesta, nell'avviso compare anche
  il testo che il server manda (troncato a 140 caratteri), così «chiave non valida», «quota
  esaurita» (HTTP 456) e un errore di rete si distinguono senza aprire i log.
- La chiave non viaggia più nell'URL né nel corpo della richiesta, quindi non può finire nei log
  di diagnostica HTTP.

## Novità v1.0.23

- **Profilo auto** (casella nuova nella riga *Blocchi / Pausa*, **spenta di default**): nei
  primi 12 s di una sessione live misura il flusso dell'audio **senza usare il motore**
  (quota di voce, lunghezza delle sequenze, bassi, pause vere) e sistema **Blocchi**, **Pausa**
  e lingua di conseguenza, a sessione già avviata. Le tue scelte restano: il `config.json` non
  viene toccato e la riga di stato dice cosa è stato applicato.
- **Perché serve**: la misura del 2026-12-04 su un brano reale (`Errol Holden & Roc Marciano -
  Essence.mp4`, 184 s, modello `small`, stesso PC, stesso modello del percorso *File…*) mostra
  che il divario live/file è il **tetto dei blocchi**, non le frequenze. Con **Blocchi = 4**
  chiudevano sul tempo **42 blocchi su 48**, 39 con la voce ancora in corso — la frase veniva
  tagliata a metà e il motore la restituiva vuota (20 blocchi vuoti su 48, **66,5%** di
  sovrapposizione col testo del file). Con **6 s** e **Pausa 0,6** si sale all'**84,0%** e la
  CPU della sessione scende da **79,2 s a 53,6 s**, perché i blocchi da trascrivere sono 33
  invece di 48. Sul parlato con pause il tetto non si usa (chiude la pausa), quindi il profilo
  **non tocca Blocchi** e alza solo la pausa quando le pause reali sono brevi.
- **Prova col motore**: quando il profilo dice *flusso continuo* o *musica*, attorno ai 24 s
  parte una verifica sui tetti 4/6/8 e, se la lingua è *Auto*, viene fissata quella rilevata
  (+4,8 punti di sovrapposizione sul brano, lingua `en` rilevata al 78%). La prova **conferma**
  il tetto del profilo e lo muove solo se un candidato lo batte per un blocco vuoto in meno o
  per 1,5× le parole: sui 24 s iniziali il 8 s sembrava migliore (23 parole contro 20) ma sulla
  sessione intera perdeva 9 punti, quindi la scelta secca su una finestra corta era rumore.
  Costa ~20-30 s di CPU una volta sola, nei primi 24 s.
- **Avviso su musica + Isolatore voce**: se il profilo riconosce un brano e **Isola voce** è
  accesa, lo dice — su un brano l'isolamento peggiora la trascrizione (56,6% contro 61,7%, con
  25 blocchi vuoti su 48 nella prova del 2026-12-04).
- Il pacchetto di release non cambia contenuto: `app`, `launcher`, `vendor`, `setup.ps1`,
  `start.cmd`, `README.md`, `timeline.md` + `noScribeLive.exe`.

## Novità v1.0.22

- **Banda più fedele al motore**: quando la periferica non accetta i 16 kHz e la cattura ripiega
  sul formato nativo 44,1/48 kHz, la riduzione a 16 kHz passa ora da un filtro passa-basso
  applicato **prima** del ricampionamento. Prima si interpolava e poi si filtrava con una media
  mobile da 3 tap, il cui primo null cade a **5,33 kHz**: un buco proprio dove stanno le
  consonanti (5 kHz a −22 dB, 5,33 kHz a −49,8 dB, 6 kHz a −17 dB) con le frequenze sopra
  8 kHz che si ripiegavano dentro (un tono a 14 kHz usciva a 2 kHz a −1,9 dB). Dopo: **entro
  1 dB fino a 6 kHz** (−3,2 dB a 7 kHz) e **oltre 35 dB di rigetto** sopra 8 kHz, a 0,22 ms per
  blocco da 100 ms (0,22% di un core). Sui PC dove la periferica accetta già i 16 kHz il suono
  non cambia: quel filtro non veniva usato.
- **Casella e finestra Statistiche tolte**: duplicavano CPU/RAM/GPU già mostrati (in forma
  grafica) dal pannello **Prestazioni**. I quattro contatori che il pannello non aveva —
  **Sessione**, **Ultima frase**, **Media latenza**, **Frasi · scartati** — sono ora il gruppo
  **Sessione** del pannello Prestazioni. Stesso pannello, una finestra in meno.
- Il pacchetto di release non cambia contenuto: `app`, `launcher`, `vendor`, `setup.ps1`,
  `start.cmd`, `README.md`, `timeline.md` + `noScribeLive.exe`.

Le novità di ogni versione, dalla 1.0.0 a oggi, sono in **[timeline.md](timeline.md)**.


## Uso

1. **Sorgente**, tre modalità:
   - *Periferica di input*: il dispositivo d'ingresso (es. *CABLE Output (VB-Audio Virtual Cable)*,
     la stessa che usa ShareX). Se presente viene selezionato da solo.
   - *Audio di sistema (loopback)*: trascrive direttamente ciò che il PC riproduce tramite
     **WASAPI loopback** (solo Windows) — non serve installare la virtual cable.
     Viene usata l'uscita selezionata (di default quella predefinita di Windows).
   - *Audio di sistema (DirectShow)*: alternativa al loopback WASAPI; cattura con **ffmpeg**
     dal dispositivo DirectShow *virtual-audio-capturer* del driver
     **screen-capture-recorder** (lo stesso usato da ShareX), oppure da *Stereo Mix* se presente.
     Serve ffmpeg: se manca, l'app propone di scaricarlo (come per l'esportazione sottotitoli).
     Se non compare alcun dispositivo, l'app propone di scaricare e installare
     screen-capture-recorder (installer verificato con SHA-256, richiede la conferma UAC); al
     termine registra anche il filtro **64-bit** con il regsvr32 corretto (il setup del
     pacchetto registra solo quello 32-bit) e si riavvia da sola.
     L'installazione è proposta una volta sola: se il dispositivo resta assente, il
     messaggio mostra il motivo riportato da ffmpeg e i controlli da fare. Se le DLL sono
     installate ma il filtro non viene elencato, **Ricarica** propone di riprovare la
     registrazione (un solo UAC) e riporta l'esito di regsvr32.
     È utile quando il loopback WASAPI perde parole per stalli del thread di cattura: qui la
     cattura avviene nel processo ffmpeg e i blocchi arrivano da una coda più grande.
2. **Motore**: `CPU` o `GPU`. Se una GPU CUDA è utilizzabile viene scelta automaticamente;
   altrimenti resta CPU (`int8` su CPU, `float16` su GPU). La scelta vale anche per il
   motore di traduzione locale: su GPU usa `int8_float16`/`float16`, e se la GPU non è
   utilizzabile ripiega da sola sulla CPU (in quel caso condivide la VRAM con Whisper).
3. **Modello**: `tiny`, `base`, `small`, `medium`, `large-v3`, `large-v3-turbo`.
   Al primo avvio viene scelto in base all'hardware: `large-v3-turbo` su GPU con ≥4 GB di
   VRAM, `medium` su CPU con ≥8 core fisici e ≥7.5 GB di RAM, `small` altrimenti.
   Poi resta memorizzata la scelta. Se scegli un modello non ancora presente nel PC,
   viene scaricato al primo uso (una tantum) con l'avanzamento in MB nella barra di stato.
   Il pulsante **Modelli…** apre un pannello con tutti i modelli, lo stato (installato/non
   installato), la dimensione occupata, il download con avanzamento, la rimozione e **Usa**.
   Se avvii con un modello mancante, l'app chiede conferma indicando la dimensione prima di
   scaricarlo: non parte mai senza modello né va in errore per un download mancante.
4. **Lingua**: `Auto` (default) oppure una lingua fissa. **Attenzione**: per Whisper la
   lingua scelta è la lingua di **uscita** del modello, non solo quella parlata. Se imposti
   `Italiano` e qualcuno parla inglese, il modello **traduce da sé** e il testo arriva già in
   italiano, anche con **Traduzione = Nessuna**. È il comportamento del modello, non un
   passaggio dell'app: non esiste un'opzione "trascrizione verbatim" con lingua fissa.
   Per il testo nella lingua originale usa `Auto`; se vuoi la lingua fissa per migliorare il
   riconoscimento, impostala sulla lingua che verrà davvero parlata.
   Con una lingua fissa, dopo i primi ~6 s di audio l'app fa una verifica a parte e, se il
   parlato è in un'altra lingua, scrive una riga di avviso tipo
   *«Attenzione: hai scelto italiano ma il parlato rilevato sembra francese, quindi il modello
   sta traducendo. Usa Lingua = Auto per il testo originale.»* L'avviso compare **una sola
   volta per sessione** e costa un'analisi di ~2 s che allunga di altrettanto la coda.
5. **Traduzione** (opzionale, vedi sotto): *Nessuna*, *Locale (NLLB)* o *DeepL*, con lingua
   di destinazione. La traduzione appare sotto ogni frase.
6. **Avvia**. La trascrizione appare a **blocchi variabili**: il motore chiude il blocco
   quando rileva una pausa nel parlato (**Pausa**, 0,2–2,0 s, default 0,4) e altrimenti al
   raggiungimento del limite massimo (**Blocchi**, 2–20 s, default 4). Una pausa più lunga
   raggruppa frasi più complete ma ritarda l'uscita; valori bassi sono più reattivi. Se cambi
   spesso tipo di audio (parlato, canzoni, lecture) lascia decidere a **Profilo auto** (vedi sotto).
   Il VAD interno di Whisper scarta silenzio e tratti di sola musica; per rimuovere la musica
   **sovrapposta** alla voce usa **Isola voce** (vedi sotto), e se l'audio arriva molto basso
   attiva **Livella voce** (vedi sotto).
   La barra di stato mostra la coda e, se il PC non tiene il passo, il ritardo stimato
   (`ritardo ~12 s`) con un avviso: in quel caso usa `small` su CPU oppure la GPU.
   `Copia` e `Salva` esportano il testo.
   `Pulisci` (o `Ctrl+L`) svuota la finestra, chiedendo conferma; la sessione in corso continua.
   `Esporta…` salva la **sessione corrente con i tempi** in `SRT`, `WebVTT` o testo con
   timestamp (vedi sotto). I salvataggi automatici in `transcripts/` sono **opzionali**,
   con due caselle nella riga *Opacità testo*: **Salva log testo**
   (`sessione-<data>.txt`) e **Salva audio OGG 128 kbps** (`sessione-<data>.ogg`, Opus
   mono con l'audio catturato dalla sorgente). Sono entrambe **spente di default**: spunta ciò che vuoi salvare, la scelta
   resta in `config.json` e vale dalla sessione successiva. L'intestazione del `.txt`
   riporta il nome del file audio.
   La casella **Log audio** (anch'essa opzionale, spenta di default) scrive in
   `logs/audio-<data>.txt` una riga al secondo con i **campioni catturati** dalla sorgente,
   gli stalli della cattura (`buchi`), le perdite segnalate dal driver WASAPI
   (`persi_driver`), i blocchi **identici consecutivi** consegnati dal dispositivo
   (`ripetuti`), i blocchi ripetuti **ma silenziosi** (`silenziosi` — è l'uscita di Windows
   quando non c'è nulla in riproduzione, non un guasto), i campioni scartati dal segmentatore (pre-roll,
   coda di silenzio, blocchi troppo corti), quelli arrivati al motore (`motore`) e gli
   **audio file**, cioè i secondi scritti nel `.ogg` della sessione: sono due conteggi
   diversi — `motore` è l'audio passato alla trascrizione, `audio file` quello salvato su
   disco (è `0` con **Salva audio** spento). Se `ripetuti` cresce, il dispositivo sta
   consegnando a loop lo stesso buffer **con audio dentro** e anche il testo si ripeterà; se
   crescono invece i `silenziosi` l'ingresso è muto e basta. Lo
   stesso riepilogo compare ogni 15 s in
   `logs/app.log` (righe `diag audio:`), così si vede subito se l'audio si perde nella
   cattura o nella trascrizione.
7. **Prestazioni** (opzionale, spenta di default): barra in alto che apre un pannello con
   CPU/RAM/GPU/VRAM e il carico di ogni singolo modulo della filiera (isolamento, livellamento,
   motore, traduttore…). Vedi **Pannello prestazioni**.

### Profilo auto

La casella **Profilo auto** (riga *Blocchi / Pausa*, **accesa di default**) lascia fare a
`Blocchi` e `Pausa` i primi secondi di ascolto. Non c'è un avvio da aspettare: il profilo lavora
**durante** la sessione e, quando ha finito, scrive una riga tipo
*«Profilo auto: musica · blocco 12s · pausa 0.6s»* (o *«… · tetto tuo»* sul parlato).

Cosa decide, misurato il 2026-12-06 con `devtest/live_vs_file.py … --auto` (sovrapposizione col
percorso file sul brano intero):

| materiale | profilo | cosa applica | sovrapposizione col file |
|---|---|---|---|
| parlato con pause (jfk) | parlato | solo la pausa se le pause sono brevi; **Blocchi resta il tuo** | invariato |
| primi 12 s quasi silenti | silenzio | niente: resta tutto come l'hai messo tu | — |
| brano cantato denso (Nekron, 213 s) | musica | prova fra **4 / 6 / 8 / 12 s** → **12 s**, pausa **0,6 s** | 4 s **30,6%** → 6 s **40,3%** → 8 s 37,4% → **12 s 54,4%** |
| brano cantato (Essence, 184 s) | musica | blocco **6 s**, pausa **0,6 s**, lingua **en** | 4 s **66,5%** → **6 s 84,0%** |

- **Non tocca il config**: le caselle *Blocchi* e *Pausa* mostrano ancora i tuoi valori, che
  valgono dalla sessione successiva. È pensato per il materiale che cambia da una sessione
  all'altra (un brano, una conference call, una lecture).
- **Quanto costa**: misurare il flusso su 12 s costa **0,03 s** di CPU. La prova col motore
  (solo su *continuo*/*musica*) costa una trascrizione per tetto sui 36 s, cioè **~20-30 s** di
  CPU una volta sola; se il PC è lento, in quei secondi la coda si allunga e compare l'avviso di
  ritardo come per gli altri carichi.
- **Perché il tetto conta sul cantato**: quando la voce è continua il `Segmenter` non chiude
  mai a pausa, quindi taglia lui — e a 4 s taglia a metà frase. Curva misurata su *Nekron*
  (brano intero, live senza prompt): **4 s 30,6% · 6 s 40,3% · 8 s 37,4% · 12 s 54,4% ·
  15 s 42,1% · 20 s 71,8%**. L'auto arriva a provare **12 s**, che è il tetto più alto che la
  finestra di 36 s contiene con i 3 blocchi che servono; il 20 s è il numero migliore del
  brano ma sono 20 s di testo in ritardo, quindi resta una scelta tua. Su un altro tratto
  dello stesso brano il vantaggio del 12 s non si ripete (25,9% contro 29,7% del 6 s), quindi
  non è un nuovo default: resta la prova col motore a decidere, sui primi 36 s. Il 4 s resta in lista
  perché è lì che il profilo sbaglia se scambia un talk show per musica: in quel caso la prova
  lo riporta giù.
- **Su un brano l'Isolatore voce non aiuta**: l'audio è già tutto "voce + musica" insieme, e
  separare toglie proprio ciò che il motore usa per capire le parole (56,6% contro 61,7%, con
  25 blocchi vuoti su 48). Se il profilo vede musica e la casella **Isola voce** è attiva, il
  blocco va al motore com'è per tutta la sessione e la casella resta come l'hai messa.

### Isola voce (opzionale)

La casella **Isola voce** (riga *Opacità testo*, **spenta di default**) applica la
separazione MDX-Net (modello `UVR-MDX-NET-Voc_FT` via ONNX, come UVR): alla
trascrizione e all'eventuale OGG arriva **solo la voce** — musica e rumori di sottofondo
vengono rimossi. Vale per la trascrizione **in tempo reale**; con **File…** l'audio del
filmato viene trascritto com'è. Al primo uso scarica il modello (~64 MB, una volta sola) con verifica
SHA256. Il separatore lavora a finestre di ~6 s su CPU: nei primi secondi di sessione
non esce ancora nulla e il calcolo costa circa il 60% del tempo reale su un PC recente —
se la macchina non basta, la coda si allunga e compare l'avviso di ritardo, come per gli
altri carichi. Disattivala per l'audio già pulito: senza isolamento la latenza è minima.
**Su un brano cantato non serve**: se **Profilo auto** giudica la sessione *musica*, il blocco va
al motore com'è per tutta la sessione (la casella resta spuntata e torna a valere dalla sessione
seguente) — misurato 56,6% di sovrapposizione col file con isolamento contro 61,7% senza.

**Perché non ci sono «livelli» di rimozione.** Misurato su un brano reale (30 s, musica sotto la
voce): l'isolamento attuale lascia circa **−35 dB** di strumentale. Rendere più aggressiva la
maschera (i «livelli» che ci si aspetterebbe) toglie davvero qualche dB in più, ma **peggiora il
testo**: con le impostazioni più forti la trascrizione esce a pezzi o si blocca a ripetere la
stessa frase, perché la maschera mangia anche le consonanti della voce. Raddoppiare il modello o
metterne due in cascata costa **il doppio della CPU** per circa 1 dB. Per questo esiste una sola
**Isola voce**: non ci sono compromessi migliori da nascondere in un menu. Se serve isolare la
voce da un brano musicale, lo strumento giusto è un separatore offline (UVR), non la trascrizione
in tempo reale.

### Livella voce (opzionale)

La casella **Livella voce** (stessa riga di **Isola voce**, **spenta di default**) regola da
sola il volume del parlato prima che arrivi al motore: serve quando la sorgente arriva **troppo
bassa** (microfono debole, volume di Windows al minimo, loopback con l'uscita a pochi decibel).
Un piccolo compressore/limiter senza dipendenze lavora a frame da 20 ms con target
−20 dBFS, guadagno tra −12 e +21,6 dB, discesa rapida e risalita lenta (niente effetto "pompa")
e tetto a −0,4 dBFS che impedisce la saturazione.

- **nessun ritardo e nessuna perdita**: ogni campione viene processato una volta, l'uscita ha la
  stessa identica lunghezza dell'ingresso (verificato nei test); si può mettere in cascata dopo
  **Isola voce** (prima l'isolamento, poi il livellamento);
- il **silenzio digitale** non viene amplificato (il guadagno resta dov'è), mentre un segnale
  debolissimo viene sollevato fino a +21,6 dB;
- costa ~0 (pochi µs per frame) e vale solo per la trascrizione **in tempo reale**, come
  **Isola voce**; l'OGG di sessione registra l'audio già livellato.

Misurato su `jfk.wav` (11 s) con modello `small` in CPU, sorgente attenuata artificialmente:

| livello ingresso | senza Livella | con Livella |
|---|---|---|
| −51 dBFS | frase completa | frase completa |
| −63 dBFS | parte l'attacco («Hey fellow Americans…») | frase completa |
| −73 dBFS | **nessun testo** (il VAD scarta tutto) | frase completa |

### Rifinire una sessione

Il trascritto **dal vivo** e quello **da file** non sono lo stesso lavoro: il primo deve decidere
su blocchi da 2-20 s senza sapere cosa viene dopo, il secondo ha tutto l'audio davanti. Su un brano
cantato denso la differenza si vede (misurato 2026-12-06 su *Nekron*, 213 s, modello `small` in CPU:
4 s di blocco **30,6%** di sovrapposizione col file, 12 s **54,4%**, 20 s **71,8%**). La
**rifinitura** chiude quel divario senza pretendere che il tempo reale faccia il lavoro del file:
a sessione fermata riprende l'audio che ha catturato e lo fa passare **dallo stesso codice del
pulsante File…**.

- **quando parte da sola**: se fermi una sessione che il Profilo auto ha giudicato *musica* o
  *continuo* e ci sono almeno 45 s di audio. Sul parlato non parte — lì il filo e il file coincidono
  già (jfk, 11 s: **86,4%** contro l'84,0% del percorso file, la differenza è rumore di misura).
- **quando parte perché glielo dici**: il pulsante **Rifinisci**, disponibile dopo una sessione, fa
  la stessa cosa senza aspettare il giudizio del Profilo auto.
- **non sostituisce niente di nascosto**: in finestra compare subito la riga «Rifinisco il testo
  dall'audio di …», nella barra passa il percentuale, e **alla fine compare una finestra che
  chiede**: *Sì = sostituisco · No = tieni il testo dal vivo*. Con **Sì**, prima di toccare la
  finestra il testo dal vivo viene salvato in `transcripts\sessione-<orario>-dal-vivo.txt`; il file
  di sessione prende la riga `Rifinitura: testo rigenerato dall'audio della sessione.`. Con **No**
  non cambia nulla, nemmeno il file.
- **si può annullare**: durante la rifinitura il pulsante diventa **Annulla**; se annulli, il testo
  dal vivo resta com'è.
- **finestra di 20 minuti**: l'audio della sessione viene tenuto in memoria per gli ultimi
  **20 minuti** (~38 MB). Se la sessione è più lunga, la rifinitura copre gli ultimi 20 minuti e
  **mantiene il testo scritto prima** — la riga finale lo dice («Ho rifatto solo gli ultimi 20:00»).
- **quanto costa**: è il lavoro del percorso file, quindi si paga **dopo**, a diretta finita.
  Misurato su *Nekron* (213 s, `small` · int8 · CPU ×5, il PC di sviluppo): **29,3 s di muro**
  e 93,2 s di CPU di tempo reale — cioè un brano di tre minuti si rifinisce in circa mezzo
  minuto. Sul tuo PC cambia con la velocità della CPU; durante quei secondi **Avvia** e **File…**
  sono bloccati (il motore è uno solo) e la barra mostra la percentuale.
- **cosa non fa**: non anticipa il tempo reale (il testo definitivo arriva alla fine), non
  recupera audio che il driver non ha consegnato (la coda live non scarta nulla: un PC lento aggiunge
  ritardo, non buchi — la barra lo dice), e non è un sostituto del pulsante **File…** per un brano
  che hai già sul disco.
- **la casella**: **Rifinisci alla fine**, stessa riga di *Profilo auto*, **accesa di default**.
  Se la spegni l'innesco automatico non parte più, ma il pulsante resta.


Il pulsante **File…** trascrive un file audio o video già esistente invece di ascoltare
la scheda audio. Accetta i formati più comuni (`mp3`, `wav`, `m4a`, `aac`, `flac`, `ogg`,
`opus`, `wma`, `mp4`, `mkv`, `mov`, `avi`, `webm`): l'audio viene decodificato in locale
con PyAV/ffmpeg, quindi non serve convertirlo prima.

- usa **Modello**, **Lingua** e **Traduzione** impostati nella
  finestra; se il modello manca lo scarica con la solita conferma
  (**Isola voce** si applica solo alla trascrizione in tempo reale);
- mostra l'avanzamento percentuale nella barra di stato e il pulsante **Avvia** diventa
  **Annulla** durante l'elaborazione;
- se c'è già una trascrizione nella finestra, chiede se svuotarla o aggiungere il file
  in coda;
- frasi e tempi finiscono nella finestra, nel file di sessione e nei sottotitoli, quindi
  **Esporta…** e **Video…** funzionano come per una sessione dal vivo.

La decodifica carica in memoria l'audio a 16 kHz mono: per file molto lunghi serve RAM
sufficiente (circa 110 MB per ora di audio, oltre al modello).

### Se qualcosa non va: gli avvisi in finestra

Un guaio che resta scritto solo in `logs\app.log` è un guaio che non sai: il testo si
ferma e la finestra continua a dire «In ascolto». Dalla v1.0.25 **nessun problema interno
resta silenzioso** — ogni errore compare in tre punti:

- **una riga nel testo**: `⚠` ambra per ciò che degrada il lavoro, `✕` rossa per ciò che
  ti fa perdere contenuto;
- **la barra di stato colorata** (ambra) con l'elenco degli avvisi **ancora aperti**, per
  esempio `● In ascolto · coda 3 · ⚠ traduzione ferma`. Quando la condizione finisce
  l'etichetta sparisce da sola;
- il **Resoconto di questa sessione** che esce quando premi **Ferma**: una riga per guaio,
  con quante volte si è ripetuto (`(7 volte)`) e una riga finale che riassume
  `N avvisi in finestra`. Se la sessione non ha prodotto **nessuna riga** dopo 30 s, il
  resoconto lo dice comunque (`nessuna riga`): «non ha funzionato» non resta confuso con
  «non c'era parlato».

Gli avvisi che puoi incontrare, con cosa fare:

- **`trascrizione ferma`** — il filo che lavora l'audio si è bloccato: da lì in poi non
  uscirebbe più testo. **Ferma e riavvia**; ciò che è già scritto resta in finestra e nel
  file di sessione.
- **`sorgente muta`** — da 8 s non arriva nessun campione d'audio: la riproduzione è ferma,
  l'uscita di Windows è cambiata o il dispositivo è stato scollegato. Ricontrolla la
  sorgente e premi **Ricarica**.
- **`motore fermo`** — l'audio arriva e la coda è vuota, ma da 60 s il modello non conclude
  un blocco. Ferma la sessione; se si ripete, usa un modello più leggero.
- **`audio perso`** — il driver ha scartato alcuni blocchi: sono pezzi che non diventeranno
  testo. Di norma è un attimo di carico; se il conto sale, cambia modalità di cattura
  (loopback → DirectShow) o alleggerisci il modello.
- **`blocchi persi`** — un blocco non è stato lavorato (errore del motore): il testo salta
  quel pezzo, il resto continua. La rifinitura finale può recuperarlo.
- **`testo non salvato`** / **`audio non salvato`** — il file della sessione (o l'OGG) non si
  può scrivere: **disco pieno**, **permessi**, **cartella spostata o cancellata**. Il testo
  resta in finestra: usa **Copia**/**Salva** altrove e libera spazio.
- **`settaggi non salvati`** — `config.json` non si è salvato: le scelte valgono adesso, ma
  al prossimo avvio ritrovi i valori precedenti.
- **`traduzione ferma`** — DeepL o il modello locale non rispondono (rete, chiave, quota,
  memoria): le frasi escono **senza traduzione**, la trascrizione continua.
- **`isolatore spento`** / **`livello spento`** — il modulo si è avviato male o ha fallito a
  metà: la sessione prosegue **senza** di lui, e questo è l'unico modo per saperlo.
- **`prova saltata`** / **`auto profilo spento`** — il Profilo auto non ha potuto provare i
  tetti col motore: restano i tuoi valori di **Blocchi** e **Pausa**.
- **`lingua non rilevata`** — il controllo della lingua parlata non ha funzionato, quindi
  l'avviso sulla lingua resta spento.
- **`finale perso`** — l'ultimo pezzo in coda dopo il fermo non è stato lavorato.
- **`copia non riuscita`** — durante la rifinitura non si è potuto salvare il testo dal vivo
  in `-dal-vivo.txt`: **la rifinitura non viene applicata**, in finestra resta il testo dal
  vivo. Meglio così che perdere quello scritto durante la sessione.
- **`finestra`** — un pulsante o una casella hanno dato errore: l'app continua a girare, ma
  qualche aggiornamento potrebbe non comparire.

Il rosso **`RITARDO ~N s`** nella barra non è un guaio: la coda è illimitata, quindi non
viene buttato via niente e il testo recupera quando la CPU respira.

Se l'app si chiude per un errore imprevisto, ora compare una finestra che lo dice con i
dettagli in `logs\crash.log` — non sparisce e basta.

### Il registro di ogni sessione

Ogni **Avvia** scrive un file proprio: **`logs\sessione-<timbro>.log`**, lo stesso timbro dei
`transcripts\sessione-<timbro>.txt` e `.ogg`. Dentro ci sono **tutti** i messaggi di quella sessione —
motore, sorgente, dispositivo, profilo automatico, ogni blocco lavorato, gli avvisi, e in fondo il
riepilogo con i conteggi:

```
=== noScribe Live v1.0.27 · registro sessione (diretta) ===
avvio: 2026-12-07 19:48:09 · PC: Windows 11 · 8 core fisici / 16 logici · 32,0 GB RAM · GPU CUDA: NVIDIA …
motore: modello large-v3-turbo · cuda
sorgente: loopback · indice 4
ritaglio: blocco max 6,0s · pausa 0,6s · lingua auto
opzioni: profilo auto acceso · rifinisci alla fine acceso · isola voce spento · …
20:38:45 INFO app: chunk 5.7s: infer 0.99s (0.18x) coda 0.8s
…
--- fine del registro ---
conteggi: durata 95.6 s · 14 righe di testo · 12 blocchi al motore · 95.6 s di audio al segmenter ·
          3.1 s scartati come pre-roll · 92.5 s dati al motore
tempi per stadio: cattura audio 0.4s · motore di trascrizione 11.2s (0.12x rt, 12)
avvisi aperti alla fine: nessuno
— registro chiuso 19:49:45 · 84 righe
```

**A cosa serve**: se una sessione va male, il file dice **dove** si è perso l'audio (cattura →
segmenter → motore) senza doverci ragionare sopra. Quando riporti un problema, allega **l'ultimo
`sessione-*.log`**: è il pezzo che manca sempre.

- **`logs\app.log`** resta il registro continuo di tutto (utile per vedere le sessioni di giorni fa);
- il **resoconto di fine sessione** in finestra nomina il file di quella sessione;
- vengono tenuti gli **ultimi 20** registri, così la cartella non cresce all'infinito;
- **percorsi e chiavi non finiscono nel file**: le cartelle vengono ridotte al solo nome del file e
  le chiavi API (DeepL, token) sono mascherate, quindi puoi mandarlo così com'è;
- se la cartella `logs\` non è scrivibile l'app lo dice (**`registro spento`**) e la trascrizione
  continua.

Il nome completo lo trovi anche in fondo al **Resoconto di questa sessione**, tipo
`· registro completo: logs\sessione-20261207-194809.log (serve a me per capire il perché')`.

### Aiuto sui controlli (palloncini)

**Ferma il puntatore su un controllo** (casella, menu a tendina, pulsante, slider, anche la riga di
stato in basso) e dopo mezzo secondo compare un palloncino che dice cosa fa, quando conviene e quanto
costa. Sparisce appena muovi il mouse altrove o clicchi.

- funziona **anche sui controlli bloccati**: durante una sessione molte impostazioni sono spente, e
  il palloncino è il posto dove leggere *perché* sono spente e quando si sbloccano;
- il testo è **vivo**: sullo stesso pulsante cambia — **Avvia** spiega che cosa parte, **Ferma**
  spiega che cosa resta salvato e che dopo parte la rifinitura;
- non è una finestra di dialogo: non ruba il foco, non serve cliccarci sopra, non resta in mezzo;
- copre tutta la finestra principale: sorgente, dispositivo, **Ricarica**, modello, lingua,
  **CPU/GPU**, **Modelli…**, **Aggiorna**, **Blocchi**, **Pausa**, **Profilo auto**, **Rifinisci alla
  fine**, **Opacità testo**, **Salva log testo**, **Salva audio**, **Log audio**, **Isola voce**,
  **Livella voce**, traduzione, lingua di destinazione, **Chiave API…**, **Scarica**, **File…**,
  **Rifinisci**, **Copia**, **Salva**, **Pulisci**, **Esporta…**, **Video…**, **In primo piano**,
  **Testo sovrapposto**, **Prestazioni**, **Chiudi in tray**, la riga di stato e la riga di suggerimento.

Per i dettagli completi di ogni controllo c'è il resto di questo file: il palloncino è la versione
da una riga.

### Aggiornamenti

All'avvio l'app interroga le release GitHub e, se ne esiste una più recente, lo segnala
nella barra di stato e mostra il pulsante **Aggiorna a vX** accanto a **Modelli…**.
Il pulsante scarica lo zip della release (avanzamento nella barra di stato), chiude l'app,
sostituisce i file del programma e la riapre: `models\`, `runtime\`, `config.json`,
`transcripts\`, `logs\` e `tools\` non vengono toccati. Il controllo usa la rete solo per
pochi KB; senza connessione l'app parte normalmente senza avvisi. In alternativa si può
aggiornare a mano sostituendo i file del programma con quelli dello zip della release.

### Finestra sovrapposta (opzionale)

La casella **Testo sovrapposto** nella barra in alto apre una seconda finestra sempre in
primo piano, **senza bordo**, con la trascrizione che scorre (traduzione inclusa, se attiva):

- **trascina il testo** per spostare la finestra; **trascina un bordo** (il cursore cambia)
  per ridimensionarla, minimo 320×90;
- **slider Opacità testo** nella finestra principale (30%–100%) per scegliere la
  trasparenza; funziona anche a trascrizione avviata;
- **tasto destro** sulla finestra → *Opacità* (100%–30%), *Ripristina posizione/dimensione*,
  *Chiudi*;
- **Ctrl + rotella** per regolare la trasparenza al volo; l'ultima frase resta sempre visibile;
- posizione, dimensione e opacità vengono salvate in `config.json` (`overlay_geometry`,
  `overlay_alpha`) insieme allo stato `overlay_enabled`: alla riapertura ritrovi tutto com'era.

Utile per proiettare i sottotitoli sopra altre applicazioni (presentazioni, videochiamate)
senza toccare l'app principale.

### Pannello prestazioni (opzionale)

![Pannello prestazioni con gli indicatori a segmenti](devtest/perf_panel.png)

La casella **Prestazioni** nella barra in alto apre una finestra con **indicatori a
segmenti LED** (verde → ambra → rosso) aggiornati ogni secondo, divisa in quattro gruppi.

*Sistema*:

- **CPU** — carico del sistema; a destra i core equivalenti (es. `62%  2.5 core`);
- **App · CPU** e **App · RAM** — quanto usa **solo** noScribe Live;
- **RAM** — occupazione del sistema;
- **GPU** e **VRAM** — nome e carico della GPU, con l'etichetta che dice da dove arrivano i
  valori: `NVML` (driver NVIDIA), `contatori Windows` (funziona anche su AMD/Intel) o
  `nvidia-smi`. Se la GPU non è rilevabile la riga resta vuota con il motivo: **non vengono
  mai mostrati zeri inventati**.

*Moduli (secondi occupati per secondo reale)* — un indicatore per ogni fase della filiera:
**Cattura audio**, **Rilevatore di pausa**, **Isola voce (MDX-Net)**, **Livella voce**,
**Motore di trascrizione**, **Traduttore**, **Registrazione audio**. Il valore `s/s` è il
tempo CPU/GPU che quella fase occupa in un secondo reale (`0.80 s/s` = 80% di un core,
`1.28 s/s` = due core mezzi pieni — Whisper e ONNX usano sempre più thread, e la barra si
ferma al 100%);
il numero è una **media mobile di ~4 s**, perché i moduli lavorano a raffiche (un blocco
ogni pochi secondi) e senza media la barra andrebbe a zero nei secondi vuoti. Quando la fase
ha elaborato audio compare anche il fattore realtime `x rt`, calcolato sui totali reali della
sessione: è l'indicatore decisivo, **sopra 1,0x la coda cresce** e il testo arriva in ritardo. In basso ci sono i
**pesi dei modelli caricati** e la fonte dei contatori GPU.

*Sessione* — quattro righe di testo (sono le uniche cifre che non hanno una barra):
**Sessione** (ferma, in caricamento o attiva con il tempo trascorso), **Ultima frase** (tempo
di elaborazione, durata audio e fattore realtime, es. `0.4 s per 3.0 s audio (7.5x realtime)`),
**Media latenza** (media delle frasi più recenti) e **Frasi · scartati** (frasi prodotte e
segmenti scartati nella sessione).

*Forma d'onda · ultimi 8 secondi* — tre corsie a inviluppo con **destra = adesso**:
**Ingresso** (l'audio della sorgente), **Isola voce** (l'uscita del separatore) e **Al motore**
(il segnale che Whisper riceve davvero, già livellato). Serve a vedere quello che i numeri non
dicono: se sotto la voce resta strumentale si nota come un fondo continuo nella corsia
**Isola voce** anche tra una parola e l'altra, e il confronto con **Ingresso** mostra quanta
energia è stata tolta. Ogni corsia riporta **rms** in dB, il **picco** e **CLIPPING** (tacche
rosse) quando il segnale tocca il fondo della scala. L'asse è **tempo reale**: le pause restano
vuote e le barre scorrono verso sinistra. La corsia **Isola voce** esce a raffiche, perché il
separatore lavora a finestre di ~6 s, quindi si vede il blocco e poi il vuoto — è il
funzionamento normale, non un inceppamento. Costa ~16 µs per blocco da 100 ms e **solo con il
pannello aperto**: chiuso, la filiera non calcola nessuna forma d'onda.

Il pannello è **spento di default** e la scelta resta in `config.json` (`perf_panel`).
A pannello chiuso l'app non paga nulla: i cronometri di fase restano disattivati (≈1 µs per
chiamata, senza registrazione; ≈2,7 µs con il pannello aperto) e nessun thread di
campionamento gira. Le letture di sistema
vengono raccolte in un thread separato, quindi l'interfaccia non rallenta.

### Chiusura nella tray (opzionale)

La casella **Chiudi in tray** in basso apre un'icona nella tray di Windows quando si
preme la X: la finestra principale viene nascosta e la trascrizione **continua** (utile
mentre si registra). L'icona offre:

- **Mostra** (o doppio clic) — riapre la finestra principale;
- **Esci** — chiude davvero l'app, fermando l'eventuale sessione.

La scelta è salvata in `config.json` (`close_to_tray`); attivando l'opzione l'icona
compare subito e alla chiusura la finestra principale viene nascosta (la finestra
sovrapposta, se attiva, resta visibile). Richiede `pystray` (installato dal setup; su
installazioni esistenti esegui `setup.ps1` per aggiornare le dipendenze).

## Esportazione con tempi e sottotitoli

`Esporta…` scrive le frasi con inizio/fine (tempi relativi all'inizio della sessione, al
millisecondo) nel formato scelto dall'estensione del file:

- **`.srt`** — sottotitoli SubRip; se la traduzione è attiva, la seconda riga di ogni blocco
  è la frase tradotta (sottotitoli bilingui).
- **`.vtt`** — WebVTT, stesso contenuto con l'intestazione `WEBVTT`.
- **`.txt`** — testo leggibile con `[inizio → fine]` per ogni frase.

Prima di salvare viene chiesta la **sincronizzazione**: il tempo del video in cui inizia la
sessione (`HH:MM:SS.mmm`; accetta anche `MM:SS`, secondi, virgola decimale e valori
negativi per anticipare). Il valore viene sommato a tutti i tempi, così il sottotitolo
si allinea a una registrazione video fatta a parte; resta memorizzato per le volte
successive.

Integrazione in un video con ffmpeg:

```
:: sottotitoli "bruciati" nel video (ricodifica)
ffmpeg -i video.mp4 -vf subtitles=sottotitoli.srt video_sottotitolato.mp4

:: sottotitoli come traccia soft, senza ricodifica (MP4/MKV)
ffmpeg -i video.mp4 -i sottotitoli.srt -c copy -c:s mov_text video_sottotitolato.mp4
```

La variante soft si attiva/disattiva dal lettore (VLC, mpv, ecc.); con MKV si può usare
`-c:s srt`. I file vengono scritti in UTF-8; i primi 0,25 s di pre-roll di Whisper possono
far partire leggermente prima la prima frase (compensabile con un offset negativo).

### Video con sottotitoli (pannello Video…)

Il pulsante **Video…** fa tutto dall'app, senza digitare comandi ffmpeg:

1. se ffmpeg non c'è, propone di scaricare la versione portatile (~170 MB) in
   `tools\ffmpeg` (oppure `setup.ps1 -Ffmpeg`);
2. chiede il video da sottotitolare e se **bruciare** i sottotitoli (ricodifica) o
   aggiungere una **traccia soft** (nessuna ricodifica, MP4/MKV);
3. chiede l'eventuale sincronizzazione (stesso offset dell'export, memorizzato);
4. mostra l'avanzamento mentre ffmpeg lavora e salva il video accanto all'originale
   (`*_sottotitolato`).

ffmpeg portatile è un build statico GPL di BtbN, scaricato su richiesta; non viene
distribuito nel pacchetto né incluso nel repository.


## Traduzione (opzionale)

La traduzione avviene frase per frase, usando la **lingua rilevata** da Whisper.

- **Locale (NLLB)** — completamente offline: NLLB-200 distilled 600M con CTranslate2.
  Segue la scelta **Motore**: su CPU usa `int8`, su GPU `int8_float16`/`float16` (con
  fallback automatico se la GPU non basta, es. VRAM occupata da Whisper). Il modello
  (~640 MB) si installa e si rimuove **direttamente dall'interfaccia** con il pulsante
  accanto al provider: `Scarica` quando manca, `Rimuovi` (con conferma) quando è presente;
  durante il download la dimensione scaricata appare in tempo reale. Su CPU vecchie costa
  ~0,5–1 s per frase. Il modello NLLB-200 è distribuito da Meta con licenza
  **CC-BY-NC-4.0** (uso non commerciale).
- **DeepL** — cloud, qualità alta, richiede una chiave API (`Chiave API…`, salvata solo in
  `config.json`, oppure variabile d'ambiente `DEEPL_API_KEY`). Le chiavi gratuite terminano
  con `:fx`. Con DeepL **solo il testo trascritto** viene inviato al servizio; niente audio.
  Gli errori (chiave non valida, quota esaurita, rete assente) disattivano la traduzione
  con un avviso, la trascrizione continua.

## Adattamento automatico all'hardware

- **GPU**: rilevata via CTranslate2; se utilizzabile il motore parte in `float16` con
  `beam_size=2`. Se le librerie CUDA mancano, l'app ripiega da sola sulla CPU.
- **CPU**: usa i core **fisici** come thread di inferenza, in `int8` (veloce anche su CPU
  vecchie senza AVX; su CPU moderne CTranslate2 sfrutta AVX2/AVX512 automaticamente).
- **Modello**: default automatico per macchina (vedi sopra), sovrascrivibile dall'interfaccia.
- Setup su un PC con GPU: `setup.ps1` scarica `large-v3-turbo` (o `small` se la VRAM è
  <4 GB) e le librerie CUDA.
  Per un altro modello: `setup.ps1 -Model medium` (o `tiny`, `base`, `small`, `large-v3`, `auto`).

## Portabilità

L'intera cartella funziona su altri PC Windows 10/11 64-bit (anche senza AVX).
Su ogni nuova macchina: avvia `noScribeLive.exe` (setup automatico al primo avvio),
poi apri **Prestazioni** per verificare GPU, carico e audio.

## Build e clean

- **build.cmd** — controlla la sintassi e crea `dist\noscribe-live-<data>.zip` con sorgenti
  e script (incluso `vendor\vcredist`), più **noScribeLive.exe** compilato da
  `launcher\launcher.cs` (se sul PC di build c'è .NET Framework; altrimenti il pacchetto
  usa solo `start.cmd`). Su un **clone pulito** scarica da solo runtime, dipendenze e modello
  (`build.cmd -Model tiny` per un test rapido), poi crea il pacchetto.
  Sul PC di destinazione basta avviare `noScribeLive.exe` o `start.cmd` (setup al primo avvio).
- **build.cmd -Full** — include anche `runtime\` e `models\`: pacchetto autonomo, più grande
  (scarica da solo runtime e modelli se assenti).
- **clean.cmd** — rimuove `__pycache__`, log, `config.json` e `dist\` (non tocca `tools\`).

Nello zip di release finiscono solo ciò che serve sul PC di destinazione (`app`, `launcher`,
`vendor`, `setup.ps1`, `start.cmd`, `README.md`, `timeline.md`, `noScribeLive.exe`).
`setup.cmd`, `diagnostica.cmd`, `start-debug.cmd` e `handoff.md` restano nel repository per
lo sviluppo e non sono più distribuiti.

## Risoluzione problemi

- *Windows avvisa su noScribeLive.exe* (SmartScreen): l'exe non è firmato; scegli
  «Ulteriori informazioni → Esegui comunque», oppure avvia `start.cmd`.
- *noScribeLive.exe manca dopo il build*: sul PC di build non c'era .NET Framework;
  il pacchetto funziona comunque con `start.cmd`.
- *Nessuna periferica di input*: attiva la virtual cable (VB-Audio CABLE / VoiceMeeter) e premi **Ricarica**,
  oppure passa a *Audio di sistema (loopback)*.
- *Loopback senza uscite*: verifica che Windows abbia un dispositivo di riproduzione attivo
  (l'elenco in alto mostra le uscite rilevate; premi **Ricarica** dopo ogni modifica).
- *DirectShow senza dispositivi o con parole perse*: premi **Ricarica** (o riseleziona la
  modalità): l'app propone il download e l'installazione del driver
  **screen-capture-recorder** (registra il filtro audio *virtual-audio-capturer*, è ciò che
  usa ShareX); al termine registra anche il filtro a 64-bit e si riavvia; l'installer
  richiede i permessi di amministratore. L'installazione viene proposta una sola volta per
  stato: se il dispositivo resta assente il messaggio riporta la risposta di ffmpeg
  (es. «Could not enumerate audio only devices»); in quel caso verifica che il PC abbia
  un'uscita audio attiva (il filtro registra ciò che viene riprodotto) e riavvia. Se le DLL
  ci sono ma il filtro non compare, **Ricarica** riprova la registrazione a 32/64 bit e
  riporta l'esito (DLL mancanti / regsvr32 fallito / registrato ma non rilevato).
  Serve anche ffmpeg (l'app lo propone al primo uso della modalità). Se il loopback WASAPI
  salta parole o frasi, questa modalità è l'alternativa: ffmpeg cattura in un processo
  separato e riempie un buffer più grande.
- *«Avvio non riuscito» con errore audio* (WDM-KS / `0x800401f0`): la periferica può essere
  esposta da più driver Windows; l'app riprova da sola su WASAPI/MME. Se l'errore resta,
  scegli la voce **Windows WASAPI** nell'elenco, chiudi i programmi che usano il microfono
  in esclusiva e premi **Ricarica**.
- *GPU non rilevata*: aggiorna il driver NVIDIA e riesegui `setup.ps1` (oppure `setup.ps1 -Cuda`).
- *L'avvio fallisce*: controlla `logs/app.log` e `logs/crash.log`.
- *Il testo si ferma e non capisci perché*: non serve più aprire i log — la barra di stato
  resta colorata con l'avviso ancora aperto (`⚠ sorgente muta`, `⚠ trascrizione ferma`,
  `⚠ testo non salvato`…) e a sessione fermata esce il **Resoconto**. Vedi
  **Se qualcosa non va: gli avvisi in finestra**.
- *Mancano pezzi di parlato*: attiva **Log audio** e guarda `logs/audio-<data>.txt` (o le
  righe `diag audio:` in `logs/app.log`). Se `catturati` cresce meno del tempo trascorso o
  `persi_driver`/`buchi` aumentano, l'audio si perde nella cattura (loopback o driver);
  i campioni in `pre`/`coda` sono silenzio scartato dal segmentatore.
- *Il testo si ripete sempre uguale / l'audio salvato suona a loop*: se in **Log audio**
  `ripetuti` cresce, il dispositivo consegna sempre lo stesso blocco **con audio** (spesso un
  cavo virtuale o un microfono in stallo): scegli un altro ingresso, premi **Ricarica** e
  riavvia la sessione. Se l'ingresso è ripetuto ma muto, nel log compare `silenziosi` e
  l'app scrive «Nessun audio in riproduzione»: non è un guasto, è che non c'è nulla in play. Se `ripetuti` resta a zero ma il motore ripete (`ripetuti`
  accanto a `motore`), il problema è a valle della cattura e va segnalato con il log.
- *La trascrizione arriva in ritardo o a blocchi lunghi*: la barra di stato mostra `coda` e
  `ritardo ~Ns` quando il modello non tiene il tempo reale; passa a `small` su CPU (o alla GPU)
  e controlla in `logs/app.log` le righe `chunk … infer … coda`. L'app non scarta più l'audio:
  se il ritardo cresce, ferma la sessione e riavviala con un modello più leggero. Su CPU i
  modelli `medium`, `large-v3` e `large-v3-turbo` possono non essere in tempo reale.
- *Un brano musicale esce peggio di un servizio online*: attiva **Isola voce**, che rimuove
  lo strumentale e lascia solo la voce (costo: ~0,6x del tempo reale su CPU e ~6 s di coda
  iniziale), e scegli la **lingua parlata** invece di `Auto`: il contesto più lungo e la
  lingua fissa recuperano molto. Senza isolamento, il VAD interno di Whisper scarta il
  silenzio e i tratti di sola musica ma non può separare la voce sopra lo strumentale, e nei
  passaggi puramente musicali possono comparire parole inventate: alza **Pausa** (es. 0,6–1,0 s)
  e porta **Blocchi** a **6 s**, o su un brano denso anche **12 s** (misurato sul brano intero,
  senza prompt: 4 s 30,6% · 6 s 40,3% · 12 s **54,4%** di sovrapposizione col testo del file).
  La casella **Profilo auto** — **accesa di default** — fa questa scelta al posto tuo, riconoscendo
  il materiale dai primi secondi di sessione e provando i tetti col motore.
- *Il testo arriva nella lingua sbagliata / sembra già tradotto*: con **Lingua** fissa il
  modello produce testo in **quella** lingua, quindi con parlato diverso traduce da sé anche
  con **Traduzione = Nessuna**. Metti `Auto` per il testo originale, o imposta la lingua che
  verrà davvero parlata. L'app lo segnala da sola con una riga di avviso (una per sessione)
  quando il parlato rilevato non è nella lingua scelta.
- *Parlato molto basso, frasi monche o nessuna trascrizione*: alza il volume della sorgente
  (mixer di Windows) oppure attiva **Livella voce**, che porta il parlato al livello giusto da
  solo. Sotto ~−70 dBFS il VAD di Whisper scarta tutto e senza livellamento non esce testo.
- *«modello mancante»* per la traduzione locale: premi **Scarica** accanto al provider
  (oppure `setup.ps1 -TranslateLocal` per installazioni automatizzate).
- *ffmpeg non trovato*: al primo **Video…** l'app propone il download portatile; in alternativa
  `setup.ps1 -Ffmpeg` o un ffmpeg già nel PATH.
- *«Chiudi in tray» non disponibile*: manca la dipendenza `pystray`; esegui `setup.ps1` per
  aggiornare le dipendenze (la trascrizione continua a funzionare senza).
- *Runtime VC++*: non serve installarlo, l'app usa copie portabili in `runtime\python` solo se
  il PC non ha già il runtime Microsoft (controllo automatico in `setup.ps1`).
- *Download modelli fallito con "WinError 1314"*: Windows non consente i symlink della cache
  Hugging Face; l'app usa già un fallback a copia, se l'errore resta elimina `models\` e
  rilancia `setup.ps1` (o abilita la Modalità sviluppatore di Windows).
- *Download di Python/ffmpeg interrotto*: vengono scaricati con `wget` se presente, altrimenti
  con `curl.exe` di Windows, altrimenti con PowerShell; rilanciando il download riprende dal
  file parziale (wget/curl).
