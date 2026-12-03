"""Sessione reale con il pannello Prestazioni aperto: numeri veri + screenshot.

L'immagine finisce in `devtest/perf_panel.png`, quella referenziata dal README.
`runtime/python/python.exe devtest/perf_live.py`.
"""
import os
import sys
import threading
import time
import wave

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import main  # noqa: E402


class FakeSource:
    def __init__(self):
        w = wave.open(os.path.join(ROOT, "devtest", "samples", "jfk.wav"))
        self.data = np.frombuffer(w.readframes(w.getnframes()),
                                  dtype=np.int16).astype(np.float32) / 32768.0
        self.running = False

    def start(self, device_index, callback, blocksize=1600, loopback=False,
              on_error=None, dshow=False):
        self.running = True

        def feed():
            block = 1600
            while self.running:
                # il clock riparte ad ogni giro: altrimenti dal secondo loop il
                # target e' gia' nel passato e i blocchi volano via senza pausa
                t0 = time.time()
                for i in range(0, len(self.data) - block + 1, block):
                    if not self.running:
                        return
                    callback(self.data[i:i + block])
                    delay = t0 + (i + block) / 16000.0 - time.time()
                    if delay > 0:
                        time.sleep(delay)

        threading.Thread(target=feed, daemon=True).start()

    def stop(self):
        self.running = False


main.AudioSource = FakeSource
app = main.App()
app.device_index = 0
app.cfg["model"] = "small"
app.model_combo.set("small")
app.cfg["voice_isolation"] = True
app.voice_iso_var.set(True)
app.cfg["auto_level"] = True
app.auto_level_var.set(True)
app.cfg["translate_target"] = "IT"
app.cfg["translate_provider"] = "deepl"
app.cfg["deepl_api_key"] = "fake:fx"
main.translate_mod.DeepLTranslator = type("F", (), {
    "__init__": lambda self, k, t: setattr(self, "target", t),
    "translate": lambda self, text, src_lang=None: "IT: " + text})

app.perf_var.set(True)
app._toggle_perf()
app._start()
t0 = time.time()
while time.time() - t0 < 45:
    app.update()
    time.sleep(0.02)
win = app.perf_win
x, y, w, h = win.winfo_rootx(), win.winfo_rooty(), win.winfo_width(), win.winfo_height()
win.lift()
app.update()
time.sleep(0.5)
app.update()
from PIL import ImageGrab  # noqa: E402

ImageGrab.grab(bbox=(x, y, x + w, y + h), all_screens=True).save(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "perf_panel.png"))
print("righe trascritte:", len(app.transcript))
app._stop()
deadline = time.time() + 60
while time.time() < deadline and app.worker is not None and app.worker.is_alive():
    app.update()
    time.sleep(0.05)
app.destroy()
print("screenshot: devtest/perf_panel.png")
