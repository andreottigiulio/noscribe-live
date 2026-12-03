"""WASAPI loopback nativo in ctypes puro (solo Windows, nessuna dipendenza).

Enumera le uscite di rendering (IMMDeviceEnumerator) e cattura l'audio di
sistema con IAudioClient inizializzato con AUDCLNT_STREAMFLAGS_LOOPBACK piu
IAudioCaptureClient. Il buffer di cattura e' di 3 s gestito dal kernel: un
thread Python fermo non fa perdere parole fino a 3 s di ritardo, e le
discontinuita segnalate dal driver vengono contate (callback on_lost).

La cattura chiede al sistema il formato float32 a 16 kHz via SRC (come faceva
`soundcard`); se Initialize rifiuta, ripiega sul formato mix nativo della
periferica con resample lineare in numpy.
"""

import ctypes
import logging
import os
import threading
import time

import numpy as np

log = logging.getLogger("wasapi")

SAMPLE_RATE = 16000
BLOCK = 1600  # 100 ms
BUFFER_SECONDS = 3.0

E_RENDER = 0
DEVICE_STATE_ACTIVE = 0x1
CLSCTX_ALL = 23
STGM_READ = 0x0

AUDCLNT_SHAREMODE_SHARED = 0
AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
AUDCLNT_STREAMFLAGS_NOPERSIST = 0x00080000
AUDCLNT_STREAMFLAGS_RATEADJUST = 0x00100000
AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY = 0x08000000
AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM = 0x80000000

AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY = 0x1
AUDCLNT_BUFFERFLAGS_SILENT = 0x2

WAVE_FORMAT_PCM = 0x0001
WAVE_FORMAT_IEEE_FLOAT = 0x0003
WAVE_FORMAT_EXTENSIBLE = 0xFFFE

_CLSID_ENUMERATOR = "{BCDE0395-E52F-467C-8E3D-C4579291692E}"
_IID_ENUMERATOR = "{A95664D2-9614-4F35-A746-DE8DB63617E6}"
_IID_AUDIO_CLIENT = "{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}"
_IID_CAPTURE_CLIENT = "{C8ADBD64-E71E-48A0-A4DE-185C395CD317}"
_SUBTYPE_FLOAT = "{00000003-0000-0010-8000-00AA00389B71}"
_SUBTYPE_PCM = "{00000001-0000-0010-8000-00AA00389B71}"
_PKEY_FRIENDLY_NAME = ("{a45c254e-df1c-4efd-8020-67d146a850e0}", 14)

_ole32 = ctypes.windll.ole32 if os.name == "nt" else None


class WasapiError(RuntimeError):
    pass


def _hr(code):
    return "0x%08x" % (code & 0xFFFFFFFF)


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_string(cls, text):
        guid = cls()
        hr = _ole32.IIDFromString(text, ctypes.byref(guid))
        if hr < 0:
            raise WasapiError("IIDFromString(%s) -> %s" % (text, _hr(hr)))
        return guid


class WAVEFORMATEX(ctypes.Structure):
    _pack_ = 2  # mmreg.h usa #pragma pack(2)
    _fields_ = [
        ("wFormatTag", ctypes.c_ushort),
        ("nChannels", ctypes.c_ushort),
        ("nSamplesPerSec", ctypes.c_ulong),
        ("nAvgBytesPerSec", ctypes.c_ulong),
        ("nBlockAlign", ctypes.c_ushort),
        ("wBitsPerSample", ctypes.c_ushort),
        ("cbSize", ctypes.c_ushort),
    ]


class WAVEFORMATEXTENSIBLE(ctypes.Structure):
    _pack_ = 2
    _fields_ = [
        ("Format", WAVEFORMATEX),
        ("wValidBitsPerSample", ctypes.c_ushort),
        ("dwChannelMask", ctypes.c_ulong),
        ("SubFormat", GUID),
    ]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("r1", ctypes.c_ushort),
        ("r2", ctypes.c_ushort),
        ("r3", ctypes.c_ushort),
        ("pvoid", ctypes.c_void_p),
    ]


def _vcall(ptr, index, argtypes):
    """Bound stdcall call of COM vtable slot `index` (raises WasapiError on HRESULT < 0)."""
    vt_addr = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p)).contents
    vtable = ctypes.cast(vt_addr, ctypes.POINTER(ctypes.c_void_p * 32)).contents
    proto = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)
    fn = proto(vtable[index])

    def call(*args):
        hr = fn(ptr, *args)
        if hr < 0:
            raise WasapiError("COM slot %d -> %s" % (index, _hr(hr)))
        return hr

    return call


def _release(ptr):
    if getattr(ptr, "value", None):
        try:
            _vcall(ptr, 2, [])()  # IUnknown::Release
        except Exception:
            pass


def _ensure_com():
    hr = _ole32.CoInitializeEx(None, 0)  # COINIT_MULTITHREADED
    if hr < 0 and hr != -2147417850:  # RPC_E_CHANGED_MODE: apartment gia' attivo
        raise WasapiError("CoInitializeEx -> %s" % _hr(hr))


def _create_enumerator():
    enum = ctypes.c_void_p()
    hr = _ole32.CoCreateInstance(
        ctypes.byref(GUID.from_string(_CLSID_ENUMERATOR)),
        None,
        CLSCTX_ALL,
        ctypes.byref(GUID.from_string(_IID_ENUMERATOR)),
        ctypes.byref(enum),
    )
    if hr < 0 or not enum.value:
        raise WasapiError("CoCreateInstance(MMDeviceEnumerator) -> %s" % _hr(hr))
    return enum


def _device_id(device):
    pwstr = ctypes.c_void_p()
    _vcall(device, 5, [ctypes.c_void_p])(ctypes.byref(pwstr))  # GetId
    try:
        return ctypes.wstring_at(pwstr)
    finally:
        _ole32.CoTaskMemFree(pwstr)


def _device_name(device):
    store = ctypes.c_void_p()
    _vcall(device, 4, [ctypes.c_ulong, ctypes.c_void_p])(STGM_READ, ctypes.byref(store))  # OpenPropertyStore
    try:
        fmtid, pid = _PKEY_FRIENDLY_NAME
        key = GUID.from_string(fmtid)
        key_blob = ctypes.create_string_buffer(
            ctypes.string_at(ctypes.addressof(key), ctypes.sizeof(key))
            + pid.to_bytes(4, "little"),
            ctypes.sizeof(key) + 4,
        )
        var = PROPVARIANT()
        _vcall(store, 5, [ctypes.c_void_p, ctypes.c_void_p])(
            ctypes.addressof(key_blob), ctypes.byref(var)
        )  # GetValue
        try:
            if var.vt == 31 and var.pvoid:  # VT_LPWSTR
                return ctypes.wstring_at(var.pvoid)
            return ""
        finally:
            _ole32.PropVariantClear(ctypes.byref(var))
    finally:
        _release(store)


def _client_of(device):
    client = ctypes.c_void_p()
    iid = GUID.from_string(_IID_AUDIO_CLIENT)
    _vcall(device, 3, [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p])(
        ctypes.addressof(iid), CLSCTX_ALL, None, ctypes.byref(client)
    )  # Activate(IAudioClient)
    return client


def _mix_format(client):
    ptr = ctypes.c_void_p()
    _vcall(client, 8, [ctypes.c_void_p])(ctypes.byref(ptr))  # GetMixFormat
    if not ptr.value:
        raise WasapiError("GetMixFormat: formato assente")
    return ctypes.cast(ptr, ctypes.POINTER(WAVEFORMATEXTENSIBLE))


def _format_info(fmt):
    """(channels, rate, is_float, block_align) of a WAVEFORMATEXTENSIBLE mix."""
    header = fmt.Format
    channels = int(header.nChannels)
    rate = int(header.nSamplesPerSec)
    tag = int(header.wFormatTag)
    is_float = tag == WAVE_FORMAT_IEEE_FLOAT
    if tag == WAVE_FORMAT_EXTENSIBLE:
        float_bytes = ctypes.string_at(
            ctypes.addressof(GUID.from_string(_SUBTYPE_FLOAT)), ctypes.sizeof(GUID)
        )
        pcm_bytes = ctypes.string_at(
            ctypes.addressof(GUID.from_string(_SUBTYPE_PCM)), ctypes.sizeof(GUID)
        )
        sub = ctypes.string_at(ctypes.addressof(fmt.SubFormat), ctypes.sizeof(GUID))
        if sub == float_bytes:
            is_float = True
        elif sub != pcm_bytes:
            raise WasapiError("formato mix non supportato (tag %d)" % tag)
    bits = int(header.wBitsPerSample) or (32 if is_float else 16)
    if not is_float and bits != 16:
        raise WasapiError("profondita non supportata: %d bit" % bits)
    align = int(header.nBlockAlign) or channels * (4 if is_float else 2)
    return channels, rate, is_float, align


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


def list_render_devices():
    """Render endpoints, same shape as app/audio.list_output_devices (index = WASAPI id)."""
    if os.name != "nt":
        return []
    _ensure_com()
    enum = _create_enumerator()
    devices = []
    try:
        coll = ctypes.c_void_p()
        _vcall(enum, 3, [ctypes.c_int, ctypes.c_ulong, ctypes.c_void_p])(
            E_RENDER, DEVICE_STATE_ACTIVE, ctypes.byref(coll)
        )  # EnumAudioEndpoints
        try:
            number = ctypes.c_uint()
            _vcall(coll, 3, [ctypes.c_void_p])(ctypes.byref(number))  # GetCount
            for idx in range(number.value):
                device = ctypes.c_void_p()
                _vcall(coll, 4, [ctypes.c_uint, ctypes.c_void_p])(idx, ctypes.byref(device))  # Item
                try:
                    try:
                        name = _device_name(device)
                    except WasapiError:
                        name = ""
                    info = {
                        "index": _device_id(device),
                        "name": name,
                        "api": "WASAPI loopback",
                        "channels": 2,
                        "default_sr": SAMPLE_RATE,
                    }
                    try:
                        client = _client_of(device)
                        try:
                            channels, rate, _f, _a = _format_info(_mix_format(client).contents)
                            info["channels"] = max(1, channels)
                            info["default_sr"] = rate
                        finally:
                            _release(client)
                    except WasapiError as exc:
                        log.info("formato mix non letto per %s: %s", info["name"], exc)
                    devices.append(info)
                finally:
                    _release(device)
        finally:
            _release(coll)
    finally:
        _release(enum)
    return devices


def default_render_id():
    """WASAPI id of the default render endpoint, or None."""
    if os.name != "nt":
        return None
    _ensure_com()
    enum = _create_enumerator()
    try:
        device = ctypes.c_void_p()
        _vcall(enum, 4, [ctypes.c_int, ctypes.c_int, ctypes.c_void_p])(
            E_RENDER, 0, ctypes.byref(device)
        )  # GetDefaultAudioEndpoint(eRender, eConsole)
        try:
            return _device_id(device)
        finally:
            _release(device)
    except WasapiError:
        return None
    finally:
        _release(enum)


class WasapiLoopback:
    """Loopback capture of one render endpoint: float32 mono blocks at 16 kHz.

    start(device_id, callback, blocksize=1600, on_error=None, on_lost=None)
    runs a dedicated high-priority thread; on_error(message, fatal=True) fires
    if the stream dies mid-session; on_lost() counts driver discontinuities.
    """

    def __init__(self):
        self.sample_rate = SAMPLE_RATE
        self.discontinuities = 0
        self._stop = None
        self._thread = None
        self._ready = None
        self._failure = None

    def start(self, device_id, callback, blocksize=BLOCK, on_error=None, on_lost=None):
        if os.name != "nt":
            raise WasapiError("WASAPI è disponibile solo su Windows")
        if not device_id:
            raise WasapiError("Nessuna uscita audio selezionata")
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._failure = None
        self._thread = threading.Thread(
            target=self._run,
            args=(device_id, callback, max(256, int(blocksize)), on_error, on_lost, self._stop, self._ready),
            daemon=True,
        )
        self._thread.start()
        if not self._ready.wait(6.0):
            self.stop()
            raise self._failure or WasapiError("Timeout avvio loopback WASAPI")
        if self._failure is not None:
            error, self._failure = self._failure, None
            self.stop()
            raise error
        log.info("loopback nativo open: device=%s sr=%s", device_id, self.sample_rate)

    def stop(self):
        stop, self._stop = self._stop, None
        if stop is not None:
            stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=3.0)

    # -- internals ---------------------------------------------------------

    def _initialize(self, client):
        """Initialize loopback @16 kHz float via system SRC, else native mix.

        Returns (channels, is_float, block_align, sample_rate).
        """
        initialize = _vcall(
            client,
            3,
            [
                ctypes.c_int,
                ctypes.c_ulong,
                ctypes.c_longlong,
                ctypes.c_longlong,
                ctypes.POINTER(WAVEFORMATEXTENSIBLE),
                ctypes.c_void_p,
            ],
        )  # Initialize
        hns = int(BUFFER_SECONDS * 10_000_000)
        flags = (
            AUDCLNT_STREAMFLAGS_LOOPBACK
            | AUDCLNT_STREAMFLAGS_NOPERSIST
            | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM
            | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY
        )
        mix = _mix_format(client)
        try:
            channels, rate, is_float, align = _format_info(mix.contents)
            opened = False
            if is_float:
                mix.contents.Format.nSamplesPerSec = SAMPLE_RATE
                mix.contents.Format.nAvgBytesPerSec = SAMPLE_RATE * channels * 4
                mix.contents.Format.nBlockAlign = channels * 4
                try:
                    initialize(
                        AUDCLNT_SHAREMODE_SHARED,
                        flags | AUDCLNT_STREAMFLAGS_RATEADJUST,
                        hns,
                        0,
                        mix,
                        None,
                    )
                    opened = True
                except WasapiError as exc:
                    log.info("loopback: SRC a 16 kHz non accettato (%s), uso il formato nativo", exc)
            if not opened:
                _ole32.CoTaskMemFree(ctypes.cast(mix, ctypes.c_void_p))
                mix = _mix_format(client)
                channels, rate, is_float, align = _format_info(mix.contents)
                initialize(AUDCLNT_SHAREMODE_SHARED, flags, hns, 0, mix, None)
                return channels, is_float, align, rate
            return channels, True, align, SAMPLE_RATE
        finally:
            _ole32.CoTaskMemFree(ctypes.cast(mix, ctypes.c_void_p))

    def _run(self, device_id, callback, blocksize, on_error, on_lost, stop, ready):
        try:
            _ensure_com()
        except Exception:
            pass
        try:
            kernel = ctypes.windll.kernel32
            # GetCurrentThread() è (HANDLE)-2: passato in c_void_p, un int a
            # 32 bit verrebbe troncato e la chiamata fallirebbe in silenzio
            if not kernel.SetThreadPriority(ctypes.c_void_p(-2), 2):  # HIGHEST
                log.warning("SetThreadPriority HIGHEST non applicato")
        except Exception:
            log.exception("SetThreadPriority fallita")
        enum = client = capture = None
        try:
            enum = _create_enumerator()
            device = ctypes.c_void_p()
            id_buf = ctypes.create_unicode_buffer(device_id)
            _vcall(enum, 5, [ctypes.c_wchar_p, ctypes.c_void_p])(id_buf, ctypes.byref(device))  # GetDevice
            try:
                client = _client_of(device)
                channels, is_float, align, src_rate = self._initialize(client)
                dtype = np.float32 if is_float else np.int16
                self.sample_rate = src_rate

                capture = ctypes.c_void_p()
                iid = GUID.from_string(_IID_CAPTURE_CLIENT)
                _vcall(client, 14, [ctypes.c_void_p, ctypes.c_void_p])(
                    ctypes.addressof(iid), ctypes.byref(capture)
                )  # GetService(IAudioCaptureClient)

                get_next = _vcall(capture, 5, [ctypes.c_void_p])  # GetNextPacketSize
                get_buffer = _vcall(capture, 3, [ctypes.c_void_p] * 5)  # GetBuffer
                release_buffer = _vcall(capture, 4, [ctypes.c_uint])  # ReleaseBuffer
                _vcall(client, 10, [])()  # Start

                carry = np.zeros(0, dtype=np.float32)
                first = True
                last_data = time.monotonic()
                dbg = {"pkts": 0, "frames": 0, "zframes": 0, "nul": 0, "emitted": 0} \
                    if getattr(self, "_debug", False) else None
                self._dbg = dbg
                ready.set()
                while not stop.is_set():
                    size = ctypes.c_uint()
                    get_next(ctypes.byref(size))
                    if size.value == 0:
                        now = time.monotonic()
                        if now - last_data > 0.25:
                            # periferica silenziosa: riempie di zero per non
                            # simulare un buco di cattura
                            zeros = int((now - last_data) * SAMPLE_RATE)
                            zeros -= zeros % blocksize
                            if zeros > 0:
                                last_data += zeros / float(SAMPLE_RATE)
                                for _ in range(zeros // blocksize):
                                    callback(np.zeros(blocksize, dtype=np.float32))
                        time.sleep(0.01)
                        continue
                    gained = 0.0
                    while size.value > 0:
                        if dbg is not None:
                            dbg["pkts"] += 1
                        data = ctypes.c_void_p()
                        frames = ctypes.c_uint()
                        flags = ctypes.c_ulong()
                        get_buffer(
                            ctypes.byref(data),
                            ctypes.byref(frames),
                            ctypes.byref(flags),
                            None,
                            None,
                        )
                        n = frames.value
                        mono = None
                        if n and data.value:
                            raw = ctypes.string_at(data, n * align)
                            block = np.frombuffer(raw, dtype=dtype).reshape(n, channels)
                            mono = block.mean(axis=1) if channels > 1 else block[:, 0]
                            mono = np.asarray(mono, dtype=np.float32)
                            if not is_float:
                                mono = mono / 32768.0
                        elif n:  # SILENT: ppData puo' essere NULL
                            mono = np.zeros(n, dtype=np.float32)
                        if mono is not None:
                            if dbg is not None:
                                dbg["frames"] += n
                            gained += n / float(src_rate)
                            if flags.value & AUDCLNT_BUFFERFLAGS_SILENT:
                                mono = np.zeros_like(mono)
                            if first:
                                # il primo pacchetto riporta sempre discontinuity
                                flags.value &= ~AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY
                                first = False
                            if flags.value & AUDCLNT_BUFFERFLAGS_DATA_DISCONTINUITY:
                                self.discontinuities += 1
                                if on_lost is not None:
                                    on_lost()
                            release_buffer(n)
                            if src_rate != SAMPLE_RATE:
                                mono = _resample(mono, src_rate)
                            carry = np.concatenate((carry, mono)) if carry.size else mono
                            # emissione immediata: sotto carico il driver non
                            # resta mai a size==0, aspettare lo zero bloccherebbe
                            # la callback a tempo indefinito
                            while len(carry) >= blocksize:
                                if dbg is not None:
                                    dbg["emitted"] += 1
                                callback(np.ascontiguousarray(
                                    carry[:blocksize], dtype=np.float32))
                                carry = carry[blocksize:]
                        size = ctypes.c_uint()
                        get_next(ctypes.byref(size))
                    # avanzamento ancorato all'audio davvero consumato: cosi'
                    # la sintesi zero non conta due volte il tempo di drain
                    last_data = min(time.monotonic(), last_data + gained)
            finally:
                _release(device)
        except Exception as exc:
            if ready.is_set():
                log.warning("loopback nativo interrotto: %s", exc)
                if on_error is not None:
                    on_error("loopback interrotto: %s" % exc, True)
            else:
                self._failure = exc if isinstance(exc, WasapiError) else WasapiError(str(exc))
            try:
                if client is not None:
                    _vcall(client, 11, [])()  # Stop
            except Exception:
                pass
        finally:
            _release(capture)
            _release(client)
            _release(enum)
            if not ready.is_set():
                ready.set()
