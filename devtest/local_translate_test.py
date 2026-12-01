import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import translate as tr

assert tr.local_model_ready(), "modello NLLB non scaricato (setup.cmd -TranslateLocal)"

t0 = time.time()
translator = tr.LocalTranslator("IT")
print("load: %.1fs" % (time.time() - t0))

assert translator.translate("", src_lang="en") == ""

t0 = time.time()
out = translator.translate("Hello, how are you today?", src_lang="en")
elapsed = time.time() - t0
print("EN->IT (%.2fs): %s" % (elapsed, out))
assert out, "traduzione vuota"
assert "hello" not in out.lower(), out

t0 = time.time()
out2 = translator.translate("Guten Morgen, wie geht es dir?", src_lang="de")
print("DE->IT (%.2fs): %s" % (time.time() - t0, out2))
assert out2, "traduzione DE vuota"

# richiesta GPU: deve usarla se disponibile, altrimenti ripiegare su CPU
t0 = time.time()
gpu_try = tr.LocalTranslator("IT", device="cuda")
print("device=cuda -> %s/%s (%.1fs)" % (gpu_try.device, gpu_try.compute_type, time.time() - t0))
assert gpu_try.device in ("cuda", "cpu")
assert gpu_try.translate("Good evening", src_lang="en")

print("local translate OK")
