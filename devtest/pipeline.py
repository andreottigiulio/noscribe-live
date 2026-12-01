import os
import sys
import time
import wave

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

from engine import Engine
from streaming import Segmenter

w = wave.open(os.path.join(ROOT, "devtest", "samples", "jfk.wav"))
sr = w.getframerate()
audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0

eng = Engine("small", "cpu")
print("engine:", eng.describe())

results = []
def on_segment(chunk, end_ts):
    t0 = time.time()
    text, lang = eng.transcribe(chunk, language="en", prompt="")
    results.append((end_ts, len(chunk) / 16000.0, time.time() - t0, text, lang))

seg = Segmenter(on_segment, sample_rate=sr)
block = 1600
for i in range(0, len(audio) - block + 1, block):
    seg.push(audio[i:i + block], end_time=(i + block) / sr)
seg.flush()

print("segments:", len(results))
for end_ts, dur, elapsed, text, lang in results:
    print("  [%5.1fs] %.1fs audio, %.2fs infer (%s) -> %s" % (end_ts, dur, elapsed, lang, text))

assert results, "nessun segmento prodotto"
assert any("country" in t.lower() for _, _, _, t, _ in results), "trascrizione inattesa"
print("pipeline OK")
