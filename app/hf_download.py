"""Patch huggingface_hub so cache downloads work without symlink privilege (WinError 1314)."""

import os
import shutil

from huggingface_hub import file_download

_original_create_symlink = file_download._create_symlink


def _create_symlink_with_fallback(src, dst, new_blob=False):
    try:
        _original_create_symlink(src, dst, new_blob=new_blob)
    except OSError:
        abs_dst = os.path.abspath(dst)
        abs_src = src if os.path.isabs(src) else os.path.normpath(
            os.path.join(os.path.dirname(abs_dst), src)
        )
        try:
            os.remove(abs_dst)
        except OSError:
            pass
        os.makedirs(os.path.dirname(abs_dst), exist_ok=True)
        if new_blob:
            shutil.move(abs_src, abs_dst)
        else:
            shutil.copyfile(abs_src, abs_dst)


file_download._create_symlink = _create_symlink_with_fallback
