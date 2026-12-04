# -*- coding: utf-8 -*-
"""Perche' la trascrizione "File..." viene meglio della stessa sessione live.

Confronta, sullo STESSO audio e con lo STESSO modello, i due percorsi davvero
usati dall'app:

  file            decode_media + Engine.transcribe_file (cond_prev=True, timestamps)
  live            Segmenter (blocchi da N s tagliati sulle pause) + Engine.transcribe
                  (cond_prev=False, without_timestamps, prompt dalle ultime parole)
  live_noprompt   come live ma senza prompt
  live_filekw     blocchi live ma con i kwargs del percorso file
  live_isola      blocchi live dopo l'isolatore MDX-Net (il file non lo usa mai)
  live_10s_pin    blocchi da 10 s senza prompt

Il testo "file" fa da riferimento, quindi la sovrapposizione misura quanto live
si discosta dal file, non quale dei due sia corretto.

Uso: ./runtime/python/python.exe devtest/live_vs_file.py <file> [modello] [start] [dur]
       [--isolatore] [--lingua=en] [--sweep=4,6,8,12,15] [--map]
"""
import difflib
import os
import re
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import engine as engine_mod        # noqa: E402
import media as media_mod          # noqa: E402
import streaming as streaming_mod  # noqa: E402

PROMPT_CHARS = 120
PROMPT_MIN_DURATION = 1.0
JUNK_MARKERS = ("copy of", "subs by", "subtitles by", "transcribed by", "www.", "http")


def trim_prompt(text, limit=PROMPT_CHARS):
    return " ".join(str(text or "").split())[-limit:]


def clean(text, duration):
    text = re.sub(r"\s+", " ", text or "").strip()
    if len(text) < 2 or not re.search(r"\w", text):
        return ""
    if duration < 30 and any(m in text.lower() for m in JUNK_MARKERS):
        return ""
    return text


FILE_KW = dict(beam_size=1, temperature=0.0, vad_filter=True,
               vad_parameters=dict(threshold=0.5, min_silence_duration_ms=300,
                                   speech_pad_ms=80),
               condition_on_previous_text=True, without_timestamps=False,
               no_speech_threshold=0.6, log_prob_threshold=-1.0)
LIVE_KW = dict(FILE_KW, condition_on_previous_text=False, without_timestamps=True)


def run_file(eng, audio, language):
    segs, _lang = eng.model.transcribe(audio, language=language, **FILE_KW)
    return [clean(s.text.strip(), s.end - s.start) for s in segs]


LAST_BLOCKS = []


def run_blocked(eng, audio, language, max_segment_s=4.0, pause_s=0.4, prompt_on=True,
                file_kw=False, sep=None):
    """Ricalca _worker: Segmenter a blocchi, un transcribe per blocco."""
    blocks = []          # blocchi emessi dal Segmenter, in ordine
    LAST_BLOCKS.clear()  # per blocco: durata, rms, testo pulito ("" = scartato)
    tail = {"t": 0.0}

    def on_segment(chunk, end_time):
        blocks.append(np.asarray(chunk, dtype=np.float32))

    seg = streaming_mod.Segmenter(on_segment, sample_rate=16000, pause_s=pause_s,
                                 max_segment_s=max_segment_s)
    kw = dict(FILE_KW if file_kw else LIVE_KW)
    step = 1600
    t0 = time.time()
    for i in range(0, len(audio), step):
        seg.push(audio[i:i + step], i / 16000.0)
    seg.flush()
    out = []
    n_empty = 0
    prompt = None
    for b in blocks:
        dur = len(b) / 16000.0
        feed = sep.process(b) if sep is not None else b
        feed = np.asarray(feed, dtype=np.float32)
        if file_kw:
            segs, _l = eng.model.transcribe(feed, language=language, **kw)
            text = " ".join(s.text.strip() for s in segs if s.text and s.text.strip())
        else:
            text, _l = eng.transcribe(feed, language=language,
                                      prompt=prompt if dur >= PROMPT_MIN_DURATION else None)
        text = clean(text, dur)
        LAST_BLOCKS.append({"dur": dur,
                            "rms": float(np.sqrt(np.mean(np.square(b, dtype=np.float64)))),
                            "empty": not text, "text": text})
        if not text:
            n_empty += 1
        else:
            out.append(text)
            if prompt_on:
                prompt = trim_prompt((prompt or "") + " " + text)
    return out, len(blocks), n_empty, time.time() - t0


def report(ref, name, lines):
    ref_words = " ".join(ref).lower().split()
    words = " ".join(lines).lower().split()
    sm = difflib.SequenceMatcher(a=ref_words, b=words)
    same = sum(blk.size for blk in sm.get_matching_blocks())
    print("  %-14s parole %4d (ref %4d) | sovrapposizione %5.1f%% | righe %2d"
          % (name, len(words), len(ref_words), 100.0 * same / max(1, len(ref_words)), len(lines)))
    return words


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    want_iso = "--isolatore" in sys.argv
    lingua = None
    for arg in sys.argv[1:]:
        if arg.startswith("--lingua="):
            lingua = arg.split("=", 1)[1]
    path = args[0]
    model = args[1] if len(args) > 1 else "small"
    start = float(args[2]) if len(args) > 2 else 0.0
    dur = float(args[3]) if len(args) > 3 else 60.0

    audio, total = media_mod.decode_media(path)
    print("file %s: %.1f s a 16 kHz (uso %.1f s da %.1f s)" % (os.path.basename(path), total, dur, start))
    x = audio[int(start * 16000): int((start + dur) * 16000)]
    eng = engine_mod.Engine(model, device="cpu")
    print("engine:", eng.describe())

    ref = run_file(eng, x, lingua)
    report(ref, "file", ref)
    print("  testo file: " + " | ".join(ref[:6]) + (" ..." if len(ref) > 6 else ""))

    sweep = None
    for arg in sys.argv[1:]:
        if arg.startswith("--sweep="):
            sweep = [float(v) for v in arg.split("=", 1)[1].split(",")]

    res = {}
    if sweep is not None:
        # solo la curva lunghezza-blocco: serve a scegliere il default, non a
        # confrontare i set di keyword
        for secs in sweep:
            for tag_lingua, lab in ((lingua, "pin"), (None, "auto")):
                key = "s%g_%s" % (secs, lab)
                lines, nblocks, nempty, dt = run_blocked(eng, x, tag_lingua,
                                                         max_segment_s=secs)
                res[key] = (lines, nblocks, nempty, dt)
                report(ref, key, lines)
                print("     blocchi %d, vuoti %d, %.1f s di CPU" % (nblocks, nempty, dt))
        sys.exit(0)

    if "--map" in sys.argv:
        # mappa dei blocchi da 4 s: serve a capire se i blocchi vuoti sono
        # silenzio reale o parlato che il motore ha rifiutato
        lines, nblocks, nempty, dt = run_blocked(eng, x, lingua, max_segment_s=4.0)
        report(ref, "live", lines)
        print("== blocchi consegnati al motore (4 s, lingua %s) ==" % (lingua or "auto"))
        t = 0.0
        for b in LAST_BLOCKS:
            print("  %6.1f  %.2fs  rms %.4f  %s  %s"
                  % (t, b["dur"], b["rms"], "VUOTO" if b["empty"] else "     ",
                     b["text"][:58]))
            t += b["dur"]
        empty_s = sum(b["dur"] for b in LAST_BLOCKS if b["empty"])
        loud_e = [b["rms"] for b in LAST_BLOCKS if b["empty"]]
        loud_f = [b["rms"] for b in LAST_BLOCKS if not b["empty"]]
        def q(vals, p):
            if not vals:
                return 0.0
            s = sorted(vals)
            return s[min(len(s) - 1, int(p * (len(s) - 1)))]
        print("  audio consegnato %.1f s, vuoto %.1f s (%d/%d blocchi)"
              % (t, empty_s, nempty, nblocks))
        print("  rms blocchi vuoti: mediana %.4f, max %.4f" % (q(loud_e, 0.5), max(loud_e or [0])))
        print("  rms blocchi con testo: mediana %.4f, min %.4f" % (q(loud_f, 0.5), min(loud_f or [0])))
        sys.exit(0)
    res["live"] = run_blocked(eng, x, lingua)
    res["live_10s"] = run_blocked(eng, x, lingua, max_segment_s=10.0)
    res["live_noprompt"] = run_blocked(eng, x, lingua, prompt_on=False)
    res["live_filekw"] = run_blocked(eng, x, lingua, file_kw=True)
    res["live_10s_pin"] = run_blocked(eng, x, lingua, max_segment_s=10.0, prompt_on=False)
    for key in ("live", "live_10s", "live_noprompt", "live_filekw", "live_10s_pin"):
        lines, nblocks, nempty, dt = res[key]
        report(ref, key, lines)
        print("     blocchi %d, vuoti %d, %.1f s di CPU (%.1fx il tempo audio)"
              % (nblocks, nempty, dt, dt / (len(x) / 16000.0)))
        print("     testo: " + " | ".join(lines[:6]) + (" ..." if len(lines) > 6 else ""))

    if want_iso:
        import voice_isolator as vi_mod
        if vi_mod.model_present():
            sep = vi_mod.VoiceIsolator()
            lines, nblocks, nempty, dt = run_blocked(eng, x, lingua, sep=sep)
            report(ref, "live_isola", lines)
            print("     blocchi %d, vuoti %d, isolatore RTF %.2f, %.1f s di CPU"
                  % (nblocks, nempty, sep.rtf(), dt))
            print("     testo: " + " | ".join(lines[:6]) + (" ..." if len(lines) > 6 else ""))
        else:
            print("  live_isola: modello MDX non presente")

    # differenze concrete tra i due percorsi di produzione: i blocchi
    # "delete" dell'allineamento word-level sono il testo che live perde
    for key in ("live", "live_10s", "live_10s_pin"):
        wa = " ".join(ref).lower().split()
        wb = " ".join(res[key][0]).lower().split()
        sm = difflib.SequenceMatcher(None, wa, wb, autojunk=False)
        print("== %s: porzioni del file mai trascritte ==" % key)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "delete" and (i2 - i1) >= 4:
                print("  - [%d/%d] %s" % (i1, len(wa), " ".join(wa[i1:i2])))
