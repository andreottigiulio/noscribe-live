# -*- coding: utf-8 -*-
"""Scansiona la zip di release prima di pubblicarla: niente dati personali dentro.

Serve perche' lo zip finisce su altri PC e su GitHub: una cartella di lavoro, un
nome utente o una chiave API dentro valgono come divulgazione. La lista delle
stringe sporche viene letta dal config locale (chiavi, percorso del dispositivo)
cosi' se ne accorge anche di quelle aggiunte dopo.

Uso: ./runtime/python/python.exe devtest/zip_scan.py dist/noscribe-live-YYYYMMDD-HHMM.zip
"""
import os
import re
import sys
import json
import zipfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ALLOWED_TOP = {"app", "launcher", "vendor", "noScribeLive.exe", "README.md", "timeline.md",
               "requirements.txt", "requirements-gpu.txt", "setup.ps1", "start.cmd"}
FORBIDDEN = re.compile(r"config\.json|handoff|devtest|^runtime/|^models/|^transcripts/|^logs/"
                       r"|__pycache__|\.pyc$|\.pdb$|\.incomplete$", re.I)
# pattern generici di percorso/identita' della macchina di sviluppo
DIRTY = [rb"Users\\", rb"Users/", rb"C:\\Users", rb"C:/Users", rb"\\\\", rb"Documents\\Qoder",
         rb"Documents/Qoder"]


def local_secrets():
    """Valori del config di questa macchina che non devono finire nel pacchetto."""
    out = []
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
    except Exception:
        return out
    for key in ("deepl_api_key", "loopback_index", "dshow_device"):
        val = str(cfg.get(key) or "").strip()
        if len(val) >= 6 and val != "fake:fx":
            out.append((key, re.compile(re.escape(val.encode("utf-8")), re.I)))
    # il nome utente va cercato a parola isolata: "labor" e' dentro "elaborazione"
    user = os.path.basename(os.path.expanduser("~")).lower()
    if len(user) >= 4:
        out.append(("nome utente", re.compile(rb"(?<![A-Za-z])" + user.encode() + rb"(?![A-Za-z])", re.I)))
    return out


def main(path):
    if not os.path.exists(path):
        print("zip non trovata:", path)
        return 2
    z = zipfile.ZipFile(path)
    names = [n for n in z.namelist() if not n.endswith("/")]
    size = os.path.getsize(path)
    print("zip:", os.path.basename(path), "|", size, "byte |", len(names), "file")
    top = sorted({n.split("/")[0] for n in names})
    unexpected = [t for t in top if t not in ALLOWED_TOP]
    print("radici:", top)
    bad_entries = [n for n in names if FORBIDDEN.search(n)]
    print("elementi vietati:", bad_entries or "nessuno")

    secrets = local_secrets()
    hits = []
    for n in names:
        data = z.read(n)
        for pat in DIRTY:
            if pat.lower() in data.lower():
                hits.append((n, pat.decode("ascii", "replace"), 0))
        for label, rx in secrets:
            m = rx.search(data)
            if m:
                hits.append((n, label, m.start()))
    for n, label, at in hits[:20]:
        print("  SPORCO:", n, "->", label, "|", (z.read(n)[max(0, at - 60):at + 60]
                                                 .decode("utf-8", "replace").replace("\n", " ") if at else ""))
    print("occorrenze sporche:", len(hits) or "nessuna")
    ok = not bad_entries and not unexpected and not hits
    print("SCAN " + ("OK" if ok else "DA SISTEMARE"))
    return 0 if ok else 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
