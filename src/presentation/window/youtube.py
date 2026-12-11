"""Vídeo largo para YouTube: encolar, seguir el progreso y ver el resultado.

Métodos de JorzonClips (ver src/main.py). Usan los atributos
que crea JorzonClips.__init__.
"""

import json
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QMessageBox

from src.infrastructure.ai.image_generator import build_image_generator
from src.infrastructure.app_logging import get_logger
from src.infrastructure.media.thumbnail_maker import reference_image
from src.infrastructure.database.youtube_repository import (
    YT_DONE,
    YT_ERROR,
    YT_PAUSED,
    YT_PENDING,
    YT_RUNNING,
)
from src.presentation.dialogs.youtube_result import YoutubeResultDialog
from src.presentation.window.constants import YOUTUBE_DIR


log = get_logger("app")

# Respuestas a «¿crear el vídeo de YouTube?» al terminar un directo.
YT_ANSWER_YES = "youtube"     # crear el vídeo (como antes)
YT_ANSWER_DELETE = "delete"   # no crearlo y borrar la grabación
YT_ANSWER_KEEP = "keep"       # no crearlo, pero guardar la grabación


def _size_text(path):
    try:
        size = Path(path).stat().st_size
    except OSError:
        return ""
    return f" ({size / 1e9:.1f} GB)" if size >= 1e8 else f" ({size / 1e6:.0f} MB)"


class YoutubeMixin:

    def setup_youtube(self):
        worker = self.youtube_worker
        worker.progress.connect(self.on_youtube_progress)
        worker.finished.connect(self.on_youtube_finished)
        worker.failed.connect(self.on_youtube_failed)
        worker.start()
        # Retomar los vídeos que quedaron a medias al cerrar la app.
        for path, delete_after in self.youtube_repository.get_unfinished():
            self.start_long_video(path, quiet=True, delete_after=delete_after)
        self._update_youtube_result_button()

    def youtube_in_progress(self, path):
        row = self.youtube_repository.get(path)
        return bool(row) and row["status"] in (YT_PENDING, YT_RUNNING, YT_PAUSED)

    def youtube_done(self, path):
        row = self.youtube_repository.get(path)
        return bool(row) and row["status"] == YT_DONE

    def start_long_video(self, path, quiet=False, delete_after=False):
        """Encolar el vídeo de YouTube de una grabación completa."""
        settings = self.settings
        recording = self.import_obs_file(path)

        if recording is None or not Path(recording.path).is_file():
            key = self._normalize_path(path)
            if self.youtube_repository.get(key):
                self.youtube_repository.set_status(
                    key, YT_ERROR, error="No se encontró la grabación."
                )
            return False

        if not settings.gemini_api_key.strip():
            self.youtube_repository.add(recording.path)
            self.youtube_repository.set_status(
                recording.path, YT_ERROR, error="Falta la clave de Gemini."
            )
            self.show_obs_message(
                "Para crear el vídeo de YouTube hace falta la clave de "
                "Gemini (Configuración).", 10000
            )
            return False

        self.youtube_repository.add(recording.path, delete_after)
        self.youtube_repository.set_status(recording.path, YT_RUNNING)

        music_path = settings.short_music_path if settings.youtube_music else ""
        self.youtube_worker.enqueue({
            "path": recording.path,
            "duration": recording.duration,
            "model": settings.whisper_model,
            "language": settings.whisper_language,
            "api_key": settings.gemini_api_key.strip(),
            "gemini_model": settings.gemini_model.strip(),
            "context": self.ai_context(),
            "target_minutes": settings.youtube_target_minutes,
            "output_dir": str(YOUTUBE_DIR),
            "subtitles": settings.youtube_subtitles,
            "music_path": music_path,
            "music_volume": settings.music_volume,
            "music_duck": settings.music_duck,
            "intro": settings.youtube_intro_path,
            "outro": settings.youtube_outro_path,
            "use_gpu": True,
            "camera_rect": settings.camera_rect,
            "openai_api_key": settings.openai_api_key.strip(),
            "openai_model": settings.openai_image_model,
            "openai_quality": settings.openai_image_quality,
            "ai_thumbnail": settings.youtube_ai_thumbnail,
            "make_thumbnails": settings.youtube_make_thumbnails,
            "image_provider": settings.thumbnail_provider,
            "gemini_image_model": settings.gemini_image_model,
            "thumbnail_reference": settings.youtube_thumbnail_reference,
            "mascot": settings.youtube_mascot,
        })

        text = f"Vídeo para YouTube en cola: {recording.name}"
        if self.youtube_worker.is_paused():
            text += " (en pausa: pulsa «Continuar»)"
        elif self.youtube_progress.state() != "running":
            self.youtube_progress.start(f"{recording.name}: en cola")
        self.set_youtube_status(text)
        if not quiet:
            self.show_obs_message(text, 8000)
        return True

    def ask_youtube_for_stream(self, path, shorts_pending=False):
        """Al terminar el directo, preguntar si se convierte en vídeo
        para YouTube. Si no, confirmar (por segunda vez) que se borra la
        grabación. Devuelve YT_ANSWER_YES, YT_ANSWER_DELETE o
        YT_ANSWER_KEEP."""
        name = Path(path).name
        size = _size_text(path)
        # Traer la ventana delante: la pregunta espera la respuesta.
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

        answer = QMessageBox.question(
            self, "Vídeo para YouTube",
            f"El directo ha terminado: {name}{size}.\n\n"
            "¿Quieres convertir la grabación en un vídeo para YouTube?\n\n"
            "• Sí: Gemini elige los mejores tramos y se monta un vídeo "
            f"de como máximo {self.settings.youtube_target_minutes} minutos "
            "con título y miniaturas.\n"
            "• No: la grabación se borrará.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer == QMessageBox.StandardButton.Yes:
            log.info("Directo %s: crear vídeo de YouTube", name)
            return YT_ANSWER_YES

        when = (
            "cuando terminen de sacarse los Shorts del directo"
            if shorts_pending else "ahora"
        )
        confirm = QMessageBox.warning(
            self, "Borrar la grabación",
            f"Se borrará «{name}»{size} del disco {when}. No se podrá "
            "recuperar.\n\n¿Borrar la grabación?\n\n"
            "Si pulsas «No», no se crea el vídeo pero la grabación se "
            "guarda en Grabaciones.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm == QMessageBox.StandardButton.Yes:
            log.info("Directo %s: sin vídeo de YouTube, borrar grabación", name)
            return YT_ANSWER_DELETE
        log.info("Directo %s: sin vídeo de YouTube, guardar grabación", name)
        return YT_ANSWER_KEEP

    def ask_youtube_after_stream(self, path):
        """Preguntar por el vídeo de YouTube mientras ya se analizan los
        Shorts. Si el análisis terminó antes de la respuesta, se aplica
        ahora lo que se haya elegido."""
        key = self._normalize_path(path)
        try:
            decision = self.ask_youtube_for_stream(path, shorts_pending=True)
        finally:
            self.youtube_asking.discard(key)
        self.youtube_decisions[key] = decision
        result = self.youtube_vod_results.pop(key, None)
        if result is None:
            return
        kind, created, complete = result
        if kind == "finished":
            self.finish_vod_with_decision(key, created, complete)
        else:
            self.finish_failed_vod_with_decision(key)

    def delete_stream_recording(self, path):
        """Borrar la grabación de un directo que no se quiere convertir."""
        key = self._normalize_path(path)
        self._release_player_if_using([key])
        freed = self.cleanup_service.delete_recording(key)
        self.recordings = self.recording_service.get_all_recordings()
        self.refresh_recordings()
        text = f"Grabación borrada ({freed / 1e9:.1f} GB): {Path(path).name}"
        self.show_obs_message(text, 10000)
        return freed

    def create_youtube_for_selected_recording(self):
        item = self.library_list.currentItem()
        if item is None:
            QMessageBox.information(
                self, "Vídeo para YouTube",
                "Selecciona la grabación del directo completo."
            )
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        if self.youtube_in_progress(path):
            paused = self.youtube_repository.get_status(path) == YT_PAUSED
            QMessageBox.information(
                self, "Vídeo para YouTube",
                "El vídeo de esta grabación está en pausa: pulsa "
                "«Continuar» en la barra de progreso." if paused else
                "Ya se está creando el vídeo de esta grabación."
            )
            return
        answer = QMessageBox.question(
            self, "Vídeo para YouTube",
            "Gemini elegirá los mejores tramos del directo y se montará un "
            "vídeo horizontal de como máximo "
            f"{self.settings.youtube_target_minutes} minutos sin tiempos "
            "muertos, con título y miniaturas. Con un directo largo tarda un "
            "rato; puedes seguir usando el PC.\n\n¿Continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.start_long_video(path)

    # ------------------------------------------------------------------

    def set_youtube_status(self, text):
        self.youtube_status_label.setText(f"▶ {text}" if text else "")
        self.youtube_status_label.setVisible(bool(text))

    def on_youtube_progress(self, path, text, fraction=0.0):
        # El detalle va en la barra de progreso.
        self.set_youtube_status("")
        if self.youtube_progress.state() == "pausing":
            return
        self.youtube_progress.set_progress(fraction, f"{Path(path).name}: {text}")

    def _youtube_job_ended(self):
        """Tras terminar (o fallar) un vídeo: ocultar la barra o mostrar
        los que quedan en pausa."""
        if self.youtube_repository.get_paused():
            self._show_youtube_paused()
        else:
            if self.youtube_worker.is_paused() and not self.youtube_worker.current():
                self.youtube_worker.resume()
            self.youtube_progress.finish()
        self.update_work_eta()

    def on_youtube_finished(self, path, result):
        row = self.youtube_repository.get(path) or {}
        self.youtube_repository.set_status(
            path, YT_DONE, file=result["file"], title=result["title"]
        )
        log.info("Vídeo de YouTube listo: %s", result["file"])

        deleted = ""
        if row.get("delete_after"):
            self._release_player_if_using([path])
            freed = self.cleanup_service.delete_recording(path)
            self.recordings = self.recording_service.get_all_recordings()
            self.refresh_recordings()
            deleted = f" Grabación completa borrada ({freed / 1e9:.1f} GB)."

        extra = ""
        if result.get("ai_thumbnail"):
            service = f" ({result['ai_service']})" if result.get("ai_service") else ""
            extra = f" Portada con IA incluida{service}."
        elif result.get("ai_thumbnail_error"):
            extra = f" (La portada con IA falló: {result['ai_thumbnail_error'][:120]})"
        text = f"Vídeo para YouTube listo: «{result['title']}».{extra}{deleted}"
        self._youtube_job_ended()
        self.set_youtube_status(text)
        self.show_obs_message(text, 12000)
        self._update_youtube_result_button()

    def on_youtube_failed(self, path, error):
        self.youtube_repository.set_status(path, YT_ERROR, error=error[:500])
        text = (
            f"No se pudo crear el vídeo de YouTube de {Path(path).name}: "
            f"{error[:200]}. La grabación no se ha borrado; puedes "
            "reintentarlo desde Grabaciones."
        )
        self._youtube_job_ended()
        self.set_youtube_status(text)
        self.show_obs_message(text, 15000)

    # ------------------------------------------------------------------

    def _latest_youtube_result(self):
        row = self.youtube_repository.latest_done()
        if not row or not Path(row["file"]).is_file():
            return None
        try:
            return json.loads(
                Path(row["file"]).with_suffix(".json").read_text(encoding="utf-8")
            )
        except (OSError, ValueError):
            return {"file": row["file"], "title": row["title"]}

    def _update_youtube_result_button(self):
        self.youtube_result_button.setVisible(
            self._latest_youtube_result() is not None
        )

    def show_latest_youtube_result(self):
        result = self._latest_youtube_result()
        if result is None:
            QMessageBox.information(
                self, "Vídeo para YouTube", "Todavía no hay ningún vídeo."
            )
            return
        YoutubeResultDialog(
            result, self, ai_factory=self.make_image_generator,
            context=self.ai_context(),
            reference=reference_image(self.settings.youtube_thumbnail_reference),
            mascot=self.settings.youtube_mascot,
        ).exec()

    def make_image_generator(self):
        settings = self.settings
        return build_image_generator(
            settings.thumbnail_provider,
            settings.openai_api_key, settings.openai_image_model,
            settings.openai_image_quality,
            settings.gemini_api_key, settings.gemini_image_model,
        )

    def open_youtube_folder(self):
        YOUTUBE_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(YOUTUBE_DIR)))
