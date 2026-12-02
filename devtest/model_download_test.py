"""Model cache helpers: mappings and download decision logic (no network)."""
import os
import sys

base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(base, "app"))

import config  # noqa: E402
import engine  # noqa: E402

tiny_dir = engine.model_cache_dir("tiny")
turbo_dir = engine.model_cache_dir("large-v3-turbo")
assert tiny_dir.endswith(os.path.join("models--Systran--faster-whisper-tiny")), tiny_dir
assert turbo_dir.endswith(
    os.path.join("models--mobiuslabsgmbh--faster-whisper-large-v3-turbo")
), turbo_dir
assert engine.model_cache_dir("sconosciuto") is None
print("OK cache dir per tiny/turbo/ignoto")

import faster_whisper.utils as fw  # noqa: E402

calls = []
original = fw.download_model


def fake_download(size_or_id, **kwargs):
    calls.append((size_or_id, dict(kwargs)))
    if kwargs.get("local_files_only"):
        raise FileNotFoundError("not in cache")
    return r"C:\fake\model"


fw.download_model = fake_download
try:
    assert engine.model_downloaded("base") is False
    assert calls[-1][0] == "base"
    assert calls[-1][1]["local_files_only"] is True
    assert calls[-1][1]["cache_dir"] == config.MODELS_DIR
    path = engine.ensure_model("base")
    assert path == r"C:\fake\model"
    assert calls[-1][1].get("local_files_only") is not True
    assert calls[-1][1]["cache_dir"] == config.MODELS_DIR
finally:
    fw.download_model = original
print("OK model_downloaded/ensure_model (cache_dir e local_files_only)")

print("model download helpers OK")
