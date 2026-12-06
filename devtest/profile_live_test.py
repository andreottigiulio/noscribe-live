# -*- coding: utf-8 -*-
"""Profilo auto dal vivo: la casella deve arrivare al Segmenter della sessione.

Non e' il test delle soglie (quelle stanno in preanalysis_test.py): qui si guida
davvero App._worker con una sorgente finta e si verifica che i valori decisi dal
profilo finiscano nel Segmenter in esecuzione, senza toccare config.json.

Uso: ./runtime/python/python.exe devtest/profile_live_test.py
"""
import os
import sys
import threading
import time
import wave

import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import main  # noqa: E402
import preanalysis as pre  # noqa: E402

errors = []
main.messagebox.showerror = lambda *a, **k: errors.append(a[1] if len(a) > 1 else a)
main.messagebox.showwarning = lambda *a, **k: errors.append(a[1] if len(a) > 1 else a)

SR = 16000


def jfk(seconds):
    with wave.open(os.path.join(ROOT, "devtest", "samples", "jfk.wav")) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    need = int(seconds * SR)
    while len(x) < need:
        x = np.concatenate([x, x])
    return x[:need]


def song(seconds):
    """Bassi continui e voce modulata senza pause: il profilo deve dire musica."""
    t = np.arange(int(seconds * SR)) / SR
    bass = 0.16 * np.sin(2 * np.pi * 70.0 * t)
    voice = 0.10 * np.sin(2 * np.pi * 300.0 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 2.0 * t))
    hats = 0.03 * np.random.default_rng(5).standard_normal(len(t))
    return (bass + voice + hats).astype(np.float32)


class FakeSource:
    data = None
    speed = 6.0

    def __init__(self):
        self.running = False

    def start(self, device_index, callback, blocksize=1600, loopback=False, on_error=None,
              dshow=False):
        self.running = True

        def feed():
            t0 = time.time()
            for i in range(0, len(FakeSource.data) - blocksize + 1, blocksize):
                if not self.running:
                    return
                callback(FakeSource.data[i:i + blocksize])
                target = t0 + (i + blocksize) / SR / FakeSource.speed
                delay = target - time.time()
                if delay > 0:
                    time.sleep(delay)

        threading.Thread(target=feed, daemon=True).start()

    def stop(self):
        self.running = False


main.AudioSource = FakeSource
# il config reale dell'utente non deve restare scritto da questo test
CFG_PATH = os.path.join(ROOT, "config.json")
CFG_BACKUP = open(CFG_PATH, "rb").read() if os.path.exists(CFG_PATH) else None
app = main.App()
app.withdraw()
app.device_index = 0
app.cfg["model"] = "small"
app.cfg["language"] = "auto"
app.cfg["translate_provider"] = "none"
app.cfg["voice_isolation"] = False
app.cfg["auto_level"] = False
app.cfg["save_session_text"] = False
app.cfg["save_session_audio"] = False
app.cfg["auto_profile"] = True


def run_session(label, seconds, wall, wait_trials=0.0, cap=8):
    app.cfg["segment_seconds"] = cap
    app.cfg["pause_seconds"] = 0.4
    user_max = cap * SR
    user_pause = int(0.4 * SR)
    FakeSource.data = (song if label == "musica" else jfk)(seconds)
    # le righe del profilo finiscono nel testo come "meta", non in transcript
    said = []
    trials = []
    original = app._insert
    real_trial = pre.trial

    def spy_trial(eng, audio, language, **kw):
        out = real_trial(eng, audio, language, **kw)
        trials.append(out and (out["cap"], out["changed"]))
        return out

    def _insert(ts, text, tag="body"):
        # audio_info/ audio_warn arrivano come "Audio: Profilo auto: ..."
        if text and "Profilo auto" in text:
            said.append(text)
        return original(ts, text, tag)

    app._insert = _insert
    main.preanalysis_mod.trial = spy_trial
    app._start()
    seen = []

    def snap():
        seg = app.segmenter
        if seg is None:
            return None
        return {"max": seg.max_segment, "pause": seg.pause_limit,
                "cuts": app.auto_cuts, "verdict": (app.auto_verdict or {}).get("profile")}

    t0 = time.time()
    while time.time() - t0 < wall:
        app.update()
        time.sleep(0.02)
        s = snap()
        if s and s["verdict"] and s not in seen:
            seen.append(s)
        # la prova col motore arriva dopo: la si aspetta (entro il muro)
        if s and s["cuts"] and (label == "parlato" or trials or time.time() - t0 > wall * 0.7):
            app.update()
            time.sleep(1.0)
            s = snap()
            if s and s not in seen:
                seen.append(s)
                if label == "musica" and s["cuts"] and len(seen) > 1:
                    break
    deadline = time.time() + wait_trials
    while wait_trials and time.time() < deadline:
        app.update()
        time.sleep(0.05)
        s = snap()
        if s and s not in seen:
            seen.append(s)
        if trials:
            break
    app._stop()
    deadline = time.time() + 120
    while time.time() < deadline and app.worker is not None and app.worker.is_alive():
        app.update()
        time.sleep(0.03)
    app.update()
    app._insert = original
    main.preanalysis_mod.trial = real_trial
    print("%s: segmenter %s | prove motore %s" % (label, seen, trials))
    for text in said:
        print("   riga:", text)
    return user_max, user_pause, seen, said, app.auto_lang, trials


# parlato: il profilo non deve toccare l'Isolatore, nemmeno se acceso
main.voice_isolator_mod.model_present = lambda: False
app.cfg["voice_isolation"] = True
user_max, user_pause, seen, lines, _lang, trials = run_session("parlato", 30.0, 20.0)
assert app.iso_bypass is False, "sul parlato l'isolatore non si tocca"
assert seen and seen[0]["max"] == user_max, seen
assert any(s["verdict"] == "parlato" for s in seen), seen
final = seen[-1]
assert final["cuts"], "il profilo non ha applicato niente"
assert final["max"] == user_max, ("tetto dell'utente calpestato", final, user_max)
assert any("tetto tuo" in t for t in lines), lines
# sul parlato la prova col motore non si fa: il tetto non viene mai usato
assert trials == [], trials

# musica: il tetto del profilo (4s dell'utente sale a 6s), poi la prova col motore
# conferma o cambia con margine restando nella lista CAPS
_user_max, _user_pause, seen, lines, auto_lang, trials = run_session(
    "musica", 60.0, 90.0, wait_trials=300.0, cap=4)
print("tetti in lista:", pre.CAPS, "| finestra prova", pre.TRIAL_S, "s")
assert any(s["verdict"] in ("musica", "continuo") for s in seen), seen
assert any(s["max"] == 6 * SR for s in seen), ("il profilo non ha portato 4 s -> 6 s", seen)
assert any("blocco 6s" in t for t in lines), lines
assert trials, "la prova col motore non e' mai partita"
assert trials[-1][0] in pre.CAPS, trials
assert app.iso_bypass is True, "su musica l'isolatore andava lasciato perdere"
# se la prova ha cambiato tetto, il Segmenter vivo deve averlo ricevuto
if trials[-1][1]:
    assert seen[-1]["max"] == int(trials[-1][0] * SR), (seen[-1], trials)
print("lingua dopo il profilo:", auto_lang)

# chi ha scelto un blocco piu' largo della proposta resta sul suo, e la prova
# col motore non si fa proprio (non avrebbe i blocchi per confrontare il 20 s)
_user_max, _user_pause, seen, lines, _lang, trials = run_session("musica", 30.0, 45.0, cap=20)
assert any(s["max"] == 20 * SR for s in seen), ("il profilo ha abbassato il tetto suo", seen)
assert not trials, ("prova col motore inutile sopra il tetto massimo", trials)
assert any("tetto tuo" in t for t in lines), lines

assert not errors, errors
app.destroy()
if CFG_BACKUP is not None:
    open(CFG_PATH, "wb").write(CFG_BACKUP)
print("profilo live OK")
