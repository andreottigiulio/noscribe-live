# -*- coding: utf-8 -*-
"""Palloncini d'aiuto: il mouse fermo su un controllo deve spiegare cosa fa.

Si guida una finestra vera con eventi finti: qui quel che conta e' il comportamento
(la pausa prima che compaia, una finestra sola, che sparisca quando il mouse se ne
va o si clicca, che funzioni anche sui controlli bloccati durante una sessione).

Uso: ./runtime/python/python.exe devtest/tooltip_test.py
"""
import atexit
import os
import sys
import time

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models"))

import main  # noqa: E402
import tooltip  # noqa: E402

# nessun test deve lasciare il config dell'utente modificato, nemmeno a meta'
CFG_PATH = os.path.join(ROOT, "config.json")
CFG_BACKUP = open(CFG_PATH, "rb").read() if os.path.exists(CFG_PATH) else None


def _restore_cfg():
    if CFG_BACKUP is not None:
        open(CFG_PATH, "wb").write(CFG_BACKUP)
        print("config.json ripristinato com'era all'ingresso")


atexit.register(_restore_cfg)

main.update_mod.check = lambda current=None: None
main.messagebox.showerror = lambda *a, **k: None
main.messagebox.showwarning = lambda *a, **k: None

app = main.App()
for _ in range(5):
    app.update()
app.update_idletasks()
app.update()


def pump(seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.update()
        time.sleep(0.02)


def enter(widget):
    widget.event_generate("<Enter>")
    app.update()


def leave(widget):
    widget.event_generate("<Leave>")
    app.update()


def tips():
    return list(tooltip._visible)


def shown_text():
    wins = tips()
    assert len(wins) <= 1, "piu' palloncini insieme: %d" % len(wins)
    return wins[0].tip_text if wins else None


# 1) ogni controllo ha il suo testo, e nessun testo e' vuoto o troppo lungo
texts = {}
for widget in app._help_widgets:
    tip = tooltip.tip_for(widget)
    assert tip is not None, "palloncino non agganciato a %r" % widget
    text = tip.text() if callable(tip.text) else tip.text
    assert text and len(text.strip()) > 20, "testo vuoto su %r" % widget
    assert len(text) < 900, "testo troppo lungo (%d): %r" % (len(text), text[:60])
    texts[widget] = text
assert len(app._help_widgets) == len(set(id(w) for w in app._help_widgets)), "duplicati"
assert len(texts) >= 30, "pochi controlli con aiuto: %d" % len(texts)
print("palloncini agganciati:", len(texts))

# 2) copertura: nessun controllo dell'interfaccia resta senza aiuto
missing = [w for w in app._input_widgets if tooltip.tip_for(w) is None]
assert not missing, "controlli senza palloncino: %r" % missing
for extra in (app.btn_toggle, app.btn_copy, app.btn_save, app.btn_clear, app.btn_export,
              app.btn_video, app.btn_refresh, app.status_lbl, app.hint_lbl,
              app.tray_check, app.engine_lbl_widget, app.session_lbl_widget,
              app.on_top_check, app.overlay_check, app.perf_check,
              app.overlay_alpha_scale):
    assert tooltip.tip_for(extra) is not None, "manca il palloncino su %r" % extra
print("copertura: ogni controllo ha il suo aiuto")

# 3) privacy: nessun testo di aiuto puo' portare percorsi o chiavi
for widget, text in texts.items():
    assert "Users" not in text and "labor" not in text, "percorso nel testo: %r" % text[:60]
    assert ":fx" not in text and "auth_key" not in text, "chiave nel testo: %r" % text[:60]
print("testi puliti: nessun percorso e nessuna chiave")

# 4) ci vuole un attimo: il palloncino non scatta addosso al puntatore
leave(app.refine_check)
enter(app.refine_check)
pump(0.15)
assert shown_text() is None, "palloncino immediato"
pump(tooltip.DELAY_MS / 1000.0 + 0.25)
assert shown_text() == texts[app.refine_check], shown_text()
win = tips()[0]
assert win.winfo_viewable(), "il palloncino non e' visibile"
print("ritardo %d ms, poi compare:" % tooltip.DELAY_MS, win.tip_text.split(".")[0][:50], "…")

# 5) resta dentro lo schermo
x, y = win.winfo_rootx(), win.winfo_rooty()
assert 0 <= x and x + win.winfo_width() <= app.winfo_screenwidth(), "palloncino fuori dallo schermo"
assert 0 <= y and y + win.winfo_height() <= app.winfo_screenheight(), "palloncino sotto il bordo"
print("posizione dentro lo schermo: %d,%d %dx%d" % (x, y, win.winfo_width(), win.winfo_height()))

# 6) il mouse si allontana: sparisce
leave(app.refine_check)
app.update()
assert tips() == [], "il palloncino resta dopo il Leave"
print("Leave -> palloncino chiuso")

# 7) passarci davanti di corsa non apre niente
enter(app.refine_check)
pump(0.1)
leave(app.refine_check)
pump(tooltip.DELAY_MS / 1000.0 + 0.4)
assert tips() == [], "palloncino comparso dopo un passaggio veloce"
print("passaggio veloce: nessun palloncino")

# 8) un clic lo chiude (non deve restare sopra a cio' che il click apre)
#     su status_lbl: un'etichetta, quindi il click non innesca comandi né dropdown
enter(app.status_lbl)
pump(tooltip.DELAY_MS / 1000.0 + 0.25)
assert shown_text() == texts[app.status_lbl]
app.status_lbl.event_generate("<ButtonPress-1>")
app.update()
assert tips() == [], "il palloncino resta dopo il click"
print("click -> palloncino chiuso")

# 9) uno solo alla volta: il secondo sostituisce il primo
enter(app.refine_check)
pump(tooltip.DELAY_MS / 1000.0 + 0.25)
first = shown_text()
enter(app.auto_profile_check)
pump(tooltip.DELAY_MS / 1000.0 + 0.25)
assert len(tips()) == 1, "due palloncini insieme"
assert shown_text() == texts[app.auto_profile_check], shown_text()
assert first != shown_text()
leave(app.auto_profile_check)
print("uno solo alla volta: il secondo ha sostituito il primo")

# 10) testo dinamico: Avvia e Ferma spiegano cose diverse
leave(app.btn_toggle)
enter(app.btn_toggle)
pump(tooltip.DELAY_MS / 1000.0 + 0.25)
idle_text = shown_text()
assert "Avvia" in idle_text, idle_text
app.state = "running"
leave(app.btn_toggle)
enter(app.btn_toggle)
pump(tooltip.DELAY_MS / 1000.0 + 0.25)
run_text = shown_text()
assert "Ferma" in run_text and run_text != idle_text, run_text
app.state = "idle"
leave(app.btn_toggle)
print("testo dinamico su Avvia/Ferma: OK")

# 11) funziona anche sui controlli bloccati durante una sessione (e' li' che serve)
app._set_inputs_enabled(False)
enter(app.seg_combo)
pump(tooltip.DELAY_MS / 1000.0 + 0.25)
assert shown_text() == texts[app.seg_combo], "niente palloncino su un controllo bloccato"
leave(app.seg_combo)
app._set_inputs_enabled(True)
print("palloncini attivi anche sui controlli bloccati (sessione in corso)")

# 12) il palloncino dell'avviso colorato spiega la barra di stato
enter(app.status_lbl)
pump(tooltip.DELAY_MS / 1000.0 + 0.25)
assert "Resoconto" in shown_text() and "RITARDO" in shown_text(), shown_text()
leave(app.status_lbl)
print("la barra di stato ha il suo aiuto (avvisi ambra + RITARDO)")

# 13) un palloncino aperto non ferma il battito dell'interfaccia
enter(app.model_combo)
pump(tooltip.DELAY_MS / 1000.0 + 0.2)
ticks = 0
real_after = app.after

def counted(delay, func):
    global ticks
    ticks += 1
    return real_after(delay, func)

app.after = counted
app._pump_ui()
pump(0.5)
app.after = real_after
assert ticks >= 4, "il battito si e' fermato con un palloncino aperto: %d" % ticks
assert len(tips()) == 1
print("battito vivo con il palloncino aperto:", ticks, "giri")

# 14) nessuna finestra orfana: hide_all pulisce e i figli tornano al numero di prima
leave(app.model_combo)
baseline = len(app.winfo_children())
enter(app.btn_export)
pump(tooltip.DELAY_MS / 1000.0 + 0.25)
assert len(app.winfo_children()) == baseline + 1, "il palloncino non e' una finestra figlia"
tooltip.hide_all()
app.update()
assert tips() == [] and len(app.winfo_children()) == baseline, "finestre di palloncino rimaste"
print("hide_all: nessuna finestra orfana")

# 15) l'uscita dell'app chiude i palloncini (li chiama per nome)
import inspect  # noqa: E402
src = inspect.getsource(main.App._quit)
assert "tooltip_mod.hide_all()" in src, "_quit non chiude i palloncini"
assert "after_cancel(self._pump_after)" in src, "_quit non ferma il battito"
print("uscita: palloncini chiusi e battito fermato")

app.destroy()
print("tooltip OK")
