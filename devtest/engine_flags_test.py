"""Engine.transcribe must forward the VAD switch to faster-whisper."""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app")))

import engine as engine_mod  # noqa: E402
from engine import Engine  # noqa: E402


class FakeModel:
    def __init__(self):
        self.kwargs = None

    def transcribe(self, audio, **kwargs):
        self.kwargs = kwargs

        class Segment:
            text = "ciao"

        class Info:
            language = "it"

        return [Segment()], Info()


def make_engine():
    eng = Engine.__new__(Engine)
    eng.model = FakeModel()
    eng.beam_size = 1
    return eng


eng = make_engine()
text, lang = eng.transcribe(np.zeros(1600, dtype=np.float32), vad_filter=False)
assert text == "ciao" and lang == "it", (text, lang)
assert eng.model.kwargs["vad_filter"] is False, eng.model.kwargs
assert "language" not in eng.model.kwargs, eng.model.kwargs
assert eng.model.kwargs["vad_parameters"]["threshold"] == 0.5

eng = make_engine()
eng.transcribe(
    np.zeros(1600, dtype=np.float32), language="it", vad_filter=True, vad_threshold=0.3
)
assert eng.model.kwargs["vad_filter"] is True
assert eng.model.kwargs["language"] == "it"
assert eng.model.kwargs["vad_parameters"]["threshold"] == 0.3

folder = tempfile.mkdtemp(prefix="noscribe-remove-")
with open(os.path.join(folder, "blob"), "w", encoding="utf-8") as fh:
    fh.write("x")
old_cache_dir = engine_mod.model_cache_dir
engine_mod.model_cache_dir = lambda name: folder
try:
    assert engine_mod.remove_model("small") == folder
finally:
    engine_mod.model_cache_dir = old_cache_dir
assert not os.path.exists(folder)
print("engine transcribe flags and remove_model OK")
