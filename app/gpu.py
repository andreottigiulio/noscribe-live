"""GPU e VRAM senza assumere il produttore della scheda.

Il programma e' pubblico: gira su PC con NVIDIA, AMD, Intel (o senza GPU), in
qualsiasi lingua di Windows. Per questo si appoggia a tre vie, tutte opzionali
e tutte che falliscono in silenzio:

  1. NVML  (nvml.dll / libnvidia-ml.so.1)  -> nome, uso %, VRAM usata/totale.
     NVIDIA, caricata con ctypes: nessun pacchetto da installare.
  2. Contatori di prestazioni Windows      -> uso e VRAM dedicata del NSO
     (\\GPU Engine(pid_..._luid_...)).  Funziona con qualsiasi driver WDDM e,
     usando PdhAddEnglishCounterW, anche su Windows in italiano.
  3. nvidia-smi                            -> ultimo tentativo se NVML non parte.

Se nessuna funziona il pannello scrive "non rilevata": mostrare zeri inventati
sarebbe peggio che non mostrare il numero.
"""
import ctypes
import ctypes.util
import os
import shutil
import subprocess
import time

MB = 1024.0 * 1024.0
PDH_FMT_DOUBLE = 0x00000200
PDH_MORE_DATA = 0x800007D2
PDH_NO_DATA = 0x800007D5
PDH_CSTATUS_VALID_DATA = 0x0
RETRY_AFTER = 60.0          # secondi prima di riprovare una via fallita
PDH_MAX_ITEMS = 256           # istanze del nostro processo: poche, ma limitate


def _fail(source, detail=""):
    return {"source": source, "error": detail or "non disponibile"}


# ------------------------------------------------------------------ NVML ----
class _NvmlMemory(ctypes.Structure):
    _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong),
                ("used", ctypes.c_ulonglong)]


class _NvmlUtil(ctypes.Structure):
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _NvmlProc(ctypes.Structure):
    _fields_ = [("pid", ctypes.c_uint),
                ("used_memory", ctypes.c_ulonglong),
                ("cuda_instance_id", ctypes.c_uint),
                ("compute_instance_id", ctypes.c_uint)]


class Nvml:
    source = "NVIDIA NVML"

    def __init__(self):
        self.lib = None
        self.handle = None
        self.name = ""
        self.open()

    def open(self):
        names = ["nvml.dll"] if os.name == "nt" else \
            ["libnvidia-ml.so.1", "libnvidia-ml.so"]
        for n in names + [ctypes.util.find_library("nvml" if os.name == "nt"
                                                   else "nvidia-ml") or ""]:
            if not n:
                continue
            try:
                self.lib = ctypes.CDLL(n)
                break
            except OSError:
                continue
        if self.lib is None:
            raise OSError("libreria NVML assente")
        if self.lib.nvmlInit_v2() != 0:
            raise OSError("nvmlInit fallita")
        count = ctypes.c_uint(0)
        if self.lib.nvmlDeviceGetCount_v2(ctypes.byref(count)) != 0 or not count.value:
            raise OSError("nessun dispositivo NVIDIA")
        h = ctypes.c_void_p()
        if self.lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(h)) != 0:
            raise OSError("handle dispositivo non disponibile")
        self.handle = h
        buf = ctypes.create_string_buffer(96)
        if self.lib.nvmlDeviceGetName(h, buf, 96) == 0:
            self.name = buf.value.decode("utf-8", "replace")

    def sample(self):
        util = _NvmlUtil()
        if self.lib.nvmlDeviceGetUtilizationRates(self.handle, ctypes.byref(util)) != 0:
            util.gpu = 0
        mem = _NvmlMemory()
        if self.lib.nvmlDeviceGetMemoryInfo(self.handle, ctypes.byref(mem)) != 0:
            return None
        out = {
            "source": self.source,
            "name": self.name or "NVIDIA",
            "util": float(util.gpu),
            "vram_used_mb": mem.used / MB,
            "vram_total_mb": mem.total / MB,
            "vram_app_mb": None,
        }
        # memoria del nostro processo, quando NVML la espone
        try:
            n = ctypes.c_uint(0)
            r = self.lib.nvmlDeviceGetComputeRunningProcesses_v2(
                self.handle, ctypes.byref(n), None)
            if r in (0, 2) and n.value:   # 2 = NVML_ERROR_INSUFFICIENT_SIZE
                arr = (_NvmlProc * n.value)()
                if self.lib.nvmlDeviceGetComputeRunningProcesses_v2(
                        self.handle, ctypes.byref(n), arr) == 0:
                    pid = os.getpid()
                    mine = sum(p.used_memory for p in arr if p.pid == pid
                               and p.used_memory)
                    if mine:
                        out["vram_app_mb"] = mine / MB
        except Exception:
            pass
        return out


class _PdhValue(ctypes.Structure):
    """PDH_FMT_COUNTERVALUE (x64: 32 byte, la union finale e' allineata a 8)."""
    _fields_ = [("CStatus", ctypes.c_uint32),
                ("Type", ctypes.c_int32),
                ("DoubleValue", ctypes.c_double),
                ("LongValue", ctypes.c_int32),
                ("u", ctypes.c_void_p)]


class _PdhItem(ctypes.Structure):
    """PDH_FMT_COUNTERVALUE_ITEM_W (x64: 40 byte)."""
    _fields_ = [("pCounterName", ctypes.c_wchar_p), ("FmtValue", _PdhValue)]


# ------------------------------------------------------------------- PDH ----
class Pdh:
    """Uso GPU e VRAM dedicata del nostro processo dai contatori di Windows."""

    source = "contatori Windows"

    def __init__(self):
        if os.name != "nt":
            raise OSError("contatori disponibili solo su Windows")
        self.lib = ctypes.WinDLL("pdh.dll")
        for fn in ("PdhOpenQueryW", "PdhAddEnglishCounterW", "PdhCollectQueryData",
                   "PdhGetFormattedCounterArrayW", "PdhCloseQuery"):
            getattr(self.lib, fn).restype = ctypes.c_uint32
        self.hq = ctypes.c_void_p()
        if self.lib.PdhOpenQueryW(None, 0, ctypes.byref(self.hq)) != 0:
            raise OSError("PdhOpenQuery fallita")
        pid = os.getpid()
        self.util = self._counter(
            r"\GPU Engine(pid_%d_luid_*eng_*)\Utilization Percentage" % pid)
        self.mem = self._counter(
            r"\GPU Process Memory(pid_%d_luid_*)\Dedicated Usage" % pid)
        if self.util is None and self.mem is None:
            raise OSError("nessun contatore GPU presente")

    def _counter(self, path):
        hc = ctypes.c_void_p()
        if self.lib.PdhAddEnglishCounterW(self.hq, path, 0, ctypes.byref(hc)) != 0:
            return None
        return hc

    def _read(self, hc):
        """Somma dei valori delle istanze del nostro PID, o None.

        L'array e' letto con le strutture PDH vere: la dimensione viene chiesta
        due volte (prima con buffer nullo) e il numero di istanze e' limitato,
        perche' un driver che ne dichiara troppe non deve corrompere la memoria.
        """
        if self.lib.PdhCollectQueryData(self.hq) == PDH_NO_DATA:
            return 0.0          # GPU presente ma il nostro processo non la usa
        items = ctypes.c_uint32(0)
        size = ctypes.c_uint32(0)
        r = self.lib.PdhGetFormattedCounterArrayW(hc, PDH_FMT_DOUBLE,
                                                  ctypes.byref(items),
                                                  ctypes.byref(size), None)
        if r == PDH_NO_DATA or not items.value:
            return 0.0
        if r not in (0, PDH_MORE_DATA):
            return None
        n = min(items.value, PDH_MAX_ITEMS)
        need = n * ctypes.sizeof(_PdhItem)
        buf = (ctypes.c_ubyte * max(need, size.value))()
        size2 = ctypes.c_uint32(ctypes.sizeof(buf))
        if self.lib.PdhGetFormattedCounterArrayW(hc, PDH_FMT_DOUBLE,
                                                 ctypes.byref(items),
                                                 ctypes.byref(size2), buf) != 0:
            return None
        count = min(items.value, n, size2.value // ctypes.sizeof(_PdhItem))
        if count <= 0:
            return 0.0
        arr = (_PdhItem * count).from_buffer(buf)
        return sum(it.FmtValue.DoubleValue for it in arr
                   if it.FmtValue.CStatus == PDH_CSTATUS_VALID_DATA)

    def sample(self):
        util = self._read(self.util) if self.util else None
        mem = self._read(self.mem) if self.mem else None
        if util is None and mem is None:
            return None
        return {
            "source": self.source,
            "name": "GPU di sistema",
            "util": min(100.0, util or 0.0),
            "vram_used_mb": (mem or 0.0) / MB,
            "vram_total_mb": None,
            "vram_app_mb": (mem or 0.0) / MB,
        }


# ------------------------------------------------------------- nvidia-smi ----
class NvidiaSmi:
    source = "nvidia-smi"

    def __init__(self):
        self.exe = shutil.which("nvidia-smi")
        if not self.exe:
            raise OSError("nvidia-smi non installato")

    def sample(self):
        try:
            out = subprocess.run(
                [self.exe, "--query-gpu=name,utilization.gpu,memory.used,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3,
                creationflags=0x08000000 if os.name == "nt" else 0).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) < 4:
                continue
            try:
                return {"source": self.source, "name": parts[0],
                        "util": float(parts[1]), "vram_used_mb": float(parts[2]),
                        "vram_total_mb": float(parts[3]), "vram_app_mb": None}
            except ValueError:
                continue
        return None


class GpuSampler:
    """Una sola via alla volta, scelta al primo successo e riaperta se muore."""

    CANDIDATES = (Nvml, Pdh, NvidiaSmi)

    def __init__(self, candidates=None):
        self._candidates = candidates or self.CANDIDATES
        self.active = None
        self.dead = {}
        self.notes = []

    def sample(self):
        """Ritorna dict GPU oppure None se la macchina non espone nulla."""
        now = time.time()
        if self.active is not None:
            try:
                out = self.active.sample()
            except Exception as exc:
                self.notes.append("%s: %s" % (self.active.source, exc))
                out = None
            if out is not None:
                return out
            self.dead[self.active.source] = now + RETRY_AFTER
            self.active = None
        for cls in self._candidates:
            if self.active is not None:
                break
            if cls.source in self.dead and now < self.dead[cls.source]:
                continue
            try:
                obj = cls()
            except Exception as exc:
                self.dead[cls.source] = now + RETRY_AFTER
                self.notes.append("%s: %s" % (cls.source, exc))
                continue
            try:
                out = obj.sample()
            except Exception as exc:
                self.dead[cls.source] = now + RETRY_AFTER
                self.notes.append("%s: %s" % (cls.source, exc))
                continue
            if out is not None:
                self.active = obj
                return out
        return None
