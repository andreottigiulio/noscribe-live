import logging
import os
import threading
import warnings

import numpy as np
import sounddevice as sd

log = logging.getLogger("audio")

SAMPLE_RATE = 16000
BLOCK = 1600  # 100 ms

_discontinuities = 0
_discontinuities_lock = threading.Lock()
_showwarning_default = warnings.showwarning


def capture_losses():
    """Perdite segnalate dal driver: data discontinuity WASAPI + overflow di ingresso."""
    with _discontinuities_lock:
        return _discontinuities


def _note_loss(reason):
    global _discontinuities
    with _discontinuities_lock:
        _discontinuities += 1
        count = _discontinuities
    if count <= 3 or count % 20 == 0:
        log.warning("%s (#%d): campioni persi", reason, count)


def _showwarning(message, category, filename, lineno, file=None, line=None):
    text = str(message)
    if "discontinuity" in text.lower():
        _note_loss("loopback: data discontinuity dal driver")
        return
    if file is None:
        logging.getLogger("py.warnings").warning("%s:%s: %s", filename, lineno, text)
    else:
        _showwarning_default(message, category, filename, lineno, file, line)


warnings.showwarning = _showwarning


VIRTUAL_HINTS = (
    "cable output",
    "vb-audio",
    "voicemeeter",
    "virtual",
    "stereo mix",
    "loopback",
    "mix",
)


def _ensure_com():
    """soundcard/comtypes needs COM initialized on the calling thread."""
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.ole32.CoInitializeEx(None, 0x2)  # COINIT_APARTMENTTHREADED
    except Exception:
        pass


def _boost_current_thread():
    """Raise the capture thread priority so the engine cannot starve it."""
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        # (HANDLE)-2 = thread corrente: serve c_void_p, un int troncato
        # a 32 bit rende la chiamata invalida e silenziosa
        if not kernel32.SetThreadPriority(ctypes.c_void_p(-2), 2):  # HIGHEST
            log.warning("SetThreadPriority HIGHEST non applicato")
    except Exception:
        log.exception("SetThreadPriority fallita")


def list_input_devices():
    """Return WASAPI input devices when available, else MME, else non-WDM-KS."""
    hostapis = sd.query_hostapis()
    devices = []
    for idx, dev in enumerate(sd.query_devices()):
        if dev.get("max_input_channels", 0) < 1:
            continue
        api = hostapis[dev["hostapi"]]["name"]
        devices.append(
            {
                "index": idx,
                "name": dev["name"],
                "api": api,
                "default_sr": int(dev.get("default_samplerate") or SAMPLE_RATE),
            }
        )
    wasapi = [d for d in devices if "wasapi" in d["api"].lower()]
    if wasapi:
        return wasapi
    mme = [d for d in devices if "mme" in d["api"].lower()]
    if mme:
        return mme
    non_ks = [d for d in devices if "wdm-ks" not in d["api"].lower()]
    return non_ks or devices


def guess_device(devices):
    """Prefer the virtual device ShareX records from (CABLE Output, VoiceMeeter, ...)."""
    if not devices:
        return None
    for dev in devices:
        name = dev["name"].lower()
        if any(hint in name for hint in VIRTUAL_HINTS):
            return dev["index"]
    for dev in devices:
        if "micro" in dev["name"].lower():
            return dev["index"]
    return devices[0]["index"]


def list_output_devices():
    """WASAPI render devices usable for loopback capture (Windows only).

    Native enumeration first (app/wasapi.py, no deps); soundcard as fallback.
    """
    if os.name != "nt":
        return []
    try:
        import wasapi

        devices = wasapi.list_render_devices()
        if devices:
            return devices
    except Exception as exc:
        log.warning("enumerazione WASAPI nativa fallita: %s", exc)
    _ensure_com()
    try:
        import soundcard as sc

        speakers = sc.all_speakers()
    except Exception as exc:
        log.warning("enumerazione uscite fallita: %s", exc)
        return []
    devices = []
    for spk in speakers:
        try:
            channels = int(spk.channels)
        except Exception:
            channels = 2
        devices.append(
            {
                "index": spk.id,
                "name": spk.name,
                "api": "WASAPI loopback",
                "channels": channels,
                "default_sr": SAMPLE_RATE,
            }
        )
    return devices


def default_output_index(devices):
    if not devices:
        return None
    _ensure_com()
    indexes = {d["index"] for d in devices}
    dflt = None
    try:
        import wasapi

        dflt = wasapi.default_render_id()
    except Exception:
        dflt = None
    if dflt is None:
        try:
            import soundcard as sc

            dflt = sc.default_speaker().id
        except Exception:
            dflt = None
    if dflt in indexes:
        return dflt
    return devices[0]["index"]


def _resample(samples, src_sr, dst_sr=SAMPLE_RATE):
    if src_sr == dst_sr or len(samples) == 0:
        return samples
    n_out = max(1, int(round(len(samples) * dst_sr / float(src_sr))))
    x_old = np.linspace(0.0, 1.0, num=len(samples), endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
    out = np.interp(x_new, x_old, samples).astype(np.float32)
    if src_sr > dst_sr:
        # cheap anti-alias before decimation
        k = max(1, int(src_sr // dst_sr))
        kernel = np.ones(k, dtype=np.float32) / k
        out = np.convolve(out, kernel, mode="same").astype(np.float32)
    return out


class AudioSource:
    def __init__(self):
        self.stream = None
        self.sample_rate = SAMPLE_RATE
        self._loop_stop = None
        self._loop_thread = None
        self._native_loop = None
        self._dshow = None
        self._error_reported = False
        self._priority_set = False

    @staticmethod
    def _same_device(name_a, name_b):
        a = (name_a or "").strip().casefold()
        b = (name_b or "").strip().casefold()
        if not a or not b:
            return False
        # MME truncates names to 31 chars, so a prefix is the same device
        return a == b or a.startswith(b) or b.startswith(a)

    def start(self, device_index, callback, blocksize=BLOCK, loopback=False, on_error=None,
              dshow=False):
        """callback receives float32 mono numpy blocks at 16 kHz.

        loopback=True captures what a WASAPI render device is playing
        (system audio) instead of recording from an input device.
        dshow=True means device_index is a DirectShow device name captured
        through ffmpeg (alternative to the WASAPI loopback).
        on_error(message, fatal=False) reports capture problems to the app.
        """
        if device_index is None:
            raise RuntimeError("Nessun dispositivo audio selezionato")
        self._error_reported = False
        self._priority_set = False
        if dshow:
            self._start_dshow(device_index, callback, blocksize, on_error)
            return
        if loopback:
            self._start_loopback(device_index, callback, blocksize, on_error)
            return

        def _callback(indata, frames, time_info, status):
            if not self._priority_set:
                self._priority_set = True
                _boost_current_thread()
            if status:
                log.warning("audio status: %s", status)
                if getattr(status, "input_overflow", False):
                    _note_loss("overflow dell'ingresso audio")
                    if not self._error_reported:
                        self._error_reported = True
                        if on_error is not None:
                            on_error("overflow dell'ingresso audio: possibili parole perse")
            block = np.ascontiguousarray(indata[:, 0], dtype=np.float32)
            if self.sample_rate != SAMPLE_RATE:
                block = _resample(block, self.sample_rate)
            callback(block)

        info = sd.query_devices(device_index)
        native = int(info.get("default_samplerate") or SAMPLE_RATE)
        candidates = [(device_index, sr) for sr in dict.fromkeys([SAMPLE_RATE, native])]
        # The same microphone is exposed by several host APIs; WDM-KS often
        # fails to open (WdmSyncIoctl), so retry on WASAPI/MME by name.
        try:
            hostapis = sd.query_hostapis()
            alternates = []
            for idx, dev in enumerate(sd.query_devices()):
                if idx == device_index or dev.get("max_input_channels", 0) < 1:
                    continue
                if not self._same_device(info.get("name"), dev.get("name")):
                    continue
                api = str(hostapis[dev["hostapi"]]["name"]).lower()
                if "wasapi" in api:
                    rank = 0
                elif "mme" in api:
                    rank = 1
                elif "directsound" in api:
                    rank = 2
                else:
                    rank = 3
                alt_native = int(dev.get("default_samplerate") or SAMPLE_RATE)
                for sr in dict.fromkeys([SAMPLE_RATE, alt_native]):
                    alternates.append((rank, idx, sr))
            alternates.sort()
            candidates += [(idx, sr) for _rank, idx, sr in alternates]
        except Exception:
            pass

        errors = []
        for idx, sr in candidates:
            try:
                stream = sd.InputStream(
                    device=idx,
                    channels=1,
                    dtype="float32",
                    samplerate=sr,
                    blocksize=max(256, int(round(blocksize * sr / float(SAMPLE_RATE)))),
                    latency="low",
                    callback=_callback,
                )
                stream.start()
                self.stream = stream
                self.sample_rate = int(stream.samplerate)
                if idx == device_index:
                    log.info("audio open: device=%s sr=%s", idx, self.sample_rate)
                else:
                    log.info(
                        "audio open: device=%s sr=%s (fallback dal dispositivo %s)",
                        idx,
                        self.sample_rate,
                        device_index,
                    )
                return
            except Exception as exc:  # PortAudioError and friends
                errors.append(f"dev {idx} @ {sr} Hz: {exc}")
                self.stream = None
        raise RuntimeError("Impossibile aprire l'audio (" + " | ".join(errors) + ")")

    def _start_loopback(self, device_id, callback, blocksize, on_error=None):
        if os.name != "nt":
            raise RuntimeError("L'audio di sistema (loopback) è disponibile solo su Windows")
        try:
            import wasapi

            capture = wasapi.WasapiLoopback()
            capture.start(
                device_id,
                callback,
                blocksize,
                on_error,
                lambda: _note_loss("loopback WASAPI: data discontinuity dal driver"),
            )
            self._native_loop = capture
            self.sample_rate = capture.sample_rate
            return
        except Exception as exc:
            log.info("loopback nativo non disponibile (%s), ripiego su soundcard", exc)
        try:
            import soundcard as sc
        except ImportError as exc:
            raise RuntimeError("Libreria 'soundcard' mancante: riavvia il setup (tasto destro su setup.ps1, poi Esegui con PowerShell)") from exc

        _ensure_com()
        try:
            mic = sc.get_microphone(device_id, include_loopback=True)
        except Exception as exc:
            raise RuntimeError("Uscita audio non disponibile: %s" % exc) from exc
        try:
            channels = max(1, min(2, int(mic.channels)))
        except Exception:
            channels = 2

        self._loop_stop = threading.Event()
        stop_evt = self._loop_stop
        ready = threading.Event()
        failure = {"error": None}

        def run():
            _boost_current_thread()
            try:
                import ctypes

                ctypes.windll.ole32.CoInitializeEx(None, 0)  # COM on this thread
            except Exception:
                pass
            errors = []
            for sr in (SAMPLE_RATE, 48000):
                try:
                    frames = max(256, int(round(blocksize * sr / float(SAMPLE_RATE))))
                    # WASAPI ring = 1 s: a 100 ms ring overflows whenever the
                    # Python thread stalls, dropping whole words mid-sentence
                    ring = max(frames, int(sr))
                    with mic.recorder(samplerate=sr, channels=channels, blocksize=ring) as rec:
                        self.sample_rate = sr
                        ready.set()
                        while not stop_evt.is_set():
                            data = rec.record(numframes=frames)
                            block = np.asarray(data, dtype=np.float32)
                            if block.ndim == 2:
                                block = block.mean(axis=1) if block.shape[1] > 1 else block[:, 0]
                            block = np.ascontiguousarray(block)
                            if sr != SAMPLE_RATE:
                                block = _resample(block, sr)
                            callback(block)
                    return
                except Exception as exc:
                    errors.append(f"{sr}: {exc}")
                    if ready.is_set():
                        log.warning("loopback interrotto: %s", exc)
                        failure["error"] = exc
                        if on_error is not None:
                            on_error("loopback interrotto: %s" % exc, True)
                        return
            failure["error"] = RuntimeError(
                "Impossibile avviare il loopback (" + " | ".join(errors) + ")"
            )

        self._loop_thread = threading.Thread(target=run, daemon=True)
        self._loop_thread.start()
        if not ready.wait(6.0):
            self.stop()
            raise failure["error"] or RuntimeError("Timeout avvio loopback audio di sistema")
        log.info("loopback open: device=%s sr=%s", device_id, self.sample_rate)

    def _start_dshow(self, device_name, callback, blocksize, on_error=None):
        import dshow

        capture = dshow.DShowCapture()
        capture.start(device_name, callback, blocksize, on_error)
        self._dshow = capture
        self.sample_rate = dshow.SAMPLE_RATE

    def stop(self):
        native, self._native_loop = self._native_loop, None
        if native is not None:
            native.stop()
        dshow, self._dshow = self._dshow, None
        if dshow is not None:
            dshow.stop()
        if self._loop_stop is not None:
            self._loop_stop.set()
            if self._loop_thread is not None:
                self._loop_thread.join(timeout=2.0)
            self._loop_stop = None
            self._loop_thread = None
        stream, self.stream = self.stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
