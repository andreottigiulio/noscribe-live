import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app")))
os.environ.setdefault("HF_HOME", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "models")))

import main

app = main.App()
app.withdraw()
for _ in range(5):
    app.update()

print("devices:", len(app.devices), "| selected:", app.device_index)
print("compute:", app.compute_var.get(), "| cuda:", app.cuda_count, "| gpu_info:", app.gpu_info_var.get())
print("model:", app.model_combo.get(), "| lang:", app.lang_combo.get())
print("status:", app.status_var.get())
print("engine:", app.engine_lbl.get())
print("hint:", app.hint_var.get())
print("start button:", app.btn_toggle.cget("text"), app.btn_toggle.cget("state"))
app.destroy()
print("UI smoke OK")
