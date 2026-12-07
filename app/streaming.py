import numpy as np
from collections import deque


class Segmenter:
    """Energy-based live segmenter driven by pauses.

    A block ends when the silence after speech reaches pause_s; if the
    speaker never pauses it is emitted at max_segment_s. The last
    pre_roll_s of pre-speech audio is kept at the start of the next chunk
    so its onset is not clipped; already emitted audio is never repeated.

    Speech gate
    -----------
    The threshold is *relative to the material*: the floor is the 10th
    percentile of the block levels seen so far and the ceiling is the 90th,
    and the gate opens at `floor + range_fraction * (ceiling - floor)`.

    It used to be `floor * 3`, which tied the gate to the playback volume: on
    material whose block rms sits under ~0.05 (quiet playback, or a limiter
    off) three times the floor is above every block, the gate closed for good,
    and minutes of captured audio were discarded as pre-roll while the engine
    saw a few seconds.

    min_threshold stays as an absolute floor, otherwise a silent stream (floor
    == ceiling) would be declared speech.

    Idle safety net
    ---------------
    If the gate has been shut for idle_flush_s seconds *and there is real
    signal* (floor above half of min_threshold) the buffered audio is handed to
    the engine anyway: its own VAD separates speech from silence better than a
    level threshold does, and losing the audio for good is the worse failure.
    """

    def __init__(
        self,
        on_segment,
        sample_rate=16000,
        pre_roll_s=0.5,
        min_speech_s=0.3,
        pause_s=0.4,
        max_segment_s=4.0,
        min_threshold=0.0035,
        max_threshold=0.05,
        floor_window_s=30.0,
        idle_flush_s=20.0,
        range_fraction=0.35,
        stats=None,
    ):
        self.on_segment = on_segment
        self.stats = stats
        self.sr = sample_rate
        self.pre_roll = int(pre_roll_s * sample_rate)
        self.min_speech = int(min_speech_s * sample_rate)
        self.pause_limit = int(pause_s * sample_rate)
        self.max_segment = int(max_segment_s * sample_rate)
        self.min_thr = min_threshold
        self.max_thr = max_threshold
        self.floor_window = max(10, int(floor_window_s * sample_rate / 100))
        self.idle_flush = int(idle_flush_s * sample_rate)
        self.range_fraction = range_fraction

        self.noise = 0.0008
        self.loud = 0.0008
        self.pending = []
        self.pending_n = 0
        self.cur = []
        self.cur_n = 0
        self.voiced_n = 0
        self.silence_n = 0
        self.speech_hits = 0
        self.in_speech = False
        self.last_time = 0.0
        self.idle_flushes = 0
        self._levels = deque()
        self._level_tick = 10

    def _count(self, key, n=1):
        if self.stats is not None:
            self.stats.add(key, n)

    def _threshold(self, rms):
        """Soglia del blocco: pavimento + frazione dell'escursione del materiale."""
        self._levels.append(rms)
        if len(self._levels) > self.floor_window:
            self._levels.popleft()
        self._level_tick += 1
        if self._level_tick >= 10 or len(self._levels) < 10:
            # ogni ~1 s: ricalcolare i percentile a ogni blocco costerebbe senza
            # cambiare niente, la finestra e' di 30 s
            self._level_tick = 0
            ordered = sorted(self._levels)
            self.noise = ordered[max(0, len(ordered) // 10)]
            self.loud = max(ordered[min(len(ordered) - 1, int(len(ordered) * 0.9))],
                            self.noise)
        thr = self.noise + (self.loud - self.noise) * self.range_fraction
        return min(self.max_thr, max(self.min_thr, thr))

    def _trim_pending(self, keep):
        """Lascia in pending gli ultimi `keep` campioni; il resto e' pre-roll perso."""
        while self.pending_n > keep and len(self.pending) > 1:
            dropped = self.pending.pop(0)
            self.pending_n -= len(dropped)
            self._count("seg_drop_pre", len(dropped))

    def push(self, block, end_time):
        block = np.asarray(block, dtype=np.float32)
        if block.ndim > 1:
            block = block[:, 0]
        block = np.nan_to_num(block, copy=False)
        n = len(block)
        if n == 0:
            return
        self._count("seg_samples", n)
        self.last_time = end_time

        rms = float(np.sqrt(np.mean(np.square(block, dtype=np.float64))))
        thr = self._threshold(rms)
        voiced = rms > thr

        if not self.in_speech:
            self.pending.append(block)
            self.pending_n += n
            self.speech_hits = self.speech_hits + 1 if voiced else 0
            if self.speech_hits >= 2 or rms > 0.2:
                # la voce e' cominciata qui: dell'attesa teniamo il solo pre-roll
                self._trim_pending(self.pre_roll)
                self.in_speech = True
                self.cur = list(self.pending)
                self.cur_n = self.pending_n
                self.pending = []
                self.pending_n = 0
                self.voiced_n = n if voiced else 0
                self.silence_n = 0
                self.speech_hits = 0
                return
            if self.pending_n >= self.idle_flush and self.noise >= self.min_thr * 0.5:
                # soglia chiusa da troppo tempo su un segnale che comunque c'e':
                # non sono secondi da buttare, sono secondi da far giudicare al motore
                audio = np.ascontiguousarray(np.concatenate(self.pending), dtype=np.float32)
                self.pending = []
                self.pending_n = 0
                self.speech_hits = 0
                self.idle_flushes += 1
                self._count("seg_out", len(audio))
                self._count("seg_chunks")
                self._count("seg_idle_flush")
                self._count("seg_idle_flush_samples", len(audio))
                self.on_segment(audio, end_time)
                return
            self._trim_pending(self.idle_flush)
            return

        self.cur.append(block)
        self.cur_n += n
        if voiced:
            self.voiced_n += n
            self.silence_n = 0
        else:
            self.silence_n += n

        if self.silence_n >= self.pause_limit and self.voiced_n >= self.min_speech:
            drop_tail = max(0, self.silence_n - int(0.12 * self.sr))
            self._emit(end_time - drop_tail / self.sr, drop_tail)
        elif self.cur_n >= self.max_segment:
            self._emit(end_time, 0)

    def flush(self):
        if self.cur_n > 0:
            self._emit(self.last_time, 0)
        if self.pending_n:
            self._count("seg_drop_pre", self.pending_n)
        self.pending = []
        self.pending_n = 0

    def _emit(self, end_time, drop_tail):
        audio = np.concatenate(self.cur)
        if drop_tail > 0:
            audio = audio[:-drop_tail]
            self._count("seg_drop_tail", drop_tail)
        self.pending = []
        self.pending_n = 0
        self.cur = []
        self.cur_n = 0
        self.voiced_n = 0
        self.silence_n = 0
        self.in_speech = False
        self.speech_hits = 0
        if len(audio) >= self.min_speech:
            self._count("seg_out", len(audio))
            self._count("seg_chunks")
            self.on_segment(np.ascontiguousarray(audio, dtype=np.float32), end_time)
        else:
            self._count("seg_drop_short", len(audio))
            self._count("seg_short_chunks")
