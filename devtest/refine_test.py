# -*- coding: utf-8 -*-
"""Rifinitura: l'audio della sessione deve poter essere riascoltato come dal File.

Qui non si tocca il modello: un motore finto restituisce righe note, cosi' si
verifica la parte dell'app (buffer, innesco, scambio del testo, file sessione,
annullamento, finestra quando la sessione e' piu' lunga del buffer).

Uso: ./runtime/python/python.exe devtest/refine_test.py
"""
import atexit
import os
import sys
import time

import numpy as np

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import main  # noqa: E402

# l'App costruita qui sotto scrive il config: quello dell'utente torna reale a
# fine test, anche se il test si ferma a un assert
CFG_PATH = os.path.join(ROOT, "config.json")
CFG_BACKUP = open(CFG_PATH, "rb").read() if os.path.exists(CFG_PATH) else None


def _restore_cfg():
    if CFG_BACKUP is not None:
        open(CFG_PATH, "wb").write(CFG_BACKUP)
        print("config.json ripristinato com'era all'ingresso")


atexit.register(_restore_cfg)

main.update_mod.check = lambda current=None: None
errors = []
main.messagebox.showerror = lambda *a, **k: errors.append(a[1] if len(a) > 1 else a)
main.messagebox.showwarning = lambda *a, **k: errors.append(a[1] if len(a) > 1 else a)
# la rifinitura chiede il permesso prima di toccare il testo: qui si risponde
# e si controlla che la domanda sia arrivata davvero
asked = []
answer = [True]
copies = []


def ask_yesno(title, text, **kwargs):
    asked.append((title, text))
    return answer[0]


main.messagebox.askyesno = ask_yesno

SR = 16000
TMP_SESSION = os.path.join(ROOT, "devtest", "out", "refine_session.txt")
os.makedirs(os.path.dirname(TMP_SESSION), exist_ok=True)
if os.path.exists(TMP_SESSION):
    os.remove(TMP_SESSION)


class FakeEng:
    """transcribe_file finto: registra la chiamata e consegna righe note."""

    def __init__(self, lines=None, wait=False):
        self.lines = lines if lines is not None else [
            (1.0, 3.0, "riga uno"),
            (4.0, 6.5, "riga due"),
        ]
        self.calls = []
        self.wait = wait
        self.seen = None

    def describe(self):
        return "fake · CPU"

    def transcribe_file(self, audio, **kwargs):
        self.calls.append(sorted(kwargs))
        self.seen = np.asarray(audio)
        stop = kwargs.get("stop")
        progress = kwargs.get("progress")
        if progress:
            progress(0.5)
        if self.wait:
            deadline = time.time() + 10
            while time.time() < deadline and not stop.is_set():
                time.sleep(0.02)
        return list(self.lines), "it"


app = main.App()
app.withdraw()
app.cfg["translate_provider"] = "none"
app.cfg["refine_final"] = True
app.cfg["language"] = "auto"
app.state = "idle"
app.engine = FakeEng()
app.session_path = TMP_SESSION
app.session_labels = {"provider": None, "target": None, "audio_name": None}


def pump(seconds=6.0, until=None):
    t0 = time.time()
    while time.time() - t0 < seconds:
        app.update()
        if until is not None and until():
            break
        time.sleep(0.02)


def feed(seconds, level=0.2):
    """Simula la cattura: blocchi da un secondo, diversi tra loro come veri."""
    app._capture_tap = True
    k = app._raw_end_s
    for _ in range(int(seconds)):
        t = (np.arange(SR) + int(k * SR)) / SR
        app._on_audio((level * np.sin(2 * np.pi * 220.0 * t)).astype(np.float32))
        k += 1.0


def prime(seconds=60.0):
    app._raw_parts = __import__("collections").deque()
    app._raw_start_s = 0.0
    app._raw_end_s = 0.0
    feed(seconds)


def live_lines(count=3):
    app._reset_content()
    for i in range(count):
        ts = app._fmt_ts(float(i * 4))
        app._insert(ts, "dal vivo %d" % i)
        app.transcript.append((ts, "dal vivo %d" % i, ""))
        app.cues.append({"start": float(i * 4), "end": float(i * 4 + 3),
                         "text": "dal vivo %d" % i, "translation": ""})
        app._append_session("%s  dal vivo %d" % (ts, i))


# 1) il buffer e' fedele alla cattura: int16 degli stessi campioni, continuo
prime(60.0)
buf = np.concatenate(list(app._raw_parts))
assert abs(app._raw_end_s - 60.0) < 0.01, app._raw_end_s
assert len(buf) == 60 * SR, len(buf)
assert buf.dtype == np.int16, buf.dtype
peak = float(np.max(np.abs(buf.astype(np.float32))) / 32768.0)
assert 0.19 < peak < 0.21, peak
print("buffer: %d campioni int16, picco %.3f" % (len(buf), peak))

# 2) innescato dal profilo: domanda, copia del dal vivo, poi scambio
real_save = app._save_live_copy


def spy_save(path):
    copies.append(path)
    return real_save(path)


app._save_live_copy = spy_save
live_lines()
before = list(app.transcript)
app.auto_verdict = {"profile": "musica"}
app._maybe_auto_refine()
pump(until=lambda: app.refine_stop is None)
text = app.text.get("1.0", "end")
print("dopo la rifinitura:", " | ".join(t2 for t2 in text.split("\n") if t2.strip()))
assert app.refine_stop is None, "la rifinitura non e' mai finita"
assert [t2 for _ts, t2, _tr in app.transcript] == ["riga uno", "riga due"], app.transcript
assert [round(c["start"], 2) for c in app.cues] == [1.0, 4.0], app.cues
assert "dal vivo 0" not in text, text
assert "Testo rifinito" in text, text
assert app.status_var.get() == "Rifinitura finita: 2 righe", app.status_var.get()
assert asked and asked[-1][0] == "Rifinitura", asked
assert "SÌ = sostituisco" in asked[-1][1] and "NO = tieni il testo dal vivo" in asked[-1][1]
assert len(copies) == 1, copies
with open(copies[0], encoding="utf-8") as fh:
    live_text = fh.read()
print("copia dal vivo:", os.path.basename(copies[0]), "|", live_text.replace("\n", " | ")[:120])
assert "testo dal vivo, prima della rifinitura" in live_text
assert "dal vivo 0" in live_text and "riga uno" not in live_text
assert "Testo dal vivo salvato in" in text, text
assert str(app.btn_toggle.cget("state")) == "normal"
assert str(app.btn_file.cget("state")) == "normal"
assert app.btn_refine.cget("text") == "Rifinisci"
with open(TMP_SESSION, encoding="utf-8") as fh:
    session_text = fh.read()
print("file sessione:", session_text.replace("\n", " | "))
assert "Rifinitura: testo rigenerato" in session_text, session_text
assert "00:01  riga uno" in session_text and "dal vivo" not in session_text
# il motore finto ha ricevuto l'audio della sessione, non un blocco tagliato
eng = app.engine
assert eng.calls and "total_duration" in eng.calls[0] and "progress" in eng.calls[0], eng.calls
assert len(eng.seen) == 60 * SR and abs(float(np.max(np.abs(eng.seen))) - 0.2) < 0.01, len(eng.seen)
assert eng.seen.dtype == np.float32
print("chiamata motore:", eng.calls[0])

# 2b) rispondere NO lascia tutto com'era, file sessione compreso
live_lines()
kept_live = list(app.transcript)
app.auto_verdict = {"profile": "musica"}
prime(60.0)
asked.clear()
answer[0] = False
app._maybe_auto_refine()
pump(until=lambda: app.refine_stop is None)
assert asked and asked[-1][0] == "Rifinitura", asked
assert list(app.transcript) == kept_live, app.transcript
assert len(copies) == 1, "senza il sì la copia non si fa"
assert "Rifinitura scartata" in app.text.get("1.0", "end")
assert app.status_var.get() == "Tengo il testo dal vivo", app.status_var.get()
answer[0] = True
print("risposta NO: testo dal vivo intatto")

# 3) sul parlato la sessione non si rifinisce da sola (il filo gia' coincide)
app._reset_content()
live_lines()
app.auto_verdict = {"profile": "parlato"}
prime(60.0)
eng.calls = []
app._maybe_auto_refine()
pump(0.6)
assert eng.calls == [], "sul parlato la rifinitura non serve"
assert [t2 for _ts, t2, _tr in app.transcript] == ["dal vivo 0", "dal vivo 1", "dal vivo 2"]

# 3b) ... ma il pulsante la fa comunque, se la vuole lui
app.btn_refine.invoke()
pump(until=lambda: app.refine_stop is None)
assert eng.calls, "il pulsante non ha avviato niente"
assert [t2 for _ts, t2, _tr in app.transcript] == ["riga uno", "riga due"], app.transcript
print("pulsante: rifinitura manuale OK")

# 4) casella spenta = niente automatico
app.cfg["refine_final"] = False
app._reset_content()
live_lines()
app.auto_verdict = {"profile": "musica"}
prime(60.0)
eng.calls = []
app._maybe_auto_refine()
pump(0.6)
assert eng.calls == [], "la casella spenta deve bastare"
app.cfg["refine_final"] = True

# 5) sessione corta: niente da rifinire
prime(float(main.REFINE_MIN_S) - 5.0)
app.refine_info = None
eng.calls = []
assert app._refine_ready() is None, "buffer troppo corto eppure pronto"
app._maybe_auto_refine()
pump(0.4)
assert eng.calls == []

# 6) sessione piu' lunga del buffer: tiene il testo prima della finestra
main.REFINE_KEEP_S = 10.0
main.REFINE_MIN_S = 5.0
try:
    prime(60.0)
    window = app._raw_end_s - app._raw_start_s
    print("finestra tenuta: %.1f s dai %.1f s" % (window, app._raw_start_s))
    assert 9.0 <= window <= 12.0, window
    assert app._raw_start_s > 45.0, app._raw_start_s
    live_lines(20)
    keep_before = [c for c in app.cues if c["start"] < app._raw_start_s - 0.05]
    eng.lines = [(0.5, 2.0, "coda rifinita")]
    app._refine(auto=False, verdict=None)
    pump(until=lambda: app.refine_stop is None)
    offset = app._raw_start_s
    assert len(eng.seen) == int(round(window * SR)), (len(eng.seen), window)
    kept = [c for c in app.cues if c["text"].startswith("dal vivo")]
    assert len(kept) == len(keep_before), (len(kept), len(keep_before))
    tail = [c for c in app.cues if c["text"] == "coda rifinita"]
    assert tail and abs(tail[0]["start"] - (offset + 0.5)) < 0.01, (tail, offset)
    assert "Ho rifatto solo gli ultimi" in app.text.get("1.0", "end")
    print("splicing: %d righe vive + %d rifinite da %.1f s" % (len(kept), len(tail), offset))
finally:
    main.REFINE_KEEP_S = 60.0 * 20
    main.REFINE_MIN_S = 45.0

# 7) annullare lascia il testo com'era
prime(60.0)
app._reset_content()
live_lines()
kept_text = list(app.transcript)
asked.clear()
app.engine = FakeEng(wait=True)
app._refine(auto=False, verdict=None)
pump(0.6)
assert str(app.btn_toggle.cget("state")) == "disabled", "durante la rifinitura non si parte"
assert "Rifinisco il testo dall'audio" in app.text.get("1.0", "end"), "nessun avviso prima della CPU"
assert asked == [], ("domanda arrivata prima del lavoro", asked)
assert app.file_stop is None
blocked_asked = {}
real_showinfo = main.messagebox.showinfo
main.messagebox.showinfo = lambda title, text, **k: blocked_asked.update(text=text)
app._transcribe_file()
assert blocked_asked == {}, "File… non doveva aprirsi durante la rifinitura"
main.messagebox.showinfo = real_showinfo
app.btn_refine.invoke()          # stesso pulsante: annulla
pump(until=lambda: app.refine_stop is None, seconds=15)
assert list(app.transcript) == kept_text, app.transcript
assert "Rifinitura annullata" in app.text.get("1.0", "end")
assert asked == [], ("domanda dopo un annullamento", asked)
assert app.status_var.get() == "Rifinitura annullata", app.status_var.get()
assert str(app.btn_toggle.cget("state")) == "normal"
print("annullamento: testo invariato")

# 8) errore del motore: niente scambio, pulsante di nuovo disponibile
prime(60.0)
app._reset_content()
live_lines()
kept_text = list(app.transcript)


class BrokenEng(FakeEng):
    def transcribe_file(self, audio, **kwargs):
        raise RuntimeError("modello scarico")


app.engine = BrokenEng()
app._refine(auto=False, verdict=None)
pump(until=lambda: app.refine_stop is None)
assert list(app.transcript) == kept_text, app.transcript
assert "Rifinitura non riuscita" in app.text.get("1.0", "end")
assert asked == [], "con il motore rotto non si chiede nulla"
assert str(app.btn_toggle.cget("state")) == "normal"
assert str(app.btn_file.cget("state")) == "normal"
print("errore motore: gestito")

# 9) copia dal vivo impossibile: lo scambio viene rifiutato, il testo resta suo
app.engine = FakeEng()
prime(60.0)
app._reset_content()
live_lines()
kept_text = list(app.transcript)
copy_spy = app._save_live_copy
app._save_live_copy = lambda path: None
asked.clear()
answer[0] = True
app._refine(auto=False, verdict=None)
pump(until=lambda: app.refine_stop is None)
app._save_live_copy = copy_spy
assert asked, "la domanda deve arrivare comunque"
assert list(app.transcript) == kept_text, app.transcript
assert "Rifinitura non applicata" in app.text.get("1.0", "end"), app.text.get("1.0", "end")
assert app.status_var.get() == "Rifinitura non applicata: testo dal vivo non copiato", \
    app.status_var.get()
assert [t for _ts, t, _tr in app.transcript] == ["dal vivo 0", "dal vivo 1", "dal vivo 2"], \
    app.transcript
print("copia non riuscita: testo dal vivo intatto")

assert not errors, errors
app.destroy()
for path in copies:
    if path and os.path.exists(path):
        os.remove(path)
if os.path.exists(TMP_SESSION):
    os.remove(TMP_SESSION)
print("rifinitura OK")
