import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app")))

import download

URL = "https://raw.githubusercontent.com/andreottigiulio/noscribe-live/main/README.md"
base = tempfile.mkdtemp(prefix="dl-test-")

out = os.path.join(base, "readme.md")
seen = []
download.download(URL, out, lambda done, total: seen.append((done, total)))
size = os.path.getsize(out)
with open(out, encoding="utf-8") as fh:
    text = fh.read()
tool = "wget" if download._tool("wget") else ("curl" if download._tool("curl") else "urllib")
print("tool:", tool, "| size:", size, "| progress:", len(seen), "| last:", seen[-1] if seen else None)
assert "noScribe Live" in text
assert size > 0 and seen and seen[-1][0] == size

orig_tool = download._tool
download._tool = lambda name: None
out2 = os.path.join(base, "sub", "readme2.md")
download.download(URL, out2)
assert open(out2, "rb").read() == open(out, "rb").read()
print("urllib fallback OK:", os.path.getsize(out2))

failed = False
try:
    download.download(
        "https://raw.githubusercontent.com/andreottigiulio/noscribe-live/main/missing-file.sqlite",
        os.path.join(base, "missing.bin"),
    )
except download.DownloadError as exc:
    failed = True
    print("errore gestito:", "download fallito" in str(exc))
finally:
    download._tool = orig_tool
assert failed

print("download OK")
