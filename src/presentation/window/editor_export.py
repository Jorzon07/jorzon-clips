"""Editor: exportar el recorte (horizontal, vertical, subtítulos y música).

Métodos de JorzonClips (ver src/main.py); los reúne EditorMixin.
"""

import json
from pathlib import Path
from PySide6.QtWidgets import (
    QFileDialog,
    QMessageBox,
)
from src.domain.services.eta import EtaEstimator, format_eta
from src.application.clip_export_worker import ClipExportWorker
from src.domain.services.subtitles import phrase_chunks
from src.domain.services.vertical_layout import parse_rect
from src.infrastructure.app_logging import get_logger
from src.infrastructure.media.background_music import (
    is_audio_file,
)

log = get_logger("app")



class EditorExportMixin:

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
