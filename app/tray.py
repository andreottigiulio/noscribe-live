"""Optional system-tray icon (pystray) used by "close to tray"."""

_available = None


def available():
    global _available
    if _available is None:
        try:
            import pystray  # noqa: F401
            from PIL import Image  # noqa: F401
            _available = True
        except Exception:
            _available = False
    return _available


def make_icon_image():
    from PIL import Image, ImageDraw, ImageFont

    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((2, 2, 61, 61), radius=14, fill=(16, 18, 21, 255))
    font = ImageFont.load_default(size=30)
    box = draw.textbbox((0, 0), "nS", font=font)
    x = (size - (box[2] - box[0])) // 2 - box[0]
    y = (size - (box[3] - box[1])) // 2 - box[1]
    draw.text((x, y), "nS", font=font, fill=(242, 244, 248, 255))
    draw.ellipse((44, 44, 56, 56), fill=(26, 115, 232, 255))
    return img


class Tray:
    """Runs a pystray icon in a daemon thread; callbacks must be thread-safe."""

    def __init__(self, on_show, on_quit, title="noScribe Live"):
        import pystray

        menu = pystray.Menu(
            pystray.MenuItem("Mostra", lambda *_: on_show(), default=True),
            pystray.MenuItem("Esci", lambda *_: on_quit()),
        )
        self._icon = pystray.Icon("noscribe-live", make_icon_image(), title, menu)
        self._thread = None

    def start(self):
        import threading

        self._thread = threading.Thread(target=self._icon.run, name="tray", daemon=True)
        self._thread.start()

    def stop(self):
        try:
            self._icon.stop()
        except Exception:
            pass
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    @property
    def visible(self):
        return self._thread is not None and self._thread.is_alive() and bool(self._icon.visible)
