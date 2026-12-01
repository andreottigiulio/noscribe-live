# noScribe Live

Trascrizione **in tempo reale** e completamente locale, con interfaccia minimale.
Il motore è lo stesso di [noScribe](https://github.com/kaixxx/noScribe): Whisper via
**faster-whisper / CTranslate2**, con modelli Whisper ufficiali.

## Avvio

- **start.cmd** — avvia l'app.
- **setup.cmd** — prima esecuzione su un nuovo PC: scarica il Python portatile (nessuna
  installazione di sistema), le dipendenze, il runtime Visual C++ e il modello adatto
  all'hardware. Se rileva una GPU NVIDIA installa anche CUDA/cuDNN (`-NoGpu` per escluderla).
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
   altrimenti resta CPU (`int8` su CPU, `float16` su GPU).
3. **Modello**: `tiny`, `base`, `small`, `medium`, `large-v3`, `large-v3-turbo`.
   Al primo avvio viene scelto in base all'hardware: `large-v3-turbo` su GPU con ≥4 GB di
   VRAM, `medium` su CPU con ≥8 core fisici e ≥7.5 GB di RAM, `small` altrimenti.
   Poi resta memorizzata la scelta.
4. **Avvia**. La trascrizione appare man mano che si parla; `Copia` e `Salva` esportano il testo.
   Ogni sessione viene comunque salvata in `transcripts/`.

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
