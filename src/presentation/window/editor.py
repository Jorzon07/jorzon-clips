"""Editor: reproductor, línea de tiempo, recorte y exportación de clips.

Métodos de JorzonClips (ver src/main.py). Usan los atributos
que crea JorzonClips.__init__.
"""

from PySide6.QtGui import (
    QShortcut,
    QKeySequence,
)
from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtWidgets import (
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
from src.presentation.widgets.timeline_widget import TimelineWidget
from src.presentation.widgets.format_icons import format_icon
from src.infrastructure.app_logging import get_logger

from src.presentation.window.editor_export import EditorExportMixin
from src.presentation.window.editor_music import EditorMusicMixin
from src.presentation.window.editor_timeline import EditorTimelineMixin

log = get_logger("app")


class EditorMixin(EditorExportMixin, EditorMusicMixin, EditorTimelineMixin):
    """Página del editor. La exportación, la música y la línea de tiempo
    están en editor_export.py, editor_music.py y editor_timeline.py."""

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
