"""Livellamento automatico: nessuna perdita di campioni, livello raggiunto,
silenzio non amplificato, uscita sempre sotto il tetto, coerenza streaming.
"""
import os
import sys

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))

import volume_level as vl  # noqa: E402


def rms(x):
    return float(np.sqrt(np.mean(np.asarray(x, dtype=np.float64) ** 2)))


def tono(seconds, freq, amp):
    t = np.arange(int(seconds * vl.SAMPLE_RATE)) / vl.SAMPLE_RATE
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


# --- 1. identita' di lunghezza e tipo (nessun campione perso o ritardato) ----
lvl = vl.VolumeLeveler()
x = tono(3.0, 220.0, 0.004)
y = lvl.process(x)
assert y.dtype == np.float32, y.dtype
assert len(y) == len(x), (len(y), len(x))
print("lunghezza: %d in -> %d out OK" % (len(x), len(y)))

for n in (1, 7, vl.FRAME - 1, vl.FRAME, vl.FRAME + 1, 12345):
    lvl = vl.VolumeLeveler()
    assert len(lvl.process(np.ones(n, dtype=np.float32))) == n, n
print("lunghezza conservata per ingressi irregolari OK")

# --- 2. segnale molto basso portato al target --------------------------------
lvl = vl.VolumeLeveler()
out = lvl.process(tono(4.0, 200.0, 0.02))
in_rms = rms(tono(4.0, 200.0, 0.02))
# regime: scartiamo l'attacco (RELEASE ~0,08 per frame da 20 ms -> ~0,6 s)
regime = rms(out[int(1.5 * vl.SAMPLE_RATE):])
assert in_rms < 0.03, in_rms
assert vl.TARGET_RMS * 0.6 <= regime <= vl.TARGET_RMS * 1.6, (in_rms, regime)
assert lvl.gain > 4.0, lvl.gain
print("basso: rms %.4f -> %.4f (gain %.2fx) OK" % (in_rms, regime, lvl.gain))

# --- 3. silenzio: il guadagno non sale ---------------------------------------
lvl = vl.VolumeLeveler()
silence = np.zeros(vl.SAMPLE_RATE * 3, dtype=np.float32)
out = lvl.process(silence)
assert np.all(out == 0.0), np.abs(out).max()
assert lvl.gain == 1.0, lvl.gain
print("silenzio: gain %.2fx invariato OK" % lvl.gain)

# --- 3b. microfono debolissimo (-73 dBFS): va alzato comunque -----------------
lvl = vl.VolumeLeveler()
weak = tono(3.0, 200.0, 0.0003)
out = lvl.process(weak)
assert rms(out) > rms(weak) * 8, (rms(weak), rms(out))
print("debolissimo: rms %.6f -> %.6f (gain %.1fx) OK" % (rms(weak), rms(out), lvl.gain))

# --- 4. segnale gia' forte: compresso e mai sopra il tetto -------------------
lvl = vl.VolumeLeveler()
hot = tono(4.0, 150.0, 0.85)
out = lvl.process(hot)
assert np.abs(out).max() <= vl.CEILING + 1e-6, np.abs(out).max()
assert rms(out) < rms(hot), (rms(hot), rms(out))
print("forte: rms %.3f -> %.3f, picco %.3f OK" % (rms(hot), rms(out), np.abs(out).max()))

# --- 5. divario dinamico: parlato piano e forte nello stesso flusso -----------
rng = np.random.default_rng(3)
carrier = np.sign(tono(3.0, 220.0, 1.0))
envelope = (0.6 + 0.4 * np.abs(rng.standard_normal(len(carrier)))).astype(np.float32)
piano = (0.006 * envelope * carrier).astype(np.float32)
forte = tono(3.0, 220.0, 0.45)
mix = np.concatenate([piano, np.zeros(vl.SAMPLE_RATE, dtype=np.float32), forte])
lvl = vl.VolumeLeveler()
out = lvl.process(mix)
r_piano = rms(out[: int(2.5 * vl.SAMPLE_RATE)])
r_forte = rms(out[int(4.5 * vl.SAMPLE_RATE):])
in_ratio = rms(piano) / rms(forte)
out_ratio = r_piano / r_forte
assert out_ratio > in_ratio * 3, (in_ratio, out_ratio)  # il divario si riduce molto
assert np.abs(out).max() <= vl.CEILING + 1e-6
print("divario dinamico: %.2fx in -> %.2fx out, picco %.3f OK"
      % (in_ratio, out_ratio, np.abs(out).max()))

# --- 6. coerenza streaming: chunk multipli di FRAME == blocco unico ---------
src = np.concatenate([tono(2.0, 180.0, 0.005), tono(2.0, 180.0, 0.30)]).astype(np.float32)
ref_lvl = vl.VolumeLeveler()
ref = ref_lvl.process(src)
stream = vl.VolumeLeveler()
parts = []
step = 25 * vl.FRAME  # 0,5 s
for i in range(0, len(src), step):
    parts.append(stream.process(src[i:i + step]))
got = np.concatenate(parts)
err = float(np.max(np.abs(got - ref)))
assert err < 1e-4, err
assert stream.gain_min >= vl.MIN_GAIN and stream.gain_max <= vl.MAX_GAIN, (
    stream.gain_min, stream.gain_max)
assert abs(stream.avg_gain() - ref_lvl.avg_gain()) < 1e-6, (
    stream.avg_gain(), ref_lvl.avg_gain())
print("streaming == blocco: err %.2e, gain range %.2f-%.2fx, medio %.2fx OK"
      % (err, stream.gain_min, stream.gain_max, stream.avg_gain()))

# --- 7. mai NaN/inf e guadagno entro i limiti --------------------------------
lvl = vl.VolumeLeveler()
for amp in (0.0, 1e-6, 0.002, 0.05, 0.9, 1.0, -0.9):
    out = lvl.process(tono(1.0, 100.0, amp))
    assert np.isfinite(out).all(), amp
    assert vl.MIN_GAIN - 1e-6 <= lvl.gain <= vl.MAX_GAIN + 1e-6, (amp, lvl.gain)
print("nessun NaN/inf, gain in [%.2f, %.2f] OK" % (vl.MIN_GAIN, vl.MAX_GAIN))

print("volume_level: tutti i test OK")
