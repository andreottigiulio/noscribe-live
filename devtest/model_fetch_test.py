"""Real fetch of a model not predownloaded by setup (base), then engine load."""
import os
import sys

base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(base, "app"))

import engine  # noqa: E402

name = "base"
print("downloaded before:", engine.model_downloaded(name))
path = engine.ensure_model(name)
folder = engine.model_cache_dir(name)
total = 0
for root, _dirs, files in os.walk(folder):
    for item in files:
        try:
            total += os.path.getsize(os.path.join(root, item))
        except OSError:
            pass
print("path:", path)
print("size: %.1f MB" % (total / 1e6))
assert engine.model_downloaded(name)
model = engine.Engine(name, "cpu")
print("engine:", model.describe())
assert model.model is not None
print("model fetch OK")
