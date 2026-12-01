import os
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))

import ffmpeg

exe = r"C:\tools\ffmpeg.exe"
burn = ffmpeg.build_command(exe, "burn", r"C:\v\a.mp4", r"C:\v\out.mp4")
assert burn[0] == exe and "-nostdin" in burn
assert burn[burn.index("-vf") + 1] == "subtitles=subs.srt"
assert burn[-1] == r"C:\v\out.mp4"
assert "copy" in burn

soft = ffmpeg.build_command(exe, "soft", r"C:\v\a.mp4", r"C:\v\out.mp4")
assert soft.index("mov_text") and "subs.srt" in soft and soft[-1] == r"C:\v\out.mp4"
soft_mkv = ffmpeg.build_command(exe, "soft", r"C:\v\a.mp4", r"C:\v\out.MKV")
assert soft_mkv[soft_mkv.index("-c:s") + 1] == "srt"
assert "mov_text" not in soft_mkv

try:
    ffmpeg.build_command(exe, "boh", "a.mp4", "b.mp4")
except ValueError:
    pass
else:
    raise AssertionError("modalità non valida accettata")

assert ffmpeg.parse_progress("out_time=00:01:02.500000") == "00:01:02.500000"
assert ffmpeg.parse_progress("out_time=N/A") is None
assert ffmpeg.parse_progress("speed=2.1x") == "velocità 2.1x"
assert ffmpeg.parse_progress("frame=42") is None

work = tempfile.mkdtemp()
old_tools, old_dir, old_exe = ffmpeg.TOOLS_DIR, ffmpeg.FFMPEG_DIR, ffmpeg.FFMPEG_EXE
try:
    ffmpeg.TOOLS_DIR = work
    ffmpeg.FFMPEG_DIR = os.path.join(work, "ffmpeg")
    ffmpeg.FFMPEG_EXE = os.path.join(ffmpeg.FFMPEG_DIR, "ffmpeg.exe")
    archive = os.path.join(work, "ok.zip")
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("ffmpeg-master-latest-win64-gpl/bin/ffmpeg.exe", b"MZ")
        zf.writestr("ffmpeg-master-latest-win64-gpl/bin/ffprobe.exe", b"MZ")
        zf.writestr("ffmpeg-master-latest-win64-gpl/bin/avcodec-61.dll", b"MZ")
        zf.writestr("ffmpeg-master-latest-win64-gpl/readme.txt", "x")
    ffmpeg._extract(archive)
    assert os.path.isfile(ffmpeg.FFMPEG_EXE)
    assert os.path.isfile(os.path.join(ffmpeg.FFMPEG_DIR, "avcodec-61.dll"))
    assert not os.path.exists(os.path.join(ffmpeg.FFMPEG_DIR, "ffprobe.exe"))
    assert ffmpeg.ffmpeg_path() == ffmpeg.FFMPEG_EXE
    assert ffmpeg.ffmpeg_size() >= 4

    evil = os.path.join(work, "evil.zip")
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../evil.exe", b"MZ")
        zf.writestr("bin/ffmpeg.exe", b"MZ")
    try:
        ffmpeg._extract(evil)
    except ffmpeg.FFmpegError:
        pass
    else:
        raise AssertionError("zip non sicuro accettato")

    ffmpeg.remove_ffmpeg()
    assert not os.path.isdir(ffmpeg.FFMPEG_DIR)
finally:
    ffmpeg.TOOLS_DIR, ffmpeg.FFMPEG_DIR, ffmpeg.FFMPEG_EXE = old_tools, old_dir, old_exe
    shutil.rmtree(work, ignore_errors=True)

print("ffmpeg OK")
