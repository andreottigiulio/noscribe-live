import json
import logging
import os
import shutil
import urllib.error
import urllib.parse
import urllib.request

import config
import hf_download  # noqa: F401  (patches HF cache symlink fallback)

log = logging.getLogger("translate")

TIMEOUT = 8.0
LOCAL_MODEL = "JustFrederik/nllb-200-distilled-600M-ct2-int8"

# Target codes used by the UI -> NLLB-200 language tokens.
NLLB_TARGETS = {
    "IT": "ita_Latn",
    "EN-US": "eng_Latn",
    "EN": "eng_Latn",
    "DE": "deu_Latn",
    "FR": "fra_Latn",
    "ES": "spa_Latn",
    "PT-PT": "por_Latn",
    "PT": "por_Latn",
    "NL": "nld_Latn",
    "RU": "rus_Cyrl",
    "ZH": "zho_Hans",
    "JA": "jpn_Jpan",
}

# Whisper detected language (ISO-639-1) -> NLLB source token.
WHISPER_TO_NLLB = {
    "it": "ita_Latn",
    "en": "eng_Latn",
    "de": "deu_Latn",
    "fr": "fra_Latn",
    "es": "spa_Latn",
    "pt": "por_Latn",
    "nl": "nld_Latn",
    "ru": "rus_Cyrl",
    "zh": "zho_Hans",
    "ja": "jpn_Jpan",
}


class TranslationError(RuntimeError):
    pass


def _http_message(exc, limit=140):
    """Il testo che DeepL manda insieme al codice, per non diagnosi alla cieca."""
    try:
        body = json.loads(exc.read().decode("utf-8")).get("message", "")
    except Exception:
        body = ""
    return (body or "nessun dettaglio").replace("\n", " ")[:limit]


class DeepLTranslator:
    """Minimal DeepL v2 client (stdlib only, free and pro endpoints)."""

    def __init__(self, api_key, target_lang):
        self.api_key = (api_key or "").strip()
        self.target_lang = target_lang
        if not self.api_key:
            raise TranslationError("Chiave API DeepL mancante")
        self.endpoint = (
            "https://api-free.deepl.com"
            if self.api_key.endswith(":fx")
            else "https://api.deepl.com"
        )

    def translate(self, text, src_lang=None):
        text = (text or "").strip()
        if not text:
            return ""
        data = urllib.parse.urlencode(
            {"text": text, "target_lang": self.target_lang}
        ).encode("utf-8")
        request = urllib.request.Request(
            self.endpoint + "/v2/translate",
            data=data,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": "DeepL-Auth-Key " + self.api_key,
                "User-Agent": "noScribeLive/1.0",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            why = _http_message(exc)
            if exc.code == 403:
                raise TranslationError("chiave API DeepL non valida (%s)" % why) from exc
            if exc.code == 456:
                raise TranslationError("quota DeepL esaurita") from exc
            raise TranslationError("HTTP %s da DeepL (%s)" % (exc.code, why)) from exc
        except Exception as exc:
            raise TranslationError("rete non disponibile: %s" % exc) from exc
        try:
            return payload["translations"][0]["text"].strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise TranslationError("risposta DeepL inattesa") from exc


def local_model_path():
    from huggingface_hub import snapshot_download

    return snapshot_download(
        LOCAL_MODEL, cache_dir=config.MODELS_DIR, local_files_only=True
    )


def local_model_ready():
    try:
        local_model_path()
        return True
    except Exception:
        return False


def _local_model_dirs():
    repo_dir = "models--" + LOCAL_MODEL.replace("/", "--")
    return (
        os.path.join(config.MODELS_DIR, repo_dir),
        os.path.join(config.MODELS_DIR, "hub", repo_dir),
    )


def local_model_size():
    total = 0
    for folder in _local_model_dirs():
        for root, _dirs, files in os.walk(folder):
            for name in files:
                try:
                    total += os.path.getsize(os.path.join(root, name))
                except OSError:
                    pass
    return total


def download_local_model():
    from huggingface_hub import snapshot_download

    try:
        return snapshot_download(LOCAL_MODEL, cache_dir=config.MODELS_DIR)
    except Exception as exc:
        raise TranslationError(str(exc)) from exc


def remove_local_model():
    removed = False
    for folder in _local_model_dirs():
        if os.path.isdir(folder):
            shutil.rmtree(folder)
            removed = True
    return removed


def _cpu_threads():
    try:
        import psutil

        n = psutil.cpu_count(logical=False)
        if n:
            return int(n)
    except Exception:
        pass
    return max(1, (os.cpu_count() or 2) // 2)


class LocalTranslator:
    """Offline translation with NLLB-200 distilled 600M (CTranslate2, CPU or GPU)."""

    GPU_COMPUTE_TYPES = ("int8_float16", "float16", "int8_float32", "float32")
    CPU_COMPUTE_TYPES = ("int8", "float32")

    def __init__(self, target_lang, device="cpu"):
        self.target_code = NLLB_TARGETS.get(target_lang, "eng_Latn")
        self._src = None
        self.device = "cpu"
        self.compute_type = None
        self.engine = None
        try:
            model_path = local_model_path()
        except Exception as exc:
            raise TranslationError(
                "modello NLLB non scaricato: premi Scarica accanto a Traduzione"
            ) from exc
        try:
            import ctranslate2
            from transformers import AutoTokenizer
        except ImportError as exc:
            raise TranslationError("librerie di traduzione locale mancanti: riavvia il setup (tasto destro su setup.ps1, poi Esegui con PowerShell)") from exc
        try:
            import warnings

            with warnings.catch_warnings():
                # transformers 4.57 warns about a "Mistral regex" on the NLLB tokenizer;
                # its suggested fix crashes on Metaspace pre-tokenizers.
                warnings.filterwarnings("ignore", message=".*incorrect regex pattern.*")
                self.tokenizer = AutoTokenizer.from_pretrained(model_path)
        except Exception as exc:
            raise TranslationError("tokenizer NLLB non caricabile: %s" % exc) from exc

        if device == "cuda":
            import engine as engine_mod

            engine_mod.add_cuda_dll_dirs()
        devices = ("cuda", "cpu") if device == "cuda" else ("cpu",)
        last_error = None
        for dev in devices:
            candidates = self.GPU_COMPUTE_TYPES if dev == "cuda" else self.CPU_COMPUTE_TYPES
            for compute_type in candidates:
                try:
                    self.engine = ctranslate2.Translator(
                        model_path,
                        device=dev,
                        compute_type=compute_type,
                        intra_threads=_cpu_threads(),
                        inter_threads=1,
                    )
                except Exception as exc:
                    last_error = exc
                    log.warning("NLLB init failed (%s/%s): %s", dev, compute_type, exc)
                    continue
                self.device = dev
                self.compute_type = compute_type
                break
            if self.engine is not None:
                break
        if self.engine is None:
            raise TranslationError("caricamento modello NLLB fallito: %s" % last_error)
        if device == "cuda" and self.device != "cuda":
            log.warning("traduzione locale: GPU non utilizzabile, uso la CPU")
        log.info(
            "local translator ready: %s -> %s (%s/%s, threads=%s)",
            model_path, self.target_code, self.device, self.compute_type, _cpu_threads(),
        )

    def translate(self, text, src_lang=None):
        text = (text or "").strip()
        if not text:
            return ""
        src = WHISPER_TO_NLLB.get((src_lang or "en").split("-")[0].lower(), "eng_Latn")
        try:
            if src != self._src:
                self.tokenizer.src_lang = src
                self._src = src
            tokens = self.tokenizer.convert_ids_to_tokens(self.tokenizer.encode(text))
            result = self.engine.translate_batch(
                [tokens],
                target_prefix=[[self.target_code]],
                beam_size=2,
                max_decoding_length=256,
            )[0]
            ids = self.tokenizer.convert_tokens_to_ids(result.hypotheses[0])
            return self.tokenizer.decode(ids, skip_special_tokens=True).strip()
        except Exception as exc:
            raise TranslationError("traduzione locale fallita: %s" % exc) from exc
