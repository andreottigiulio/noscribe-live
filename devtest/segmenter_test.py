"""Segmenter: chunked live output, soft cuts, no silent losses (no model)."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app")))

from streaming import Segmenter  # noqa: E402

SR = 16000
BLOCK = 1600


def run(audio, **kwargs):
    out = []
    seg = Segmenter(lambda a, t: out.append((t, len(a) / SR)), sample_rate=SR, **kwargs)
    for i in range(0, len(audio) - BLOCK + 1, BLOCK):
        seg.push(audio[i:i + BLOCK], end_time=(i + BLOCK) / SR)
    seg.flush()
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
assert max(d for _, d in cont) <= 6.2
assert sum(d for _, d in cont) >= 9.5
assert all(d >= 0.3 for _, d in cont)

bursts = np.concatenate([
    silence(1.0),
    tone(1.2),
    silence(1.0),
    tone(0.6),
    silence(1.0),
])
out = run(bursts)
print("interruzioni:", [(round(t, 2), round(d, 2)) for t, d in out])
assert len(out) >= 2
assert sum(d for _, d in out) >= 1.6
assert any(d >= 1.0 for _, d in out)

# "parole" separate da brevi cali di energia: taglio morbido vicino a 2 s
parts = []
for i in range(10):
    parts.append(tone(0.45, amp=0.1))
    parts.append(tone(0.15, amp=0.02))
soft = run(np.concatenate(parts))
print("cali:", [(round(t, 2), round(d, 2)) for t, d in soft])
assert len(soft) >= 2
first = soft[0][1]
assert 3.9 <= first <= 5.2, first

noise = run(silence(3.0, amp=0.001))
print("rumore:", noise)
assert noise == []

fast = run(tone(8.0), target_segment_s=2.0, max_segment_s=3.0)
print("blocchi 2s:", [(round(t, 2), round(d, 2)) for t, d in fast])
assert fast and max(d for _, d in fast) <= 3.2
assert sum(d for _, d in fast) >= 7.0

print("segmenter OK")
