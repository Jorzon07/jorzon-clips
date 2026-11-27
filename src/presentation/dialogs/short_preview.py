"""Ver el Short dentro de la app antes de publicarlo."""

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
)
from PySide6.QtCore import Qt


class ShortPreviewDialog(QDialog):
    """Reproductor vertical 9:16 con el texto para publicar debajo."""

    def __init__(self, path, title="", text="", music="", parent=None):
        super().__init__(parent)
        self._path = Path(path)
        self.setWindowTitle(title or self._path.stem)
        self.resize(460, 900)

        layout = QVBoxLayout(self)

        self.video = QVideoWidget()
        self.video.setMinimumSize(360, 640)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video)
        self.player.setSource(QUrl.fromLocalFile(str(self._path)))

        self.position = QSlider(Qt.Orientation.Horizontal)
        self.position.sliderMoved.connect(self.player.setPosition)
        self.player.durationChanged.connect(
            lambda ms: self.position.setRange(0, ms)
        )
        self.player.positionChanged.connect(self._on_position)

        self.play_button = QPushButton("⏸ Pausa")
        self.play_button.setObjectName("primary")
        self.play_button.clicked.connect(self._toggle)
        self.player.playbackStateChanged.connect(self._on_state)

        folder_button = QPushButton("Abrir carpeta")
        folder_button.setObjectName("secondary")
        folder_button.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(self._path.parent))
            )
        )
        close_button = QPushButton("Cerrar")
        close_button.setObjectName("secondary")
        close_button.clicked.connect(self.close)

        controls = QHBoxLayout()
        controls.addWidget(self.play_button)
        controls.addWidget(self.position, 1)

        buttons = QHBoxLayout()
        buttons.addWidget(folder_button)
        buttons.addStretch()
        buttons.addWidget(close_button)

        layout.addWidget(self.video, 1)
        layout.addLayout(controls)

        if text:
            caption = QLabel(text)
            caption.setObjectName("muted")
            caption.setWordWrap(True)
            caption.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            layout.addWidget(caption)

        if music:
            # Ideas para poner la música al subirlo a TikTok.
            music_label = QLabel("🎵 " + music)
            music_label.setWordWrap(True)
            music_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse
            )
            layout.addWidget(music_label)

        layout.addLayout(buttons)

        self.player.play()

    def _on_position(self, ms):
        if not self.position.isSliderDown():
            self.position.setValue(ms)

    def _toggle(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            if self.player.position() >= max(0, self.player.duration() - 50):
                self.player.setPosition(0)
            self.player.play()

    def _on_state(self, state):
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setText("⏸ Pausa" if playing else "▶ Ver")

    def done(self, result):
        # Soltar el archivo para que se pueda rehacer o borrar.
        self.player.stop()
        self.player.setSource(QUrl())
        super().done(result)

    def closeEvent(self, event):
        self.player.stop()
        self.player.setSource(QUrl())
        super().closeEvent(event)
