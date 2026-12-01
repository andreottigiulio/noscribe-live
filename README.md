# noScribe Live

Trascrizione **in tempo reale** e completamente locale, con interfaccia minimale.
Il motore è lo stesso di [noScribe](https://github.com/kaixxx/noScribe): Whisper via
**faster-whisper / CTranslate2**, con modelli Whisper ufficiali.

## Avvio

- **start.cmd** — avvia l'app.
- **setup.cmd** — prima esecuzione su un nuovo PC: scarica il Python portatile (nessuna
  installazione di sistema), le dipendenze, il runtime Visual C++ e il modello adatto
  all'hardware. Se rileva una GPU NVIDIA installa anche CUDA/cuDNN (`-NoGpu` per escluderla).
  Con `-TranslateLocal` scarica anche il modello di traduzione locale (~640 MB); in
  alternativa si installa/rimuove direttamente dalla UI (pulsante accanto al provider).
- **diagnostica.cmd** — mostra CPU/RAM/GPU, dispositivi audio, modelli scaricati.
- **start-debug.cmd** — avvia con console visibile (per diagnostica).

## Uso

1. **Sorgente**, due modalità:
   - *Periferica di input*: il dispositivo d'ingresso (es. *CABLE Output (VB-Audio Virtual Cable)*,
     la stessa che usa ShareX). Se presente viene selezionato da solo.
   - *Audio di sistema (loopback)*: trascrive direttamente ciò che il PC riproduce tramite
     **WASAPI loopback** (solo Windows) — non serve installare la virtual cable.
     Viene usata l'uscita selezionata (di default quella predefinita di Windows).
2. **Motore**: `CPU` o `GPU`. Se una GPU CUDA è utilizzabile viene scelta automaticamente;
   altrimenti resta CPU (`int8` su CPU, `float16` su GPU). La scelta vale anche per il
   motore di traduzione locale: su GPU usa `int8_float16`/`float16`, e se la GPU non è
   utilizzabile ripiega da sola sulla CPU (in quel caso condivide la VRAM con Whisper).
3. **Modello**: `tiny`, `base`, `small`, `medium`, `large-v3`, `large-v3-turbo`.
   Al primo avvio viene scelto in base all'hardware: `large-v3-turbo` su GPU con ≥4 GB di
   VRAM, `medium` su CPU con ≥8 core fisici e ≥7.5 GB di RAM, `small` altrimenti.
   Poi resta memorizzata la scelta.
4. **Traduzione** (opzionale, vedi sotto): *Nessuna*, *Locale (NLLB)* o *DeepL*, con lingua
   di destinazione. La traduzione appare sotto ogni frase.
5. **Avvia**. La trascrizione appare man mano che si parla; `Copia` e `Salva` esportano il testo.
   `Esporta…` salva la **sessione corrente con i tempi** in `SRT`, `WebVTT` o testo con
   timestamp (vedi sotto). Ogni sessione viene comunque salvata in `transcripts/`.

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
- Setup su un PC con GPU: `setup.cmd` scarica `large-v3-turbo` (o `small` se la VRAM è
  <4 GB) e le librerie CUDA.
  Per un altro modello: `setup.cmd -Model medium` (o `tiny`, `base`, `small`, `large-v3`, `auto`).

## Portabilità

L'intera cartella funziona su altri PC Windows 10/11 64-bit (anche senza AVX).
Su ogni nuova macchina: esegui `setup.cmd` (e `diagnostica.cmd` per verificare GPU/audio).

## Build e clean

- **build.cmd** — controlla la sintassi e crea `dist\noscribe-live-<data>.zip` con sorgenti
  e script; sul PC di destinazione si esegue `setup.cmd`. Se `runtime\` manca, scarica
  automaticamente il necessario eseguendo `setup.ps1`.
- **build.cmd -Full** — include anche `runtime\` e `models\`: pacchetto autonomo, più grande
  (scarica da solo runtime e modelli se assenti).
- **clean.cmd** — rimuove `__pycache__`, log, `config.json` e `dist\`.

## Risoluzione problemi

- *Nessuna periferica di input*: attiva la virtual cable (VB-Audio CABLE / VoiceMeeter) e premi **Ricarica**,
  oppure passa a *Audio di sistema (loopback)*.
- *Loopback senza uscite*: verifica che Windows abbia un dispositivo di riproduzione attivo
  (`diagnostica.cmd` mostra le uscite rilevate).
- *GPU non rilevata*: aggiorna il driver NVIDIA e lancia `setup.cmd` (oppure `setup.cmd -Cuda`).
- *L'avvio fallisce*: controlla `logs/app.log` e `logs/crash.log`.
- *«modello mancante»* per la traduzione locale: premi **Scarica** accanto al provider
  (oppure `setup.cmd -TranslateLocal` per installazioni automatizzate).
