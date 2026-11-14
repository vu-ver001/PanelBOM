"""Read-only inspector for the CAD evidence behind the selected review row."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFormLayout,
    QGroupBox,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from panelbom.core.models import SourceReference


class SourceView(QGroupBox):
    """Show identity, placement, block name, and raw ATTRIB pairs."""

    def __init__(self, parent=None) -> None:
        super().__init__("Nguồn CAD của dòng đang chọn", parent)
        self.setObjectName("sourceView")
        self._source: SourceReference | None = None

        self.drawing_value = self._value_label("sourceDrawingValue")
        self.handle_value = self._value_label("sourceHandleValue")
        self.layer_value = self._value_label("sourceLayerValue")
        self.position_value = self._value_label("sourcePositionValue")
        self.block_value = self._value_label("sourceBlockValue")

        form = QFormLayout()
        form.addRow("Bản vẽ:", self.drawing_value)
        form.addRow("Handle:", self.handle_value)
        form.addRow("Layer:", self.layer_value)
        form.addRow("Tọa độ WCS (X, Y, Z):", self.position_value)
        form.addRow("Tên block:", self.block_value)

        self.attribute_table = QTableWidget(0, 2)
        self.attribute_table.setObjectName("sourceAttributeTable")
        self.attribute_table.setHorizontalHeaderLabels(("Tag", "Text gốc"))
        self.attribute_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.attribute_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.attribute_table.setAlternatingRowColors(True)
        self.attribute_table.verticalHeader().setVisible(False)
        header = self.attribute_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.attribute_table)

        self.clear()

    @staticmethod
    def _value_label(object_name: str) -> QLabel:
        label = QLabel("—")
        label.setObjectName(object_name)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setWordWrap(True)
        return label

    @property
    def source(self) -> SourceReference | None:
        return self._source

    def set_source(self, source: SourceReference | None) -> None:
        if source is None:
            self.clear()
            return
        if not isinstance(source, SourceReference):
            raise TypeError("source must be a SourceReference or None")

        self._source = source
        self.drawing_value.setText(
            f"{source.drawing.name} ({source.drawing.sha256[:12]})"
        )
        self.handle_value.setText(source.handle)
        self.layer_value.setText(source.layer)
        x, y, z = source.position
        self.position_value.setText(f"({x:g}, {y:g}, {z:g})")
        self.block_value.setText(source.block_name or "—")

        self.attribute_table.setRowCount(len(source.attributes))
        for row, attribute in enumerate(source.attributes):
            tag_item = QTableWidgetItem(attribute.tag)
            text_item = QTableWidgetItem(attribute.text)
            for item in (tag_item, text_item):
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if not attribute.text:
                text_item.setToolTip("(giá trị rỗng)")
            self.attribute_table.setItem(row, 0, tag_item)
            self.attribute_table.setItem(row, 1, text_item)

    def clear(self) -> None:
        self._source = None
        for label in (
            self.drawing_value,
            self.handle_value,
            self.layer_value,
            self.position_value,
            self.block_value,
        ):
            label.setText("—")
        self.attribute_table.setRowCount(0)


__all__ = ["SourceView"]
