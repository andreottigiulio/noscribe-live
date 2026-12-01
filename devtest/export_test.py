import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "app"))

import export

assert export.fmt_srt(0) == "00:00:00,000"
assert export.fmt_srt(2.34) == "00:00:02,340"
assert export.fmt_srt(65.789) == "00:01:05,789"
assert export.fmt_srt(3601.111) == "01:00:01,111"
assert export.fmt_vtt(65.789) == "00:01:05.789"

cues = [
    {"start": 0.0, "end": 2.34, "text": "Ciao mondo", "translation": ""},
    {"start": 2.5, "end": 65.789, "text": "Seconda frase", "translation": "Second sentence"},
    {"start": 3600.0, "end": 3601.111, "text": "Ora", "translation": ""},
]

srt = export.build_srt(cues)
expected1 = "1\n00:00:00,000 --> 00:00:02,340\nCiao mondo"
expected2 = "2\n00:00:02,500 --> 00:01:05,789\nSeconda frase\nSecond sentence"
assert srt.startswith(expected1)
assert expected2 in srt
assert "3\n01:00:00,000 --> 01:00:01,111\nOra" in srt
assert srt.endswith("\n")
assert "\n\n\n" not in srt

vtt = export.build_vtt(cues)
assert vtt.startswith("WEBVTT\n\n")
assert "00:00:00.000 --> 00:00:02.340\nCiao mondo" in vtt
assert "00:00:02.500 --> 00:01:05.789\nSeconda frase\nSecond sentence" in vtt

text = export.build_text(cues)
assert "[00:00:00.000 → 00:00:02.340]  Ciao mondo" in text
assert "[00:00:02.500 → 00:01:05.789]  Seconda frase" in text
assert "      → Second sentence" in text

assert export.build(".SRT", cues) == srt
assert export.build(".unknown", cues) == srt
assert export.build_srt([]) == ""
assert export.build_vtt([]) == "WEBVTT\n\n"

assert export.parse_time("") == 0.0
assert export.parse_time("10") == 10.0
assert export.parse_time("1:05") == 65.0
assert export.parse_time("1:00:05.5") == 3605.5
assert export.parse_time("00:00:05,250") == 5.25
assert export.parse_time("-2") == -2.0
assert export.parse_time("+01:00") == 60.0
for bad in ("abc", "1:2:3:4", "1::2", ":"):
    try:
        export.parse_time(bad)
    except ValueError:
        pass
    else:
        raise AssertionError("parse_time accetta %r" % bad)

assert export.fmt_offset(5.0) == "00:00:05.000"
assert export.fmt_offset(-1.5) == "-00:00:01.500"

assert export.build(".srt", cues, 10.0).startswith(
    "1\n00:00:10,000 --> 00:00:12,340\nCiao mondo")
assert "00:00:00,000 --> 00:00:01,340" in export.build(".srt", cues, -1.0)
one = [{"start": 0.2, "end": 1.0, "text": "Prima", "translation": ""}]
assert export.build(".srt", one, -0.5).startswith("1\n00:00:00,000 --> 00:00:00,500")
assert export.build(".srt", one, -2.0) == ""
assert export.build(".txt", cues, 10.0).startswith("[00:00:10.000 → 00:00:12.340]  Ciao mondo")

print("export OK")
