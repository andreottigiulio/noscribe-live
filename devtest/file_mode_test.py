"""File transcription with the real engine and media decoder."""
import os
import sys
import threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import engine  # noqa: E402
import media  # noqa: E402

audio, duration = media.decode_media(os.path.join(ROOT, "devtest", "samples", "jfk.wav"))
print("decoded: %.2fs, %d samples" % (duration, audio.size))
assert 10.5 < duration < 11.5, duration

eng = engine.Engine("small", "cpu")
seen = []
segments, lang = eng.transcribe_file(
    audio, vad_filter=True, total_duration=duration, progress=seen.append
)
print("segments:", len(segments), "| lang:", lang, "| progress:", seen[-1] if seen else None)
for start, end, text in segments:
    print("  %.2f-%.2f  %s" % (start, end, text))
assert segments, "nessun segmento"
text = " ".join(item[2] for item in segments).lower()
assert "country" in text, text
last = -1.0
for start, end, _text in segments:
    assert 0.0 <= start <= end <= duration + 0.01, (start, end)
    assert start >= last - 0.01, (start, last)
    last = start
assert seen and seen[-1] > 0.5, seen

stop = threading.Event()
stop.set()
empty, _lang = eng.transcribe_file(audio, stop=stop)
assert empty == [], empty
print("file mode OK")
