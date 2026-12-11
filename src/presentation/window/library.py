"""Grabaciones y «Mis clips»: importar, listar, reproducir y borrar.

Métodos de JorzonClips (ver src/main.py). Usan los atributos
que crea JorzonClips.__init__.
"""

from pathlib import Path
from PySide6.QtGui import (
    QIcon,
)
from PySide6.QtCore import Qt, QSize, QUrl
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from src.application.recording_import_worker import RecordingImportWorker
from src.presentation.widgets.job_progress import JobProgress
from src.infrastructure.app_logging import get_logger

log = get_logger("app")


class LibraryMixin:

    def create_recordings_page(self):

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 25, 30, 25)

        title = QLabel("Grabaciones")
        title.setObjectName("page_title")

        description = QLabel(
            "Los vídeos que guarda OBS (directos completos y replays). Doble clic para abrir uno en el editor."
        )
        description.setObjectName("muted")

        self.library_list = QListWidget()
        self.library_list.setIconSize(QSize(120, 68))
        self.library_list.setSpacing(5)
        self.library_list.itemDoubleClicked.connect(
            self.play_selected_recording
        )

        button = QPushButton("+ Importar grabación")
        button.setObjectName("primary")
        button.clicked.connect(self.import_recording)

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addSpacing(15)
        analyze_button = QPushButton("Analizar directo completo")
        analyze_button.setObjectName("secondary")
        analyze_button.setToolTip(
            "Whisper transcribe la grabación entera y Gemini elige los "
            "mejores momentos"
        )
        analyze_button.clicked.connect(self.analyze_selected_recording)

        youtube_button = QPushButton("Crear vídeo para YouTube")
        youtube_button.setObjectName("secondary")
        youtube_button.setToolTip(
            "Gemini elige los mejores tramos del directo y se monta un "
            "vídeo horizontal sin tiempos muertos, con capítulos"
        )
        youtube_button.clicked.connect(
            self.create_youtube_for_selected_recording
        )

        buttons = QHBoxLayout()
        buttons.addWidget(button)
        buttons.addWidget(analyze_button)
        buttons.addWidget(youtube_button)
        buttons.addStretch()

        self.youtube_status_label = QLabel("")
        self.youtube_status_label.setObjectName("tip")
        self.youtube_status_label.setWordWrap(True)
        self.youtube_status_label.hide()

        self.youtube_result_button = QPushButton("Ver último vídeo de YouTube")
        self.youtube_result_button.setObjectName("secondary")
        self.youtube_result_button.clicked.connect(
            self.show_latest_youtube_result
        )
        self.youtube_result_button.hide()
        youtube_folder_button = QPushButton("Carpeta de YouTube")
        youtube_folder_button.setObjectName("secondary")
        youtube_folder_button.clicked.connect(self.open_youtube_folder)

        youtube_row = QHBoxLayout()
        youtube_row.addWidget(self.youtube_status_label, 1)
        youtube_row.addWidget(self.youtube_result_button)
        youtube_row.addWidget(youtube_folder_button)

        layout.addLayout(buttons)
        layout.addLayout(youtube_row)
        # Progreso del vídeo de YouTube, con el tiempo que falta y pausa.
        self.youtube_progress = JobProgress("Vídeo para YouTube")
        layout.addWidget(self.youtube_progress)
        layout.addWidget(self.library_list, 1)

        return page

    def create_clips_page(self):

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 25, 30, 25)
        layout.setSpacing(15)

        title = QLabel("Mis clips y Shorts")
        title.setObjectName("page_title")

        description = QLabel(
            "Todo lo que has exportado: los Shorts 9:16 que salen solos y los clips que recortas en el editor."
        )
        description.setObjectName("muted")

        actions = QHBoxLayout()

        self.play_clip_button = QPushButton("▶ Reproducir")
        self.play_clip_button.setObjectName("secondary")
        self.play_clip_button.clicked.connect(
            self.play_selected_clip
        )

        self.delete_clip_button = QPushButton("Eliminar clip")
        self.delete_clip_button.setObjectName("secondary")
        self.delete_clip_button.clicked.connect(
            self.delete_selected_clip
        )

        actions.addWidget(self.play_clip_button)
        actions.addWidget(self.delete_clip_button)
        actions.addStretch()

        self.clips_list = QListWidget()
        self.clips_list.setIconSize(QSize(120, 68))
        self.clips_list.setSpacing(5)

        self.clips_list.itemDoubleClicked.connect(
            self.play_selected_clip
        )

        layout.addWidget(title)
        layout.addWidget(description)
        layout.addLayout(actions)
        layout.addWidget(self.clips_list, 1)

        return page

    def import_recording(self):

        if self.import_worker is not None and self.import_worker.isRunning():
            self.show_obs_message("Ya se están importando grabaciones…")
            return

        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Seleccionar grabaciones",
            str(Path.home()),
            "Vídeos (*.mp4 *.mkv *.mov *.avi *.webm)"
        )

        if not files:
            return

        # En segundo plano: leer la información y sacar la miniatura de
        # un vídeo largo tarda y congelaría la ventana.
        worker = RecordingImportWorker(self.recording_service, files, self)
        worker.progress.connect(self._on_import_progress)
        worker.imported.connect(self._on_recording_imported)
        worker.done.connect(self._on_import_done)
        self.import_worker = worker
        worker.start()

    def _on_import_progress(self, number, total, name):
        self.statusBar().showMessage(
            f"Importando grabación {number} de {total}: {name}…"
        )

    def _on_recording_imported(self, recording):
        self.recordings.insert(0, recording)
        self.refresh_recordings()

    def _on_import_done(self, imported, errors):
        self.statusBar().clearMessage()
        worker = self.import_worker
        self.import_worker = None
        if worker is not None:
            worker.wait()
            worker.deleteLater()

        if errors:
            QMessageBox.warning(
                self,
                "Importación finalizada",
                f"Se importaron {imported} grabaciones.\n\n"
                + "\n".join(errors)
            )

        elif imported:
            QMessageBox.information(
                self,
                "Importación completada",
                f"Se importaron {imported} grabaciones correctamente."
            )

    def refresh_recordings(self):

        self.library_list.clear()

        for recording in self.recordings:

            library_item = QListWidgetItem(
                f"▶  {recording.name}\n"
                f"{recording.resolution} · "
                f"{recording.fps:.2f} FPS · "
                f"{recording.duration_formatted}\n"
                f"{recording.path}"
            )

            library_item.setData(
                Qt.ItemDataRole.UserRole,
                recording.path
            )

            library_item.setSizeHint(QSize(0, 100))

            if (
                recording.thumbnail_path
                and Path(recording.thumbnail_path).is_file()
            ):
                library_item.setIcon(
                    QIcon(recording.thumbnail_path)
                )

            self.library_list.addItem(library_item)

        self.update_statistics()

    def refresh_clips(self):

        self.clips = self.clip_library_service.get_all_clips()
        self.clips_list.clear()

        for clip in self.clips:

            item = QListWidgetItem(
                f"▶  {clip.name}\n"
                f"{clip.resolution} · "
                f"{clip.duration_formatted} · "
                f"{clip.file_size / (1024 * 1024):.1f} MB"
            )

            item.setData(
                Qt.ItemDataRole.UserRole,
                clip.id
            )

            item.setSizeHint(QSize(0, 100))

            if (
                clip.thumbnail_path
                and Path(clip.thumbnail_path).is_file()
            ):
                item.setIcon(QIcon(clip.thumbnail_path))

            self.clips_list.addItem(item)

    def play_selected_clip(self, item=None):

        if item is None:
            selected = self.clips_list.selectedItems()

            if not selected:
                QMessageBox.information(
                    self,
                    "Biblioteca de clips",
                    "Selecciona un clip primero."
                )
                return

            item = selected[0]

        clip_id = item.data(Qt.ItemDataRole.UserRole)

        clip = next(
            (clip for clip in self.clips if clip.id == clip_id),
            None
        )

        if clip is None or not clip.file_exists:
            QMessageBox.warning(
                self,
                "Clip no disponible",
                "No se encontró el archivo del clip."
            )
            return

        self.active_video_fps = (
            float(clip.fps)
            if clip.fps and clip.fps > 0
            else 30.0
        )

        self.media_player.stop()
        self.current_recording = None
        self.load_markers(None)

        self.media_player.setSource(
            QUrl.fromLocalFile(clip.path)
        )

        self.player_recording_label.setText(
            f"Reproduciendo clip: {clip.name}"
        )

        self.pages.setCurrentIndex(3)
        self.media_player.play()

        self.invalidate_timeline_thumbnails()

    def delete_selected_clip(self):

        selected = self.clips_list.selectedItems()

        if not selected:
            QMessageBox.information(
                self,
                "Biblioteca de clips",
                "Selecciona el clip que deseas eliminar."
            )
            return

        clip_id = selected[0].data(Qt.ItemDataRole.UserRole)

        clip = next(
            (clip for clip in self.clips if clip.id == clip_id),
            None
        )

        if clip is None:
            return

        answer = QMessageBox.question(
            self,
            "Eliminar clip",
            f"¿Deseas eliminar '{clip.name}'?\n\n"
            "Se eliminará el archivo de vídeo y su miniatura. "
            "La grabación original permanecerá intacta.",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        try:
            # stop() no siempre suelta el archivo en Windows;
            # vaciar la fuente lo libera antes de borrarlo.
            self.media_player.stop()
            self.media_player.setSource(QUrl())
            self.invalidate_timeline_thumbnails()

            self.clip_library_service.delete_clip(clip)
            self.refresh_clips()

            QMessageBox.information(
                self,
                "Clip eliminado",
                "El clip se eliminó correctamente."
            )

        except Exception as error:
            QMessageBox.critical(
                self,
                "Error",
                str(error)
            )

    @staticmethod
    def _normalize_path(path):
        return str(Path(path).resolve())

    def import_obs_file(self, path):
        """Importar un archivo que acaba de guardar OBS."""
        normalized = self._normalize_path(path)

        existing = next(
            (rec for rec in self.recordings if rec.path == normalized),
            None
        )

        if existing:
            return existing

        try:
            recording = self.recording_service.import_recording(path)
        except Exception as error:
            self.on_obs_error(
                f"No se pudo importar {Path(path).name}: {error}"
            )
            return None

        self.recordings.insert(0, recording)
        self.refresh_recordings()

        return recording
