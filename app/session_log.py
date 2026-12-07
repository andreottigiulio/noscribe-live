# -*- coding: utf-8 -*-
"""Un file di log per sessione: l'ultimo racconta cosa e' successo davvero.

`logs/app.log` cresce all'infinito e mescola sessioni diverse; qui ogni Avvia
apre `logs\\sessione-<timbro>.log` (lo stesso timbro dei file `transcripts\\`) e
li scrive dentro tutti i messaggi del programma di *quella* sessione: motore,
sorgente, profilo, ogni chunk lavorato, gli avvisi e il riepilogo finale. Cosi'
per spiegare un comportamento basta mandare un file solo.

Le righe vengono ripulite da percorsi assoluti e chiavi API prima di scriverle:
il registro e' fatto per essere spedito.
"""

import glob
import logging
import os
import re
import time

PREFIX = "sessione-"
SUFFIX = ".log"
KEEP = 20
_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_STAMP = "%H:%M:%S"

# un percorso Windows/POSIX con almeno una cartella: resta solo il nome finale
_PATH = re.compile(r"(?:[A-Za-z]:)?(?:[\\/][\w .@()+\-]+){2,}[\\/](?P<last>[\w .@()+\-]+)")
_KEYS = (
    # "Authorization: DeepL-Auth-Key <chiave>" e gli header equivalenti
    re.compile(r"((?:DeepL-Auth-Key|Bearer|Basic)\s+)\S+", re.I),
    re.compile(r"((?:auth[_ -]?key|api[_ -]?key|secret|token)[\"']?\s*[:=]\s*)\S+", re.I),
    re.compile(r"(authorization[\"']?\s*[:=]\s*).+", re.I),
    # una chiave DeepL che compare nuda, e i token GitHub
    re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(:[a-z]{2})?\b", re.I),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{16,}\b"),
)


def _mask(match):
    return (match.group(1) + "••••") if match.groups() else "••••"


def redact(text):
    """Niente percorsi di casa e niente chiavi nel registro."""
    text = _PATH.sub(lambda m: os.path.join("…", m.group("last")), text or "")
    for rx in _KEYS:
        text = rx.sub(_mask, text)
    return text


class SessionLogHandler(logging.Handler):
    """Raccoglie i messaggi del programma mentre la sessione e' aperta."""

    def __init__(self, path):
        logging.Handler.__init__(self, level=logging.INFO)
        self.setFormatter(logging.Formatter(_FORMAT, _STAMP))
        self.path = path
        self.lines = 0
        self.error = None
        self._fh = None
        try:
            self._fh = open(path, "w", encoding="utf-8")
        except OSError as exc:
            self.error = exc
            self.path = None

    def write(self, text):
        """Una riga già formattata (intestazione, pie' di pagina)."""
        if self._fh is None:
            return
        try:
            self._fh.write(redact(text).rstrip("\n") + "\n")
            self._fh.flush()
            self.lines += 1
        except OSError:
            pass

    def emit(self, record):
        if self._fh is None:
            return
        try:
            self._fh.write(redact(self.format(record)) + "\n")
            self._fh.flush()
            self.lines += 1
        except Exception:
            # un registro che non si scrive non deve mai fermare la trascrizione
            pass

    def close(self):
        if self._fh is not None:
            try:
                self._fh.close()
            except OSError:
                pass
            self._fh = None
        logging.Handler.close(self)


def prune(logs_dir, keep=KEEP):
    """Tiene gli ultimi `keep` registri: uno per sessione non deve riempire il disco."""
    if keep <= 0:
        return 0
    files = sorted(glob.glob(os.path.join(logs_dir, PREFIX + "*" + SUFFIX)))
    removed = 0
    for old in files[:-keep]:
        try:
            os.remove(old)
            removed += 1
        except OSError:
            pass
    return removed


def start(logs_dir, stamp, header=()):
    """Apre il registro della sessione e lo aggancia al logger globale."""
    prune(logs_dir, KEEP - 1)   # uno lo occupa il file che sto per creare
    handler = SessionLogHandler(os.path.join(logs_dir, PREFIX + stamp + SUFFIX))
    for line in header:
        handler.write(line)
    if handler._fh is not None:
        logging.getLogger().addHandler(handler)
    return handler


def stop(handler, footer=()):
    """Scrive il pie' di pagina e stacca il registro: da qui in poi e' solo app.log."""
    if handler is None:
        return None
    try:
        for line in footer:
            handler.write(line)
        handler.write("— registro chiuso %s · %d righe"
                      % (time.strftime("%H:%M:%S"), handler.lines))
    finally:
        root = logging.getLogger()
        if handler in root.handlers:
            root.removeHandler(handler)
        path = handler.path
        handler.close()
    return path
