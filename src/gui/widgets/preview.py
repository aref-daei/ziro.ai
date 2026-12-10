import time

import qtawesome as qta
from PySide6.QtCore import QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QImage, QPainter, QPainterPath
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QStyle,
    QStyleOption,
    QVBoxLayout,
    QWidget,
)

from .panel import Panel


def _format_ms(ms: int) -> str:
    """Format a millisecond duration as mm:ss for the time label."""
    total_seconds = max(ms, 0) // 1000
    minutes, seconds = divmod(total_seconds, 60)
    return f"{minutes:02d}:{seconds:02d}"


class VideoDisplay(QWidget):
    """Video renderer based on QVideoSink and QWidget painting.

    It is a plain widget (no native video surface), so other widgets such as
    the drop overlay can be stacked above it.
    """

    # Keep in sync with `border-radius` of #PreviewVideoWidget in preview.qss
    _RADIUS = 8
    # Spend at most about a third of the GUI thread on frame conversion
    _COST_FACTOR = 2.0
    _MAX_PAINT_DELAY = 0.25  # seconds

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        self.setObjectName("PreviewVideoWidget")

        self.video_sink = QVideoSink(self)

        self._frame = None  # latest QVideoFrame (implicitly shared, no copy)
        self._image = QImage()  # converted version of `_frame`
        self._image_is_current = False
        self._next_paint_at = 0.0

        self._repaint_timer = QTimer(self)
        self._repaint_timer.setSingleShot(True)
        self._repaint_timer.timeout.connect(self.update)

        self.video_sink.videoFrameChanged.connect(self._on_video_frame_changed)

    def _on_video_frame_changed(self, frame) -> None:
        if not frame.isValid():
            return

        self._frame = frame
        self._image_is_current = False

        if not self._repaint_timer.isActive():
            wait = max(0.0, self._next_paint_at - time.monotonic())
            self._repaint_timer.start(int(wait * 1000))

    def clear(self) -> None:
        self._frame = None
        self._image = QImage()
        self._image_is_current = False
        self._repaint_timer.stop()
        self.update()

    def _current_image(self) -> QImage:
        if self._frame is not None and not self._image_is_current:
            started = time.monotonic()
            self._image = self._frame.toImage()
            self._image_is_current = True

            cost = time.monotonic() - started
            self._next_paint_at = time.monotonic() + min(
                cost * self._COST_FACTOR, self._MAX_PAINT_DELAY
            )
        return self._image

    def paintEvent(self, event) -> None:
        painter = QPainter(self)

        # A plain QWidget subclass does not draw its stylesheet background
        # and border by itself: ask the style to (see preview.qss).
        option = QStyleOption()
        option.initFrom(self)
        self.style().drawPrimitive(
            QStyle.PrimitiveElement.PE_Widget, option, painter, self
        )

        image = self._current_image()
        if image.isNull():
            return

        # Draw inside the 1px border, clipped to the rounded corners
        inner = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        clip = QPainterPath()
        clip.addRoundedRect(inner, self._RADIUS - 1, self._RADIUS - 1)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setClipPath(clip)

        # Preserve the video's aspect ratio.
        scaled_size = image.size()
        scaled_size.scale(inner.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)

        x = inner.x() + (inner.width() - scaled_size.width()) / 2
        y = inner.y() + (inner.height() - scaled_size.height()) / 2
        target = QRectF(x, y, scaled_size.width(), scaled_size.height())

        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(target, image)


class PreviewPanel(Panel):
    EMPTY_TEXT = "Select a video from the list to preview it"

    def __init__(
        self, title: str, min_width: int | None = None, max_width: int | None = None
    ):
        Panel.__init__(self, min_width, max_width)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        title_label = QLabel(title)
        title_label.setObjectName("PanelTitle")
        layout.addWidget(title_label)

        # -------- Stage: placeholder page / video page --------
        self.video_widget = VideoDisplay()
        self.video_widget.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Expanding,
        )

        # Placeholder shown before a video is picked, while it loads, or if
        # it cannot be previewed
        self.empty_label = QLabel(self.EMPTY_TEXT)
        self.empty_label.setObjectName("PreviewEmptyLabel")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)

        self.stage = QStackedWidget()
        self.stage.setObjectName("PreviewStage")
        self.stage.addWidget(self.empty_label)
        self.stage.addWidget(self.video_widget)
        self.stage.setCurrentWidget(self.empty_label)
        layout.addWidget(self.stage, 1)

        self._waiting_for_frame = False
        self.current_file: str | None = None  # file shown (or loading) now

        # -------- Media player backend --------
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.player.setVideoSink(self.video_widget.video_sink)

        self.player.positionChanged.connect(self._on_position_changed)
        self.player.durationChanged.connect(self._on_duration_changed)
        self.player.playbackStateChanged.connect(self._on_playback_state_changed)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.errorOccurred.connect(self._on_error)
        self.video_widget.video_sink.videoFrameChanged.connect(self._on_video_frame)

        # -------- Controls row: play/pause, seek slider, time label --------
        controls_row = QHBoxLayout()
        controls_row.setSpacing(10)

        self.play_btn = QPushButton()
        self.play_btn.setObjectName("PreviewPlayButton")
        self.play_btn.setFixedSize(32, 32)
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.clicked.connect(self._toggle_playback)
        self.play_btn.setEnabled(False)
        self._set_play_icon(playing=False)

        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setObjectName("PreviewSlider")
        self.position_slider.setRange(0, 0)
        self.position_slider.setEnabled(False)
        self.position_slider.sliderMoved.connect(self.player.setPosition)

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setObjectName("PreviewTimeLabel")

        controls_row.addWidget(self.play_btn)
        controls_row.addWidget(self.position_slider, 1)
        controls_row.addWidget(self.time_label)

        layout.addLayout(controls_row)

    # ------------------------------------------------------------ public API

    def load_video(self, file_path: str) -> None:
        # Go back to the placeholder first: the video page must stay hidden
        # until the new file has produced a frame of its own.
        self.current_file = file_path
        self._waiting_for_frame = True
        self.player.stop()
        self.video_widget.clear()

        self.empty_label.setText("Loading preview...")
        self.stage.setCurrentWidget(self.empty_label)

        self.player.setSource(QUrl.fromLocalFile(file_path))
        self.play_btn.setEnabled(True)
        self.position_slider.setEnabled(True)

    def clear_preview(self) -> None:
        self.current_file = None
        self.player.stop()
        self.player.setSource(QUrl())

        self.video_widget.clear()

        self._waiting_for_frame = False

        self.empty_label.setText(self.EMPTY_TEXT)
        self.stage.setCurrentWidget(self.empty_label)

        self.play_btn.setEnabled(False)
        self.position_slider.setEnabled(False)

        self.position_slider.setValue(0)
        self.time_label.setText("00:00 / 00:00")

    # ------------------------------------------------------------ first frame

    def _on_media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        # A freshly loaded player renders nothing until it is played or paused.
        # Pausing (unless the user already pressed play) decodes the first
        # frame, which is what the preview should show.
        if (
            status == QMediaPlayer.MediaStatus.LoadedMedia
            and self.player.playbackState() == QMediaPlayer.PlaybackState.StoppedState
        ):
            self.player.pause()

    def _on_video_frame(self, frame) -> None:
        if self._waiting_for_frame and frame.isValid():
            self._waiting_for_frame = False
            self.stage.setCurrentWidget(self.video_widget)
            self.video_widget.update()

    def _on_error(self, error, message: str) -> None:
        self._waiting_for_frame = False
        self.video_widget.clear()

        self.empty_label.setText(f"This file can't be previewed.\n{message}")
        self.stage.setCurrentWidget(self.empty_label)
        self.play_btn.setEnabled(False)
        self.position_slider.setEnabled(False)

    # ------------------------------------------------------------ playback control

    def _toggle_playback(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _on_playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        self._set_play_icon(playing=state == QMediaPlayer.PlaybackState.PlayingState)

    def _set_play_icon(self, playing: bool) -> None:
        icon_name = "mdi6.pause" if playing else "mdi6.play"
        self.play_btn.setIcon(qta.icon(icon_name, color="#0b0b0c"))

    # ------------------------------------------------------------ slider/time sync

    def _on_position_changed(self, position: int) -> None:
        if not self.position_slider.isSliderDown():
            self.position_slider.setValue(position)
        self._update_time_label(position, self.player.duration())

    def _on_duration_changed(self, duration: int) -> None:
        self.position_slider.setRange(0, duration)
        self._update_time_label(self.player.position(), duration)

    def _update_time_label(self, position: int, duration: int) -> None:
        self.time_label.setText(f"{_format_ms(position)} / {_format_ms(duration)}")
