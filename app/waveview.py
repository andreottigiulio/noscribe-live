"""Forma d'onda dei punti della filiera, per il pannello Prestazioni.

Serve a *vedere* cosa fa ogni modulo: l'ingresso, la voce dopo l'isolamento
(cosi' si nota la musica che resta sotto) e l'audio che arriva davvero al
motore, gia' livellato.

L'asse orizzontale e' il tempo reale, non i campioni: quando un modulo e' in
pausa (isolamento a finestre, silence gate) la sua corsia resta vuota e la
traccia scorre verso sinistra, come in un registratore.

Nessuna dipendenza nuova: numpy per i valori, Canvas per il disegno. I dati si
accumulano solo quando il pannello e' aperto (fuori, il chiamante non chiama
proprio): qualche microsecondo per blocco audio.
"""
import collections
import math
import threading
import time

import numpy as np
import tkinter as tk

from meters import BG, OFF, RED

# le corsie del pannello, nell'ordine in cui vengono mostrate: l'ultima e' gia'
# il segnale dopo la Livella voce, quindi una corsia per il livellatore sarebbe
# una copia di quella che il motore sente davvero
LANES = ("cattura", "isola", "motore")
LABELS = {
    "cattura": "Ingresso",
    "isola": "Isola voce",
    "motore": "Al motore",
}
# colori per distinguere i punti della filiera, non il livello
COLORS = {
    "cattura": "#94a3b8",
    "isola": "#38bdf8",
    "motore": "#22c55e",
}

WINDOW_S = 8.0       # secondi visibili: basta per vedere una frase
BUCKET_S = 0.1       # una barra ogni 100 ms (il blocco tipico della cattura)
RATE = 16000.0       # tutti i punti della filiera lavorano a 16 kHz


class WaveTap:
    """Raccoglie min/max/RMS per barra; thread-safe, anello limitato.

    I blocchi piu' corti della barra vengono uniti (min/max esatti, RMS media
    pesata delle potenze) e quelli piu' lunghi spezzati, cosi' la somma delle
    durate a schermo e' sempre il tempo di audio passato di li'.
    """

    def __init__(self, window_s=WINDOW_S, bucket_s=BUCKET_S, lanes=LANES,
                 rate=RATE, clock=time.monotonic):
        self._lock = threading.Lock()
        self.bucket_s = float(bucket_s)
        self.window_s = float(window_s)
        self.rate = float(rate)
        self._clock = clock
        self._lanes = tuple(lanes)
        self._cap = max(4, int(round(self.window_s / self.bucket_s)) + 4)
        self._data = {lane: collections.deque(maxlen=self._cap)
                      for lane in self._lanes}
        self._open = dict.fromkeys(self._lanes)   # barra in riempimento

    def add(self, lane, samples, rate=None):
        """samples: ndarray in -1..1 (int16 viene scalata qui)."""
        if lane not in self._data or samples is None:
            return
        raw = np.asarray(samples)
        arr = raw.astype(np.float32, copy=False).reshape(-1)
        if np.issubdtype(raw.dtype, np.integer):
            arr = arr / 32768.0
        n = int(arr.size)
        if n == 0:
            return
        rate = self.rate if rate is None else float(rate)
        spc = max(1, int(round(self.bucket_s * rate)))
        now = self._clock()
        head = 0
        with self._lock:
            while head < n:
                part = arr[head:head + spc]
                head += int(part.size)
                # l'ultimo campione del blocco e' arrivato "adesso": a ritroso
                # ogni barra prende il suo posto reale nel tempo, cosi' una
                # finestra da 5 s dell'isolamento non si accartoccia sul bordo
                end = now - (n - head) / rate
                acc = self._open[lane]
                if acc is None:
                    acc = [0.0, 0.0, 0.0, 0, 0.0, end]
                    self._open[lane] = acc
                acc[0] = min(acc[0], float(part.min()))
                acc[1] = max(acc[1], float(part.max()))
                acc[2] += float(np.square(part, dtype=np.float64).sum())
                acc[3] += int(part.size)
                acc[4] += part.size / rate
                acc[5] = end
                if acc[3] >= spc:
                    self._data[lane].append(
                        (acc[0], acc[1], math.sqrt(acc[2] / acc[3]), acc[4],
                         acc[5]))
                    self._open[lane] = None

    def snapshot(self, now=None):
        """{corsia: [(min, max, rms, durata, fine), ...]} con le sole barre ancora in vista."""
        now = self._clock() if now is None else now
        with self._lock:
            return {lane: [b for b in self._data[lane]
                           if b[4] > now - self.window_s]
                    for lane in self._lanes}


def lane_text(buckets):
    """Riga a destra della corsia: livello medio, picco, avviso clipping."""
    total = sum(b[3] for b in buckets or ())
    if not total:
        return "—"
    rms = math.sqrt(sum(b[2] ** 2 * b[3] for b in buckets) / total)
    peak = max(max(abs(b[0]), abs(b[1])) for b in buckets)
    db = 20.0 * math.log10(rms) if rms > 1e-9 else -90.0
    text = "rms %5.1f dB  picco %.2f" % (db, peak)
    if peak >= 0.99:
        text += "  CLIPPING"
    return text


class WaveLane(tk.Canvas):
    """Inviluppo min/max su asse temporale: destra = adesso, sinistra = -8 s.

    Nome della corsia e numeri stanno dentro il Canvas, cosi' la riga occupa la
    larghezza del pannello senza spostare le colonne degli indicatori. Un solo
    poligono per ridisegno: costa pochi item. Le tacche rosse in alto e in basso
    segnalano il clipping, li' il campione tocca il fondo della scala.
    """

    def __init__(self, master, lane="cattura", width=460, height=44,
                 window_s=WINDOW_S, clock=time.monotonic):
        super().__init__(master, width=width, height=height, bg=BG,
                         highlightthickness=0, bd=0)
        self.lane = lane
        self.color = COLORS.get(lane, "#38bdf8")
        self.window_s = float(window_s)
        self._clock = clock
        self._mid = height / 2.0
        self._half = height / 2.0 - 3.0
        # griglia fissa: centro, meta' scala, tacche di ogni secondo
        self.create_line(0, self._mid, width, self._mid, fill="#39424f")
        for frac in (0.5, 1.0):
            for sign in (1, -1):
                self.create_line(0, self._mid - sign * self._half * frac,
                                 width, self._mid - sign * self._half * frac,
                                 fill=OFF)
        px_s = width / self.window_s
        for sec in range(1, int(self.window_s)):
            self.create_line(width - sec * px_s, height - 5,
                             width - sec * px_s, height, fill="#39424f")
        self.create_line(width - 1, 1, width - 1, height - 1, fill="#39424f")
        # nome e numeri stanno su un riquadro scuro: sull'onda piena altrimenti
        # non si leggono
        self._name = self.create_text(5, 5, anchor="nw", fill=self.color,
                                      font=("Segoe UI", 8, "bold"),
                                      text=LABELS.get(lane, lane), tags="label")
        self._name_bg = self._backdrop(self._name)
        self._readout = self.create_text(width - 5, 5, anchor="ne",
                                         fill="#cbd5e1", font=("Consolas", 8),
                                         text="—", tags="label")
        self._readout_bg = self._backdrop(self._readout)
        self._labels_on_top()

    def _backdrop(self, text_item):
        x0, y0, x1, y1 = self.bbox(text_item)
        return self.create_rectangle(x0 - 3, y0 - 2, x1 + 3, y1 + 2, fill=BG,
                                     outline="", tags="label")

    def _labels_on_top(self):
        """Riquadro dietro le scritte, e le scritte sopra l'onda."""
        for text_item, bg in ((self._name, self._name_bg),
                              (self._readout, self._readout_bg)):
            x0, y0, x1, y1 = self.bbox(text_item)
            self.coords(bg, x0 - 3, y0 - 2, x1 + 3, y1 + 2)
        # lo stacking: prima i riquadri, poi i testi
        for item in (self._name_bg, self._readout_bg, self._name, self._readout):
            self.tag_raise(item)

    def readout(self):
        return self.itemcget(self._readout, "text")

    def draw(self, buckets, now=None):
        """Disegna le barre della corsia; ritorna quante sono in clipping."""
        self.delete("trace")
        now = self._clock() if now is None else now
        visible = [b for b in (buckets or ()) if b[4] > now - self.window_s]
        self.itemconfigure(self._readout, text=lane_text(visible))
        w = float(int(self.cget("width")))
        px_s = w / self.window_s
        left = now - self.window_s
        clipped = 0
        top = []
        bottom = []
        for lo, hi, _rms, dur, end in visible:
            x1 = min(w, (end - left) * px_s)
            if x1 <= 0:
                continue
            x0 = max(0.0, (end - dur - left) * px_s)
            if hi >= 0.99 or lo <= -0.99:
                clipped += 1
                self.create_rectangle(x0, 0, x1, 2, fill=RED, outline="",
                                      tags="trace")
                self.create_rectangle(x0, 2 * self._mid + 1, x1,
                                      2 * self._mid + 3, fill=RED, outline="",
                                      tags="trace")
            top += [(x0, self._y(hi)), (x1, self._y(hi))]
            bottom += [(x1, self._y(lo)), (x0, self._y(lo))]
        if top:
            self.create_polygon(*(c for pair in (top + bottom) for c in pair),
                                fill=self.color, outline="", tags="trace")
        self._labels_on_top()
        return clipped

    def _y(self, value):
        return self._mid - max(-1.0, min(1.0, value)) * self._half
