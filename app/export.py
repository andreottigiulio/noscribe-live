"""Build SRT/WebVTT/plain-text files from cues (start/end seconds, text, translation)."""


def _parts(seconds):
    total_ms = int(round(max(0.0, seconds) * 1000))
    hours, rest = divmod(total_ms, 3600000)
    minutes, rest = divmod(rest, 60000)
    secs, millis = divmod(rest, 1000)
    return hours, minutes, secs, millis


def fmt_srt(seconds):
    hours, minutes, secs, millis = _parts(seconds)
    return "%02d:%02d:%02d,%03d" % (hours, minutes, secs, millis)


def fmt_vtt(seconds):
    hours, minutes, secs, millis = _parts(seconds)
    return "%02d:%02d:%02d.%03d" % (hours, minutes, secs, millis)


def fmt_plain(seconds):
    hours, minutes, secs, millis = _parts(seconds)
    return "%02d:%02d:%02d.%03d" % (hours, minutes, secs, millis)


def fmt_offset(seconds):
    return ("-" if seconds < 0 else "") + fmt_plain(abs(seconds))


def parse_time(text):
    """Parse "SS", "MM:SS" or "HH:MM:SS[.mmm]" (comma decimals allowed, sign optional)."""
    text = (text or "").strip().replace(",", ".")
    if not text:
        return 0.0
    sign = -1.0 if text.startswith("-") else 1.0
    if text[0] in "+-":
        text = text[1:].strip()
    parts = text.split(":")
    if len(parts) > 3:
        raise ValueError("formato tempo non valido")
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + float(part)
    return sign * seconds


def _shift(cues, offset):
    if not offset:
        return cues
    shifted = []
    for cue in cues:
        start = max(0.0, cue["start"] + offset)
        end = max(0.0, cue["end"] + offset)
        if end <= 0.0:
            continue
        shifted.append(dict(cue, start=start, end=max(start, end)))
    return shifted


def _cue_lines(cue):
    text = (cue.get("text") or "").strip()
    translation = (cue.get("translation") or "").strip()
    return [line for line in (text, translation) if line]


def build_srt(cues):
    blocks = []
    for cue in cues:
        body = "\n".join(_cue_lines(cue))
        if not body:
            continue
        blocks.append(
            "%d\n%s --> %s\n%s" % (
                len(blocks) + 1, fmt_srt(cue["start"]), fmt_srt(cue["end"]), body,
            )
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def build_vtt(cues):
    blocks = []
    for cue in cues:
        body = "\n".join(_cue_lines(cue))
        if not body:
            continue
        blocks.append(
            "%s --> %s\n%s" % (fmt_vtt(cue["start"]), fmt_vtt(cue["end"]), body)
        )
    return "WEBVTT\n\n" + "\n\n".join(blocks) + ("\n" if blocks else "")


def build_text(cues):
    lines = []
    for cue in cues:
        body = _cue_lines(cue)
        if not body:
            continue
        lines.append("[%s → %s]  %s" % (fmt_plain(cue["start"]), fmt_plain(cue["end"]), body[0]))
        for extra in body[1:]:
            lines.append("      → " + extra)
    return "\n".join(lines) + ("\n" if lines else "")


BUILDERS = {
    ".srt": build_srt,
    ".vtt": build_vtt,
    ".txt": build_text,
}


def build(extension, cues, offset=0.0):
    builder = BUILDERS.get((extension or ".srt").lower(), build_srt)
    return builder(_shift(cues, offset))
