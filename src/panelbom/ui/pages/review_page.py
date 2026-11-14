"""Minimal review workspace for candidate editing, evidence, and decisions."""

from collections.abc import Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from panelbom.core.models import DeviceCandidate
from panelbom.ui.review_table_model import ReviewTableModel
from panelbom.ui.widgets.source_view import SourceView


class ReviewPage(QWidget):
    """List candidates, inspect source evidence, and record review decisions."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("reviewPage")

        self.model = ReviewTableModel(parent=self)
        self.table = QTableView()
        self.table.setObjectName("reviewTable")
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        self.table.setMinimumHeight(260)
        header = self.table.horizontalHeader()
        for column in (0, 1, 6, 7, 8):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )
        for column in (2, 3, 4, 5):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)

        self.source_view = SourceView()
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setObjectName("reviewSplitter")
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.table)
        splitter.addWidget(self.source_view)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

        self.reviewer_input = QLineEdit()
        self.reviewer_input.setObjectName("reviewerInput")
        self.reviewer_input.setPlaceholderText("Người thực hiện rà soát")
        self.evidence_input = QLineEdit()
        self.evidence_input.setObjectName("quantityEvidenceInput")
        self.evidence_input.setPlaceholderText("Căn cứ số lượng, ví dụ: 1 lần chèn trong vùng A")
        self.reason_input = QLineEdit()
        self.reason_input.setObjectName("exclusionReasonInput")
        self.reason_input.setPlaceholderText("Lý do loại trừ")

        self.confirm_button = QPushButton("Xác nhận")
        self.confirm_button.setObjectName("confirmButton")
        self.exclude_button = QPushButton("Loại trừ")
        self.exclude_button.setObjectName("excludeButton")
        self.reset_button = QPushButton("Chuyển về chờ rà soát")
        self.reset_button.setObjectName("resetButton")

        form = QFormLayout()
        form.addRow("Người rà soát:", self.reviewer_input)
        form.addRow("Căn cứ số lượng:", self.evidence_input)
        form.addRow("Lý do loại trừ:", self.reason_input)

        buttons = QHBoxLayout()
        buttons.addWidget(self.confirm_button)
        buttons.addWidget(self.exclude_button)
        buttons.addWidget(self.reset_button)
        buttons.addStretch(1)

        actions = QGroupBox("Thao tác rà soát")
        actions_layout = QVBoxLayout(actions)
        actions_layout.addLayout(form)
        actions_layout.addLayout(buttons)

        title = QLabel("Rà soát thiết bị")
        title.setObjectName("reviewTitle")
        self.summary_label = QLabel()
        self.summary_label.setObjectName("reviewSummary")
        self.summary_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        header_bar = QHBoxLayout()
        header_bar.addWidget(title)
        header_bar.addStretch(1)
        header_bar.addWidget(self.summary_label)

        self.message_label = QLabel()
        self.message_label.setObjectName("reviewMessage")
        self.message_label.setWordWrap(True)

        layout = QVBoxLayout(self)
        layout.addLayout(header_bar)
        layout.addWidget(splitter, 1)
        layout.addWidget(actions)
        layout.addWidget(self.message_label)

        self.table.selectionModel().currentRowChanged.connect(
            self._on_current_row_changed
        )
        self.model.statsChanged.connect(self._update_summary)
        self.model.operationRejected.connect(self._on_operation_rejected)
        self.confirm_button.clicked.connect(self._confirm_selected)
        self.exclude_button.clicked.connect(self._exclude_selected)
        self.reset_button.clicked.connect(self._reset_selected)
        self._update_summary()

    def load_candidates(self, candidates: Iterable[DeviceCandidate]) -> None:
        """Replace the table with a new candidate collection and select its first row."""
        self.model.set_items(candidates)
        self._show_message("")
        if self.model.rowCount():
            self.table.selectRow(0)
        else:
            self.source_view.clear()
        self._sync_source()
        self._update_summary()

    def selected_row(self) -> int:
        index = self.table.currentIndex()
        return index.row() if index.isValid() else -1

    def _on_current_row_changed(self, current, previous) -> None:
        self._sync_source()

    def _sync_source(self) -> None:
        row = self.selected_row()
        if row < 0:
            self.source_view.clear()
            return
        self.source_view.set_source(self.model.candidate_for(row).source)

    def _update_summary(self) -> None:
        counts = self.model.counts_by_status()
        self.summary_label.setText(
            f"Tổng: {counts.total}   |   PENDING: {counts.pending}   |   "
            f"CONFIRMED: {counts.confirmed}   |   EXCLUDED: {counts.excluded}   |   "
            f"Thiếu trường: {counts.missing_fields}"
        )

    def _show_message(self, text: str, *, error: bool = True) -> None:
        self.message_label.setText(text)
        state = "error" if error and text else "ok" if text else ""
        self.message_label.setProperty("state", state)
        style = self.message_label.style()
        style.unpolish(self.message_label)
        style.polish(self.message_label)

    def _on_operation_rejected(self, message: str) -> None:
        self._show_message(message, error=True)

    def _selected_row_or_warn(self) -> int | None:
        row = self.selected_row()
        if row < 0:
            self._show_message("Hãy chọn một dòng cần rà soát.", error=True)
            return None
        return row

    def _confirm_selected(self) -> None:
        row = self._selected_row_or_warn()
        if row is None:
            return
        try:
            self.model.confirm_item(
                row, self.reviewer_input.text(), self.evidence_input.text()
            )
        except ValueError as error:
            self._show_message(str(error), error=True)
            return
        self._show_message("Đã xác nhận mục đã chọn.", error=False)

    def _exclude_selected(self) -> None:
        row = self._selected_row_or_warn()
        if row is None:
            return
        try:
            self.model.exclude_item(
                row, self.reviewer_input.text(), self.reason_input.text()
            )
        except ValueError as error:
            self._show_message(str(error), error=True)
            return
        self._show_message("Đã loại trừ mục đã chọn.", error=False)

    def _reset_selected(self) -> None:
        row = self._selected_row_or_warn()
        if row is None:
            return
        try:
            self.model.reset_item(row)
        except ValueError as error:
            self._show_message(str(error), error=True)
            return
        self._show_message(
            "Đã chuyển mục về trạng thái chờ rà soát (PENDING).", error=False
        )


__all__ = ["ReviewPage"]
