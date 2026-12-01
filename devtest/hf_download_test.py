import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

import hf_download
import huggingface_hub.file_download as fd

fail = []

def check(name, cond):
    print(("OK   " if cond else "FAIL ") + name)
    if not cond:
        fail.append(name)

with tempfile.TemporaryDirectory() as tmp:
    blob = os.path.join(tmp, "blobs", "abc")
    os.makedirs(os.path.dirname(blob))
    with open(blob, "w", encoding="utf-8") as fh:
        fh.write("hello")

    snap = os.path.join(tmp, "snapshots", "rev", "config.json")
    os.makedirs(os.path.dirname(snap))

    # relative src as hub can pass it; symlink attempt forced to fail
    rel = os.path.relpath(blob, os.path.dirname(snap))
    orig = hf_download._original_create_symlink
    hf_download._original_create_symlink = lambda *a, **k: (_ for _ in ()).throw(OSError(1314, "privilegio"))
    try:
        hf_download._create_symlink_with_fallback(rel, snap, new_blob=False)
    finally:
        hf_download._original_create_symlink = orig
    check("fallback copy (relative src)", os.path.isfile(snap) and not os.path.islink(snap))
    with open(snap, encoding="utf-8") as fh:
        check("fallback content", fh.read() == "hello" and os.path.exists(blob))

    blob2 = os.path.join(tmp, "blobs", "def")
    with open(blob2, "w", encoding="utf-8") as fh:
        fh.write("world")
    snap2 = os.path.join(tmp, "snapshots", "rev", "tokenizer.json")
    hf_download._original_create_symlink = lambda *a, **k: (_ for _ in ()).throw(OSError(1314, "privilegio"))
    try:
        hf_download._create_symlink_with_fallback(blob2, snap2, new_blob=True)
    finally:
        hf_download._original_create_symlink = orig
    check("fallback move (new_blob)", os.path.isfile(snap2) and not os.path.exists(blob2))

    # permanent patch installed in the module global
    check("module patched", fd._create_symlink is hf_download._create_symlink_with_fallback)

print("hf_download OK" if not fail else "hf_download FAILED: %s" % fail)
sys.exit(1 if fail else 0)
