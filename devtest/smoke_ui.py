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

app.destroy()
print("UI smoke OK")
