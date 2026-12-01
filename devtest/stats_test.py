import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "app")))

import stats

fail = []


def check(name, cond):
    print(("OK   " if cond else "FAIL ") + name)
    if not cond:
        fail.append(name)


rows = stats.parse_gpu_rows("NVIDIA GeForce RTX 3060, 12, 1024, 12288\n")
check("parse singola GPU", rows == [{
    "name": "NVIDIA GeForce RTX 3060", "util": 12,
    "vram_used_mb": 1024, "vram_total_mb": 12288,
}])

multi = stats.parse_gpu_rows("GPU A, 0, 10, 2048\nGPU B, 99, 2040, 4096\n")
check("parse due GPU", len(multi) == 2 and multi[1]["util"] == 99)

check("righe invalide ignorate", stats.parse_gpu_rows("nome, x, 1, 2\n\n") == [])
check("testo vuoto", stats.parse_gpu_rows("") == [])

sysst = stats.system_stats()
check("system_stats chiavi", {"cpu_percent", "threads", "ram_used_gb",
                              "ram_total_gb", "ram_percent"} <= set(sysst))
check("ram coerente", 0 <= sysst["ram_percent"] <= 100
      and sysst["ram_total_gb"] > 0
      and 0 <= sysst["ram_used_gb"] <= sysst["ram_total_gb"])

proc = stats.process_stats()
check("process_stats valori", proc["rss_mb"] > 0 and proc["cpu_percent"] >= 0)

gpus = stats.gpu_stats()
check("gpu_stats lista", isinstance(gpus, list))

print("stats OK" if not fail else "stats FAILED: %s" % fail)
sys.exit(1 if fail else 0)
