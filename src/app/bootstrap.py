import sys

from PySide6.QtCore import QLoggingCategory
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

import assets.assets_rc  # noqa: F401
from core.constants import PROJECT_NAME
from gui.splash_screen import SplashScreen
from logger import Logger

LOADING_STEPS = [
    ("Loading CTranslate2 module...", lambda: __import__("ctranslate2")),
    ("Loading Whisper module...", lambda: __import__("faster_whisper")),
    ("Loading GoogleTrans module...", lambda: __import__("googletrans")),
    ("Loading DeepL module...", lambda: __import__("deepl")),
    ("Preparing UI...", lambda: None),
]

QLoggingCategory.setFilterRules("""
qt.multimedia.*=false
qt.multimedia.ffmpeg=false
qt.qpa.wayland.textinput=false
""")


def run():
    logger = Logger()

    logger.info("Starting application...")
    app = QApplication(sys.argv)
    app.setWindowIcon(QIcon(":/icons/Ziro.png"))
    screen_geometry = app.primaryScreen().geometry()

    logger.info("Showing splash screen...")
    splash = SplashScreen(PROJECT_NAME, len(LOADING_STEPS))
    splash.center_on_screen(screen_geometry)
    splash.show()
    app.processEvents()

    logger.info("Loading application modules...")
    for i, (message, loader) in enumerate(LOADING_STEPS, start=1):
        splash.set_progress(i, message)
        app.processEvents()
        loader()

    logger.info("Loading main window...")
    from gui.main_window import MainWindow

    logger.info("Creating main window...")
    window = MainWindow()
    window.center_on_screen(screen_geometry)
    window.show()
    splash.close()

    logger.info("Application started.")

    exit_code = app.exec()

    logger.info("Application exited.")

    sys.exit(exit_code)
