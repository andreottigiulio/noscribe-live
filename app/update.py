"""Update check against GitHub releases and in-place update helpers."""
import json
import os
import re
import shutil
import urllib.request
import zipfile

APP_VERSION = "1.0.17"
REPO = "andreottigiulio/noscribe-live"
API_LATEST = "https://api.github.com/repos/%s/releases/latest" % REPO

_HEADERS = {
    "User-Agent": "noScribeLive/" + APP_VERSION,
    "Accept": "application/vnd.github+json",
}


class UpdateError(RuntimeError):
    pass


def version_key(text):
    match = re.match(r"^[vV]?(\d+(?:\.\d+)*)", str(text or "").strip())
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split("."))


def is_newer(latest, current=APP_VERSION):
    return version_key(latest) > version_key(current)


def latest_release(timeout=8):
    """Latest GitHub release with its zip asset, or None if incomplete."""
    request = urllib.request.Request(API_LATEST, headers=_HEADERS)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.loads(response.read().decode("utf-8"))
    tag = str(data.get("tag_name") or "")
    asset = None
    for item in data.get("assets") or []:
        name = str(item.get("name") or "")
        if name.startswith("noscribe-live-") and name.endswith(".zip"):
            asset = item
            break
    if not tag or asset is None:
        return None
    return {
        "version": tag.lstrip("vV"),
        "tag": tag,
        "name": str(asset.get("name")),
        "url": str(asset.get("browser_download_url")),
        "size": int(asset.get("size") or 0),
        "notes": str(data.get("body") or ""),
    }


def check(current=APP_VERSION):
    """Return release info only when it is newer than current."""
    info = latest_release()
    if info and is_newer(info["version"], current):
        return info
    return None


def cleanup_updates(root):
    folder = os.path.join(root, "updates")
    if not os.path.isdir(folder):
        return
    for name in os.listdir(folder):
        path = os.path.join(folder, name)
        try:
            if name.startswith("staging-") and os.path.isdir(path):
                shutil.rmtree(path)
            elif name.startswith("noscribe-live-") and name.endswith(".zip"):
                os.remove(path)
        except OSError:
            pass


def prepare_update(zip_path, root, version):
    """Validate the downloaded zip and extract it into updates/staging-<version>."""
    try:
        archive = zipfile.ZipFile(zip_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise UpdateError("archivio non valido: %s" % exc)
    with archive:
        names = archive.namelist()
        for name in names:
            normalized = os.path.normpath(name)
            if os.path.isabs(name) or normalized.startswith("..") or normalized.startswith(os.sep):
                raise UpdateError("archivio non sicuro: %s" % name)
        if "app/main.py" not in names or "setup.ps1" not in names:
            raise UpdateError("archivio incompleto")
        try:
            source = archive.read("app/update.py").decode("utf-8")
        except KeyError:
            source = ""
        match = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', source)
        if match and version_key(match.group(1)) != version_key(version):
            raise UpdateError(
                "versione nell'archivio (%s) diversa da quella annunciata (%s)"
                % (match.group(1), version)
            )
        key = version_key(version)
        label = ".".join(str(part) for part in key) if key else re.sub(r"[^0-9A-Za-z._-]", "_", version)
        stage = os.path.join(root, "updates", "staging-" + label)
        if os.path.isdir(stage):
            shutil.rmtree(stage)
        elif os.path.exists(stage):
            os.remove(stage)
        archive.extractall(stage)
    return stage


def write_updater(root, stage, pid):
    """Write the batch that waits for this app to exit, copies files and restarts."""
    folder = os.path.join(root, "updates")
    os.makedirs(folder, exist_ok=True)
    script = os.path.join(folder, "apply_update.cmd")
    lines = [
        "@echo off",
        "setlocal",
        'set "ROOT=%~1"',
        'set "STAGE=%~2"',
        'set "APPPID=%~3"',
        'if "%~1"=="" exit /b 2',
        'if "%~2"=="" exit /b 2',
        "title noScribe Live - aggiornamento",
        ":wait",
        "timeout /t 1 /nobreak >nul",
        'tasklist /FI "PID eq %APPPID%" /NH 2>nul | findstr /R /C:"[ ]%APPPID% " >nul',
        "if not errorlevel 1 goto wait",
        'robocopy "%STAGE%" "%ROOT%" /E /XD "runtime" "models" "transcripts" '
        '"logs" "tools" "dist" "updates" ".git" /XF "config.json" '
        '".setup-failed" /LOG:"%ROOT%\\updates\\update.log" /NP >nul',
        'rmdir /s /q "%STAGE%"',
        'if exist "%ROOT%\\noScribeLive.exe" (',
        '    start "" "%ROOT%\\noScribeLive.exe"',
        ") else (",
        '    start "" /D "%ROOT%" cmd /c start.cmd',
        ")",
        "",
    ]
    with open(script, "w", encoding="ascii", newline="\r\n") as fh:
        fh.write("\n".join(lines))
    return script
