"""Segmenter: blocks close on a configurable pause, else at the max size."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app")))

from streaming import Segmenter  # noqa: E402
from audio_diag import AudioDiag  # noqa: E402

SR = 16000
BLOCK = 1600


def run(audio, **kwargs):
    out = []

    def on_seg(a, _t):
        out.append((seg.last_time, len(a) / SR))

    diag = AudioDiag()
    seg = Segmenter(on_seg, sample_rate=SR, stats=diag, **kwargs)
    for i in range(0, len(audio) - BLOCK + 1, BLOCK):
        seg.push(audio[i:i + BLOCK], end_time=(i + BLOCK) / SR)
    seg.flush()
    snap = diag.snapshot()
    accounted = (snap["seg_out"] + snap["seg_drop_pre"]
                 + snap["seg_drop_tail"] + snap["seg_drop_short"])
    assert snap["seg_samples"] == accounted, (snap["seg_samples"], accounted)
    assert snap["seg_out"] == int(round(sum(d for _, d in out) * SR)), (snap, out)
    return out


def tone(seconds, amp=0.1, freq=220.0):
    t = np.arange(int(seconds * SR)) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def silence(seconds, amp=0.0005):
    rng = np.random.default_rng(1)
    return (rng.standard_normal(int(seconds * SR)) * amp).astype(np.float32)


cont = run(tone(10.0))
print("continuo:", [(round(t, 2), round(d, 2)) for t, d in cont])
assert len(cont) >= 2
assert max(d for _, d in cont) <= 4.2
assert sum(d for _, d in cont) >= 9.5
assert all(d >= 0.3 for _, d in cont)

bursts_audio = np.concatenate([
    silence(1.0),
    tone(1.2),
    silence(1.0),
    tone(0.6),
    silence(1.0),
])
out = run(bursts_audio)
print("interruzioni:", [(round(t, 2), round(d, 2)) for t, d in out])
assert len(out) >= 2
assert sum(d for _, d in out) >= 1.6
assert any(d >= 1.0 for _, d in out)

# a pause shorter than the configured one must NOT close the block
short = run(np.concatenate([
    tone(2.0), silence(0.2), tone(2.0), silence(0.6),
]), pause_s=0.4, max_segment_s=8.0)
print("pausa breve:", [(round(t, 2), round(d, 2)) for t, d in short])
assert len(short) == 1, short
assert short[0][1] >= 4.3, short

# longer pause option -> same audio, later emission
late = run(bursts_audio, pause_s=1.0)
print("pausa 1,0s:", [(round(t, 2), round(d, 2)) for t, d in late])
assert out and late
assert late[0][0] - out[0][0] >= 0.5, (out[0][0], late[0][0])

# no real pauses: cuts only at the max, not on small energy dips
parts = []
for i in range(10):
    parts.append(tone(0.45, amp=0.1))
    parts.append(tone(0.15, amp=0.02))
soft = run(np.concatenate(parts), max_segment_s=4.0)
print("cali:", [(round(t, 2), round(d, 2)) for t, d in soft])
assert len(soft) >= 2
assert 3.9 <= soft[0][1] <= 4.2, soft[0][1]

noise = run(silence(3.0, amp=0.001))
print("rumore:", noise)
assert noise == []

# ---------------------------------------------------------------------------
# regressione (dic 2026): con la riproduzione bassa il segmenter buttava via la
# maggior parte dell'audio. La soglia era `pavimento * 3`, quindi dipendeva dal
# volume: sotto ~0.05 rms di blocco non si apriva piu' e i minuti finivano nel
# pre-roll scartato. ora e' relativo all'escursione del materiale.
def speech_like(seconds, rms_target, peak=0.15, seed=3):
    """Fraseggio con pause corte (come gap_p50 ~ 0,06 s misurato sul suo PC)."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    x = rng.standard_normal(n).astype(np.float32)
    env = 0.35 + 0.65 * np.abs(np.sin(2 * np.pi * 1.7 * np.arange(n) / SR))
    gate = np.ones(n, dtype=np.float32)
    t = 0
    while t < n:
        t += int(SR * (0.9 + rng.random() * 1.4))
        if t < n:
            gate[t:t + int(SR * 0.06)] = 0.0
    x = x * env * gate
    x = x / max(1e-9, float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))) * rms_target
    return np.clip(x, -peak, peak).astype(np.float32)


def run_diag(audio, **kwargs):
    out = []
    diag = AudioDiag()
    seg = Segmenter(lambda a, _t: out.append(len(a) / SR), sample_rate=SR,
                    stats=diag, **kwargs)
    for i in range(0, len(audio) - BLOCK + 1, BLOCK):
        seg.push(audio[i:i + BLOCK], end_time=(i + BLOCK) / SR)
    seg.flush()
    return out, diag.snapshot()


print("livello: rms -> secondi al motore / totali (pre-roll perso)")
for rms in (0.004, 0.01, 0.02, 0.03, 0.04, 0.05, 0.08, 0.15):
    got, snap = run_diag(speech_like(60.0, rms), pause_s=0.6, max_segment_s=6.0)
    total = snap["seg_samples"] / SR
    passed = sum(got)
    print("  %5.3f -> %5.1f / %.1f s (%3.0f%%) · pre %.1f s · %d chunk"
          % (rms, passed, total, 100.0 * passed / total, snap["seg_drop_pre"] / SR, len(got)))
    # la soglia non deve mangiarsi il materiale: fuori dal chunk resta solo il
    # pre-roll che precede la prima voce
    assert passed >= total * 0.85, (rms, passed, total)
    assert max(got) <= 6.3, (rms, got)

# un lungo silenzio deve restare silenzio: la rete di sicurezza non si sveglia
idle, snap = run_diag(silence(120.0, amp=0.0005), pause_s=0.6, max_segment_s=6.0)
print("silenzio 120s:", len(idle), "chunk ·", snap["seg_idle_flush"], "flush di sicurezza")
assert idle == [], idle
assert snap["seg_idle_flush"] == 0

# segnale senza dinamica (un tono continuo: livello identico su ogni blocco): la
# soglia non puo' separare nulla, e l'audio non deve essere perduto lo stesso
t = np.arange(90 * SR) / SR
drone = (0.03 * np.sin(2 * np.pi * 120.0 * t)).astype(np.float32)
got, snap = run_diag(drone, pause_s=0.6, max_segment_s=6.0)
print("tono continuo:", len(got), "chunk · %.1f s al motore · %d flush di sicurezza"
      % (sum(got), snap["seg_idle_flush"]))
assert snap["seg_idle_flush"] >= 1, "l'audio senza dinamica viene buttato via lo stesso"
assert sum(got) >= 60.0, got

# lo stesso materiale a volume diverso deve comportarsi allo stesso modo
for scale in (0.2, 1.0, 3.0):
    base = speech_like(60.0, 0.03) * scale
    got, snap = run_diag(base, pause_s=0.6, max_segment_s=6.0)
    assert sum(got) >= 60.0 * 0.85, (scale, sum(got))
print("volume: 0,2x / 1x / 3x passano tutti (la soglia e' relativa)")

fast = run(tone(8.0), max_segment_s=3.0)
print("blocchi max 3s:", [(round(t, 2), round(d, 2)) for t, d in fast])
assert fast and max(d for _, d in fast) <= 3.2
assert sum(d for _, d in fast) >= 7.0

# regression: no audio block may be repeated at the start of a chunk (issue #4)
rng = np.random.default_rng(7)
noisy = (rng.standard_normal(10 * SR) * 0.08).astype(np.float32)
chunks = []
seg = Segmenter(lambda a, _t: chunks.append(np.asarray(a)), sample_rate=SR,
                pause_s=0.4, max_segment_s=4.0)
for i in range(0, len(noisy) - BLOCK + 1, BLOCK):
    seg.push(noisy[i:i + BLOCK], end_time=(i + BLOCK) / SR)
seg.flush()
print("chunk:", [round(len(c) / SR, 2) for c in chunks])
assert len(chunks) >= 2
for chunk in chunks:
    for i in range(0, len(chunk) - 2 * BLOCK + 1, BLOCK):
        left = chunk[i:i + BLOCK]
        right = chunk[i + BLOCK:i + 2 * BLOCK]
        assert not np.allclose(left, right), "blocco duplicato all'inizio del chunk"
for prev, cur in zip(chunks, chunks[1:]):
    assert not np.allclose(prev[-BLOCK:], cur[:BLOCK]), "pre-roll duplicato"

print("segmenter OK")
