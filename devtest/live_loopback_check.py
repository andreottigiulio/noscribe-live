"""Prova reale: riproduce un tono e cattura via loopback WASAPI nativo."""
import os
import sys
import time
import wave

sys.path.insert(0, "app")
import numpy as np
import winsound

import wasapi

SR = 44100
TONE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tone440.wav")

sig = (0.5 * np.sin(2 * np.pi * 440.0 * np.arange(SR * 2) / SR) * 32767).astype("<i2")
with wave.open(TONE, "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    stereo = np.repeat(sig[:, None], 2, axis=1).ravel()
    w.writeframes(stereo.tobytes())

devs = wasapi.list_render_devices()
print("dispositivi:", [(d["name"], d["channels"], d["default_sr"]) for d in devs])
dev_id = wasapi.default_render_id()
print("default:", dev_id)

blocks = []
errors = []
lost = []
lb = wasapi.WasapiLoopback()
winsound.PlaySound(TONE, winsound.SND_FILENAME | winsound.SND_ASYNC)
t0 = time.monotonic()
lb.start(dev_id, lambda b: blocks.append(b), on_error=lambda m, f=False: errors.append(m), on_lost=lost.append)
print("sample_rate cattura:", lb.sample_rate)
time.sleep(2.5)
winsound.PlaySound(None, winsound.SND_PURGE)
t1 = time.monotonic()
time.sleep(0.5)
lb.stop()
t2 = time.monotonic()

total = sum(len(b) for b in blocks)
print("durata=%.2fs blocchi=%d campioni=%d (attesi ~%d)" % (t2 - t0, len(blocks), total, (t2 - t0) * 16000))
print("discontinuita:", len(lost))
print("errori:", errors)
rms = [float(np.sqrt(np.mean(b * b))) for b in blocks]
print("rms timeline:", " ".join("%.2f" % r for r in rms))
assert len(blocks) >= 15, "troppi pochi blocchi"
assert any(r > 0.1 for r in rms[:20]), "tono non rilevato nella cattura"
assert abs(total / (t2 - t0) - 16000) < 1600, "rate di consegna lontano da 16k"
assert not errors, "errori di cattura: %s" % errors
print("OK: cattura continua, ~tempo reale, tono rilevato, 0 errori")

# riavvio dopo stop: deve poter catturare di nuovo
blocks2 = []
lb2 = wasapi.WasapiLoopback()
lb2.start(dev_id, lambda b: blocks2.append(b))
time.sleep(0.8)
lb2.stop()
print("riavvio: %d blocchi in 0.8s" % len(blocks2))
assert len(blocks2) >= 6, "riavvio dopo stop fallito"
print("OK: stop/riavvio puliti")
