import logging

import av
import numpy as np

log = logging.getLogger("media")


class MediaError(RuntimeError):
    pass


class MediaCancelled(MediaError):
    pass


def decode_media(path, rate=16000, stop=None):
    """Decodifica un file audio/video in PCM float32 mono a 16 kHz."""
    parts = []
    with av.open(path) as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            raise MediaError("il file non contiene una traccia audio")
        resampler = av.AudioResampler(format="fltp", layout="mono", rate=rate)
        for frame in container.decode(stream):
            if stop is not None and stop.is_set():
                raise MediaCancelled("annullato")
            for out in resampler.resample(frame):
                parts.append(out.to_ndarray().reshape(-1).astype(np.float32))
        for out in resampler.resample(None):
            parts.append(out.to_ndarray().reshape(-1).astype(np.float32))
    if not parts:
        return np.zeros(0, dtype=np.float32), 0.0
    audio = np.concatenate(parts)
    return audio, audio.size / float(rate)


def speech_only(audio, threshold=0.5):
    """Riproduce il filtro voce di faster-whisper e restituisce solo il parlato."""
    from faster_whisper.vad import VadOptions, collect_chunks, get_speech_timestamps

    audio = np.asarray(audio, dtype=np.float32).reshape(-1)
    options = VadOptions(
        threshold=threshold, min_silence_duration_ms=300, speech_pad_ms=80
    )
    stamps = get_speech_timestamps(audio, options)
    if not stamps:
        return np.zeros(0, dtype=np.float32)
    chunks, _meta = collect_chunks(audio, stamps)
    if len(chunks) == 1:
        return chunks[0]
    return np.concatenate(chunks)
