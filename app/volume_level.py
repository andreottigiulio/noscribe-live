"""Livellamento automatico del parlato prima del motore (compressore + limiter).

Serve quando la sorgente arriva troppo bassa (microfono debole, loopback con
volume di Windows al minimo): Whisper riceve un livello costante invece del
volume originale. Lavora a frame di 20 ms, senza look-ahead e senza scarti:
ogni campione viene processato una sola volta e l'uscita ha la stessa lunghezza
dell'ingresso, quindi si puo' mettere in cascata dopo l'isolamento voce.

Il guadagno scende veloce (ATTACK) quando il parlato si avvicina alla soglia di
saturazione e risale lento (RELEASE) nei buchi tra le sillabe: cosi' il livello
resta stabile senza l'effetto "pompa" che invece ottieni aggiornandolo per
intero blocco. Sotto FLOOR_RMS (silenzio digitale) il guadagno viene congelato;
il rumore di fondo di un microfono debolissimo viene alzato al massimo di
MAX_GAIN, che e' anche il perche' del tetto: senza, si alzerebbe solo hissing.
"""
import logging

import numpy as np

SAMPLE_RATE = 16000
FRAME = 320            # 20 ms
TARGET_RMS = 0.10      # ~ -20 dBFS: comodo per il frontend di Whisper
MAX_GAIN = 12.0        # ~ +21,6 dB: oltre si amplificherebbe soprattutto il rumore
MIN_GAIN = 0.25        # ~ -12 dB
FLOOR_RMS = 0.00015    # ~ -76 dBFS: solo silenzio digitale, un microfono debole va alzato
CEILING = 0.95         # tetto del limiter: mai fuori [-1, 1]
ATTACK = 0.5           # discesa del guadagno
RELEASE = 0.08         # risalita del guadagno

log = logging.getLogger("volume_level")


def describe():
    return "target %.0f dBFS, guadagno fino a +%.0f dB" % (
        20 * np.log10(TARGET_RMS), 20 * np.log10(MAX_GAIN))


class VolumeLeveler:
    """Guadagno automatico streaming: process(mono 16k) -> mono 16k livellato."""

    def __init__(self):
        self.gain = 1.0
        self.samples = 0
        self.gain_sum = 0.0
        self.gain_min = 1.0
        self.gain_max = 1.0
        self.limited_frames = 0

    def avg_gain(self):
        return self.gain_sum / self.samples if self.samples else 1.0

    def _targets(self, rms):
        out = np.empty(len(rms), dtype=np.float64)
        g = self.gain
        for i, r in enumerate(rms):
            if r < FLOOR_RMS:
                target = g  # silenzio: non alzare il rumore di fondo
            else:
                target = min(MAX_GAIN, max(MIN_GAIN, TARGET_RMS / r))
            g += (ATTACK if target < g else RELEASE) * (target - g)
            out[i] = g
        self.gain = float(g)
        self.gain_min = min(self.gain_min, float(out.min()) if len(out) else self.gain_min)
        self.gain_max = max(self.gain_max, float(out.max()) if len(out) else self.gain_max)
        return out

    def process(self, x):
        x = np.asarray(x, dtype=np.float32)
        if not len(x):
            return x
        n = len(x)
        n_frames = (n + FRAME - 1) // FRAME
        pad = n_frames * FRAME - n
        frames = np.concatenate([x, np.zeros(pad, dtype=np.float32)]).reshape(n_frames, FRAME)
        abs_frames = np.abs(frames)
        counts = np.full(n_frames, float(FRAME))
        if pad:
            counts[-1] = FRAME - pad  # l'ultimo frame e' solo in parte reale
        rms = np.sqrt((abs_frames.astype(np.float64) ** 2).sum(axis=1) / counts)
        gains = self._targets(rms)
        self.gain_sum += float((gains * counts).sum())
        out = frames * gains[:, None].astype(np.float32)
        peak = np.abs(out).max(axis=1)
        over = peak > CEILING
        if over.any():
            out[over] *= (CEILING / peak[over])[:, None]
            self.limited_frames += int(over.sum())
        self.samples += n
        return np.ascontiguousarray(out.reshape(-1)[:n], dtype=np.float32)
