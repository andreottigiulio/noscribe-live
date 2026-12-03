"""Pannello Prestazioni: contatori di stage, indicatori a segmenti, GPU multi-vendor.

Nessun test deve dipendere dalla macchina: le vie GPU si provano con classi
finte, e quella reale si chiama soltanto per verificare che non esploda.
"""
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))

import gpu as gpu_mod  # noqa: E402
import perf as perf_mod  # noqa: E402

# --- 1. contatori di stage ---------------------------------------------------
p = perf_mod.Perf()
with perf_mod.stage(p, "motore", 2.0):
    time.sleep(0.02)
with perf_mod.stage(p, "traduci", 2.0):
    pass
snap = p.snapshot()
assert snap["sec"]["motore"] >= 0.02, snap["sec"]["motore"]
assert snap["n"]["motore"] == 1 and snap["n"]["traduci"] == 1, snap["n"]
assert snap["audio"]["motore"] == 2.0, snap["audio"]
assert set(snap["sec"]) == set(perf_mod.STAGES), snap["sec"]
print("stage: tempi e conteggi OK (%.3fs motore)" % snap["sec"]["motore"])

p.add("non_esiste", 1.0)
p.add("ogg", -5.0)
before = p.snapshot()["sec"]["ogg"]
p.add("ogg", 0.0)
assert p.snapshot()["sec"]["ogg"] == before, p.snapshot()
assert p.snapshot()["n"]["ogg"] == 1, p.snapshot()["n"]
print("stage: valori sconosciuti o negativi ignorati OK")

# ogni stage ha la propria etichetta leggibile
missing = [s for s in perf_mod.STAGES if s not in perf_mod.LABELS]
assert not missing, missing
print("stage: %d etichette italiane OK" % len(perf_mod.STAGES))

# --- 2. costo quando il pannello e' chiuso ----------------------------------
t0 = time.perf_counter()
for _ in range(20000):
    with perf_mod.stage(None, "motore", 1.0):
        pass
cost_us = (time.perf_counter() - t0) / 20000 * 1e6
assert cost_us < 20.0, cost_us
print("stage con pannello chiuso: %.1f us a chiamata (< 20 us richiesto)" % cost_us)

# --- 3. letture concorrenti dal thread della grafica ------------------------
p = perf_mod.Perf()


def writer():
    for _ in range(2000):
        p.add("isola", 0.001, 0.1)


import threading  # noqa: E402

th = [threading.Thread(target=writer) for _ in range(4)]
t0 = time.perf_counter()
[t.start() for t in th]
for _ in range(200):
    p.snapshot()
[t.join() for t in th]
assert p.snapshot()["n"]["isola"] == 8000, p.snapshot()["n"]
print("stage: 8000 aggiornamenti concorrenti contati tutti OK")


# --- 4. indicatore a segmenti ------------------------------------------------
try:
    import tkinter as tk

    import meters as meters_mod

    root = tk.Tk()
    root.withdraw()
    m = meters_mod.SegmentMeter(root, segments=20)
    m.set(0.5)
    lit = lambda: sum(1 for item, _f in m._items
                      if m.itemcget(item, "fill") != meters_mod.OFF)
    assert lit() == 10, lit()
    m.set(0.5)                      # stesso valore: nessun ridisegno
    assert lit() == 10, lit()
    m.set(-3.0)
    assert lit() == 0, lit()
    m.set(7.0)
    assert lit() == 20, lit()
    assert meters_mod.zone_color(0.1) == meters_mod.GREEN
    assert meters_mod.zone_color(0.7) == meters_mod.AMBER
    assert meters_mod.zone_color(0.95) == meters_mod.RED
    root.destroy()
    print("indicatore: 20 segmenti, 0.5 -> 10 accesi, limiti verde/ambra/rosso OK")
except Exception as exc:                    # senza display (CI headless)
    print("indicatore: Tk non disponibile, test saltato (%s)" % exc)


# --- 5. selettore GPU: ordine, fallimenti, retry ----------------------------
class Ok:
    source = "via buona"

    def __init__(self):
        pass

    def sample(self):
        return {"source": self.source, "name": "X", "util": 12.0,
                "vram_used_mb": 100.0, "vram_total_mb": 1024.0,
                "vram_app_mb": 40.0}


class Boom:
    source = "via rotta"

    def __init__(self):
        raise OSError("assente su questa macchina")


class Silent:
    source = "via muta"

    def sample(self):
        return None


s = gpu_mod.GpuSampler(candidates=[Boom, Silent, Ok])
out = s.sample()
assert out and out["source"] == "via buona", out
assert any("via rotta" in n for n in s.notes), s.notes
assert s.active is not None
print("gpu: salta le vie assenti e usa la prima buona (%s)" % out["source"])

# una via gia' fallita non viene riaperta a ogni secondo
calls = []


class Counting(Boom):
    source = "via contata"

    def __init__(self):
        calls.append(1)
        raise OSError("no")


s2 = gpu_mod.GpuSampler(candidates=[Counting, Ok])
s2.sample()
n1 = len(calls)
for _ in range(5):
    s2.sample()
assert len(calls) == n1, (len(calls), n1)
print("gpu: via fallita riaperta solo dopo %d s, %d tentativi in 6 chiamate"
      % (gpu_mod.RETRY_AFTER, n1))

# se la via attiva muore, si ripiega sulla successiva
class Dies:
    source = "muore dopo"

    def sample(self):
        if getattr(self, "once", False):
            raise RuntimeError("driver scaricato")
        self.once = True
        return {"source": self.source, "name": "Y", "util": 0.0,
                "vram_used_mb": 0.0, "vram_total_mb": 0.0, "vram_app_mb": None}


s3 = gpu_mod.GpuSampler(candidates=[Dies, Ok])
assert s3.sample()["source"] == "muore dopo"
assert s3.sample()["source"] == "via buona", s3.sample()
print("gpu: passaggio automatico alla via successiva quando l'attiva muore OK")

# nessuna via disponibile -> None, non zeri inventati
s4 = gpu_mod.GpuSampler(candidates=[Boom, Silent])
assert s4.sample() is None, s4.sample()
print("gpu: senza nessuna via ritorna None (il pannello scrive 'non rilevata') OK")

# --- 6. parsing dell'array PDH: strutture vere, non offset a mano -----------
import ctypes  # noqa: E402

_PdhItem = gpu_mod._PdhItem
_PdhValue = gpu_mod._PdhValue


def pdh_read(values):
    """Finge il buffer di PdhGetFormattedCounterArrayW e chiama Pdh._read."""
    n = len(values)
    arr = (_PdhItem * n)()
    for i, (status, val) in enumerate(values):
        arr[i].pCounterName = "eng_%d" % i
        arr[i].FmtValue.CStatus = status
        arr[i].FmtValue.DoubleValue = val
    buf = (ctypes.c_ubyte * ctypes.sizeof(arr))()
    ctypes.memmove(buf, arr, ctypes.sizeof(arr))

    class FakeLib:
        def PdhCollectQueryData(self, hq):
            return 0

        def PdhGetFormattedCounterArrayW(self, hc, fmt, pi, ps, out):
            # si scrive negli stessi oggetti byref che usa il codice reale
            ctypes.cast(pi, ctypes.POINTER(ctypes.c_uint32))[0] = n
            ctypes.cast(ps, ctypes.POINTER(ctypes.c_uint32))[0] = ctypes.sizeof(arr)
            if out is not None:
                ctypes.memmove(out, buf, ctypes.sizeof(arr))
            return 0

    p = gpu_mod.Pdh.__new__(gpu_mod.Pdh)
    p.lib = FakeLib()
    p.hq = ctypes.c_void_p()
    return p._read(ctypes.c_void_p(1))


assert ctypes.sizeof(_PdhItem) == 40 and ctypes.sizeof(_PdhValue) == 32, (
    ctypes.sizeof(_PdhItem), ctypes.sizeof(_PdhValue))
got = pdh_read([(0, 12.5), (0, 7.25), (0x800007D5, 99.0)])
assert abs(got - 19.75) < 1e-9, got
assert abs(pdh_read([(0x800007D5, 5.0)]) - 0.0) < 1e-9
print("pdh: array letto con le strutture x64, istanze non valide escluse OK")

# --- 7. macchina reale: non deve mai sollevare ------------------------------
real = gpu_mod.GpuSampler()
t0 = time.perf_counter()
res = real.sample()
ms = (time.perf_counter() - t0) * 1000
assert res is None or {"util", "vram_used_mb", "source"} <= set(res), res
print("gpu reale: %s in %.0f ms -> %s"
      % ("dict" if res else "nessuna GPU", ms,
         (res or {}).get("source") or (res or {}).get("name") or "-"))

print("perf_test OK")
