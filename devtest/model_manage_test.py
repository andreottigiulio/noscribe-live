import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import translate as tr

assert tr.local_model_ready(), "modello NLLB assente all'inizio del test"
size_mb = tr.local_model_size() / 1e6
print("presente: %.0f MB" % size_mb)
assert size_mb > 500, size_mb

removed = tr.remove_local_model()
print("removed:", removed, "| ready:", tr.local_model_ready(), "| size:", tr.local_model_size())
assert removed
assert not tr.local_model_ready()
assert tr.local_model_size() == 0
assert not tr.remove_local_model(), "seconda rimozione doveva essere un no-op"

t0 = time.time()
path = tr.download_local_model()
print("download: %.1fs -> %s" % (time.time() - t0, path))
assert tr.local_model_ready()
size_mb = tr.local_model_size() / 1e6
print("reinstallato: %.0f MB" % size_mb)
assert size_mb > 500, size_mb

translator = tr.LocalTranslator("IT")
out = translator.translate("Good morning everyone", src_lang="en")
print("traduzione dopo reinstall:", out)
assert out
print("model manage OK")
