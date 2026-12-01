import os
import sys
import threading
import time
import wave

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import main
import config
from tkinter import messagebox

errors = []
main.messagebox.showerror = lambda *a, **k: errors.append(a[1] if len(a) > 1 else a)


class FakeSource:
    def __init__(self):
        w = wave.open(os.path.join(ROOT, "devtest", "samples", "jfk.wav"))
        self.data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        self.sr = w.getframerate()
        self.running = False

    def start(self, device_index, callback, blocksize=1600, loopback=False):
        self.running = True

        def feed():
            block = 1600
            t0 = time.time()
            for i in range(0, len(self.data) - block + 1, block):
                if not self.running:
                    return
                callback(self.data[i:i + block])
                target = t0 + (i + block) / 16000.0 / 4.0
                delay = target - time.time()
                if delay > 0:
                    time.sleep(delay)

        threading.Thread(target=feed, daemon=True).start()

    def stop(self):
        self.running = False


main.AudioSource = FakeSource

app = main.App()
app.withdraw()
app.device_index = 0  # bypass "nessun dispositivo" per il test
app.cfg["model"] = "small"
app.model_combo.set("small")

app._start()
deadline = time.time() + 60
while time.time() < deadline:
    app.update()
    time.sleep(0.03)
    if app.state == "running" and len(app.transcript) >= 1:
        break
while time.time() < deadline and len(app.transcript) >= 1:
    app.update()
    time.sleep(0.03)
    if app.state == "running" and app.queue.qsize() == 0 and time.time() > (app.session_start + 4):
        break

app._stop()
end = time.time() + 20
while time.time() < end and not app.transcript:
    app.update()
    time.sleep(0.05)
end = time.time() + 1.5
while time.time() < end:
    app.update()
    time.sleep(0.05)

print("state:", app.state)
print("transcript lines:", len(app.transcript))
for ts, text in app.transcript:
    print("  ", ts, "|", text)
print("engine label:", app.engine_lbl.get())
print("session file:", app.session_path)
if app.session_path and os.path.exists(app.session_path):
    with open(app.session_path, encoding="utf-8") as fh:
        print("--- file sessione ---")
        print(fh.read())
else:
    print("FILE SESSIONE MANCANTE")
print("errori dialog:", errors)
app.destroy()

assert app.transcript, "nessuna riga trascritta"
assert any("country" in t.lower() for _, t in app.transcript), "testo inatteso"
print("integration OK")
