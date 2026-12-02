"""Checks the pythonw stdio guard used by the local model download."""
import os
import sys

base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(base, "app"))

import config  # noqa: E402

assert os.environ.get("HF_HUB_DISABLE_PROGRESS_BARS") == "1"
assert os.environ.get("HF_HOME", "").endswith("models")
print("OK HF_HUB_DISABLE_PROGRESS_BARS impostato da config")

saved = (sys.stdout, sys.stderr)
try:
    sys.stdout = sys.stderr = None
    config._ensure_standard_streams()
    assert sys.stdout is not None and sys.stderr is not None
    assert sys.stdout.write("x") == 1
    sys.stdout.flush()
finally:
    sys.stdout, sys.stderr = saved
print("OK stream rimpiazzati quando None (pythonw)")

keep = (sys.stdout, sys.stderr)
config._ensure_standard_streams()
assert (sys.stdout, sys.stderr) == keep
print("OK stream esistenti non toccati")

print("stdio OK")
