# -*- coding: utf-8 -*-
"""Registro per sessione: ogni Avvia ha il suo file, pronto da mandare.

Si verifica che il file esista con il timbro della sessione, che dentro finiscano
i messaggi di *tutti* i moduli (non solo dell'app), che il pie' di pagina riassuma
i conteggi, che non ci siano percorsi di casa ne' chiavi API, e che il registro
si stacchi davvero alla fine (una sessione successiva non scrive nel file vecchio).

Uso: ./runtime/python/python.exe devtest/session_log_test.py
"""
import atexit
import glob
import logging
import os
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import main  # noqa: E402
import session_log  # noqa: E402

main.update_mod.check = lambda current=None: None
main.messagebox.showerror = lambda *a, **k: None
main.messagebox.showwarning = lambda *a, **k: None

CFG_PATH = os.path.join(ROOT, "config.json")
CFG_BACKUP = open(CFG_PATH, "rb").read() if os.path.exists(CFG_PATH) else None
LOGS = os.path.join(ROOT, "devtest", "out", "logs-test")
# i registri di test non finiscono nel logs/ reale dell'utente
main.config.LOGS_DIR = LOGS


def _cleanup():
    for path in glob.glob(os.path.join(LOGS, "sessione-*.log")):
        try:
            os.remove(path)
        except OSError:
            pass
    if CFG_BACKUP is not None:
        open(CFG_PATH, "wb").write(CFG_BACKUP)
        print("config.json ripristinato com'era all'ingresso")


atexit.register(_cleanup)

os.makedirs(LOGS, exist_ok=True)
for old in glob.glob(os.path.join(LOGS, "*")):
    os.remove(old)

app = main.App()
app.withdraw()
logging.getLogger().setLevel(logging.INFO)


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def pump(seconds):
    """Fa girare la coda UI: i guai si contano quando il pump li legge."""
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.02)


# 1) l'intestazione racconta il PC e le scelte senza chiedere niente
stamp = time.strftime("%Y%m%d-%H%M%S")
app._begin_session_log("diretta", "large-v3-turbo", "cuda", audio_index=4,
                       source_mode="loopback",
                       tr_cfg={"provider": "deepl", "target": "IT", "key": "x"},
                       stamp=stamp)
path = os.path.join(LOGS, "sessione-%s.log" % stamp)
assert app.session_log is not None and app.session_log.path == path, app.session_log
text = read(path)
assert "registro sessione (diretta)" in text, text
for needle in ("noScribe Live v", "motore: modello large-v3-turbo · cuda",
               "sorgente: loopback · indice 4", "blocco max", "profilo auto",
               "traduzione: deepl → IT · chiave presente", "core"):
    assert needle in text, "manca «%s» in:\n%s" % (needle, text)
assert app.session_log in logging.getLogger().handlers, "handler non agganciato"
print("intestazione: PC, motore, sorgente, tagli e opzioni")

# 2) ogni modulo finisce nel registro, non solo "app"
logging.getLogger("wasapi").info("loopback nativo open: device={GUID} sr=16000")
logging.getLogger("engine").info("engine ready: model=large-v3 device=cuda compute=float16")
logging.getLogger("preanalysis").info("profilo: finestra 12.0s, {'voiced': 82.3}")
text = read(path)
for needle in ("loopback nativo open", "engine ready", "profilo: finestra"):
    assert needle in text, "messaggio di un altro modulo non nel registro: %s" % needle
print("moduli: engine, wasapi e preanalysis finiscono tutti nello stesso file")

# 3) niente percorsi di casa e niente chiavi
logging.getLogger("app").info(
    "audio sessione salvato: C:\\Users\\Paperino\\Desktop\\noscribe\\transcripts\\sessione-1.ogg")
logging.getLogger("app").info(
    "POST https://api-free.deepl.com auth_key=12345678-1234-4321-abcd-1234567890ab:fx ok")
logging.getLogger("app").info("token ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890")
text = read(path)
assert "Paperino" not in text, "il nome utente e' nel registro:\n%s" % text
assert "12345678-1234" not in text and "ghp_ABCDEF" not in text, "chiave nel registro"
assert "auth_key=••••" in text, text
assert "sessione-1.ogg" in text, "il nome del file deve restare leggibile"
print("privacy: percorsi ridotti al nome, chiavi e token mascherati")

# 4) il pie' di pagina riassume i conteggi
app.session_start = time.time() - 42.0
app.transcript = [("0:01", "una riga", None)]
app.audio_diag = main.audio_diag_mod.AudioDiag()
app.audio_diag.add("seg_samples", 42 * 16000)
app.audio_diag.add("engine_in", 11 * 16000)
app.audio_diag.add("seg_drop_pre", 31 * 16000)
app.audio_diag.add("engine_chunks", 12)
app._problem("engine", "Un blocco da 4 s non e' stato lavorato: boom.", "blocchi persi", "bad")
app.perf = main.perf_mod.Perf()
app.perf.add("motore", 3.5, 20.0)
app.perf.add("cattura", 0.2, 42.0)
pump(0.5)
out = app._end_session_log()
assert out == path, out
text = read(path)
assert "--- fine del registro ---" in text, text[-600:]
assert "durata 42" in text and "1 righe di testo" in text, text
assert "12 blocchi al motore" in text, text
assert "31.0 s scartati come pre-roll" in text, text
assert "11.0 s dati al motore" in text, text
assert "boom" in text, "il guaio aperto deve restare nel registro"
assert "tempi per stadio:" in text, text[-800:]
assert "motore di trascrizione 3.5s" in text and "x rt" in text, text[-800:]
assert "cattura audio 0.2s" in text, text[-800:]
print("tempi per stadio: nel registro anche con il pannello Prestazioni chiuso")
assert "registro chiuso" in text and "righe" in text, text[-200:]
print("pie' di pagina: durata, righe, pre-roll perso, audio al motore, avvisi")

# 5) staccato davvero: le righe successive non finiscono nel file vecchio
before = len(read(path))
logging.getLogger("app").info("riga della sessione dopo")
assert len(read(path)) == before, "il registro vecchio continua a scrivere"
assert app.session_log not in logging.getLogger().handlers, "handler non staccato"
app._end_session_log()  # idempotente
print("chiusura: il file e' fermo e _end_session_log() due volte non da' guai")

# 6) una seconda sessione apre un file nuovo
stamp2 = time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() + 2))
app._begin_session_log("diretta", "tiny", "cpu", source_mode="virtual", stamp=stamp2)
path2 = os.path.join(LOGS, "sessione-%s.log" % stamp2)
assert app.session_log.path == path2 and path2 != path
logging.getLogger("app").info("seconda sessione")
assert "seconda sessione" in read(path2)
assert "seconda sessione" not in read(path), "la nuova sessione scrive nel registro vecchio"
app._end_session_log()

# 7) il resoconto in finestra dice quale file mandare
app.session_stamp = stamp2
app.transcript = []
app._report_done = False
app._session_open = True
app._session_problem_summary()
window = app.text.get("1.0", "end")
assert "sessione-%s.log" % stamp2 in window, window[-500:]
assert "logs\\" in window, window[-500:]
print("finestra: il resoconto nomina il file del registro")

# 8) registro non scrivibile: l'app lo dice e la sessione continua
occupato = os.path.join(LOGS, "occupato.txt")
with open(occupato, "w", encoding="utf-8") as fh:
    fh.write("non e' una cartella\n")
real_logs = main.config.LOGS_DIR
main.config.LOGS_DIR = occupato          # aprire «occupato/sessione-x.log» fallisce sempre
app.session_stamp = "bloccato"
app._begin_session_log("diretta", "tiny", "cpu", source_mode="loopback", stamp="bloccato")
pump(0.5)
assert app.session_log is not None, "il registro deve essere provato comunque"
assert app.session_log.path is None, "la cartella bloccata non e' un errore?"
assert "session_log" in app._problems, app._problems
assert app.session_log not in logging.getLogger().handlers, "handler rotto agganciato"
logging.getLogger("app").info("riga dopo il registro rotto")
app._end_session_log()
main.config.LOGS_DIR = real_logs
del app._problems["session_log"]
app._problem_order.remove("session_log")
print("cartella bloccata: avviso in finestra e sessione che prosegue")

# 9) ai vecchi registri si pensa da soli
for i in range(session_log.KEEP + 6):
    with open(os.path.join(LOGS, "sessione-20260101-00%03d.log" % i), "w",
              encoding="utf-8") as fh:
        fh.write("vecchio\n")
left = sorted(glob.glob(os.path.join(LOGS, "sessione-*.log")))
app.session_stamp = "prune"
app._begin_session_log("diretta", "tiny", "cpu", stamp="prune")
app._end_session_log()
kept = sorted(glob.glob(os.path.join(LOGS, "sessione-*.log")))
assert len(kept) <= session_log.KEEP, "la cartella cresce all'infinito: %d file" % len(kept)
assert len(kept) < len(left), "nessuna pulizia dei registri vecchi"
print("rotazione: %d registri prima, %d dopo (massimo %d)"
      % (len(left), len(kept), session_log.KEEP))

# 10) i tempi per stadio ci sono anche senza aprire il pannello
app.perf = None
app.state = "running"
app._open_perf()
first = app.perf
first.add("motore", 1.0, 4.0)
app._close_perf()
assert app.perf is first, "chiudere il pannello a sessione attiva azzera i contatori"
app.state = "idle"
app._open_perf()
assert app.perf is first, "riaprire il pannello deve leggere gli stessi numeri"
app._close_perf()
assert app.perf is None, "a sessione ferma gli stage tornano a costo zero"
print("prestazioni: contatori sempre attivi durante la sessione, pannello opzionale")

# 11) redact() da sola, sui casi sporchi
assert session_log.redact("D:\\Users\\Mind\\Desktop\\x\\a.ogg").endswith("a.ogg")
assert "Mind" not in session_log.redact("D:\\Users\\Mind\\Desktop\\x\\a.ogg")
assert "secret" not in session_log.redact("Authorization: DeepL-Auth-Key secret")
assert session_log.redact("nessun percorso qui") == "nessun percorso qui"
assert session_log.redact(None) == ""
print("redact: nomi file salvati, utenti e chiavi cancellati")

app._quit()
print("session_log OK")
