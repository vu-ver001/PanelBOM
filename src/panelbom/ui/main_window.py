"""Initial application window."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QMainWindow

from panelbom.config import APP_NAME


class MainWindow(QMainWindow):
    """Display the project startup shell."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1200, 800)
        self.setMinimumSize(960, 640)
        welcome = QLabel("PanelBOM\nKhung dự án đã sẵn sàng để triển khai.")
        welcome.setObjectName("welcome")
        welcome.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCentralWidget(welcome)
        self.statusBar().showMessage("Khởi tạo dự án")
