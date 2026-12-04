# -*- coding: utf-8 -*-
"""Quante frequenze perde davvero la voce che va al motore.

Tre misure, tutte nel dominio che Whisper usa (80 bande mel su 16 kHz):
  1. banda del motore      -> cosa il modello puo' vedere;
  2. input vs post-isolatore -> attenuazione per banda mel;
  3. resample 48k->16k -> quante aliasing finisce in banda.
In fondo, A/B di trascrizione (stesso file, con e senza isolamento).

Uso: ./runtime/python/python.exe devtest/band_audit.py [modello]
"""
import os
import sys
import time
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import resample as resample_mod     # noqa: E402
import engine as engine_mod        # noqa: E402
import voice_isolator as vi_mod    # noqa: E402

SAMPLE = os.path.join(ROOT, "devtest", "samples", "jfk.wav")


def load16(path):
    with wave.open(path) as wf:
        rate = wf.getframerate()
        x = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    if rate != 16000:
        x = resample_mod.resample(x, rate)
    return x


def domain():
    from faster_whisper.feature_extractor import FeatureExtractor
    fe = FeatureExtractor()
    fb = np.asarray(fe.mel_filters)                      # (80 bande, 201 bin)
    bins = np.fft.rfftfreq(n=fe.n_fft, d=1.0 / fe.sampling_rate)
    centers = bins[np.argmax(fb, axis=1)]
    print("== banda del motore ==")
    print("  sampling_rate=%d  n_fft=%d  hop=%d  bande mel=%d"
          % (fe.sampling_rate, fe.n_fft, fe.hop_length, fb.shape[0]))
    print("  bin FFT da %d a %d Hz | centro banda 1 = %d Hz, centro banda 80 = %d Hz"
          % (bins[0], bins[-1], centers[0], centers[-1]))
    print("  Nyquist = %d Hz: sopra il modello non ha ORECCHIE, %d/80 bande oltre 8 kHz"
          % (fe.sampling_rate // 2, int((centers > 8000).sum())))
    print("  bande con centro sopra 6 kHz: %d/80" % int((centers > 6000).sum()))
    return fe, centers


def isolate(x16):
    sep = vi_mod.VoiceIsolator()
    out = []
    block = 1600
    t0 = time.time()
    for i in range(0, len(x16), block):
        y = sep.process(x16[i:i + block])
        if len(y):
            out.append(np.asarray(y, dtype=np.float32))
    y = sep.flush()
    if y is not None and len(y):
        out.append(np.asarray(y, dtype=np.float32))
    dt = time.time() - t0
    out = np.concatenate(out) if out else np.zeros(0, dtype=np.float32)
    n = min(len(out), len(x16))
    print("== isolatore ==")
    print("  RTF=%.2f su %.1f s di audio, uscita %d campioni (%.1f s)"
          % (dt / (len(x16) / 16000.0), len(x16) / 16000.0, len(out), out.size / 16000.0))
    return out[:n], x16[:n]


def mel_compare(fe, a, b, centers):
    fa = fe(np.asarray(a, dtype=np.float32))          # (80, T) in log-mel
    fb_ = fe(np.asarray(b, dtype=np.float32))
    t = min(fa.shape[1], fb_.shape[1])
    fa, fb_ = fa[:, :t], fb_[:, :t]
    # delta in dB per banda, solo sulle cornici dove l'ingresso ha segnale
    act = fa > (fa.max() - 60.0)
    d = (fb_ - fa)[act]
    print("== voce vs voce isolata, nel dominio mel di Whisper (dB) ==")
    print("  livello medio log-mel: input %.2f -> isolato %.2f (%+.2f dB)"
          % (fa.mean(), fb_.mean(), fb_.mean() - fa.mean()))
    print("  mediana delta = %+.2f dB | p10 = %+.2f | p90 = %+.2f | max perdita = %+.2f"
          % (np.median(d), np.percentile(d, 10), np.percentile(d, 90), d.min()))
    per_band = (fb_.mean(axis=1) - fa.mean(axis=1))
    worst = np.argsort(per_band)[:8]
    print("  8 bande piu' attenuate: " + ", ".join(
        "%d Hz %+.1f dB" % (int(centers[i]), per_band[i]) for i in sorted(worst)))
    print("  bande con perdita > 3 dB: %d/80" % int((per_band < -3.0).sum()))
    return per_band


def aliasing():
    """Risposta reale del decimatore 48k->16k: attenuazione in banda e aliasing."""
    print("== resample 48k -> 16k (app/resample.py, usato da audio.py e wasapi.py) ==")
    sr, ref = 48000, 0.212          # RMS di un seno di ampiezza 0,3
    t = np.arange(sr) / float(sr)
    print("  ingresso   in uscita  livello   nota")
    for f in (1000.0, 2000.0, 3000.0, 4000.0, 5000.0, 5333.0, 6000.0, 7000.0,
              7900.0, 9000.0, 11000.0, 14000.0, 20000.0):
        x = (0.3 * np.sin(2 * np.pi * f * t)).astype(np.float32)
        y = resample_mod.resample(x, sr, 16000)
        db = 20 * np.log10(np.sqrt(np.mean(y ** 2)) / ref + 1e-12)
        fold = min(f % 16000, 16000 - (f % 16000))
        note = "in banda" if f <= 8000 else "si piega su %d Hz" % fold
        print("  %6.0f Hz  %8s  %+6.1f dB  %s"
              % (f, "%d Hz" % fold, db, note))
        if f == 5333.0:
        

def ab(x_raw, x_iso, model):
    print("== A/B trascrizione (modello %s) ==" % model)
    eng = engine_mod.Engine(model, device="cpu")
    for label, x in (("senza isolamento", x_raw), ("con isolamento", x_iso)):
        t0 = time.time()
        text, lang = eng.transcribe(x, language="en", vad_filter=False)
        print("  %-17s %.1fs  [%s] %s" % (label, time.time() - t0, lang, text))


if __name__ == "__main__":
    fe, centers = domain()
    x = load16(SAMPLE)
    x_iso, x_aligned = isolate(x)
    mel_compare(fe, x_aligned, x_iso, centers)
    aliasing()
    ab(x_aligned, x_iso, sys.argv[1] if len(sys.argv) > 1 else "tiny")
