import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP_DIR = os.path.join(BASE_DIR, "app")
RUNTIME_DIR = os.path.join(BASE_DIR, "runtime")
MODELS_DIR = os.path.join(BASE_DIR, "models")
TRANSCRIPTS_DIR = os.path.join(BASE_DIR, "transcripts")
LOGS_DIR = os.path.join(BASE_DIR, "logs")
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")


def _ensure_standard_streams():
    """pythonw has no console and leaves sys.stdout/stderr as None (tqdm crashes)."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            try:
                setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))
            except OSError:
                pass


_ensure_standard_streams()

os.environ.setdefault("HF_HOME", MODELS_DIR)
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
# OpenMP spin-waiting keeps every core busy between CT2 calls and starves the
# capture thread; PASSIVE makes idle workers sleep instead.
os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")

DEFAULTS = {
    "source_mode": "device",  # device | loopback | dshow
    "device_index": None,
    "loopback_index": None,
    "dshow_device": "",
    "scrcap_attempted": False,
    "model": "auto",
    "language": "auto",
    "segment_seconds": 4,
    "pause_seconds": 0.4,
    "compute": "auto",
    "always_on_top": False,
    "overlay_enabled": False,
    "overlay_geometry": "",
    "overlay_alpha": 0.9,
    "save_session_text": False,
    "save_session_audio": False,
    "save_audio_diag": False,
    # il profilo auto sui blocchi e' cio' che avvicina il live al percorso file
    # sul cantato (Nekron senza prompt, brano intero: 4s 30,6%, 6s 40,3%,
    # 12s 54,4% di sovrapposizione) e sul parlato non tocca il tetto scelto
    "auto_profile": True,
    # la rifinitura e' il pezzo che chiude il gap live/file: a sessione fermata
    # l'audio registrato viene riascoltato tutto insieme, come dal pulsante File
    "refine_final": True,
    "voice_isolation": False,
    "auto_level": False,
    "perf_panel": False,
    "close_to_tray": False,
    "translate_provider": "none",  # none | local | deepl
    "translate_target": "IT",
    "deepl_api_key": "",
}


def ensure_dirs():
    for folder in (MODELS_DIR, TRANSCRIPTS_DIR, LOGS_DIR):
        os.makedirs(folder, exist_ok=True)


def load():
    cfg = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if isinstance(data, dict):
            cfg.update(data)
    except (OSError, ValueError):
        pass
    return cfg


def save(cfg):
    """Scrive il config: None se ce l'ha fatta, l'errore altrimenti (chi chiama
    deve poterlo dire all'utente, non perderlo in un pass)."""
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as fh:
            json.dump(cfg, fh, indent=2, ensure_ascii=False)
    except OSError as exc:
        return exc
    return None
