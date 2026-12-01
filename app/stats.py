"""Lightweight CPU/RAM/GPU metrics for the optional stats window."""

import os
import shutil
import subprocess

import psutil

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_nvidia = shutil.which("nvidia-smi")


def parse_gpu_rows(text):
    rows = []
    for line in (text or "").splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 4:
            continue
        try:
            rows.append({
                "name": parts[0],
                "util": int(parts[1]),
                "vram_used_mb": int(parts[2]),
                "vram_total_mb": int(parts[3]),
            })
        except ValueError:
            continue
    return rows


def gpu_stats():
    if not _nvidia:
        return []
    try:
        result = subprocess.run(
            [_nvidia, "--query-gpu=name,utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, creationflags=_CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_gpu_rows(result.stdout)


def system_stats():
    vm = psutil.virtual_memory()
    return {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "threads": psutil.cpu_count(logical=True) or 1,
        "ram_used_gb": (vm.total - vm.available) / 1e9,
        "ram_total_gb": vm.total / 1e9,
        "ram_percent": vm.percent,
    }


def process_stats():
    proc = psutil.Process()
    try:
        rss = proc.memory_info().rss
    except psutil.Error:
        rss = 0
    return {"cpu_percent": proc.cpu_percent(interval=None), "rss_mb": rss / 1e6}
