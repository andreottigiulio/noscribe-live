import numpy as np


class Segmenter:
    """Energy-based live segmenter tuned for low display latency.

    Speech is emitted as soon as possible: at the first energy dip after
    target_segment_s, at a short silence, or at max_segment_s (hard cap).
    A small pre-roll is carried into the next chunk so words cut at a
    boundary are still understandable.
    """

    def __init__(
        self,
        on_segment,
        sample_rate=16000,
        pre_roll_s=0.5,
        min_speech_s=0.3,
        silence_s=0.4,
        target_segment_s=4.0,
        max_segment_s=6.0,
        quiet_blocks=1,
        min_threshold=0.0035,
        max_threshold=0.05,
    ):
        self.on_segment = on_segment
        self.sr = sample_rate
        self.pre_roll = int(pre_roll_s * sample_rate)
        self.min_speech = int(min_speech_s * sample_rate)
        self.silence_limit = int(silence_s * sample_rate)
        self.target_segment = int(target_segment_s * sample_rate)
        self.max_segment = int(max_segment_s * sample_rate)
        self.quiet_blocks = quiet_blocks
        self.min_thr = min_threshold
        self.max_thr = max_threshold

        self.noise = 0.0008
        self.pending = []
        self.pending_n = 0
        self.cur = []
        self.cur_n = 0
        self.voiced_n = 0
        self.silence_n = 0
        self.speech_hits = 0
        self.in_speech = False
        self.last_time = 0.0
        self.voiced_rms = 0.01
        self.quiet_run = 0

    def push(self, block, end_time):
        block = np.asarray(block, dtype=np.float32)
        if block.ndim > 1:
            block = block[:, 0]
        block = np.nan_to_num(block, copy=False)
        n = len(block)
        if n == 0:
            return
        self.last_time = end_time

        rms = float(np.sqrt(np.mean(np.square(block, dtype=np.float64))))
        thr = min(self.max_thr, max(self.min_thr, self.noise * 3.0))
        voiced = rms > thr

        if not self.in_speech:
            self.noise = 0.97 * self.noise + 0.03 * min(rms, self.max_thr)
            self.pending.append(block)
            self.pending_n += n
            while self.pending_n > self.pre_roll and len(self.pending) > 1:
                self.pending_n -= len(self.pending.pop(0))
            self.speech_hits = self.speech_hits + 1 if voiced else 0
            if self.speech_hits >= 2 or rms > 0.2:
                self.in_speech = True
                self.cur = self.pending + [block]
                self.cur_n = self.pending_n + n
                self.pending = []
                self.pending_n = 0
                self.voiced_n = n if voiced else 0
                self.silence_n = 0
                self.speech_hits = 0
                self.voiced_rms = max(rms, self.min_thr)
                self.quiet_run = 0
            return

        self.cur.append(block)
        self.cur_n += n
        if voiced:
            self.voiced_n += n
            self.silence_n = 0
            self.voiced_rms = 0.9 * self.voiced_rms + 0.1 * rms
        else:
            self.silence_n += n
        quiet = (not voiced) or rms < 0.7 * max(self.voiced_rms, self.min_thr)
        self.quiet_run = self.quiet_run + 1 if quiet else 0

        if self.silence_n >= self.silence_limit and self.voiced_n >= self.min_speech:
            drop_tail = max(0, self.silence_n - int(0.12 * self.sr))
            self._emit(end_time - drop_tail / self.sr, drop_tail)
        elif self.cur_n >= self.target_segment and self.quiet_run >= self.quiet_blocks:
            self._emit(end_time, 0)
        elif self.cur_n >= self.max_segment:
            self._emit(end_time, 0)

    def flush(self):
        if self.cur_n > 0:
            self._emit(self.last_time, 0)
        self.pending = []
        self.pending_n = 0

    def _emit(self, end_time, drop_tail):
        audio = np.concatenate(self.cur)
        if drop_tail > 0:
            audio = audio[:-drop_tail]
        tail = audio[-self.pre_roll:] if len(audio) > self.pre_roll else audio
        self.pending = [tail]
        self.pending_n = len(tail)
        self.cur = []
        self.cur_n = 0
        self.voiced_n = 0
        self.silence_n = 0
        self.in_speech = False
        self.speech_hits = 0
        self.quiet_run = 0
        self.voiced_rms = 0.01
        if len(audio) >= self.min_speech:
            self.on_segment(np.ascontiguousarray(audio, dtype=np.float32), end_time)
