import logging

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

    def start(self, device_index, callback, blocksize=BLOCK):
        """callback receives float32 mono numpy blocks at 16 kHz."""
        if device_index is None:
            raise RuntimeError("Nessun dispositivo audio selezionato")

        def _callback(indata, frames, time_info, status):
            if status:
                log.debug("audio status: %s", status)
            block = np.ascontiguousarray(indata[:, 0], dtype=np.float32)
            if self.sample_rate != SAMPLE_RATE:
                block = _resample(block, self.sample_rate)
            callback(block)

        errors = []
        for sr in (SAMPLE_RATE, None):
            try:
                kwargs = dict(
                    device=device_index,
                    channels=1,
                    dtype="float32",
                    latency="low",
                    callback=_callback,
                )
                if sr is not None:
                    kwargs["samplerate"] = sr
                    kwargs["blocksize"] = blocksize
                else:
                    native = int(sd.query_devices(device_index)["default_samplerate"] or SAMPLE_RATE)
                    kwargs["samplerate"] = native
                    kwargs["blocksize"] = max(256, int(round(blocksize * native / SAMPLE_RATE)))
                stream = sd.InputStream(**kwargs)
                stream.start()
                self.stream = stream
                self.sample_rate = int(stream.samplerate)
                log.info("audio open: device=%s sr=%s", device_index, self.sample_rate)
                return
            except Exception as exc:  # PortAudioError and friends
                errors.append(f"{sr or 'native'}: {exc}")
                self.stream = None
        raise RuntimeError("Impossibile aprire l'audio (" + " | ".join(errors) + ")")

    def stop(self):
        stream, self.stream = self.stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
