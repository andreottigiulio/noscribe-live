import atexit
import os
import sys
import threading
import time
import wave

import av
import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import main
import config
from tkinter import messagebox

# l'App costruita qui sotto scrive il config: la chiave finta non deve restare
# nel config.json dell'utente, che viene ripristinato a fine test
CFG_PATH = os.path.join(ROOT, "config.json")
CFG_BACKUP = open(CFG_PATH, "rb").read() if os.path.exists(CFG_PATH) else None


def _restore_cfg():
    # con atexit il config torna reale anche se il test si ferma a un assert
    if CFG_BACKUP is not None:
        open(CFG_PATH, "wb").write(CFG_BACKUP)
        print("config.json ripristinato com'era all'ingresso")


atexit.register(_restore_cfg)

errors = []
main.messagebox.showerror = lambda *a, **k: errors.append(a[1] if len(a) > 1 else a)


class FakeSource:
    scale = 1.0  # attenuazione applicata ai blocchi (test del livellamento)

    def __init__(self):
        w = wave.open(os.path.join(ROOT, "devtest", "samples", "jfk.wav"))
        self.data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
        self.sr = w.getframerate()
        self.running = False

    def start(self, device_index, callback, blocksize=1600, loopback=False, on_error=None,
              dshow=False):
        self.running = True

        def feed():
            block = 1600
            t0 = time.time()
            for i in range(0, len(self.data) - block + 1, block):
                if not self.running:
                    return
                callback(self.data[i:i + block] * FakeSource.scale)
                target = t0 + (i + block) / 16000.0 / 4.0
                delay = target - time.time()
                if delay > 0:
                    time.sleep(delay)

        threading.Thread(target=feed, daemon=True).start()

    def stop(self):
        self.running = False


main.AudioSource = FakeSource


class FakeTranslator:
    def __init__(self, api_key, target_lang):
        self.target = target_lang

    def translate(self, text, src_lang=None):
        return "TRADOTTO: " + text


class FakeLocalTranslator:
    def __init__(self, target_lang, device="cpu"):
        self.target = target_lang
        self.device = device

    def translate(self, text, src_lang=None):
        return "LOCALE: " + text


main.translate_mod.DeepLTranslator = FakeTranslator
main.translate_mod.LocalTranslator = FakeLocalTranslator

app = main.App()
app.withdraw()
app.device_index = 0  # bypass "nessun dispositivo" per il test
app.cfg["model"] = "small"
app.model_combo.set("small")
app.cfg["translate_target"] = "IT"
app.cfg["save_session_text"] = True
app.cfg["save_session_audio"] = True
app.save_text_var.set(True)
app.save_audio_var.set(True)


def run_session():
    baseline = len(app.transcript)
    app._start()
    t0 = time.time()
    # il campione (11s) viene riprodotto a 4x; il flush avviene allo stop
    while time.time() - t0 < 10:
        app.update()
        time.sleep(0.03)
    app._stop()
    deadline = time.time() + 180
    while time.time() < deadline:
        app.update()
        time.sleep(0.03)
        # la coda UI deve essere vuota: altrimenti l'ultima riga della sessione
        # finisce nella finestra (e nel file) della sessione successiva
        if (app.transcript[baseline:] and app.worker is not None
                and not app.worker.is_alive() and app.ui_q.empty()):
            break
    ogg = os.path.splitext(app.session_path)[0] + ".ogg"
    assert os.path.exists(ogg), ogg
    with av.open(ogg) as container:
        stream = container.streams.audio[0]
        rate = stream.rate
        samples = sum(frame.samples for frame in container.decode(stream))
    print("session ogg:", os.path.basename(ogg), samples, "samples @", rate)
    assert samples / rate > 0.5, (samples, rate)
    return app.transcript[baseline:]


app.cfg["translate_provider"] = "deepl"
app.cfg["deepl_api_key"] = "fake:fx"
deepl_lines = run_session()
print("deepl session:", len(deepl_lines))
for ts, text, translated in deepl_lines:
    print("  ", ts, "|", text, "|", translated)
print("session file:", app.session_path)
if app.session_path and os.path.exists(app.session_path):
    with open(app.session_path, encoding="utf-8") as fh:
        print("--- file sessione ---")
        print(fh.read())

app.cfg["translate_provider"] = "local"
local_lines = run_session()
print("local session:", len(local_lines))
for ts, text, translated in local_lines:
    print("  ", ts, "|", text, "|", translated)

print("cues:", app.cues)
assert app.cues, "nessun cue con timing"
for cue in app.cues:
    assert 0.0 <= cue["start"] <= cue["end"], cue
    assert cue["text"], cue
srt = main.export_mod.build_srt(app.cues)
# il testo esatto di Whisper dipende da dove il segmenter taglia il primo blocco,
# e i blocchi dipendono dal tempo reale (la sorgente finta gira a 4x): qui si
# verifica l'esportazione, non la formulazione del modello
assert "-->" in srt, srt
for cue in app.cues:
    assert cue["text"] in srt, (cue, srt)
    if cue.get("translation"):
        assert cue["translation"] in srt, (cue, srt)
# (il vecchio assert su "country" verificava la formulazione di Whisper su questo
# campione, non l'esportazione: con i tagli che cambiano ogni corsa falliva a caso)
print("srt preview:")
print(srt)

app.cfg["voice_isolation"] = True
app.voice_iso_var.set(True)
iso_lines = run_session()
print("isolamento sessione:", len(iso_lines))
for ts, text, translated in iso_lines:
    print("  ", ts, "|", text, "|", translated)
app.cfg["voice_isolation"] = False
app.voice_iso_var.set(False)

# cascata isolamento -> livellamento con sorgente attenuata (~ -22 dB)
FakeSource.scale = 0.08
app.cfg["auto_level"] = True
app.cfg["voice_isolation"] = True
level_lines = run_session()
print("livella+isola sessione:", len(level_lines))
for ts, text, translated in level_lines:
    print("  ", ts, "|", text, "|", translated)
FakeSource.scale = 1.0
app.cfg["voice_isolation"] = False
app.cfg["auto_level"] = False

print("state:", app.state)
print("engine label:", app.engine_lbl.get())
print("errori dialog:", errors)
app.destroy()

assert deepl_lines, "nessuna riga trascritta (deepl)"
assert any("country" in entry[1].lower() for entry in deepl_lines), "testo inatteso"
assert any(entry[2].startswith("TRADOTTO") for entry in deepl_lines), "traduzione DeepL assente"
assert local_lines, "nessuna riga trascritta (local)"
assert any(entry[2].startswith("LOCALE") for entry in local_lines), "traduzione locale assente"
assert iso_lines, "nessuna riga con isolamento voce attivo"
assert level_lines, "nessuna riga con sorgente attenuata + livella voce"
print("integration OK")
