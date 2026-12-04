# -*- coding: utf-8 -*-
"""Qualita' del decimatore 48k/44,1k -> 16k (app/resample.py).

Uso: ./runtime/python/python.exe devtest/resample_test.py
"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

import resample as resample_mod  # noqa: E402

REF = 0.212          # RMS di un seno di ampiezza 0,3


def level(freq, src_sr, dst_sr=16000, seconds=1.0):
    t = np.arange(int(src_sr * seconds)) / float(src_sr)
    x = (0.3 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    y = resample_mod.resample(x, src_sr, dst_sr)
    return 20 * np.log10(float(np.sqrt(np.mean(y ** 2))) / REF + 1e-12)


def test_passband():
    for src in (48000, 44100):
        for f in (100, 500, 1000, 2000, 3000, 4000, 5000, 5333, 6000):
            db = level(f, src)
            assert db > -1.0, (src, f, db)
        assert level(7000, src) > -5.0, (src, 7000, level(7000, src))
        # il bug vecchio: la media mobile da 3 tap aveva il null proprio a 5,33 kHz
        assert level(5333, src) > -1.0, (src, "null a 5333 Hz", level(5333, src))
    print("OK banda passante piatta entro 1 dB fino a 6 kHz (%+0.1f dB a 7 kHz a 48k)"
          % level(7000, 48000))


def test_stopband():
    for src in (48000, 44100):
        for f in (9000, 11000, 14000, 20000, 23900):
            db = level(f, src)
            assert db < -35.0, (src, f, db)
    print("OK immagini sopra Nyquist almeno -35 dB (peggiore %.1f dB a 9 kHz)"
          % max(level(9000, 48000), level(9000, 44100)))


def test_a_blocchi():
    src = 48000
    rng = np.random.default_rng(7)
    x = np.convolve(rng.standard_normal(src * 3).astype(np.float32),
                    np.ones(8) / 8, mode="same")
    whole = resample_mod.resample(x, src)
    block = int(src * 0.1)
    chunks = [resample_mod.resample(x[i:i + block], src)
              for i in range(0, len(x) - block + 1, block)]
    stitched = np.concatenate(chunks)
    n = min(len(whole), len(stitched))
    dev = np.abs(whole[:n] - stitched[:n])
    peak = float(np.abs(whole).max())
    assert dev.max() < 0.15 * peak, (dev.max(), peak)
    assert dev.mean() < 0.01 * peak, (dev.mean(), peak)
    print("OK lavorazione a blocchi da 100 ms: scarto max %.1f dB sotto il picco"
          % (20 * np.log10(dev.max() / peak)))


def test_forma():
    y = resample_mod.resample(np.linspace(-1, 1, 4800, dtype=np.float32), 48000)
    assert len(y) == 1600 and y.dtype == np.float32 and not np.isnan(y).any()
    ones = resample_mod.resample(np.ones(4800, dtype=np.float32), 48000)
    assert np.allclose(ones, 1.0, atol=1e-3), float(np.abs(ones - 1.0).max())
    assert len(resample_mod.resample(np.ones(100, dtype=np.float32), 16000)) == 100
    assert len(resample_mod.resample(np.zeros(0, dtype=np.float32), 48000)) == 0
    assert len(resample_mod.resample(np.ones(48, dtype=np.float32), 48000)) == 16
    print("OK forma: 4800->1600 float32, DC unitaria, 0 e 1 campione gestiti")


def test_costo():
    x = (0.3 * np.sin(2 * np.pi * 1000 * np.arange(4800) / 48000.0)).astype(np.float32)
    resample_mod.resample(x, 48000)          # kernel in cache
    times = []
    for _ in range(200):
        t0 = time.perf_counter()
        resample_mod.resample(x, 48000)
        times.append((time.perf_counter() - t0) * 1000.0)
    med = sorted(times)[len(times) // 2]
    assert med < 1.0, med                    # 100 ms di audio: un core e' al 10%
    print("OK costo: %.3f ms per blocco da 100 ms a 48 kHz (%.2f%% di un core)"
          % (med, med / 100.0 * 100.0))


if __name__ == "__main__":
    test_passband()
    test_stopband()
    test_a_blocchi()
    test_forma()
    test_costo()
    print("resample_test: tutti i test OK")
