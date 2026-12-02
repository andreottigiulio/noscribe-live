"""Update check/zip prep must be safe and version-aware (no network)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app")))

import update as update_mod  # noqa: E402


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


payload = json.dumps({
    "tag_name": "v1.0.8",
    "body": "note",
    "assets": [
        {"name": "notes.txt", "browser_download_url": "http://x/notes.txt", "size": 1},
        {"name": "noscribe-live-20261203-1000.zip",
         "browser_download_url": "http://x/update.zip", "size": 1234},
    ],
}).encode("utf-8")

orig_urlopen = update_mod.urllib.request.urlopen
update_mod.urllib.request.urlopen = lambda request, timeout=None: FakeResponse(payload)
try:
    info = update_mod.latest_release()
    assert info["version"] == "1.0.8", info
    assert info["name"] == "noscribe-live-20261203-1000.zip", info
    assert info["url"] == "http://x/update.zip", info
    assert update_mod.is_newer("v1.0.8", "1.0.7")
    assert not update_mod.is_newer("1.0.7", "1.0.7")
    assert not update_mod.is_newer("v1.0.6", "1.0.7")
    assert update_mod.check("1.0.7")["version"] == "1.0.8"
    assert update_mod.check("1.0.8") is None
finally:
    update_mod.urllib.request.urlopen = orig_urlopen


def make_zip(path, version="1.0.8", extra=None):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("app/main.py", "x")
        archive.writestr("setup.ps1", "x")
        archive.writestr("app/update.py", 'APP_VERSION = "%s"\n' % version)
        for name, data in (extra or {}).items():
            archive.writestr(name, data)


root = tempfile.mkdtemp(prefix="noscribe-update-")
zip_path = os.path.join(root, "update.zip")
make_zip(zip_path)
stage = update_mod.prepare_update(zip_path, root, "v1.0.8")
assert stage == os.path.join(root, "updates", "staging-1.0.8"), stage
assert os.path.isfile(os.path.join(stage, "app", "main.py"))
assert os.path.isfile(os.path.join(stage, "setup.ps1"))

bad = os.path.join(root, "bad.zip")
make_zip(bad, extra={"../evil.txt": "x"})
try:
    update_mod.prepare_update(bad, root, "1.0.8")
except update_mod.UpdateError:
    pass
else:
    raise AssertionError("zip con percorso relativo accettato")

stale = os.path.join(root, "stale.zip")
make_zip(stale, version="1.0.7")
try:
    update_mod.prepare_update(stale, root, "1.0.8")
except update_mod.UpdateError:
    pass
else:
    raise AssertionError("versione non corrispondente accettata")

script = update_mod.write_updater(root, stage, 4242)
text = open(script, "r", encoding="ascii").read()
assert "robocopy" in text and "/XD" in text and "config.json" in text, text
assert "noScribeLive.exe" in text and "%APPPID%" in text
assert 'start "" /D "%ROOT%" cmd /c start.cmd' in text
assert 'start "" "%ROOT%\\start.cmd"' not in text
assert 'if "%~1"=="" exit /b 2' in text and 'if "%~2"=="" exit /b 2' in text

os.makedirs(os.path.join(root, "updates", "staging-0.9"), exist_ok=True)
with open(os.path.join(root, "updates", "noscribe-live-old.zip"), "w") as fh:
    fh.write("x")
update_mod.cleanup_updates(root)
assert not os.path.exists(os.path.join(root, "updates", "staging-0.9"))
assert not os.path.exists(os.path.join(root, "updates", "noscribe-live-old.zip"))
assert os.path.exists(script)

if os.name == "nt" and shutil.which("robocopy") and shutil.which("tasklist"):
    root2 = tempfile.mkdtemp(prefix="noscribe-update-run-")
    stage2 = os.path.join(root2, "updates", "staging-1.0.8")
    os.makedirs(os.path.join(stage2, "app"))
    os.makedirs(os.path.join(stage2, "runtime"))
    os.makedirs(os.path.join(root2, "runtime"))
    with open(os.path.join(stage2, "app", "main.py"), "w", encoding="utf-8") as fh:
        fh.write("new")
    with open(os.path.join(stage2, "config.json"), "w", encoding="utf-8") as fh:
        fh.write("new")
    with open(os.path.join(stage2, "runtime", "new.txt"), "w", encoding="utf-8") as fh:
        fh.write("x")
    with open(os.path.join(root2, "config.json"), "w", encoding="utf-8") as fh:
        fh.write("keep")
    with open(os.path.join(root2, "runtime", "old.txt"), "w", encoding="utf-8") as fh:
        fh.write("x")
    with open(os.path.join(root2, "start.cmd"), "w", encoding="ascii", newline="\r\n") as fh:
        fh.write('@echo off\r\n> "%~dp0restarted.txt" echo ok\r\nexit /b 0\r\n')
    script2 = update_mod.write_updater(root2, stage2, 999999)
    noargs = subprocess.run(
        ["cmd.exe", "/c", script2], cwd=root2, timeout=30,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    assert noargs.returncode == 2, noargs.returncode
    assert not os.path.exists(os.path.join(root2, "restarted.txt"))
    subprocess.run(
        ["cmd.exe", "/c", script2, root2, stage2, "999999"],
        cwd=root2, timeout=60,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    deadline = time.time() + 5
    restarted = os.path.join(root2, "restarted.txt")
    while time.time() < deadline and not os.path.exists(restarted):
        time.sleep(0.2)
    assert open(os.path.join(root2, "app", "main.py"), encoding="utf-8").read() == "new"
    assert open(os.path.join(root2, "config.json"), encoding="utf-8").read() == "keep"
    assert os.path.exists(os.path.join(root2, "runtime", "old.txt"))
    assert not os.path.exists(os.path.join(root2, "runtime", "new.txt"))
    assert os.path.exists(restarted), "app non riavviata"
    assert not os.path.exists(stage2), "staging non rimosso"
    for _ in range(20):
        try:
            shutil.rmtree(root2)
            break
        except PermissionError:
            time.sleep(0.25)
    print("updater robocopy/restart OK")

shutil.rmtree(root)
print("update check, zip validation and updater script OK")
