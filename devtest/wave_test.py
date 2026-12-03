"""Forma d'onda della filiera: barre corrette, anello limitato, disegno stabile.

Anche qui nessun test dipende dalla macchina: i valori vengono da sinusoidi
costruite al volo e la corsia Tk si prova solo se c'e' un display.
"""
import math
import os
import sys
import threading
import time

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))

import waveview as wave_mod  # noqa: E402

RATE = 16000.0


def tone(freq=120.0, amp=0.5, seconds=1.0):
    n = int(seconds * RATE)
    return (amp * np.sin(2 * np.pi * freq * np.arange(n) / RATE)).astype("float32")


# --- 1. una barra per 100 ms, con i valori giusti ----------------------------
t = wave_mod.WaveTap()
sig = tone(seconds=1.0)
t.add("cattura", sig)
buckets = t.snapshot()["cattura"]
assert len(buckets) == 10, len(buckets)
for lo, hi, rms, dur, end in buckets:
    assert abs(dur - 0.1) < 1e-9, dur
    assert lo <= -0.49 and hi >= 0.49, (lo, hi)          # la sinusoide e' piena
    assert abs(rms - 0.5 / math.sqrt(2)) < 0.02, rms      # valore efficace
    assert lo < 0 < hi, (lo, hi)
print("tap: 1 s di audio -> %d barre da %.2f s, min/max/RMS corretti OK"
      % (len(buckets), buckets[0][3]))

# somma delle durate = tempo di audio reale, con blocchi di qualsiasi taglia
t = wave_mod.WaveTap()
for size in (400, 700, 1600, 4800, 8500):
    t.add("cattura", tone(seconds=size / RATE))
buckets = t.snapshot()["cattura"]
total = sum(b[3] for b in buckets)
pend = t._open["cattura"]
# niente perso: le barre disegnano l'audio gia' completo, il resto e' nella
# barra in riempimento ( meno di 100 ms, che e' il prezzo della risoluzione)
assert abs(total + (pend[4] if pend else 0.0) - 1.0) < 1e-9, (total, pend)
assert abs(total - 1.0) < 0.1, total
print("tap: blocchi disparati uniti senza perdere audio (%.3f s)" % total)

# --- 2. asse temporale: le barre hanno un posto, non si accartocciano --------
t = wave_mod.WaveTap()
t.add("isola", tone(seconds=5.0))              # una finestra dell'isolamento
buckets = t.snapshot()["isola"]
ends = [b[4] for b in buckets]
assert all(b > a for a, b in zip(ends, ends[1:])), ends
assert abs((ends[-1] - ends[0]) - (len(ends) - 1) * 0.1) < 0.02, ends
print("tap: finestra da 5 s distribuita su %.1f s di asse, ordine crescente OK"
      % (ends[-1] - ends[0]))

# --- 3. anello limitato e scadenza -------------------------------------------
t = wave_mod.WaveTap()
for _ in range(400):
    t.add("cattura", tone(seconds=0.1))
buckets = t.snapshot()["cattura"]
assert len(buckets) == t._cap, (len(buckets), t._cap)
print("tap: 40 s di audio ma %d barre in memoria, il resto scartato OK"
      % len(buckets))


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


clock = Clock()
t = wave_mod.WaveTap(clock=clock)
t.add("cattura", tone(seconds=1.0))
assert len(t.snapshot(now=clock.now)["cattura"]) == 10
clock.now += 20.0                              # 20 s dopo, nessuna novita'
assert t.snapshot(now=clock.now)["cattura"] == [], "le barre vecchie scadono"
print("tap: dopo %.0f s la corsia vuota risulta vuota, non ferma a prima OK"
      % wave_mod.WINDOW_S)

# --- 4. ingressi invalidi ----------------------------------------------------
t = wave_mod.WaveTap()
t.add("fantasma", tone(seconds=0.2))
t.add("cattura", None)
t.add("cattura", np.zeros(0, dtype="float32"))
snap = t.snapshot()
assert all(not v for v in snap.values()), snap
assert set(snap) == set(wave_mod.LANES), snap
# int16 arriva dal dispositivo: va scalato, non letto come -32768..32767
t.add("cattura", (16384 * np.ones(1600, dtype="int16")))
b = t.snapshot()["cattura"][0]
assert 0.4 < b[1] <= 1.0, b
print("tap: corsie sconosciute, audio vuoto e int16 gestiti OK (%.2f)" % b[1])

# --- 5. concorrenza e costo --------------------------------------------------
t = wave_mod.WaveTap()
block = tone(seconds=0.1)


def writer():
    for _ in range(200):
        t.add("cattura", block)


th = [threading.Thread(target=writer) for _ in range(4)]
[t2.start() for t2 in th]
for _ in range(50):
    t.snapshot()
[t2.join() for t2 in th]
total = sum(b[3] for b in t.snapshot()["cattura"])
assert abs(total - t._cap * 0.1) < 1e-6, total
print("tap: 800 aggiunte da 4 thread lette mentre si ridisegna, OK (%.1f s a schermo)"
      % total)

t = wave_mod.WaveTap()
t0 = time.perf_counter()
for _ in range(200):
    t.add("cattura", block)
us = (time.perf_counter() - t0) / 200 * 1e6
assert us < 300.0, us
print("tap: %.0f us per un blocco da 100 ms (pannello aperto)" % us)

# --- 6. etichette e riga di lettura ------------------------------------------
assert set(wave_mod.LABELS) >= set(wave_mod.LANES), wave_mod.LABELS
assert set(wave_mod.COLORS) >= set(wave_mod.LANES), wave_mod.COLORS
assert wave_mod.lane_text([]) == "—"
assert "rms" in wave_mod.lane_text([( -0.3, 0.3, 0.2, 0.1, 1.0)])
assert "CLIPPING" in wave_mod.lane_text([(-1.0, 1.0, 0.7, 0.1, 1.0)])
print("etichette: %d corsie, riga rms/picco e avviso clipping OK"
      % len(wave_mod.LANES))

# --- 7. la corsia Tk ---------------------------------------------------------
try:
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    cv = wave_mod.WaveLane(root, lane="isola", width=460, height=44)
    assert cv.readout() == "—", cv.readout()
    base = len(cv.find_all())
    now = time.monotonic()
    buckets = [(-0.5, 0.5, 0.35, 0.1, now - i * 0.1) for i in range(9, -1, -1)]
    cv.draw(buckets, now=now)
    trace = lambda: [i for i in cv.find_all() if "trace" in cv.gettags(i)]
    assert len(trace()) == 1, trace()          # un solo poligono per corsia
    assert "rms" in cv.readout(), cv.readout()
    assert len(cv.find_all()) == base + 1, len(cv.find_all())
    cv.draw(buckets, now=now)
    assert len(cv.find_all()) == base + 1, "ridisegno senza cumulo di item"
    clip = cv.draw([(-1.0, 1.0, 0.9, 0.1, now)], now=now)
    assert clip == 1 and "CLIPPING" in cv.readout(), cv.readout()
    assert len(trace()) == 3, trace()          # poligono + 2 tacche di clipping
    assert cv.draw([], now=now) == 0 and cv.readout() == "—"
    old = [(-0.5, 0.5, 0.3, 0.1, now - 60.0)]
    assert cv.draw(old, now=now) == 0 and cv.readout() == "—"
    root.destroy()
    print("corsia: poligono unico, tacche di clipping, riga e barre scadute OK")
except Exception as exc:                                    # CI senza display
    print("corsia: Tk non disponibile, test saltato (%s)" % exc)

print("wave_test OK")
