"""Simulated tests for DirectShow device parsing and ffmpeg PCM capture."""
import io
import os
import sys
import time

import numpy as np

base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, os.path.join(base, "app"))

import dshow  # noqa: E402

LIST_OUTPUT = """\
[dshow @ 0000019f4e6e7840] DirectShow video devices (some may be both video and audio devices)
[dshow @ 0000019f4e6e7840]  "screen-capture-recorder"
[dshow @ 0000019f4e6e7840]     Alternative name "@device_sw_{860BB310-5D01-11D0-BD3B-00A0C911CE86}\\{4EA69364}"
[dshow @ 0000019f4e6e7840] DirectShow audio devices
[dshow @ 0000019f4e6e7840]  "virtual-audio-capturer"
[dshow @ 0000019f4e6e7840]     Alternative name "@device_cm_{33D9A762-90C8-11D0-BD43-00A0C91E7D91}\\wave_{A0EF}"
[dshow @ 0000019f4e6e7840]  "Microfono (Realtek Audio)"
[dshow @ 0000019f4e6e7840]  "virtual-audio-capturer"
dummy: Immediate exit requested
"""


def test_parse_audio_section_only():
    devices = dshow.parse_devices(LIST_OUTPUT)
    assert [d["name"] for d in devices] == [
        "virtual-audio-capturer",
        "Microfono (Realtek Audio)",
    ], devices
    assert all(d["api"] == "DirectShow" for d in devices)
    assert devices[0]["index"] == "virtual-audio-capturer"
    print("OK parse elenca solo i dispositivi audio, senza duplicati")


def test_parse_empty_and_video_only():
    video_only = (
        '[dshow @ 1] DirectShow video devices\n[dshow @ 1]  "screen-capture-recorder"\n'
    )
    assert dshow.parse_devices(video_only) == []
    assert dshow.parse_devices("") == []
    print("OK parse senza audio -> lista vuota")


FLAT_LIST_OUTPUT = """\
[in#0 @ 0000024f] "USB2.0 FHD UVC WebCam" (video)
[in#0 @ 0000024f]   Alternative name "@device_pnp_\\\\?\\usb#vid_04f2#{65e8773d}\\global"
[in#0 @ 0000024f] "Microfono (USBAudio2.0)" (audio)
[in#0 @ 0000024f]   Alternative name "@device_cm_{33D9A762}\\wave_{3C504BF2}"
dummy: Immediate exit requested
"""


def test_parse_flat_format_with_suffix():
    devices = dshow.parse_devices(FLAT_LIST_OUTPUT)
    assert [d["name"] for d in devices] == ["Microfono (USBAudio2.0)"], devices
    assert devices[0]["api"] == "DirectShow"
    print("OK parse supporta l'elenco piatto dei ffmpeg recenti")


def test_guess_prefers_system_audio():
    devices = dshow.parse_devices(LIST_OUTPUT)
    assert dshow.guess_device(devices) == "virtual-audio-capturer"
    stereo = [{"index": "Stereo Mix (Realtek)", "name": "Stereo Mix (Realtek)"},
              {"index": "Mic", "name": "Mic"}]
    assert dshow.guess_device(stereo) == "Stereo Mix (Realtek)"
    assert dshow.guess_device([]) is None
    print("OK guess_device preferisce virtual-audio-capturer / Stereo Mix")


class FakeProc:
    def __init__(self, stdout=b"", stderr=b"", code=1):
        self.stdout = io.BytesIO(stdout)
        self.stderr = io.BytesIO(stderr)
        self._code = code
        self.returncode = None

    def poll(self):
        return self.returncode

    def terminate(self):
        if self.returncode is None:
            self.returncode = self._code

    def kill(self):
        self.returncode = -9

    def wait(self, timeout=None):
        if self.returncode is None:
            self.returncode = self._code
        return self.returncode


def with_fake_popen(proc, fn, seen_args=None):
    original_popen = dshow.subprocess.Popen
    original_exe = dshow._ffmpeg_exe
    dshow.subprocess.Popen = lambda *a, **k: (
        seen_args.extend(a[0]) if seen_args is not None else None, proc
    )[1]
    dshow._ffmpeg_exe = lambda: "ffmpeg"
    try:
        return fn()
    finally:
        dshow.subprocess.Popen = original_popen
        dshow._ffmpeg_exe = original_exe


def test_capture_delivers_blocks_and_reports_eof():
    pcm = np.arange(1600, dtype=np.int16).tobytes() * 2
    proc = FakeProc(stdout=pcm, stderr=b"[dshow @ 1] Device unplugged\n")
    blocks = []
    errors = []
    args = []
    capture = dshow.DShowCapture()
    with_fake_popen(
        proc,
        lambda: capture.start(
            "virtual-audio-capturer", blocks.append,
            on_error=lambda msg, fatal=False: errors.append((msg, fatal)),
        ),
        seen_args=args,
    )
    # subprocess bypasses the shell: quotes would stay inside the device name
    assert 'audio=virtual-audio-capturer' in args, args
    assert not any(a.startswith('audio="') for a in args), args
    deadline = time.time() + 2.0
    while len(errors) == 0 and time.time() < deadline:
        time.sleep(0.02)
    capture.stop()
    assert len(blocks) == 2, len(blocks)
    assert blocks[0].dtype == np.float32 and len(blocks[0]) == 1600
    assert abs(float(blocks[0][1]) - 1.0 / 32768.0) < 1e-7
    assert len(errors) == 1 and errors[0][1] is True, errors
    assert "Device unplugged" in errors[0][0], errors
    print("OK cattura DirectShow: blocchi float32 e stop fatale con motivo")


def test_capture_start_fails_with_ffmpeg_error():
    proc = FakeProc(stdout=b"", stderr=b"Could not run graph (sometimes due to antivirus)\n")
    original_timeout = dshow.START_TIMEOUT
    dshow.START_TIMEOUT = 0.2
    capture = dshow.DShowCapture()
    try:
        with_fake_popen(proc, lambda: capture.start("Missing device", lambda b: None))
    except dshow.DShowError as exc:
        assert "avvio DirectShow fallito" in str(exc), exc
        assert "Could not run graph" in str(exc), exc
    else:
        raise AssertionError("start doveva fallire")
    finally:
        dshow.START_TIMEOUT = original_timeout
    print("OK avvio DirectShow fallito riporta l'errore di ffmpeg")


def test_stop_is_idempotent():
    capture = dshow.DShowCapture()
    capture.stop()
    capture.stop()
    print("OK stop() ripetibile senza processi avviati")


def test_installer_guard_and_checksum():
    import hashlib
    import tempfile

    assert dshow.SCRCAP_URL.startswith("https://github.com/rdp/")
    assert len(dshow.SCRCAP_SHA256) == 64
    assert dshow.SCRCAP_SIZE == 58130654
    assert dshow.installer_path().endswith(".exe")

    tmpdir = tempfile.mkdtemp()
    fake = os.path.join(tmpdir, "setup.exe")
    original = dshow.installer_path
    dshow.installer_path = lambda: fake
    try:
        assert not dshow.installer_ready()
        with open(fake, "wb") as fh:
            fh.write(b"not the installer")
        assert not dshow.installer_ready()
        assert dshow._sha256(fake) == hashlib.sha256(b"not the installer").hexdigest()
        try:
            dshow.run_installer()
        except dshow.DShowError as exc:
            assert "assente o non valido" in str(exc), exc
        else:
            raise AssertionError("run_installer doveva rifiutare un installer non valido")
    finally:
        dshow.installer_path = original
        os.remove(fake)
        os.rmdir(tmpdir)
    print("OK installer: URL/sha pinnati e file corrotto rifiutato")


def test_install_script_registers_64bit():
    import tempfile

    tmp = tempfile.mkdtemp()
    original = dshow.ffmpeg_mod.TOOLS_DIR
    dshow.ffmpeg_mod.TOOLS_DIR = tmp
    try:
        path = dshow.install_script()
        assert path.endswith("scrcap-install.cmd"), path
        with open(path, "r", encoding="ascii") as fh:
            text = fh.read()
        assert "/SILENT" in text and "/SUPPRESSMSGBOXES" in text
        assert "System32\\regsvr32.exe" in text
        assert "SysWOW64\\regsvr32.exe" in text
        assert "audio_sniffer-x64.dll" in text
        assert "Screen Capturer Recorder" in text
        assert "exit /b 3" in text and "exit /b 4" in text
    finally:
        dshow.ffmpeg_mod.TOOLS_DIR = original
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)
    print("OK script di installazione registra i filtri 32 e 64 bit")


def test_list_error_text_picks_ffmpeg_reason():
    text = (
        "[in#0 @ 1] Could not enumerate video devices (or none found).\n"
        "[in#0 @ 1] Could not enumerate audio only devices (or none found).\n"
        "dummy: Error opening input file dummy.\n"
        "dummy: Immediate exit requested\n"
    )
    assert dshow.list_error_text(text) == (
        "Could not enumerate audio only devices (or none found)."
    )
    assert dshow.list_error_text("") == ""
    assert dshow.list_error_text("dummy: Error opening input file dummy.\n") == ""
    print("OK motivazione ffmpeg estratta ignorando l'input dummy")


def test_register_script_reports_outcome():
    import tempfile

    tmp = tempfile.mkdtemp()
    original = dshow.ffmpeg_mod.TOOLS_DIR
    dshow.ffmpeg_mod.TOOLS_DIR = tmp
    try:
        path = dshow.register_script()
        assert path.endswith("scrcap-register.cmd"), path
        with open(path, "r", encoding="ascii") as fh:
            text = fh.read()
        assert "exit /b 3" in text and "exit /b 4" in text
        assert 'call :reg' in text and 'if errorlevel 1 set "FAIL=1"' in text
        assert "audio_sniffer-x64.dll" in text and "System32\\regsvr32.exe" in text
    finally:
        dshow.ffmpeg_mod.TOOLS_DIR = original
        import shutil

        shutil.rmtree(tmp, ignore_errors=True)
    print("OK script di sola registrazione distingue DLL assenti e regsvr32 fallito")


test_parse_audio_section_only()
test_parse_empty_and_video_only()
test_parse_flat_format_with_suffix()
test_guess_prefers_system_audio()
test_capture_delivers_blocks_and_reports_eof()
test_capture_start_fails_with_ffmpeg_error()
test_stop_is_idempotent()
test_installer_guard_and_checksum()
test_install_script_registers_64bit()
test_list_error_text_picks_ffmpeg_reason()
test_register_script_reports_outcome()
print("dshow OK")
