"""Create the Qt application and open its main window."""

import sys
from importlib.metadata import version
from importlib.resources import files

from PySide6.QtWidgets import QApplication

from panelbom.config import APP_NAME
from panelbom.ui.main_window import MainWindow


def main() -> int:
    """Start the desktop application."""
    application = QApplication(sys.argv)
    application.setApplicationName(APP_NAME)
    application.setApplicationVersion(version("panelbom"))
    stylesheet = files("panelbom").joinpath("ui", "resources", "style.qss")
    application.setStyleSheet(stylesheet.read_text(encoding="utf-8"))
    window = MainWindow()
    window.show()
    return application.exec()
