"""Application window hosting the review workspace."""

from collections.abc import Iterable

from PySide6.QtWidgets import QMainWindow

from panelbom.config import APP_NAME
from panelbom.core.models import DeviceCandidate
from panelbom.ui.pages.review_page import ReviewPage


class MainWindow(QMainWindow):
    """Display the review page and provide a testable candidate loading entry point."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1200, 800)
        self.setMinimumSize(960, 640)
        self.review_page = ReviewPage()
        self.setCentralWidget(self.review_page)
        self.statusBar().showMessage("Rà soát thiết bị trích xuất từ CAD")

    def load_candidates(self, candidates: Iterable[DeviceCandidate]) -> None:
        """Load candidates into the integrated review page."""
        self.review_page.load_candidates(candidates)


__all__ = ["MainWindow"]
