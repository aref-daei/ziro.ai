import os
from pathlib import Path

import qtawesome as qta
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIcon, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from gui.file_dialogs import pick_video_files

from .panel import Panel


class FileRow(QFrame):
    """A single row representing one video file in the sidebar's file list.

    - the checkbox toggles whether this video is included in batch processing
    - clicking anywhere else on the row previews that video
    """

    preview_requested = Signal(str)

    def __init__(self, file_path: str, parent: QWidget | None = None):
        super().__init__(parent)

        self.file_path = file_path

        self.setObjectName("FileRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(10)

        self.select_toggle = QPushButton()
        self.select_toggle.setObjectName("InspectorCheckbox")
        self.select_toggle.setCheckable(True)
        self.select_toggle.setChecked(True)
        self.select_toggle.setFixedSize(20, 20)
        self.select_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.select_toggle.toggled.connect(self._update_icon)
        self._update_icon(self.select_toggle.isChecked())

        self.name_label = QLabel(os.path.basename(file_path))
        self.name_label.setObjectName("FileName")
        self.name_label.setToolTip(file_path)
        self.name_label.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
        )

        self.remove_btn = QPushButton()
        self.remove_btn.setObjectName("FileRemoveButton")
        self.remove_btn.setIcon(qta.icon("mdi6.close", color="#b6b6b7"))
        self.remove_btn.setFixedSize(20, 20)
        self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        layout.addWidget(self.select_toggle)
        layout.addWidget(self.name_label)
        layout.addWidget(self.remove_btn)

    def is_selected(self) -> bool:
        return self.select_toggle.isChecked()

    def set_active(self, active: bool) -> None:
        """Highlight this row as the one currently shown in the preview panel."""
        self.setProperty("active", active)
        # Dynamic properties need a manual re-polish for the QSS selector to apply
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.preview_requested.emit(self.file_path)
        super().mousePressEvent(event)

    def _update_icon(self, checked: bool) -> None:
        if checked:
            self.select_toggle.setIcon(qta.icon("mdi6.check-bold", color="#0b0b0c"))
        else:
            self.select_toggle.setIcon(QIcon())


class SidebarPanel(Panel):
    file_selected = Signal(str)
    file_removed = Signal(str)

    def __init__(
        self, title: str, min_width: int | None = None, max_width: int | None = None
    ):
        Panel.__init__(self, min_width, max_width)

        self._active_row: FileRow | None = None

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        top_layout = QHBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("PanelTitle")
        add_button = QPushButton("Add")
        add_button.setObjectName("AddButton")
        add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        add_button.clicked.connect(self._on_add_clicked)

        top_layout.addWidget(title_label)
        top_layout.addStretch()
        top_layout.addWidget(add_button)
        layout.addLayout(top_layout)

        self.file_rows: list[FileRow] = []

        self._list_container = QWidget()
        self._list_container.setObjectName("ListContainer")
        self._list_layout = QVBoxLayout(self._list_container)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(8)
        # Trailing stretch keeps rows pinned to the top
        self._list_layout.addStretch()

        scroll_area = QScrollArea()
        scroll_area.setObjectName("SidebarScrollArea")
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setWidget(self._list_container)

        layout.addWidget(scroll_area)

    # ------------------------------------------------------------ actions

    def _on_add_clicked(self) -> None:
        self.add_files(pick_video_files(self))

    def add_files(self, file_paths: list[str]) -> int:
        """Add several videos; returns how many were really new."""
        return sum(1 for path in file_paths if self.add_file(path))

    def add_file(self, file_path: str) -> bool:
        file_path = str(Path(file_path))  # normalize slashes
        if file_path in self.all_files():  # the same video twice makes no sense
            return False
        row = FileRow(file_path)
        row.remove_btn.clicked.connect(lambda: self._remove_file(row))
        row.preview_requested.connect(lambda: self._activate_row(row))

        # Insert before the trailing stretch
        self._list_layout.insertWidget(self._list_layout.count() - 1, row)
        self.file_rows.append(row)

        if self._active_row is None:
            self._activate_row(row)
        return True

    def _remove_file(self, row: FileRow) -> None:
        file_path = row.file_path

        self.file_rows.remove(row)
        self._list_layout.removeWidget(row)

        if row is self._active_row:
            self._active_row = None
            self.file_removed.emit(file_path)

        row.deleteLater()

        # if self._active_row is None and self.file_rows:
        #     self._activate_row(self.file_rows[0])

    def _activate_row(self, row: FileRow) -> None:
        if self._active_row is not None:
            self._active_row.set_active(False)
        row.set_active(True)
        self._active_row = row

        self.file_selected.emit(row.file_path)

    # ------------------------------------------------------------ public API

    def selected_files(self) -> list[str]:
        """Paths of every video currently marked as selected (checkbox on)."""
        return [row.file_path for row in self.file_rows if row.is_selected()]

    def all_files(self) -> list[str]:
        """Paths of every video in the list, regardless of selection state."""
        return [row.file_path for row in self.file_rows]
