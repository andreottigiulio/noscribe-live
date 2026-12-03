"""Isolamento della voce con MDX-Net (UVR-MDX-NET-Voc_FT) via onnxruntime.

Algoritmo identico a UVR (separate.py, demix con overlap 0): STFT/ISTFT numpy
equivalenti a torch.stft/istft (hann periodico, center=True), finestre da
CHUNK campioni a 44,1 kHz con passo STEP, media delle zone di cucitura tra
finestre adiacenti, compensazione 1.021 e azzeramento dei primi 3 bin.
Streaming: ingresso/uscita a 16 kHz mono; in uscita antialias FIR prima del
decampamento (il sibilo/immagini sopra 8 kHz piegherebbe nella banda voce).
"""
import hashlib
import logging
import os
import time

import numpy as np

import download as download_mod

try:
    import onnxruntime as ort
except ImportError:
    ort = None

SAMPLE_RATE = 16000
SR_MODEL = 44100
N_FFT = 7680
HOP = 1024
DIM_F = 3072
DIM_T = 256
N_BINS = N_FFT // 2 + 1
CHUNK = HOP * (DIM_T - 1)   # 261120 campioni (~5,92 s a 44,1 kHz)
TRIM = N_FFT // 2
STEP = CHUNK - N_FFT        # campioni emessi per finestra
COMPENSATE = 1.021

MODEL_URL = ("https://huggingface.co/aaatmy/uvr-mdx-net-onnx/resolve/main/"
             "UVR-MDX-NET-Voc_FT.onnx")
MODEL_SHA256 = "534b2070fcc7df514b13ef660dc8cbb328679c2374d04354a5c42bb14ecce111"
MODEL_BYTES = 66762490
MODEL_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                          "models", "mdx", "UVR-MDX-NET-Voc_FT.onnx")

log = logging.getLogger("voice_isolator")


def model_present(path=MODEL_PATH):
    return os.path.isfile(path) and os.path.getsize(path) == MODEL_BYTES


def ensure_model(path=MODEL_PATH, progress=None):
    """Scarica il modello se assente, con verifica SHA256. progress(done, total)."""
    if model_present(path):
        return path
    tmp = path + ".part"
    log.info("scarico modello MDX-Net: %s", MODEL_URL)
    download_mod.download(MODEL_URL, tmp, progress)
    h = hashlib.sha256()
    with open(tmp, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    if h.hexdigest() != MODEL_SHA256:
        os.remove(tmp)
        raise RuntimeError("SHA256 del modello MDX-Net non corrisponde")
    os.replace(tmp, path)
    log.info("modello MDX-Net pronto (%d byte)", os.path.getsize(path))
    return path


def _hann_periodic(n):
    return np.hanning(n + 1)[:-1].astype(np.float32)


def _stft(x, window):
    """x (2, T) -> (4, DIM_F, n_frames) nel ordine torch [L.re, L.im, R.re, R.im]."""
    xp = np.pad(x, ((0, 0), (TRIM, TRIM)))
    n_frames = 1 + (xp.shape[1] - N_FFT) // HOP
    frames = np.lib.stride_tricks.sliding_window_view(
        xp, N_FFT, axis=1)[:, :n_frames * HOP:HOP]
    spec = np.fft.rfft(frames * window, axis=-1)  # (2, n_frames, N_BINS)
    sp = spec.transpose(0, 2, 1)                  # (2, N_BINS, n_frames)
    out = np.stack([sp[0].real, sp[0].imag, sp[1].real, sp[1].imag])
    return np.ascontiguousarray(out[:, :DIM_F, :], dtype=np.float32)


def _istft(x, window):
    """(4, DIM_F, n_frames) -> (2, CHUNK). Equivalente a torch.istft(center=True)."""
    n_frames = x.shape[2]
    full = np.zeros((2, N_BINS, n_frames), dtype=np.complex64)
    xr = x.reshape(2, 2, x.shape[1], n_frames)  # [canale][re/im]
    full[:, :x.shape[1], :] = xr[:, 0] + 1j * xr[:, 1]
    frames = np.fft.irfft(full, n=N_FFT, axis=1).transpose(0, 2, 1)  # (2, n_frames, N_FFT)
    n_frames = frames.shape[1]
    out_len = HOP * (n_frames - 1) + N_FFT
    y = np.zeros((2, out_len), dtype=np.float32)
    env = np.zeros(out_len, dtype=np.float32)
    for t in range(n_frames):
        y[:, t * HOP:t * HOP + N_FFT] += frames[:, t] * window
        env[t * HOP:t * HOP + N_FFT] += window * window
    y /= np.maximum(env, 1e-11)
    return y[:, TRIM:TRIM + CHUNK]


def _fir_taps(n=511, cutoff=7600.0, sr=SR_MODEL):
    t = np.arange(n) - (n - 1) / 2
    h = 2 * cutoff / sr * np.sinc(2 * cutoff / sr * t)
    return (h * np.hanning(n)).astype(np.float32)


_TAPS = _fir_taps()

_SESSIONS = {}


def _get_session(model_path):
    """Una sola sessione per modello: il peso in memoria e' condiviso."""
    if model_path not in _SESSIONS:
        opts = ort.SessionOptions()
        providers = ["CPUExecutionProvider"]
        if "CUDAExecutionProvider" in ort.get_available_providers():
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        _SESSIONS[model_path] = ort.InferenceSession(
            model_path, sess_options=opts, providers=providers)
    return _SESSIONS[model_path]


class VoiceIsolator:
    """Separatore streaming: process(mono 16k) -> voce mono 16k, senza perdita."""

    def __init__(self, model_path=MODEL_PATH):
        if ort is None:
            raise RuntimeError("onnxruntime non disponibile")
        self.sess = _get_session(model_path)
        self.window = _hann_periodic(N_FFT)
        # resample ingresso 16k -> 44,1k (lineare, banda gia' limitata a 8 kHz)
        self._in_buf = np.zeros(0, dtype=np.float32)
        self._in_base = 0
        self._in_j = 0
        # finestre modello
        self._mix = np.zeros((2, TRIM), dtype=np.float32)  # pad iniziale come UVR
        self._win_start = 0   # posizione mixture del primo campione di _mix
        self._tail = None     # contributo della finestra precedente alla cucitura
        self._real_end = TRIM  # posizione mixture dopo l'ultimo campione reale
        # resample uscita 44,1k -> 16k (FIR antialias + lineare)
        self._fir_state = np.zeros(len(_TAPS) - 1, dtype=np.float32)
        self._ds_buf = np.zeros(0, dtype=np.float32)
        self._ds_base = 0
        self._ds_j = 0
        self.processed_s = 0.0
        self.elapsed_s = 0.0

    def rtf(self):
        if self.processed_s > 0:
            return self.elapsed_s / self.processed_s
        return 0.0

    def _upsample(self, x):
        self._in_buf = np.concatenate([self._in_buf, x]) if self._in_buf.size else x
        limit = self._in_base + len(self._in_buf) - 2
        n_out = max(0, int(limit * SR_MODEL / SAMPLE_RATE) - self._in_j)
        if n_out <= 0:
            return np.zeros(0, dtype=np.float32)
        j = np.arange(self._in_j, self._in_j + n_out, dtype=np.int64)
        p = j * SAMPLE_RATE / SR_MODEL
        i = p.astype(np.int64) - self._in_base
        frac = p - np.floor(p)
        out = self._in_buf[i] * (1 - frac) + self._in_buf[i + 1] * frac
        self._in_j += n_out
        keep = int(self._in_j * SAMPLE_RATE / SR_MODEL)
        self._in_buf = self._in_buf[keep - self._in_base:]
        self._in_base = keep
        return out.astype(np.float32)

    def _run_window(self, win):
        spek = _stft(win, self.window)
        spek[:, :3, :] = 0  # come UVR: primi 3 bin azzerati prima del modello
        pred = self.sess.run(None, {"input": spek[None, ...]})[0][0]
        return _istft(pred, self.window)

    def _emit(self, pred):
        # cucitura: la zona di sovrapposizione (N_FFT) fa la media con la
        # finestra precedente, il corpo fino a STEP si emette intero
        if self._tail is None:
            self._tail = pred[:, STEP:CHUNK].copy()
            return pred[:, TRIM:STEP]
        seam = (self._tail + pred[:, :N_FFT]) * 0.5
        self._tail = pred[:, STEP:CHUNK].copy()
        return np.concatenate([seam, pred[:, N_FFT:STEP]], axis=1)

    def _downsample(self, e):
        if not len(e):
            return np.zeros(0, dtype=np.float32)
        x = np.concatenate([self._fir_state, e])
        y = np.lib.stride_tricks.sliding_window_view(x, len(_TAPS)) @ _TAPS[::-1]
        self._fir_state = x[len(e):]
        self._ds_buf = np.concatenate([self._ds_buf, y]) if self._ds_buf.size else y
        limit = self._ds_base + len(self._ds_buf) - 2
        n_out = max(0, int(limit * SAMPLE_RATE / SR_MODEL) - self._ds_j)
        if n_out <= 0:
            return np.zeros(0, dtype=np.float32)
        j = np.arange(self._ds_j, self._ds_j + n_out, dtype=np.int64)
        p = j * SR_MODEL / SAMPLE_RATE
        i = p.astype(np.int64) - self._ds_base
        frac = p - np.floor(p)
        out = self._ds_buf[i] * (1 - frac) + self._ds_buf[i + 1] * frac
        self._ds_j += n_out
        keep = int(self._ds_j * SR_MODEL / SAMPLE_RATE)
        self._ds_buf = self._ds_buf[keep - self._ds_base:]
        self._ds_base = keep
        return out.astype(np.float32)

    def process(self, x16):
        """Accetta mono 16k, restituisce la voce (mono 16k) pronta finora."""
        t0 = time.perf_counter()
        up = self._upsample(np.asarray(x16, dtype=np.float32))
        if len(up):
            self._mix = np.concatenate([self._mix, np.stack([up, up])], axis=1)
            self._real_end += len(up)
        out44 = []
        while self._mix.shape[1] >= CHUNK:
            pred = self._run_window(self._mix[:, :CHUNK])
            out44.append(self._emit(pred))
            self._mix = self._mix[:, STEP:]
            self._win_start += STEP
        if out44:
            out = np.concatenate(out44, axis=1)
            res = self._downsample(np.ascontiguousarray(out.mean(axis=0)))
        else:
            res = np.zeros(0, dtype=np.float32)
        self.processed_s += len(x16) / SAMPLE_RATE
        self.elapsed_s += time.perf_counter() - t0
        return res

    def flush(self):
        """Fine flusso: completa l'ultima finestra con zeri e scarica il resto."""
        end = self._real_end - self._win_start  # audio reale in coordinate out
        if end <= 0:
            return np.zeros(0, dtype=np.float32)
        pad = CHUNK - self._mix.shape[1]
        if pad > 0:
            self._mix = np.concatenate(
                [self._mix, np.zeros((2, pad), dtype=np.float32)], axis=1)
        pred = self._run_window(self._mix)
        if self._tail is not None:
            parts = [(self._tail + pred[:, :N_FFT]) * 0.5]
            if end > N_FFT:
                parts.append(pred[:, N_FFT:end])
        else:
            parts = [pred[:, TRIM:end]]  # nessuna finestra prima: salta il pad
        out = np.concatenate(parts, axis=1)
        if out.shape[1] > end:
            out = out[:, :end]  # taglia oltre l'ultimo campione reale
        self._mix = np.zeros((2, TRIM), dtype=np.float32)
        self._win_start = 0
        self._tail = None
        self._real_end = TRIM
        return self._downsample(np.ascontiguousarray(out.mean(axis=0)))
