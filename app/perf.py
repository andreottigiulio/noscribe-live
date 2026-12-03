"""Contatori di lavoro per modulo, usati dal pannello Prestazioni.

Misura quanto tempo la pipeline passa dentro ogni stage (isolamento, motore,
traduttore...). Il valore utile per l'utente e' la frazione del secondo
occupata: se uno stage supera 100% del singolo thread significa che usa piu'
core al suo interno (Whisper e ONNX lo fanno sempre).
"""
import threading
import time

# ordine con cui compaiono nel pannello
STAGES = ("cattura", "segmenter", "isola", "livella", "motore", "traduci", "ogg")

LABELS = {
    "cattura": "Cattura audio",
    "segmenter": "Rilevatore di pausa",
    "isola": "Isola voce (MDX-Net)",
    "livella": "Livella voce",
    "motore": "Motore di trascrizione",
    "traduci": "Traduttore",
    "ogg": "Registrazione audio",
}


class Perf:
    """Accumula i tempi di ogni stage; thread-safe, costo per chiamata ~1 us."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sec = dict.fromkeys(STAGES, 0.0)
        self._n = dict.fromkeys(STAGES, 0)
        self._audio = dict.fromkeys(STAGES, 0.0)   # secondi di audio per stage
        self.t0 = time.perf_counter()

    def add(self, stage, seconds, audio_seconds=0.0):
        if stage not in self._sec or seconds < 0:
            return
        with self._lock:
            self._sec[stage] += seconds
            self._n[stage] += 1
            self._audio[stage] += audio_seconds

    def snapshot(self):
        with self._lock:
            return {
                "elapsed": time.perf_counter() - self.t0,
                "audio": dict(self._audio),
                "sec": dict(self._sec),
                "n": dict(self._n),
            }


def stage(perf, name, audio_seconds=0.0):
    """Context manager che non fa nulla se il pannello e' chiuso (perf=None)."""
    return _Stage(perf, name, audio_seconds)


class _Stage:
    __slots__ = ("perf", "name", "audio", "t0")

    def __enter__(self):
        if self.perf is not None:
            self.t0 = time.perf_counter()
        return self

    def __exit__(self, *exc):
        if self.perf is not None:
            self.perf.add(self.name, time.perf_counter() - self.t0, self.audio)
        return False

    def __init__(self, perf, name, audio):
        self.perf = perf
        self.name = name
        self.audio = audio
        self.t0 = 0.0
