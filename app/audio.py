import logging
import os
import threading

import numpy as np
import sounddevice as sd

log = logging.getLogger("audio")

SAMPLE_RATE = 16000
BLOCK = 1600  # 100 ms

VIRTUAL_HINTS = (
    "cable output",
    "vb-audio",
    "voicemeeter",
    "virtual",
    "stereo mix",
    "loopback",
    "mix",
)


def list_input_devices():
    """Return WASAPI input devices when available, else every input device."""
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
    return wasapi or devices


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
    """WASAPI render devices usable for loopback capture (Windows only)."""
    if os.name != "nt":
        return []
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
    indexes = {d["index"] for d in devices}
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

    def start(self, device_index, callback, blocksize=BLOCK, loopback=False):
        """callback receives float32 mono numpy blocks at 16 kHz.

        loopback=True captures what a WASAPI render device is playing
        (system audio) instead of recording from an input device.
        """
        if device_index is None:
            raise RuntimeError("Nessun dispositivo audio selezionato")
        if loopback:
            self._start_loopback(device_index, callback, blocksize)
            return

        def _callback(indata, frames, time_info, status):
            if status:
                log.debug("audio status: %s", status)
            block = np.ascontiguousarray(indata[:, 0], dtype=np.float32)
            if self.sample_rate != SAMPLE_RATE:
                block = _resample(block, self.sample_rate)
            callback(block)

        native = int(sd.query_devices(device_index)["default_samplerate"] or SAMPLE_RATE)
        attempts = list(dict.fromkeys([SAMPLE_RATE, native]))
        errors = []
        for sr in attempts:
            try:
                stream = sd.InputStream(
                    device=device_index,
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
                log.info("audio open: device=%s sr=%s", device_index, self.sample_rate)
                return
            except Exception as exc:  # PortAudioError and friends
                errors.append(f"{sr}: {exc}")
                self.stream = None
        raise RuntimeError("Impossibile aprire l'audio (" + " | ".join(errors) + ")")

    def _start_loopback(self, device_id, callback, blocksize):
        if os.name != "nt":
            raise RuntimeError("L'audio di sistema (loopback) è disponibile solo su Windows")
        try:
            import soundcard as sc
        except ImportError as exc:
            raise RuntimeError("Libreria 'soundcard' mancante: esegui setup.cmd") from exc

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
            try:
                import ctypes

                ctypes.windll.ole32.CoInitializeEx(None, 0)  # COM on this thread
            except Exception:
                pass
            errors = []
            for sr in (SAMPLE_RATE, 48000):
                try:
                    frames = max(256, int(round(blocksize * sr / float(SAMPLE_RATE))))
                    with mic.recorder(samplerate=sr, channels=channels, blocksize=frames) as rec:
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

    def stop(self):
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
