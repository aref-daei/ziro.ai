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
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop, True)

        self.setStyleSheet("""
            QFrame#DropOverlay {
                background-color: rgba(20, 20, 20, 160);
                border: none;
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

        self._visible = False

        parent.installEventFilter(self)
        self.hide()

    def show_overlay(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return

        self._visible = True
        self.setGeometry(parent.rect())
        self.show()
        self.raise_()

    def hide_overlay(self) -> None:
        self._visible = False
        self.hide()

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        parent = self.parentWidget()

        if parent is not None and obj is parent:
            event_type = event.type()

            if event_type in (QEvent.Type.Resize, QEvent.Type.Move):
                self.setGeometry(parent.rect())

            elif event_type == QEvent.Type.WindowStateChange:
                self.setGeometry(parent.rect())
                if self._visible:
                    self.raise_()

        return False
