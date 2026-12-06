import atexit
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app")))
os.environ.setdefault("HF_HOME", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models")))

import numpy as np

import main
import perf as perf_mod
import waveview as wave_mod

main.update_mod.check = lambda current=None: None  # nessuna rete durante lo smoke test
# il config reale dell'utente (chiave DeepL, sorgente, modello) non deve restare
# scritto da questo test: si ripristina il file com'era all'ingresso
CFG_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "config.json"))
CFG_BACKUP = open(CFG_PATH, "rb").read() if os.path.exists(CFG_PATH) else None


def _restore_cfg():
    # con atexit il config torna reale anche se il test si ferma a un assert
    if CFG_BACKUP is not None:
        open(CFG_PATH, "wb").write(CFG_BACKUP)
        print("config.json ripristinato com'era all'ingresso")


atexit.register(_restore_cfg)

# gestione modello locale simulata (nessun download/rimozione reale dal disco)
tr_state = {"ready": True, "removed": 0, "downloaded": 0}
main.translate_mod.local_model_ready = lambda: tr_state["ready"]
main.translate_mod.local_model_size = lambda: 647_000_000 if tr_state["ready"] else 0


def fake_remove():
    tr_state["ready"] = False
    tr_state["removed"] += 1
    return True


def fake_download():
    tr_state["ready"] = True
    tr_state["downloaded"] += 1
    return "fake"


main.translate_mod.remove_local_model = fake_remove
main.translate_mod.download_local_model = fake_download
main.messagebox.askyesno = lambda *a, **k: True

app = main.App()
app.withdraw()
for _ in range(5):
    app.update()

print("devices:", len(app.devices), "| selected:", app.device_index)
print("source mode:", app.source_mode, "|", app.mode_combo.get())
app.mode_combo.current(1)
app._on_source_mode_selected()
for _ in range(3):
    app.update()
print("loopback devices:", len(app.devices), "| hint:", app.hint_var.get())
dshow_asked = {}


def dshow_decline(title, text, **kwargs):
    if "DirectShow" in title:
        dshow_asked.update(title=title, text=text)
        return False
    return True


main.messagebox.askyesno = dshow_decline
app.mode_combo.current(2)
app._on_source_mode_selected()
deadline = time.time() + 3
while time.time() < deadline and not app.devices and not dshow_asked:
    app.update()
    time.sleep(0.02)
if not app.devices:
    assert dshow_asked.get("title", "").startswith("DirectShow"), dshow_asked
    assert str(app.hint_lbl.cget("style")) == "HintWarn.TLabel"
    if "dispositivo" in dshow_asked.get("title", ""):
        assert "screen-capture-recorder" in dshow_asked.get("text", "")
print("dshow devices:", len(app.devices), "| hint:", app.hint_var.get(),
      "| prompt:", dshow_asked.get("title"))
main.messagebox.askyesno = lambda *a, **k: True
app.mode_combo.current(0)
app._on_source_mode_selected()
for _ in range(3):
    app.update()
print("compute:", app.compute_var.get(), "| cuda:", app.cuda_count, "| gpu_info:", app.gpu_info_var.get())
print("model:", app.model_combo.get(), "| lang:", app.lang_combo.get())
print("segment:", app.seg_combo.get())
assert app.seg_combo.get().endswith(" s")
app.seg_combo.current(6)  # 10 s
app._on_segment_selected()
assert app.cfg["segment_seconds"] == 10, app.cfg["segment_seconds"]
print("pause:", app.pause_combo.get(), "| cfg:", app.cfg.get("pause_seconds"))
assert app.pause_combo.get().endswith(" s")
app.pause_combo.current(main.PAUSE_CHOICES.index(1.0))
app._on_pause_selected()
assert app.cfg["pause_seconds"] == 1.0, app.cfg["pause_seconds"]
assert app.pause_combo.get() == "1.0 s"
app.pause_combo.current(main.PAUSE_CHOICES.index(0.4))
app._on_pause_selected()
assert app.cfg["pause_seconds"] == 0.4, app.cfg["pause_seconds"]
# Profilo auto: spento di default, in fila con gli altri toggle, e la casella
# parla all'utente quando lo accende
assert app.auto_profile_check in app._input_widgets
assert app.auto_profile_check.cget("text") == "Profilo auto"
app.auto_profile_var.set(False)
app._on_auto_profile_changed()
assert app.cfg["auto_profile"] is False, app.cfg["auto_profile"]
app.auto_profile_check.invoke()
for _ in range(3):
    app.update()
assert app.cfg["auto_profile"] is True, app.cfg["auto_profile"]
assert "Profilo auto: nei primi 12 secondi" in app.text.get("1.0", "end"), app.text.get("1.0", "end")[-400:]
app.auto_profile_check.invoke()
assert app.cfg["auto_profile"] is False, app.cfg["auto_profile"]
print("profilo auto: casella e avviso OK")
# rifinitura: casella accesa di default, pulsante in fila con gli altri
assert app.refine_check in app._input_widgets
assert app.refine_check.cget("text") == "Rifinisci alla fine"
assert app.refine_var.get() is True and app.cfg.get("refine_final", True) is True
app.refine_check.invoke()
assert app.cfg["refine_final"] is False, app.cfg["refine_final"]
app.refine_check.invoke()
assert app.cfg["refine_final"] is True, app.cfg["refine_final"]
assert app.btn_refine in app._input_widgets
assert app.btn_refine.cget("text") == "Rifinisci"
app._set_inputs_enabled(False)
assert str(app.btn_refine.cget("state")) == "disabled"
app._set_inputs_enabled(True)
app._refine(auto=False, verdict=None)
assert app.refine_stop is None, "senza sessione non c'e' niente da rifinire"
assert app.status_var.get() == "Niente da rifinire: serve una sessione registrata"
print("rifinitura: casella, pulsante, guardia senza sessione OK")
print("translate:", app.trans_provider_combo.get(), "->", app.trans_target_combo.get())

app.trans_provider_combo.current(1)
app._on_translate_changed()
for _ in range(3):
    app.update()
print("translate local: label ->", app.trans_key_var.get(),
      "| chiave:", app.btn_key.cget("state"),
      "| modello:", app.btn_model.cget("text"), app.btn_model.cget("state"))
assert app.btn_model.cget("text") == "Rimuovi"
assert str(app.btn_model.cget("state")) == "normal"

app.btn_model.invoke()
for _ in range(3):
    app.update()
print("after remove: label ->", app.trans_key_var.get(), "| modello:", app.btn_model.cget("text"))
assert tr_state["removed"] == 1 and not tr_state["ready"]
assert app.btn_model.cget("text") == "Scarica"

app.btn_model.invoke()
deadline = time.time() + 5
while time.time() < deadline and app._downloading:
    app.update()
    time.sleep(0.02)
print("after download: label ->", app.trans_key_var.get(), "| modello:", app.btn_model.cget("text"))
assert tr_state["downloaded"] == 1 and tr_state["ready"]
assert app.btn_model.cget("text") == "Rimuovi"

app.trans_provider_combo.current(0)
app._on_translate_changed()
for _ in range(3):
    app.update()
print("translate:", app.trans_provider_combo.get(), "->", app.trans_target_combo.get())
print("status:", app.status_var.get())
print("engine:", app.engine_lbl.get())
print("hint:", app.hint_var.get())
print("start button:", app.btn_toggle.cget("text"), app.btn_toggle.cget("state"))

app.btn_export.invoke()
print("export empty ->", app.status_var.get())
assert app.status_var.get() == "Niente da esportare"

out = os.path.join(os.environ["TEMP"], "noscribe_export_smoke.vtt")
if os.path.exists(out):
    os.remove(out)
main.filedialog.asksaveasfilename = lambda **k: out
main.simpledialog.askstring = lambda *a, **k: "00:00:10"
app.cues = [
    {"start": 0.0, "end": 1.5, "text": "Ciao", "translation": "Hello"},
    {"start": 1.6, "end": 3.0, "text": "Mondo", "translation": ""},
]
app.btn_export.invoke()
with open(out, encoding="utf-8") as fh:
    vtt = fh.read()
print("export vtt:", vtt.replace("\n", " | "))
assert vtt.startswith("WEBVTT\n\n")
assert "00:00:10.000 --> 00:00:11.500\nCiao\nHello" in vtt
assert app.cfg["export_offset"] == "00:00:10.000"
assert app.status_var.get() == "Esportato: noscribe_export_smoke.vtt (offset 00:00:10.000)"
os.remove(out)

video = os.path.join(os.environ["TEMP"], "noscribe_fake_video.mp4")
out_video = os.path.join(os.environ["TEMP"], "noscribe_fake_video_sub.mp4")
with open(video, "wb") as fh:
    fh.write(b"x")
if os.path.exists(out_video):
    os.remove(out_video)
main.ffmpeg_mod.ffmpeg_path = lambda: "ffmpeg-fake"
main.filedialog.askopenfilename = lambda **k: video
main.filedialog.asksaveasfilename = lambda **k: out_video
main.messagebox.askyesnocancel = lambda *a, **k: False
main.simpledialog.askstring = lambda *a, **k: "00:00:05"
captured = {}


def fake_render(mode, video_path, output, srt_text, progress=None):
    captured.update(mode=mode, video=video_path, output=output, srt=srt_text)
    if progress:
        progress("00:00:01.00")
    with open(output, "wb") as fh:
        fh.write(b"fake")


main.ffmpeg_mod.render = fake_render
app.btn_video.invoke()
deadline = time.time() + 5
while time.time() < deadline and app._rendering:
    app.update()
    time.sleep(0.02)
print("render:", captured.get("mode"), "|", app.status_var.get())
assert captured["mode"] == "soft"
assert "00:00:05,000 --> 00:00:06,500" in captured["srt"]
assert os.path.exists(out_video)
assert app.status_var.get() == "Video creato: noscribe_fake_video_sub.mp4"
assert str(app.btn_video.cget("state")) == "normal"
os.remove(out_video)
os.remove(video)

app.overlay_var.set(True)
app._toggle_overlay()
for _ in range(3):
    app.update()
assert app.overlay is not None and app.overlay.winfo_exists()
assert app.cfg["overlay_enabled"] is True
app._overlay_add("Ciao overlay", "Hello overlay")
for _ in range(3):
    app.update()
overlay_body = app.overlay_text.get("1.0", "end")
print("overlay:", overlay_body.replace("\n", " | ").replace("→", "->"),
      "| alpha:", app.cfg["overlay_alpha"])
assert "Ciao overlay" in overlay_body and "→ Hello overlay" in overlay_body
app._overlay_set_alpha(0.65)
assert abs(float(app.overlay.attributes("-alpha")) - 0.65) < 0.01
assert abs(app.overlay_alpha_var.get() - 0.65) < 0.01
assert app.overlay_alpha_lbl.cget("text") == "65%"
app.overlay_alpha_var.set(0.55)
app._on_overlay_alpha(0.55)
app.update()
assert abs(float(app.overlay.attributes("-alpha")) - 0.55) < 0.01
assert app.cfg["overlay_alpha"] == 0.55
assert app.overlay_alpha_lbl.cget("text") == "55%"
app._overlay_set_alpha(0.65)
assert app.overlay.overrideredirect()
from types import SimpleNamespace

app.overlay.geometry("620x200+150+400")
app.update()
mx, my = app.overlay.winfo_rootx(), app.overlay.winfo_rooty()
app._overlay_press(SimpleNamespace(x=100, y=100, x_root=1000, y_root=1000))
app._overlay_drag_move(SimpleNamespace(x=100, y=100, x_root=1030, y_root=1020))
app._overlay_release(SimpleNamespace(x=100, y=100, x_root=1030, y_root=1020))
app.update()
print("overlay move:", app.overlay.geometry())
assert abs(app.overlay.winfo_rootx() - (mx + 30)) <= 2
assert abs(app.overlay.winfo_rooty() - (my + 20)) <= 2
rw, rh = app.overlay.winfo_width(), app.overlay.winfo_height()
app._overlay_press(SimpleNamespace(x=rw - 1, y=rh - 1, x_root=2000, y_root=2000))
assert app._overlay_drag["edge"] == "se"
app._overlay_drag_move(SimpleNamespace(x=rw - 1, y=rh - 1, x_root=2020, y_root=2015))
app._overlay_release(SimpleNamespace(x=rw - 1, y=rh - 1, x_root=2020, y_root=2015))
app.update()
print("overlay resize:", app.overlay.geometry())
assert abs(app.overlay.winfo_width() - (rw + 20)) <= 2
assert abs(app.overlay.winfo_height() - (rh + 15)) <= 2
app.overlay.geometry("500x150+200+300")
deadline = time.time() + 3
while time.time() < deadline and app._overlay_geo_after is not None:
    app.update()
    time.sleep(0.02)
print("overlay geometry:", app.cfg.get("overlay_geometry"), "| alpha:", app.cfg["overlay_alpha"])
assert app.cfg["overlay_geometry"]
app._close_overlay()
assert app.overlay is None and app.cfg["overlay_enabled"] is False

# pannello prestazioni: apre, campiona, chiude e persiste
app.perf_var.set(True)
app._toggle_perf()
assert app.perf_win is not None and app.perf_win.winfo_exists()
assert app.cfg["perf_panel"] is True and app.perf is not None
for key in ("cpu_sys", "cpu_app", "ram_app", "ram_sys", "gpu", "vram"):
    assert app.perf_vars[key][1].get() == "—", key
for stage in perf_mod.STAGES:
    assert "stage_" + stage in app.perf_vars, stage
deadline = time.time() + 8
while time.time() < deadline and app.perf_vars["cpu_sys"][1].get() == "—":
    app.update()
    time.sleep(0.02)
print("perf:", {k: v[1].get() for k, v in app.perf_vars.items()
                if not k.startswith("stage_")})
assert app.perf_vars["cpu_sys"][1].get().endswith("core"), app.perf_vars["cpu_sys"][1].get()
assert "MB" in app.perf_vars["ram_app"][1].get()
assert app.perf_vars["stage_motore"][1].get() == "inattivo"
# righe di sessione (testo, senza barra)
assert set(app.perf_session) == {"state", "last", "avg", "lines"}, app.perf_session
assert app.perf_session["state"].get() == "ferma", app.perf_session["state"].get()
assert app.perf_session["last"].get() == "—"
app.last_perf = {"elapsed": 1.0, "duration": 4.0}
app.latencies.append(1.0)
app.transcript.append(("00:01", "Una frase", ""))
app.dropped = 2
app._update_perf()
assert "4.0x realtime" in app.perf_session["last"].get(), app.perf_session["last"].get()
assert app.perf_session["avg"].get().startswith("1.00 s"), app.perf_session["avg"].get()
assert app.perf_session["lines"].get() == "1 · 2", app.perf_session["lines"].get()
app.transcript = []
app.latencies.clear()
app.last_perf = {"elapsed": None, "duration": None}
# un cronometraggio di fase deve arrivare allo snapshot e alla riga
app.perf.add("motore", 0.25, 1.0)
snap = app.perf.snapshot()
assert abs(snap["sec"]["motore"] - 0.25) < 1e-6 and snap["n"]["motore"] == 1
app._update_perf()
assert "s/s" in app.perf_vars["stage_motore"][1].get(), app.perf_vars["stage_motore"][1].get()
assert "0.25x rt" in app.perf_vars["stage_motore"][1].get()
# forma d'onda: una corsia per punto della filiera, disegna solo se ha audio
assert set(app.wave_lanes) == set(wave_mod.LANES), app.wave_lanes
assert app.wave_lanes["cattura"].readout() == "—"
app.wave.add("cattura", (0.5 * np.ones(16000, dtype="float32")))
app.wave.add("motore", (0.9 * np.ones(16000, dtype="float32")))
app._update_perf()
assert "rms" in app.wave_lanes["cattura"].readout(), app.wave_lanes["cattura"].readout()
assert len(app.wave_lanes["cattura"].find_withtag("trace")) == 1
assert app.wave_lanes["isola"].readout() == "—"     # isolamento mai partito
app.perf_var.set(False)
app._toggle_perf()
assert app.perf_win is None and app.perf is None and app.cfg["perf_panel"] is False
assert app._perf_after is None
assert app.wave is None and app.wave_lanes == {}    # a pannello chiuso niente costi
assert app.perf_session == {}

app._insert("00:01", "Da cancellare")
app.transcript.append(("00:01", "Da cancellare", ""))
app.cues.append({"start": 0.0, "end": 1.0, "text": "Da cancellare", "translation": ""})
app.overlay_var.set(True)
app._toggle_overlay()
for _ in range(3):
    app.update()
assert "Da cancellare" in app.overlay_text.get("1.0", "end")
app._clear()
assert app.transcript == [] and app.cues == []
assert app.text.get("1.0", "end-1c") == ""
assert app.overlay_text.get("1.0", "end-1c") == ""
assert app.status_var.get() == "Finestra pulita"
app._clear()
assert app.status_var.get() == "Niente da pulire"
print("clear:", app.status_var.get())
app._close_overlay()

dl_dir = os.path.join(os.environ["TEMP"], "noscribe_dl_smoke")
os.makedirs(dl_dir, exist_ok=True)
with open(os.path.join(dl_dir, "blob"), "wb") as fh:
    fh.write(b"x" * 2_500_000)
app._handle_ui_msg(("model_dl", "medium", dl_dir))
assert app.status_var.get() == "Scarico modello medium…"
assert app._model_dl_dir == dl_dir
app._pump_ui()
print("model download status:", app.status_var.get())
assert app.status_var.get().startswith("Scarico modello medium… ")
assert "MB" in app.status_var.get()
app._handle_ui_msg(("model_ready", "medium"))
assert app.status_var.get() == "Carico modello medium…"
assert app._model_dl_dir is None
print("model download UI: OK")

assert main.collapse_repeats(
    "queste due caselle queste due caselle sono piene") == "queste due caselle sono piene"
assert main.collapse_repeats("no no no") == "no no no"


class _StubDiag:
    def add(self, *args, **kwargs):
        pass


class _StubEng:
    def __init__(self):
        self.calls = []

    def transcribe(self, audio, **kwargs):
        self.calls.append(kwargs)
        return "il testo trascritto", "en"


# il blocco live va al motore senza prompt di contenuto: le ultime parole come
# initial_prompt fanno ripetere la frase inventata nei blocchi successivi
_stub = _StubEng()
app._lang_checked = True
app._transcribe_feed(_stub, None, np.zeros(48000, np.float32), 3.0, _StubDiag())
assert _stub.calls, "il blocco non e' arrivato al motore"
assert "prompt" not in _stub.calls[0], _stub.calls
print("text clean + niente prompt al motore: OK")

assert main.config.DEFAULTS["save_session_text"] is False
assert main.config.DEFAULTS["save_session_audio"] is False
assert main.config.DEFAULTS["save_audio_diag"] is False
app.save_text_var.set(True)
app._on_session_save_changed()
assert app.cfg["save_session_text"] is True
app.save_audio_var.set(True)
app._on_session_save_changed()
assert app.cfg["save_session_audio"] is True
app.save_diag_var.set(True)
app._on_session_save_changed()
assert app.cfg["save_audio_diag"] is True
app.save_text_var.set(False)
app._on_session_save_changed()
assert app.cfg["save_session_text"] is False
app.save_text_var.set(True)
app._on_session_save_changed()
assert app.cfg["save_session_text"] is True
diag = main.audio_diag_mod.AudioDiag()
diag.add("capture_samples", 16000 * 2)
diag.add("seg_out", 16000)
line = main.audio_diag_mod.AudioDiag.line(diag.snapshot())
assert "catturati" in line and "seg_out" in line, line
assert "catturati" in line and "2.00s" in line and "1.00s" in line, line
assert "ripetuti" in line, line
saved_diag, saved_seg = app.audio_diag, app.segmenter
rep_diag = main.audio_diag_mod.AudioDiag()
app.audio_diag, app.segmenter = rep_diag, None
blk = np.full(1600, 0.01, dtype=np.float32)
app._on_audio(blk)
app._on_audio(blk.copy())
snap = rep_diag.snapshot()
assert snap["capture_blocks"] == 2 and snap["capture_repeats"] == 1, snap
assert snap["capture_repeat_samples"] == 1600, snap
# stesso buffer ripetuto, ma e' silenzio: non e' un inceppamento del driver
app._repeat_run = 0
app._repeat_warned = False
app._silent_noted = False
sil = np.zeros(1600, dtype=np.float32)
for _ in range(6):
    app._on_audio(sil.copy())
snap = rep_diag.snapshot()
assert snap["capture_repeats"] == 1, snap              # nessun nuovo "ripetuti"
assert snap["capture_silent_repeats"] == 5, snap
assert snap["capture_silent_repeat_samples"] == 1600 * 5, snap
assert app._repeat_warned is False and app._silent_noted is True
msgs = []
while not app.ui_q.empty():
    msgs.append(app.ui_q.get())
assert any(m[0] == "audio_info" and "Nessun audio in riproduzione" in m[1]
           for m in msgs), msgs
assert not any(m[0] == "warn" and "stesso buffer" in m[1] for m in msgs), msgs
# e dopo il silenzio, un buffer ripetuto CON audio avvisa ancora
app._repeat_run = 0
app._silent_noted = False
for _ in range(6):
    app._on_audio(blk.copy())
snap = rep_diag.snapshot()
assert snap["capture_repeats"] == 6 and snap["capture_silent_repeats"] == 5, snap
assert app._repeat_warned is True
msgs = []
while not app.ui_q.empty():
    msgs.append(app.ui_q.get())
assert any(m[0] == "warn" and "stesso buffer con audio" in m[1] for m in msgs), msgs
app.audio_diag, app.segmenter = saved_diag, saved_seg
app._prev_capture = None
app._repeat_run = 0
app._repeat_warned = False
app._silent_noted = False
print("rilevamento blocchi ripetuti: OK (audio vs silenzio)")
app.cfg["save_audio_diag"] = True
app._begin_audio_diag("smoke")
app.audio_diag.add("capture_samples", 16000)
deadline = time.time() + 3
while time.time() < deadline:
    app.update()
    time.sleep(0.05)
app._end_audio_diag()
deadline = time.time() + 3
while time.time() < deadline and app.diag_path and not os.path.exists(app.diag_path):
    time.sleep(0.05)
time.sleep(0.3)
assert app.diag_path and os.path.exists(app.diag_path), app.diag_path
with open(app.diag_path, encoding="utf-8") as fh:
    diag_text = fh.read()
assert "catturati" in diag_text and "diag audio:" in diag_text, diag_text
os.remove(app.diag_path)
app.cfg["save_audio_diag"] = False
print("audio diag file: OK")
print("audio diag: OK", line)
rec_path = os.path.join(os.environ["TEMP"], "noscribe_rec_smoke.ogg")
rec = main.session_audio_mod.OggRecorder(rec_path)
assert rec._stream.codec_context.bit_rate == 128000, rec._stream.codec_context.bit_rate
rec.write(np.zeros(16000, dtype=np.float32))
rec.close()
assert os.path.getsize(rec_path) > 0
os.remove(rec_path)
print("session options: OK")

app.auto_level_var.set(True)
app._on_auto_level_changed()
assert app.cfg["auto_level"] is True
assert "Livella voce attivo" in app.text.get("1.0", "end"), app.text.get("1.0", "end")
app.auto_level_var.set(False)
app._on_auto_level_changed()
assert app.cfg["auto_level"] is False
assert str(app.auto_level_check.cget("state")) == "normal"
app._set_inputs_enabled(False)
assert str(app.auto_level_check.cget("state")) == "disabled"
app._set_inputs_enabled(True)
print("livella voce: casella + cfg OK")

orig_model = app.model_combo.get()
real_model_downloaded = main.engine_mod.model_downloaded
real_model_cache_dir = main.engine_mod.model_cache_dir
main.engine_mod.model_downloaded = lambda name: name in ("small", "tiny")
main.engine_mod.model_cache_dir = lambda name: dl_dir if name in ("small", "tiny") else None
app.model_combo.set("small")
app.cfg["model"] = "small"
app._open_models()
for _ in range(3):
    app.update()
assert app.models_win is not None and app.models_win.winfo_exists()
assert len(app.model_rows) == len(main.MODELS)
print("models:", app.model_rows["small"]["status"].get(),
      "|", app.model_rows["medium"]["status"].get())
assert app.model_rows["small"]["status"].get().startswith("in uso")
assert app.model_rows["medium"]["status"].get().startswith("non installato")
assert app.model_rows["small"]["action"].cget("text") == "In uso"
assert str(app.model_rows["small"]["action"].cget("state")) == "disabled"
assert app.model_rows["medium"]["action"].cget("text") == "Scarica"
app._use_model("tiny")
assert app.model_combo.get() == "tiny" and app.cfg["model"] == "tiny"
assert app.model_rows["tiny"]["status"].get().startswith("in uso")
assert app.model_rows["small"]["action"].cget("text") == "Usa"
app.state = "loading"
app._refresh_model_rows()
assert str(app.model_rows["tiny"]["action"].cget("state")) == "disabled"
assert str(app.model_rows["tiny"]["remove"].cget("state")) == "disabled"
app.state = "idle"
app._refresh_model_rows()
app._close_models()
for _ in range(2):
    app.update()
assert app.models_win is None
main.engine_mod.model_downloaded = real_model_downloaded
main.engine_mod.model_cache_dir = real_model_cache_dir
os.remove(os.path.join(dl_dir, "blob"))
os.rmdir(dl_dir)
print("model manager: OK")

real_decode = main.media_mod.decode_media
real_engine_cls = main.engine_mod.Engine
real_askopen = main.filedialog.askopenfilename
real_askync = main.messagebox.askyesnocancel


class FakeFileEngine:
    def __init__(self, *args, **kwargs):
        pass

    def describe(self):
        return "fake · CPU"

    def transcribe_file(self, audio, **kwargs):
        progress = kwargs.get("progress")
        if progress:
            progress(0.5)

        def gen():
            yield (0.0, 1.0, "Ciao file")
            yield (1.2, 2.4, "Seconda riga")

        return gen(), "it"


class SlowFileEngine(FakeFileEngine):
    def transcribe_file(self, audio, **kwargs):
        stop = kwargs.get("stop")
        deadline = time.time() + 5
        while time.time() < deadline and not (stop and stop.is_set()):
            time.sleep(0.02)
        return [], "it"


main.media_mod.decode_media = lambda path, stop=None: (
    np.zeros(32000, dtype=np.float32), 2.0)
main.engine_mod.Engine = FakeFileEngine
main.engine_mod.model_downloaded = lambda name: True
main.filedialog.askopenfilename = lambda **k: os.path.join(
    os.environ["TEMP"], "fake_file.wav")
app.btn_file.invoke()
deadline = time.time() + 5
while time.time() < deadline and app.state != "idle":
    app.update()
    time.sleep(0.02)
assert app.state == "idle", app.state
assert app.btn_toggle.cget("text") == "Avvia"
assert str(app.btn_file.cget("state")) == "normal"
assert any(text == "Ciao file" for _ts, text, _tr in app.transcript), app.transcript
assert any(c["text"] == "Seconda riga" and c["end"] == 2.4 for c in app.cues), app.cues
file_session = app.session_path
with open(file_session, encoding="utf-8") as fh:
    session_text = fh.read()
print("file transcribe:", session_text.replace("\n", " | "))
assert "Sorgente: File: fake_file.wav" in session_text
assert "00:00  Ciao file" in session_text
assert app.status_var.get().startswith("File trascritto: 2 righe")
os.remove(file_session)

main.engine_mod.Engine = SlowFileEngine
main.messagebox.askyesnocancel = lambda *a, **k: True
app.btn_file.invoke()
deadline = time.time() + 5
while time.time() < deadline and app.state != "file":
    app.update()
    time.sleep(0.02)
assert app.state == "file", app.state
app._toggle()
deadline = time.time() + 5
while time.time() < deadline and app.state != "idle":
    app.update()
    time.sleep(0.02)
print("file cancel:", app.state, "|", app.status_var.get())
assert app.state == "idle"
assert app.status_var.get() == "Trascrizione annullata"
assert app.transcript == []
if app.session_path and os.path.exists(app.session_path):
    os.remove(app.session_path)

main.media_mod.decode_media = real_decode
main.engine_mod.Engine = real_engine_cls
main.engine_mod.model_downloaded = real_model_downloaded
main.filedialog.askopenfilename = real_askopen
main.messagebox.askyesnocancel = real_askync
print("file transcribe: OK")

missing_asked = {}
main.engine_mod.model_downloaded = lambda name: False
main.messagebox.askyesno = lambda title, text, **k: missing_asked.update(
    title=title, text=text) or False
app.device_index = 0
app._start()
assert app.state == "idle"
assert "non è ancora" in missing_asked.get("text", "")
main.engine_mod.model_downloaded = real_model_downloaded
main.messagebox.askyesno = lambda *a, **k: True
print("missing model consent: OK")

info = {
    "version": "9.9.9", "tag": "v9.9.9", "name": "noscribe-live-20990101-0000.zip",
    "url": "http://example.invalid/x.zip", "size": 1000, "notes": "",
}
app._handle_ui_msg(("update_checked", info))
app.update()
assert app.btn_update.winfo_manager() == "pack"
assert "9.9.9" in app.btn_update.cget("text")
assert "9.9.9" in app.status_var.get()
info_seen = {}
real_showinfo = main.messagebox.showinfo
main.messagebox.showinfo = lambda title, text, **k: info_seen.update(text=text)
app.state = "running"
app._start_update()
assert "Ferma la trascrizione" in info_seen.get("text", "")
app.state = "idle"
app._updating = True
main.messagebox.showerror = lambda *a, **k: None
app._handle_ui_msg(("update_error", "errore finto"))
assert str(app.btn_update.cget("state")) == "normal"
assert "non riuscito" in app.status_var.get().lower()
captured = {}
real_popen = main.subprocess.Popen
class FakePopen:
    def __init__(self, args, **kwargs):
        captured["args"] = list(args)
        captured["kwargs"] = kwargs
main.subprocess.Popen = FakePopen
real_after = app.after
app.after = lambda ms, fn=None: None
app._handle_ui_msg(("update_ready", r"C:\app\updates\apply_update.cmd",
                    r"C:\app\updates\staging-1.0.10"))
args = captured["args"]
assert args[0] == "cmd.exe" and args[1] == "/c" and args[2].endswith("apply_update.cmd")
assert args[3] == main.config.BASE_DIR
assert args[4].endswith("staging-1.0.10")
assert args[5] == str(os.getpid()), captured
assert "Riavvio" in app.status_var.get()
main.subprocess.Popen = real_popen
app.after = real_after
app._update_info = None
app.btn_update.pack_forget()
main.messagebox.showinfo = real_showinfo
print("update notice: OK")

q = main.queue.Queue()
app._lag_warned = False
app.backlog_s = 0.0
for i in range(16):
    app._enqueue(q, np.zeros(16000, dtype=np.float32), float(i + 1))
assert abs(app.backlog_s - 16.0) < 0.01
assert q.qsize() == 16
msgs = []
while not app.ui_q.empty():
    msgs.append(app.ui_q.get())
assert any(m[0] == "warn" and "ritardo" in m[1] for m in msgs)
print("backlog: %.1fs, %d chunk, warning OK" % (app.backlog_s, q.qsize()))

# indicatore rosso persistente quando il PC resta indietro
app.state = "running"
app.queue = q
app._pump_ui()
assert "RITARDO" in app.status_var.get(), app.status_var.get()
assert "niente audio scartato" in app.status_var.get()
assert app.status_lbl.cget("style") == "StatusLag.TLabel"
app.backlog_s = 0.0
app._pump_ui()
assert app.status_lbl.cget("style") == "Status.TLabel"
assert "RITARDO" not in app.status_var.get()
app.state = "idle"
app.queue = None
print("ritardo rosso: style e testo OK")
app.backlog_s = 0.0


class FakeLangEngine:
    def __init__(self, result):
        self.result = result
        self.calls = 0
        self.samples = 0

    def detect_language(self, audio):
        self.calls += 1
        self.samples += len(audio)
        return self.result


def lang_msgs(app_obj):
    out = []
    while not app_obj.ui_q.empty():
        out.append(app_obj.ui_q.get())
    return out


def reset_lang(app_obj):
    app_obj._lang_checked = False
    app_obj._lang_buf = []


app.cfg["language"] = "it"
eng_fr = FakeLangEngine(("fr", 0.91))
reset_lang(app)
app._check_spoken_language(eng_fr, np.zeros(32000, dtype=np.float32))
assert eng_fr.calls == 0 and lang_msgs(app) == []          # campione ancora corto
app._check_spoken_language(eng_fr, np.zeros(80000, dtype=np.float32))
warns = lang_msgs(app)
assert eng_fr.calls == 1 and eng_fr.samples == 96000, (eng_fr.calls, eng_fr.samples)
assert any(m[0] == "warn" and "italiano" in m[1] and "francese" in m[1] for m in warns), warns
app._check_spoken_language(eng_fr, np.zeros(160000, dtype=np.float32))
assert eng_fr.calls == 1 and lang_msgs(app) == []          # una sola volta per sessione
print("avviso lingua:", [m[1] for m in warns])

eng_same = FakeLangEngine(("it", 0.95))
reset_lang(app)
app._check_spoken_language(eng_same, np.zeros(160000, dtype=np.float32))
assert eng_same.calls == 1 and lang_msgs(app) == []
eng_low = FakeLangEngine(("ja", 0.31))
reset_lang(app)
app._check_spoken_language(eng_low, np.zeros(160000, dtype=np.float32))
assert eng_low.calls == 1 and lang_msgs(app) == []         # confidenza troppo bassa
app.cfg["language"] = "auto"
eng_auto = FakeLangEngine(("en", 0.99))
reset_lang(app)
app._check_spoken_language(eng_auto, np.zeros(160000, dtype=np.float32))
assert eng_auto.calls == 0 and lang_msgs(app) == []        # con Auto nessun rilevamento
app.cfg["language"] = "it"
eng_other = FakeLangEngine(("zh", 0.9))
reset_lang(app)
app._check_spoken_language(eng_other, np.zeros(160000, dtype=np.float32))
assert any("cinese" in m[1] for m in lang_msgs(app)), "etichetta lingua non mappata"
app.cfg["language"] = "auto"
print("avviso lingua: OK")


class FakeTray:
    def __init__(self, on_show, on_quit, title="noScribe Live"):
        self.on_show = on_show
        self.on_quit = on_quit
        self.started = False
        self.stopped = False
        self.visible = True
        FakeTray.last = self

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True
        self.visible = False


main.tray_mod.available = lambda: True
main.tray_mod.Tray = FakeTray
app.tray_var.set(True)
app._toggle_close_to_tray()
assert app.tray is not None and app.tray.started
assert app.cfg["close_to_tray"] is True
app._on_close()
for _ in range(3):
    app.update()
print("tray: hidden ->", app.wm_state(), "| in_tray:", app._in_tray)
assert app._in_tray and app.wm_state() == "withdrawn"
app.tray.on_show()
deadline = time.time() + 3
while time.time() < deadline and app._in_tray:
    app.update()
    time.sleep(0.02)
print("tray: shown ->", app.wm_state(), "| in_tray:", app._in_tray)
assert not app._in_tray and app.wm_state() == "normal"
tray = app.tray
tray.on_quit()
deadline = time.time() + 3
while time.time() < deadline and app.tray is not None:
    try:
        app.update()
    except main.tk.TclError:
        break
    time.sleep(0.02)
print("tray: quit -> stopped:", tray.stopped)
assert app.tray is None and tray.stopped
cfg = main.config.load()
cfg["close_to_tray"] = False
cfg["segment_seconds"] = 4
cfg["save_session_text"] = False
cfg["save_session_audio"] = False
cfg["save_audio_diag"] = False
cfg["auto_level"] = False
cfg["auto_profile"] = False
cfg["refine_final"] = True
cfg["model"] = orig_model
main.config.save(cfg)
print("UI smoke OK")
