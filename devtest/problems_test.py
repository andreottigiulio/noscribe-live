# -*- coding: utf-8 -*-
"""Guai del programma: nessun problema deve restare nascosto all'utente.

Un filo che muore, una scrittura che fallisce, un motore zitto: qui si verifica
che ognuno di questi eventi produca una riga in finestra, un avviso colorato
nella barra di stato e una voce nel resoconto di fine sessione.

Uso: ./runtime/python/python.exe devtest/problems_test.py
"""
import atexit
import os
import sys
import threading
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

main.update_mod.check = lambda current=None: None
shown = []
main.messagebox.showerror = lambda *a, **k: shown.append(("error", a[-1] if a else ""))
main.messagebox.showwarning = lambda *a, **k: shown.append(("warn", a[-1] if a else ""))
asked = []
main.messagebox.askyesno = lambda *a, **k: asked.append(a)

SR = 16000
BAD_PATH = os.path.join(ROOT, "devtest", "out", "no-such-dir", "sessione.txt")
# l'App costruita qui sotto scrive il config: il suo resta quello dell'utente
CFG_PATH = os.path.join(ROOT, "config.json")
CFG_BACKUP = open(CFG_PATH, "rb").read() if os.path.exists(CFG_PATH) else None


def _restore_cfg():
    # con atexit il config torna reale anche se il test si ferma a un assert
    if CFG_BACKUP is not None:
        open(CFG_PATH, "wb").write(CFG_BACKUP)
        print("config.json ripristinato com'era all'ingresso")


atexit.register(_restore_cfg)


class Alive(threading.Thread):
    """Un filo di lavoro vivo, fintanto che l'evento non e' chiuso."""

    def __init__(self):
        threading.Thread.__init__(self, daemon=True)
        self._go = threading.Event()

    def run(self):
        self._go.wait(30)

    def kill(self):
        self._go.set()


app = main.App()
app.withdraw()
app.cfg["translate_provider"] = "none"
app.cfg["refine_final"] = False
app.cfg["save_session_text"] = False
app.cfg["language"] = "auto"


def pump(seconds=1.6, until=None):
    t0 = time.time()
    while time.time() - t0 < seconds:
        app.update()
        if until is not None and until():
            break
        time.sleep(0.02)


def start_session():
    app._reset_content()
    app.state = "running"
    app.session_start = time.time()
    app._problems = {}
    app._problem_order = []
    app._bad = {}
    app._session_open = True
    app._report_done = False
    app._cap_last_t = time.time()
    app._engine_last_t = time.time()
    app._watch_last = 0.0
    app._lost_reported = 0
    app._diag_lost0 = main.audio_mod.capture_losses()
    app._stall_cap = False
    app._stall_engine = False
    app.worker = Alive()
    app.worker.start()
    app.queue = __import__("queue").Queue()
    with app._backlog_lock:
        app.backlog_s = 0.0


def win_text():
    return app.text.get("1.0", "end")


def feed(seconds, level=0.2):
    app._capture_tap = True
    k = app._raw_end_s
    for _ in range(int(seconds)):
        t = (np.arange(SR) + int(k * SR)) / SR
        app._on_audio((level * np.sin(2 * np.pi * 220.0 * t)).astype(np.float32))
        k += 1.0


# 1) un guaio dal filo di lavoro arriva in finestra e resta nella barra di stato
start_session()
app._problem("engine", "Un blocco da 4 s non e' stato lavorato: boom. "
             "Il testo salta questo pezzo.", "blocchi persi", "bad")
pump(0.6)
assert "boom" in win_text(), win_text()
assert "⚠ blocchi persi" in app.status_var.get(), app.status_var.get()
assert app.status_lbl.cget("style") == "StatusBad.TLabel", app.status_lbl.cget("style")
print("avviso:", app.status_var.get())

# 2) lo stesso guaio ripetuto non allaga la finestra, ma viene contato
for _ in range(6):
    app._problem("engine", "Un blocco da 4 s non e' stato lavorato: boom. "
                 "Il testo salta questo pezzo.", "blocchi persi", "bad")
pump(0.6)
assert app._problems["engine"]["count"] == 7, app._problems["engine"]
assert win_text().count("boom") == 1, win_text().count("boom")
print("ripetizioni: %d volte, %d righe in finestra"
      % (app._problems["engine"]["count"], win_text().count("boom")))

# 3) la sorgente muta si vede mentre succede, non dopo
start_session()
app._cap_last_t = time.time() - main.CAPTURE_STALL_S - 2.0
pump(1.6)
assert "capture_stall" in app._problems, list(app._problems)
assert "sorgente muta" in app.status_var.get(), app.status_var.get()
print("stallo cattura:", [ln for ln in win_text().split("\n") if "Nessun campione" in ln][0])
feed(2)
app._watch_last = 0.0
pump(1.6)
assert "sorgente muta" not in app.status_var.get(), app.status_var.get()
assert "capture_stall" in app._problems, "il guaio resta nel conto di fine sessione"
print("ripresa: barra di stato =", app.status_var.get())

# 4) il motore zitto con coda vuota e' un blocco, non un brano tranquillo
start_session()
app._engine_last_t = time.time() - main.TEXT_STALL_S - 2.0
pump(1.6)
assert "engine_stall" in app._problems, list(app._problems)
assert "motore fermo" in app.status_var.get(), app.status_var.get()
print("stallo motore:", app.status_var.get())

# 5) con la coda piena non e' un blocco: e' il PC che recupera, lo dice il ritardo
start_session()
app._engine_last_t = time.time() - main.TEXT_STALL_S - 2.0
with app._backlog_lock:
    app.backlog_s = 12.0
pump(1.6)
assert "engine_stall" not in app._problems, app._problems
assert "RITARDO" in app.status_var.get(), app.status_var.get()
assert app.status_lbl.cget("style") == "StatusLag.TLabel", app.status_lbl.cget("style")

# 6) il filo di lavoro che muore a sessione attiva deve dirlo
start_session()
app.worker.kill()
app.worker.join(5)
app._watch_last = 0.0
pump(1.6)
assert "worker_dead" in app._problems, list(app._problems)
assert "trascrizione ferma" in app.status_var.get(), app.status_var.get()
print("filo morto:", app.status_var.get())

# 7) il blocco del driver (audio perso) si segnala, non solo nel file di log
start_session()
app._diag_lost0 -= main.LOST_NOTE_MIN
app._watch_last = 0.0
pump(1.6)
assert "lost_audio" in app._problems, list(app._problems)
print("audio perso:", [ln for ln in win_text().split("\n") if "scartato" in ln][0])

# 8) il file di sessione non scrivibile: il testo c'e' ma non viene salvato
start_session()
app.session_path = BAD_PATH
app._append_session("00:01  prova")
pump(0.6)
assert "session_file" in app._problems, list(app._problems)
assert "testo non salvato" in app.status_var.get(), app.status_var.get()
app.session_path = None

# 9) il resoconto di fine sessione elenca i guai con le ripetizioni
start_session()
app._problem("engine", "Un blocco da 4 s non e' stato lavorato: boom.", "blocchi persi", "bad")
app._problem("translate", "Traduzione non disponibile: rete.", "traduzione ferma", "warn")
app._problem("translate", "Traduzione non disponibile: rete.", "traduzione ferma", "warn")
pump(0.6)
app.worker.kill()
app.worker.join(5)
app._stop()
pump(0.8)
report = win_text()
print("resoconto:", " | ".join(ln for ln in report.split("\n")
                              if "Resoconto" in ln or ln.strip().startswith("·")))
assert "Resoconto di questa sessione:" in report, report
assert "boom (1 volte)" not in report, "una volta sola non va contata"
assert "Traduzione non disponibile: rete. (2 volte)" in report, report
assert "Sessione conclusa · 2 avvisi in finestra" == app.status_var.get(), app.status_var.get()
assert app.status_lbl.cget("style") == "StatusBad.TLabel", app.status_lbl.cget("style")
assert app._bad == {}, app._bad

# 10) sessione senza guai: nessun resoconto, nessuna scritta d'avviso
start_session()
app.transcript.append(("00:01", "riga", ""))
app.worker.kill()
app.worker.join(5)
app._stop()
pump(0.6)
assert "Resoconto" not in win_text(), win_text()
assert app.status_lbl.cget("style") == "Status.TLabel", app.status_lbl.cget("style")

# 11) sessione muta: il testo non e' uscito e l'app deve dirlo
start_session()
app.session_start = time.time() - 120.0
app.worker.kill()
app.worker.join(5)
app._stop()
pump(0.6)
assert "nessuna riga" in win_text(), win_text()
assert app.status_var.get() == "Sessione conclusa · 1 avviso in finestra", app.status_var.get()
print("sessione muta:", [ln for ln in win_text().split("\n") if "nessuna riga" in ln][0])

# 12) un messaggio che fa eccezione non congela la finestra
start_session()
real_handler = app._handle_ui_msg


def broken_handler(msg):
    if msg[0] == "problem_clear":
        raise RuntimeError("pok")
    real_handler(msg)


app._handle_ui_msg = broken_handler
app.ui_q.put(("problem_clear", "engine"))
ticks = [0]
real_bad = app._bad_line


def count_bad():
    ticks[0] += 1
    real_bad()


app._bad_line = count_bad
pump(1.2)
assert ticks[0] > 5, "il battito si e' fermato: %d giri" % ticks[0]
assert "pok" in win_text(), win_text()
assert "finestra" in app.status_var.get(), app.status_var.get()
print("battito vivo dopo l'eccezione: %d giri, avviso: %s" % (ticks[0], app.status_var.get()))
app._handle_ui_msg = real_handler
app._bad_line = real_bad

# 12b) a riposo non ci sono stalli inventati: senza filo e senza campioni il
# contatore parte da 0 e la finestra racconterebbe un'assenza di audio da ore
start_session()
app.worker.kill()
app.worker.join(5)
app.worker = None
app.state = "running"
app._cap_last_t = 0.0
app._engine_last_t = 0.0
app._watch_last = 0.0
pump(1.6)
assert "capture_stall" not in app._problems, app._problems
assert "engine_stall" not in app._problems, app._problems
assert not any("Nessun campione" in ln for ln in win_text().split("\n")), win_text()
print("a riposo: nessuno stallo dichiarato (worker=%s, cap_last_t=%s)"
      % (app.worker, app._cap_last_t))

# 13) anche un comando dei controlli che esplode deve comparire
before = win_text()
app.report_callback_exception(RuntimeError, RuntimeError("bot"), None)
pump(0.6)
assert "bot" in app.text.get("1.0", "end"), app.text.get("1.0", "end")
assert "un comando dell'interfaccia è fallito" in app.text.get("1.0", "end")
print("comando rotto segnalato")

# 14) una sessione senza guai ma con la copia di sicurezza: niente falsi allarmi
start_session()
app._problem("engine", "Un blocco da 4 s non e' stato lavorato: boom.", "blocchi persi", "bad")
pump(0.6)
first = win_text().count("boom")
for _ in range(40):
    app._problem("engine", "Un blocco da 4 s non e' stato lavorato: boom.",
                 "blocchi persi", "bad")
pump(0.6)
assert win_text().count("boom") == first, "la finestra si riempie di righe uguali"
app.worker.kill()
app.worker.join(5)
app._stop()
pump(0.6)
assert "boom" in win_text()
print("rumore: %d righe in finestra per %d guai"
      % (win_text().count("boom"), app._problems["engine"]["count"]))

# 15) un blocco del motore durante la sessione: il pezzo perso viene detto
class NoDiag:
    def add(self, *args):
        pass


class BadEng:
    def transcribe(self, audio, **kwargs):
        raise RuntimeError("motore rotto")

    def describe(self):
        return "fake-rotto"


start_session()
app._transcribe_feed(BadEng(), None, np.zeros(4 * SR, dtype=np.float32), 4.0, NoDiag())
pump(0.6)
assert "engine" in app._problems, list(app._problems)
assert "Un blocco da 4 s non e' stato lavorato: motore rotto." in win_text(), win_text()
assert "blocchi persi" in app.status_var.get(), app.status_var.get()
print("blocco perso:", app.status_var.get())

# 16) il config che non si salva: i settaggi sembrano memorizzati, ma non lo sono
real_save_cfg = main.config.save
main.config.save = lambda cfg: OSError(28, "No space left on device")
start_session()
app._save_cfg()
pump(0.6)
main.config.save = real_save_cfg
assert "config" in app._problems, list(app._problems)
assert "il disco e' pieno" in win_text(), win_text()
print("config:", [ln for ln in win_text().split("\n") if "impostazioni" in ln][0])

# 17) la coda di una sessione fermata non deve finire nel testo di quella nuova
class OkEng:
    def transcribe(self, audio, **kwargs):
        return "parola della sessione A", "it"

    def describe(self):
        return "fake-ok"


TMP_SESSION = os.path.join(ROOT, "devtest", "out", "problems_session.txt")
if os.path.exists(TMP_SESSION):
    os.remove(TMP_SESSION)
os.makedirs(os.path.dirname(TMP_SESSION), exist_ok=True)
start_session()
app.session_stamp = "A"
app.session_path = TMP_SESSION
app._transcribe_feed(OkEng(), None, np.zeros(4 * SR, dtype=np.float32), 4.0, NoDiag(), "A")
pump(0.6)
assert "parola della sessione A" in win_text(), win_text()
# parte una sessione nuova: il testo che ancora deve arrivare da A non va nel suo file
app.session_stamp = "B"
app._transcribe_feed(OkEng(), None, np.zeros(4 * SR, dtype=np.float32), 6.0, NoDiag(), "A")
pump(0.6)
assert win_text().count("parola della sessione A") == 1, win_text()
assert [tx for _ts, tx, _tr in app.transcript].count("parola della sessione A") == 1, \
    app.transcript
with open(TMP_SESSION, encoding="utf-8") as fh:
    saved = fh.read()
assert saved.count("parola della sessione A") == 1, saved
assert "00:06" not in saved, saved
print("riga tardiva scartata, dropped =", app.dropped)
app.session_path = None
os.remove(TMP_SESSION)

app.destroy()
print("problems OK")