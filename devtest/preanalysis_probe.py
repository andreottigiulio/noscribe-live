# -*- coding: utf-8 -*-
"""Feature audio economici per capire che tipo di materiale sta arrivando.

Niente motore: solo numpy su 16 kHz, cosi' si puo' eseguire anche prima che il
modello sia carico. Scopo: vedere se parlato, musica e silenzio si separano da
soli e quanto costa misurarli.

Uso: ./runtime/python/python.exe devtest/preanalysis_probe.py <file> [altri file...]
"""
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import media as media_mod  # noqa: E402
import streaming as streaming_mod  # noqa: E402

SR = 16000
FRAME = 320  # 20 ms
HOP = 320


def frames_rms(x):
    n = len(x) // FRAME
    if n <= 0:
        return np.zeros(0, dtype=np.float64)
    return np.sqrt(np.mean(np.square(x[:n * FRAME].reshape(n, FRAME), dtype=np.float64), axis=1))


def runs(mask):
    """Lunghezze (in frame) delle sequenze contigue True."""
    out = []
    i = 0
    n = len(mask)
    while i < n:
        if not mask[i]:
            i += 1
            continue
        j = i
        while j < n and mask[j]:
            j += 1
        out.append((i, j - i))
        i = j
    return out


def band_energy(x, lo, hi):
    ps = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
    fr = np.fft.rfftfreq(len(x), 1.0 / SR)
    sel = (fr >= lo) & (fr < hi)
    total = float(ps.sum())
    return float(ps[sel].sum()) / total if total > 0 else 0.0


def envelope_periodicity(rms):
    """Quanto e' regolare il ritmo: autocorrelazione dell'inviluppo 0,25-2 s."""
    if len(rms) < 100:
        return 0.0
    e = rms - rms.mean()
    ac = np.correlate(e, e, mode="full")[len(e) - 1:]
    ac = ac / ac[0] if ac[0] > 0 else ac
    lo, hi = int(0.25 * SR / HOP), int(2.0 * SR / HOP)
    window = ac[lo:hi]
    return float(window.max()) if len(window) else 0.0


def features(x):
    x = np.asarray(x, dtype=np.float32)
    rms = frames_rms(x)
    if len(rms) == 0:
        return {}
    # soglia come nel Segmenter: rumore stimato dai frame piu' quieti
    noise = float(np.median(np.sort(rms)[:max(1, len(rms) // 10)]))
    thr = max(0.0035, min(0.05, noise * 3.0))
    voiced = rms > thr
    voiced_f = runs(voiced)
    silent_f = runs(~voiced)
    dur_v = [d * HOP / SR for _, d in voiced_f]
    dur_s = [d * HOP / SR for _, d in silent_f]
    total_voiced = sum(dur_v)
    over4 = sum(d for d in dur_v if d >= 4.0)
    window = x[:min(len(x), 4 * SR)]
    # il Segmenter con il tetto a 4 s dice quanti blocchi verrebbero tagliati
    # in corso d'opera: e' la misura diretta del problema
    emitted = []
    seg = streaming_mod.Segmenter(lambda a, t: emitted.append(len(a) / SR),
                                  sample_rate=SR, pause_s=0.4, max_segment_s=4.0)
    t0 = time.time()
    for i in range(0, len(x) - SR, FRAME):
        seg.push(x[i:i + FRAME], (i + FRAME) / SR)
    seg.flush()
    cut_cost = time.time() - t0
    hard = sum(1 for d in emitted if d >= 3.95)
    peak = float(np.max(np.abs(x))) if len(x) else 0.0
    return {
        "durata": len(x) / SR,
        "voiced%": 100.0 * total_voiced / (len(x) / SR),
        "gap_p50": float(np.median(dur_s)) if dur_s else 0.0,
        "gap_ge0.4%": 100.0 * sum(1 for d in dur_s if d >= 0.4) / max(1, len(dur_s)),
        "run_med": float(np.median(dur_v)) if dur_v else 0.0,
        "run_max": max(dur_v) if dur_v else 0.0,
        "over4%": 100.0 * over4 / max(1e-9, total_voiced),
        "cap4": "%d/%d" % (hard, len(emitted)),
        "ritmo": envelope_periodicity(rms),
        "bass%": 100.0 * band_energy(window, 60, 150),
        "alt%": 100.0 * band_energy(window, 6000, 8000),
        "rms": float(rms.mean()),
        "peak": peak,
        "costo": cut_cost,
    }


def main(paths):
    print("%-28s %6s %6s %6s %6s %6s %6s %6s %8s %6s %6s %6s" % (
        "file", "dur", "voic%", "gap50", "gap.4%", "run50", "runmax", "o4%",
        "cap4", "ritmo", "bass%", "alt%"))
    for p in paths:
        t0 = time.time()
        audio, _total = media_mod.decode_media(p)
        x = np.asarray(audio[:int(30.0 * SR)], dtype=np.float32)
        dec = time.time() - t0
        f = features(x)
        if not f:
            print("%-28s vuoto" % os.path.basename(p)[:28])
            continue
        print("%-28s %6.1f %6.1f %6.2f %6.1f %6.2f %6.2f %6.1f %8s %6.2f %6.1f %6.1f" % (
            os.path.basename(p)[:28], f["durata"], f["voiced%"], f["gap_p50"],
            f["gap_ge0.4%"], f["run_med"], f["run_max"], f["over4%"],
            f["cap4"], f["ritmo"], f["bass%"], f["alt%"]))
        print("    rms %.4f peak %.2f | decode %.2fs feature %.2fs" % (
            f["rms"], f["peak"], dec, f["costo"]))


if __name__ == "__main__":
    main(sys.argv[1:])
