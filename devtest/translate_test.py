import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))

import translate as tr

captured = {}


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return json.dumps(self.payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_urlopen(request, timeout=None):
    captured["url"] = request.full_url
    captured["body"] = request.data.decode("utf-8")
    captured["headers"] = {k.lower(): v for k, v in request.header_items()}
    return FakeResponse({"translations": [{"detected_source_language": "EN", "text": "Ciao mondo"}]})


original = tr.urllib.request.urlopen
tr.urllib.request.urlopen = fake_urlopen

free = tr.DeepLTranslator("abc:fx", "IT")
assert free.endpoint == "https://api-free.deepl.com", free.endpoint
out = free.translate("Hello world")
assert out == "Ciao mondo", out
assert captured["url"] == "https://api-free.deepl.com/v2/translate"
assert "target_lang=IT" in captured["body"]
# DeepL dal 2024 ignora auth_key nel corpo e risponde 403 "Missing Authorization
# header": la chiave deve andare nell'header, e mai nel corpo (che finisce nei log)
assert captured["headers"].get("authorization") == "DeepL-Auth-Key abc:fx", captured["headers"]
assert "auth_key" not in captured["body"], captured["body"]

pro = tr.DeepLTranslator("plain-key", "EN-US")
assert pro.endpoint == "https://api.deepl.com", pro.endpoint
pro.translate("Ciao", src_lang="it")
assert captured["headers"].get("authorization") == "DeepL-Auth-Key plain-key", captured["headers"]


class HttpError(tr.urllib.error.HTTPError):
    def __init__(self, code, payload):
        self.code = code
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode("utf-8")


def denied(request, timeout=None):
    raise HttpError(403, {"message": "Authorization required, bad or missing key"})


tr.urllib.request.urlopen = denied
try:
    free.translate("Hello")
    raise AssertionError("il 403 deve sollevare TranslationError")
except tr.TranslationError as exc:
    assert "bad or missing key" in str(exc), str(exc)


def quota(request, timeout=None):
    raise HttpError(456, {"message": "Quota limit reached"})


tr.urllib.request.urlopen = quota
try:
    free.translate("Hello")
    raise AssertionError("il 456 deve sollevare TranslationError")
except tr.TranslationError as exc:
    assert "quota DeepL esaurita" in str(exc), str(exc)

tr.urllib.request.urlopen = original

assert tr.NLLB_TARGETS["IT"] == "ita_Latn"
assert tr.NLLB_TARGETS["EN-US"] == "eng_Latn"
assert tr.NLLB_TARGETS["PT-PT"] == "por_Latn"
assert tr.NLLB_TARGETS["ZH"] == "zho_Hans"
assert tr.WHISPER_TO_NLLB["ja"] == "jpn_Jpan"
assert tr.WHISPER_TO_NLLB["ru"] == "rus_Cyrl"
assert tr.WHISPER_TO_NLLB.get("xx", "eng_Latn") == "eng_Latn"
print("translate OK")
