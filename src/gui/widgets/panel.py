from PySide6.QtWidgets import QFrame


class Panel(QFrame):
    def __init__(self, min_width: int | None = None, max_width: int | None = None):
        super().__init__()

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setObjectName("Panel")

        if min_width is not None:
            self.setMinimumWidth(min_width)
        if max_width is not None:
            self.setMaximumWidth(max_width)
