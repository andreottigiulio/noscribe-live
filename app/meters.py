"""Indicatori a segmenti stile VU-meter (verde/ambra/rosso) per Tkinter.

Nessuna dipendenza: solo Canvas. Il pannello Prestazioni li usa per CPU, RAM,
GPU e VRAM, e per ogni modulo della pipeline.
"""
import tkinter as tk

BG = "#12161d"
OFF = "#262d38"
GREEN = "#22c55e"
AMBER = "#f59e0b"
RED = "#ef4444"

# zone come nei VU hardware: fino a ~metta' verde, poi ambra, in cima rosso
ZONES = ((0.62, GREEN), (0.85, AMBER), (1.01, RED))


def zone_color(frac):
    for limit, color in ZONES:
        if frac < limit:
            return color
    return RED


class SegmentMeter(tk.Canvas):
    """Barra a segmenti inclinati: set(0..1) accende i segmenti fino al valore.

    Il numero si mette fuori, in un Label: dentro la barra coprirebbe i
    segmenti accesi, che sono l'unica informazione che interessa.
    """

    def __init__(self, master, segments=20, width=196, height=16, slant=4):
        super().__init__(master, width=width, height=height, bg=BG,
                         highlightthickness=0, bd=0)
        self.segments = max(4, int(segments))
        self._value = None
        self._items = []
        gap = 2
        usable = width - 2
        seg_w = max(2, int((usable - gap * (self.segments - 1)) / self.segments))
        x = 1
        y_top, y_bot = 2, height - 2
        for i in range(self.segments):
            frac = (i + 1) / float(self.segments)
            pts = (x + slant, y_top, x + seg_w + slant, y_top,
                   x + seg_w, y_bot, x, y_bot)
            self._items.append(
                (self.create_polygon(pts, fill=OFF, outline=""), frac))
            x += seg_w + gap
        self.configure(width=x + 1)
        self.set(0.0)

    def set(self, value):
        value = 0.0 if value is None else max(0.0, min(1.0, float(value)))
        if value == self._value:
            return
        self._value = value
        for item, frac in self._items:
            # il segmento si accende quando il valore lo raggiunge; il colore
            # dipende dalla posizione sulla scala, come un VU vero
            self.itemconfigure(item, fill=zone_color(frac - 1e-6)
                               if value >= frac else OFF)
