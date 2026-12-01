import sys
import time

import tray

assert tray.available(), "pystray/Pillow non installati"

img = tray.make_icon_image()
print("icon:", img.size, img.mode)
assert img.size == (64, 64) and img.mode == "RGBA"

shown = []
quits = []
t = tray.Tray(on_show=lambda: shown.append(1), on_quit=lambda: quits.append(1))
t.start()
deadline = time.time() + 5
while time.time() < deadline and not t.visible:
    time.sleep(0.05)
print("visible:", t.visible)
assert t.visible
t.stop()
deadline = time.time() + 2
while time.time() < deadline and t.visible:
    time.sleep(0.05)
print("after stop visible:", t.visible)
assert not t.visible
t.stop()  # idempotente

print("tray OK")
