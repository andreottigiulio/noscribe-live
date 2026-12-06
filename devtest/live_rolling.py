# -*- coding: utf-8 -*-
"""Il percorso live a finestre sovrapposte, confrontato col percorso File.

Il Segmenter taglia quando scade il tetto e la frase viene spezzata a meta' (su
Nekron 52 blocchi su 54 chiudono sul tetto a 4 s). Qui si prova l'altro modo:
si trascrive una finestra da W secondi, si avanza di H secondi e si rilasciano
solo i segmenti il cui INIZIO cade nella parte nuova, tenendo il resto in attesa
della finestra successiva. L'overlap copre la parola a meta' al confine, il
timestamp decide cosa e' gia' stato detto: niente doppio e niente buco.

Uso: ./runtime/python/python.exe devtest/live_rolling.py <file> [modello] [dur] [W:H,W:H,...]
"""
import difflib
import os
import re
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import engine as engine_mod        # noqa: E402
import media as media_mod          # noqa: E402
import live_vs_file as lf          # noqa: E402

SR = 16000
# un segmento non viene rilasciato finche' non e' chiuso con margine dentro la
# finestra: se finisce a 0,2 s dalla fine puo' essere stato tagliato a meta'
SAFETY = 0.75


def rolling(eng, audio, language, win_s, hop_s, prompt_on=True):
    """Ricalca cosa potrebbe fare il worker: rilascia frasi via via, non alla fine."""
    emitted = []
    times = []          # secondo di audio in cui la frase e' davvero finita
    cursor = 0.0        # audio gia' coperto dal testo rilasciato
    pending = []        # segmenti visti ma non ancora confermati
    prompt = None
    cpu = 0.0
    nwin = 0
    total = len(audio) / SR
    for start in np.arange(0.0, total, hop_s):
        win = audio[int(start * SR): int((start + win_s) * SR)]
        if len(win) < int(1.0 * SR):
            break
        nwin += 1
        kw = dict(lf.LIVE_KW)
        kw["without_timestamps"] = False
        if prompt_on and prompt:
            kw["initial_prompt"] = prompt
        if language and language != "auto":
            kw["language"] = language
        t0 = time.time()
        segs, _lang = eng.model.transcribe(win.astype(np.float32), **kw)
        cpu += time.time() - t0
        for s in segs:
            text = lf.clean((s.text or "").strip(), s.end - s.start)
            a, b = s.start + start, s.end + start
            if not text or b <= cursor + 0.1:
                continue
            if any(text == p["text"] and abs(p["start"] - a) < 0.5 for p in pending):
                continue
            pending.append({"text": text, "start": a, "end": b})
        # conferma cio' che e' chiuso con margine dentro la finestra
        limit = start + win_s - SAFETY
        pending.sort(key=lambda p: p["start"])
        while pending and pending[0]["end"] <= limit:
            seg = pending.pop(0)
            if seg["start"] < cursor - 0.25:
                continue   # a meta' su un testo gia' rilasciato: perso per definizione
            emitted.append(seg["text"])
            times.append(seg["end"])
            cursor = max(cursor, seg["end"])
            if prompt_on:
                prompt = seg["text"][-lf.PROMPT_CHARS:]
    for seg in sorted(pending, key=lambda p: p["start"]):
        if seg["start"] >= cursor - 0.25:
            emitted.append(seg["text"])
            times.append(seg["end"])
    return emitted, nwin, cpu, times


def report_latency(times, win_s, hop_s):
    """Quanto tardi arriva una frase rispetto a quando finisce nell'audio."""
    if not times:
        return 0.0, 0.0
    lats = [max(0.0, (int(t / hop_s) + 1) * hop_s + win_s - t) for t in times]
    return sum(lats) / len(lats), max(lats)


if __name__ == "__main__":
    # le coppie W:H si riconoscono dal formato, altrimenti il percorso Windows
    # (con i due punti in "C:/…") verrebbe scambiato per un argomento
    def is_pair(a):
        return bool(re.match(r"^[\d.]+(:[\d.]+)?(,[\d.]+(:[\d.]+)?)*$", a))

    args = [a for a in sys.argv[1:] if not a.startswith("--") and not is_pair(a)]
    pairs = []
    for a in sys.argv[1:]:
        if is_pair(a) and ":" in a:
            for chunk in a.split(","):
                w, _, h = chunk.partition(":")
                pairs.append((float(w), float(h or 6.0)))
    pairs = pairs or [(12.0, 6.0), (15.0, 5.0), (20.0, 8.0)]
    path = args[0]
    model = args[1] if len(args) > 1 else "small"
    dur = float(args[2]) if len(args) > 2 else 213.0

    audio, total = media_mod.decode_media(path)
    x = audio[: int(dur * SR)]
    print("file: %.1f s di 16 kHz, modello %s" % (len(x) / SR, model))
    eng = engine_mod.Engine(model, device="cpu")
    print("engine:", eng.describe())

    ref = lf.run_file(eng, x, None)
    lf.report(ref, "file", ref)
    ref_words = " ".join(ref).lower().split()
    print("  tempo di riferimento (path File) misurato sotto insieme alle varianti")

    for secs in (6.0, 8.0):
        lines, nblocks, nempty, dt = lf.run_blocked(eng, x, None, max_segment_s=secs)
        lf.report(ref, "blocchi %gs" % secs, lines)
        print("     blocchi %d, vuoti %d, %.1f s di CPU (%.2fx il tempo audio)"
              % (nblocks, nempty, dt, dt / (len(x) / SR)))

    for win_s, hop_s in pairs:
        t0 = time.time()
        lines, nwin, cpu, times = rolling(eng, x, None, win_s, hop_s)
        wall = time.time() - t0
        words = lf.report(ref, "fin %gs hop %gs" % (win_s, hop_s), lines)
        lag_avg, lag_max = report_latency(times, win_s, hop_s)
        print("     finestre %d, %.1f s di CPU motore (%.2fx il tempo audio), "
              "muro %.1f s | latenza media %.1fs, max %.1fs"
              % (nwin, cpu, cpu / (len(x) / SR), wall, lag_avg, lag_max))
        print("     righe %d | testo: %s" % (len(lines), " | ".join(lines[:4])[:200]))
