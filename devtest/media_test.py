"""OGG recording / media decoding / VAD speech extraction."""
import os
import sys
import tempfile
import threading
import wave

import av
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))

import media  # noqa: E402
from session_audio import OggRecorder  # noqa: E402

tmp = tempfile.mkdtemp(prefix="noscribe-media-")
ogg = os.path.join(tmp, "test.ogg")

tone = (0.2 * np.sin(2 * np.pi * 440 * np.arange(16000) / 16000)).astype(np.float32)
rec = OggRecorder(ogg)
rec.write(tone)
rec.write(np.zeros(16000, dtype=np.float32))
rec.write(tone)
rec.close()
assert abs(rec.duration_s - 3.0) < 1e-6, rec.duration_s

with av.open(ogg) as container:
    stream = container.streams.audio[0]
    assert stream.codec_context.name == "opus", stream.codec_context.name
    assert stream.channels == 1, stream.channels
    rate = stream.rate
    total = sum(frame.samples for frame in container.decode(stream))
print("ogg:", total, "samples @", rate)
assert abs(total / rate - 3.0) < 0.02, (total, rate)

audio, duration = media.decode_media(ogg)
assert audio.dtype == np.float32 and audio.ndim == 1
assert abs(duration - 3.0) < 0.05, duration
assert abs(audio.size - 48000) <= 320, audio.size
print("decode ogg:", audio.size, "samples, %.2fs" % duration)

wav = os.path.join(tmp, "resample.wav")
src = np.zeros(24000, dtype=np.int16)
with wave.open(wav, "wb") as fh:
    fh.setnchannels(1)
    fh.setsampwidth(2)
    fh.setframerate(48000)
    fh.writeframes(src.tobytes())
audio48, duration48 = media.decode_media(wav)
assert abs(duration48 - 0.5) < 0.02, duration48
assert abs(audio48.size - 8000) <= 80, audio48.size
print("decode 48k wav:", audio48.size, "samples")

stop = threading.Event()
stop.set()
try:
    media.decode_media(ogg, stop=stop)
except media.MediaCancelled:
    pass
else:
    raise AssertionError("MediaCancelled non sollevata")
print("decode cancel: OK")

w = wave.open(os.path.join(ROOT, "devtest", "samples", "jfk.wav"))
speech = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
speech = speech.astype(np.float32) / 32768.0
kept = media.speech_only(speech, threshold=0.5)
print("vad jfk: %d -> %d samples" % (speech.size, kept.size))
assert 0 < kept.size <= speech.size
silence = np.zeros(16000 * 2, dtype=np.float32)
assert media.speech_only(silence, threshold=0.5).size == 0
print("vad silence: discarded")

for path in (ogg, wav):
    os.remove(path)
os.rmdir(tmp)
print("media test OK")
