"""Decimazione con FIR passa-basso applicata PRIMA del ricampionamento.

Prima si interpolava e poi si passava una media mobile da src/dst tap: cosi' il
primo null cade a fs_dest / k (5,33 kHz uscendo da 16 kHz), dentro la banda che
Whisper usa, e le frequenze sopra Nyquist arrivano alle immagini quasi intatte.
Il passa-basso qui e' disegnato sulla frequenza di destinazione (cutoff
0,45 * dst_sr): la banda utile resta piatta e cio' che potrebbe ripiegarsi arriva
a ~-40 dB. Filtro allineato (non causale) come il codice che sostituisce, quindi
non aggiunge latenza; lavora a blocchi e replica i bordi, per cui il ringing sta
dentro il blocco e non attraversa i confini.
"""
import numpy as np

TARGET_RATE = 16000
TAPS = 96

_kernels = {}


def kernel(src_sr, dst_sr, taps=TAPS):
    """Sinc finestrata Hann, cutoff 0,45 * min(src, dst), guadagno DC = 1."""
    key = (int(src_sr), int(dst_sr), int(taps))
    h = _kernels.get(key)
    if h is None:
        n = int(taps) if int(taps) % 2 == 0 else int(taps) + 1
        cutoff = 0.45 * min(float(src_sr), float(dst_sr))
        t = np.arange(n) - (n - 1) / 2.0
        h = 2 * cutoff / src_sr * np.sinc(2 * cutoff / src_sr * t) * np.hanning(n)
        h = (h / float(h.sum())).astype(np.float32)
        _kernels[key] = h
    return h


def lowpass(samples, src_sr, dst_sr=TARGET_RATE):
    """Passa-basso anti-alias: rate e lunghezza invariati, bordi replicati."""
    samples = np.asarray(samples, dtype=np.float32)
    h = kernel(src_sr, dst_sr)
    m = len(h) - 1
    ext = np.concatenate((np.repeat(samples[:1], m), samples,
                          np.repeat(samples[-1:], m)))
    full = np.convolve(ext, h)
    start = m + (len(h) - 1) // 2
    return np.ascontiguousarray(full[start:start + len(samples)], dtype=np.float32)


def resample(samples, src_sr, dst_sr=TARGET_RATE):
    """(mono float32 @ src_sr) -> (mono float32 @ dst_sr) con anti-alias."""
    samples = np.asarray(samples, dtype=np.float32)
    n = len(samples)
    if src_sr == dst_sr or n == 0:
        return samples
    if src_sr > dst_sr:
        samples = lowpass(samples, src_sr, dst_sr)
    n_out = max(1, int(round(n * dst_sr / float(src_sr))))
    x_old = np.linspace(0.0, 1.0, num=n, endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    return np.interp(x_new, x_old, samples).astype(np.float32)
