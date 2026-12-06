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
       [--isolatore] [--lingua=en] [--sweep=4,6,8] [--var=nivad:vad=0] [--iso=6] [--map=4]
       [--cuts]            solo il Segmenter: come chiudono i blocchi
       --var accetta: vad=0/1, pad=N, pause=S, no_speech=S,
                     prompt=0 (niente prompt-trascina), ts=1 (con i timestamp),
                     cond=0/1 (condition_on_previous_text)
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


VOC_WORDS = 24


def vocab_prompt(lines, limit=VOC_WORDS):
    """Parole distinte delle ultime righe: vocabolario senza frasi da ripetere."""
    seen = []
    for line in lines[-4:]:
        for word in line.split():
            w = word.strip(",.!?;:\"'")
            if w and w.lower() not in {s.lower() for s in seen}:
                seen.append(w)
    return " ".join(seen[-limit:])


def run_blocked(eng, audio, language, max_segment_s=4.0, pause_s=0.4, prompt_on=True,
                file_kw=False, sep=None, vad=True, pad=80, no_speech=0.6,
                ts=None, cond=None, pk="tail"):
    """Ricalca _worker: Segmenter a blocchi, un transcribe per blocco.

    ts/cond, se dati, scavalcano LIVE_KW senza toccare il resto (sono le due
    differenze fixe tra percorso file e percorso live). pk e' la forma del
    prompt: tail = ultime 120 caratteri (com'e' oggi), off = nessuno,
    voc = vocabolario di parole distinte (aiuta i termini senza ripetere frasi).
    """
    blocks = []          # blocchi emessi dal Segmenter, in ordine
    LAST_BLOCKS.clear()  # per blocco: durata, rms, testo pulito ("" = scartato)
    tail = {"t": 0.0}

    def on_segment(chunk, end_time):
        blocks.append(np.asarray(chunk, dtype=np.float32))

    seg = streaming_mod.Segmenter(on_segment, sample_rate=16000, pause_s=pause_s,
                                  max_segment_s=max_segment_s)
    kw = dict(FILE_KW if file_kw else LIVE_KW)
    kw.update(vad_filter=vad, no_speech_threshold=no_speech)
    kw["vad_parameters"] = dict(kw["vad_parameters"], speech_pad_ms=pad)
    if ts is not None:
        kw["without_timestamps"] = not ts
    if cond is not None:
        kw["condition_on_previous_text"] = bool(cond)
    direct = bool(file_kw or not vad or pad != 80 or no_speech != 0.6
                  or ts is not None or cond is not None or pk != "tail")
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
        if direct or prompt_on:
            # Engine.transcribe fissa pad e soglie e non accetta prompt (l'app
            # non lo usa piu'): per le varianti e per il confronto col prompt
            # si va direttamente al modello, con gli stessi keyword di LIVE_KW
            use_kw = dict(kw)
            if prompt_on and dur >= PROMPT_MIN_DURATION and prompt:
                use_kw["initial_prompt"] = prompt
            if language and language != "auto":
                use_kw["language"] = language
            segs, _l = eng.model.transcribe(feed, **use_kw)
            text = " ".join(s.text.strip() for s in segs if s.text and s.text.strip())
        else:
            text, _l = eng.transcribe(feed, language=language)
        text = clean(text, dur)
        LAST_BLOCKS.append({"dur": dur,
                            "rms": float(np.sqrt(np.mean(np.square(b, dtype=np.float64)))),
                            "empty": not text, "text": text})
        if not text:
            n_empty += 1
        else:
            out.append(text)
            if prompt_on and pk == "tail":
                prompt = trim_prompt((prompt or "") + " " + text)
            elif prompt_on and pk == "voc":
                prompt = vocab_prompt(out)
    return out, len(blocks), n_empty, time.time() - t0


def cut_stream(audio, cap, pause_s=0.4):
    blocks = []
    seg = streaming_mod.Segmenter(lambda a, t: blocks.append(np.asarray(a, np.float32)),
                                  sample_rate=16000, pause_s=pause_s, max_segment_s=cap)
    for i in range(0, len(audio), 1600):
        seg.push(audio[i:i + 1600], (i + 1600) / 16000.0)
    seg.flush()
    return blocks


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
    variants = [("", {})]
    for arg in sys.argv[1:]:
        if arg.startswith("--sweep="):
            sweep = [float(v) for v in arg.split("=", 1)[1].split(",")]
        if arg.startswith("--var="):
            # varianti nominate: nome:vad=0,pad=250,pause=0.6,no_speech=0.8
            name, _, rest = arg.split("=", 1)[1].partition(":")
            opts = {}
            for kv in rest.split(","):
                if not kv.strip():
                    continue
                k, _, v = kv.partition("=")
                k = k.strip()
                if k == "pk":
                    opts[k] = v.strip()
                else:
                    opts[k] = (v.strip() == "1") if k == "vad" else (
                        float(v) if "." in v else int(v))
            variants.append((name, opts))

    if "--cuts" in sys.argv:
        # senza motore: quanti blocchi chiudono sul tetto (taglio duro) e con
        # che energia residua, per capire se la frase viene interrotta
        print("== chiusure per tetto, da 4 a 15 s ==")
        for cap in (4.0, 6.0, 8.0, 12.0, 15.0):
            got = []

            def on_cut(chunk, end_time, got=got):
                a = np.asarray(chunk, dtype=np.float32)
                med = float(np.median([np.sqrt(np.mean(np.square(a[i:i + 1600], dtype=np.float64)))
                                       for i in range(0, len(a) - 1600, 1600)] or [0]))
                tail = float(np.sqrt(np.mean(np.square(a[-1920:], dtype=np.float64)))) if len(a) > 1920 else 0.0
                got.append((len(a) / 16000.0, tail, med))

            seg = streaming_mod.Segmenter(on_cut, sample_rate=16000, pause_s=0.4,
                                          max_segment_s=cap)
            for i in range(0, len(x), 1600):
                seg.push(x[i:i + 1600], i / 16000.0)
            seg.flush()
            hard = [g for g in got if g[0] >= cap - 0.05]
            loud = [g for g in hard if g[1] >= 0.6 * max(g[2], 1e-9)]
            print("  cap %2gs: %d blocchi, %d chiusi dal tetto (%d con voce in coda), "
                  "dur media %.2fs" % (cap, len(got), len(hard), len(loud),
                                       sum(g[0] for g in got) / max(1, len(got))))
        sys.exit(0)

    res = {}
    if sweep is not None:
        # ogni tetto viene provato con le varianti date con --var
        for secs in sweep:
            for tag, opts in variants:
                key = "cap%g_%s" % (secs, tag or "duro")
                lines, nblocks, nempty, dt = run_blocked(
                    eng, x, lingua, max_segment_s=secs,
                    pause_s=float(opts.get("pause", 0.4)),
                    prompt_on=bool(opts.get("prompt", 1)),
                    pk=str(opts.get("pk", "tail")),
                    ts=(None if opts.get("ts") is None else int(opts.get("ts"))),
                    cond=(None if opts.get("cond") is None else int(opts.get("cond"))),
                    vad=bool(opts.get("vad", True)), pad=int(opts.get("pad", 80)),
                    no_speech=float(opts.get("no_speech", 0.6)))
                report(ref, key, lines)
                print("     blocchi %d, vuoti %d, %.1f s di CPU" % (nblocks, nempty, dt))
        sys.exit(0)

    if "--map" in sys.argv:
        # mappa dei blocchi: serve a capire se i blocchi vuoti sono silenzio
        # reale o parlato che il motore ha rifiutato
        map_secs = 4.0
        for arg in sys.argv[1:]:
            if arg.startswith("--map="):
                map_secs = float(arg.split("=", 1)[1])
        lines, nblocks, nempty, dt = run_blocked(eng, x, lingua, max_segment_s=map_secs)
        report(ref, "live", lines)
        print("== blocchi consegnati al motore (%g s, lingua %s) ==" % (map_secs, lingua or "auto"))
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

    if "--auto" in sys.argv:
        # ricalca il filo di lavoro: Probe sui primi 36 s, verdetto acustico a 12 s,
        # prova col motore alla fine del buffer, e poi la sessione intera coi tagli scelti
        import preanalysis as pre_mod
        probe = pre_mod.Probe()
        cap, pause, v = 4.0, 0.4, None
        for b_ in cut_stream(x, 4.0):
            probe.push(b_)
            if not probe.done:
                continue
            if v is None:
                v = probe.verdict()
                cap, pause = v["segment_seconds"] or 4.0, v["pause_seconds"]
                base, n0, e0, d0 = run_blocked(eng, x, lingua)
                report(ref, "default", base)
                print("     blocchi %d, vuoti %d, %.1f s di CPU" % (n0, e0, d0))
                print("  profilo: %s · cap %s pausa %s (%s)"
                      % (v["profile"], v["segment_seconds"], pause, v["reason"]))
                if v["profile"] == "parlato":
                    break
            if probe.trial_ready:
                t_trial = time.time()
                best = pre_mod.trial(eng, probe.audio, lingua, pause_s=pause, prefer=cap)
                # il costo reale della prova: 4 tetti x 36 s di audio, e dal vivo
                # gira in un thread aparte quindi la coda si allunga
                print("  prova motore: cap %s (cambiato %s) | %.0f s di CPU | %s"
                      % (best and best["cap"], best and best["changed"],
                         time.time() - t_trial, best and best["scores"]))
                if best and best["changed"]:
                    cap = best["cap"]
                # come fa il filo di lavoro: se Lingua e' Auto il profilo la inchioda
                if not lingua:
                    lang, conf = eng.detect_language(probe.audio)
                    if lang and conf >= 0.6:
                        lingua = lang
                        print("  lingua provata: %s (%.0f%%)" % (lang, conf * 100))
                break
        lines, nblocks, nempty, dt = run_blocked(eng, x, lingua,
                                        max_segment_s=cap, pause_s=pause)
        report(ref, "auto", lines)
        print("     blocchi %d, vuoti %d, %.1f s di CPU" % (nblocks, nempty, dt))
        sys.exit(0)

    iso_at = None
    for arg in sys.argv[1:]:
        if arg.startswith("--iso="):
            iso_at = float(arg.split("=", 1)[1])
    if iso_at is not None:
        # l'isolatore MDX lavora sulla voce ma viene applicato anche quando il
        # sottofondo E' la voce (canzoni): qui si misura quanto costa
        import voice_isolator as vi_mod
        if not vi_mod.model_present():
            print("  modello MDX non presente")
            sys.exit(0)
        sep = vi_mod.VoiceIsolator()
        np_on = "--noprompt" in sys.argv
        for clean_key, isolated in (("pulito", False), ("isolato", True)):
            key = "iso%g_%s" % (iso_at, clean_key)
            lines, nblocks, nempty, dt = run_blocked(
                eng, x, lingua, max_segment_s=iso_at, sep=sep if isolated else None,
                prompt_on=not np_on)
            report(ref, key, lines)
            print("     blocchi %d, vuoti %d, isolatore RTF %.2f, %.1f s di CPU"
                  % (nblocks, nempty, sep.rtf(), dt))
            print("     testo: " + " | ".join(lines[:4]) + (" ..." if len(lines) > 4 else ""))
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
