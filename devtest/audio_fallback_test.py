"""Simulated tests for input-device fallback, loopback and DirectShow mapping."""
import os
import sys
import types

import numpy as np

base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(base, "app"))

import audio  # noqa: E402


class FakeStream:
    def __init__(self, device, samplerate, **kwargs):
        self.device = device
        self.samplerate = samplerate
        self.started = False

    def start(self):
        self.started = True

    def stop(self):
        pass

    def close(self):
        pass


HOSTAPIS = [
    {"name": "MME"},
    {"name": "Windows WDM-KS"},
    {"name": "Windows WASAPI"},
]


def make_devices():
    return [
        {"name": "Mic (USB)", "max_input_channels": 1,
         "default_samplerate": 48000, "hostapi": 1},
        {"name": "Mic (USB)", "max_input_channels": 1,
         "default_samplerate": 44100, "hostapi": 0},
        {"name": "Mic (USB)", "max_input_channels": 1,
         "default_samplerate": 48000, "hostapi": 2},
        {"name": "Speakers", "max_input_channels": 0,
         "default_samplerate": 48000, "hostapi": 2},
    ]


class FakeSD:
    def __init__(self, devices, failing=()):
        self.devices = devices
        self.failing = set(failing)
        self.opened = []
        self.last_kwargs = {}

    def query_hostapis(self):
        return HOSTAPIS

    def query_devices(self, index=None):
        if index is None:
            return self.devices
        return self.devices[index]

    def InputStream(self, device=None, samplerate=None, **kwargs):
        if device in self.failing:
            raise RuntimeError(
                "WdmSyncIoctl: DeviceIoControl GLE = 0x00000490"
            )
        self.opened.append((device, samplerate))
        self.last_kwargs = kwargs
        return FakeStream(device, samplerate)


def with_fake_sd(fake, fn):
    original = audio.sd
    audio.sd = fake
    try:
        return fn()
    finally:
        audio.sd = original


def test_listing_prefers_wasapi():
    fake = FakeSD(make_devices())
    devices = with_fake_sd(fake, audio.list_input_devices)
    assert [d["index"] for d in devices] == [2], devices
    print("OK list_input_devices preferisce WASAPI")


def test_listing_falls_back_to_mme():
    devices = make_devices()
    devices[2]["max_input_channels"] = 0  # no WASAPI input
    fake = FakeSD(devices)
    listed = with_fake_sd(fake, audio.list_input_devices)
    assert [d["index"] for d in listed] == [1], listed
    assert "mme" in listed[0]["api"].lower()
    print("OK list_input_devices evita WDM-KS e usa MME")


def test_listing_last_resort_wdm_ks():
    devices = [make_devices()[0]]
    fake = FakeSD(devices)
    listed = with_fake_sd(fake, audio.list_input_devices)
    assert [d["index"] for d in listed] == [0], listed
    print("OK list_input_devices ultima spiaggia WDM-KS")


def test_start_retries_other_hostapi():
    fake = FakeSD(make_devices(), failing=(0,))
    src = audio.AudioSource()
    with_fake_sd(fake, lambda: src.start(0, lambda block: None))
    assert src.stream is not None
    assert src.stream.device == 2, src.stream.device  # WASAPI preferred over MME
    assert src.sample_rate == 16000
    print("OK start ripiega su altro host API (device %s, %s Hz)"
          % (src.stream.device, src.sample_rate))


def test_start_raises_with_all_attempts():
    fake = FakeSD(make_devices(), failing=(0, 1, 2))
    src = audio.AudioSource()
    try:
        with_fake_sd(fake, lambda: src.start(0, lambda block: None))
    except RuntimeError as exc:
        msg = str(exc)
        assert "dev 0 @" in msg and "dev 1 @" in msg, msg
        assert "0x00000490" in msg, msg
    else:
        raise AssertionError("start doveva fallire")
    assert src.stream is None
    print("OK start segnala tutti i tentativi falliti")


def test_overflow_reported_once():
    class Status:
        input_overflow = True

        def __str__(self):
            return "input overflow"

    fake = FakeSD(make_devices())
    src = audio.AudioSource()
    errors = []
    with_fake_sd(
        fake,
        lambda: src.start(
            2, lambda block: None,
            on_error=lambda msg, fatal=False: errors.append((msg, fatal)),
        ),
    )
    callback = fake.last_kwargs["callback"]
    callback(np.zeros((1600, 1), dtype=np.float32), 1600, None, Status())
    callback(np.zeros((1600, 1), dtype=np.float32), 1600, None, Status())
    assert len(errors) == 1, errors
    assert not errors[0][1] and "overflow" in errors[0][0], errors
    print("OK overflow dell'ingresso riportato una volta (non fatale)")


def test_same_device_truncation():
    assert audio.AudioSource._same_device(
        "CABLE Output (VB-Audio Virtual Cable)",
        "CABLE Output (VB-Audio Virtual",
    )
    assert not audio.AudioSource._same_device("Mic (USB)", "Mic (Realtek)")
    print("OK confronto nomi MME troncati")


def with_fake_module(name, fake, fn):
    saved = sys.modules.get(name)
    sys.modules[name] = fake
    try:
        return fn()
    finally:
        if saved is None:
            del sys.modules[name]
        else:
            sys.modules[name] = saved


def test_loopback_maps_error_and_inits_com():
    calls = []
    original_ensure = audio._ensure_com
    audio._ensure_com = lambda: calls.append("com")

    class FakeSC:
        @staticmethod
        def get_microphone(device_id, include_loopback=False):
            raise RuntimeError("Error 0x800401f0")

    class NoNative:
        def start(self, *a, **k):
            raise RuntimeError("nativo assente nel test")

    fake_wasapi = types.ModuleType("wasapi")
    fake_wasapi.WasapiLoopback = NoNative

    def run():
        try:
            audio.AudioSource().start("out-1", lambda block: None, loopback=True)
        except RuntimeError as exc:
            assert "Uscita audio non disponibile" in str(exc), exc
            assert "0x800401f0" in str(exc), exc
        else:
            raise AssertionError("loopback doveva fallire")

    with_fake_module("wasapi", fake_wasapi,
                     lambda: with_fake_module("soundcard", FakeSC(), run))
    audio._ensure_com = original_ensure
    assert calls == ["com"], calls
    print("OK loopback: senza nativo, COM prima di soundcard e errore chiaro")


def test_loopback_prefers_native():
    started = {}

    class FakeNative:
        sample_rate = 16000

        def start(self, device_id, callback, blocksize=1600, on_error=None,
                  on_lost=None):
            started["device"] = device_id
            started["on_lost"] = on_lost
            callback(np.ones(blocksize, dtype=np.float32))

        def stop(self):
            started["stopped"] = True

    fake_wasapi = types.ModuleType("wasapi")
    fake_wasapi.WasapiLoopback = FakeNative

    def boom(*a, **k):
        raise AssertionError("soundcard non va usata se il nativo funziona")

    fake_sc = types.ModuleType("soundcard")
    fake_sc.get_microphone = boom

    src = audio.AudioSource()
    blocks = []
    with_fake_module("wasapi", fake_wasapi,
                     lambda: with_fake_module("soundcard", fake_sc,
                                              lambda: src.start("out-1", blocks.append,
                                                               loopback=True)))
    assert started["device"] == "out-1", started
    assert src._native_loop is not None
    assert src.sample_rate == 16000
    assert len(blocks) == 1
    before = audio.capture_losses()
    started["on_lost"]()
    assert audio.capture_losses() == before + 1
    src.stop()
    assert started.get("stopped") is True
    print("OK loopback: nativo WASAPI preferito, soundcard non invocato")


test_listing_prefers_wasapi()
test_listing_falls_back_to_mme()
test_listing_last_resort_wdm_ks()
test_start_retries_other_hostapi()
test_start_raises_with_all_attempts()
test_overflow_reported_once()
test_same_device_truncation()
def test_dshow_delegates_to_capture():
    started = []

    class FakeCapture:
        def start(self, device, callback, blocksize=1600, on_error=None):
            started.append((device, blocksize, on_error))

        def stop(self):
            started.append("stopped")

    fake = types.ModuleType("dshow")
    fake.DShowCapture = FakeCapture
    fake.SAMPLE_RATE = 16000
    saved = sys.modules.get("dshow")
    sys.modules["dshow"] = fake
    try:
        src = audio.AudioSource()
        src.start("virtual-audio-capturer", lambda block: None, dshow=True)
        assert started[0][0] == "virtual-audio-capturer", started
        assert started[0][1] == 1600, started
        assert src.sample_rate == 16000
        src.stop()
        assert started[-1] == "stopped", started
    finally:
        if saved is None:
            del sys.modules["dshow"]
        else:
            sys.modules["dshow"] = saved
    print("OK dshow: AudioSource delega alla cattura ffmpeg e la ferma")


test_loopback_maps_error_and_inits_com()
test_loopback_prefers_native()
test_dshow_delegates_to_capture()
print("audio fallback OK")
