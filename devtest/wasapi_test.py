"""Test per app/wasapi.py: formati, resample e percorsi d'errore.

Parte offline (sempre) + parte live solo se la macchina ha uscite audio.
"""
import ctypes
import os
import sys
import threading
import time

import numpy as np

base = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(base, "..", "app"))

import wasapi  # noqa: E402


def make_format(tag, channels, rate, bits, sub=None, block_align=None):
    fmt = wasapi.WAVEFORMATEXTENSIBLE()
    fmt.Format.wFormatTag = tag
    fmt.Format.nChannels = channels
    fmt.Format.nSamplesPerSec = rate
    fmt.Format.wBitsPerSample = bits
    fmt.Format.nBlockAlign = block_align or channels * (4 if bits == 32 else 2)
    if sub is not None:
        fmt.SubFormat = wasapi.GUID.from_string(sub)
    return fmt


def test_format_info():
    ch, rate, is_float, align = wasapi._format_info(
        make_format(wasapi.WAVE_FORMAT_IEEE_FLOAT, 2, 48000, 32)
    )
    assert (ch, rate, is_float, align) == (2, 48000, True, 8)
    ch, rate, is_float, align = wasapi._format_info(
        make_format(wasapi.WAVE_FORMAT_PCM, 1, 16000, 16)
    )
    assert (ch, rate, is_float, align) == (1, 16000, False, 2)
    ch, rate, is_float, _a = wasapi._format_info(
        make_format(
            wasapi.WAVE_FORMAT_EXTENSIBLE, 2, 48000, 32, sub=wasapi._SUBTYPE_FLOAT
        )
    )
    assert (ch, rate, is_float) == (2, 48000, True)
    ch, rate, is_float, _a = wasapi._format_info(
        make_format(
            wasapi.WAVE_FORMAT_EXTENSIBLE, 6, 48000, 16, sub=wasapi._SUBTYPE_PCM
        )
    )
    assert (ch, rate, is_float) == (6, 48000, False)
    try:
        wasapi._format_info(
            make_format(
                wasapi.WAVE_FORMAT_EXTENSIBLE,
                2,
                48000,
                24,
                sub="{00000016-0000-0010-8000-00AA00389B71}",
            )
        )
    except wasapi.WasapiError as exc:
        assert "non supportato" in str(exc), exc
    else:
        raise AssertionError("subformat sconosciuto doveva fallire")
    try:
        wasapi._format_info(make_format(wasapi.WAVE_FORMAT_PCM, 2, 48000, 24))
    except wasapi.WasapiError as exc:
        assert "profondita" in str(exc), exc
    else:
        raise AssertionError("int24 doveva fallire")
    print("OK _format_info: float/PCM/EXTENSIBLE e errori chiari")


def test_guid_and_resample():
    g = wasapi.GUID.from_string(wasapi._SUBTYPE_FLOAT)
    assert g.Data1 == 3
    try:
        wasapi.GUID.from_string("non-una-guid")
    except wasapi.WasapiError:
        pass
    else:
        raise AssertionError("GUID invalido doveva fallire")
    out = wasapi._resample(np.ones(4800, dtype=np.float32), 48000)
    assert 1590 <= len(out) <= 1610
    same = wasapi._resample(np.ones(100, dtype=np.float32), 16000)
    assert len(same) == 100
    print("OK GUID.from_string e _resample")


def test_start_guards():
    lb = wasapi.WasapiLoopback()
    try:
        lb.start(None, lambda b: None)
    except wasapi.WasapiError as exc:
        assert "Nessuna uscita" in str(exc), exc
    else:
        raise AssertionError("device_id vuoto doveva fallire")
    lb.stop()  # idempotente prima di start
    print("OK start rifiuta device_id vuoto, stop idempotente")


def live_checks():
    devices = wasapi.list_render_devices()
    if not devices:
        print("SKIP live: nessuna uscita audio su questa macchina")
        return
    print("OK list_render_devices:", [(d["name"], d["channels"]) for d in devices])
    dflt = wasapi.default_render_id()
    assert dflt in {d["index"] for d in devices}, dflt
    print("OK default_render_id presente nell'elenco")
    lb = wasapi.WasapiLoopback()
    try:
        lb.start("{0.0.0.00000000}.{inexisting}", lambda b: None)
    except wasapi.WasapiError as exc:
        print("OK device inesistente ->", exc)
    else:
        raise AssertionError("id inesistente doveva fallire")
    blocks = []
    lost = []
    lb2 = wasapi.WasapiLoopback()
    lb2.start(dflt, blocks.append, on_lost=lost.append)
    time.sleep(1.0)
    lb2.stop()
    assert blocks, "nessun blocco in 1 s di loopback reale"
    assert all(len(b) == 1600 for b in blocks), [len(b) for b in blocks]
    assert all(b.dtype == np.float32 and b.ndim == 1 for b in blocks)
    assert lb2.sample_rate == 16000, lb2.sample_rate
    print(
        "OK cattura reale: %d blocchi da 100 ms, sr=%s, discontinuita=%d"
        % (len(blocks), lb2.sample_rate, len(lost))
    )


test_format_info()
test_guid_and_resample()
test_start_guards()
live_checks()
print("wasapi OK")
