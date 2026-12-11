"""Editor: música de fondo (controles, ajustes y vista previa).

Métodos de JorzonClips (ver src/main.py); los reúne EditorMixin.
"""

from dataclasses import replace
from pathlib import Path
from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QSlider,
    QDoubleSpinBox,
    QCheckBox,
    QSizePolicy,
    QToolButton,
)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from src.infrastructure.app_logging import get_logger
from src.infrastructure.media.background_music import (
    AUDIO_FILE_FILTER,
    MusicOptions,
    is_audio_file,
)

log = get_logger("app")



class EditorMusicMixin:

    def _create_music_controls(self):
        """Tarjeta «Música»: canción, volumen, ducking y punto de inicio.
        Mientras haya canción, suena a la vez que el vídeo para oír cómo
        queda (la escucha previa no baja la música con la voz)."""
        self.editor_music_path = ""

        self.music_audio_output = QAudioOutput(self)
        self.music_player = QMediaPlayer(self)
        self.music_player.setAudioOutput(self.music_audio_output)
        self.music_player.setLoops(QMediaPlayer.Loops.Infinite)

        self.music_choose_button = QPushButton("Elegir canción…")
        self.music_choose_button.setObjectName("secondary")
        self.music_choose_button.clicked.connect(self.choose_editor_music)

        self.music_name_label = QLabel("Sin música")
        self.music_name_label.setObjectName("muted")
        self.music_name_label.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )

        self.music_clear_button = QToolButton()
        self.music_clear_button.setText("✕")
        self.music_clear_button.setToolTip("Quitar la música")
        self.music_clear_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.music_clear_button.clicked.connect(
            lambda: self.set_editor_music("")
        )

        name_row = QHBoxLayout()
        name_row.setSpacing(6)
        name_row.addWidget(self.music_name_label, 1)
        name_row.addWidget(self.music_clear_button)

        self.music_volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.music_volume_slider.setRange(0, 100)
        self.music_volume_slider.setValue(self.settings.music_volume)
        self.music_volume_value = QLabel(f"{self.settings.music_volume} %")
        self.music_volume_value.setObjectName("muted")
        self.music_volume_value.setMinimumWidth(38)
        self.music_volume_slider.valueChanged.connect(
            lambda value: self.music_volume_value.setText(f"{value} %")
        )
        self.music_volume_slider.valueChanged.connect(
            lambda *_: self.update_music_preview_volume()
        )
        volume_row = QHBoxLayout()
        volume_row.setSpacing(6)
        volume_label = QLabel("Volumen")
        volume_label.setObjectName("muted")
        volume_row.addWidget(volume_label)
        volume_row.addWidget(self.music_volume_slider, 1)
        volume_row.addWidget(self.music_volume_value)

        self.music_duck_checkbox = QCheckBox("Bajar cuando hablo")
        self.music_duck_checkbox.setObjectName("toggle")
        self.music_duck_checkbox.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft
        )
        self.music_duck_checkbox.setChecked(self.settings.music_duck)
        self.music_duck_checkbox.setToolTip(
            "La música baja sola mientras suena tu audio y vuelve a subir "
            "al callar. Se aplica al exportar."
        )

        self.music_offset_input = QDoubleSpinBox()
        self.music_offset_input.setRange(0, 3600)
        self.music_offset_input.setDecimals(1)
        self.music_offset_input.setSingleStep(1)
        self.music_offset_input.setPrefix("Empezar en: ")
        self.music_offset_input.setSuffix(" s")
        self.music_offset_input.setToolTip(
            "Segundo de la canción en el que empieza el clip"
        )
        self.music_offset_input.valueChanged.connect(
            lambda *_: self.sync_music_preview(force=True)
        )

        box = QVBoxLayout()
        box.setSpacing(8)
        box.addWidget(self.music_choose_button)
        box.addLayout(name_row)
        box.addLayout(volume_row)
        box.addWidget(self.music_duck_checkbox)
        box.addWidget(self.music_offset_input)

        last = self.settings.editor_music_path
        self.set_editor_music(last if last and is_audio_file(last) else "")
        return box

    def choose_editor_music(self):
        start = self.editor_music_path or self.settings.editor_music_path
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Música de fondo",
            str(Path(start).parent) if start else "",
            AUDIO_FILE_FILTER,
        )
        if path:
            self.set_editor_music(path)

    def set_editor_music(self, path):
        self.editor_music_path = path or ""
        has_music = bool(self.editor_music_path)

        name = Path(path).name if has_music else "Sin música"
        metrics = self.music_name_label.fontMetrics()
        self.music_name_label.setText(
            metrics.elidedText(name, Qt.TextElideMode.ElideMiddle, 170)
        )
        self.music_name_label.setToolTip(path if has_music else "")
        self.music_choose_button.setText(
            "Cambiar canción…" if has_music else "Elegir canción…"
        )
        for widget in (
            self.music_clear_button,
            self.music_volume_slider,
            self.music_duck_checkbox,
            self.music_offset_input,
        ):
            widget.setEnabled(has_music)

        self.music_player.stop()
        self.music_player.setSource(
            QUrl.fromLocalFile(path) if has_music else QUrl()
        )
        if has_music:
            self.music_offset_input.setValue(0)
        self.update_music_preview_volume()
        self.sync_music_preview(force=True)

    def editor_music_options(self):
        if not self.editor_music_path:
            return None
        return MusicOptions(
            path=self.editor_music_path,
            volume=self.music_volume_slider.value() / 100,
            offset=self.music_offset_input.value(),
            duck=self.music_duck_checkbox.isChecked(),
        )

    def save_editor_music_settings(self):
        """Recordar la última canción, el volumen y el ducking."""
        settings = replace(
            self.settings,
            editor_music_path=self.editor_music_path,
            music_volume=self.music_volume_slider.value(),
            music_duck=self.music_duck_checkbox.isChecked(),
        )
        if settings == self.settings:
            return
        self.settings = settings
        try:
            self.settings_store.save(settings)
        except OSError as error:
            log.warning("No se pudo guardar la música de fondo: %s", error)
        settings_page = getattr(self, "settings_page", None)
        if settings_page is not None:
            settings_page.load(settings)

    def apply_music_settings_to_editor(self, settings):
        """Tras guardar en Configuración: mismo volumen y ducking."""
        self.music_volume_slider.setValue(settings.music_volume)
        self.music_duck_checkbox.setChecked(settings.music_duck)

    def update_music_preview_volume(self):
        self.music_audio_output.setVolume(
            self.music_volume_slider.value() / 100
            * self.volume_slider.value() / 100
        )

    def sync_music_preview(self, force=False):
        """Hacer sonar la canción con el vídeo, solo dentro del fragmento
        y en el mismo punto en el que empezará al exportar."""
        player = self.music_player
        playing = (
            player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        )

        video_playing = (
            self.media_player.playbackState()
            == QMediaPlayer.PlaybackState.PlayingState
        )
        if not self.editor_music_path or not video_playing:
            if playing:
                player.pause()
            return

        position = self.media_player.position()
        start = int(self.trim_start.value() * 1000)
        end = int(self.trim_end.value() * 1000)
        if end <= start:
            end = self.media_player.duration()

        if not start <= position < end:
            if playing:
                player.pause()
            return

        target = int(self.music_offset_input.value() * 1000) + position - start
        if player.duration() > 0:
            target %= player.duration()

        if force or not playing or abs(player.position() - target) > 400:
            player.setPosition(target)
        if not playing:
            player.play()
