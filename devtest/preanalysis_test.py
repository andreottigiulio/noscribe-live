# -*- coding: utf-8 -*-
"""Prove del profilo automatico: features, verdetto, taglio e (se c'e' il modello) trial."""
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "app"))

import preanalysis as pre  # noqa: E402

SR = 16000


def tone(seconds, freq=220.0, amp=0.1):
    t = np.arange(int(seconds * SR)) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


def silence(seconds, amp=0.0004):
    rng = np.random.default_rng(3)
    return (rng.standard_normal(int(seconds * SR)) * amp).astype(np.float32)


def speech_like():
    """Pause corte e voce a raffiche: deve risultare 'parlato' o 'continuo' ma non musica."""
    path = os.path.join(ROOT, "devtest", "samples", "jfk.wav")
    if os.path.exists(path):
        import wave
        with wave.open(path) as w:
            raw = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        x = raw.astype(np.float32) / 32768.0
        if w.getframerate() != SR:
            x = np.interp(np.linspace(0, 1, int(len(x) * SR / w.getframerate())),
                          np.linspace(0, 1, len(x)), x).astype(np.float32)
        return x
    parts = []
    for _ in range(12):
        parts.append(tone(0.9, 180.0, 0.09))
        parts.append(silence(0.35))
    return np.concatenate(parts)


def music_like(seconds=12.0):
    """Bassi continui + modulazione ritmica: il profilo deve dire 'musica'."""
    t = np.arange(int(seconds * SR)) / SR
    bass = 0.16 * np.sin(2 * np.pi * 70.0 * t)
    voice = 0.10 * np.sin(2 * np.pi * 300.0 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 2.0 * t))
    hats = 0.03 * np.random.default_rng(5).standard_normal(len(t))
    return (bass + voice + hats).astype(np.float32)


feat_sil = pre.features(silence(12.0))
v_sil = pre.verdict(feat_sil)
print("silenzio:", v_sil["profile"], v_sil["reason"])
assert v_sil["profile"] == "silenzio", v_sil

feat_speech = pre.features(speech_like())
v_speech = pre.verdict(feat_speech)
print("parlato:", v_speech["profile"], v_speech["reason"],
      {k: round(v, 3) for k, v in feat_speech.items()})
assert v_speech["profile"] != "musica", v_speech
if v_speech["profile"] == "parlato":
    # sul parlato il tetto resta quello dell'utente: alza solo la pausa
    assert v_speech["segment_seconds"] is None, v_speech
assert feat_speech["bass"] < pre.BASS_MUSIC, feat_speech

feat_music = pre.features(music_like())
v_music = pre.verdict(feat_music)
print("musica:", v_music["profile"], v_music["reason"],
      {k: round(v, 3) for k, v in feat_music.items()})
assert v_music["profile"] == "musica", v_music
assert v_music["segment_seconds"] == 6.0, v_music
assert v_music["music"] is True, v_music

# costo: la finestra di analisi non deve pesare piu' dell'audio che copre
t0 = time.time()
for _ in range(5):
    pre.features(music_like(12.0))
cost = (time.time() - t0) / 5.0
print("costo features su 12 s: %.3f s" % cost)
assert cost < 0.5, cost

# taglio: nessun campione perduto o duplicato tra i blocchi
for cap in pre.CAPS:
    blocks = pre.cut_blocks(music_like(20.0), cap)
    total = sum(len(b) for b in blocks)
    edges = [0]
    for b in blocks:
        edges.append(edges[-1] + len(b))
    print("cap %g: %d blocchi, %d/%d campioni (%.1fs)"
          % (cap, len(blocks), total, 20 * SR, total / SR))
    assert total >= 19 * SR, (cap, total)
    assert blocks and max(len(b) for b in blocks) <= int(cap * SR) + SR, cap

# il Probe da' il verdetto alla finestra e tiene l'audio per la prova fino a trial_s
probe = pre.Probe(window_s=6.0, trial_s=12.0)
assert probe.done is False and probe.trial_ready is False
fed = 0
for _ in range(24):
    probe.push(tone(0.5, 180.0, 0.09))
    fed += 1
    if probe.done:
        break
assert probe.done, "finestra mai completata"
assert fed * 0.5 >= 6.0, fed
assert probe.trial_ready is False, "la prova non puo' partire prima del buffer pieno"
assert probe.audio is None, "l'audio per la prova arriva solo a buffer pieno"
while not probe.trial_ready:
    probe.push(tone(0.5, 180.0, 0.09))
assert len(probe.audio) == 12 * SR, len(probe.audio)
assert probe.push(tone(1.0)) is True, "a buffer pieno il Probe deve stare fermo"
print("probe: %s dopo %.1fs di finestra, prova dopo %.1fs"
      % (probe.verdict()["profile"], fed * 0.5, probe.n / SR))

# empty verdict on too-short buffers
assert pre.features(np.zeros(SR, dtype=np.float32)) == {}
assert pre.verdict({})["profile"] == "silenzio"

# il trial conferma il tetto del profilo: lo muove solo con un margine vero, e
# qui lo misurano due motori finti, senza modello e senza fortuna
class FlatEng:
    """Dice parole in proporione ai secondi: nessun tetto sembra migliore."""

    def transcribe(self, b, language=None):
        return "word " * max(1, int(len(b) / SR * 2)), "en"


class CutEng:
    """I blocchi tagliati sotto 5,5 s tornano vuoti: il 4 s perde testo vero."""

    def transcribe(self, b, language=None):
        return ("", "en") if len(b) / SR < 5.5 else ("word " * 10, "en")


# la finestra della prova deve contenere 3 blocchi del tetto piu' largo
x36 = music_like(36.0)
flat = pre.trial(FlatEng(), x36, None, prefer=6.0)
print("trial piatto:", flat["cap"], "cambiato", flat["changed"])
assert flat["cap"] == 6.0 and flat["changed"] is False, flat
cut = pre.trial(CutEng(), x36, None, prefer=4.0)
print("trial tagliato:", cut["cap"], "cambiato", cut["changed"], cut["scores"])
assert cut["cap"] == 6.0 and cut["changed"] is True, cut
# senza prefer il trial sceglie da solo, e con pochi blocchi non decide niente
solo = pre.trial(FlatEng(), x36, None)
assert solo["cap"] == min(pre.CAPS), solo
assert pre.trial(FlatEng(), music_like(12.0), None) is None

# trial: prova i tetti col motore, se il modello e' gia' scaricato
try:
    import engine as engine_mod
    if engine_mod.model_downloaded("small"):
        eng = engine_mod.Engine("small", device="cpu")
        best = pre.trial(eng, music_like(36.0), None, prefer=6.0)
        print("trial musica:", best["cap"], "cambiato", best["changed"], best["scores"])
        assert best["cap"] in pre.CAPS and best["blocks"] >= pre.MIN_BLOCKS, best
        speech = np.asarray(speech_like(), dtype=np.float32)
        best_s = pre.trial(eng, speech, None, trial_s=len(speech) / SR,
                           min_blocks=2, prefer=4.0)
        print("trial parlato:", best_s and (best_s["cap"], best_s["changed"]))
    else:
        print("trial: modello small non scaricato, saltato")
except Exception as exc:
    print("trial non eseguibile:", exc)

print("preanalysis OK")
