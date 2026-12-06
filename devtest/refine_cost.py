# -*- coding: utf-8 -*-
"""Quanto costa il passaggio che la rifinitura fa (transcribe_file) su un brano reale.

Misura il tempo di muro e di CPU della chiamata che l'app usa a sessione fermata, e
quante parole consegna, cosi' il README puo' dire un numero provato invece di una
promessa. Niente confronto live qui: quello sta in live_vs_file.py.

Uso: ./runtime/python/python.exe devtest/refine_cost.py <file> [durata_s]
"""
import os
import sys
import time

import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import engine as engine_mod  # noqa: E402
import media as media_mod  # noqa: E402

SR = 16000
path = sys.argv[1]
dur = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0

audio, total = media_mod.decode_media(path)
if dur:
    audio = audio[:int(dur * SR)]
total_s = len(audio) / SR
print("file:", os.path.basename(path), "| %.1f s a %d Hz" % (total_s, SR))

eng = engine_mod.Engine("small", "cpu")
print("engine:", eng.describe())
t0 = time.time()
c0 = time.process_time()
segs, detected = eng.transcribe_file(audio, language="auto", total_duration=total_s)
wall = time.time() - t0
cpu = time.process_time() - c0
rows = [(s, e, (t or "").strip()) for s, e, t in segs if (t or "").strip()]
words = sum(len(t.split()) for _s, _e, t in rows)
print("rifinitura: %d righe, %d parole, lingua %s" % (len(rows), words, detected))
print("tempo: %.1f s di muro, %.1f s di CPU (%.2f× realtime)"
      % (wall, cpu, wall / total_s))
print("primo: %s" % rows[0][2][:70] if rows else "nessun testo")
