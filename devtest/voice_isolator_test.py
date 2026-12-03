"""Isolamento voce MDX-Net: roundtrip STFT/ISTFT, continuita' streaming,
qualita' (soppressione musica / retention voce) e RTF su CPU.
"""
import os
import sys
import time
import wave

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))

import voice_isolator as vi  # noqa: E402


def db(a, b):
    """Differenza RMS in dB tra due segnali della stessa lunghezza."""
    n = min(len(a), len(b))
    ra = np.sqrt(np.mean(a[:n] ** 2)) + 1e-12
    rb = np.sqrt(np.mean(b[:n] ** 2)) + 1e-12
    return 20 * np.log10(rb / ra)


# --- 1. roundtrip STFT/ISTFT su rumore limitato in banda --------------------
rng = np.random.default_rng(7)
x = rng.standard_normal(2 * vi.CHUNK).astype(np.float32)
# limita a 16 kHz per non perdere i bin oltre DIM_F (come UVR)
spec = np.fft.rfft(x)
freqs = np.fft.rfftfreq(len(x), 1 / vi.SR_MODEL)
spec[freqs > 16000] = 0
x = np.fft.irfft(spec).astype(np.float32)[:2 * vi.CHUNK]

w = vi._hann_periodic(vi.N_FFT)
s = vi._stft(np.stack([x, x]), w)
y = vi._istft(s, w)
err = y[0] - x[:vi.CHUNK]
# i primi campioni portano la distorsione del bordo del pad (come in UVR
# all'inizio del file): la ricostruzione esatta vale nell'interno
inner = err[8192:]
rel = np.sqrt(np.mean(inner ** 2)) / (np.sqrt(np.mean(x ** 2)) + 1e-12)
print(f"roundtrip stft/istft (interno): errore relativo {rel:.2e}")
assert rel < 1e-5, "roundtrip STFT/ISTFT troppo impreciso"

# --- 2. il modello produce la stessa uscite streamendo o in un blocco -------
with wave.open(os.path.join(ROOT, "devtest", "samples", "jfk.wav")) as r:
    speech = (np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16)
              .astype(np.float32) / 32768.0)
speech = np.tile(speech, 3)[:12 * vi.SAMPLE_RATE]  # 12 s

sep_a = vi.VoiceIsolator()
out_stream = sep_a.process(speech[:40000])
out_stream = np.concatenate([out_stream, sep_a.process(speech[40000:99000])])
out_stream = np.concatenate([out_stream, sep_a.process(speech[99000:])])
out_stream = np.concatenate([out_stream, sep_a.flush()])

sep_b = vi.VoiceIsolator()
out_once = sep_b.process(speech)
out_once = np.concatenate([out_once, sep_b.flush()])

n = min(len(out_stream), len(out_once))
print(f"lunghezze: stream {len(out_stream)}, blocco {len(out_once)} (ingresso {len(speech)})")
assert abs(len(out_stream) - len(speech)) < 200, "lunghezza stream errata"
assert abs(len(out_once) - len(speech)) < 200, "lunghezza blocco errato"
d = np.sqrt(np.mean((out_stream[:n] - out_once[:n]) ** 2))
rel = d / (np.sqrt(np.mean(out_once ** 2)) + 1e-12)
print(f"streaming vs blocco unico: errore relativo {rel:.2e}")
assert rel < 1e-6, "streaming non allineato al blocco unico"

# --- 3. qualita': musica sintetica sola vs voce sola -------------------------
def musica(sec):
    t = np.arange(int(sec * vi.SAMPLE_RATE)) / vi.SAMPLE_RATE
    m = 0.25 * np.sin(2 * np.pi * 220 * t) + 0.25 * np.sin(2 * np.pi * 277 * t)
    m += 0.25 * np.sin(2 * np.pi * 330 * t) + 0.2 * np.sin(2 * np.pi * 110 * t)
    ritmo = (np.sin(2 * np.pi * 2.0 * t) > 0.9).astype(np.float32)
    m += 0.3 * ritmo * rng.standard_normal(len(t)).astype(np.float32)
    return (0.4 * m / (np.sqrt(np.mean(m ** 2)) + 1e-12)).astype(np.float32)

mus = musica(12.0)
mix = (0.5 * speech[:len(mus)] / (np.sqrt(np.mean(speech ** 2)) + 1e-12)
       + mus).astype(np.float32)

sep_v = vi.VoiceIsolator()
out_v = np.concatenate([sep_v.process(speech[:len(mus)]), sep_v.flush()])
sep_m = vi.VoiceIsolator()
out_m = np.concatenate([sep_m.process(mus), sep_m.flush()])
sep_x = vi.VoiceIsolator()
out_x = np.concatenate([sep_x.process(mix), sep_x.flush()])

# retention voce: correlazione con l'uscita della voce sola
nv = min(len(out_v), len(out_x))
corr = np.corrcoef(out_v[:nv], out_x[:nv])[0, 1]
print(f"retention voce (correlazione mix vs voce sola): {corr:.3f}")
assert corr > 0.6, "la voce nel mix non e' preservata"

# soppressione musica: RMS in uscita dalla musica sola vs musica in ingresso
nm = min(len(out_m), len(mus))
supp = -db(mus[:nm], out_m[:nm])
print(f"soppressione musica sola: {supp:.1f} dB")
assert supp > 8.0, "la musica non viene sufficientemente rimossa"

# --- 4. RTF ------------------------------------------------------------------
print(f"RTF (tempo calcolo / durata audio) su CPU: {sep_x.rtf():.2f}x")

print("voice_isolator_test: OK")
