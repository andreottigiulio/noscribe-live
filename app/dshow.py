"""DirectShow system-audio capture through an ffmpeg subprocess.

Uses the "virtual-audio-capturer" device of screen-capture-recorder (the same
one ShareX records system audio with), or any other DirectShow audio device.
ffmpeg does the capture in its own thread and we read 16 kHz mono PCM from
stdout; a Python-thread stall only grows the pipe/ffmpeg buffer instead of
dropping words as with a small WASAPI ring.
"""

import collections
import hashlib
import logging
import os
import re
import subprocess
import threading
import time

import numpy as np

import download as download_mod
import ffmpeg as ffmpeg_mod

log = logging.getLogger("dshow")

SAMPLE_RATE = 16000
CREATE_NO_WINDOW = 0x08000000
LIST_TIMEOUT = 10.0
START_TIMEOUT = 6.0

_DEVICE_LINE = re.compile(r'^\s*"(.+?)"')

# Prefer the capture filter that mirrors system audio.
PREFERRED = ("virtual-audio-capturer", "stereo mix", "virtual", "mix")

# screen-capture-recorder (open source, Inno Setup) registers the
# "virtual-audio-capturer" DirectShow filter that mirrors system audio.
SCRCAP_VERSION = "0.13.3"
SCRCAP_URL = (
    "https://github.com/rdp/screen-capture-recorder-to-video-windows-free/"
    "releases/download/v0.13.3/Setup.Screen.Capturer.Recorder.v0.13.3.exe"
)
SCRCAP_SHA256 = "263e1bfdfc057beff5553fe6398ff0c578f95f33469175a924d8395dc03d85ae"
SCRCAP_SIZE = 58130654
INSTALL_TIMEOUT = 900.0



_last_list_error = ""


class DShowError(RuntimeError):
    pass


def last_list_error():
    """Last ffmpeg stderr reason for an empty device list ("" if none)."""
    return _last_list_error


def list_error_text(stderr_text):
    """Extract the ffmpeg line that explains an empty DirectShow device list.

    The final «Error opening input file dummy» line is expected (dummy is just a
    placeholder for -list_devices) and must not hide the real reason.
    """
    candidates = []
    for raw in (stderr_text or "").splitlines():
        text = raw.split("]", 1)[-1].strip() if raw.lstrip().startswith("[") else raw.strip()
        low = text.lower()
        if "dummy" in low or "immediate exit" in low:
            continue
        if "could not enumerate audio" in low:
            return text
        if "could not enumerate" in low or "error" in low or "failed" in low:
            candidates.append(text)
    return candidates[-1] if candidates else ""


def list_output_tail(stderr_text, limit=6):
    """Last non-empty ffmpeg lines, without context prefixes, for diagnostics."""
    lines = []
    for raw in (stderr_text or "").splitlines():
        text = raw.split("]", 1)[-1].strip() if raw.lstrip().startswith("[") else raw.strip()
        if text and "immediate exit" not in text.lower():
            lines.append(text)
    return lines[-limit:]


def _ffmpeg_exe():
    exe = ffmpeg_mod.ffmpeg_path()
    if exe is None:
        raise DShowError(
            "ffmpeg non installato: premi Avvia per scaricarlo (una tantum)"
        )
    return exe


def parse_devices(stderr_text):
    """Extract audio device names from `ffmpeg -list_devices true` output.

    Old ffmpeg groups devices under «DirectShow audio devices» headers; newer
    builds (7.x) print flat «"name" (audio)» lines, so honour the suffix too.
    """
    devices = []
    seen = set()
    section = None
    for raw in (stderr_text or "").splitlines():
        line = raw.split("]", 1)[1] if "]" in raw else raw
        low = line.lower()
        if "directshow audio devices" in low:
            section = "audio"
            continue
        if "directshow video devices" in low:
            section = "video"
            continue
        match = _DEVICE_LINE.match(line)
        if not match:
            continue
        if "(audio" in low:
            kind = "audio"
        elif "(video" in low:
            kind = "video"
        else:
            kind = section
        if kind != "audio":
            continue
        name = match.group(1).strip()
        if not name or name in seen:
            continue
        seen.add(name)
        devices.append({"index": name, "name": name, "api": "DirectShow"})
    return devices


def list_devices():
    """Enumerate DirectShow audio devices (raises DShowError if ffmpeg is absent)."""
    if os.name != "nt":
        return []
    exe = _ffmpeg_exe()
    args = [exe, "-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"]
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            timeout=LIST_TIMEOUT,
            creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise DShowError("ffmpeg non risponde: elenco dispositivi DirectShow") from exc
    except OSError as exc:
        raise DShowError("ffmpeg non avviato: %s" % exc) from exc
    # -list_devices always exits non-zero ("Immediate exit requested")
    text = (proc.stderr or b"").decode("utf-8", "replace")
    devices = parse_devices(text)
    global _last_list_error
    _last_list_error = "" if devices else list_error_text(text)
    log.info("dispositivi DirectShow: %s", [d["name"] for d in devices] or "nessuno")
    if not devices:
        log.info("ffmpeg: %s", _last_list_error or " | ".join(list_output_tail(text)))
    return devices


def guess_device(devices):
    if not devices:
        return None
    for hint in PREFERRED:
        for dev in devices:
            if hint in dev["name"].lower():
                return dev["index"]
    return devices[0]["index"]


def installer_path():
    return os.path.join(ffmpeg_mod.TOOLS_DIR, "screen-capture-recorder-setup.exe")


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def installer_ready():
    path = installer_path()
    try:
        if os.path.getsize(path) != SCRCAP_SIZE:
            return False
        return _sha256(path) == SCRCAP_SHA256
    except OSError:
        return False


def ensure_installer(progress=None):
    """Download the verified screen-capture-recorder setup, once."""
    path = installer_path()
    if installer_ready():
        return path
    part = path + ".part"
    download_mod.download(SCRCAP_URL, part, progress)
    try:
        size = os.path.getsize(part)
        if size != SCRCAP_SIZE:
            raise DShowError(
                "installer incompleto: %d byte (attesi %d)" % (size, SCRCAP_SIZE)
            )
        digest = _sha256(part)
        if digest != SCRCAP_SHA256:
            raise DShowError("checksum dell'installer non valido: %s" % digest)
        os.replace(part, path)
    except Exception:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    log.info("installer screen-capture-recorder scaricato in %s", path)
    return path


INSTALL_DIRS = (
    os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                 "Screen Capturer Recorder"),
    os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                 "Screen Capturer Recorder"),
)


def filter_dlls():
    """Existing audio_sniffer DLLs installed by screen-capture-recorder."""
    found = []
    for base in INSTALL_DIRS:
        for name, bits in (("audio_sniffer.dll", 32), ("audio_sniffer-x64.dll", 64)):
            path = os.path.join(base, "vendor", "virtual-audio", name)
            if os.path.isfile(path):
                found.append((path, bits))
    return found


def _regsvr_targets():
    """(dll path, matching regsvr32) pairs for both install dirs and bitnesses."""
    targets = []
    for base in (r"%ProgramFiles(x86)%", r"%ProgramFiles%"):
        for name, regsvr in (
            ("audio_sniffer.dll", r"%SystemRoot%\SysWOW64\regsvr32.exe"),
            ("audio_sniffer-x64.dll", r"%SystemRoot%\System32\regsvr32.exe"),
        ):
            dll_path = base + r"\Screen Capturer Recorder\vendor\virtual-audio" + "\\" + name
            targets.append((dll_path, regsvr))
    return targets


def _registration_lines():
    lines = []
    for dll_path, regsvr in _regsvr_targets():
        lines.append(
            'if exist "%s" if exist "%s" call :reg "%s" "%s"'
            % (dll_path, regsvr, regsvr, dll_path)
        )
    return lines


def _registration_subroutine():
    return [
        ":reg",
        'set "FOUND=1"',
        '"%~1" /s "%~2"',
        'if errorlevel 1 set "FAIL=1"',
        "exit /b 0",
    ]


def _write_script(name, lines):
    os.makedirs(ffmpeg_mod.TOOLS_DIR, exist_ok=True)
    script_path = os.path.join(ffmpeg_mod.TOOLS_DIR, name)
    with open(script_path, "w", encoding="ascii", newline="\r\n") as fh:
        fh.write("\r\n".join(lines) + "\r\n")
    return script_path


def install_script(path=None):
    """Write a .cmd that installs the setup and registers both filter bitnesses.

    The vendor setup registers the filters with the 32-bit regsvr32 only, so a
    64-bit ffmpeg (ours) cannot see «virtual-audio-capturer»; this re-registers
    the x64 DLL with the 64-bit regsvr32 after the silent install. Exit code 4
    means the setup ran but a registration failed.
    """
    path = path or installer_path()
    lines = [
        "@echo off", "setlocal", 'set "FOUND="', 'set "FAIL="',
        "echo Installazione screen-capture-recorder",
        '"%s" /SILENT /SUPPRESSMSGBOXES /NORESTART' % path,
        'set "RC=%ERRORLEVEL%"',
    ]
    lines += _registration_lines()
    lines += [
        'if not "%RC%"=="0" exit /b %RC%',
        "if not defined FOUND exit /b 3",
        "if defined FAIL exit /b 4",
        "exit /b 0",
    ]
    lines += _registration_subroutine()
    return _write_script("scrcap-install.cmd", lines)


def register_script():
    """Write a .cmd that only re-registers the filter DLLs.

    Exit codes: 0 ok, 3 DLL not found, 4 regsvr32 failed.
    """
    lines = ["@echo off", "setlocal", 'set "FOUND="', 'set "FAIL="']
    lines += _registration_lines()
    lines += [
        'if not defined FOUND exit /b 3',
        'if defined FAIL exit /b 4',
        "exit /b 0",
    ]
    lines += _registration_subroutine()
    return _write_script("scrcap-register.cmd", lines)


def _run_elevated_cmd(script_path, timeout):
    script = (
        "$p = Start-Process -FilePath $env:ComSpec -Verb RunAs "
        "-ArgumentList @('/c', ('\"{0}\"' -f $env:NOSCRIBE_SCRIPT)) "
        "-Wait -PassThru -WindowStyle Hidden; exit $p.ExitCode"
    )
    env = dict(os.environ, NOSCRIBE_SCRIPT=script_path)
    try:
        proc = subprocess.run(
            [
                "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-Command", script,
            ],
            env=env,
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise DShowError("comando elevato non terminato entro %.0f s" % timeout) from exc
    return proc.returncode


def run_installer(path=None, timeout=INSTALL_TIMEOUT):
    """Install elevated (UAC) and register the x64/x86 audio filters; returns the exit code."""
    if os.name != "nt":
        raise DShowError("L'installazione DirectShow è disponibile solo su Windows")
    path = path or installer_path()
    if not installer_ready():
        raise DShowError("installer screen-capture-recorder assente o non valido")
    script_path = install_script(path)
    try:
        code = _run_elevated_cmd(script_path, timeout)
    finally:
        try:
            os.remove(script_path)
        except OSError:
            pass
    log.info("installer screen-capture-recorder: codice %s", code)
    return code


def register_filters(timeout=120):
    """Re-register the filter DLLs elevated (UAC); 0 ok, 3 DLL missing, 4 regsvr32 failed."""
    if os.name != "nt":
        raise DShowError("La registrazione DirectShow è disponibile solo su Windows")
    if not filter_dlls():
        return 3
    script_path = register_script()
    try:
        code = _run_elevated_cmd(script_path, timeout)
    finally:
        try:
            os.remove(script_path)
        except OSError:
            pass
    log.info("registrazione filtri audio_sniffer: codice %s", code)
    return code


def _boost_thread():
    if os.name != "nt":
        return
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        # c_void_p(-2) = GetCurrentThread(): un int 32-bit troncato è invalido
        if not kernel32.SetThreadPriority(ctypes.c_void_p(-2), 2):  # HIGHEST
            log.warning("SetThreadPriority HIGHEST non applicato")
    except Exception:
        log.exception("SetThreadPriority fallita")


def _drain_stderr(pipe, sink):
    try:
        for line in pipe:
            text = line.decode("utf-8", "replace").strip()
            if text:
                sink.append(text)
                log.debug("ffmpeg: %s", text)
    except Exception:
        pass


class DShowCapture:
    """Read PCM from `ffmpeg -f dshow` and deliver float32 mono blocks."""

    def __init__(self):
        self._stop = None
        self._thread = None
        self._err_thread = None
        self._proc = None

    def start(self, device, callback, blocksize=1600, on_error=None):
        if os.name != "nt":
            raise DShowError("DirectShow è disponibile solo su Windows")
        exe = _ffmpeg_exe()
        block_bytes = max(320, int(blocksize) * 2)  # mono s16le
        args = [
            exe, "-hide_banner", "-loglevel", "error", "-nostdin",
            "-rtbufsize", "64M",
            "-f", "dshow", "-i", "audio=%s" % device,
            "-ac", "1", "-ar", str(SAMPLE_RATE),
            "-f", "s16le", "pipe:1",
        ]
        stop = threading.Event()
        self._stop = stop
        errors = collections.deque(maxlen=20)
        try:
            proc = subprocess.Popen(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=CREATE_NO_WINDOW,
            )
        except OSError as exc:
            raise DShowError("ffmpeg non avviato: %s" % exc) from exc
        self._proc = proc
        self._err_thread = threading.Thread(
            target=_drain_stderr, args=(proc.stderr, errors), daemon=True
        )
        self._err_thread.start()
        first = threading.Event()

        def run():
            _boost_thread()
            try:
                while not stop.is_set():
                    chunk = proc.stdout.read(block_bytes)
                    if not chunk or stop.is_set():
                        break
                    samples = np.frombuffer(chunk, dtype="<i2")
                    if not len(samples):
                        continue
                    callback(
                        np.ascontiguousarray(samples.astype(np.float32) / 32768.0)
                    )
                    first.set()
            except Exception as exc:
                errors.append("lettura: %s" % exc)
            finally:
                if proc.poll() is None:
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                # before the first block, start() reports the error itself
                if not stop.is_set() and first.is_set():
                    _fail(errors, on_error)

        self._thread = threading.Thread(target=run, daemon=True)
        self._thread.start()
        deadline = time.time() + START_TIMEOUT
        while not first.is_set() and proc.poll() is None and time.time() < deadline:
            time.sleep(0.05)
        if not first.is_set():
            self.stop()
            tail = " | ".join(errors) or "nessun audio ricevuto"
            raise DShowError("avvio DirectShow fallito (%s): %s" % (device, tail))
        log.info("dshow open: device=%s sr=%s", device, SAMPLE_RATE)

    def stop(self):
        stop, self._stop = self._stop, None
        if stop is not None:
            stop.set()
        proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout=2.0)
        if proc is not None:
            if proc.poll() is None:
                try:
                    proc.kill()
                except Exception:
                    pass
            try:
                proc.wait(timeout=2.0)
            except Exception:
                pass
        err_thread, self._err_thread = self._err_thread, None
        if err_thread is not None:
            err_thread.join(timeout=1.0)
        if proc is not None:
            for pipe in (proc.stdout, proc.stderr):
                try:
                    if pipe is not None:
                        pipe.close()
                except Exception:
                    pass


def _fail(errors, on_error):
    tail = " | ".join(list(errors)[-4:]) or "ffmpeg si è chiuso"
    log.warning("cattura DirectShow interrotta: %s", tail)
    if on_error is not None:
        on_error("cattura DirectShow interrotta: %s" % tail, True)
