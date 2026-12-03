import glob
import logging
import os
import re
import shutil
import subprocess
import sys

import config  # sets HF_HOME before faster-whisper is imported

log = logging.getLogger("engine")

CREATE_NO_WINDOW = 0x08000000
_cuda_dirs_added = False


def add_cuda_dll_dirs():
    """Make pip-installed NVIDIA CUDA/cuDNN libraries discoverable (Windows)."""
    global _cuda_dirs_added
    if _cuda_dirs_added:
        return
    _cuda_dirs_added = True
    if os.name != "nt":
        return
    patterns = ("nvidia/*/bin", "nvidia/*/bin/x64", "nvidia/*/lib", "nvidia/*/lib/x64")
    for entry in list(sys.path):
        if not entry or "site-packages" not in entry:
            continue
        for pattern in patterns:
            for folder in glob.glob(os.path.join(entry, *pattern.split("/"))):
                try:
                    os.add_dll_directory(folder)
                except OSError:
                    continue
                os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")


def cuda_device_count():
    try:
        import ctranslate2

        return int(ctranslate2.get_cuda_device_count())
    except Exception as exc:
        log.info("CUDA check failed: %s", exc)
        return 0


def _nvidia_smi(query):
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=%s" % query, "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=4,
            creationflags=CREATE_NO_WINDOW,
        )
        return out.stdout.strip().splitlines()[0].strip()
    except Exception:
        return ""


def gpu_name():
    return _nvidia_smi("name") or "GPU NVIDIA"


def gpu_memory_mb():
    raw = _nvidia_smi("memory.total")
    try:
        return int(float(raw))
    except ValueError:
        return 0


def physical_cores():
    try:
        import psutil

        n = psutil.cpu_count(logical=False)
        if n:
            return int(n)
    except Exception:
        pass
    logical = os.cpu_count() or 1
    return max(1, logical // 2) if logical >= 8 else logical


def total_ram_gb():
    try:
        import psutil

        return psutil.virtual_memory().total / (1024 ** 3)
    except Exception:
        return 0.0


def recommended_model(cuda_count, vram_mb, cores, ram_gb=0.0):
    """Pick a sensible default: big GPU -> turbo, many-core CPU -> medium."""
    if cuda_count:
        if vram_mb and vram_mb < 4096:
            return "small"
        return "large-v3-turbo"
    if ram_gb and ram_gb < 7.5:
        return "small"
    if cores >= 8:
        return "medium"
    return "small"


def hardware_profile():
    cuda = cuda_device_count()
    return {
        "cuda": cuda,
        "vram_mb": gpu_memory_mb() if cuda else 0,
        "gpu": gpu_name() if cuda else "",
        "physical_cores": physical_cores(),
        "logical_cores": os.cpu_count() or 0,
        "ram_gb": total_ram_gb(),
    }


class EngineError(RuntimeError):
    pass


def model_cache_dir(model_name):
    """HF cache folder of a faster-whisper model (flat cache under models/)."""
    from faster_whisper.utils import _MODELS

    repo = _MODELS.get(model_name)
    if not repo:
        return None
    return os.path.join(config.MODELS_DIR, "models--" + repo.replace("/", "--"))


def model_downloaded(model_name):
    from faster_whisper.utils import download_model

    try:
        download_model(model_name, cache_dir=config.MODELS_DIR, local_files_only=True)
    except Exception:
        return False
    return True


def ensure_model(model_name):
    """Download a Whisper model into the local cache (resumes partial blobs)."""
    from faster_whisper.utils import download_model

    return download_model(model_name, cache_dir=config.MODELS_DIR)


def remove_model(model_name):
    """Delete a model from the local cache. Returns the removed folder (or None)."""
    path = model_cache_dir(model_name)
    if path and os.path.isdir(path):
        shutil.rmtree(path)
    return path


class Engine:
    """faster-whisper wrapper (same Whisper/CTranslate2 stack used by noScribe)."""

    def __init__(self, model_name, device="cpu", cpu_threads=None):
        self.model_name = model_name
        self.device = device
        self.compute_type = None
        self.model = None
        self.beam_size = 2 if device == "cuda" else 1
        if device == "cuda":
            self.cpu_threads = 1
        else:
            # leave one core for audio capture and UI: CT2/OpenMP saturates
            # every core and can starve the capture thread
            self.cpu_threads = cpu_threads or max(1, physical_cores() - 1)

        add_cuda_dll_dirs()
        from faster_whisper import WhisperModel

        candidates = ("float16", "int8_float16", "int8") if device == "cuda" else ("int8", "float32")
        last_error = None
        for compute_type in candidates:
            try:
                self.model = WhisperModel(
                    model_name,
                    device=device,
                    compute_type=compute_type,
                    cpu_threads=self.cpu_threads,
                    num_workers=1,
                    download_root=config.MODELS_DIR,
                )
                self.compute_type = compute_type
                log.info(
                    "engine ready: model=%s device=%s compute=%s threads=%s beam=%s",
                    model_name, device, compute_type, self.cpu_threads, self.beam_size,
                )
                return
            except Exception as exc:
                last_error = exc
                log.warning("engine init failed (%s/%s): %s", device, compute_type, exc)
                if device != "cuda":
                    break
        raise EngineError(str(last_error)) from last_error

    def describe(self):
        if self.device == "cuda":
            return f"{self.model_name} · {self.compute_type} · GPU"
        return f"{self.model_name} · {self.compute_type} · CPU ×{self.cpu_threads}"

    def transcribe(self, audio, language=None, prompt=None, vad_filter=True,
                   vad_threshold=0.5):
        kwargs = dict(
            beam_size=self.beam_size,
            temperature=0.0,
            vad_filter=vad_filter,
            vad_parameters=dict(
                threshold=vad_threshold, min_silence_duration_ms=300, speech_pad_ms=80
            ),
            condition_on_previous_text=False,
            without_timestamps=True,
            no_speech_threshold=0.6,
            log_prob_threshold=-1.0,
        )
        if language and language != "auto":
            kwargs["language"] = language
        if prompt:
            kwargs["initial_prompt"] = prompt
        segments, info = self.model.transcribe(audio, **kwargs)
        parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        text = re.sub(r"\s+", " ", " ".join(parts)).strip()
        return text, (info.language or "en")

    def detect_language(self, audio):
        """Lingua realmente parlata, indipendente da quella forzata in transcribe().

        Con la lingua fissata `info.language` vale quella scelta, quindi per
        l'avviso di disallineamento serve una passata di rilevamento a parte.
        """
        try:
            lang, confidence, _ = self.model.detect_language(audio)
            return (lang or ""), float(confidence)
        except Exception as exc:
            log.warning("rilevamento lingua fallito: %s", exc)
            return "", 0.0

    def transcribe_file(self, audio, language=None, prompt=None, vad_filter=True,
                        vad_threshold=0.5, total_duration=0.0, progress=None, stop=None):
        """Trascrivere un file intero restituendo segmenti (start, end, text)."""
        kwargs = dict(
            beam_size=self.beam_size,
            temperature=0.0,
            vad_filter=vad_filter,
            vad_parameters=dict(
                threshold=vad_threshold, min_silence_duration_ms=300, speech_pad_ms=80
            ),
            condition_on_previous_text=True,
            without_timestamps=False,
            no_speech_threshold=0.6,
            log_prob_threshold=-1.0,
        )
        if language and language != "auto":
            kwargs["language"] = language
        if prompt:
            kwargs["initial_prompt"] = prompt
        segments, info = self.model.transcribe(audio, **kwargs)
        out = []
        for seg in segments:
            if stop is not None and stop.is_set():
                break
            text = seg.text.strip()
            if text:
                out.append((float(seg.start), float(seg.end), text))
            if progress is not None and total_duration:
                progress(min(1.0, float(seg.end) / total_duration))
        return out, (info.language or "en")
