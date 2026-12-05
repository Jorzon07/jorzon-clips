"""Editor: reproductor, línea de tiempo, recorte y exportación de clips.

Métodos de JorzonClips (ver src/main.py). Usan los atributos
que crea JorzonClips.__init__.
"""

import json
from dataclasses import replace
from pathlib import Path
from PySide6.QtGui import (
    QShortcut,
    QKeySequence,
)
from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QSlider,
    QDoubleSpinBox,
    QProgressBar,
    QComboBox,
    QCheckBox,
    QScrollArea,
    QScrollBar,
    QButtonGroup,
    QGridLayout,
    QSizePolicy,
    QToolButton,
)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtMultimediaWidgets import QVideoWidget
from src.domain.services.eta import EtaEstimator, format_eta
from src.application.clip_export_worker import ClipExportWorker
from src.presentation.widgets.timeline_widget import TimelineWidget
from src.presentation.widgets.format_icons import format_icon
from src.application.timeline_thumbnail_worker import (
    TimelineThumbnailWorker
)
from src.domain.services.subtitles import phrase_chunks
from src.domain.services.vertical_layout import parse_rect
from src.infrastructure.app_logging import get_logger
from src.infrastructure.media.background_music import (
    AUDIO_FILE_FILTER,
    MusicOptions,
    is_audio_file,
)

log = get_logger("app")


class EditorMixin:

    def create_editor_page(self):

        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(25, 15, 25, 15)
        layout.setSpacing(10)

        scroll.setWidget(content)
        page_layout.addWidget(scroll)

        title = QLabel("Editor")
        title.setObjectName("page_title")

        description = QLabel(
            "Ajusta el inicio y el final, elige el formato y exporta."
        )
        description.setObjectName("muted")

        self.player_video = QVideoWidget()
        self.player_video.setMinimumSize(320, 200)
        self.player_video.setStyleSheet(
            "background-color: #000000; border-radius: 16px;"
        )

        # Configuración del reproductor
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.7)

        self.media_player = QMediaPlayer(self)
        self.media_player.setAudioOutput(self.audio_output)
        self.media_player.setVideoOutput(self.player_video)

        # Controles de reproducción
        controls = QHBoxLayout()

        self.play_button = QPushButton("▶ Reproducir")
        self.play_button.setObjectName("primary")
        self.play_button.clicked.connect(self.toggle_playback)

        self.previous_frame_button = QPushButton("◀|")
        self.previous_frame_button.setObjectName("secondary")
        self.previous_frame_button.setToolTip(
            "Retroceder un fotograma"
        )
        self.previous_frame_button.clicked.connect(
            self.previous_frame
        )

        self.next_frame_button = QPushButton("|▶")
        self.next_frame_button.setObjectName("secondary")
        self.next_frame_button.setToolTip(
            "Avanzar un fotograma"
        )
        self.next_frame_button.clicked.connect(
            self.next_frame
        )

        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.setRange(0, 0)
        self.position_slider.sliderMoved.connect(
            self.media_player.setPosition
        )

        self.time_label = QLabel("00:00 / 00:00")
        self.time_label.setObjectName("muted")

        controls.addWidget(self.previous_frame_button)
        controls.addWidget(self.play_button)
        controls.addWidget(self.next_frame_button)
        controls.addWidget(self.position_slider, 1)
        controls.addWidget(self.time_label)

        self.shortcut_previous_frame = QShortcut(
            QKeySequence("Alt+Left"), page
        )
        self.shortcut_previous_frame.activated.connect(
            self.previous_frame
        )

        self.shortcut_next_frame = QShortcut(
            QKeySequence("Alt+Right"), page
        )
        self.shortcut_next_frame.activated.connect(
            self.next_frame
        )

        # Control de volumen
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(70)
        self.volume_slider.setMaximumWidth(150)
        self.volume_slider.valueChanged.connect(
            lambda value: self.audio_output.setVolume(value / 100)
        )
        self.volume_slider.valueChanged.connect(
            lambda *_: self.update_music_preview_volume()
        )


        # Información de la grabación
        self.player_recording_label = QLabel(
            "Ninguna grabación seleccionada"
        )
        self.player_recording_label.setObjectName("muted")


        # Panel de selección del fragmento
        trim_title = QLabel("Seleccionar fragmento")
        trim_title.setObjectName("section_title")

        trim_layout = QHBoxLayout()

        self.trim_start = QDoubleSpinBox()
        self.trim_start.setRange(0, 86400)
        self.trim_start.setDecimals(2)
        self.trim_start.setSuffix(" s")
        self.trim_start.setPrefix("Inicio: ")

        self.trim_end = QDoubleSpinBox()
        self.trim_end.setRange(0, 86400)
        self.trim_end.setDecimals(2)
        self.trim_end.setSuffix(" s")
        self.trim_end.setPrefix("Final: ")

                # Línea de tiempo visual
        self.timeline = TimelineWidget()

        # Eventos de la línea de tiempo
        self.timeline.position_changed.connect(
            self.on_timeline_position_changed
        )

        self.timeline.trim_changed.connect(
            self.on_timeline_trim_changed
        )

        # Controles de zoom
        timeline_tools = QHBoxLayout()

        zoom_label = QLabel("Zoom")
        zoom_label.setObjectName("muted")

        self.timeline_zoom = QSlider(
            Qt.Orientation.Horizontal
        )
        self.timeline_zoom.setRange(1, 20)
        self.timeline_zoom.setValue(1)
        self.timeline_zoom.setMaximumWidth(220)

        self.timeline_zoom_value = QLabel("1×")
        self.timeline_zoom_value.setObjectName("muted")

        self.timeline_follow = QCheckBox(
            "Seguir reproducción"
        )
        self.timeline_follow.setChecked(False)

        timeline_tools.addWidget(zoom_label)
        timeline_tools.addWidget(self.timeline_zoom)
        timeline_tools.addWidget(
            self.timeline_zoom_value
        )
        timeline_tools.addStretch()
        timeline_tools.addWidget(
            self.timeline_follow
        )

        # Desplazamiento horizontal de la línea
        self.timeline_scroll = QScrollBar(
            Qt.Orientation.Horizontal
        )
        self.timeline_scroll.setRange(0, 0)

        self.timeline_zoom.valueChanged.connect(
            self.on_timeline_zoom_changed
        )

        self.timeline_scroll.valueChanged.connect(
            self.timeline.set_view_start
        )

        self.timeline_follow.toggled.connect(
            self.timeline.set_follow_playhead
        )

        self.timeline.viewport_changed.connect(
            self.update_timeline_scrollbar
        )

        self.timeline.viewport_changed.connect(
            lambda *_: self.schedule_timeline_thumbnails()
        )

        # Sincronización de los controles numéricos
        self.trim_start.valueChanged.connect(
            self.sync_timeline_from_inputs
        )

        self.trim_end.valueChanged.connect(
            self.sync_timeline_from_inputs
        )

        mark_start_button = QPushButton("Marcar inicio")
        mark_start_button.setObjectName("secondary")
        mark_start_button.clicked.connect(
            self.mark_trim_start
        )

        mark_end_button = QPushButton("Marcar final")
        mark_end_button.setObjectName("secondary")
        mark_end_button.clicked.connect(
            self.mark_trim_end
        )

        export_button = QPushButton("Exportar clip")
        export_button.setObjectName("primary")
        export_button.clicked.connect(
            self.export_clip
        )

        for widget in (self.trim_start, self.trim_end):
            widget.setMinimumWidth(104)
        for widget in (mark_start_button, mark_end_button):
            widget.setMinimumWidth(100)
        trim_layout.addWidget(self.trim_start)
        trim_layout.addWidget(mark_start_button)
        trim_layout.addWidget(self.trim_end)
        trim_layout.addWidget(mark_end_button)

        # Configuración del formato de exportación

        self.export_format_combo = QComboBox()
        self.export_format_combo.addItem(
            "Horizontal 16:9 (1920×1080)", "horizontal"
        )
        self.export_format_combo.addItem(
            "Vertical 9:16 - Recorte", "vertical_crop"
        )
        self.export_format_combo.addItem(
            "Vertical 9:16 - Fondo desenfocado",
            "vertical_blur"
        )
        self.export_format_combo.addItem(
            "Vertical 9:16 - Cámara arriba", "vertical_camera"
        )

        self.gpu_export_checkbox = QCheckBox(
            "Usar NVIDIA GPU (NVENC)"
        )
        self.gpu_export_checkbox.setChecked(True)


        # Marcadores creados durante el directo
        self.markers_combo = QComboBox()
        self.markers_combo.setEnabled(False)
        self.markers_combo.addItem("Sin marcadores")

        self.use_marker_button = QPushButton("Seleccionar fragmento")
        self.use_marker_button.setObjectName("secondary")
        self.use_marker_button.setEnabled(False)
        self.use_marker_button.setToolTip(
            "Selecciona el fragmento alrededor del marcador "
            "(ajustable en Configuración)"
        )
        self.use_marker_button.clicked.connect(
            self.select_marker_fragment
        )


        # Estado de exportación
        self.export_progress = QProgressBar()
        self.export_progress.setRange(0, 100)
        self.export_progress.setValue(0)
        self.export_progress.setFormat("Exportación: %p%")
        self.export_progress.setVisible(False)

        self.cancel_export_button = QPushButton(
            "Cancelar exportación"
        )
        self.cancel_export_button.setObjectName("secondary")
        self.cancel_export_button.setEnabled(False)
        self.cancel_export_button.setVisible(False)
        self.cancel_export_button.clicked.connect(
            self.cancel_clip_export
        )

        # Formato como tarjetas con dibujo (el combo queda oculto y es
        # el que lee la exportación).
        self.format_tiles = QWidget()
        self.format_tiles.setObjectName("transparent")
        self.export_format_combo.setParent(self.format_tiles)
        self.export_format_combo.hide()
        tiles = QGridLayout(self.format_tiles)
        tiles.setContentsMargins(0, 0, 0, 0)
        tiles.setSpacing(8)
        self.format_group = QButtonGroup(self.format_tiles)
        for index, (kind, text) in enumerate((
            ("horizontal", "Horizontal 16:9"),
            ("crop", "Vertical recorte"),
            ("blur", "Fondo desenfocado"),
            ("camera", "Cámara arriba"),
        )):
            tile = QToolButton()
            tile.setText(text)
            tile.setIcon(format_icon(kind))
            tile.setIconSize(QSize(52, 36))
            tile.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextUnderIcon
            )
            tile.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred
            )
            tile.setObjectName("format")
            tile.setCheckable(True)
            tile.setCursor(Qt.CursorShape.PointingHandCursor)
            tile.setToolTip(self.export_format_combo.itemText(index))
            self.format_group.addButton(tile, index)
            tiles.addWidget(tile, index // 2, index % 2)
        self.format_group.button(0).setChecked(True)
        self.format_group.idClicked.connect(
            self.export_format_combo.setCurrentIndex
        )
        self.export_format_combo.currentIndexChanged.connect(
            lambda index: self.format_group.button(index).setChecked(True)
            if self.format_group.button(index) else None
        )
        # Por defecto, el mismo formato vertical que los Shorts.
        self.export_format_combo.setCurrentIndex(
            self.export_format_combo.findData(
                "vertical_camera"
                if self.settings.short_layout == "camara"
                else "vertical_blur"
            )
        )

        self.gpu_export_checkbox.setText("Usar GPU NVIDIA (NVENC)")
        self.gpu_export_checkbox.setObjectName("toggle")
        self.gpu_export_checkbox.setLayoutDirection(
            Qt.LayoutDirection.RightToLeft
        )

        export_button.setObjectName("big")
        self.play_button.setMinimumWidth(110)

        music_box = self._create_music_controls()

        def glass(*widgets, caption=None):
            frame = QFrame()
            frame.setObjectName("glass")
            box = QVBoxLayout(frame)
            box.setContentsMargins(16, 14, 16, 14)
            box.setSpacing(10)
            if caption:
                label = QLabel(caption.upper())
                label.setObjectName("caps")
                box.addWidget(label)
            for item in widgets:
                if isinstance(item, QWidget):
                    box.addWidget(item)
                else:
                    box.addLayout(item)
            return frame

        # Encabezado
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        self.player_recording_label.setObjectName("pill")
        self.player_recording_label.setMaximumWidth(520)
        header.addWidget(self.player_recording_label)
        layout.addLayout(header)

        columns = QHBoxLayout()
        columns.setSpacing(22)
        left = QVBoxLayout()
        left.setSpacing(12)

        # Reproductor y controles
        left.addWidget(self.player_video, 1)
        controls.addWidget(QLabel("🔊"))
        self.volume_slider.setMaximumWidth(80)
        controls.addWidget(self.volume_slider)
        left.addLayout(controls)

        # Línea de tiempo y recorte
        timeline_header = QHBoxLayout()
        trim_title.setText("Fragmento")
        timeline_hint = QLabel(
            "Arrastra los bordes rosas para recortar · Alt+← / Alt+→ "
            "fotograma a fotograma"
        )
        timeline_hint.setObjectName("muted")
        timeline_hint.setWordWrap(True)
        timeline_hint.setAlignment(Qt.AlignmentFlag.AlignRight)
        timeline_header.addWidget(trim_title)
        timeline_header.addStretch()
        timeline_header.addWidget(timeline_hint, 1)
        left.addWidget(glass(
            timeline_header, self.timeline, timeline_tools,
            self.timeline_scroll, trim_layout,
        ))

        # Panel derecho: formato, opciones, marcadores y exportar
        right = QVBoxLayout()
        right.setSpacing(14)
        right.addWidget(glass(self.format_tiles, caption="Formato"))
        right.addWidget(glass(self.gpu_export_checkbox, caption="Opciones"))
        self.music_card = glass(music_box, caption="Música")
        right.addWidget(self.music_card)
        markers_box = QVBoxLayout()
        markers_box.setSpacing(8)
        markers_box.addWidget(self.markers_combo)
        markers_box.addWidget(self.use_marker_button)
        right.addWidget(glass(markers_box, caption="Marcadores"))
        right.addStretch()
        right.addWidget(self.export_progress)
        right.addWidget(self.cancel_export_button)
        right.addWidget(export_button)

        right_widget = QWidget()
        right_widget.setObjectName("transparent")
        right_widget.setFixedWidth(240)
        right_widget.setLayout(right)
        right.setContentsMargins(0, 0, 0, 0)

        columns.addLayout(left, 1)
        columns.addWidget(right_widget)
        layout.addLayout(columns, 1)

        # Eventos del reproductor
        self.media_player.positionChanged.connect(
            self.update_player_position
        )
        self.media_player.durationChanged.connect(
            self.update_player_duration
        )
        self.media_player.playbackStateChanged.connect(
            self.update_play_button
        )
        self.media_player.playbackStateChanged.connect(
            lambda *_: self.sync_music_preview(force=True)
        )
        self.media_player.positionChanged.connect(
            lambda *_: self.sync_music_preview()
        )
        self.media_player.errorOccurred.connect(
            self.handle_player_error
        )

        return page

    def play_selected_recording(self, item):

        recording_path = item.data(Qt.ItemDataRole.UserRole)

        if not recording_path:
            return

        recording = next(
            (
                rec for rec in self.recordings
                if rec.path == recording_path
            ),
            None
        )

        if recording is None:
            return

        self.pages.setCurrentIndex(3)
        self.load_recording(recording)

    def load_recording(self, recording):

        self.current_recording = recording

        self.active_video_fps = (
            float(recording.fps)
            if recording.fps and recording.fps > 0
            else 30.0
        )

        self.media_player.stop()

        self.invalidate_timeline_thumbnails()

        self.media_player.setSource(
            QUrl.fromLocalFile(recording.path)
        )

        self.trim_start.setValue(0)
        self.trim_end.setValue(0)

        self.player_recording_label.setText(
            f"Reproduciendo: {recording.name}"
        )

        self.load_markers(recording.path)

        self.media_player.play()

    def mark_trim_start(self):

        position = self.media_player.position() / 1000

        self.trim_start.setValue(position)

        self.sync_timeline_from_inputs()

    def mark_trim_end(self):

        position = self.media_player.position() / 1000

        self.trim_end.setValue(position)

        self.sync_timeline_from_inputs()

    def export_clip(self):

        if self.current_recording is None:
            QMessageBox.warning(
                self,
                "Sin grabación",
                "Primero selecciona una grabación."
            )
            return

        if self.export_worker and self.export_worker.isRunning():
            return

        start_time = self.trim_start.value()
        end_time = self.trim_end.value()
        duration = self.media_player.duration() / 1000

        if end_time <= start_time:
            QMessageBox.warning(
                self,
                "Fragmento inválido",
                "El tiempo final debe ser mayor que el inicial."
            )
            return

        if duration <= 0 or end_time > duration:
            QMessageBox.warning(
                self,
                "Tiempo inválido",
                "El fragmento supera la duración de la grabación."
            )
            return

        recording_name = Path(
            self.current_recording.path
        ).stem

        default_name = f"{recording_name}_clip.mp4"

        output_path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar clip",
            str(self.clip_service.clips_directory / default_name),
            "Vídeo MP4 (*.mp4)"
        )

        if not output_path:
            return

        if not output_path.lower().endswith(".mp4"):
            output_path += ".mp4"

        self.export_progress.setValue(0)
        self.export_progress.setVisible(True)

        self.cancel_export_button.setEnabled(True)

        self.cancel_export_button.setVisible(True)

        # El reproductor permanece disponible durante la exportación.
        self.play_button.setEnabled(True)
        self.position_slider.setEnabled(True)

        self.pending_clip_source = self.current_recording.path

        profile_key = self.export_format_combo.currentData()
        use_gpu = self.gpu_export_checkbox.isChecked()

        camera_rect = parse_rect(self.settings.camera_rect)

        if profile_key == "vertical_camera" and camera_rect is None:
            QMessageBox.warning(
                self,
                "Falta la cámara",
                "Configura la posición de tu cámara en Configuración > "
                "Formato vertical (o pulsa \"Detectar en OBS\")."
            )
            self.export_progress.setVisible(False)
            self.cancel_export_button.setEnabled(False)
            self.cancel_export_button.setVisible(False)
            self.pending_clip_source = None
            return

        music = self.editor_music_options()
        if music is not None and not is_audio_file(music.path):
            QMessageBox.warning(
                self,
                "Falta la canción",
                "No se encuentra la canción de fondo:\n"
                f"{music.path}\n\nElige otra o quítala."
            )
            self.export_progress.setVisible(False)
            self.cancel_export_button.setEnabled(False)
            self.cancel_export_button.setVisible(False)
            self.pending_clip_source = None
            return
        self.save_editor_music_settings()

        self.export_format_combo.setEnabled(False)
        self.format_tiles.setEnabled(False)
        self.gpu_export_checkbox.setEnabled(False)
        self.music_card.setEnabled(False)

        self.export_worker = ClipExportWorker(
            clip_service=self.clip_service,
            input_path=self.current_recording.path,
            output_path=output_path,
            start_time=start_time,
            end_time=end_time,
            profile_key=profile_key,
            use_gpu=use_gpu,
            camera_rect=camera_rect,
            input_size=(
                self.current_recording.width,
                self.current_recording.height
            ),
            subtitle_chunks=self._editor_subtitles(profile_key),
            karaoke=self.settings.short_karaoke,
            music=music,
        )

        self.export_eta = EtaEstimator(min_span=5.0)
        self.export_progress.setFormat("Exportación: %p%")
        self.export_worker.progress.connect(self.on_clip_export_progress)

        self.export_worker.completed.connect(
            self.on_clip_export_completed
        )

        self.export_worker.failed.connect(
            self.on_clip_export_failed
        )

        self.export_worker.canceled.connect(
            self.on_clip_export_canceled
        )

        self.export_worker.finished.connect(
            self.on_clip_export_thread_finished
        )

        self.export_worker.start()

    def _editor_subtitles(self, profile_key):
        """Subtítulos para exportar en vertical desde el Editor: los de
        Whisper (o los corregidos) del clip automático de esta grabación."""
        if profile_key == "horizontal" or not self.settings.short_subtitles:
            return None
        clip = self.auto_clip_repository.get_by_path(self.current_recording.path)
        if clip is None or not clip.words_json:
            return None
        try:
            transcript = json.loads(clip.words_json)
            saved = json.loads(clip.subtitles_json) if clip.subtitles_json else []
        except ValueError:
            return None
        words = [
            word
            for segment in transcript.get("segments", [])
            for word in segment.get("words", [])
        ]
        chunks = phrase_chunks(words, 0.0, float("inf"))
        if saved:
            # Lo corregido a mano manda; fuera de ese tramo, Whisper.
            first, last = saved[0]["start"], saved[-1]["end"]
            chunks = sorted(
                saved + [
                    chunk for chunk in chunks
                    if chunk["end"] <= first or chunk["start"] >= last
                ],
                key=lambda chunk: chunk["start"],
            )
        return chunks or None

    def cancel_clip_export(self):

        if self.export_worker and self.export_worker.isRunning():

            self.cancel_export_button.setEnabled(False)

            self.cancel_export_button.setVisible(False)
            self.cancel_export_button.setText(
                "Cancelando..."
            )

            self.export_worker.cancel()

    def on_clip_export_progress(self, value):
        """Porcentaje de la exportación y tiempo que falta."""
        self.export_progress.setValue(value)
        self.export_eta.update(value / 100)
        remaining = self.export_eta.remaining()
        text = "Exportación: %p%"
        if remaining is not None and value < 100:
            text += f" · {format_eta(remaining)}"
        self.export_progress.setFormat(text)

    def on_clip_export_completed(self, output_path):

        try:
            clip = self.clip_library_service.register_clip(
                path=output_path,
                source_recording_path=self.pending_clip_source
            )

            self.refresh_clips()

            QMessageBox.information(
                self,
                "Clip exportado",
                f"El clip se generó y guardó correctamente.\n\n"
                f"Nombre: {clip.name}\n"
                f"Duración: {clip.duration_formatted}\n"
                f"Resolución: {clip.resolution}\n\n"
                "Puedes encontrarlo en Clips destacados."
            )

        except Exception as error:

            QMessageBox.warning(
                self,
                "Clip exportado parcialmente",
                "El vídeo se generó correctamente, pero no "
                "se pudo registrar en la biblioteca.\n\n"
                f"Archivo: {output_path}\n\n"
                f"Error: {error}"
            )

        finally:
            self.pending_clip_source = None

    def on_clip_export_failed(self, error):

        QMessageBox.critical(
            self,
            "Error al exportar",
            error
        )

    def on_clip_export_canceled(self):

        QMessageBox.information(
            self,
            "Exportación cancelada",
            "La exportación se canceló correctamente."
        )

    def on_clip_export_thread_finished(self):

        self.play_button.setEnabled(True)
        self.position_slider.setEnabled(True)

        self.cancel_export_button.setEnabled(False)

        self.cancel_export_button.setVisible(False)
        self.cancel_export_button.setText(
            "Cancelar exportación"
        )

        self.export_progress.setVisible(False)
        self.export_format_combo.setEnabled(True)
        self.format_tiles.setEnabled(True)
        self.gpu_export_checkbox.setEnabled(True)
        self.music_card.setEnabled(True)

    # --- Música de fondo ------------------------------------------------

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

    def toggle_playback(self):

        if self.media_player.source().isEmpty():
            QMessageBox.information(
                self,
                "Reproductor",
                "Primero selecciona una grabación."
            )
            return

        if (
            self.media_player.playbackState()
            == QMediaPlayer.PlaybackState.PlayingState
        ):
            self.media_player.pause()
        else:
            if (
                self.media_player.duration() > 0
                and self.media_player.position()
                >= self.media_player.duration()
            ):
                self.media_player.setPosition(0)

            self.media_player.play()

    def update_player_position(self, position):

        if not self.position_slider.isSliderDown():
            self.position_slider.setValue(position)

        self.update_time_label()

        self.timeline.set_position(position)

    def update_player_duration(self, duration):

        self.position_slider.setRange(0, duration)

        duration_seconds = duration / 1000

        # Actualizar la duración de la línea de tiempo
        self.timeline.set_duration(duration)

        if duration > 0 and self.timeline_zoom.value() != 1:
            self.timeline_zoom.setValue(1)

        # Actualizar los controles numéricos
        self.trim_start.blockSignals(True)
        self.trim_end.blockSignals(True)

        try:
            self.trim_start.setMaximum(duration_seconds)
            self.trim_end.setMaximum(duration_seconds)

            self.trim_start.setValue(0)
            self.trim_end.setValue(duration_seconds)

            # Recorte propuesto por el análisis automático.
            if self.pending_trim and duration_seconds > 0:
                start, end = self.pending_trim
                self.trim_start.setValue(max(0.0, min(start, duration_seconds)))
                self.trim_end.setValue(max(0.0, min(end, duration_seconds)))

        finally:
            self.trim_start.blockSignals(False)
            self.trim_end.blockSignals(False)

        if self.pending_trim and duration_seconds > 0:
            self.pending_trim = None
            self.sync_timeline_from_inputs()
            self.media_player.setPosition(
                int(self.trim_start.value() * 1000)
            )

        self.update_time_label()

        if duration > 0:
            self.schedule_timeline_thumbnails()

    def schedule_timeline_thumbnails(self):
        """Programar una actualización al terminar el movimiento."""
        if self.timeline.duration <= 0:
            return

        self.timeline_thumbnail_timer.start(350)

    def invalidate_timeline_thumbnails(self):
        """Invalidar resultados de solicitudes anteriores."""
        self.timeline_thumbnail_timer.stop()
        self.timeline_thumbnail_generation += 1
        self.timeline_thumbnail_request = None

        for worker in list(self.timeline_thumbnail_workers):
            worker.requestInterruption()

        self.timeline.clear_thumbnails()

    def request_timeline_thumbnails(self):
        """Generar miniaturas para la ventana temporal visible."""
        source = self.media_player.source()

        if source.isEmpty():
            return

        video_path = source.toLocalFile()

        if not video_path:
            return

        duration_ms = self.timeline.duration

        if duration_ms <= 0:
            return

        start_ms = self.timeline.view_start
        end_ms = min(
            duration_ms,
            start_ms + self.timeline.visible_duration()
        )

        if end_ms <= start_ms:
            return

        count = 12

        request = (
            video_path,
            duration_ms,
            start_ms,
            end_ms,
            count
        )

        if request == self.timeline_thumbnail_request:
            return

        self.timeline_thumbnail_generation += 1
        generation = self.timeline_thumbnail_generation

        self.timeline_thumbnail_request = request

        # Las miniaturas antiguas dejan de representar
        # el intervalo actual.
        self.timeline.clear_thumbnails()

        for worker in list(self.timeline_thumbnail_workers):
            worker.requestInterruption()

        worker = TimelineThumbnailWorker(
            video_path=video_path,
            duration_ms=duration_ms,
            start_ms=start_ms,
            end_ms=end_ms,
            count=count,
            request_key=(generation, request)
        )

        self.timeline_thumbnail_workers.add(worker)

        worker.completed.connect(
            self.on_timeline_thumbnails_ready
        )

        worker.failed.connect(
            self.on_timeline_thumbnails_failed
        )

        worker.finished.connect(
            lambda w=worker:
                self.on_timeline_worker_finished(w)
        )

        worker.start()

    def on_timeline_thumbnails_ready(self, key, paths):
        generation, request = key

        if generation != self.timeline_thumbnail_generation:
            return

        if request != self.timeline_thumbnail_request:
            return

        _, _, start_ms, end_ms, _ = request

        self.timeline.set_thumbnails(
            paths,
            start_ms=start_ms,
            end_ms=end_ms
        )

    def on_timeline_thumbnails_failed(self, key, error):
        generation, request = key

        if generation != self.timeline_thumbnail_generation:
            return

        if request != self.timeline_thumbnail_request:
            return

        print(
            "[Jorzon Clips] Error al generar "
            f"miniaturas adaptativas: {error}"
        )

        # Permitir reintentar.
        self.timeline_thumbnail_request = None

    def on_timeline_worker_finished(self, worker):
        """Liberar el trabajador cuando finalice."""
        self.timeline_thumbnail_workers.discard(worker)
        worker.deleteLater()

    def update_time_label(self):

        current = self.media_player.position() // 1000
        total = self.media_player.duration() // 1000

        current_time = (
            f"{current // 60:02}:{current % 60:02}"
        )

        total_time = (
            f"{total // 60:02}:{total % 60:02}"
        )

        self.time_label.setText(
            f"{current_time} / {total_time}"
        )

    def update_play_button(self, state):

        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.play_button.setText("⏸ Pausar")
        else:
            self.play_button.setText("▶ Reproducir")

    def handle_player_error(self, error, error_string):

        if error != QMediaPlayer.Error.NoError:
            QMessageBox.warning(
                self,
                "Error de reproducción",
                f"No se pudo reproducir el vídeo:\n{error_string}"
            )

    def on_timeline_position_changed(self, position_ms):
        """Mover el reproductor desde la línea de tiempo."""
        self.media_player.setPosition(position_ms)

    def on_timeline_trim_changed(self, start_ms, end_ms):
        """Actualizar los controles de recorte desde la línea de tiempo."""
        self.trim_start.blockSignals(True)
        self.trim_end.blockSignals(True)

        try:
            self.trim_start.setValue(start_ms / 1000)
            self.trim_end.setValue(end_ms / 1000)
        finally:
            self.trim_start.blockSignals(False)
            self.trim_end.blockSignals(False)

    def sync_timeline_from_inputs(self):
        """Actualizar la línea de tiempo desde los controles numéricos."""
        self.timeline.set_trim(
            int(self.trim_start.value() * 1000),
            int(self.trim_end.value() * 1000)
        )

    def on_timeline_zoom_changed(self, zoom):
        """Modificar el nivel de zoom."""
        self.timeline.set_zoom(zoom)

        self.timeline_zoom_value.setText(
            f"{zoom}×"
        )

        self.update_timeline_scrollbar(
            self.timeline.view_start,
            self.timeline.max_view_start()
        )

    def update_timeline_scrollbar(
        self, view_start, max_start
    ):
        """Sincronizar la barra de desplazamiento."""
        self.timeline_scroll.blockSignals(True)

        try:
            self.timeline_scroll.setRange(
                0, max_start
            )
            self.timeline_scroll.setValue(
                view_start
            )

            self.timeline_scroll.setPageStep(
                max(
                    1,
                    self.timeline.visible_duration()
                )
            )

            self.timeline_scroll.setEnabled(
                max_start > 0
            )

        finally:
            self.timeline_scroll.blockSignals(False)

    def step_video_frame(self, direction):
        """Avanzar o retroceder aproximadamente un fotograma."""
        if self.media_player.source().isEmpty():
            return

        duration = self.media_player.duration()

        if duration <= 0:
            return

        fps = self.active_video_fps

        if fps <= 0:
            fps = 30.0

        frame_duration_ms = 1000.0 / fps

        # Detener la reproducción para editar.
        self.media_player.pause()

        current = self.media_player.position()

        # Evitar errores acumulados por redondeo.
        current_frame = round(
            current / frame_duration_ms
        )

        target_frame = current_frame + direction

        target_ms = round(
            target_frame * frame_duration_ms
        )

        target_ms = max(
            0, min(target_ms, duration)
        )

        self.media_player.setPosition(target_ms)

    def previous_frame(self):
        self.step_video_frame(-1)

    def next_frame(self):
        self.step_video_frame(1)

    def load_markers(self, recording_path):
        self.current_markers = (
            self.marker_repository.get_by_recording(recording_path)
            if recording_path
            else []
        )

        self.timeline.set_markers(
            marker.offset_seconds * 1000
            for marker in self.current_markers
        )

        self.markers_combo.clear()

        if not self.current_markers:
            self.markers_combo.addItem("Sin marcadores")
            self.markers_combo.setEnabled(False)
            self.use_marker_button.setEnabled(False)
            return

        for index, marker in enumerate(self.current_markers, start=1):
            total = int(marker.offset_seconds)
            hours, remainder = divmod(total, 3600)
            minutes, seconds = divmod(remainder, 60)
            label = marker.label or f"Marcador {index}"

            self.markers_combo.addItem(
                f"{label} · {hours:02}:{minutes:02}:{seconds:02}",
                marker.offset_seconds
            )

        self.markers_combo.setEnabled(True)
        self.use_marker_button.setEnabled(True)

    def select_marker_fragment(self):
        offset = self.markers_combo.currentData()

        if offset is None:
            return

        duration = self.media_player.duration() / 1000

        if duration <= 0:
            return

        start = max(0.0, offset - self.settings.marker_seconds_before)
        end = min(duration, offset + self.settings.marker_seconds_after)

        if end <= start:
            return

        # Fijar primero el final para que el inicio
        # nunca quede por delante de él.
        self.trim_end.setValue(end)
        self.trim_start.setValue(start)
        self.sync_timeline_from_inputs()

        self.media_player.setPosition(int(start * 1000))
