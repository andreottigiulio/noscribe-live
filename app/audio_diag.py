"""Contatori della pipeline audio: cattura -> segmenter -> motore.

Ogni campione che entra nel callback di cattura deve finire in uno dei rami
misurati, cosi' un totale che non torna indica dove viene perso audio:

    capture_samples = seg_out + seg_drop_pre + seg_drop_tail + seg_drop_short
    seg_out         = worker_short + engine_in   (engine_in = al motore)

`seg_idle_flush`/`seg_idle_flush_samples` contano i chunk mandati al motore
perche' la soglia di voce non si era aperta per `idle_flush_s` secondi di fila:
sono secondi che un tempo venivano buttati, e la loro presenza dice che il
livello in ingresso e' basso (o che non c'e' voce).
"""

import threading
import time

SR = 16000.0

FIELDS = (
    "capture_blocks",
    "capture_samples",
    "capture_gaps",
    "capture_gap_samples",
    "capture_repeats",
    "capture_repeat_samples",
    "capture_silent_repeats",
    "capture_silent_repeat_samples",
    "feed_repeats",
    "seg_samples",
    "seg_out",
    "seg_chunks",
    "seg_short_chunks",
    "seg_drop_pre",
    "seg_drop_tail",
    "seg_drop_short",
    "seg_idle_flush",
    "seg_idle_flush_samples",
    "queue_chunks",
    "queue_samples",
    "worker_chunks",
    "worker_short",
    "engine_in",
    "engine_chunks",
    "engine_empty",
)


def _s(samples):
    return samples / SR


class AudioDiag:
    def __init__(self):
        self._lock = threading.Lock()
        self._counters = dict.fromkeys(FIELDS, 0)
        self.t0 = time.time()

    def add(self, key, n=1):
        n = int(n)
        if n <= 0:
            return
        with self._lock:
            self._counters[key] += n

    def snapshot(self):
        with self._lock:
            data = dict(self._counters)
        data["elapsed"] = time.time() - self.t0
        return data

    def quiet(self, snap=None):
        """I secondi mandati al motore senza che la soglia si aprisse."""
        c = snap or self.snapshot()
        return _s(c["seg_idle_flush_samples"])

    def summary(self, lost=0, recorded=0.0):
        c = self.snapshot()
        quiet = ""
        if c["seg_idle_flush"]:
            quiet = " · soglia chiusa per %.1fs, mandati al motore lo stesso" % _s(
                c["seg_idle_flush_samples"])
        return (
            "diag audio: %.1fs catturati %.1fs (%d blocchi) · buchi %d (%.1fs) · "
            "persi dal driver %d · ripetuti %d (%.1fs) · silenziosi %d (%.1fs) · "
            "segmenter out %.1fs "
            "(pre %.1fs, coda %.1fs, corti %.1fs, %d chunk) · al motore %.1fs "
            "· motore %d chunk (%d senza testo, %d ripetuti) "
            "· audio file %.1fs%s"
            % (
                c["elapsed"], _s(c["capture_samples"]), c["capture_blocks"],
                c["capture_gaps"], _s(c["capture_gap_samples"]), lost,
                c["capture_repeats"], _s(c["capture_repeat_samples"]),
                c["capture_silent_repeats"], _s(c["capture_silent_repeat_samples"]),
                _s(c["seg_out"]), _s(c["seg_drop_pre"]), _s(c["seg_drop_tail"]),
                _s(c["seg_drop_short"]), c["seg_chunks"],
                _s(c["engine_in"]),
                c["engine_chunks"], c["engine_empty"], c["feed_repeats"],
                recorded, quiet,
            )
        )

    @staticmethod
    def line(snap, prev=None, lost=0, recorded=0.0):
        rate = ""
        if prev is not None:
            dt = max(1e-6, snap["elapsed"] - prev["elapsed"])
            rate = " (%+.2f/s)" % (
                (snap["capture_samples"] - prev["capture_samples"]) / SR / dt
            )
        return (
            "t=%6.1fs | catturati %9.2fs%s | buchi %d (%.2fs) persi_driver %d "
            "ripetuti %d (%.2fs) silenziosi %d (%.2fs) | seg_out %8.2fs pre %.2f "
            "coda %.2f corti %.2f | "
            "motore %.2fs | %d chunk %d vuoti %d ripetuti %d silenzio_forzato | "
            "audio file %.2fs"
            % (
                snap["elapsed"], _s(snap["capture_samples"]), rate,
                snap["capture_gaps"], _s(snap["capture_gap_samples"]), lost,
                snap["capture_repeats"], _s(snap["capture_repeat_samples"]),
                snap["capture_silent_repeats"], _s(snap["capture_silent_repeat_samples"]),
                _s(snap["seg_out"]), _s(snap["seg_drop_pre"]),
                _s(snap["seg_drop_tail"]),
                _s(snap["seg_drop_short"]), _s(snap["engine_in"]), snap["engine_chunks"],
                snap["engine_empty"], snap["feed_repeats"], snap["seg_idle_flush"],
                recorded,
            )
        )
