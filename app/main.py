import errno
import logging
import math
import os
import platform
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from collections import deque
from tkinter import filedialog, messagebox, simpledialog, ttk

import numpy as np
import psutil

import config
import audio as audio_mod
import audio_diag as audio_diag_mod
import dshow as dshow_mod
import download as download_mod
import engine as engine_mod
import export as export_mod
import ffmpeg as ffmpeg_mod
import gpu as gpu_mod
import media as media_mod
import meters as meters_mod
import perf as perf_mod
import preanalysis as preanalysis_mod
import session_audio as session_audio_mod
import session_log as session_log_mod
import translate as translate_mod
import tray as tray_mod
import tooltip as tooltip_mod
import update as update_mod
import waveview as wave_mod
import voice_isolator as voice_isolator_mod
import volume_level as volume_level_mod
from audio import (
    AudioSource, default_output_index, guess_device, list_input_devices, list_output_devices,
)
from streaming import Segmenter

MODELS = ["tiny", "base", "small", "medium", "large-v3", "large-v3-turbo"]
MODEL_BYTES = {
    "tiny": 80 * 1024 ** 2,
    "base": 150 * 1024 ** 2,
    "small": 500 * 1024 ** 2,
    "medium": 1550 * 1024 ** 2,
    "large-v3": 3100 * 1024 ** 2,
    "large-v3-turbo": 1650 * 1024 ** 2,
}


def _dur_text(secs):
    """Una durata in parole: nessun utente legge "1796577674 s" senza perdersi."""
    secs = max(0, int(secs))
    if secs < 90:
        return "%d s" % secs
    if secs < 5400:
        return "%d,%d min" % (secs // 60, (secs % 60) * 10 // 60)
    return "%d h %d min" % (secs // 3600, (secs % 3600) // 60)


def _reason(exc):
    """Perche' il filesystem ha detto no, in parole dell'utente e senza percorsi."""
    reasons = {errno.ENOSPC: "il disco e' pieno",
               errno.EACCES: "non c'e' il permesso di scrivere",
               errno.EPERM: "non c'e' il permesso di scrivere",
               errno.EROFS: "l'unita' e' protetta in scrittura",
               errno.ENAMETOOLONG: "il nome del file e' troppo lungo",
               errno.ENOENT: "la cartella non esiste piu'",
               errno.EBADF: "il file e' chiuso",
               errno.EINVAL: "il percorso non e' valido"}
    return reasons.get(getattr(exc, "errno", None)) or str(exc)


def _size_text(num_bytes):
    if num_bytes >= 1024 ** 3:
        return "%.1f GB" % (num_bytes / 1024.0 ** 3)
    return "%.0f MB" % (num_bytes / 1024.0 ** 2)


SEGMENT_CHOICES = (2, 3, 4, 5, 6, 8, 10, 12, 15, 20)
PAUSE_CHOICES = (0.2, 0.3, 0.4, 0.5, 0.6, 0.8, 1.0, 1.5, 2.0)
# Rifinitura: l'audio della sessione viene riascoltato tutto insieme, come fa il
# pulsante File. E' il modo per non avere un testo live diverso da quello del file.
REFINE_KEEP_S = 20 * 60.0      # ~38 MB di int16 a 16 kHz, oltre i quali si tiene la coda
REFINE_MIN_S = 45.0            # sotto questa durata il filo e' gia' il file: non serve
REFINE_PROFILES = ("musica", "continuo")
# Un guaio del programma non deve restare nei log: questi sono i secondi dopo
# i quali il silenzio della trascrizione diventa un avviso in finestra.
CAPTURE_STALL_S = 8.0          # la sorgente ha smesso di consegnare campioni
TEXT_STALL_S = 60.0            # motore zitto con audio presente e coda vuota
LOST_NOTE_MIN = 3              # discontinuita' del driver prima di parlarne
PROBLEM_REPEAT_S = 60.0        # lo stesso guaio non riempie la finestra ogni blocco
SOURCE_MODES = [
    ("Periferica di input", "device"),
    ("Audio di sistema (loopback)", "loopback"),
    ("Audio di sistema (DirectShow)", "dshow"),
]
TRANSLATE_PROVIDERS = [
    ("Nessuna", "none"),
    ("Locale (NLLB)", "local"),
    ("DeepL", "deepl"),
]
TRANSLATE_TARGETS = [
    ("Italiano", "IT"),
    ("English", "EN-US"),
    ("Deutsch", "DE"),
    ("Français", "FR"),
    ("Español", "ES"),
    ("Português", "PT-PT"),
    ("Nederlands", "NL"),
    ("Русский", "RU"),
    ("中文", "ZH"),
    ("日本語", "JA"),
]
LANGUAGES = [
    ("Auto", "auto"),
    ("Italiano", "it"),
    ("English", "en"),
    ("Deutsch", "de"),
    ("Français", "fr"),
    ("Español", "es"),
    ("Português", "pt"),
    ("Nederlands", "nl"),
    ("Русский", "ru"),
    ("中文", "zh"),
    ("日本語", "ja"),
]
LANG_NAMES_IT = {
    "it": "italiano",
    "en": "inglese",
    "de": "tedesco",
    "fr": "francese",
    "es": "spagnolo",
    "pt": "portoghese",
    "nl": "neerlandese",
    "ru": "russo",
    "zh": "cinese",
    "ja": "giapponese",
}
# durata minima di parlato per un rilevamento lingua affidabile (una volta per sessione)
LANG_CHECK_SECONDS = 6.0
LANG_CHECK_CONFIDENCE = 0.6


def lang_label(code):
    """Etichetta da usare dentro una frase italiana."""
    if code in LANG_NAMES_IT:
        return LANG_NAMES_IT[code]
    return next((label for label, c in LANGUAGES if c == code), code)


JUNK_MARKERS = (
    "sottotitoli creati",
    "sottotitoli e revisione",
    "amara.org",
    "grazie per aver guardato",
    "thanks for watching",
    "hanno collaborato",
)
# un blocco ripetuto sotto questa soglia e' silenzio digitale, non il driver
# inceppato: quando l'uscita di Windows non ha nulla in play il loopback
# riconsegna lo stesso buffer di zeri, che a guardare solo l'uguaglianza
# sembra un cavo guasto
SILENT_RMS = 1e-4          # circa -80 dBFS


def collapse_repeats(text, max_span=8):
    """Remove immediately repeated word sequences (Whisper loop artifacts)."""
    words = text.split()
    changed = True
    while changed:
        changed = False
        for span in range(min(max_span, len(words) // 2), 2, -1):
            i = 0
            while i + 2 * span <= len(words):
                left = [w.lower().strip(".,;:!?»«\"'()") for w in words[i:i + span]]
                right = [w.lower().strip(".,;:!?»«\"'()") for w in words[i + span:i + 2 * span]]
                if left == right and all(left):
                    del words[i + span:i + 2 * span]
                    changed = True
                else:
                    i += 1
    return " ".join(words)


log = logging.getLogger("app")


def setup_logging():
    config.ensure_dirs()
    handlers = [logging.FileHandler(os.path.join(config.LOGS_DIR, "app.log"), encoding="utf-8")]
    if sys.stderr:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        handlers=handlers,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def enable_dpi_awareness():
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        config.ensure_dirs()
        self.cfg = config.load()
        self.state = "idle"  # idle | loading | running | stopping
        self.engine = None
        self.engine_desc = "Pronto"
        self.audio = AudioSource()
        self.segmenter = None
        self.auto_lang = None
        self.auto_cuts = None
        self.auto_verdict = None
        # l'Isolatore voce va saltato solo per la sessione giudicata musica:
        # il tick dell'utente resta dov'e'
        self.iso_bypass = False
        self.audio_diag = None
        self.diag_path = None
        self.session_log = None
        self.diag_stop = None
        self._diag_lost0 = 0
        self._cap_n = 0
        self._cap_mark_n = 0
        self._cap_mark_t = 0.0
        self.queue = None
        self.ui_q = queue.Queue()
        self.worker = None
        self.active_stop = None
        self.devices = []
        self.device_index = None
        self.transcript = []
        self.cues = []
        self.session_path = None
        self.session_stamp = None
        self.session_audio_path = None
        self.session_recorder = None
        self.session_start = 0.0
        self.file_stop = None
        self.level = 0.0
        # buffer grezzo della sessione (int16, 16 kHz) per la rifinitura
        self._capture_tap = False
        self._raw_parts = deque()
        self._raw_start_s = 0.0
        self._raw_end_s = 0.0
        self.refine_stop = None
        self.refine_thread = None
        self.refine_info = None
        self.session_labels = {}
        # i guai del programma si vedono in finestra, non solo nel log: vedi _problem()
        self._problems = {}
        self._problem_order = []
        self._bad = {}
        self._session_open = False
        self._report_done = True
        self._in_fault = False
        self._cap_last_t = 0.0
        self._engine_last_t = 0.0
        self._watch_last = 0.0
        self._lost_reported = 0
        self._stall_cap = False
        self._stall_engine = False
        # un pulsante che fa eccezione, di default, scrive solo su un stderr che con
        # pythonw nessuno vede: qui l'errore diventa una riga in finestra
        self.report_callback_exception = self._on_callback_error
        self.dropped = 0
        self._prev_capture = None
        self._repeat_run = 0
        self._repeat_warned = False
        self._silent_noted = False
        self._lang_checked = False
        self._lang_buf = []
        self.backlog_s = 0.0
        self._backlog_lock = threading.Lock()
        self._lag_warned = False
        self.latencies = deque(maxlen=12)
        self._downloading = False
        self._dl_last_update = 0.0
        self._rendering = False
        self._render_last_progress = 0.0
        self._ffmpeg_downloading = False
        self._scrcap_downloading = False
        self._dshow_setup_open = False
        self._dshow_info_shown = False
        self._model_dl_name = None
        self._model_dl_dir = None
        self._model_dl_last = 0.0
        self.models_win = None
        self.model_rows = {}
        self._mgr_downloading = None
        self._mgr_last = 0.0
        self._voice_dl_running = False
        self.overlay = None
        self.overlay_text = None
        self._overlay_geo_after = None
        self._overlay_alpha_save_after = None
        self._overlay_alpha_syncing = False
        self._overlay_drag = None
        self._overlay_edge = 7
        self.overlay_var = tk.BooleanVar(value=bool(self.cfg.get("overlay_enabled")))
        self.perf_win = None
        self.perf_vars = {}
        self.perf = None
        self._perf_after = None
        self._perf_stop = None
        self._perf_sys = None
        self._perf_prev = None
        self._perf_ema = {}
        self._perf_lock = threading.Lock()
        self.wave = None
        self.wave_lanes = {}
        self.perf_session = {}
        self.perf_var = tk.BooleanVar(value=bool(self.cfg.get("perf_panel")))
        self.last_perf = {"elapsed": None, "duration": None}
        self.tray = None
        self._in_tray = False
        self._closing = False
        self.tray_var = tk.BooleanVar(value=bool(self.cfg.get("close_to_tray")))
        self._update_info = None
        self._updating = False
        self._update_zip = None
        self._update_last = 0.0

        try:
            update_mod.cleanup_updates(config.BASE_DIR)
        except OSError:
            pass

        self.title("noScribe Live")
        self.geometry("780x600")
        self.minsize(640, 460)
        self.configure(bg="#eef0f3")
        self._build_ui()
        self._refresh_devices(initial=True)
        self._init_engine_choices()
        self.bind("<Control-l>", lambda _event: self._clear())
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._pump_after = self.after(100, self._pump_ui)
        self.after(1500, self._check_updates_async)
        if self.overlay_var.get():
            self.after(400, self._open_overlay)
        if self.perf_var.get():
            self.after(600, self._open_perf)

    # ---------- UI ----------

    def _build_ui(self):
        style = ttk.Style(self)
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure("Hint.TLabel", foreground="#6b7280", font=("Segoe UI", 8))
        style.configure("HintWarn.TLabel", foreground="#b45309",
                        font=("Segoe UI", 8, "bold"))
        style.configure("Status.TLabel", foreground="#4b5563", font=("Segoe UI", 8))
        style.configure("StatusLag.TLabel", foreground="#dc2626",
                        font=("Segoe UI", 8, "bold"))
        style.configure("StatusBad.TLabel", foreground="#b45309",
                        font=("Segoe UI", 8, "bold"))
        style.configure("Title.TLabel", font=("Segoe UI", 12, "bold"))
        style.configure("Sub.TLabel", foreground="#6b7280", font=("Segoe UI", 8))

        header = ttk.Frame(self)
        header.pack(fill="x", padx=14, pady=(12, 2))
        ttk.Label(header, text="noScribe Live", style="Title.TLabel").pack(side="left")
        ttk.Label(header, text="  trascrizione in tempo reale · motore noScribe (Whisper)",
                  style="Sub.TLabel").pack(side="left", pady=(6, 0))
        ttk.Label(header, text="v" + update_mod.APP_VERSION,
                  style="Hint.TLabel").pack(side="left", padx=(10, 0), pady=(8, 0))
        self.on_top_var = tk.BooleanVar(value=bool(self.cfg.get("always_on_top")))
        self.on_top_check = ttk.Checkbutton(header, text="In primo piano", variable=self.on_top_var,
                                           command=self._toggle_topmost)
        self.on_top_check.pack(side="right")
        self.overlay_check = ttk.Checkbutton(header, text="Testo sovrapposto",
                                             variable=self.overlay_var,
                                             command=self._toggle_overlay)
        self.overlay_check.pack(side="right", padx=(0, 10))
        self.perf_check = ttk.Checkbutton(header, text="Prestazioni", variable=self.perf_var,
                                          command=self._toggle_perf)
        self.perf_check.pack(side="right", padx=(0, 10))
        if self.on_top_var.get():
            self.attributes("-topmost", True)

        controls = ttk.Frame(self)
        controls.pack(fill="x", padx=14, pady=(6, 0))

        row1 = ttk.Frame(controls)
        row1.pack(fill="x")
        ttk.Label(row1, text="Sorgente").pack(side="left")
        mode = self.cfg.get("source_mode")
        keys = [key for _label, key in SOURCE_MODES]
        self.source_mode = mode if mode in keys else "device"
        self.mode_combo = ttk.Combobox(row1, state="readonly", width=30,
                                       values=[label for label, _ in SOURCE_MODES])
        self.mode_combo.pack(side="left", padx=(6, 6))
        self.mode_combo.bind("<<ComboboxSelected>>", self._on_source_mode_selected)
        self.mode_combo.current(keys.index(self.source_mode))
        self.dev_combo = ttk.Combobox(row1, state="readonly", width=40)
        self.dev_combo.pack(side="left", padx=(0, 6), fill="x", expand=True)
        self.dev_combo.bind("<<ComboboxSelected>>", self._on_device_selected)
        self.btn_refresh = ttk.Button(row1, text="Ricarica", width=9, command=self._refresh_devices)
        self.btn_refresh.pack(side="left")

        row2 = ttk.Frame(controls)
        row2.pack(fill="x", pady=(6, 0))
        ttk.Label(row2, text="Modello").pack(side="left")
        self.model_combo = ttk.Combobox(row2, state="readonly", width=10, values=MODELS)
        self.model_combo.pack(side="left", padx=(6, 14))
        self.model_combo.bind("<<ComboboxSelected>>", self._on_model_selected)

        ttk.Label(row2, text="Lingua").pack(side="left")
        self.lang_combo = ttk.Combobox(row2, state="readonly", width=11,
                                       values=[label for label, _ in LANGUAGES])
        self.lang_combo.pack(side="left", padx=(6, 14))
        self.lang_combo.bind("<<ComboboxSelected>>", self._on_language_selected)

        ttk.Label(row2, text="Motore").pack(side="left")
        self.compute_var = tk.StringVar(value="cpu")
        self.rb_cpu = ttk.Radiobutton(row2, text="CPU", value="cpu", variable=self.compute_var,
                                      command=self._on_compute_changed)
        self.rb_cpu.pack(side="left", padx=(8, 0))
        self.rb_gpu = ttk.Radiobutton(row2, text="GPU", value="gpu", variable=self.compute_var,
                                      command=self._on_compute_changed)
        self.rb_gpu.pack(side="left", padx=(6, 6))
        self.gpu_info_var = tk.StringVar(value="")
        ttk.Label(row2, textvariable=self.gpu_info_var, style="Hint.TLabel").pack(side="left")

        row2b = ttk.Frame(controls)
        row2b.pack(fill="x", pady=(6, 0))
        self.btn_models = ttk.Button(row2b, text="Modelli…", width=10, command=self._open_models)
        self.btn_models.pack(side="right")
        self.btn_update = ttk.Button(row2b, text="Aggiorna", width=16, command=self._start_update)
        ttk.Label(row2b, text="Blocchi").pack(side="left")
        self.seg_combo = ttk.Combobox(
            row2b, state="readonly", width=5,
            values=["%d s" % secs for secs in SEGMENT_CHOICES],
        )
        self.seg_combo.pack(side="left", padx=(6, 12))
        self.seg_combo.bind("<<ComboboxSelected>>", self._on_segment_selected)
        ttk.Label(row2b, text="Pausa").pack(side="left")
        self.pause_combo = ttk.Combobox(
            row2b, state="readonly", width=5,
            values=["%.1f s" % secs for secs in PAUSE_CHOICES],
        )
        self.pause_combo.pack(side="left", padx=(6, 14))
        self.pause_combo.bind("<<ComboboxSelected>>", self._on_pause_selected)
        self.auto_profile_var = tk.BooleanVar(value=bool(self.cfg.get("auto_profile", False)))
        self.auto_profile_check = ttk.Checkbutton(
            row2b, text="Profilo auto", variable=self.auto_profile_var,
            command=self._on_auto_profile_changed,
        )
        self.auto_profile_check.pack(side="left", padx=(0, 10))
        self.refine_var = tk.BooleanVar(value=bool(self.cfg.get("refine_final", True)))
        self.refine_check = ttk.Checkbutton(
            row2b, text="Rifinisci alla fine", variable=self.refine_var,
            command=self._on_refine_changed,
        )
        self.refine_check.pack(side="left", padx=(0, 10))

        row2c = ttk.Frame(controls)
        row2c.pack(fill="x", pady=(6, 0))
        ttk.Label(row2c, text="Opacità testo").pack(side="left")
        alpha = self._overlay_alpha_value()
        self.overlay_alpha_var = tk.DoubleVar(value=alpha)
        self.overlay_alpha_scale = ttk.Scale(
            row2c, from_=0.30, to=1.0, length=100,
            variable=self.overlay_alpha_var, command=self._on_overlay_alpha,
        )
        self.overlay_alpha_scale.pack(side="left", padx=(6, 4))
        self.overlay_alpha_lbl = ttk.Label(
            row2c, text="%d%%" % round(alpha * 100), style="Hint.TLabel", width=4)
        self.overlay_alpha_lbl.pack(side="left", padx=(0, 14))
        self.save_text_var = tk.BooleanVar(value=bool(self.cfg.get("save_session_text", False)))
        self.save_text_check = ttk.Checkbutton(
            row2c, text="Salva log testo", variable=self.save_text_var,
            command=self._on_session_save_changed,
        )
        self.save_text_check.pack(side="left", padx=(0, 10))
        self.save_audio_var = tk.BooleanVar(value=bool(self.cfg.get("save_session_audio", False)))
        self.save_audio_check = ttk.Checkbutton(
            row2c, text="Salva audio OGG 128 kbps", variable=self.save_audio_var,
            command=self._on_session_save_changed,
        )
        self.save_audio_check.pack(side="left", padx=(0, 10))
        self.save_diag_var = tk.BooleanVar(value=bool(self.cfg.get("save_audio_diag", False)))
        self.save_diag_check = ttk.Checkbutton(
            row2c, text="Log audio", variable=self.save_diag_var,
            command=self._on_session_save_changed,
        )
        self.save_diag_check.pack(side="left")
        self.voice_iso_var = tk.BooleanVar(value=bool(self.cfg.get("voice_isolation", False)))
        self.voice_iso_check = ttk.Checkbutton(
            row2c, text="Isola voce", variable=self.voice_iso_var,
            command=self._on_voice_isolation_changed,
        )
        self.voice_iso_check.pack(side="left", padx=(12, 0))
        self.auto_level_var = tk.BooleanVar(value=bool(self.cfg.get("auto_level", False)))
        self.auto_level_check = ttk.Checkbutton(
            row2c, text="Livella voce", variable=self.auto_level_var,
            command=self._on_auto_level_changed,
        )
        self.auto_level_check.pack(side="left", padx=(12, 0))

        row3 = ttk.Frame(controls)
        row3.pack(fill="x", pady=(6, 0))
        ttk.Label(row3, text="Traduzione").pack(side="left")
        self.trans_provider_combo = ttk.Combobox(
            row3, state="readonly", width=9, values=[label for label, _ in TRANSLATE_PROVIDERS])
        self.trans_provider_combo.pack(side="left", padx=(6, 4))
        self.trans_provider_combo.bind("<<ComboboxSelected>>", self._on_translate_changed)
        ttk.Label(row3, text="in").pack(side="left")
        self.trans_target_combo = ttk.Combobox(
            row3, state="readonly", width=10, values=[label for label, _ in TRANSLATE_TARGETS])
        self.trans_target_combo.pack(side="left", padx=(6, 8))
        self.trans_target_combo.bind("<<ComboboxSelected>>", self._on_translate_changed)
        self.btn_key = ttk.Button(row3, text="Chiave API…", width=12, command=self._edit_api_key)
        self.btn_key.pack(side="left")
        self.btn_model = ttk.Button(row3, text="Scarica", width=9, command=self._toggle_local_model)
        self.btn_model.pack(side="left", padx=(6, 0))
        self.trans_key_var = tk.StringVar(value="")
        ttk.Label(row3, textvariable=self.trans_key_var, style="Hint.TLabel").pack(side="left", padx=(8, 0))

        actions = ttk.Frame(controls)
        actions.pack(fill="x", pady=(10, 0))
        self.btn_toggle = tk.Button(
            actions, text="Avvia", command=self._toggle, bg="#1a73e8", fg="white",
            activebackground="#1667d6", activeforeground="white", relief="flat", bd=0,
            padx=22, pady=6, font=("Segoe UI", 9, "bold"), cursor="hand2",
        )
        self.btn_toggle.pack(side="left")
        self.btn_file = ttk.Button(actions, text="File…", width=7, command=self._transcribe_file)
        self.btn_file.pack(side="left", padx=(6, 0))
        self.btn_refine = ttk.Button(actions, text="Rifinisci", width=9, command=self._on_refine_click)
        self.btn_refine.pack(side="left", padx=(6, 0))
        self.btn_copy = ttk.Button(actions, text="Copia", width=8, command=self._copy)
        self.btn_copy.pack(side="left", padx=(8, 0))
        self.btn_save = ttk.Button(actions, text="Salva", width=8, command=self._save)
        self.btn_save.pack(side="left", padx=(6, 0))
        self.btn_clear = ttk.Button(actions, text="Pulisci", width=8, command=self._clear)
        self.btn_clear.pack(side="left", padx=(6, 0))
        self.btn_export = ttk.Button(actions, text="Esporta…", width=9, command=self._export)
        self.btn_export.pack(side="left", padx=(12, 12))
        self.btn_video = ttk.Button(actions, text="Video…", width=9, command=self._render_video)
        self.btn_video.pack(side="left", padx=(0, 12))

        self.meter = tk.Canvas(actions, width=140, height=8, bg="#dfe3e8",
                               highlightthickness=0, bd=0)
        self.meter.pack(side="left", pady=(6, 0))
        self.meter_bar = self.meter.create_rectangle(0, 0, 0, 8, fill="#34a853", width=0)

        self.status_var = tk.StringVar(value="Pronto")
        self.status_lbl = ttk.Label(actions, textvariable=self.status_var,
                                     style="Status.TLabel")
        self.status_lbl.pack(side="left", padx=(12, 0))

        self.hint_var = tk.StringVar(value="")
        self.hint_lbl = ttk.Label(
            self, textvariable=self.hint_var, style="Hint.TLabel",
            wraplength=740, justify="left",
        )
        self.hint_lbl.pack(fill="x", padx=16, pady=(6, 0))

        ttk.Separator(self).pack(fill="x", padx=14, pady=(8, 0))

        body = ttk.Frame(self)
        body.pack(fill="both", expand=True, padx=14, pady=(6, 0))
        scroll = ttk.Scrollbar(body, orient="vertical")
        self.text = tk.Text(body, wrap="word", state="disabled", font=("Consolas", 10),
                            height=8, relief="flat", bd=0, padx=10, pady=8, bg="#ffffff",
                            fg="#202124", insertwidth=0, yscrollcommand=scroll.set,
                            selectbackground="#cfe3ff")
        scroll.configure(command=self.text.yview)
        scroll.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_configure("ts", foreground="#7a8494")
        self.text.tag_configure("warn", foreground="#b45309")
        self.text.tag_configure("err", foreground="#b91c1c")
        self.text.tag_configure("meta", foreground="#7a8494", font=("Consolas", 9, "italic"))
        self.text.tag_configure("tr", foreground="#1a73e8", font=("Consolas", 10, "italic"))

        statusbar = ttk.Frame(self)
        statusbar.pack(fill="x", padx=14, pady=(4, 8))
        self.engine_lbl = tk.StringVar(value="Pronto · CPU")
        self.engine_lbl_widget = ttk.Label(statusbar, textvariable=self.engine_lbl,
                                           style="Status.TLabel")
        self.engine_lbl_widget.pack(side="left")
        self.session_lbl = tk.StringVar(value="")
        self.session_lbl_widget = ttk.Label(statusbar, textvariable=self.session_lbl,
                                            style="Status.TLabel")
        self.session_lbl_widget.pack(side="right")
        self.tray_check = ttk.Checkbutton(statusbar, text="Chiudi in tray", variable=self.tray_var,
                                          command=self._toggle_close_to_tray)
        self.tray_check.pack(side="right", padx=(0, 12))

        provider = self.cfg.get("translate_provider") or "none"
        pcodes = [code for _, code in TRANSLATE_PROVIDERS]
        self.trans_provider_combo.current(pcodes.index(provider) if provider in pcodes else 0)
        target = self.cfg.get("translate_target") or "IT"
        tcodes = [code for _, code in TRANSLATE_TARGETS]
        self.trans_target_combo.current(tcodes.index(target) if target in tcodes else 0)
        self._update_translate_status()

        self._input_widgets = [
            self.mode_combo, self.dev_combo, self.btn_refresh, self.model_combo,
            self.lang_combo, self.seg_combo, self.pause_combo,
            self.save_text_check, self.save_audio_check, self.save_diag_check,
            self.voice_iso_check, self.auto_level_check, self.auto_profile_check,
            self.refine_check,
            self.btn_models, self.btn_file, self.btn_refine,
            self.rb_cpu, self.rb_gpu,
            self.trans_provider_combo, self.trans_target_combo, self.btn_key,
            self.btn_model,
        ]
        self._attach_help()

    def _attach_help(self):
        """I palloncini: il mouse fermo sopra un controllo ne spiega il mestiere.

        I testi sono gli stessi del README, in breve: chi non ha voglia di
        cercarli deve solo posarci il puntatore sopra.
        """
        items = (
            (self.on_top_check,
             "Tiene questa finestra sopra le altre, cosi' il testo resta visibile mentre lavori "
             "altrove."),
            (self.overlay_check,
             "Apre una seconda finestra trasparente sempre in primo piano con il testo che scorre "
             "(traduzione inclusa).\nTrascinala per spostarla, trascina un bordo per "
             "ridimensionarla, tasto destro per opacita' e chiusura, Ctrl+rotella per "
             "l'opacita'."),
            (self.perf_check,
             "Pannello con CPU, RAM, GPU/VRAM e quanto tempo impiega ogni stadio (cattura, "
             "isolamento, livellamento, motore, traduzione).\nServe a capire se il PC non tiene "
             "il passo."),
            (self.mode_combo,
             "Cosa deve ascoltare.\n"
             "- Periferica di input: microfono o cavo virtuale (VB-Audio CABLE Output, lo stesso "
             "di ShareX).\n"
             "- Audio di sistema (loopback): quello che il PC riproduce, senza installare nulla.\n"
             "- Audio di sistema (DirectShow): stessa cosa via ffmpeg + virtual-audio-capturer, "
             "utile quando il loopback perde parole."),
            (self.dev_combo,
             "Il dispositivo scelto tra quelli che Windows elenca. Se non vedi l'uscita o il "
             "microfono che ti serve, premi RiCarica dopo aver collegato qualcosa."),
            (self.btn_refresh,
             "Rilegge l'elenco dei dispositivi audio: da premere dopo aver collegato o "
             "scollegato qualcosa, installato il cavo virtuale o registrato il filtro DirectShow."),
            (self.model_combo,
             "Quanto e' grande Whisper: tiny -> large-v3-turbo. Piu' grande = piu' preciso e piu' "
             "lento.\nAll'avvio viene scelto in base all'hardware; se il modello non e' gia' nel "
             "PC viene scaricato al primo uso, con la dimensione mostrata prima di partire."),
            (self.lang_combo,
             "La lingua di USCITA del modello, non solo quella parlata.\n"
             "- Auto: testo nella lingua originale.\n"
             "- Lingua fissa: se il parlato e' un'altra lingua, il modello traduce da se' anche "
             "con Traduzione = Nessuna. Con lingua fissa l'app controlla i primi ~6 s e avvisa "
             "se il parlato e' diverso."),
            (self.rb_cpu,
             "Il modello gira sulla CPU: sempre disponibile, un core riservato all'audio resta "
             "libero."),
            (self.rb_gpu,
             "Il modello gira sulla GPU NVIDIA (CUDA). Se la scheda non e' supportata o mancano "
             "le librerie, l'app ripiega da sola sulla CPU e lo scrive in finestra."),
            (self.btn_models,
             "Modelli installati, spazio occupato, download con avanzamento, rimozione e «Usa».\n"
             "Utile per passare a small quando il PC non tiene il tempo reale."),
            (self.btn_update,
             "Scarica la release piu' recente, sostituisce i file del programma e riapre l'app. "
             "models\\, runtime\\, config.json, transcripts\\ e logs\\ non vengono toccati."),
            (self.seg_combo,
             "Il tetto massimo di un blocco: il motore chiude prima se sente una pausa, altrimenti "
             "arriva fin qui.\nSu un brano cantato denso il tetto alto recupera molto (213 s "
             "misurati: 4 s 30,6% - 12 s 54,4% - 20 s 71,8% di sovrapposizione col testo del "
             "file), pero' il testo arriva piu' tardi.\nIl Profilo auto non scende sotto il valore "
             "che scegli tu."),
            (self.pause_combo,
             "Quanto silenzio chiude un blocco prima del tetto. Basso = frasi corte e reattive, "
             "alto = frasi piu' complete ma in ritardo."),
            (self.auto_profile_check,
             "Nei primi secondi capisce se stai ascoltando parlato, audio continuo o musica e "
             "sceglie Blocchi e Pausa al posto tuo, provandoli anche col motore.\nSul parlato "
             "lascia il tuo tetto, sul cantato lo alza. Il verdetto compare in una riga in "
             "finestra."),
            (self.refine_check,
             "Quando fermi una sessione giudicata musica o continuo (con almeno 45 s di audio), "
             "l'audio catturato viene riascoltato tutto insieme con lo stesso codice del pulsante "
             "File..., cosi' il testo finale non puo' restare peggio del file.\nChiede il "
             "permesso prima di sostituire: con No resta quello dal vivo, con Si' quello dal vivo "
             "viene salvato in transcripts\\...-dal-vivo.txt.\nCosta CPU dopo la diretta "
             "(~mezzo minuto per 3 minuti di brano)."),
            (self.overlay_alpha_scale,
             "Opacita' del testo nella finestra sovrapposta, dal 30 al 100%. Funziona anche a "
             "trascrizione avviata e vale anche per il testo di questa finestra."),
            (self.save_text_check,
             "Scrive la sessione in transcripts\\sessione-<data>.txt, con l'intestazione e "
             "l'orario di ogni frase."),
            (self.save_audio_check,
             "Salva l'audio passato al motore in transcripts\\sessione-<data>.ogg (Opus "
             "128 kbps).\nServe a capire se un pezzo mancante se n'era andato nella cattura o "
             "nella trascrizione: contiene solo i blocchi dopo il VAD, quindi e' piu' corto della "
             "sessione reale."),
            (self.save_diag_check,
             "Scrive in logs\\audio-<data>.txt un riepilogo al secondo dell'audio: campioni "
             "catturati, buchi, blocchi persi dal driver, blocchi identici ripetuti, campioni "
             "scartati dal segmentatore e quanti ne arrivano al motore.\nE' lo strumento per "
             "capire dove si perde il parlato."),
            (self.voice_iso_check,
             "Separa la voce dallo strumentale prima di trascrivere (MDX-Net). Serve sulla musica, "
             "costa ~0,6x del tempo reale e ~6 s di coda iniziale.\nSu una sessione giudicata "
             "musica viene saltato da se', perche' sul cantato peggiora il testo."),
            (self.auto_level_check,
             "Porta il parlato al livello giusto quando la sorgente arriva molto bassa (sotto "
             "~ -70 dBFS il filtro del silenzio scarta tutto e non esce testo). Se il volume c'e' "
             "gia', non serve."),
            (self.trans_provider_combo,
             "Cosa traduce ogni frase dopo la trascrizione.\n"
             "- Nessuna: resta il testo originale.\n"
             "- Locale (NLLB-200): gratis e offline, modello da ~650 MB.\n"
             "- DeepL: piu' naturale, serve la tua chiave e la connessione."),
            (self.trans_target_combo,
             "La lingua della traduzione. Non c'entra con Lingua, che invece e' la lingua di "
             "uscita di Whisper."),
            (self.btn_key,
             "Inserisci la chiave DeepL. Viene salvata solo nel config.json di questa cartella e "
             "spedita solo ai server DeepL; non compare nei log."),
            (self.btn_model,
             "Scarica (o rimuove) il modello di traduzione locale NLLB-200, ~650 MB. Serve solo "
             "con Traduzione = Locale."),
            (self.btn_toggle, lambda: (
                "Ferma la sessione. Il testo resta in finestra e nel file di sessione, e se la "
                "sessione era musica o continuo parte la rifinitura, che chiede il permesso prima "
                "di sostituire."
                if self.state == "running" else
                "Avvia la trascrizione dalla sorgente scelta. Durante una sessione i controlli che "
                "cambiano il filo restano bloccati fino al fermo.")),
            (self.btn_file,
             "Trascrive un file audio o video gia' sul PC (mp3, wav, m4a, flac, ogg, mp4, mkv, "
             "mov...): l'audio viene decodificato in locale, non serve convertirlo.\nUsa Modello, "
             "Lingua e Traduzione scelti qui ed e' il percorso piu' preciso, perche' il motore ha "
             "tutto l'audio davanti."),
            (self.btn_refine,
             "Riascolta l'audio di questa sessione con lo stesso codice del pulsante File... e "
             "propone di sostituire il testo. Chiede il permesso: con No non cambia niente, e se "
             "la copia del testo dal vivo non si salva lo scambio non avviene proprio."),
            (self.btn_copy, "Copia tutta la trascrizione negli appunti, traduzione inclusa."),
            (self.btn_save, "Salva il testo in un file che scegli tu (UTF-8)."),
            (self.btn_clear,
             "Svuota la finestra (anche Ctrl+L), chiedendo conferma. La sessione in corso "
             "continua e il file di sessione resta com'era."),
            (self.btn_export,
             "Salva la sessione con i tempi in SRT, WebVTT o testo con timestamp, con un offset di "
             "sincronizzazione se la sessione non inizia a 0 del video."),
            (self.btn_video,
             "Sottotitola un video con ffmpeg portatile: scritte bruciate nell'immagine (ricodifica) "
             "o traccia di sottotitoli senza ricodificare. Chiede l'offset e, se ffmpeg manca, "
             "propone di scaricarlo."),
            (self.status_lbl,
             "Lo stato della sessione. Se resta colorato di ambra con «⚠ ...» c'e' un problema "
             "ancora aperto (es. ⚠ sorgente muta, ⚠ traduzione ferma, ⚠ testo non salvato) e lo "
             "rivedi elencato nel Resoconto quando fermi.\nIl rosso RITARDO ~Ns invece non e' un "
             "guasto: la coda non scarta audio, recupera quando la CPU respira."),
            (self.hint_lbl,
             "La riga che dice cosa manca per partire (dispositivo assente, modello da scaricare, "
             "ffmpeg...). Non e' un errore: quelli stanno in finestra con ⚠ o ✕."),
            (self.engine_lbl_widget,
             "Quale motore sta lavorando adesso: CPU o GPU e il modello in uso."),
            (self.session_lbl_widget,
             "Il file in cui sta finendo questa sessione (testo e audio, se le caselle di salvare "
             "sono accese)."),
            (self.tray_check,
             "La X nasconde la finestra e la trascrizione continua; dal menu destro dell'icona in "
             "basso a destra la richiami o la chiudi per davvero. Serve la libreria pystray: se "
             "manca, l'opzione avvisa e resta spenta."),
        )
        for widget, text in items:
            tooltip_mod.attach(widget, text)
        self._help_widgets = [widget for widget, _ in items]

    def _set_hint(self, text, warn=False):
        self.hint_var.set(text)
        self.hint_lbl.configure(style="HintWarn.TLabel" if warn else "Hint.TLabel")

    def _refresh_devices(self, initial=False, prompt=True):
        mode = self.source_mode
        try:
            if mode == "loopback":
                self.devices = list_output_devices()
            elif mode == "dshow":
                try:
                    self.devices = dshow_mod.list_devices()
                except dshow_mod.DShowError as exc:
                    log.warning("dispositivi DirectShow non disponibili: %s", exc)
                    self.devices = []
            else:
                self.devices = list_input_devices()
        except Exception as exc:
            log.exception("enumerazione dispositivi fallita")
            self.devices = []
            self.status_var.set("Errore audio: %s" % exc)
        names = ["%s — %s" % (d["name"], d["api"]) for d in self.devices]
        self.dev_combo["values"] = names
        if not names:
            self.dev_combo.set("")
            self.device_index = None
            self._set_hint(self._no_device_hint(mode), warn=True)
            if mode == "dshow" and not initial and prompt:
                self.after(50, self._offer_dshow_setup)
            return
        if mode == "dshow" and self.cfg.get("scrcap_attempted"):
            self.cfg["scrcap_attempted"] = False
            self._save_cfg()
        positions = {d["index"]: pos for pos, d in enumerate(self.devices)}
        if mode == "loopback":
            saved = self.cfg.get("loopback_index")
            index = saved if saved in positions else default_output_index(self.devices)
        elif mode == "dshow":
            saved = self.cfg.get("dshow_device")
            index = saved if saved in positions else dshow_mod.guess_device(self.devices)
        else:
            saved = self.cfg.get("device_index")
            index = saved if saved in positions else guess_device(self.devices)
        self.device_index = index
        self.dev_combo.current(positions[index])
        self._on_device_selected()
        if initial:
            log.info("device auto-selezionato (%s): %s", mode, names[positions[index]])

    def _no_device_hint(self, mode):
        if mode == "loopback":
            if os.name != "nt":
                return "L'audio di sistema (loopback) è disponibile solo su Windows."
            return "Nessuna uscita audio rilevata: attiva un dispositivo di riproduzione e premi Ricarica."
        if mode == "dshow":
            if os.name != "nt":
                return "L'audio di sistema (DirectShow) è disponibile solo su Windows."
            if not ffmpeg_mod.is_ready():
                return ("DirectShow richiede ffmpeg: l'app propone di scaricarlo. "
                        "Premi Ricarica per riprovare.")
            reason = dshow_mod.last_list_error()
            detail = (" (ffmpeg: %s)" % reason) if reason else ""
            if self.cfg.get("scrcap_attempted"):
                if dshow_mod.filter_dlls():
                    return (
                        "Nessun dispositivo audio DirectShow rilevato%s. Il filtro è installato "
                        "ma non viene enumerato: premi Ricarica per riprovare la registrazione "
                        "(UAC). Verifica anche un'uscita audio attiva e riavvia; in alternativa "
                        "usa «Audio di sistema (loopback)»." % detail
                    )
                return (
                    "Nessun dispositivo audio DirectShow rilevato%s. L'installazione non "
                    "risulta presente: premi Ricarica per riproporla." % detail
                )
            return ("Nessun dispositivo audio DirectShow rilevato%s: serve "
                    "«virtual-audio-capturer» (screen-capture-recorder). Premi Ricarica per installarlo."
                    % detail)
        return (
            "Nessuna periferica di input rilevata: attiva la virtual cable "
            "(es. VB-Audio CABLE) e premi Ricarica."
        )

    def _on_source_mode_selected(self, _event=None):
        pos = self.mode_combo.current()
        self.source_mode = SOURCE_MODES[pos][1] if 0 <= pos < len(SOURCE_MODES) else "device"
        self.cfg["source_mode"] = self.source_mode
        self._save_cfg()
        self._refresh_devices()

    def _on_device_selected(self, _event=None):
        pos = self.dev_combo.current()
        if pos < 0 or pos >= len(self.devices):
            return
        dev = self.devices[pos]
        self.device_index = dev["index"]
        if self.source_mode == "loopback":
            self.cfg["loopback_index"] = dev["index"]
            self._set_hint(
                "Audio di sistema: viene trascritto tutto ciò che il PC riproduce (WASAPI loopback)."
            )
        elif self.source_mode == "dshow":
            self.cfg["dshow_device"] = dev["index"]
            self._set_hint(
                "Audio di sistema via DirectShow (ffmpeg): usa «virtual-audio-capturer» "
                "per trascrivere tutto ciò che il PC riproduce."
            )
        else:
            self.cfg["device_index"] = dev["index"]
            name = dev["name"].lower()
            if any(h in name for h in ("cable", "vb-audio", "voicemeeter", "virtual", "mix")):
                self._set_hint(
                    "Periferica virtuale selezionata — è la stessa che usa ShareX per registrare l'audio di sistema."
                )
            else:
                self._set_hint(
                    "Suggerimento: per l'audio di sistema usa la virtual cable (es. «CABLE Output» di VB-Audio), "
                    "oppure passa a «Audio di sistema (loopback)»."
                )
        self._save_cfg()

    def _offer_dshow_setup(self):
        if self._closing or self._dshow_setup_open:
            return
        if self.source_mode != "dshow" or self.devices or self.state != "idle":
            return
        self._dshow_setup_open = True
        try:
            if not ffmpeg_mod.is_ready():
                if messagebox.askyesno(
                    "DirectShow — ffmpeg",
                    "La sorgente DirectShow usa ffmpeg per catturare l'audio, "
                    "ma ffmpeg non è installato.\n\nScaricarlo ora (una tantum, circa 90 MB)?",
                    parent=self,
                ):
                    self._download_ffmpeg()
                return
            if self.cfg.get("scrcap_attempted"):
                if dshow_mod.filter_dlls():
                    if not self._dshow_info_shown:
                        self._dshow_info_shown = True
                        reason = dshow_mod.last_list_error()
                        text = (
                            "Il filtro «virtual-audio-capturer» è installato ma ffmpeg non "
                            "lo rileva%s.\n\nRiprovare la registrazione del filtro a 32/64 "
                            "bit (serve la conferma UAC)?" % (
                                " (%s)" % reason if reason else ""
                            )
                        )
                        if messagebox.askyesno(
                            "DirectShow — registrazione", text, parent=self
                        ):
                            self._repair_dshow_registration()
                    return
                # DLL assenti: l'installazione non è presente, si può riproporla.
                self.cfg["scrcap_attempted"] = False
                self._save_cfg()
            size = dshow_mod.SCRCAP_SIZE / 1e6
            if not messagebox.askyesno(
                "DirectShow — dispositivo mancante",
                "Nessun dispositivo audio DirectShow rilevato.\n\n"
                "Per trascrivere l'audio del PC serve il filtro «virtual-audio-capturer» "
                "del pacchetto open source screen-capture-recorder (v%s, %.0f MB), "
                "scaricato da github.com/rdp.\n\n"
                "L'installazione richiede i permessi di amministratore (UAC); "
                "al termine l'app si riavvia.\n\nScaricare e installare ora?"
                % (dshow_mod.SCRCAP_VERSION, size),
                parent=self,
            ):
                return
            self._install_screencap()
        finally:
            self._dshow_setup_open = False

    def _install_screencap(self):
        if self._scrcap_downloading:
            return
        self._scrcap_downloading = True
        self.status_var.set("scarico screen-capture-recorder…")
        self._insert(None, "Scarico screen-capture-recorder (installazione una tantum)…", "meta")
        threading.Thread(target=self._install_screencap_worker, daemon=True).start()

    def _install_screencap_worker(self):
        last = {"t": 0.0}

        def progress(done, total):
            now = time.time()
            if now - last["t"] >= 1.0:
                last["t"] = now
                self.ui_q.put(("scrcap_progress", done / 1e6))

        try:
            path = dshow_mod.ensure_installer(progress)
            self.ui_q.put(("scrcap_install", None))
            code = dshow_mod.run_installer(path)
            log.info("DLL audio_sniffer installate: %s", dshow_mod.filter_dlls())
            self.ui_q.put(("scrcap_done", code))
        except Exception as exc:
            self.ui_q.put(("scrcap_failed", str(exc)))

    def _repair_dshow_registration(self):
        if self._scrcap_downloading:
            return
        self._scrcap_downloading = True
        self.status_var.set("registro il filtro DirectShow… conferma UAC")
        self._insert(None, "Registro il filtro audio DirectShow (richiede UAC)…", "meta")
        threading.Thread(target=self._repair_dshow_worker, daemon=True).start()

    def _repair_dshow_worker(self):
        try:
            code = dshow_mod.register_filters()
            self.ui_q.put(("scrcap_register_done", code))
        except Exception as exc:
            self.ui_q.put(("scrcap_failed", str(exc)))

    def _restart_app(self):
        root = config.BASE_DIR
        exe = os.path.join(root, "noScribeLive.exe")
        try:
            if os.path.isfile(exe):
                subprocess.Popen([exe], cwd=root)
            else:
                subprocess.Popen(
                    [sys.executable, os.path.join(root, "app", "main.py")], cwd=root
                )
        except Exception as exc:
            messagebox.showerror(
                "Riavvio", "Riavvio automatico non riuscito: %s\nRiapri l'app manualmente." % exc,
                parent=self,
            )
            return
        log.info("riavvio dell'app richiesto dopo l'installazione")
        self._quit()

    def _init_engine_choices(self):
        labels = [label for label, _ in LANGUAGES]
        codes = [code for _, code in LANGUAGES]
        code = self.cfg.get("language") or "auto"
        self.lang_combo.current(codes.index(code) if code in codes else 0)

        secs = self._segment_seconds()
        pos = min(range(len(SEGMENT_CHOICES)), key=lambda i: abs(SEGMENT_CHOICES[i] - secs))
        self.seg_combo.current(pos)
        pause = self._pause_seconds()
        pos = min(range(len(PAUSE_CHOICES)), key=lambda i: abs(PAUSE_CHOICES[i] - pause))
        self.pause_combo.current(pos)

        cuda = engine_mod.cuda_device_count()
        self.cuda_count = cuda
        self.gpu_vram = engine_mod.gpu_memory_mb() if cuda else 0
        pref = self.cfg.get("compute")
        if pref not in ("cpu", "gpu"):
            pref = "auto"
        if cuda > 0:
            self.gpu_name = engine_mod.gpu_name()
            info = self.gpu_name
            if self.gpu_vram:
                info += " · %.1f GB" % (self.gpu_vram / 1024.0)
            self.gpu_info_var.set(info)
            self.rb_gpu.configure(state="normal")
            self.compute_var.set("cpu" if pref == "cpu" else "gpu")
        else:
            self.gpu_name = None
            self.gpu_info_var.set("non rilevata")
            self.rb_gpu.configure(state="disabled")
            self.compute_var.set("cpu")
            if pref == "gpu":
                # GPU chosen on another machine: remember it, use CPU here
                self.cfg["compute"] = "gpu"

        model = self.cfg.get("model")
        if model not in MODELS:
            model = engine_mod.recommended_model(
                cuda, self.gpu_vram, engine_mod.physical_cores(), engine_mod.total_ram_gb()
            )
        self.model_combo.set(model)
        self._update_engine_label()

    def _on_model_selected(self, _event=None):
        model = self.model_combo.get()
        self.cfg["model"] = model
        self._save_cfg()
        if not engine_mod.model_downloaded(model):
            self.status_var.set(
                "Modello %s non installato — premi Avvia per scaricarlo" % model
            )
        self._refresh_model_rows()

    def _segment_seconds(self):
        try:
            secs = float(self.cfg.get("segment_seconds", 4))
        except (TypeError, ValueError):
            secs = 4.0
        return min(float(max(SEGMENT_CHOICES)), max(float(min(SEGMENT_CHOICES)), secs))

    def _on_segment_selected(self, _event=None):
        pos = self.seg_combo.current()
        if 0 <= pos < len(SEGMENT_CHOICES):
            self.cfg["segment_seconds"] = SEGMENT_CHOICES[pos]
            self._save_cfg()

    def _pause_seconds(self):
        try:
            secs = float(str(self.cfg.get("pause_seconds", 0.4)).replace(",", "."))
        except (TypeError, ValueError):
            secs = 0.4
        return min(float(max(PAUSE_CHOICES)), max(float(min(PAUSE_CHOICES)), secs))

    def _on_pause_selected(self, _event=None):
        pos = self.pause_combo.current()
        if 0 <= pos < len(PAUSE_CHOICES):
            self.cfg["pause_seconds"] = PAUSE_CHOICES[pos]
            self._save_cfg()

    # ---------- models ----------

    def _open_models(self):
        if self.state != "idle":
            return
        if self.models_win is not None and self.models_win.winfo_exists():
            self.models_win.lift()
            self.models_win.focus_force()
            return
        win = tk.Toplevel(self)
        win.title("Modelli Whisper")
        win.transient(self)
        win.resizable(False, False)
        win.configure(bg="#eef0f3")
        width, height = 660, 430
        self.update_idletasks()
        x = self.winfo_rootx() + max(0, (self.winfo_width() - width) // 2)
        y = self.winfo_rooty() + max(0, (self.winfo_height() - height) // 2)
        win.geometry("%dx%d+%d+%d" % (width, height, x, y))
        head = ttk.Frame(win)
        head.pack(fill="x", padx=14, pady=(12, 2))
        ttk.Label(head, text="Modelli disponibili", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            head,
            text=("I file restano su questo PC (cartella models/). "
                  "Servono solo quando avvii la trascrizione; la dimensione è indicativa."),
            style="Hint.TLabel", wraplength=620, justify="left",
        ).pack(anchor="w", pady=(2, 0))
        body = ttk.Frame(win)
        body.pack(fill="both", expand=True, padx=14, pady=8)
        self.model_rows = {}
        for name in MODELS:
            rowf = ttk.Frame(body)
            rowf.pack(fill="x", pady=3)
            ttk.Label(rowf, text=name, width=16,
                      font=("Segoe UI", 9, "bold")).pack(side="left")
            status = tk.StringVar(value="…")
            ttk.Label(rowf, textvariable=status, width=24,
                      style="Status.TLabel").pack(side="left")
            bar = ttk.Progressbar(rowf, length=140, maximum=100)
            bar.pack(side="left", padx=(4, 8))
            action = ttk.Button(
                rowf, text="Usa", width=9,
                command=lambda n=name: self._model_action(n),
            )
            action.pack(side="right")
            remove = ttk.Button(
                rowf, text="Rimuovi", width=9,
                command=lambda n=name: self._remove_model(n),
            )
            remove.pack(side="right", padx=(0, 4))
            self.model_rows[name] = {
                "status": status, "bar": bar, "action": action, "remove": remove,
            }
        foot = ttk.Frame(win)
        foot.pack(fill="x", padx=14, pady=(0, 12))
        ttk.Label(foot, text="La rimozione cancella i file: potrai scaricarli di nuovo.",
                  style="Hint.TLabel").pack(side="left")
        ttk.Button(foot, text="Chiudi", width=9, command=self._close_models).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", self._close_models)
        self.models_win = win
        self._refresh_model_rows()

    def _close_models(self):
        if self.models_win is not None:
            try:
                self.models_win.destroy()
            except tk.TclError:
                pass
        self.models_win = None
        self.model_rows = {}

    def _model_action(self, name):
        if engine_mod.model_downloaded(name):
            self._use_model(name)
        else:
            self._download_model(name)

    def _use_model(self, name):
        if self.state != "idle":
            return
        self.model_combo.set(name)
        self._on_model_selected()
        self.status_var.set("Modello selezionato: %s" % name)

    def _download_model(self, name):
        if self._mgr_downloading or self.state != "idle":
            return
        self._mgr_downloading = name
        self._mgr_last = 0.0
        self.btn_toggle.configure(state="disabled", bg="#93b4ea")
        self.status_var.set("Scarico modello %s…" % name)
        threading.Thread(
            target=self._download_model_worker, args=(name,), daemon=True
        ).start()
        self._refresh_model_rows()

    def _download_model_worker(self, name):
        try:
            engine_mod.ensure_model(name)
            self.ui_q.put(("mgr_done", name, None))
        except Exception as exc:
            log.exception("download modello %s fallito", name)
            self.ui_q.put(("mgr_done", name, str(exc)))

    def _remove_model(self, name):
        if self._mgr_downloading or self.state != "idle":
            return
        path = engine_mod.model_cache_dir(name)
        size = self._dir_size(path) if path else 0
        parent = self.models_win if self.models_win is not None else self
        note = ""
        if name == self.model_combo.get():
            note = "\n\nÈ il modello selezionato: verrà scaricato di nuovo al prossimo avvio."
        if not messagebox.askyesno(
            "Rimuovi modello",
            "Eliminare il modello «%s» (%s) dal disco?%s\n\n"
            "Potrai scaricarlo di nuovo quando serve." % (name, _size_text(size), note),
            parent=parent,
        ):
            return
        try:
            # libera il modello eventualmente ancora caricato da una sessione precedente
            self.engine = None
            engine_mod.remove_model(name)
        except Exception as exc:
            log.exception("rimozione modello %s fallita", name)
            messagebox.showerror("Rimozione non riuscita", str(exc), parent=parent)
            return
        self.status_var.set("Modello %s rimosso" % name)
        self._refresh_model_rows()

    def _refresh_model_rows(self):
        if self.models_win is None:
            return
        try:
            if not self.models_win.winfo_exists():
                return
        except tk.TclError:
            return
        current = self.model_combo.get()
        busy = self.state != "idle" or self._mgr_downloading is not None
        for name in MODELS:
            row = self.model_rows.get(name)
            if row is None:
                continue
            if name == self._mgr_downloading:
                row["status"].set("scarico…")
                row["action"].configure(text="Scarico…", state="disabled")
                row["remove"].configure(state="disabled")
                continue
            installed = engine_mod.model_downloaded(name)
            if installed:
                size = self._dir_size(engine_mod.model_cache_dir(name))
                in_use = name == current
                row["status"].set(("in uso" if in_use else "installato") + " · " + _size_text(size))
                row["bar"]["value"] = 100
                row["action"].configure(
                    text="In uso" if in_use else "Usa",
                    state="disabled" if busy or in_use else "normal",
                )
                row["remove"].configure(state="disabled" if busy else "normal")
            else:
                expected = MODEL_BYTES.get(name, 0)
                row["status"].set("non installato · ~" + _size_text(expected))
                row["bar"]["value"] = 0
                row["action"].configure(text="Scarica", state="disabled" if busy else "normal")
                row["remove"].configure(state="disabled")

    def _on_language_selected(self, _event=None):
        pos = self.lang_combo.current()
        if 0 <= pos < len(LANGUAGES):
            self.cfg["language"] = LANGUAGES[pos][1]
            self._save_cfg()

    def _on_compute_changed(self):
        if self.compute_var.get() == "gpu" and not self.cuda_count:
            self.compute_var.set("cpu")
            return
        self.cfg["compute"] = self.compute_var.get()
        self._save_cfg()
        self._update_engine_label()

    def _on_translate_changed(self, _event=None):
        pos = self.trans_provider_combo.current()
        self.cfg["translate_provider"] = (
            TRANSLATE_PROVIDERS[pos][1] if 0 <= pos < len(TRANSLATE_PROVIDERS) else "none"
        )
        pos = self.trans_target_combo.current()
        if 0 <= pos < len(TRANSLATE_TARGETS):
            self.cfg["translate_target"] = TRANSLATE_TARGETS[pos][1]
        self._save_cfg()
        self._update_translate_status()

    def _update_translate_status(self):
        provider = self.cfg.get("translate_provider")
        idle = self.state == "idle"
        if provider == "deepl":
            key = os.environ.get("DEEPL_API_KEY") or self.cfg.get("deepl_api_key") or ""
            self.trans_key_var.set("chiave impostata" if key else "chiave mancante")
            self.btn_key.configure(state="normal" if idle else "disabled")
        elif provider == "local":
            if self._downloading:
                self.trans_key_var.set("scarico modello…")
            elif translate_mod.local_model_ready():
                size_mb = translate_mod.local_model_size() / 1e6
                self.trans_key_var.set("modello pronto (%.0f MB)" % size_mb)
            else:
                self.trans_key_var.set("modello mancante")
            self.btn_key.configure(state="disabled")
        else:
            self.trans_key_var.set("")
            self.btn_key.configure(state="disabled")
        self._update_model_button()

    def _update_model_button(self):
        provider = self.cfg.get("translate_provider")
        if provider != "local" or self.state != "idle":
            self.btn_model.configure(state="disabled")
        elif self._downloading:
            self.btn_model.configure(text="Scarico…", state="disabled")
        elif translate_mod.local_model_ready():
            self.btn_model.configure(text="Rimuovi", state="normal")
        else:
            self.btn_model.configure(text="Scarica", state="normal")

    def _toggle_local_model(self):
        if self._downloading or self.state != "idle":
            return
        if translate_mod.local_model_ready():
            if not messagebox.askyesno(
                "Rimuovi modello",
                "Eliminare il modello NLLB locale (≈%.0f MB)?\n\n"
                "La traduzione locale resterà disattivata finché non lo scarichi di nuovo."
                % (translate_mod.local_model_size() / 1e6),
                parent=self,
            ):
                return
            try:
                translate_mod.remove_local_model()
            except OSError as exc:
                messagebox.showerror("Errore", "Rimozione non riuscita:\n%s" % exc, parent=self)
                return
            log.info("modello NLLB rimosso")
            self._insert(None, "Modello NLLB rimosso dal disco.", "meta")
            self.status_var.set("Modello NLLB rimosso")
            self._update_translate_status()
        else:
            self._download_local()

    def _download_local(self):
        self._downloading = True
        self._dl_last_update = 0.0
        self.trans_key_var.set("scarico modello…")
        self._update_model_button()
        threading.Thread(target=self._download_local_worker, daemon=True).start()

    def _download_local_worker(self):
        try:
            translate_mod.download_local_model()
        except Exception as exc:
            self.ui_q.put(("model_failed", str(exc)))
        else:
            self.ui_q.put(("model_done", translate_mod.local_model_size() / 1e6))

    def _edit_api_key(self):
        key = simpledialog.askstring(
            "DeepL API key",
            "Inserisci la chiave API DeepL (le chiavi gratuite finiscono con :fx):",
            parent=self,
            show="*",
        )
        if key is None:
            return
        self.cfg["deepl_api_key"] = key.strip()
        self._save_cfg()
        self._update_translate_status()

    def _update_engine_label(self):
        if self.engine_desc == "Pronto":
            where = "GPU" if self.compute_var.get() == "gpu" else "CPU"
            self.engine_lbl.set("Pronto · " + where)
        else:
            self.engine_lbl.set(self.engine_desc)

    def _toggle_topmost(self):
        value = bool(self.on_top_var.get())
        self.attributes("-topmost", value)
        self.cfg["always_on_top"] = value
        self._save_cfg()

    # ---------- session ----------

    def _toggle(self):
        if self.state == "idle":
            self._start()
        elif self.state == "running":
            self._stop()
        elif self.state == "file":
            if self.file_stop is not None:
                self.file_stop.set()
            self.btn_toggle.configure(text="Annullo…", state="disabled", bg="#d9534f")
            self.status_var.set("Annullo trascrizione file…")

    def _start(self):
        if self.source_mode == "dshow" and not ffmpeg_mod.is_ready():
            question = (
                "La sorgente «Audio di sistema (DirectShow)» richiede ffmpeg.\n\n"
                "Scaricare la versione portatile (~150 MB) in tools\\ffmpeg?"
            )
            if messagebox.askyesno("ffmpeg", question, parent=self):
                self._download_ffmpeg()
            return
        if self.device_index is None:
            if self.source_mode == "loopback":
                detail = ("Nessuna uscita audio disponibile per il loopback di sistema.\n\n"
                          "Attiva un dispositivo di riproduzione e premi «Ricarica».")
            elif self.source_mode == "dshow":
                detail = ("Nessun dispositivo audio DirectShow disponibile.\n\n"
                          "Installa «virtual-audio-capturer» (screen-capture-recorder) "
                          "e premi «Ricarica».")
            else:
                detail = ("Nessuna periferica audio di input disponibile.\n\n"
                          "Attiva la virtual cable (es. VB-Audio CABLE) e premi «Ricarica».")
            messagebox.showerror("Nessun dispositivo", detail, parent=self)
            return
        if self.state != "idle":
            return
        if self._mgr_downloading:
            messagebox.showinfo(
                "Download in corso",
                "Attendi la fine del download del modello %s." % self._mgr_downloading,
                parent=self,
            )
            return
        model = self.model_combo.get()
        if not engine_mod.model_downloaded(model):
            expected = MODEL_BYTES.get(model)
            size = (" circa %s" % _size_text(expected)) if expected else ""
            if not messagebox.askyesno(
                "Modello non installato",
                "Il modello «%s» non è ancora sul PC.\n\n"
                "Devo scaricarlo%s da Hugging Face (una tantum). Procedo ora?\n\n"
                "Puoi gestire i modelli anche dal pulsante «Modelli…»." % (model, size),
                parent=self,
            ):
                self.status_var.set("Modello %s non scaricato" % model)
                return
        self.state = "loading"
        self._set_inputs_enabled(False)
        self.btn_toggle.configure(text="Carico…", state="disabled", bg="#93b4ea")
        self.status_var.set("Carico modello %s…" % model)
        self.stop_event = threading.Event()
        self.active_stop = self.stop_event
        device = "cuda" if self.compute_var.get() == "gpu" else "cpu"
        tr_cfg = self._translate_config(device)
        threading.Thread(
            target=self._start_worker,
            args=(self.stop_event, device, model, self.device_index,
                  self.source_mode, tr_cfg),
            daemon=True,
        ).start()

    def _transcribe_file(self):
        if self.state != "idle":
            return
        if self.refine_stop is not None:
            self.status_var.set("Rifinitura in corso: attendi la fine o annullala")
            return
        if (self._mgr_downloading or self._downloading or self._ffmpeg_downloading
                or self._updating or self._rendering):
            messagebox.showinfo(
                "Operazione in corso",
                "Attendi la fine dell'operazione in corso prima di trascrivere un file.",
                parent=self,
            )
            return
        path = filedialog.askopenfilename(
            parent=self,
            title="Trascrivi un file audio o video",
            filetypes=[
                ("Audio e video",
                 "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma *.mp4 *.mkv *.mov *.avi *.webm"),
                ("Tutti i file", "*.*"),
            ],
        )
        if not path:
            return
        model = self.model_combo.get()
        if not engine_mod.model_downloaded(model):
            expected = MODEL_BYTES.get(model)
            size = (" circa %s" % _size_text(expected)) if expected else ""
            if not messagebox.askyesno(
                "Modello non installato",
                "Il modello «%s» non è ancora sul PC.\n\n"
                "Devo scaricarlo%s da Hugging Face (una tantum). Procedo ora?\n\n"
                "Puoi gestire i modelli anche dal pulsante «Modelli…»." % (model, size),
                parent=self,
            ):
                self.status_var.set("Modello %s non scaricato" % model)
                return
        if self.transcript:
            choice = messagebox.askyesnocancel(
                "Trascrizione file",
                "La finestra contiene già una trascrizione.\n\n"
                "Sì = svuota e trascrivi solo il file\n"
                "No = aggiungi in coda al testo esistente",
                parent=self,
            )
            if choice is None:
                return
            if choice:
                self._reset_content()
        device = "cuda" if self.compute_var.get() == "gpu" else "cpu"
        tr_cfg = self._translate_config(device)
        self.state = "file"
        self.file_stop = threading.Event()
        self.active_stop = self.file_stop
        self.session_start = time.time()
        if self.cfg.get("save_session_text", False):
            self.session_path = os.path.join(
                config.TRANSCRIPTS_DIR, time.strftime("sessione-file-%Y%m%d-%H%M%S.txt")
            )
        else:
            self.session_path = None
        self.session_audio_path = None
        self._set_inputs_enabled(False)
        self.btn_toggle.configure(text="Annulla", state="normal", bg="#d9534f")
        self.status_var.set("Preparo %s…" % os.path.basename(path))
        self.session_lbl.set(os.path.basename(self.session_path or ""))
        threading.Thread(
            target=self._file_worker,
            args=(self.file_stop, device, model, path, tr_cfg),
            daemon=True,
        ).start()

    def _file_worker(self, stop_event, device, model, path, tr_cfg):
        self._begin_session_log("file", model, device, tr_cfg=tr_cfg, audio_file=path,
                                stamp=time.strftime("%Y%m%d-%H%M%S"))
        if not self._ensure_model_ui(model):
            return
        eng = self._create_engine(model, device)
        if eng is None:
            return
        translator = self._build_translator(tr_cfg)
        label = None
        target_label = None
        if translator is not None:
            label = tr_cfg["label"]
            target_label = tr_cfg["target_label"]
            if tr_cfg["provider"] == "local":
                label += " · " + ("GPU" if translator.device == "cuda" else "CPU")
        self._write_session_header(
            eng, label, target_label, source="File: " + os.path.basename(path)
        )
        self.ui_q.put(("file_open", os.path.basename(path)))
        try:
            audio, total_s = media_mod.decode_media(path, stop=stop_event)
        except media_mod.MediaCancelled:
            self.ui_q.put(("file_done", 0, 0.0, True))
            return
        except Exception as exc:
            log.exception("decodifica file fallita")
            self.ui_q.put(("file_error", "Impossibile leggere il file: %s" % exc))
            return
        if stop_event.is_set():
            self.ui_q.put(("file_done", 0, 0.0, True))
            return
        if total_s <= 0:
            self.ui_q.put(("file_error", "Il file non contiene una traccia audio."))
            return
        self.ui_q.put(("file_progress", 0, total_s))
        last = {"t": 0.0, "pct": -1}

        def progress(fraction):
            pct = int(max(0.0, min(1.0, fraction)) * 100)
            now = time.time()
            if pct >= 100 or (pct != last["pct"] and now - last["t"] >= 0.3):
                last["pct"] = pct
                last["t"] = now
                self.ui_q.put(("file_progress", pct, total_s))

        try:
            segments, detected = eng.transcribe_file(
                audio,
                language=self.cfg.get("language"),
                total_duration=total_s,
                progress=progress,
                stop=stop_event,
            )
        except Exception as exc:
            log.exception("trascrizione file fallita")
            self.ui_q.put(("file_error", "Trascrizione non riuscita: %s" % exc))
            return
        lines = 0
        for start, end, text in segments:
            text = self._clean_text(text, end - start)
            if not text:
                continue
            translated = None
            if translator is not None:
                try:
                    translated = translator.translate(text, src_lang=detected)
                except Exception as exc:
                    log.warning("traduzione fallita: %s", exc)
                    self.ui_q.put(("warn", "Traduzione non disponibile: %s" % exc))
                    translator = None
            self.ui_q.put(("file_line", start, end, text, translated))
            lines += 1
        self.ui_q.put(("file_done", lines, total_s, stop_event.is_set()))

    def _finish_file_ui(self):
        self.file_stop = None
        self.active_stop = None
        self.state = "idle"
        self.btn_toggle.configure(text="Avvia", state="normal", bg="#1a73e8")
        self._set_inputs_enabled(True)
        self._end_session_log("trascrizione file conclusa")

    def _translate_config(self, device):
        provider = self.cfg.get("translate_provider")
        if provider not in ("deepl", "local"):
            return None
        target_code = self.cfg.get("translate_target") or "IT"
        target_label = dict((code, label) for label, code in TRANSLATE_TARGETS).get(
            target_code, target_code
        )
        label = dict((code, text) for text, code in TRANSLATE_PROVIDERS).get(provider, provider)
        tr_cfg = {
            "provider": provider,
            "target": target_code,
            "label": label,
            "target_label": target_label,
            "key": os.environ.get("DEEPL_API_KEY") or self.cfg.get("deepl_api_key") or "",
            "device": device,
        }
        if provider == "deepl" and not tr_cfg["key"]:
            self.ui_q.put(("warn", "Traduzione disattivata: chiave API DeepL mancante"))
            return None
        return tr_cfg

    def _create_engine(self, model, device):
        try:
            return engine_mod.Engine(model, device)
        except Exception as exc:
            if device != "cuda":
                self.ui_q.put(("failed", str(exc)))
                return None
            log.exception("init GPU fallita, provo CPU")
            cpu_model = engine_mod.recommended_model(
                0, 0, engine_mod.physical_cores(), engine_mod.total_ram_gb()
            )
            self.ui_q.put(
                ("warn", "GPU non disponibile — passo alla CPU con modello %s" % cpu_model)
            )
            if not self._ensure_model_ui(cpu_model):
                return None
            try:
                return engine_mod.Engine(cpu_model, "cpu")
            except Exception as exc2:
                self.ui_q.put(("failed", str(exc2)))
                return None

    def _build_translator(self, tr_cfg):
        if tr_cfg is None:
            return None
        try:
            if tr_cfg["provider"] == "deepl":
                return translate_mod.DeepLTranslator(tr_cfg["key"], tr_cfg["target"])
            return translate_mod.LocalTranslator(tr_cfg["target"], device=tr_cfg["device"])
        except Exception as exc:
            log.warning("traduzione non avviata: %s", exc)
            self._problem("translate", "Traduzione disattivata: %s. Il testo resta "
                          "quello originale." % exc, "traduzione ferma", "warn")
            return None

    def _ensure_model_ui(self, model):
        if engine_mod.model_downloaded(model):
            return True
        self.ui_q.put(("model_dl", model, engine_mod.model_cache_dir(model)))
        try:
            engine_mod.ensure_model(model)
        except Exception as exc:
            log.exception("download modello %s fallito", model)
            self.ui_q.put(
                ("failed", "Download del modello %s non riuscito: %s" % (model, exc))
            )
            return False
        self.ui_q.put(("model_ready", model))
        return True

    def _start_worker(self, stop_event, device, model, audio_index, source_mode, tr_cfg):
        # il timbro nasce qui: e' lo stesso del file di log e dei file di transcript
        self.session_stamp = time.strftime("%Y%m%d-%H%M%S")
        self._begin_session_log("diretta", model, device, audio_index, source_mode, tr_cfg)
        if not self._ensure_model_ui(model):
            self._end_session_log()
            return
        if device == "cpu" and model in ("medium", "large-v3", "large-v3-turbo"):
            self.ui_q.put(
                ("warn",
                 "Modello %s su CPU: se la trascrizione accumula ritardo scegli "
                 "small o la GPU." % model)
            )
        eng = self._create_engine(model, device)
        if eng is None:
            self._end_session_log()
            return
        translator = self._build_translator(tr_cfg)

        session_queue = queue.Queue()
        self.engine = eng
        self.queue = session_queue
        self.auto_lang = None
        self.auto_cuts = None
        self.auto_verdict = None
        # l'Isolatore voce va saltato solo per la sessione giudicata musica:
        # il tick dell'utente resta dov'e'
        self.iso_bypass = False
        secs = self._segment_seconds()
        stamp = self.session_stamp
        self._begin_audio_diag(stamp)
        # i tempi per stadio si raccolgono sempre: costano ~1 us a chiamata e senza
        # di loro un registro non dice dove il PC ha sprecato il secondo
        self.perf = perf_mod.Perf()
        self._perf_prev = self.perf.snapshot()
        self.segmenter = Segmenter(
            lambda audio, ts: self._enqueue(session_queue, audio, ts),
            pause_s=self._pause_seconds(),
            max_segment_s=secs,
            stats=self.audio_diag,
        )
        self.session_start = time.time()
        base = os.path.join(config.TRANSCRIPTS_DIR, "sessione-" + stamp)
        self.session_path = (
            (base + ".txt") if self.cfg.get("save_session_text", False) else None
        )
        self.session_audio_path = None
        self.session_recorder = None
        recorder = None
        audio_name = None
        if self.cfg.get("save_session_audio", False):
            try:
                audio_path = base + ".ogg"
                recorder = session_audio_mod.OggRecorder(audio_path)
                self.session_audio_path = audio_path
                self.session_recorder = recorder
                audio_name = os.path.basename(audio_path)
            except Exception as exc:
                log.warning("registrazione audio sessione non disponibile: %s", exc)
                self._problem("ogg", "Non riesco ad aprire il file audio della sessione: "
                              "%s. Il testo continua, ma l'audio di questi %d minuti non "
                              "viene registrato." % (exc, int(REFINE_KEEP_S // 60)),
                              "audio non salvato", "bad")
                self.session_audio_path = None
        self.cues = []
        self.dropped = 0
        self._raw_parts = deque()
        self._raw_start_s = 0.0
        self._raw_end_s = 0.0
        self._capture_tap = True
        # il conto dei guai riparte con la sessione
        self._problems = {}
        self._problem_order = []
        self._bad = {}
        self._session_open = True
        self._report_done = False
        self._cap_last_t = time.time()
        self._engine_last_t = time.time()
        self._watch_last = 0.0
        self._lost_reported = 0
        self._stall_cap = False
        self._stall_engine = False
        self._prev_capture = None
        self._repeat_run = 0
        self._repeat_warned = False
        self._silent_noted = False
        self._lang_checked = False
        self._lang_buf = []
        with self._backlog_lock:
            self.backlog_s = 0.0
        self._lag_warned = False
        self.latencies.clear()
        label = None
        target_label = None
        if translator is not None:
            label = tr_cfg["label"]
            target_label = tr_cfg["target_label"]
            if tr_cfg["provider"] == "local":
                label += " · " + ("GPU" if translator.device == "cuda" else "CPU")
        self.session_labels = {"provider": label, "target": target_label,
                               "audio_name": audio_name}
        self._write_session_header(eng, label, target_label, audio_name=audio_name)
        try:
            self.audio.start(
                audio_index, self._on_audio,
                loopback=(source_mode == "loopback"),
                dshow=(source_mode == "dshow"),
                on_error=self._on_audio_error,
            )
        except Exception as exc:
            log.exception("avvio audio fallito")
            if recorder is not None:
                try:
                    recorder.close()
                except Exception:
                    log.warning("chiusura audio sessione fallita", exc_info=True)
            self._end_audio_diag()
            self._end_session_log("avvio della sorgente audio fallito")
            self.ui_q.put(("failed", str(exc)))
            return
        self.worker = threading.Thread(
            target=self._worker,
            args=(session_queue, stop_event, eng, translator, recorder),
            daemon=True,
        )
        self.worker.start()
        self.ui_q.put(("started", eng.describe()))

    def _begin_audio_diag(self, stamp):
        self.audio_diag = audio_diag_mod.AudioDiag()
        self.diag_path = None
        self.diag_stop = None
        self._diag_lost0 = audio_mod.capture_losses()
        self._cap_n = 0
        self._cap_mark_n = 0
        self._cap_mark_t = time.time()
        if not self.cfg.get("save_audio_diag", False):
            return
        self.diag_path = os.path.join(config.LOGS_DIR, "audio-%s.txt" % stamp)
        stop = threading.Event()
        self.diag_stop = stop
        threading.Thread(
            target=self._diag_writer,
            args=(self.audio_diag, self.diag_path, stop, self._diag_lost0),
            daemon=True,
        ).start()

    def _end_audio_diag(self):
        stop, self.diag_stop = self.diag_stop, None
        if stop is not None:
            stop.set()

    def _perf_line(self):
        """Tempi per stadio in una riga: vanno nel registro anche a pannello chiuso."""
        snap = self.perf.snapshot() if self.perf is not None else None
        if snap is None:
            return None
        parts = []
        for stage in perf_mod.STAGES:
            if not snap["n"][stage]:
                continue
            ratio = snap["sec"][stage] / max(1e-6, snap["audio"][stage])
            parts.append("%s %.1fs (%.2fx rt, %d)"
                         % (perf_mod.LABELS[stage].lower(), snap["sec"][stage],
                            ratio, snap["n"][stage]))
        return "tempi per stadio: " + (" · ".join(parts) if parts else "nessuno stage misurato")

    def _begin_session_log(self, kind, model, device, audio_index=None,
                           source_mode=None, tr_cfg=None, audio_file=None, stamp=None):
        """logs\\sessione-<timbro>.log: tutto quello che il programma dice ora."""
        self.session_log = None
        stamp = stamp or self.session_stamp
        cfg = self.cfg
        try:
            prof = engine_mod.hardware_profile()
        except Exception:
            prof = {}
        hardware = "%d core fisici / %d logici" % (
            prof.get("physical_cores") or 0, prof.get("logical_cores") or 0)
        if prof.get("ram_gb"):
            hardware += " · %.1f GB RAM" % prof["ram_gb"]
        if prof.get("cuda"):
            hardware += " · GPU CUDA: %s (%d MB)" % (prof.get("gpu") or "?",
                                                     int(prof.get("vram_mb") or 0))
        else:
            hardware += " · nessuna GPU CUDA utilizzabile"
        lines = [
            "=== noScribe Live v%s · registro sessione (%s) ==="
            % (update_mod.APP_VERSION, kind),
            "avvio: %s · PC: %s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                       platform.platform(), hardware),
            "motore: modello %s · %s" % (model, device),
            "sorgente: %s%s" % (source_mode or kind,
                                "" if audio_index is None else " · indice %s" % audio_index),
            "ritaglio: blocco max %.1fs · pausa %.1fs · lingua %s"
            % (float(cfg.get("segment_seconds", 4)), float(cfg.get("pause_seconds", 0.4)),
               cfg.get("language") or "auto"),
            "opzioni: profilo auto %s · rifinisci alla fine %s · isola voce %s · "
            "livella voce %s · salva testo %s · salva audio %s · log audio %s"
            % tuple("acceso" if cfg.get(k) else "spento" for k in (
                "auto_profile", "refine_final", "voice_isolation", "auto_level",
                "save_session_text", "save_session_audio", "save_audio_diag")),
            "traduzione: %s" % ("nessuna" if not tr_cfg else "%s → %s · chiave %s" % (
                tr_cfg.get("provider"), tr_cfg.get("target"),
                "presente" if tr_cfg.get("key") else "assente")),
        ]
        if audio_file:
            lines.append("file: %s" % os.path.basename(audio_file))
        try:
            handler = session_log_mod.start(config.LOGS_DIR, stamp, lines)
        except Exception:
            log.exception("registro di sessione non avviato")
            return
        self.session_log = handler
        if handler.error is not None:
            log.warning("registro di sessione non scrivibile: %s", handler.error)
            self._problem("session_log", "Il registro di questa sessione non si puo' "
                          "scrivere in «logs\\»: %s. La trascrizione continua, ma alla "
                          "fine non avrai il file da mandarmi." % _reason(handler.error),
                          "registro spento", "warn")

    def _end_session_log(self, note=None):
        """Chiude il registro col riepilogo: e' la prima cosa che leggo."""
        handler, self.session_log = self.session_log, None
        if handler is None:
            return None
        ran = time.time() - self.session_start if self.session_start else 0.0
        snap = self.audio_diag.snapshot() if self.audio_diag is not None else None
        lines = ["--- fine del registro ---"]
        if note:
            lines.append("nota: %s" % note)
        counts = [
            "durata %.1f s" % ran,
            "%d righe di testo" % len(self.transcript),
            "%d blocchi al motore" % (snap or {}).get("engine_chunks", 0),
            "%.1f s di audio al segmenter" % ((snap or {}).get("seg_samples", 0) / 16000.0),
            "%.1f s scartati come pre-roll" % ((snap or {}).get("seg_drop_pre", 0) / 16000.0),
            "%.1f s dati al motore" % ((snap or {}).get("engine_in", 0) / 16000.0),
        ]
        if snap and snap.get("seg_idle_flush"):
            counts.append("soglia mai aperta: %.1f s mandati lo stesso"
                          % (snap["seg_idle_flush_samples"] / 16000.0))
        lines.append("conteggi: " + " · ".join(counts))
        perf_line = self._perf_line()
        if perf_line:
            lines.append(perf_line)
        if self._problems:
            lines.append("avvisi aperti alla fine:")
            for key in self._problem_order:
                p = self._problems[key]
                lines.append("  · %s%s" % (p["text"],
                                           " (%d volte)" % p["count"] if p["count"] > 1 else ""))
        else:
            lines.append("avvisi aperti alla fine: nessuno")
        path = session_log_mod.stop(handler, lines)
        if path:
            log.info("registro sessione: %s", os.path.basename(path))
        return path

    def _diag_lost(self):
        return audio_mod.capture_losses() - self._diag_lost0

    def _diag_recorded(self):
        """Durata realmente scritta nel file audio della sessione (0 se spento).

        Non e' il duplicato di "al motore": e' il contatore del registratore,
        quindi resta indietro se la scrittura in OGG si interrompe.
        """
        rec = self.session_recorder
        return rec.duration_s if rec is not None else 0.0

    def _diag_writer(self, diag, path, stop, lost0):
        prev = None
        lost = lambda: audio_mod.capture_losses() - lost0
        recorded = self._diag_recorded
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("noScribe Live — diagnostica audio %s\n"
                         % time.strftime("%Y-%m-%d %H:%M:%S"))
                fh.write("catturati = campioni ricevuti dalla sorgente; buchi = stalli > 0.5 s "
                         "stimati sull'orologio; persi_driver = data discontinuity WASAPI "
                         "o overflow dell'ingresso (non usato da DirectShow); "
                         "ripetuti = blocchi identici consecutivi CON audio, cioe' il "
                         "driver che si inceppa; silenziosi = blocchi identici ma muti, "
                         "cioe' nessun audio in riproduzione (normale); "
                         "pre/coda/corti = campioni scartati dal segmenter; "
                         "audio file = secondi scritti nel .ogg della sessione "
                         "(0 se Salva audio e' spento)\n")
                while not stop.wait(1.0):
                    snap = diag.snapshot()
                    fh.write(audio_diag_mod.AudioDiag.line(
                        snap, prev, lost(), recorded()) + "\n")
                    fh.flush()
                    prev = snap
                fh.write(audio_diag_mod.AudioDiag.line(
                    diag.snapshot(), prev, lost(), recorded()) + "\n")
                fh.write(diag.summary(lost(), recorded()) + "\n")
            log.info("diagnostica audio salvata: %s", path)
        except Exception:
            log.exception("scrittura diagnostica audio fallita")
            self._problem("diag", "Il file di diagnostica audio non si scrive: l'analisi "
                          "dei livelli di questa sessione non sara' disponibile.",
                          "diagnostica spenta", "warn")

    def _worker(self, session_queue, stop_event, eng, translator, recorder=None):
        # il timbro della sessione: le righe che arrivano dopo che n'e' stata
        # avviata un'altra non vanno nel suo testo ne' nel suo file
        stamp = self.session_stamp
        diag = self.audio_diag
        last_diag_log = time.time()
        prev_feed = None
        last_end_ts = None
        sep = None
        if self.cfg.get("voice_isolation"):
            if voice_isolator_mod.model_present():
                try:
                    sep = voice_isolator_mod.VoiceIsolator()
                    self.ui_q.put(("warn", "Isolamento voce attivo (MDX-Net): "
                                   "la musica e i rumori vengono rimossi."))
                except Exception as exc:
                    log.exception("isolamento voce non disponibile")
                    self._problem("isolate", "Isolamento voce non disponibile: %s. "
                                  "Trascrivo l'audio com'e'." % exc,
                                  "isolatore spento", "warn")
            else:
                self.ui_q.put(("warn", "Isolamento voce: modello non scaricato, "
                               "trascrivo l'audio com'è."))
        probe = preanalysis_mod.Probe() if self.cfg.get("auto_profile") else None
        auto_state = 0
        if probe is not None:
            log.info("profilo auto attivo: finestra %.0fs, prova %.0fs",
                     probe.window_s, probe.trial_s)
        lvl = volume_level_mod.VolumeLeveler() if self.cfg.get("auto_level") else None
        if lvl is not None:
            log.info("livello voce attivo: %s", volume_level_mod.describe())
        try:
            while True:
                try:
                    audio, end_ts = session_queue.get(timeout=0.15)
                except queue.Empty:
                    if stop_event.is_set():
                        break
                    continue
                duration = len(audio) / 16000.0
                with self._backlog_lock:
                    self.backlog_s = max(0.0, self.backlog_s - duration)
                diag.add("worker_chunks")
                if probe is not None:
                    # il profilo automatico e' una comodita': se si rompe non deve
                    # portarsi dietro la trascrizione
                    try:
                        probe.push(audio)
                        if not auto_state and probe.done:
                            auto_state = 1
                            self._apply_profile(probe)
                        elif auto_state == 1 and probe.trial_ready:
                            auto_state = 2
                            self._start_trial(probe, eng)
                    except Exception as exc:
                        log.exception("profilo auto fallito")
                        probe = None
                        self._problem("profile", "Il profilo automatico non ha funzionato: "
                                      "%s. Proseguo con blocco e pausa che hai scelto." % exc,
                                      "auto profilo spento", "warn")
                if sep is not None and self.iso_bypass:
                    sep = None
                    log.info("profilo auto: musica, isolatore voce saltato")
                if len(audio) < 4000:
                    diag.add("worker_short", len(audio))
                    continue
                feed = audio
                wave = self.wave
                if sep is not None:
                    with perf_mod.stage(self.perf, "isola", duration):
                        try:
                            out = sep.process(feed)
                        except Exception:
                            log.exception("isolamento voce fallito")
                            self._problem("isolate", "Isolamento voce interrotto: "
                                          "continuo con l'audio originale.",
                                          "isolatore spento", "warn")
                            sep = None
                        else:
                            if not len(out):
                                continue  # la finestra di separazione si sta riempiendo
                            feed = out
                            if wave is not None:
                                wave.add("isola", feed)
                if lvl is not None:
                    with perf_mod.stage(self.perf, "livella", duration):
                        try:
                            feed = lvl.process(feed)
                        except Exception:
                            log.exception("livellamento voce fallito")
                            self._problem("level", "Livella voce interrotto: continuo con "
                                          "il volume originale.", "livello spento", "warn")
                            lvl = None
                if wave is not None:
                    wave.add("motore", feed)
                diag.add("engine_in", len(feed))
                if (
                    prev_feed is not None
                    and len(prev_feed) == len(feed)
                    and np.array_equal(prev_feed, feed)
                ):
                    diag.add("feed_repeats")
                prev_feed = feed
                if recorder is not None:
                    with perf_mod.stage(self.perf, "ogg", duration):
                        try:
                            recorder.write(feed)
                        except Exception as exc:
                            log.warning("scrittura audio sessione fallita: %s", exc)
                            self._problem("ogg",
                                          "Non riesco a salvare l'audio della sessione su "
                                          "file: %s. Il testo continua a scriversi, ma il "
                                          ".ogg si ferma qui." % exc, "audio non salvato", "warn")
                            try:
                                recorder.close()
                            except Exception:
                                log.warning("chiusura audio sessione fallita",
                                            exc_info=True)
                            recorder = None
                last_end_ts = end_ts
                translator = self._transcribe_feed(
                    eng, translator, feed, end_ts, diag, stamp)
                if time.time() - last_diag_log >= 15:
                    last_diag_log = time.time()
                    extra = ""
                    if sep is not None:
                        extra += " | voce %.2fx" % sep.rtf()
                    if lvl is not None:
                        extra += " | livello %.2fx" % lvl.gain
                    log.info(diag.summary(self._diag_lost(),
                                            self._diag_recorded()) + extra)
        except Exception as exc:
            # un'eccezione che esce dal ciclo uccide il filo: senza questa riga la
            # finestra resterebbe "In ascolto" con il testo fermo
            log.exception("filo di lavoro interrotto")
            self._problem("worker_dead",
                          "Il filo di trascrizione si e' bloccato: %s. Ferma la sessione "
                          "e riavvia: il testo gia' scritto resta in finestra e sul file."
                          % exc, "trascrizione ferma", "bad")
        finally:
            if sep is not None:
                try:
                    tail = sep.flush()
                except Exception as exc:
                    log.exception("flush isolamento voce fallito")
                    self._problem("tail", "Gli ultimi istanti audio trattenuti "
                                  "dall'isolamento voce non sono stati lavorati: %s." % exc,
                                  "finale perso", "warn")
                    tail = None
                if tail is not None and len(tail) >= 4000 and last_end_ts is not None:
                    diag.add("engine_in", len(tail))
                    try:
                        if lvl is not None:
                            tail = lvl.process(tail)
                        self._transcribe_feed(eng, translator, tail, last_end_ts, diag, stamp)
                    except Exception as exc:
                        log.exception("trascrizione coda di flush fallita")
                        self._problem("tail", "Le ultime parole in coda non sono state "
                                      "lavorate: %s. Manca all'appello qualche secondo "
                                      "finale." % exc, "finale perso", "warn")
            if lvl is not None and lvl.samples:
                log.info("livello voce: gain medio %.2fx (min %.2f, max %.2f), "
                         "%d frame su limiter", lvl.avg_gain(), lvl.gain_min,
                         lvl.gain_max, lvl.limited_frames)
            if recorder is not None:
                try:
                    recorder.close()
                    log.info("audio sessione salvato: %s (%.1fs)",
                             recorder.path, recorder.duration_s)
                except Exception as exc:
                    log.warning("chiusura audio sessione fallita: %s", exc)
                    self._problem("ogg", "Il file audio della sessione non si e' chiuso "
                                  "bene: %s. Potrebbe risultare incompleto." % exc,
                                  "audio non salvato", "warn")
            log.info(diag.summary(self._diag_lost(), self._diag_recorded()))
            self._end_audio_diag()
            self._end_session_log()

    def _transcribe_feed(self, eng, translator, feed, end_ts, diag, stamp=None):
        """Trascrive un blocco e lo emette; restituisce il traduttore aggiornato."""
        stamp = self.session_stamp if stamp is None else stamp
        duration = len(feed) / 16000.0
        started = time.time()
        diag.add("engine_chunks")
        try:
            self._check_spoken_language(eng, feed)
        except Exception as exc:
            log.exception("controllo della lingua parlata fallito")
            self._problem("lang_check", "Il controllo della lingua parlata non funziona "
                          "(%s): trascrivo comunque con la lingua scelta." % exc,
                          "controllo lingua", "warn")
        try:
            with perf_mod.stage(self.perf, "motore", duration):
                # senza prompt di contenuto: le ultime parole come initial_prompt
                # fanno ripetere la frase dei blocchi successivi (su musica il
                # blocco inventato si trascina per tutta la sessione)
                text, detected = eng.transcribe(
                    feed,
                    language=self._feed_language(),
                )
        except Exception as exc:
            log.exception("errore di trascrizione")
            self._engine_last_t = time.time()
            self._problem("engine", "Un blocco da %.0f s non e' stato lavorato: %s. "
                          "Il testo salta questo pezzo." % (duration, exc),
                          "blocchi persi", "bad")
            return translator
        elapsed = time.time() - started
        self._engine_last_t = time.time()
        text = self._clean_text(text, duration)
        log.info(
            "chunk %.1fs: infer %.2fs (%.2fx) coda %.1fs",
            duration, elapsed, elapsed / duration if duration else 0.0,
            self.backlog_s,
        )
        if not text:
            diag.add("engine_empty")
            self.dropped += 1
            return translator
        translated = None
        if translator is not None:
            try:
                with perf_mod.stage(self.perf, "traduci", duration):
                    translated = translator.translate(text, src_lang=detected)
            except Exception as exc:
                log.warning("traduzione fallita: %s", exc)
                self._problem("translate", "Traduzione non disponibile: %s. Da qui in poi "
                              "tieno il testo originale." % exc, "traduzione ferma", "warn")
                translator = None
        self.ui_q.put(
            ("line", stamp, self._fmt_ts(end_ts), text, elapsed, duration,
             translated, max(0.0, end_ts - duration), float(end_ts))
        )
        return translator

    def _feed_language(self):
        cfg = self.cfg.get("language") or "auto"
        if cfg != "auto" or not self.auto_lang:
            return cfg
        return self.auto_lang

    def _apply_profile(self, probe):
        """Imposta i tagli dedotti dai primi secondi, senza toccare il config."""
        v = probe.verdict()
        log.info("profilo auto: %s (%s)", v["profile"], v["reason"])
        if v["profile"] == "silenzio":
            self.ui_q.put(("audio_warn", "Profilo auto: nessuna voce nei primi %d s, "
                           "uso le tue impostazioni." % int(probe.window_s)))
            return
        if v["music"] and self.cfg.get("voice_isolation"):
            # misurato: sul cantante l'MDX-Net porta via parole vere (e costa),
            # quindi per questa sessione il blocco va al motore com'e'
            self.iso_bypass = True
            self.ui_q.put(("audio_warn", "Profilo auto: sembra musica e non parlato; "
                           "su un brano l'Isolatore voce peggiora la trascrizione, "
                           "lo lascio spento per questa sessione."))
        self.auto_verdict = v
        user = self._segment_seconds()
        if v["segment_seconds"] and user > v["segment_seconds"]:
            # sui brani densi il tetto alto E' la qualita' (20 s = 71,8% contro
            # 54,4% di 12 e 30,6% di 4): chi l'ha scelto non viene riportato giu'
            self.auto_verdict = v = dict(v, segment_seconds=None)
        self._set_cuts(v["segment_seconds"], v["pause_seconds"], v["profile"])

    def _start_trial(self, probe, eng):
        """La prova col motore parte dal buffer del Probe, non blocca il filo."""
        v = self.auto_verdict
        if v is None or v["profile"] == "parlato":
            return  # sul parlato chiude la pausa, il tetto non viene mai usato
        if not v["segment_seconds"]:
            # niente da allargare: il tetto dell'utente e' gia' sopra quelli che
            # la prova sa confrontare (36 s di finestra = 3 blocchi da 12)
            log.info("profilo auto: tetto tuo %gs, prova del motore saltata",
                     self._segment_seconds())
            return
        threading.Thread(target=self._profile_trial, args=(probe, eng, v),
                         daemon=True).start()

    def _set_cuts(self, secs, pause, profile):
        """Applica i tagli al Segmenter della sessione, senza toccare il config."""
        seg = self.segmenter
        if seg is None:
            return
        if not secs:
            # sul parlato il tetto dell'utente chiude gia' sulla pausa: resta lui
            secs = self._segment_seconds()
            profile += ", tetto tuo"
        if self.auto_cuts == (secs, pause):
            return
        self.auto_cuts = (secs, pause)
        seg.max_segment = int(secs * seg.sr)
        seg.pause_limit = int(pause * seg.sr)
        log.info("profilo auto: blocco %gs, pausa %gs", secs, pause)
        self.ui_q.put(("audio_info", "Profilo auto: %s · blocco %gs · pausa %gs"
                       % (profile, secs, pause)))

    def _profile_trial(self, probe, eng, v):
        try:
            best = preanalysis_mod.trial(eng, probe.audio, self._feed_language(),
                                        pause_s=v["pause_seconds"],
                                        prefer=v["segment_seconds"])
        except Exception as exc:
            log.exception("prova del profilo fallita")
            self._problem("trial", "La prova dei tagli sul tuo audio non e' riuscita: %s. "
                          "Tengo il profilo dedotto dai primi %d secondi."
                          % (exc, int(probe.window_s)), "prova saltata", "warn")
            best = None
        if self.state != "running":
            return
        if best is not None and best["changed"]:
            self._set_cuts(best["cap"], v["pause_seconds"], "%s (prova)" % v["profile"])
        if (self.cfg.get("language") or "auto") == "auto":
            try:
                lang, conf = eng.detect_language(probe.audio)
            except Exception as exc:
                log.exception("rilevamento lingua del profilo fallito")
                self._problem("trial_lang", "La lingua non e' stata riconosciuta dal "
                              "profilo automatico: %s. Trascrivo con Lingua = auto." % exc,
                              "lingua non rilevata", "warn")
                return
            if lang and conf >= LANG_CHECK_CONFIDENCE:
                self.auto_lang = lang
                self.ui_q.put(("audio_info", "Profilo auto: lingua %s (%.0f%%)"
                               % (lang_label(lang), conf * 100)))

    def _check_spoken_language(self, eng, feed):
        """Avvisa una volta per sessione se il parlato non e' nella lingua scelta.

        Con Lingua fissata il valore finisce al decodificatore, quindi Whisper
        traduce da solo quando il parlato e' un'altra lingua: per accorgersene
        serve un rilevamento separato su un campione di audio reale.
        """
        cfg_lang = self.cfg.get("language")
        if cfg_lang in (None, "", "auto") or self._lang_checked:
            return
        self._lang_buf.append(np.asarray(feed, dtype=np.float32))
        needed = int(LANG_CHECK_SECONDS * 16000)
        if sum(len(b) for b in self._lang_buf) < needed:
            return
        self._lang_checked = True
        sample = np.concatenate(self._lang_buf)
        self._lang_buf = []
        detected, confidence = eng.detect_language(sample[-needed:])
        log.info("lingua parlata rilevata: %s (conf %.2f), impostata %s",
                 detected or "?", confidence, cfg_lang)
        if not detected or detected == cfg_lang or confidence < LANG_CHECK_CONFIDENCE:
            return
        self.ui_q.put(
            ("warn",
             "Attenzione: hai scelto %s ma il parlato rilevato sembra %s, quindi il "
             "modello sta traducendo. Usa Lingua = Auto per il testo originale."
             % (lang_label(cfg_lang), lang_label(detected)))
        )

    def _stop(self):
        if self.state != "running":
            return
        self.state = "stopping"
        self._capture_tap = False
        if self.active_stop is not None:
            self.active_stop.set()
        self.audio.stop()
        if self.segmenter is not None:
            self.segmenter.flush()
            self.segmenter = None
        self.state = "idle"
        self._set_inputs_enabled(True)
        self.btn_toggle.configure(text="Avvia", state="normal", bg="#1a73e8")
        self.status_lbl.configure(style="Status.TLabel")
        self.status_var.set("Fermato")
        self.session_lbl.set("")
        if self.worker is not None and self.worker.is_alive():
            # il filo sta ancora smaltendo la coda: il resoconto arriva quando ha finito
            self._report_done = False
            self.status_var.set("Fermato · recupero del testo in coda")
        else:
            self._report_done = True
            self._session_problem_summary()
        self._maybe_auto_refine()

    # ---------- guai del programma ----------

    def _save_cfg(self):
        """Impostazioni su disco: se non si salvano va detto, perche' al prossimo
        avvio l'utente ritrovera' i valori precedenti senza capirne il perche'."""
        exc = config.save(self.cfg)
        if exc is not None:
            log.warning("salvataggio impostazioni fallito: %s", exc)
            self._problem("config", "Le impostazioni non si sono salvate perche' %s. "
                          "Valgono adesso, ma al prossimo avvio ritrovi i valori "
                          "precedenti." % _reason(exc), "settaggi non salvati", "warn")

    def _problem(self, key, text, short="", level="warn"):
        """Dice all'utente che qualcosa non sta funzionando, da qualunque filo.

        La riga finisce in finestra, la barra di stato resta colorata finche' il
        guaio non si risolve e il conto si legge a fine sessione: un problema che
        resta solo nel log e' come non averlo.
        """
        self.ui_q.put(("problem", key, text, short, level))

    def _drop_problem(self, key):
        """Toglie un avviso dalla barra di stato quando la condizione e' finita."""
        self.ui_q.put(("problem_clear", key))

    def _on_callback_error(self, exc_type, exc_value, exc_tb):
        """Eccezione dentro un comando dei controlli: la finestra deve dirlo."""
        log.error("comando dell'interfaccia fallito", exc_info=(exc_type, exc_value, exc_tb))
        self._ui_fault("un comando dell'interfaccia", exc_value, key="callback")

    def _ui_fault(self, what, exc, key="ui"):
        """Un errore dell'interfaccia stessa: in finestra, senza fermare il battito."""
        if self._in_fault:
            return
        self._in_fault = True
        try:
            self._show_problem(key, "%s è fallito: %s. L'app continua a girare, ma "
                               "qualche aggiornamento potrebbe non comparire."
                               % (what, exc), "finestra", "warn")
        except Exception:
            log.exception("impossibile mostrare l'avviso in finestra")
        finally:
            self._in_fault = False

    def _show_problem(self, key, text, short, level):
        now = time.time()
        seen = self._problems.get(key)
        if seen is not None:
            seen["count"] += 1
            seen["last"] = now
            if now - seen["shown"] < PROBLEM_REPEAT_S:
                return
            text = "%s (di nuovo: %d volte in tutto)" % (text, seen["count"])
        else:
            seen = {"text": text, "count": 1, "first": now, "last": now, "level": level}
            self._problem_order.append(key)
        seen["shown"] = now
        self._problems[key] = seen
        log.warning("problema [%s]: %s", key, text)
        self._insert(None, ("⚠ " if level == "warn" else "✕ ") + text,
                     "warn" if level == "warn" else "err")
        if short:
            self._bad[key] = short
        if self.state == "running":
            self._bad_line()
        else:
            self.status_var.set(text[:90])

    def _bad_line(self):
        """La riga di stato della sessione, con sopra gli avvisi ancora aperti."""
        pending = self.queue.qsize() if self.queue else 0
        with self._backlog_lock:
            backlog = self.backlog_s
        text = "● In ascolto · coda %d" % pending
        style = "Status.TLabel"
        if backlog >= 10.0:
            # la coda è illimitata: niente viene scartato, il ritardo
            # recupera quando la CPU respira — va solo segnalato bene
            style = "StatusLag.TLabel"
            text = ("● In ascolto · RITARDO ~%d s (coda %d · buffer ~%.0f MB) — "
                    "il PC non tiene il passo, niente audio scartato"
                    % (int(round(backlog)), pending, backlog * 64000.0 / 1e6))
        elif backlog >= 1.0:
            text += " · ritardo ~%d s" % int(round(backlog))
        if self._bad:
            style = "StatusBad.TLabel"
            text += " · ⚠ " + " · ".join(self._bad.values())
        self.status_lbl.configure(style=style)
        self.status_var.set(text)

    def _watch_worker_end(self):
        """A filo chiuso (dopo il fermo) e' il momento del resoconto di sessione."""
        if self.worker is None or self._report_done or self.state == "running":
            return
        if self.worker.is_alive():
            return
        self._session_problem_summary()
        if "recupero" in self.status_var.get():
            self.status_var.set("Fermato")

    def _watch_problem_signals(self):
        """Il silenzio del programma e' un guaio: se il filo di lavoro, la cattura o
        il motore si fermano la finestra deve parlarne mentre succede, non dopo."""
        now = time.time()
        if now - self._watch_last < 1.0:
            return
        self._watch_last = now
        if self.worker is not None and not self.worker.is_alive():
            # la coda non viene piu' letta da nessuno: l'audio arriva, il testo no
            self._problem("worker_dead",
                          "Il filo di trascrizione si e' fermato mentre la sessione era "
                          "attiva: non uscira' piu' nessun testo. Ferma e riavvia.",
                          "trascrizione ferma", "bad")
            self._session_open = False
            return
        if self.worker is None or not self._cap_last_t:
            # nessun filo = nessun silenzio da misurare: senza questa guardia il
            # primo giro con state="running" racconterebbe uno stallo da ore
            return
        cap_s = now - self._cap_last_t
        stalled = cap_s > CAPTURE_STALL_S
        if stalled != self._stall_cap:
            self._stall_cap = stalled
            if stalled:
                self._problem("capture_stall",
                              "Nessun campione dalla sorgente da %s: il dispositivo ha "
                              "smesso di consegnare audio. Controlla che la riproduzione "
                              "cada e che la sorgente scelta sia ancora collegata."
                              % _dur_text(cap_s), "sorgente muta", "bad")
            else:
                self._drop_problem("capture_stall")
        if stalled:
            return
        with self._backlog_lock:
            backlog = self.backlog_s
        # con la coda piena il motore sta solo recuperando: lo dice gia' il ritardo
        quiet = backlog < 1.0 and now - self._engine_last_t > TEXT_STALL_S
        if quiet != self._stall_engine:
            self._stall_engine = quiet
            if quiet:
                self._problem("engine_stall",
                              "L'audio arriva e la coda e' vuota, ma da %s il motore non "
                              "porta a termine un blocco: la trascrizione e' ferma."
                              % _dur_text(now - self._engine_last_t), "motore fermo", "bad")
            else:
                self._drop_problem("engine_stall")
        lost = self._diag_lost()
        if lost - self._lost_reported >= LOST_NOTE_MIN:
            self._lost_reported = lost
            self._problem("lost_audio",
                          "Il driver ha scartato %d blocchi dall'inizio della sessione: "
                          "sono pezzi di audio che non arriveranno al testo." % lost,
                          "audio perso", "warn")

    def _session_problem_summary(self):
        """Quello che e' andato storto, elencato alla fine della sessione."""
        self._report_done = True
        self._bad = {}
        problems = [self._problems[k] for k in self._problem_order]
        ran = time.time() - self.session_start if self.session_start else 0.0
        no_lines = self._session_open and not self.transcript and ran > 30.0
        self._session_open = False
        if not problems and not no_lines:
            return
        self._insert(None, "Resoconto di questa sessione:", "meta")
        if no_lines:
            self._insert(
                None, "· da %s di audio non e' uscita nessuna riga: il motore ha lavorato "
                      "senza scrivere testo (brano strumentale, voce coperta dalla musica "
                      "o lingua sbagliata?)" % self._fmt_ts(ran), "warn")
        for p in problems:
            extra = " (%d volte)" % p["count"] if p["count"] > 1 else ""
            self._insert(None, "· %s%s" % (p["text"], extra),
                         "warn" if p["level"] == "warn" else "err")
        count = len(problems) + (1 if no_lines else 0)
        if self.session_stamp:
            self._insert(None, "· registro completo: logs\\%s%s%s (serve a me per capire "
                               "il perche')" % (session_log_mod.PREFIX, self.session_stamp,
                                                session_log_mod.SUFFIX), "meta")
        self.status_lbl.configure(style="StatusBad.TLabel")
        self.status_var.set("Sessione conclusa · %d avvis%s in finestra"
                            % (count, "o" if count == 1 else "i"))

    def _tap_audio(self, block):
        """Copia int16 dell'audio continuo: alla rifinitura serve il tempo reale,
        non la somma dei blocchi che il Segmenter ha deciso di taglio."""
        if len(block) <= 0:
            return
        part = (np.clip(np.asarray(block, dtype=np.float32), -1.0, 1.0) * 32767.0).astype(np.int16)
        self._raw_parts.append(part)
        self._raw_end_s += len(part) / 16000.0
        while self._raw_end_s - self._raw_start_s > REFINE_KEEP_S and len(self._raw_parts) > 1:
            self._raw_start_s += len(self._raw_parts.popleft()) / 16000.0

    def _refine_ready(self):
        if self.engine is None or self._raw_end_s - self._raw_start_s < REFINE_MIN_S:
            return None
        return (self._raw_start_s, self._raw_end_s)

    def _maybe_auto_refine(self):
        if not self.cfg.get("refine_final", True):
            return
        verdict = (self.auto_verdict or {}).get("profile")
        if verdict not in REFINE_PROFILES:
            # sul parlato il filo coincide gia' col file (misurato), non ha senso
            # rifarlo pagare due volte
            return
        if self._refine_ready() is None:
            return
        self._refine(auto=True, verdict=verdict)

    def _on_refine_click(self):
        if self.refine_stop is not None:
            self.refine_stop.set()
            self.status_var.set("Rifinitura in annullamento…")
            return
        self._refine(auto=False, verdict=None)

    def _refine(self, auto, verdict):
        if self.state != "idle" or self.refine_thread is not None:
            return
        ready = self._refine_ready()
        if ready is None:
            self.status_var.set("Niente da rifinire: serve una sessione registrata")
            return
        if self.file_stop is not None:
            return
        start_s, end_s = ready
        audio = np.concatenate(list(self._raw_parts)).astype(np.float32) / 32768.0
        stop_event = threading.Event()
        self.refine_stop = stop_event
        self.refine_info = {"start": start_s, "end": end_s, "auto": auto, "verdict": verdict}
        self.btn_refine.configure(text="Annulla")
        self.btn_file.configure(state="disabled")
        # il motore e' uno solo: durante la rifinitura non si parte con una nuova
        # sessione, altrimenti le due trascrizioni si pestano i campioni
        self.btn_toggle.configure(state="disabled")
        self.status_var.set("Rifinisco %s di audio…" % self._fmt_ts(end_s - start_s))
        # l'avviso arriva prima di spendere CPU: di nascosto dal testo non ci
        # si passa, e alla fine si chiede il permesso di sostituirlo
        self._insert(
            None,
            "Rifinisco il testo dall'audio di %s di questa sessione (il lavoro che "
            "fai col pulsante File…, ma a sessione fermata). Alla fine ti chiedo se "
            "sostituirlo: il testo dal vivo non viene buttato via."
            % self._fmt_ts(end_s - start_s), "meta")
        self.refine_thread = threading.Thread(
            target=self._refine_job,
            args=(self.engine, self.cfg.get("language"), audio, end_s - start_s, stop_event),
            daemon=True,
        )
        self.refine_thread.start()

    def _refine_job(self, eng, language, audio, total_s, stop_event):
        tr_cfg = self._translate_config(None)
        translator = self._build_translator(tr_cfg)
        last = {"t": 0.0, "pct": -1}

        def progress(fraction):
            pct = int(max(0.0, min(1.0, fraction)) * 100)
            now = time.time()
            if pct >= 100 or (pct != last["pct"] and now - last["t"] >= 0.3):
                last["pct"] = pct
                last["t"] = now
                self.ui_q.put(("refine_progress", pct, total_s))

        try:
            segments, detected = eng.transcribe_file(
                audio, language=language, total_duration=total_s,
                progress=progress, stop=stop_event,
            )
        except Exception as exc:
            log.exception("rifinitura fallita")
            self.ui_q.put(("refine_failed", "Rifinitura non riuscita: %s" % exc))
            return
        out = []
        for start, end, text in segments:
            text = self._clean_text(text, end - start)
            if not text:
                continue
            translated = None
            if translator is not None:
                try:
                    translated = translator.translate(text, src_lang=detected)
                except Exception as exc:
                    log.warning("traduzione in rifinitura fallita: %s", exc)
                    translator = None
            out.append((start, end, text, translated))
        self.ui_q.put(("refine_done", out, total_s, stop_event.is_set()))

    def _apply_refine(self, lines, total_s, cancelled):
        info = self.refine_info or {}
        self.refine_info = None
        self.refine_stop = None
        self.refine_thread = None
        self.btn_refine.configure(text="Rifinisci")
        self.btn_file.configure(state="normal")
        self.btn_toggle.configure(state="normal")
        if cancelled:
            self.status_var.set("Rifinitura annullata")
            self._insert(None, "Rifinitura annullata: il testo resta quello dal vivo.", "meta")
            return
        if not lines:
            self.status_var.set("Rifinitura: nessun testo")
            self._insert(None, "Rifinitura: il testo non e' cambiato, la rifinitura non ha "
                       "riconosciuto parole.", "meta")
            return
        live_copy = self._live_copy_path()
        answer = messagebox.askyesno(
            "Rifinitura",
            "Ho riascoltato %s di audio della sessione come farebbe il pulsante File…\n\n"
            "Testo dal vivo: %d righe · rifinito: %d righe.\n\n"
            "SÌ = sostituisco il testo in finestra (prima di sostituirlo salvo il testo dal "
            "vivo in «%s»).    NO = tieni il testo dal vivo."
            % (self._fmt_ts(total_s), len(self.transcript), len(lines),
               os.path.basename(live_copy)),
            parent=self,
        )
        if not answer:
            self.status_var.set("Tengo il testo dal vivo")
            self._insert(None, "Rifinitura scartata: il testo resta quello scritto dal vivo.",
                         "meta")
            return
        saved = self._save_live_copy(live_copy)
        if saved is None:
            # senza copia il testo dal vivo andrebbe perso: meglio non toccare niente
            self.status_var.set("Rifinitura non applicata: testo dal vivo non copiato")
            self._insert(None, "Rifinitura non applicata: non ho potuto salvare il testo "
                         "dal vivo, quindi in finestra resta quello.", "err")
            return
        offset = float(info.get("start") or 0.0)
        # il testo gia' scritto prima della finestra rifinita viene mantenuto
        keep = [c for c in self.cues if float(c["start"]) < offset - 0.05]
        self._reset_content()
        for cue in keep:
            ts = self._fmt_ts(cue["start"])
            self._insert(ts, cue["text"])
            self.transcript.append((ts, cue["text"], cue.get("translation") or ""))
            self.cues.append(dict(cue))
            self._append_session("%s  %s" % (ts, cue["text"]))
            if cue.get("translation"):
                self._insert(None, "    → " + cue["translation"], "tr")
                self._append_session("      → " + cue["translation"])
        for start, end, text, translated in lines:
            ts = self._fmt_ts(start + offset)
            self._insert(ts, text)
            self.transcript.append((ts, text, translated or ""))
            self.cues.append({"start": start + offset, "end": end + offset,
                              "text": text, "translation": translated or ""})
            self._append_session("%s  %s" % (ts, text))
            if translated:
                self._insert(None, "    → " + translated, "tr")
                self._append_session("      → " + translated)
            self._overlay_add(text, translated)
        note = "Testo rifinito dall'audio della sessione (%s, %d righe)." % (
            self._fmt_ts(total_s), len(lines))
        if offset > 0:
            note += " Ho rifatto solo gli ultimi %s: prima tiene il testo dal vivo." % self._fmt_ts(total_s)
        if info.get("auto"):
            note += " (profilo: %s)" % info.get("verdict")
        if saved:
            note += " Testo dal vivo salvato in «%s»." % os.path.basename(saved)
        self._insert(None, note, "meta")
        self._rewrite_session()
        self.status_var.set("Rifinitura finita: %d righe" % len(lines))
        log.info("rifinitura: %d righe su %.1fs di audio (da %.1fs)", len(lines), total_s, offset)

    def _live_copy_path(self):
        stamp = self.session_stamp or time.strftime("%Y%m%d-%H%M%S")
        return os.path.join(config.TRANSCRIPTS_DIR, "sessione-%s-dal-vivo.txt" % stamp)

    def _save_live_copy(self, path):
        """Copia del testo scritto dal vivo, prima che la rifinitura lo sostituisca."""
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("noScribe Live — testo dal vivo, prima della rifinitura "
                         "del %s\n\n" % time.strftime("%Y-%m-%d %H:%M"))
                for ts, text, translated in self.transcript:
                    fh.write("%s  %s\n" % (ts, text))
                    if translated:
                        fh.write("      → %s\n" % translated)
            return path
        except OSError as exc:
            log.exception("copia del testo dal vivo non salvata")
            self._problem("live_copy", "Il testo dal vivo non si puo' copiare in «%s» "
                          "perche' %s." % (os.path.basename(path), _reason(exc)),
                          "copia non riuscita", "bad")
            return None

    def _rewrite_session(self):
        if not self.session_path or self.engine is None:
            return
        labels = self.session_labels or {}
        self._write_session_header(
            self.engine, labels.get("provider"), labels.get("target"),
            audio_name=labels.get("audio_name"), refined=True,
        )
        for ts, text, translated in self.transcript:
            self._append_session("%s  %s" % (ts, text))
            if translated:
                self._append_session("      → " + translated)

    def _enqueue(self, session_queue, audio, end_ts):
        session_queue.put_nowait((audio, end_ts))
        if self.audio_diag is not None:
            self.audio_diag.add("queue_chunks")
            self.audio_diag.add("queue_samples", len(audio))
        with self._backlog_lock:
            self.backlog_s += len(audio) / 16000.0
            backlog = self.backlog_s
        if backlog > 15 and not self._lag_warned:
            self._lag_warned = True
            self.ui_q.put(
                ("warn",
                 "Trascrizione in ritardo di ~%d s: il PC non tiene il passo. "
                 "Scegli un modello più piccolo o la GPU." % int(round(backlog)))
            )

    def _on_audio_error(self, message, fatal=False):
        self.ui_q.put(("audio_error" if fatal else "audio_warn", message))

    def _on_audio(self, block):
        perf = self.perf
        wave = self.wave
        t_perf = time.perf_counter()
        self._cap_last_t = time.time()
        self.level = float(np.sqrt(np.mean(np.square(block, dtype=np.float64)))) if len(block) else 0.0
        if self._capture_tap:
            self._tap_audio(block)
        if wave is not None:
            wave.add("cattura", block)
        diag = self.audio_diag
        if diag is not None:
            n = len(block)
            diag.add("capture_blocks")
            diag.add("capture_samples", n)
            prev = self._prev_capture
            if prev is not None and len(prev) == n and np.array_equal(prev, block):
                # un buffer che si ripete puo' essere il driver inceppato oppure il
                # silenzio di quando non c'e' nulla in play: li distingue il livello,
                # non l'uguaglianza dei campioni
                silent = self.level < SILENT_RMS
                if silent:
                    diag.add("capture_silent_repeats")
                    diag.add("capture_silent_repeat_samples", n)
                else:
                    diag.add("capture_repeats")
                    diag.add("capture_repeat_samples", n)
                self._repeat_run += 1
                if self._repeat_run >= 5 and silent and not self._silent_noted:
                    self._silent_noted = True
                    log.info("cattura: %d blocchi identici da %d campioni ma a %.1f dBFS: "
                             "nessun audio in riproduzione, non e' un inceppamento",
                             self._repeat_run, n,
                             20.0 * math.log10(max(self.level, 1e-6)))   # -120 dBFS = muto
                    self.ui_q.put(
                        ("audio_info",
                         "Nessun audio in riproduzione: l'ingresso arriva silenzioso. "
                         "Non e' un blocco del dispositivo, appena parte il suono "
                         "riprende da solo.")
                    )
                elif self._repeat_run >= 5 and not silent and not self._repeat_warned:
                    # il driver consegna lo stesso blocco con audio dentro: il testo
                    # si ripete a loop
                    self._repeat_warned = True
                    log.warning(
                        "cattura: lo stesso blocco da %d campioni è ripetuto da %d volte",
                        n, self._repeat_run,
                    )
                    self.ui_q.put(
                        ("warn",
                         "L'ingresso audio sta ripetendo lo stesso buffer con audio: "
                         "controlla il dispositivo selezionato (o riavvia la sessione).")
                    )
            else:
                self._repeat_run = 0
            self._prev_capture = block
            self._cap_n += n
            now = time.time()
            lag = (now - self._cap_mark_t) * 16000.0 - (self._cap_n - self._cap_mark_n)
            if lag > 0.5 * 16000:
                # stallo della cattura: il driver ha smesso di consegnare per >0.5 s
                diag.add("capture_gaps")
                diag.add("capture_gap_samples", int(lag))
                self._cap_mark_t = now
                self._cap_mark_n = self._cap_n
            elif lag < -0.5 * 16000:
                self._cap_mark_t = now
                self._cap_mark_n = self._cap_n
        seg = self.segmenter
        audio_s = len(block) / 16000.0
        if perf is not None:
            perf.add("cattura", time.perf_counter() - t_perf, audio_s)
        if seg is not None:
            t_perf = time.perf_counter()
            seg.push(block, time.time() - self.session_start)
            if perf is not None:
                perf.add("segmenter", time.perf_counter() - t_perf, audio_s)

    def _clean_text(self, text, duration):
        text = collapse_repeats(re.sub(r"\s+", " ", text or "").strip())
        if len(text) < 2 or not re.search(r"\w", text):
            return ""
        if duration < 30 and any(marker in text.lower() for marker in JUNK_MARKERS):
            return ""
        return text

    def _fmt_ts(self, seconds):
        seconds = max(0, int(seconds))
        if seconds >= 3600:
            return time.strftime("%H:%M:%S", time.gmtime(seconds))
        return "%02d:%02d" % (seconds // 60, seconds % 60)

    @staticmethod
    def _dir_size(path):
        total = 0
        for root, _dirs, files in os.walk(path or ""):
            for name in files:
                try:
                    total += os.path.getsize(os.path.join(root, name))
                except OSError:
                    pass
        return total

    # ---------- transcript ----------

    def _insert(self, ts, text, tag="body"):
        self.text.configure(state="normal")
        if ts is not None:
            self.text.insert("end", "%s  " % ts, ("ts",))
        self.text.insert("end", text + "\n", (tag,))
        self.text.see("end")
        self.text.configure(state="disabled")

    # ---------- overlay ----------

    OVERLAY_DEFAULT_GEOMETRY = "720x230+120+520"
    OVERLAY_MIN_W = 320
    OVERLAY_MIN_H = 90

    def _toggle_overlay(self):
        if self.overlay_var.get():
            self.cfg["overlay_enabled"] = True
            self._save_cfg()
            self._open_overlay()
        else:
            self._close_overlay()

    def _overlay_alpha_value(self):
        try:
            return min(1.0, max(0.3, float(self.cfg.get("overlay_alpha") or 0.9)))
        except (TypeError, ValueError):
            return 0.9

    def _on_overlay_alpha(self, value=None):
        if self._overlay_alpha_syncing:
            return
        try:
            alpha = float(value if value is not None else self.overlay_alpha_var.get())
        except (TypeError, ValueError):
            return
        self._overlay_set_alpha(alpha, save=False)
        if self._overlay_alpha_save_after is not None:
            self.after_cancel(self._overlay_alpha_save_after)
        self._overlay_alpha_save_after = self.after(300, self._save_overlay_alpha)

    def _save_overlay_alpha(self):
        self._overlay_alpha_save_after = None
        self._save_cfg()

    def _on_session_save_changed(self):
        self.cfg["save_session_text"] = bool(self.save_text_var.get())
        self.cfg["save_session_audio"] = bool(self.save_audio_var.get())
        self.cfg["save_audio_diag"] = bool(self.save_diag_var.get())
        self._save_cfg()

    def _on_auto_profile_changed(self):
        on = bool(self.auto_profile_var.get())
        self.cfg["auto_profile"] = on
        self._save_cfg()
        if on:
            self._insert(None, "Profilo auto: nei primi %d secondi capisce se arriva "
                         "parlato o un flusso continuo e sistema Blocchi e Pausa di "
                         "conseguenza. Le tue scelte restano salvate."
                         % int(preanalysis_mod.WINDOW_S), "meta")

    def _on_refine_changed(self):
        on = bool(self.refine_var.get())
        self.cfg["refine_final"] = on
        self._save_cfg()
        if on:
            self._insert(None, "Rifinisci alla fine: quando fermi una sessione che "
                         "sembra musica, l'audio registrato viene riascoltato tutto "
                         "insieme come farebbe il pulsante File. Prima di sostituire "
                         "il testo te lo chiedo, e il testo dal vivo resta salvato in "
                         "una copia. Costa un po' di CPU dopo, a lavoro finito.", "meta")

    def _on_auto_level_changed(self):
        on = bool(self.auto_level_var.get())
        self.cfg["auto_level"] = on
        self._save_cfg()
        if on:
            self._insert(None, "Livella voce attivo (%s): il volume del parlato viene "
                         "corretto al volo, senza ritardi ne' audio scartato."
                         % volume_level_mod.describe(), "meta")

    def _on_voice_isolation_changed(self):
        on = bool(self.voice_iso_var.get())
        self.cfg["voice_isolation"] = on
        self._save_cfg()
        if not on:
            return
        if voice_isolator_mod.model_present():
            self._insert(None, "Isolamento voce attivo: al prossimo avvio la "
                         "trascrizione riceve solo la voce (la musica viene rimossa).",
                         "meta")
            return
        if self._voice_dl_running:
            return
        if not messagebox.askyesno(
            "Isola voce",
            "Per isolare la voce serve il modello di separazione MDX-Net "
            "(%.0f MB, una volta sola).\nScaricare adesso?" % (
                voice_isolator_mod.MODEL_BYTES / 1024.0 ** 2),
            parent=self,
        ):
            self.voice_iso_var.set(False)
            self.cfg["voice_isolation"] = False
            self._save_cfg()
            return
        self._voice_dl_running = True
        self.status_var.set("Scarico modello voce…")
        self._insert(None, "Scarico il modello di isolamento voce (MDX-Net)…", "meta")
        threading.Thread(
            target=self._download_voice_model_worker, daemon=True
        ).start()

    def _download_voice_model_worker(self):
        last = 0.0
        try:
            def progress(done, total):
                nonlocal last
                if total and time.time() - last >= 0.3:
                    last = time.time()
                    self.ui_q.put(("voice_model_progress", done, total))
            voice_isolator_mod.ensure_model(progress=progress)
            self.ui_q.put(("voice_model_done", None))
        except Exception as exc:
            log.exception("download modello voce fallito")
            self.ui_q.put(("voice_model_done", str(exc)))

    def _open_overlay(self):
        if self.overlay is not None and self.overlay.winfo_exists():
            self.overlay.lift()
            return
        alpha = self._overlay_alpha_value()
        top = tk.Toplevel(self)
        top.title("noScribe Live — testo")
        top.overrideredirect(True)
        top.configure(bg="#101215")
        top.attributes("-topmost", True)
        top.geometry(self.cfg.get("overlay_geometry") or self.OVERLAY_DEFAULT_GEOMETRY)
        top.minsize(self.OVERLAY_MIN_W, self.OVERLAY_MIN_H)
        self.overlay_text = tk.Text(
            top, wrap="word", state="disabled", bg="#101215", fg="#f3f4f6",
            font=("Segoe UI", 15), relief="flat", bd=0, padx=14, pady=10,
            insertwidth=0, selectbackground="#33415c",
        )
        self.overlay_text.pack(fill="both", expand=True)
        self.overlay_text.tag_configure("tr", foreground="#8ab4f8",
                                        font=("Segoe UI", 15, "italic"))
        for widget in (top, self.overlay_text):
            widget.bind("<Motion>", self._overlay_hover)
            widget.bind("<ButtonPress-1>", self._overlay_press)
            widget.bind("<B1-Motion>", self._overlay_drag_move)
            widget.bind("<ButtonRelease-1>", self._overlay_release)
            widget.bind("<Button-3>", self._overlay_menu)
            widget.bind("<Control-MouseWheel>", self._overlay_alpha_wheel)
        top.bind("<Configure>", self._overlay_on_configure)
        self.overlay = top
        self._overlay_set_alpha(alpha, save=False)
        self._overlay_populate()
        log.info("finestra sovrapposta aperta")

    def _overlay_hit(self, event):
        w = max(1, self.overlay_text.winfo_width())
        h = max(1, self.overlay_text.winfo_height())
        e = self._overlay_edge
        left, right = event.x < e, event.x > w - e
        up, down = event.y < e, event.y > h - e
        if up and left:
            return "nw"
        if up and right:
            return "ne"
        if down and left:
            return "sw"
        if down and right:
            return "se"
        if up:
            return "n"
        if down:
            return "s"
        if left:
            return "w"
        if right:
            return "e"
        return ""

    def _overlay_hover(self, event):
        if self.overlay is None:
            return
        cursors = {
            "nw": "size_nw_se", "se": "size_nw_se",
            "ne": "size_ne_sw", "sw": "size_ne_sw",
            "n": "size_ns", "s": "size_ns",
            "e": "size_we", "w": "size_we",
        }
        cursor = cursors.get(self._overlay_hit(event), "")
        try:
            self.overlay_text.configure(cursor=cursor)
            self.overlay.configure(cursor=cursor)
        except tk.TclError:
            pass

    def _overlay_press(self, event):
        if self.overlay is None:
            return "break"
        edge = self._overlay_hit(event)
        self._overlay_drag = {
            "mode": "resize" if edge else "move",
            "edge": edge,
            "x": event.x_root, "y": event.y_root,
            "wx": self.overlay.winfo_rootx(), "wy": self.overlay.winfo_rooty(),
            "ww": self.overlay.winfo_width(), "wh": self.overlay.winfo_height(),
        }
        return "break"

    def _overlay_drag_move(self, event):
        drag = self._overlay_drag
        if drag is None or self.overlay is None:
            return "break"
        dx = event.x_root - drag["x"]
        dy = event.y_root - drag["y"]
        if drag["mode"] == "move":
            self.overlay.geometry("+%d+%d" % (drag["wx"] + dx, drag["wy"] + dy))
            return "break"
        x, y = drag["wx"], drag["wy"]
        w, h = drag["ww"], drag["wh"]
        edge = drag["edge"]
        if "e" in edge:
            w = max(self.OVERLAY_MIN_W, w + dx)
        if "s" in edge:
            h = max(self.OVERLAY_MIN_H, h + dy)
        if "w" in edge:
            w = max(self.OVERLAY_MIN_W, w - dx)
            x = drag["wx"] + drag["ww"] - w
        if "n" in edge:
            h = max(self.OVERLAY_MIN_H, h - dy)
            y = drag["wy"] + drag["wh"] - h
        self.overlay.geometry("%dx%d+%d+%d" % (w, h, x, y))
        return "break"

    def _overlay_release(self, event):
        self._overlay_drag = None
        self._overlay_hover(event)
        return "break"

    def _close_overlay(self):
        if self._overlay_geo_after is not None:
            try:
                self.after_cancel(self._overlay_geo_after)
            except tk.TclError:
                pass
            self._overlay_geo_after = None
        if self.overlay is not None and self.overlay.winfo_exists():
            self.overlay.destroy()
        self.overlay = None
        self.overlay_text = None
        self._overlay_drag = None
        self.overlay_var.set(False)
        self.cfg["overlay_enabled"] = False
        self._save_cfg()

    def _overlay_set_alpha(self, alpha, save=True):
        alpha = min(1.0, max(0.3, float(alpha)))
        if self.overlay is not None and self.overlay.winfo_exists():
            try:
                self.overlay.attributes("-alpha", alpha)
            except tk.TclError:
                pass
        self.cfg["overlay_alpha"] = round(alpha, 2)
        var = getattr(self, "overlay_alpha_var", None)
        if var is not None:
            self._overlay_alpha_syncing = True
            try:
                var.set(round(alpha, 2))
            finally:
                self._overlay_alpha_syncing = False
        label = getattr(self, "overlay_alpha_lbl", None)
        if label is not None:
            label.configure(text="%d%%" % round(alpha * 100))
        if save:
            self._save_cfg()

    def _overlay_alpha_wheel(self, event):
        delta = 0.05 if event.delta > 0 else -0.05
        self._overlay_set_alpha(self._overlay_alpha_value() + delta)
        return "break"

    def _overlay_menu(self, event):
        alpha = round(self._overlay_alpha_value(), 2)
        var = tk.DoubleVar(value=alpha)
        menu = tk.Menu(self, tearoff=0)
        for pct in (100, 90, 80, 70, 60, 50, 40, 30):
            menu.add_radiobutton(
                label="Opacità %d%%" % pct, variable=var, value=pct / 100.0,
                command=lambda a=pct / 100.0: self._overlay_set_alpha(a),
            )
        menu.add_separator()
        menu.add_command(label="Ripristina posizione/dimensione",
                         command=self._overlay_reset_geometry)
        menu.add_command(label="Chiudi finestra", command=self._close_overlay)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _overlay_on_configure(self, event):
        if self.overlay is None or event.widget is not self.overlay:
            return
        if self._overlay_geo_after is not None:
            try:
                self.after_cancel(self._overlay_geo_after)
            except tk.TclError:
                pass
        self._overlay_geo_after = self.after(600, self._overlay_save_geometry)

    def _overlay_save_geometry(self):
        self._overlay_geo_after = None
        if self.overlay is not None and self.overlay.winfo_exists():
            self.cfg["overlay_geometry"] = self.overlay.geometry()
            self._save_cfg()

    def _overlay_reset_geometry(self):
        if self.overlay is not None and self.overlay.winfo_exists():
            self.overlay.geometry(self.OVERLAY_DEFAULT_GEOMETRY)

    def _overlay_populate(self):
        for _ts, text, translated in self.transcript[-60:]:
            self._overlay_add(text, translated)

    def _overlay_add(self, text, translation=None):
        if self.overlay is None or not self.overlay.winfo_exists():
            return
        self._overlay_write(text, "body")
        if translation:
            self._overlay_write("→ " + translation, "tr")

    def _overlay_write(self, text, tag):
        widget = self.overlay_text
        widget.configure(state="normal")
        widget.insert("end", text + "\n", (tag,))
        lines = int(widget.index("end-1c").split(".")[0])
        if lines > 300:
            widget.delete("1.0", "%d.0" % (lines - 300))
        widget.see("end")
        widget.configure(state="disabled")

    # ---------- pannello prestazioni ----------

    PERF_INTERVAL_MS = 1000
    # peso della media mobile dei singoli moduli: ~4 s per stabilizzarsi, ~10 s a svanire
    PERF_EMA_ALPHA = 0.25

    def _toggle_perf(self):
        if self.perf_var.get():
            self.cfg["perf_panel"] = True
            self._save_cfg()
            self._open_perf()
        else:
            self._close_perf()

    def _perf_row(self, parent, row, label, segments=20):
        tk.Label(parent, text=label, anchor="w", fg="#6b7280", bg="#f7f8fa",
                 font=("Segoe UI", 9)).grid(row=row, column=0, sticky="w",
                                            padx=(14, 8), pady=2)
        meter = meters_mod.SegmentMeter(parent, segments=segments, width=196, height=15)
        meter.grid(row=row, column=1, sticky="w", pady=2)
        var = tk.StringVar(value="—")
        tk.Label(parent, textvariable=var, anchor="w", fg="#111827", bg="#f7f8fa",
                 font=("Consolas", 9)).grid(row=row, column=2, sticky="w",
                                            padx=(10, 14), pady=2)
        return meter, var

    def _perf_text_row(self, parent, row, label):
        """Riga sola di testo: i numeri della sessione non hanno una barra."""
        tk.Label(parent, text=label, anchor="w", fg="#6b7280", bg="#f7f8fa",
                 font=("Segoe UI", 9)).grid(row=row, column=0, sticky="w",
                                            padx=(14, 8), pady=2)
        var = tk.StringVar(value="—")
        tk.Label(parent, textvariable=var, anchor="w", fg="#111827", bg="#f7f8fa",
                 font=("Consolas", 9)).grid(row=row, column=2, sticky="w",
                                            padx=(10, 14), pady=2)
        return var

    def _open_perf(self):
        if self.perf_win is not None and self.perf_win.winfo_exists():
            self.perf_win.lift()
            return
        # i contatori della sessione in corso restano: aprire il pannello a meta'
        # sessione non deve cancellare quello che ha gia' misurato
        self.perf = self.perf or perf_mod.Perf()
        self._perf_prev = self.perf.snapshot()
        self._perf_ema = {}
        win = tk.Toplevel(self)
        win.title("noScribe Live — prestazioni")
        win.configure(bg="#f7f8fa")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", self._close_perf)
        tk.Label(win, text="Sistema", anchor="w", fg="#111827", bg="#f7f8fa",
                 font=("Segoe UI", 10, "bold")).grid(row=0, column=0, columnspan=3,
                                                     sticky="w", padx=14, pady=(10, 0))
        rows = {}
        r = 1
        for key, label in (("cpu_sys", "CPU"), ("cpu_app", "CPU app"),
                           ("ram_app", "RAM app"), ("ram_sys", "RAM"),
                           ("gpu", "GPU"), ("vram", "VRAM")):
            rows[key] = self._perf_row(win, r, label)
            r += 1
        tk.Label(win, text="Moduli (secondi occupati per secondo reale)", anchor="w",
                 fg="#111827", bg="#f7f8fa",
                 font=("Segoe UI", 10, "bold")).grid(row=r, column=0, columnspan=3,
                                                     sticky="w", padx=14, pady=(12, 0))
        r += 1
        for stage in perf_mod.STAGES:
            rows["stage_" + stage] = self._perf_row(win, r, perf_mod.LABELS[stage])
            r += 1
        tk.Label(win, text="Sessione", anchor="w", fg="#111827", bg="#f7f8fa",
                 font=("Segoe UI", 10, "bold")).grid(row=r, column=0, columnspan=3,
                                                     sticky="w", padx=14, pady=(12, 0))
        r += 1
        # contatori di sessione senza barra: il raggruppamento per fase e' gia' grafico
        session = {}
        for key, label in (("state", "Sessione"), ("last", "Ultima frase"),
                           ("avg", "Media latenza"), ("lines", "Frasi · scartati")):
            session[key] = self._perf_text_row(win, r, label)
            r += 1
        self.perf_session = session
        self.perf_models = tk.StringVar(value=self._model_sizes_text())
        tk.Label(win, textvariable=self.perf_models, anchor="w", fg="#6b7280",
                 bg="#f7f8fa", font=("Consolas", 8)).grid(row=r, column=0,
                                                           columnspan=3, sticky="w",
                                                           padx=14, pady=(8, 4))
        r += 1
        lanes = {}
        tk.Label(win, text="Forma d'onda · ultimi %d secondi (a destra = adesso)"
                 % int(wave_mod.WINDOW_S), anchor="w", fg="#111827",
                 bg="#f7f8fa",
                 font=("Segoe UI", 10, "bold")).grid(row=r, column=0,
                                                     columnspan=3, sticky="w",
                                                     padx=14, pady=(12, 2))
        r += 1
        self.wave = wave_mod.WaveTap()
        for lane in wave_mod.LANES:
            cv = wave_mod.WaveLane(win, lane=lane, width=460, height=44)
            cv.grid(row=r, column=0, columnspan=3, sticky="w", padx=14, pady=2)
            lanes[lane] = cv
            r += 1
        self.wave_lanes = lanes
        self.perf_note = tk.StringVar(value="")
        tk.Label(win, textvariable=self.perf_note, anchor="w", fg="#6b7280",
                 bg="#f7f8fa", font=("Consolas", 8)).grid(row=r, column=0,
                                                           columnspan=3, sticky="w",
                                                           padx=14, pady=(0, 10))
        win.geometry("+%d+%d" % (self.winfo_rootx() + 40, self.winfo_rooty() + 80))
        self.perf_win = win
        self.perf_vars = rows
        self._perf_sys = None
        self._perf_stop = threading.Event()
        self._perf_thread = threading.Thread(target=self._perf_sampler, daemon=True,
                                             args=(self._perf_stop,))
        self._perf_thread.start()
        log.info("pannello prestazioni aperto")
        self._update_perf()

    def _close_perf(self):
        if self._perf_stop is not None:
            self._perf_stop.set()
            self._perf_stop = None
        if self._perf_after is not None:
            try:
                self.after_cancel(self._perf_after)
            except tk.TclError:
                pass
            self._perf_after = None
        if self.perf_win is not None and self.perf_win.winfo_exists():
            self.perf_win.destroy()
        self.perf_win = None
        self.perf_vars = {}
        if self.state not in ("running", "stopping"):
            self.perf = None     # a sessione ferma gli stage tornano a costo zero
        self.wave = None          # e la forma d'onda smette di essere calcolata
        self.wave_lanes = {}
        self.perf_session = {}
        self.perf_var.set(False)
        self.cfg["perf_panel"] = False
        self._save_cfg()

    def _model_sizes_text(self):
        """Quanto occupano i modelli caricati (RAM; su GPU anche la VRAM)."""
        parts = []
        try:
            name = self.cfg.get("model") or "small"
            d = engine_mod.model_cache_dir(name)
            if os.path.isdir(d):
                mb = sum(os.path.getsize(os.path.join(r, f))
                         for r, _dirs, fs in os.walk(d) for f in fs) / 1024.0 ** 2
                parts.append("whisper %s %.0f MB" % (name, mb))
        except Exception:
            log.debug("dimensione modello whisper non leggibile", exc_info=True)
        try:
            if voice_isolator_mod.model_present():
                parts.append("mdx %.0f MB" % (
                    os.path.getsize(voice_isolator_mod.MODEL_PATH) / 1024.0 ** 2))
        except Exception:
            pass
        return "modelli caricati: " + " · ".join(parts) if parts else "modelli: nessuno"

    def _perf_sampler(self, stop):
        """Legge CPU/RAM/GPU fuori dal thread della grafica: NVML e i contatori
        Windows possono metterci centinaia di millisecondi al primo colpo."""
        sampler = gpu_mod.GpuSampler()
        proc = psutil.Process()
        proc.cpu_percent(None)
        psutil.cpu_percent(None)
        while not stop.wait(self.PERF_INTERVAL_MS / 1000.0):
            try:
                vm = psutil.virtual_memory()
                data = {
                    "cpu_sys": psutil.cpu_percent(None),
                    "cpu_app": proc.cpu_percent(None),
                    "ram_app": proc.memory_info().rss / 1024.0 ** 2,
                    "ram_used": (vm.total - vm.available) / 1024.0 ** 3,
                    "ram_total": vm.total / 1024.0 ** 3,
                    "cores": psutil.cpu_count(logical=True) or 1,
                    "gpu": sampler.sample(),
                    "notes": list(sampler.notes),
                }
            except Exception as exc:
                log.debug("campionamento risorse fallito: %s", exc)
                continue
            with self._perf_lock:
                self._perf_sys = data

    def _perf_get(self):
        with self._perf_lock:
            return self._perf_sys

    @staticmethod
    def _perf_set(rows, key, value, text):
        meter, var = rows[key]
        meter.set(value)
        var.set(text)

    def _update_perf(self):
        self._perf_after = None
        if self.perf_win is None or not self.perf_win.winfo_exists():
            self.perf_win = None
            self._close_perf()      # finestra chiusa dall'esterno: costo zero
            return
        data = self._perf_get()
        rows = self.perf_vars
        if data is not None:
            self._perf_set(rows, "cpu_sys", data["cpu_sys"] / 100.0,
                           "%3.0f%%  %d core" % (data["cpu_sys"], data["cores"]))
            self._perf_set(rows, "cpu_app", data["cpu_app"] / (100.0 * data["cores"]),
                           "%4.0f%%  %.1f core" % (data["cpu_app"],
                                                   data["cpu_app"] / 100.0))
            self._perf_set(rows, "ram_app", data["ram_app"] / (1024.0 * data["ram_total"]),
                           "%5.0f MB" % data["ram_app"])
            self._perf_set(rows, "ram_sys", data["ram_used"] / data["ram_total"],
                           "%4.1f/%.1f GB" % (data["ram_used"], data["ram_total"]))
            gpu = data["gpu"]
            if gpu:
                self._perf_set(rows, "gpu", gpu["util"] / 100.0, "%3.0f%%" % gpu["util"])
                app_mb = gpu.get("vram_app_mb")
                used = app_mb if app_mb is not None else (gpu.get("vram_used_mb") or 0.0)
                tot = gpu.get("vram_total_mb")
                if tot is None and used <= 0:
                    # nessun contatore VRAM: meglio "n/d" di un 0 che sembra reale
                    self._perf_set(rows, "vram", 0.0, "n/d")
                else:
                    text = "%5.0f MB" % used
                    if app_mb is not None and used != app_mb:
                        text += " (app %d)" % app_mb
                    text += " / %.1f GB" % (tot / 1024.0) if tot else " (totale n/d)"
                    self._perf_set(rows, "vram", used / 4096.0, text)
                self.perf_note.set("%s · %s" % (gpu["name"], gpu["source"]))
            else:
                self._perf_set(rows, "gpu", 0.0, "n/d")
                self._perf_set(rows, "vram", 0.0, "n/d")
                self.perf_note.set("GPU non rilevata: "
                                   + ("; ".join(data["notes"][-2:])
                                      or "nessuna via disponibile"))
        snap = self.perf.snapshot() if self.perf is not None else None
        if snap is not None:
            dt = max(1e-6, snap["elapsed"] - self._perf_prev["elapsed"])
            ema = self._perf_ema
            for stage in perf_mod.STAGES:
                sec = snap["sec"][stage] - self._perf_prev["sec"][stage]
                key = "stage_" + stage
                if snap["n"][stage] == 0:
                    self._perf_set(rows, key, 0.0, "inattivo")
                    continue
                # gli stage lavorano a raffiche (una frase ogni pochi secondi): senza
                # media mobile la barra andrebbe a zero nei secondi tra un blocco e l'altro
                ema[stage] = (1.0 - self.PERF_EMA_ALPHA) * ema.get(stage, 0.0) \
                    + self.PERF_EMA_ALPHA * (sec / dt)
                text = "%.2f s/s" % ema[stage]
                if snap["audio"][stage] > 0:
                    text += "  %.2fx rt" % (snap["sec"][stage] / snap["audio"][stage])
                self._perf_set(rows, key, min(1.0, ema[stage]), text)
            self._perf_prev = snap
        if self.wave is not None:
            shot = self.wave.snapshot()
            for lane, canvas in self.wave_lanes.items():
                canvas.draw(shot.get(lane))
        self._update_perf_session()
        self._perf_after = self.after(self.PERF_INTERVAL_MS, self._update_perf)

    def _update_perf_session(self):
        """Righe di sessione del pannello: durata, latenza dell'ultima frase, media."""
        s = self.perf_session
        if not s:
            return
        if self.state == "running":
            s["state"].set("attiva · %s" % self._fmt_ts(time.time() - self.session_start))
        elif self.state == "loading":
            s["state"].set("caricamento…")
        elif self.state == "file":
            s["state"].set("trascrizione file…")
        else:
            s["state"].set("ferma")
        elapsed = self.last_perf["elapsed"]
        duration = self.last_perf["duration"]
        if elapsed is not None and duration:
            s["last"].set("%.1f s per %.1f s audio (%.1fx realtime)" % (
                elapsed, duration, duration / max(elapsed, 1e-6)))
        else:
            s["last"].set("—")
        if self.latencies:
            s["avg"].set("%.2f s (ultime %d)" % (
                sum(self.latencies) / len(self.latencies), len(self.latencies)))
        else:
            s["avg"].set("—")
        s["lines"].set("%d · %d" % (len(self.transcript), self.dropped))

    def _write_session_header(self, eng, provider_label=None, target_label=None,
                              source=None, audio_name=None, refined=False):
        if not self.session_path:
            return
        try:
            if source is None:
                dev_name = next(
                    (d["name"] for d in self.devices if d["index"] == self.device_index), "?"
                )
                if self.source_mode == "loopback":
                    dev_name = "Audio di sistema · " + dev_name
                elif self.source_mode == "dshow":
                    dev_name = "Audio di sistema (DirectShow) · " + dev_name
                source = dev_name
            lang = self.cfg.get("language") or "auto"
            with open(self.session_path, "w", encoding="utf-8") as fh:
                fh.write("noScribe Live — sessione %s\n" % time.strftime("%Y-%m-%d %H:%M"))
                fh.write("Motore: %s\n" % eng.describe())
                fh.write("Lingua: %s\n" % lang)
                if provider_label:
                    fh.write("Traduzione: %s → %s\n" % (provider_label, target_label or ""))
                fh.write("Sorgente: %s\n" % source)
                if audio_name:
                    fh.write(
                        "Audio: %s (Opus mono 128 kbps, chunk inviati al motore)\n"
                        % audio_name
                    )
                if refined:
                    fh.write("Rifinitura: testo rigenerato dall'audio della sessione.\n")
                fh.write("\n")
        except OSError as exc:
            log.exception("impossibile scrivere il file sessione")
            self._problem("session_file", "Il file «%s» non si può scrivere perche' %s. "
                          "Il testo resta in finestra, ma non viene salvato."
                          % (os.path.basename(self.session_path), _reason(exc)),
                          "testo non salvato", "bad")

    def _append_session(self, line):
        if not self.session_path:
            return
        try:
            with open(self.session_path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError as exc:
            log.warning("riga non salvata sul file sessione: %s", exc)
            self._problem("session_file", "Il file «%s» non si può scrivere perche' %s. "
                          "Il testo resta in finestra, ma non viene salvato."
                          % (os.path.basename(self.session_path), _reason(exc)),
                          "testo non salvato", "bad")

    def _clear(self):
        if not self.transcript and not self.text.get("1.0", "end-1c").strip():
            self.status_var.set("Niente da pulire")
            return
        if not messagebox.askyesno(
            "Pulisci",
            "Cancellare tutto il testo della finestra?\nL'operazione non è annullabile.",
            parent=self,
        ):
            return
        self._reset_content()
        log.info("finestra trascrizione pulita")
        self.status_var.set("Finestra pulita")

    def _reset_content(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")
        self.transcript = []
        self.cues = []
        self.dropped = 0
        self.latencies.clear()
        self.last_perf = {"elapsed": None, "duration": None}
        if self.overlay_text is not None and self.overlay_text.winfo_exists():
            self.overlay_text.configure(state="normal")
            self.overlay_text.delete("1.0", "end")
            self.overlay_text.configure(state="disabled")

    def _copy(self):
        if not self.transcript:
            self.status_var.set("Niente da copiare")
            return
        lines = []
        for ts, text, translated in self.transcript:
            lines.append("%s  %s" % (ts, text))
            if translated:
                lines.append("      → %s" % translated)
        self.clipboard_clear()
        self.clipboard_append("\n".join(lines))
        self.status_var.set("Trascrizione copiata")

    def _save(self):
        if not self.transcript:
            self.status_var.set("Niente da salvare")
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            initialdir=config.TRANSCRIPTS_DIR,
            initialfile="trascrizione-%s.txt" % time.strftime("%Y%m%d-%H%M%S"),
            defaultextension=".txt",
            filetypes=[("Testo", "*.txt"), ("Tutti i file", "*.*")],
        )
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("noScribe Live — %s\n\n" % time.strftime("%Y-%m-%d %H:%M"))
                for ts, text, translated in self.transcript:
                    fh.write("%s  %s\n" % (ts, text))
                    if translated:
                        fh.write("      → %s\n" % translated)
            self.status_var.set("Salvato: %s" % os.path.basename(path))
        except OSError as exc:
            messagebox.showerror("Errore", "Salvataggio non riuscito:\n%s" % exc, parent=self)

    def _export(self):
        if not self.cues:
            self.status_var.set("Niente da esportare")
            return
        offset = self._ask_export_offset()
        if offset is None:
            return
        path = filedialog.asksaveasfilename(
            parent=self,
            initialdir=config.TRANSCRIPTS_DIR,
            initialfile="sottotitoli-%s.srt" % time.strftime("%Y%m%d-%H%M%S"),
            defaultextension=".srt",
            filetypes=[
                ("Sottotitoli SRT", "*.srt"),
                ("WebVTT", "*.vtt"),
                ("Testo con tempi", "*.txt"),
                ("Tutti i file", "*.*"),
            ],
        )
        if not path:
            return
        extension = os.path.splitext(path)[1].lower()
        try:
            content = export_mod.build(extension, self.cues, offset)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
            message = "Esportato: %s" % os.path.basename(path)
            if offset:
                message += " (offset %s)" % export_mod.fmt_offset(offset)
            self.status_var.set(message)
            log.info("esportati %d sottotitoli in %s (offset %s)",
                     len(self.cues), path, export_mod.fmt_offset(offset))
        except OSError as exc:
            messagebox.showerror("Errore", "Esportazione non riuscita:\n%s" % exc, parent=self)

    def _ask_export_offset(self):
        text = simpledialog.askstring(
            "Sincronizzazione",
            "Inizio dei sottotitoli nel video.\n"
            "Formato HH:MM:SS.mmm (anche MM:SS, secondi o negativo):",
            initialvalue=self.cfg.get("export_offset") or "00:00:00",
            parent=self,
        )
        if text is None:
            return None
        try:
            offset = export_mod.parse_time(text)
        except ValueError:
            messagebox.showwarning(
                "Sincronizzazione", "Tempo non valido: %s" % text, parent=self
            )
            return None
        saved = export_mod.fmt_offset(offset)
        if self.cfg.get("export_offset") != saved:
            self.cfg["export_offset"] = saved
            self._save_cfg()
        return offset

    def _render_video(self):
        if self._rendering or self._ffmpeg_downloading:
            return
        if self.state != "idle":
            self.status_var.set("Ferma prima la sessione")
            return
        if not self.cues:
            self.status_var.set("Niente da esportare")
            return
        if ffmpeg_mod.ffmpeg_path() is None:
            question = (
                "ffmpeg non è installato.\n\n"
                "Scaricare la versione portatile (~150 MB) in tools\\ffmpeg?"
            )
            if not messagebox.askyesno("ffmpeg", question, parent=self):
                return
            self._download_ffmpeg()
            return
        video = filedialog.askopenfilename(
            parent=self,
            title="Video da sottotitolare",
            filetypes=[
                ("Video", "*.mp4 *.mkv *.avi *.mov *.webm *.m4v"),
                ("Tutti i file", "*.*"),
            ],
        )
        if not video:
            return
        burn = messagebox.askyesnocancel(
            "Sottotitoli",
            "Sì = brucia i sottotitoli nel video (ricodifica)\n"
            "No = aggiungi una traccia sottotitoli soft (nessuna ricodifica)",
            parent=self,
        )
        if burn is None:
            return
        offset = self._ask_export_offset()
        if offset is None:
            return
        video_ext = os.path.splitext(video)[1].lower()
        out_ext = video_ext if video_ext in (".mp4", ".mkv") else ".mkv"
        stem = os.path.splitext(os.path.basename(video))[0] + "_sottotitolato"
        output = filedialog.asksaveasfilename(
            parent=self,
            title="Video di uscita",
            initialdir=os.path.dirname(video),
            initialfile=stem + out_ext,
            defaultextension=out_ext,
            filetypes=[
                ("Video MP4", "*.mp4"),
                ("Video MKV", "*.mkv"),
                ("Tutti i file", "*.*"),
            ],
        )
        if not output:
            return
        srt_text = export_mod.build(".srt", self.cues, offset)
        self._rendering = True
        self.btn_video.configure(state="disabled")
        self.status_var.set("ffmpeg in corso…")
        log.info("render video: %s -> %s (%s, offset %s)", video, output,
                 "burn" if burn else "soft", export_mod.fmt_offset(offset))
        threading.Thread(
            target=self._render_worker,
            args=("burn" if burn else "soft", video, output, srt_text),
            daemon=True,
        ).start()

    def _render_worker(self, mode, video, output, srt_text):
        last = {"t": 0.0}

        def progress(info):
            now = time.time()
            if now - last["t"] >= 0.5:
                last["t"] = now
                self.ui_q.put(("render_progress", info))

        try:
            ffmpeg_mod.render(mode, video, output, srt_text, progress=progress)
            self.ui_q.put(("render_done", output))
        except Exception as exc:
            self.ui_q.put(("render_failed", str(exc)))

    def _download_ffmpeg(self):
        if self._ffmpeg_downloading:
            return
        self._ffmpeg_downloading = True
        self.status_var.set("scarico ffmpeg…")
        threading.Thread(target=self._download_ffmpeg_worker, daemon=True).start()

    def _download_ffmpeg_worker(self):
        last = {"t": 0.0}

        def progress(done, total):
            now = time.time()
            if now - last["t"] >= 1.0:
                last["t"] = now
                self.ui_q.put(("ffmpeg_progress", done / 1e6))

        try:
            ffmpeg_mod.download_ffmpeg(progress)
            self.ui_q.put(("ffmpeg_done", ffmpeg_mod.ffmpeg_size() / 1e6))
        except Exception as exc:
            self.ui_q.put(("ffmpeg_failed", str(exc)))

    # ---------- loop ----------

    def _pump_ui(self):
        """Il battito dell'interfaccia: non deve fermarsi mai in silenzio.

        Un messaggio che fa eccezione viene segnalato e saltato, gli altri della
        coda vengono comunque lavorati e il rischedulamento avviene sempre, perche'
        una finestra che smette di aggiornarsi sembra un programma vivo che non lo e'.
        """
        try:
            while True:
                try:
                    msg = self.ui_q.get_nowait()
                except queue.Empty:
                    break
                try:
                    self._handle_ui_msg(msg)
                except Exception as exc:
                    log.exception("messaggio %s non gestito", msg[0])
                    self._ui_fault("un aggiornamento della finestra", exc)
        except Exception as exc:
            log.exception("battito dell'interfaccia interrotto")
            self._ui_fault("il ciclo dell'interfaccia", exc)
        if self._closing:
            return

        try:
            self._draw_level()
        except Exception as exc:
            log.exception("livello audio non disegnabile")
            self._ui_fault("l'indicatore di livello", exc)
        if self._downloading and time.time() - self._dl_last_update > 0.8:
            self._dl_last_update = time.time()
            size_mb = translate_mod.local_model_size() / 1e6
            self.trans_key_var.set("scarico modello… %.0f MB" % size_mb)
        if self._model_dl_dir and time.time() - self._model_dl_last > 0.5:
            self._model_dl_last = time.time()
            size_mb = self._dir_size(self._model_dl_dir) / 1e6
            self.status_var.set(
                "Scarico modello %s… %.0f MB" % (self._model_dl_name, size_mb)
            )
        if self._mgr_downloading and time.time() - self._mgr_last > 0.5:
            self._mgr_last = time.time()
            name = self._mgr_downloading
            folder = engine_mod.model_cache_dir(name)
            size = self._dir_size(folder) if folder else 0
            self.status_var.set("Scarico modello %s… %s" % (name, _size_text(size)))
            row = self.model_rows.get(name) if self.models_win is not None else None
            if row is not None:
                expected = MODEL_BYTES.get(name) or 1
                row["bar"]["value"] = min(99, int(size * 100 / expected))
                row["status"].set("scarico… " + _size_text(size))
        if self._updating and self._update_zip and time.time() - self._update_last > 0.5:
            self._update_last = time.time()
            size = os.path.getsize(self._update_zip) if os.path.exists(self._update_zip) else 0
            total = self._update_info.get("size") if self._update_info else 0
            version = self._update_info["version"] if self._update_info else ""
            if total and size:
                self.status_var.set(
                    "Scarico aggiornamento v%s… %d%%" % (version, min(99, int(size * 100 / total)))
                )
            else:
                self.status_var.set("Scarico aggiornamento v%s… %s" % (version, _size_text(size)))
        self._watch_worker_end()
        if self.state == "running":
            self._watch_problem_signals()
            self._bad_line()
        self._pump_after = self.after(100, self._pump_ui)

    def _handle_ui_msg(self, msg):
        kind = msg[0]
        if kind == "tray_show":
            self._show_from_tray()
            return
        if kind == "tray_quit":
            self._quit()
            return
        if kind == "update_checked":
            info = msg[1]
            if info and not self._closing:
                self._update_info = info
                label = "Aggiorna a v%s" % info["version"]
                self.btn_update.configure(text=label, width=len(label) + 2)
                if not self.btn_update.winfo_ismapped():
                    self.btn_update.pack(side="right", padx=(0, 6))
                self.status_var.set("Nuova versione v%s disponibile" % info["version"])
                self._insert(
                    None,
                    "Nuova versione v%s disponibile: premi «%s» per aggiornare."
                    % (info["version"], label),
                    "meta",
                )
            return
        if kind == "update_ready":
            script, stage = msg[1], msg[2]
            self._update_zip = None
            self.status_var.set("Riavvio per completare l'aggiornamento…")
            self._insert(None, "Aggiornamento scaricato: riavvio dell'app…", "meta")
            try:
                subprocess.Popen(
                    ["cmd.exe", "/c", script, config.BASE_DIR, stage, str(os.getpid())],
                    cwd=config.BASE_DIR,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                    close_fds=True,
                )
            except Exception as exc:
                self._update_error("impossibile avviare l'aggiornamento: %s" % exc)
                return
            self.after(500, self._quit)
            return
        if kind == "update_error":
            self._update_error(msg[1])
            return
        if kind == "model_dl":
            self._model_dl_name = msg[1]
            self._model_dl_dir = msg[2]
            self._model_dl_last = 0.0
            self.status_var.set("Scarico modello %s…" % msg[1])
            self._insert(
                None,
                "Modello %s non presente: scarico da Hugging Face (una tantum)…" % msg[1],
                "meta",
            )
            return
        if kind == "model_ready":
            self._model_dl_dir = None
            self.status_var.set("Carico modello %s…" % msg[1])
            return
        if kind == "mgr_done":
            name, err = msg[1], msg[2]
            self._mgr_downloading = None
            self._mgr_last = 0.0
            if self.state == "idle":
                self.btn_toggle.configure(state="normal", bg="#1a73e8")
            if err:
                log.error("download modello %s fallito: %s", name, err)
                self.status_var.set("Download modello %s non riuscito" % name)
                self._insert(None, "Download modello %s non riuscito: %s" % (name, err), "err")
                if not self._closing:
                    parent = self.models_win if self.models_win is not None else self
                    messagebox.showerror(
                        "Download non riuscito",
                        "Modello %s:\n%s" % (name, err), parent=parent,
                    )
            else:
                folder = engine_mod.model_cache_dir(name)
                size = self._dir_size(folder) if folder else 0
                self.status_var.set("Modello %s scaricato" % name)
                self._insert(None, "Modello %s scaricato (%s)." % (name, _size_text(size)),
                             "meta")
            self._refresh_model_rows()
            return
        if kind == "voice_model_progress":
            done, total = msg[1], msg[2]
            self.status_var.set(
                "Scarico modello voce… %d%%" % min(100, round(100.0 * done / total)))
            return
        if kind == "voice_model_done":
            self._voice_dl_running = False
            if msg[1]:
                log.error("download modello voce fallito: %s", msg[1])
                self.status_var.set("Download modello voce non riuscito")
                self._insert(None, "Download modello voce non riuscito: %s" % msg[1], "err")
                if not self._closing:
                    messagebox.showerror(
                        "Download non riuscito",
                        "Modello di isolamento voce:\n%s" % msg[1], parent=self,
                    )
            else:
                self.status_var.set("Modello voce scaricato")
                self._insert(None, "Modello di isolamento voce scaricato (%.0f MB)." % (
                    voice_isolator_mod.MODEL_BYTES / 1024.0 ** 2), "meta")
            return
        if kind == "started":
            self._model_dl_dir = None
            self.state = "running"
            self.engine_desc = msg[1]
            self.btn_toggle.configure(text="Ferma", state="normal", bg="#1a73e8")
            self._set_inputs_enabled(False)
            self.status_var.set("● In ascolto")
            self._update_engine_label()
            self.session_lbl.set(
                os.path.basename(self.session_path or self.session_audio_path or "")
            )
            log.info("sessione avviata (%s)", self.engine_desc)
        elif kind == "failed":
            self._model_dl_dir = None
            if self.state == "file":
                self._finish_file_ui()
            else:
                self.state = "idle"
                self.btn_toggle.configure(text="Avvia", state="normal", bg="#1a73e8")
                self._set_inputs_enabled(True)
            self.status_var.set("Errore")
            self._insert(None, "Operazione non riuscita: %s" % msg[1], "err")
            log.error("operazione non riuscita: %s", msg[1])
            messagebox.showerror("Errore", "Operazione non riuscita:\n%s" % msg[1], parent=self)
        elif kind == "warn":
            self._insert(None, msg[1], "warn")
            self.status_var.set(msg[1])
        elif kind == "audio_info":
            self._insert(None, "Audio: %s" % msg[1], "meta")
            self.status_var.set(msg[1])
        elif kind == "audio_warn":
            self._insert(None, "Audio: %s" % msg[1], "warn")
            log.warning("audio: %s", msg[1])
        elif kind == "audio_error":
            log.error("audio interrotto: %s", msg[1])
            self._show_problem("audio_dead", "Audio interrotto: %s" % msg[1], "", "bad")
            if self.state == "running":
                self._stop()
            self.status_var.set("Audio interrotto")
        elif kind == "model_done":
            self._downloading = False
            log.info("modello NLLB scaricato (%.0f MB)", msg[1])
            self._insert(None, "Modello NLLB scaricato (%.0f MB)." % msg[1], "meta")
            self.status_var.set("Modello NLLB scaricato")
            self._update_translate_status()
        elif kind == "model_failed":
            self._downloading = False
            log.error("download modello NLLB fallito: %s", msg[1])
            self._insert(None, "Download modello NLLB fallito: %s" % msg[1], "err")
            self.status_var.set("Download modello fallito")
            self._update_translate_status()
        elif kind == "render_progress":
            self.status_var.set("ffmpeg: %s" % msg[1])
        elif kind == "render_done":
            self._rendering = False
            self.btn_video.configure(state="normal")
            self.status_var.set("Video creato: %s" % os.path.basename(msg[1]))
            self._insert(None, "Video creato: %s" % msg[1], "meta")
            log.info("video creato: %s", msg[1])
        elif kind == "render_failed":
            self._rendering = False
            self.btn_video.configure(state="normal")
            self.status_var.set("ffmpeg non riuscito")
            self._insert(None, "ffmpeg non riuscito: %s" % msg[1], "err")
            log.error("ffmpeg non riuscito: %s", msg[1])
            messagebox.showerror(
                "ffmpeg", "Conversione non riuscita:\n%s" % msg[1], parent=self
            )
        elif kind == "ffmpeg_progress":
            self.status_var.set("scarico ffmpeg… %.0f MB" % msg[1])
        elif kind == "ffmpeg_done":
            self._ffmpeg_downloading = False
            self.status_var.set("ffmpeg installato (%.0f MB)" % msg[1])
            self._insert(None, "ffmpeg portatile installato (%.0f MB)." % msg[1], "meta")
            log.info("ffmpeg portatile scaricato (%.0f MB)", msg[1])
            if self.source_mode == "dshow" and self.state == "idle":
                self._refresh_devices()
        elif kind == "ffmpeg_failed":
            self._ffmpeg_downloading = False
            self.status_var.set("Download ffmpeg fallito")
            self._insert(None, "Download ffmpeg fallito: %s" % msg[1], "err")
            log.error("download ffmpeg fallito: %s", msg[1])
        elif kind == "scrcap_progress":
            self.status_var.set("scarico screen-capture-recorder… %.0f MB" % msg[1])
        elif kind == "scrcap_install":
            self.status_var.set("installazione screen-capture-recorder… conferma UAC")
        elif kind == "scrcap_done":
            self._scrcap_downloading = False
            code = msg[1]
            if code in (0, 3010):
                log.info("screen-capture-recorder installato (codice %s)", code)
                self.cfg["scrcap_attempted"] = True
                self._save_cfg()
                self._insert(
                    None,
                    "screen-capture-recorder installato (codice %s); filtri registrati 32/64 bit."
                    % code,
                    "meta",
                )
                self._refresh_devices(prompt=False)
                found = any(
                    "virtual-audio-capturer" in d["name"].lower() for d in self.devices
                )
                reason = dshow_mod.last_list_error()
                if found:
                    self._insert(None, "Dispositivo «virtual-audio-capturer» rilevato.", "meta")
                else:
                    if reason:
                        self._insert(None, "ffmpeg: %s" % reason, "warn")
                    self._insert(
                        None,
                        "Dispositivo non ancora visibile: potrebbe servire un riavvio.",
                        "warn",
                    )
                if messagebox.askyesno(
                    "Riavvio",
                    "Installazione completata. Riavviare noScribe Live ora per usare "
                    "«virtual-audio-capturer»?",
                    parent=self,
                ):
                    self._restart_app()
            elif code == 3:
                self._scrcap_downloading = False
                log.warning(
                    "setup screen-capture-recorder terminato ma DLL non trovate in %s",
                    dshow_mod.INSTALL_DIRS,
                )
                self.cfg["scrcap_attempted"] = True
                self._save_cfg()
                self._insert(
                    None,
                    "setup completato ma le DLL del filtro non sono state trovate.", "err"
                )
                self._refresh_devices(prompt=False)
                messagebox.showwarning(
                    "screen-capture-recorder",
                    "Il setup è terminato, ma le DLL del filtro non sono state trovate "
                    "in «Program Files» / «Program Files (x86)».\n\n"
                    "Spesso è l'antivirus che blocca l'installazione: controlla, poi premi "
                    "Ricarica per riprovare. In alternativa usa «Audio di sistema "
                    "(loopback)».",
                    parent=self,
                )
            elif code == 4:
                self._scrcap_downloading = False
                log.warning(
                    "screen-capture-recorder installato ma regsvr32 ha fallito (codice 4)"
                )
                self.cfg["scrcap_attempted"] = True
                self._save_cfg()
                self._insert(
                    None,
                    "setup completato, ma la registrazione del filtro non è riuscita (codice 4).",
                    "err",
                )
                self._refresh_devices(prompt=False)
                messagebox.showwarning(
                    "screen-capture-recorder",
                    "Il setup è stato completato, ma la registrazione del filtro audio a "
                    "32/64 bit non è riuscita (codice 4).\n\n"
                    "Premi Ricarica per riprovare la registrazione; se persiste, riavvia "
                    "il PC. In alternativa usa «Audio di sistema (loopback)».",
                    parent=self,
                )
            else:
                self.status_var.set("Installazione screen-capture-recorder non riuscita")
                self._insert(None, "installazione non riuscita (codice %s)" % code, "err")
                messagebox.showwarning(
                    "screen-capture-recorder",
                    "Installazione non completata (codice %s).\n"
                    "Puoi riprovare da Ricarica." % code,
                    parent=self,
                )
        elif kind == "scrcap_register_done":
            self._scrcap_downloading = False
            code = msg[1]
            self._refresh_devices(prompt=False)
            found = any(
                "virtual-audio-capturer" in d["name"].lower() for d in self.devices
            )
            reason = dshow_mod.last_list_error()
            if found:
                self.status_var.set("filtro DirectShow registrato")
                self._insert(None, "Dispositivo «virtual-audio-capturer» rilevato.", "meta")
                if messagebox.askyesno(
                    "Riavvio",
                    "Filtro registrato. Riavviare noScribe Live ora per usare "
                    "«virtual-audio-capturer»?",
                    parent=self,
                ):
                    self._restart_app()
                return
            self.cfg["scrcap_attempted"] = True
            self._save_cfg()
            if code == 3:
                self._insert(None, "DLL del filtro non trovate: installazione assente.", "err")
                messagebox.showwarning(
                    "DirectShow",
                    "Il filtro audio non risulta installato (DLL non trovate).\n\n"
                    "Premi Ricarica per riproporre l'installazione di screen-capture-recorder.",
                    parent=self,
                )
            elif code == 4:
                self._insert(None, "registrazione regsvr32 non riuscita (codice 4).", "err")
                messagebox.showwarning(
                    "DirectShow",
                    "La registrazione del filtro non è riuscita (codice 4).\n"
                    "Riavvia il PC e riprova da Ricarica; se persiste, reinstalla il "
                    "pacchetto.\n\nIn alternativa usa «Audio di sistema (loopback)».",
                    parent=self,
                )
            else:
                detail = ("\n\nffmpeg: %s" % reason) if reason else ""
                self._insert(
                    None,
                    "filtro registrato ma non rilevato%s."
                    % (": " + reason if reason else ""),
                    "warn",
                )
                messagebox.showwarning(
                    "DirectShow",
                    "Il filtro è registrato ma ffmpeg non lo rileva.%s\n\n"
                    "Verifica che Windows abbia un'uscita audio attiva, riavvia il PC e "
                    "controlla che l'antivirus non abbia bloccato screen-capture-recorder; "
                    "in alternativa usa «Audio di sistema (loopback)»." % detail,
                    parent=self,
                )
        elif kind == "scrcap_failed":
            self._scrcap_downloading = False
            self.status_var.set("screen-capture-recorder: operazione non riuscita")
            self._insert(None, "screen-capture-recorder: %s" % msg[1], "err")
            log.error("screen-capture-recorder: %s", msg[1])
            messagebox.showerror(
                "screen-capture-recorder", "Operazione non riuscita:\n%s" % msg[1],
                parent=self,
            )
        elif kind == "file_open":
            self.status_var.set("Trascrivo %s…" % msg[1])
        elif kind == "file_progress":
            self.status_var.set(
                "Trascrivo file… %d%% · %s audio" % (msg[1], self._fmt_ts(msg[2]))
            )
        elif kind == "file_line":
            _, start, end, text, translated = msg
            ts = self._fmt_ts(start)
            self._insert(ts, text)
            self.transcript.append((ts, text, translated or ""))
            self.cues.append(
                {"start": float(start), "end": float(end), "text": text,
                 "translation": translated or ""}
            )
            self._append_session("%s  %s" % (ts, text))
            if translated:
                self._insert(None, "    → " + translated, "tr")
                self._append_session("      → " + translated)
            self._overlay_add(text, translated)
        elif kind == "file_done":
            _, lines, total_s, cancelled = msg
            self._finish_file_ui()
            if cancelled:
                self.status_var.set("Trascrizione annullata")
                self._insert(None, "Trascrizione del file annullata.", "meta")
            else:
                self.status_var.set("File trascritto: %d righe" % lines)
                self._insert(
                    None,
                    "File trascritto: %d righe da %s di audio." % (lines, self._fmt_ts(total_s)),
                    "meta",
                )
                log.info("trascrizione file completata: %d righe, %.1fs", lines, total_s)
        elif kind == "file_error":
            self._finish_file_ui()
            self.status_var.set("Trascrizione file non riuscita")
            self._insert(None, msg[1], "err")
            log.error("trascrizione file: %s", msg[1])
            if not self._closing:
                messagebox.showerror("Trascrizione file", msg[1], parent=self)
        elif kind == "refine_progress":
            self.status_var.set(
                "Rifinisco… %d%% · %s audio" % (msg[1], self._fmt_ts(msg[2]))
            )
        elif kind == "refine_done":
            _, lines, total_s, cancelled = msg
            self._apply_refine(lines, total_s, cancelled)
        elif kind == "refine_failed":
            self.refine_info = None
            self.refine_stop = None
            self.refine_thread = None
            self.btn_refine.configure(text="Rifinisci")
            self.btn_file.configure(state="normal")
            self.btn_toggle.configure(state="normal")
            self.status_var.set("Rifinitura non riuscita")
            self._insert(None, msg[1], "err")
            log.error("%s", msg[1])
        elif kind == "problem":
            _, key, text, short, level = msg
            self._show_problem(key, text, short, level)
        elif kind == "problem_clear":
            if self._bad.pop(msg[1], None) is not None and self.state == "running":
                self._bad_line()
        elif kind == "error":
            self._insert(None, msg[1], "err")
            self.status_var.set(msg[1])
        elif kind == "line":
            _, stamp, ts, text, elapsed, duration, translated, start, end = msg
            if stamp != self.session_stamp:
                # la coda di una sessione fermata mentre ne partiva un'altra:
                # scriverla adesso significherebbe metterla nel file sbagliato
                log.info("riga della sessione %s scartata: %s", stamp, text[:60])
                self.dropped += 1
                return
            self._insert(ts, text)
            self.transcript.append((ts, text, translated or ""))
            self.cues.append(
                {"start": start, "end": end, "text": text, "translation": translated or ""}
            )
            self._append_session("%s  %s" % (ts, text))
            if translated:
                self._insert(None, "    → " + translated, "tr")
                self._append_session("      → " + translated)
            self._overlay_add(text, translated)
            self.last_perf = {"elapsed": elapsed, "duration": duration}
            self.latencies.append(elapsed)
            self.engine_lbl.set(
                "%s · ultimo %.1fs / %.1fs audio" % (self.engine_desc, elapsed, duration)
            )

    def _draw_level(self):
        norm = min(1.0, math.sqrt(max(self.level, 0.0) / 0.08))
        width = norm * 140.0
        self.meter.coords(self.meter_bar, 0, 0, width, 8)
        if norm > 0.85:
            color = "#ea4335"
        elif norm > 0.6:
            color = "#fbbc04"
        else:
            color = "#34a853"
        self.meter.itemconfigure(self.meter_bar, fill=color)

    # ---------- aggiornamenti ----------

    def _check_updates_async(self):
        def work():
            try:
                info = update_mod.check()
            except Exception as exc:
                log.info("controllo aggiornamenti non riuscito: %s", exc)
                info = None
            self.ui_q.put(("update_checked", info))

        threading.Thread(target=work, daemon=True).start()

    def _start_update(self):
        info = self._update_info
        if not info or self._updating:
            return
        if (self.state != "idle" or self._mgr_downloading or self._downloading
                or self._ffmpeg_downloading):
            messagebox.showinfo(
                "Aggiornamento",
                "Ferma la trascrizione e attendi i download in corso prima di aggiornare.",
                parent=self,
            )
            return
        if not messagebox.askyesno(
            "Aggiornamento",
            "Scaricare e installare la versione v%s?\n\n"
            "L'app verrà chiusa e riaperta automaticamente. Modelli, runtime e "
            "impostazioni restano invariati." % info["version"],
            parent=self,
        ):
            return
        self._updating = True
        self.btn_update.configure(state="disabled")
        self.btn_toggle.configure(state="disabled")
        self.btn_models.configure(state="disabled")
        self.btn_file.configure(state="disabled")
        self.status_var.set("Scarico aggiornamento v%s…" % info["version"])
        threading.Thread(target=self._update_worker, args=(info,), daemon=True).start()

    def _update_worker(self, info):
        try:
            folder = os.path.join(config.BASE_DIR, "updates")
            os.makedirs(folder, exist_ok=True)
            dest = os.path.join(folder, info["name"])
            self._update_zip = dest
            self._update_last = 0.0
            download_mod.download(info["url"], dest)
            stage = update_mod.prepare_update(dest, config.BASE_DIR, info["version"])
            script = update_mod.write_updater(config.BASE_DIR, stage, os.getpid())
            self.ui_q.put(("update_ready", script, stage))
        except Exception as exc:
            log.exception("aggiornamento non riuscito")
            self.ui_q.put(("update_error", str(exc)))

    def _update_error(self, detail):
        self._updating = False
        self._update_zip = None
        self.status_var.set("Aggiornamento non riuscito")
        self._insert(None, "Aggiornamento non riuscito: %s" % detail, "err")
        log.error("aggiornamento: %s", detail)
        self.btn_update.configure(state="normal")
        if not self._closing:
            messagebox.showerror("Aggiornamento non riuscito", detail, parent=self)
            if self.state == "idle":
                self._set_inputs_enabled(True)

    def _set_inputs_enabled(self, enabled):
        for widget in self._input_widgets:
            if isinstance(widget, ttk.Combobox):
                widget.configure(state="readonly" if enabled else "disabled")
            elif widget is self.rb_gpu and not self.cuda_count:
                widget.configure(state="disabled")
            else:
                widget.configure(state="normal" if enabled else "disabled")
        if enabled:
            self._update_translate_status()
        if self.models_win is not None:
            self._refresh_model_rows()

    def _toggle_close_to_tray(self):
        enabled = bool(self.tray_var.get())
        if enabled and self.tray is None:
            if not self._ensure_tray():
                self.tray_var.set(False)
                enabled = False
        elif not enabled:
            self._stop_tray()
        self.cfg["close_to_tray"] = enabled
        self._save_cfg()

    def _ensure_tray(self):
        if self.tray is not None:
            return True
        if not tray_mod.available():
            messagebox.showwarning(
                "Tray non disponibile",
                "La chiusura nella tray richiede il pacchetto 'pystray'.\n"
                "Riavvia il setup (tasto destro su setup.ps1, poi Esegui con PowerShell).",
                parent=self,
            )
            return False
        try:
            self.tray = tray_mod.Tray(
                on_show=lambda: self.ui_q.put(("tray_show", None)),
                on_quit=lambda: self.ui_q.put(("tray_quit", None)),
            )
            self.tray.start()
            return True
        except Exception as exc:
            log.exception("creazione icona tray fallita")
            messagebox.showwarning(
                "Tray non disponibile",
                "Impossibile creare l'icona nella tray:\n%s" % exc,
                parent=self,
            )
            self.tray = None
            return False

    def _stop_tray(self):
        if self.tray is not None:
            self.tray.stop()
            self.tray = None

    def _hide_to_tray(self):
        self._in_tray = True
        self.withdraw()

    def _show_from_tray(self):
        self._in_tray = False
        self.deiconify()
        self.lift()
        self.focus_force()

    def _on_close(self):
        if self.tray_var.get() and self._ensure_tray():
            self._hide_to_tray()
            return
        self._quit()

    def _quit(self):
        self._closing = True
        try:
            if self.active_stop is not None:
                self.active_stop.set()
            self.audio.stop()
        finally:
            self._stop_tray()
            self._save_cfg()
            self._end_session_log("programma chiuso durante la sessione")
            try:
                self.after_cancel(self._pump_after)
            except (tk.TclError, ValueError):
                pass
            tooltip_mod.hide_all()
            self.destroy()


def main():
    setup_logging()
    enable_dpi_awareness()
    app = App()
    app.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback

        detail = traceback.format_exc()
        try:
            config.ensure_dirs()
            with open(os.path.join(config.LOGS_DIR, "crash.log"), "a", encoding="utf-8") as fh:
                fh.write(time.strftime("%Y-%m-%d %H:%M:%S\n"))
                fh.write(detail + "\n")
        except Exception:
            pass
        # pythonw non ha console: senza questo finestrino il programma sparisce e
        # basta, e l'utente non puo' sapere cosa e' successo
        try:
            import tkinter as tk
            from tkinter import messagebox

            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(
                "noScribe Live",
                "Il programma si e' chiuso per un errore imprevisto.\n\n"
                "Ultimo errore: %s\n\nI dettagli completi sono in logs\\crash.log "
                "(allegarlo se chiedi aiuto)." % (detail.strip().splitlines() or ["?"])[-1],
            )
            root.destroy()
        except Exception:
            pass
        raise
