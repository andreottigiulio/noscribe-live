import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app")))
os.environ.setdefault("HF_HOME", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models")))

import main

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
app.mode_combo.current(0)
app._on_source_mode_selected()
for _ in range(3):
    app.update()
print("compute:", app.compute_var.get(), "| cuda:", app.cuda_count, "| gpu_info:", app.gpu_info_var.get())
print("model:", app.model_combo.get(), "| lang:", app.lang_combo.get())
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
app.overlay.geometry("500x150+200+300")
deadline = time.time() + 3
while time.time() < deadline and app._overlay_geo_after is not None:
    app.update()
    time.sleep(0.02)
print("overlay geometry:", app.cfg.get("overlay_geometry"), "| alpha:", app.cfg["overlay_alpha"])
assert app.cfg["overlay_geometry"]
app._close_overlay()
assert app.overlay is None and app.cfg["overlay_enabled"] is False

app.stats_var.set(True)
app._toggle_stats()
for _ in range(3):
    app.update()
assert app.stats_win is not None and app.stats_win.winfo_exists()
assert app.cfg["stats_enabled"] is True
check_deadline = time.time() + 2
while time.time() < check_deadline and app.stats_vars["cpu"].get() == "—":
    app.update()
    time.sleep(0.02)
print("stats:", {k: v.get() for k, v in app.stats_vars.items()})
assert app.stats_vars["cpu"].get() != "—"
assert "GB" in app.stats_vars["ram"].get()
assert app.stats_vars["gpu"].get()
app._close_stats()
assert app.stats_win is None and app.cfg["stats_enabled"] is False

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
os.remove(os.path.join(dl_dir, "blob"))
os.rmdir(dl_dir)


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
main.config.save(cfg)
print("UI smoke OK")
