"""Punto de entrada: python -m drum_class.app [cancion.mp3]"""
from __future__ import annotations

import sys
from pathlib import Path


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from .ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("Drum Class")
    win = MainWindow()
    win.show()
    from .core.youtube import is_youtube_url

    if len(sys.argv) > 1 and (is_youtube_url(sys.argv[1]) or Path(sys.argv[1]).exists()):
        win.load_song(sys.argv[1])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
