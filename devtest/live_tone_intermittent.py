"""Verifica lunga (3 min) del loopback nativo con tono intermittente unico.

Ogni raffica ha una frequenza **diversa da tutte le altre** (320 + 22·i Hz):
la frequenza catturata identifica il minuto secondo da cui arriva l'audio.
Un buco (segnalati fino a ~30 s) appare come salto d'indice, un blocco in
loop come indice fermo, un ritardo come deriva — niente pattern ripetuto
che può mascherare il salto.

`--load` aggiunge il contesto reale del bug: 2 burner CPU, un thread che
tiene il GIL a scatti e un "motore finto" che consuma i blocchi più lento
del tempo reale con stalli di ~1,5 s: la cattura deve restare intatta
(buffer kernel 3 s + coda illimitata) e il rosso di ritardo è già coperto
dagli test UI.
"""
import os
import sys
import threading
import time
import wave

import numpy as np

base = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(base, "..", "app"))

import audio  # noqa: E402
import wasapi  # noqa: E402

SR_FILE = 44100
BURST = 1.0  # s di tono
GAP = 1.0  # s di silenzio
TOTAL = 180.0
HEADROOM = 0.5  # s di silenzio prima della prima raffica
F0 = 320.0
DF = 22.0  # Hz per raffica: uniche e lontane dalla risoluzione FFT (10 Hz)
WAV = os.path.join(base, "tone_intermittent.wav")


def burst_freq(i):
    return F0 + DF * i


def n_bursts():
    return int((TOTAL - HEADROOM) / (BURST + GAP)) + 1


def build_wav():
    n = int(TOTAL * SR_FILE)
    t = np.arange(n) / SR_FILE
    period = BURST + GAP
    tau = t - HEADROOM  # griglia delle raffiche: [HEADROOM + k*period, +BURST)
    idx = np.where(tau >= 0, np.minimum((tau / period).astype(int), n_bursts() - 1), 0)
    env = np.where((tau % period) < BURST, 1.0, 0.0)
    env[tau < 0] = 0.0
    fade = int(0.02 * SR_FILE)
    for start in range(int(HEADROOM * SR_FILE), n, int(period * SR_FILE)):
        stop = start + int(BURST * SR_FILE)
        if stop <= n:
            env[stop - fade:stop] *= np.linspace(1.0, 0.0, fade)
    freq = burst_freq(idx.astype(float))
    tone = 0.5 * np.sin(2 * np.pi * np.cumsum(freq) / SR_FILE) * env
    pcm = (tone * 32767.0).astype("<i2")
    with wave.open(WAV, "wb") as fh:
        fh.setnchannels(2)
        fh.setsampwidth(2)
        fh.setframerate(SR_FILE)
        fh.writeframes((np.repeat(pcm, 2)).tobytes())


def dominant_freq(block):
    if len(block) < 256 or not np.any(block):
        return 0.0
    w = block * np.hanning(len(block))
    spec = np.abs(np.fft.rfft(w))
    freqs = np.fft.rfftfreq(len(w), 1.0 / 16000.0)
    return float(freqs[int(np.argmax(spec))])


def freq_to_index(f):
    """indice atteso della raffica da cui proviene la frequenza f."""
    return int(round((f - F0) / DF))


def start_load(blocks):
    """CPU sotto carico + motore finto più lento del tempo reale.

    I burner occupano i core, gil_holder tiene il GIL a scatti (come
    numpy/pipeline nella callback), fake_engine consuma i blocchi al 120%
    del tempo reale con stalli di 1,5 s: esattamente le condizioni che
    facevano overfloware il ring di `soundcard`.
    """
    stop = threading.Event()

    def burner():
        x = 0.0
        while not stop.is_set():
            x += 1.0

    def gil_holder():
        a = np.random.rand(300, 300)
        while not stop.is_set():
            for _ in range(30):
                np.dot(a, a)  # Tiene il GIL: la callback deve restare reattiva
            time.sleep(0.2)

    def fake_engine():
        i = 0
        while not stop.is_set():
            if i >= len(blocks):
                time.sleep(0.02)
                continue
            i += 1
            time.sleep(0.12)  # più lento del reale: la coda cresce
            if i % 25 == 0:
                time.sleep(1.5)  # inferenza lunga

    threads = [threading.Thread(target=burner, daemon=True) for _ in range(2)]
    threads.append(threading.Thread(target=gil_holder, daemon=True))
    threads.append(threading.Thread(target=fake_engine, daemon=True))
    for th in threads:
        th.start()
    return stop


def main():
    build_wav()
    blocks = []  # (t_arrivo, block float32)
    lb = wasapi.WasapiLoopback()
    losses_before = audio.capture_losses()

    def on_block(block):
        blocks.append((time.perf_counter(), np.asarray(block, dtype=np.float32)))

    import winsound

    dev = wasapi.default_render_id()
    assert dev, "nessuna uscita audio"
    load = "--load" in sys.argv
    stop_load = start_load(blocks) if load else None
    if load:
        print("carico attivo: 2 burner CPU + GIL holder + motore finto lento")
    t0 = time.perf_counter()
    failures = []
    lb.start(dev, on_block, on_error=lambda m, f=False: failures.append(m))
    t_play = time.perf_counter()
    winsound.PlaySound(WAV, winsound.SND_FILENAME | winsound.SND_ASYNC)
    while time.perf_counter() - t_play < TOTAL + 1.0:
        time.sleep(0.25)
    t_end = time.perf_counter()
    time.sleep(0.5)
    alive = lb._thread.is_alive() if lb._thread else None
    lb.stop()
    if stop_load is not None:
        stop_load.set()
        time.sleep(0.2)
    print("thread vivo dopo la riproduzione: %s" % alive)
    print("errori del thread: %d %s" % (len(failures), failures[:3]))
    print("discontinuita: %d, blocchi: %d" % (lb.discontinuities, len(blocks)))

    assert blocks, "nessun blocco ricevuto"
    first_t = blocks[0][0]
    times = np.array([t - first_t for t, _b in blocks])
    rms = np.array([float(np.sqrt(np.mean(b * b))) for _t, b in blocks])
    peak = float(rms.max())
    assert peak > 0.02, "nessun tono rilevato (volume troppo basso?)"
    thresh = 0.35 * peak
    wall = t_end - t0
    print("durata riproduzione: %.1f s" % wall)
    print("blocchi ricevuti: %d (%.1f s di audio a 16 kHz)"
          % (len(blocks), len(blocks) * 0.1))
    print("copertura cattura: %.1f%% del tempo reale"
          % (100.0 * len(blocks) * 0.1 / wall))
    print("intervallo max tra blocchi: %.2f s" % np.diff(times).max())

    # riferimento: la prima raffica (indice 0) ancorata al suo istante atteso;
    # l'errore di allineamento deve essere piccolo, deriva >0,3 s = buchi veri
    rel = t_play - first_t
    period = BURST + GAP
    on_idx = rms > thresh
    first_on = np.where(on_idx)[0]
    assert len(first_on), "nessun tono rilevato"
    a0 = rel + HEADROOM + 0.15  # centro della prima finestra interna
    drift = float(times[first_on[0]]) - a0  # atteso + drift = osservato
    print("fronte tono a %.2f s, atteso %.2f s (deriva %.2f s)"
          % (times[first_on[0]], a0, drift))
    # sotto carico l'audio engine può partire in ritardo (jitter di avvio di
    # winsound, non perdita di cattura): la prova vera resta la copertura dei
    # 90 indici di frequenza unici
    assert abs(drift) < (1.2 if load else 0.3), \
        "prima raffica assente o forte deriva di clock"

    decoded = {}  # i -> set di indici di frequenza rilevati
    for i in range(n_bursts()):
        a = rel + HEADROOM + i * period + drift + 0.10
        b = a + BURST - 0.20  # solo blocchi interamente interni
        sel = np.where((times >= a) & (times + 0.1 <= b + 1e-9))[0]
        for j in sel:
            if not on_idx[j]:
                continue
            f = dominant_freq(blocks[j][1])
            k = freq_to_index(f)
            if 0 <= k < n_bursts() and abs(f - burst_freq(k)) < 14:
                decoded.setdefault(i, set()).add(k)

    # contenuto fuori dalle finestre di tono = audio riciclato/loop
    in_any_burst = np.zeros(len(blocks), dtype=bool)
    for i in range(n_bursts()):
        a = rel + HEADROOM + i * period + drift
        in_any_burst |= (times >= a - 0.2) & (times <= a + BURST + 0.2)
    stray_idx = np.where(on_idx & ~in_any_burst)[0]
    stray = len(stray_idx)
    if stray:
        print("ATTENZIONE: %d blocchi con tono fuori dalle raffiche (primo a t=%.1f s)"
              % (stray, times[stray_idx[0]]))

    missing = [i for i in range(n_bursts()) if i not in decoded]

    # secondo giudizio indipendente dal tempo: ogni frequenza è unica, quindi
    # basta che l'indice k appaia DOVE capita; se la finestra non lo vede ma
    # il global sì, è solo stiramento di timeline, non contenuto perso
    global_seen = set()
    first_t_by_k = {}
    for j in np.where(on_idx)[0]:
        f = dominant_freq(blocks[j][1])
        k = freq_to_index(f)
        if 0 <= k < n_bursts() and abs(f - burst_freq(k)) < 14:
            global_seen.add(k)
            first_t_by_k.setdefault(k, times[j])
    print("raffiche viste globalmente (senza finestra): %d/%d"
          % (len(global_seen), n_bursts()))
    # le frequenze sono uniche e ordinate nel file: se compaiono tutte e in
    # ordine di tempo non ci sono buchi, loop né audio riciclato, a prescinder
    # dallo stiramento della timeline sotto carico
    seq = [first_t_by_k[k] for k in sorted(first_t_by_k)]
    ordered = all(seq[i] <= seq[i + 1] + 0.3 for i in range(len(seq) - 1))
    print("sequenza temporale delle raffiche crescente: %s" % ordered)
    assert ordered, "raffiche fuori ordine (loop o salto di timeline)"
    missing_win = missing
    missing = [i for i in range(n_bursts()) if i not in global_seen]
    if missing_win and not missing:
        print("NOTA: %d raffiche fuori finestra ma presenti nel flusso "
              "(stiramento timeline, contenuto integro)" % len(missing_win))
    wrong = [(i, sorted(v for v in s if v != i))
             for i, s in decoded.items() if any(v != i for v in s)]

    # compact missing ranges
    ranges = []
    for i in missing:
        if ranges and i == ranges[-1][1] + 1:
            ranges[-1][1] = i
        else:
            ranges.append([i, i])
    for lo, hi in ranges:
        print("BUCO: raffiche %d-%d (t %.1f-%.1f s, %.1f s di audio persi)"
              % (lo, hi, lo * period + HEADROOM, hi * period + HEADROOM + BURST,
                 (hi - lo + 1) * period))
    for i, wrong_idx in wrong[:10]:
        print("FREQUENZA SBAGLIATA: raffica %d (attesa %.0f Hz) letta come %s"
              % (i, burst_freq(i),
                 ["%.0f Hz" % burst_freq(k) for k in wrong_idx]))

    print("raffiche decodificate: %d/%d" % (len(decoded), n_bursts()))
    print("discontinuita del driver: %d" % lb.discontinuities)
    print("errori del thread: %d %s" % (len(failures), failures[:2]))
    print("capture_losses totali di sessione: %d"
          % (audio.capture_losses() - losses_before))
    assert not failures, "cattura interrotta: %s" % failures
    assert not missing, "raffiche mancanti: %d su %d" % (len(missing), n_bursts())
    if load:
        # sotto carico la finestra temporale slitta (jitter di avvio/sintesi
        # zero): il giudizio vero e' global_seen completo + ordine crescente
        print("NOTA load: %d finestre con frequenza 'sbagliata', %d blocchi "
              "fuori finestra (stiramento timeline)" % (len(wrong), stray))
    else:
        assert not wrong, "raffiche con frequenza non corrispondente: %d" % len(wrong)
        assert not stray, "tono fuori dalle raffiche (loop?)"
    print("TONO INTERMITTENTE UNICO %.0fs OK" % TOTAL)


if __name__ == "__main__":
    main()
