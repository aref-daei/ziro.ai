from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class DropOverlay(QFrame):
    """Full-size transparent overlay displayed above child widgets."""

    def __init__(
        self, parent: QWidget, text: str = "Drop videos or folders to add them"
    ):
        super().__init__(parent)

        self.setObjectName("DropOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self.setStyleSheet("""
            QFrame#DropOverlay {
                background-color: rgba(20, 20, 20, 160);
                border: none;
                border-radius: 0px;
            }

            QLabel#DropOverlayLabel {
                color: #ffffff;
                font-size: 20px;
                font-weight: 600;
                background: transparent;
                border: none;
            }
        """)

        layout = QVBoxLayout(self)

        label = QLabel(text)
        label.setObjectName("DropOverlayLabel")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(label)

        parent.installEventFilter(self)
        self.hide()

    def show_overlay(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return

        self.setGeometry(parent.rect())
        self.show()
        self.raise_()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        parent = self.parentWidget()

        if parent is not None and obj is parent:
            if event.type() == QEvent.Type.Resize:
                self.setGeometry(parent.rect())

        return False
