"""File downloads: wget first (resume/retry), then curl, then urllib."""
import logging
import os
import shutil
import subprocess
import time
import urllib.request

log = logging.getLogger("download")

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class DownloadError(RuntimeError):
    pass


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _tool(name):
    return shutil.which(name)


def _run(args, dest, progress):
    proc = subprocess.Popen(
        args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        errors="replace",
        creationflags=_CREATE_NO_WINDOW,
    )
    last = 0.0
    while proc.poll() is None:
        if progress is not None and time.time() - last > 0.3:
            last = time.time()
            progress(_size(dest), 0)
        time.sleep(0.1)
    err = (proc.stderr.read() or "").strip() if proc.stderr else ""
    if proc.stderr is not None:
        proc.stderr.close()
    if progress is not None:
        progress(_size(dest), 0)
    if proc.returncode != 0:
        raise DownloadError(
            "%s: codice %s%s" % (
                os.path.basename(args[0]), proc.returncode,
                (" · " + err[-300:]) if err else "",
            )
        )


def _urllib(url, dest, progress):
    if os.path.exists(dest):
        os.remove(dest)
    request = urllib.request.Request(url, headers={"User-Agent": "noScribeLive/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response, open(dest, "wb") as fh:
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


def download(url, dest, progress=None):
    """Download url to dest; raises DownloadError if every tool fails."""
    dest = os.path.abspath(dest)
    folder = os.path.dirname(dest)
    if folder:
        os.makedirs(folder, exist_ok=True)
    errors = []

    wget = _tool("wget")
    if wget:
        try:
            log.info("download con wget: %s", url)
            _run(
                [wget, "-c", "-q", "--tries=3", "--timeout=30", "-O", dest, url],
                dest, progress,
            )
            if _size(dest) > 0:
                return dest
            errors.append("wget: file vuoto")
        except (OSError, DownloadError) as exc:
            log.warning("wget non riuscito: %s", exc)
            errors.append(str(exc))

    curl = _tool("curl")
    if curl:
        try:
            log.info("download con curl: %s", url)
            _run(
                [curl, "-L", "-sS", "-C", "-", "--retry", "3", "--retry-delay", "2",
                 "--connect-timeout", "30", "-o", dest, url],
                dest, progress,
            )
            if _size(dest) > 0:
                return dest
            errors.append("curl: file vuoto")
        except (OSError, DownloadError) as exc:
            log.warning("curl non riuscito: %s", exc)
            errors.append(str(exc))

    try:
        log.info("download con urllib: %s", url)
        _urllib(url, dest, progress)
        if _size(dest) > 0:
            return dest
        errors.append("urllib: file vuoto")
    except Exception as exc:
        log.warning("urllib non riuscito: %s", exc)
        errors.append("urllib: %s" % exc)

    raise DownloadError("download fallito: %s\n%s" % (url, " | ".join(errors)))
