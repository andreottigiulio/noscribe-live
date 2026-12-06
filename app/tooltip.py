# -*- coding: utf-8 -*-
"""Palloncini d'aiuto: il mouse fermo su un controllo dice cosa fa.

Nessuna dipendenza esterna: una Toplevel senza bordi accanto al puntatore, che
compare dopo un attimo di pausa e sparisce appena il mouse si allontana o si
clicca. Il testo puo' anche essere una funzione, cosi' un controllo che cambia
stato (Avvia/Ferma, Scarica/Rimuovi) spiega sempre quello che fa adesso.
"""
import tkinter as tk

DELAY_MS = 420
_OFFSET_X = 14
_OFFSET_Y = 22
_WRAP = 340
_BG = "#fffbe6"
_BORDER = "#d0b054"

_visible = []   # le finestre di palloncino aperte adesso (una sola alla volta)
_tips = {}      # controllo -> palloncino agganciato


def _place(widget, win):
    """Accanto al puntatore, restando dentro lo schermo."""
    win.update_idletasks()
    screen_w = widget.winfo_screenwidth()
    screen_h = widget.winfo_screenheight()
    width = win.winfo_reqwidth()
    height = win.winfo_reqheight()
    x = widget.winfo_pointerx() + _OFFSET_X
    y = widget.winfo_pointery() + _OFFSET_Y
    if x + width > screen_w - 8:
        x = max(8, screen_w - width - 8)
    if y + height > screen_h - 8:
        y = max(8, widget.winfo_pointery() - height - _OFFSET_Y)
    win.geometry("+%d+%d" % (x, y))


class ToolTip:
    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self._after = None
        self._win = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._dismiss, add="+")
        widget.bind("<ButtonPress>", self._dismiss, add="+")
        widget.bind("<MouseWheel>", self._dismiss, add="+")
        widget.bind("<Button-4>", self._dismiss, add="+")
        widget.bind("<Button-5>", self._dismiss, add="+")

    def _schedule(self, _event=None):
        self._dismiss()
        try:
            self._after = self.widget.after(DELAY_MS, self._show)
        except tk.TclError:
            pass

    def _dismiss(self, _event=None):
        if self._after is not None:
            try:
                self.widget.after_cancel(self._after)
            except tk.TclError:
                pass
            self._after = None
        self._hide()

    def _hide(self):
        if self._win is None:
            return
        win, self._win = self._win, None
        if win in _visible:
            _visible.remove(win)
        try:
            win.destroy()
        except tk.TclError:
            pass

    def _show(self):
        self._after = None
        if self._win is not None:
            return
        for other in list(_visible):
            try:
                other.destroy()
            except tk.TclError:
                pass
        del _visible[:]
        text = self.text() if callable(self.text) else self.text
        if not text:
            return
        win = tk.Toplevel(self.widget.winfo_toplevel())
        win.wm_overrideredirect(True)
        win.wm_geometry("+0+0")
        win.attributes("-topmost", True)
        frame = tk.Frame(win, bg=_BORDER, bd=1)
        frame.pack()
        label = tk.Label(frame, text=text, justify="left", anchor="w", bg=_BG, fg="#3c4043",
                         font=("Segoe UI", 9), padx=8, pady=6, wraplength=_WRAP)
        label.pack()
        # tenerli dietro a mano serve ai test (e a chi vuole rileggere il testo
        # della finestra aperta senza cercarlo nel widget)
        win.tip_text = text
        win.tip_label = label
        _place(self.widget, win)
        win.deiconify()
        self._win = win
        _visible.append(win)


def attach(widget, text):
    """Aggancia il palloncino a un controllo."""
    tip = ToolTip(widget, text)
    _tips[widget] = tip
    return tip


def tip_for(widget):
    """Il palloncino agganciato a un controllo (None se non c'e')."""
    return _tips.get(widget)


def hide_all():
    """Da chiamare prima di chiudere la finestra: una Toplevel orfana resterebbe
    visibile come rettangolino grigio."""
    for win in list(_visible):
        try:
            win.destroy()
        except tk.TclError:
            pass
    del _visible[:]
