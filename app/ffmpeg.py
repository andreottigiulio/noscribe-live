import logging
import os
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile

import config

log = logging.getLogger("ffmpeg")

DOWNLOAD_URL = (
    "https://github.com/BtbN/FFmpeg-Builds/releases/latest/download/"
    "ffmpeg-master-latest-win64-gpl.zip"
)
TOOLS_DIR = os.path.join(config.BASE_DIR, "tools")
FFMPEG_DIR = os.path.join(TOOLS_DIR, "ffmpeg")
FFMPEG_EXE = os.path.join(FFMPEG_DIR, "ffmpeg.exe")


class FFmpegError(RuntimeError):
    pass


def ffmpeg_path():
    if os.path.isfile(FFMPEG_EXE):
        return FFMPEG_EXE
    return shutil.which("ffmpeg")


def is_ready():
    return ffmpeg_path() is not None


def download_ffmpeg(progress=None):
    os.makedirs(TOOLS_DIR, exist_ok=True)
    archive = os.path.join(TOOLS_DIR, "ffmpeg-download.zip")
    try:
        request = urllib.request.Request(
            DOWNLOAD_URL, headers={"User-Agent": "noScribeLive/1.0"}
        )
        with urllib.request.urlopen(request, timeout=30) as response, open(archive, "wb") as fh:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = response.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
        _extract(archive)
    except Exception as exc:
        raise FFmpegError("download ffmpeg fallito: %s" % exc) from exc
    finally:
        if os.path.exists(archive):
            os.remove(archive)
    log.info("ffmpeg portatile installato in %s", FFMPEG_DIR)


def _extract(archive):
    staging = tempfile.mkdtemp(dir=TOOLS_DIR, prefix="ffmpeg-extract-")
    try:
        with zipfile.ZipFile(archive) as zf:
            for name in zf.namelist():
                if name.startswith(("/", "\\")) or ".." in name.replace("\\", "/").split("/"):
                    raise FFmpegError("archivio ffmpeg non valido: %s" % name)
            zf.extractall(staging)
        bin_dir = None
        for root, _dirs, files in os.walk(staging):
            if "ffmpeg.exe" in files and os.path.basename(root).lower() == "bin":
                bin_dir = root
                break
        if bin_dir is None:
            raise FFmpegError("ffmpeg.exe non trovato nell'archivio")
        if os.path.isdir(FFMPEG_DIR):
            shutil.rmtree(FFMPEG_DIR)
        os.makedirs(FFMPEG_DIR)
        for name in os.listdir(bin_dir):
            if name.lower() == "ffmpeg.exe" or name.lower().endswith(".dll"):
                shutil.copy2(os.path.join(bin_dir, name), os.path.join(FFMPEG_DIR, name))
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def remove_ffmpeg():
    if os.path.isdir(FFMPEG_DIR):
        shutil.rmtree(FFMPEG_DIR)
        return True
    return False


def ffmpeg_size():
    total = 0
    for root, _dirs, files in os.walk(FFMPEG_DIR):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def build_command(exe, mode, video, output, srt_name="subs.srt"):
    """Return the ffmpeg argv for burn-in or soft subtitle track."""
    if mode not in ("burn", "soft"):
        raise ValueError("modalità ffmpeg non valida: %s" % mode)
    args = [exe, "-nostdin", "-y", "-progress", "pipe:1", "-nostats", "-i", video]
    if mode == "burn":
        args += ["-vf", "subtitles=" + srt_name, "-c:a", "copy"]
    else:
        args += ["-i", srt_name, "-map", "0", "-map", "1", "-c", "copy"]
        args += ["-c:s", "srt" if output.lower().endswith(".mkv") else "mov_text"]
    args.append(output)
    return args


def parse_progress(line):
    line = (line or "").strip()
    if line.startswith("out_time=") and line != "out_time=N/A":
        return line[len("out_time="):]
    if line.startswith("speed=") and line != "speed=N/A":
        return "velocità " + line[len("speed="):]
    return None


def render(mode, video, output, srt_text, progress=None):
    exe = ffmpeg_path()
    if exe is None:
        raise FFmpegError("ffmpeg non trovato")
    if not os.path.isfile(video):
        raise FFmpegError("video non trovato: %s" % video)
    workdir = tempfile.mkdtemp(prefix="noscribe-subs-")
    try:
        with open(os.path.join(workdir, "subs.srt"), "w", encoding="utf-8") as fh:
            fh.write(srt_text)
        args = build_command(exe, mode, os.path.abspath(video), os.path.abspath(output))
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            args,
            cwd=workdir,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=creationflags,
        )
        tail = []
        for line in proc.stdout:
            if len(tail) >= 40:
                del tail[0]
            tail.append(line.rstrip())
            info = parse_progress(line)
            if info and progress is not None:
                progress(info)
        code = proc.wait()
        if code != 0:
            raise FFmpegError(
                "ffmpeg ha restituito %s\n%s" % (code, "\n".join(tail[-12:]))
            )
    except FFmpegError:
        raise
    except Exception as exc:
        raise FFmpegError("ffmpeg non avviato: %s" % exc) from exc
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    return output
