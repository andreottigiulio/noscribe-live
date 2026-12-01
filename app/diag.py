import os
import platform
import sys

import config

config.ensure_dirs()

import audio as audio_mod
import engine as engine_mod
import ffmpeg as ffmpeg_mod
import translate as translate_mod


def main():
    print("noScribe Live — diagnostica")
    print("  Python:", sys.version.split()[0], platform.architecture()[0])
    prof = engine_mod.hardware_profile()
    print("  CPU: %d fisici / %d logici" % (prof["physical_cores"], prof["logical_cores"]))
    if prof["ram_gb"]:
        print("  RAM: %.1f GB" % prof["ram_gb"])
    if prof["cuda"]:
        print("  GPU: %d dispositivo/i CUDA — %s (%d MB)" % (prof["cuda"], prof["gpu"], prof["vram_mb"]))
    else:
        print("  GPU: nessun dispositivo CUDA utilizzabile")
    print("  Modello consigliato:", engine_mod.recommended_model(
        prof["cuda"], prof["vram_mb"], prof["physical_cores"], prof["ram_gb"]))
    print("  Traduzione locale (NLLB):",
          "presente" if translate_mod.local_model_ready()
          else "assente (setup.cmd -TranslateLocal)")
    print("  ffmpeg:",
          ffmpeg_mod.ffmpeg_path() or "assente (pulsante Video… o setup.cmd -Ffmpeg)")

    print("  Dispositivi di input:")
    try:
        devices = audio_mod.list_input_devices()
        if not devices:
            print("    (nessuno)")
        for dev in devices:
            print("    [%d] %s — %s" % (dev["index"], dev["name"], dev["api"]))
    except Exception as exc:
        print("    errore:", exc)

    print("  Uscite per loopback:")
    try:
        outputs = audio_mod.list_output_devices()
        if not outputs:
            print("    (nessuna)")
        for dev in outputs:
            print("    %s — %s" % (dev["name"], dev["api"]))
    except Exception as exc:
        print("    errore:", exc)

    print("  Modelli in cache:")
    try:
        from huggingface_hub import scan_cache_dir

        cache = scan_cache_dir(config.MODELS_DIR)
        if not cache.repos:
            print("    (nessuno)")
        for repo in cache.repos:
            print("    %s — %.0f MB" % (repo.repo_id, repo.size_on_disk / 1e6))
    except Exception as exc:
        print("    (nessuno)", exc)


if __name__ == "__main__":
    main()
