"""Profilo automatico: dal primo pezzo di audio capisce come tagliare i blocchi.

Le misure del 2026-12-04 (devtest/live_vs_file.py) mostrano che la qualita' live
dipende dal tetto dei blocchi: su un brano cantato il tetto a 4 s taglia 42
blocchi su 48 a meta' frase (66,5% di sovrapposizione col percorso file) mentre
6-8 s salgono al 71-84%. Su parlato con pause il tetto non si usa quasi mai,
perche' chiude la pausa. Questo modulo misura il flusso dell'audio e propone i
valori giusti; la prova col motore (trial) conferma il tetto e lo muove solo
se un candidato lo batte per un margine vero, non per poche parole.
"""

import logging

import numpy as np

import streaming as streaming_mod

log = logging.getLogger("preanalysis")

SR = 16000
FRAME = 320          # 20 ms a 16 kHz
WINDOW_S = 12.0      # finestra del profilo acustico
# la prova col motore vuole piu' audio del profilo: la finestra deve contenere
# almeno MIN_BLOCKS blocchi del tetto piu' largo in lista, altrimenti quel tetto
# viene scartato e il confronto non si fa
TRIAL_S = 36.0
MIN_BLOCKS = 3   # sotto questi blocchi per tetto il confronto non ha valore
# il parlato resta sul tetto dell'utente: qui si decide fra i tetti che sulle prove
# hanno battuto il 4 s (6 s = 84%, 8 s = 71% su Essence), ma il 4 resta in lista
# perche' e' li' che il profilo acustico sbaglia se scambia un talk show per musica.
# Il 12 s entra dopo la misura su Nekron (cantato denso, brano intero, senza
# prompt): 4s 30,6% - 6s 40,3% - 8s 37,4% - 12s 54,4% - 15s 42,1% - 20s 71,8%.
# Il 20 s e' il migliore ma la prova non puo' vederselo (36 s di finestra = 1
# blocco, servano MIN_BLOCKS 3) e sono 20 s di testo in ritardo: resta fuori.
CAPS = (4.0, 6.0, 8.0, 12.0)

# soglie del verdetto, misurate su parlato (JFK) e cantato (Essence):
# over4 = quota di voce dentro sequenze continue da >= 4 s
OVER4_CONTINUOUS = 20.0
BASS_MUSIC = 3.0
VOICED_SILENT = 5.0
GAP_KEEP = 25.0


def _frame_rms(x, step=FRAME):
    n = len(x) // step
    if n <= 0:
        return np.zeros(0, dtype=np.float64)
    return np.sqrt(np.mean(np.square(x[:n * step].reshape(n, step), dtype=np.float64), axis=1))


def _runs(mask, want):
    out = []
    i = 0
    n = len(mask)
    while i < n:
        if mask[i] != want:
            i += 1
            continue
        j = i
        while j < n and mask[j] == want:
            j += 1
        out.append(j - i)
        i = j
    return out


def _band(x, lo, hi, rate):
    ps = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    fr = np.fft.rfftfreq(len(x), 1.0 / rate)
    sel = (fr >= lo) & (fr < hi)
    total = float(ps.sum())
    return 100.0 * float(ps[sel].sum()) / total if total > 0 else 0.0


def features(x, sample_rate=16000):
    """Statistiche di flusso e spettro su un buffer mono, senza usare il motore."""
    x = np.asarray(x, dtype=np.float32)
    if len(x) < 2 * sample_rate:
        return {}
    step = max(1, int(0.02 * sample_rate))
    rms = _frame_rms(x, step)
    noise = float(np.median(np.sort(rms)[:max(1, len(rms) // 10)]))
    thr = max(0.0035, min(0.05, noise * 3.0))
    voiced = rms > thr
    run_v = [d * step / sample_rate for d in _runs(voiced, True)]
    run_s = [d * step / sample_rate for d in _runs(voiced, False)]
    total_v = sum(run_v)
    span = len(x) / sample_rate
    window = x[:min(len(x), 4 * sample_rate)]
    return {
        "span": span,
        "voiced": 100.0 * total_v / span,
        "gap_p50": float(np.median(run_s)) if run_s else 0.0,
        "gap_ok": 100.0 * sum(1 for d in run_s if d >= 0.4) / max(1, len(run_s)),
        "run_max": max(run_v) if run_v else 0.0,
        "over4": 100.0 * sum(d for d in run_v if d >= 4.0) / max(1e-9, total_v),
        "bass": _band(window, 60, 150, sample_rate),
        "high": _band(window, 6000, 8000, sample_rate),
        "rms": float(rms.mean()),
        "peak": float(np.max(np.abs(x))) if len(x) else 0.0,
    }


def cut_blocks(audio, cap_s, pause_s=0.4, sample_rate=16000):
    """Spezza come farebbe il Segmenter, per provare lo stesso taglio sul motore."""
    blocks = []

    def on_segment(chunk, _end_time):
        blocks.append(np.asarray(chunk, dtype=np.float32))

    seg = streaming_mod.Segmenter(on_segment, sample_rate=sample_rate, pause_s=pause_s,
                                  max_segment_s=cap_s)
    step = 1600
    for i in range(0, len(audio), step):
        seg.push(audio[i:i + step], (i + step) / sample_rate)
    seg.flush()
    return blocks


def verdict(feat):
    """Proposta acustica: profilo, tetto e pausa che il trial potra' solo confermare."""
    if not feat or feat["voiced"] < VOICED_SILENT:
        return {"profile": "silenzio", "segment_seconds": None, "pause_seconds": None,
                "music": False, "reason": "quasi nessuna voce nella finestra"}
    music = feat["bass"] >= BASS_MUSIC and feat["over4"] >= OVER4_CONTINUOUS
    continuous = feat["over4"] >= OVER4_CONTINUOUS
    if music:
        profile = "musica"
    elif continuous:
        profile = "continuo"
    else:
        profile = "parlato"
    # sul parlato il blocco lo chiude la pausa, quindi il tetto dell'utente resta
    # quello giusto: alzarlo sarebbe solo piu' latenza
    cap = 6.0 if continuous else None
    pause = 0.6 if feat["gap_ok"] < GAP_KEEP else 0.4
    return {"profile": profile, "segment_seconds": cap, "pause_seconds": pause,
            "music": music,
            "reason": "voce %.0f%%, %.0f%% della voce in sequenze da 4 s, "
                      "pause vere nel %.0f%% dei silenzi"
                      % (feat["voiced"], feat["over4"], feat["gap_ok"])}


class Probe:
    """Accumula WINDOW_S di blocchi dal vivo, poi dice che materiale arriva.

    Si nutre con gli stessi chunk che escono dal Segmenter, quindi non serve una
    cattura separata e non aggiunge latenza: il buffer continua a riempirsi fino a
    TRIAL_S perche' la prova col motore ha bisogno di piu' blocchi del profilo.
    """

    def __init__(self, sample_rate=16000, window_s=WINDOW_S, trial_s=TRIAL_S):
        self.sr = sample_rate
        self.window_s = window_s
        self.trial_s = trial_s
        self.win = int(window_s * sample_rate)
        self.need = int(trial_s * sample_rate)
        self.parts = []
        self.n = 0
        self.audio = None
        self.feat = {}

    @property
    def done(self):
        """True quando la finestra del profilo e' piena: il verdetto e' pronto."""
        return bool(self.feat)

    @property
    def trial_ready(self):
        return self.n >= self.need

    def push(self, block):
        """Riempe il buffer; True quando non serve piu' audio (prova eseguibile)."""
        if self.trial_ready:
            return True
        b = np.asarray(block, dtype=np.float32)
        if b.ndim > 1:
            b = b[:, 0]
        b = np.nan_to_num(b, copy=False)
        room = self.need - self.n
        if len(b) > room:
            b = b[:room]
        if not len(b):
            return self.trial_ready
        self.parts.append(b)
        self.n += len(b)
        if not self.feat and self.n >= self.win:
            self.feat = features(np.concatenate(self.parts)[:self.win], self.sr)
            log.info("profilo: finestra %.1fs, %s", self.window_s,
                     {k: round(v, 3) for k, v in self.feat.items()})
        if self.n >= self.need:
            self.audio = np.concatenate(self.parts)
        return self.trial_ready

    def verdict(self):
        return verdict(self.feat)


def trial(eng, audio, language, caps=CAPS, pause_s=0.4, trial_s=TRIAL_S,
          min_blocks=MIN_BLOCKS, prefer=None, margin=1.5):
    """Conferma col motore il tetto del profilo: lo cambia solo con un margine vero.

    Su 24 s i tetti 6 e 8 si distinguono per poche parole e la scelta secca ha
    gia' sbagliato: su Essence la prova ha porto 23 parole a 8 s contro 20 a 6 s,
    ma sulla sessione intera 8 s vale 70,6% e 6 s il 79-84%. Quindi il tetto del
    profilo resta finche' un candidato non lo batte per un blocco vuoto in meno o
    per un margin x le parole; solo allora vale la pena muoversi.
    Costa una trascrizione per tetto su trial_s secondi e si chiama solo quando il
    profilo acustico dice flusso continuo, perche' sul parlato il tetto non si usa.
    """
    audio = np.asarray(audio, dtype=np.float32)[:int(trial_s * SR)]
    scores = []
    for cap in caps:
        blocks = cut_blocks(audio, cap, pause_s=pause_s)
        empty = 0
        words = 0
        for b in blocks:
            try:
                text, _lang = eng.transcribe(b, language=language)
            except Exception:
                log.exception("trial fallito su blocco da %gs", cap)
                return None
            text = (text or "").strip()
            if len(text) < 3:
                empty += 1
            words += len(text.split())
        scores.append({"cap": cap, "blocks": len(blocks), "empty": empty, "words": words})
    scored = [s for s in scores if s["blocks"] >= min_blocks]
    if len(scored) < len(scores):
        # un tetto senza abbastanza blocchi non e' perso: e' solo che la finestra
        # non permette un confronto, e allora resta la proposta acustica
        log.info("trial scartato (%s): servano >=%d blocchi per tetto", scores, min_blocks)
        return None
    # a parita' di vuoti vince chi ha detto piu' parole, poi il tetto piu' corto:
    # costa meno in latenza ed e' il valore che il profilo acustico gia' propone
    best = min(scored, key=lambda s: (s["empty"], -s["words"], s["cap"]))
    pick = next((s for s in scored if s["cap"] == prefer), None)
    if pick is not None and pick is not best:
        if best["empty"] > pick["empty"] - 1 or best["words"] < margin * max(1, pick["words"]):
            log.info("trial tetti: %s -> tiene %gs (margine non sufficiente)", scores, prefer)
            return dict(pick, scores=scores, changed=False)
    log.info("trial tetti: %s -> scelgo %gs", scores, best["cap"])
    return dict(best, scores=scores, changed=best["cap"] != prefer)
