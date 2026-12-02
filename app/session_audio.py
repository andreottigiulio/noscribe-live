import logging

import av
import numpy as np

log = logging.getLogger("session_audio")


class OggRecorder:
    """Salva in OGG/Opus il PCM esatto inviato al motore Whisper."""

    def __init__(self, path, rate=16000, bit_rate=128000):
        self.path = path
        self.rate = rate
        self.samples = 0
        self._container = av.open(path, "w", format="ogg")
        self._stream = self._container.add_stream(
            "libopus", rate=rate, layout="mono", bit_rate=bit_rate
        )

    def write(self, audio):
        if self._container is None:
            return
        data = np.asarray(audio, dtype=np.float32).reshape(-1)
        if data.size == 0:
            return
        frame = av.AudioFrame.from_ndarray(
            data.reshape(1, -1), format="fltp", layout="mono"
        )
        frame.sample_rate = self.rate
        frame.pts = self.samples
        for packet in self._stream.encode(frame):
            self._container.mux(packet)
        self.samples += int(data.size)

    @property
    def duration_s(self):
        return self.samples / float(self.rate)

    def close(self):
        if self._container is None:
            return
        try:
            for packet in self._stream.encode(None):
                self._container.mux(packet)
        finally:
            self._container.close()
            self._container = None
