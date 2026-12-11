"""Conexión con OBS en vivo: estado, atajos, repeticiones, grabaciones y marcadores.

Métodos de JorzonClips (ver src/main.py). Usan los atributos
que crea JorzonClips.__init__.
"""

from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QMessageBox,
)
from src.domain.models.auto_clip import (
    STATUS_ERROR,
    STATUS_PENDING,
)
from src.infrastructure.app_logging import get_logger
from src.domain.models.marker import Marker
from src.presentation.window.constants import (
    PAGE_EDITOR,
)
from src.presentation.window.youtube import (
    YT_ANSWER_DELETE,
    YT_ANSWER_YES,
)

log = get_logger("app")


class LiveObsMixin:

    def setup_obs(self):
        controller = self.obs_controller

        controller.connection_changed.connect(
            self.on_obs_connection_changed
        )
        controller.status_changed.connect(self.on_obs_status_changed)
        controller.replay_saved.connect(self.on_obs_replay_saved)
        controller.recording_finished.connect(
            self.on_obs_recording_finished
        )
        controller.marker_captured.connect(self.on_obs_marker_captured)
        controller.error.connect(self.on_obs_error)
        controller.highlight_detected.connect(self.on_highlight_detected)
        controller.auto_replay_saved.connect(self.on_auto_replay_saved)
        controller.camera_detected.connect(self.on_camera_detected)
        controller.audio_setup.connect(self.on_obs_audio_setup)
        self.settings_page.detect_camera_requested.connect(
            controller.detect_camera
        )
        self.update_camera_preview_image()

        worker = self.analysis_worker
        worker.started_clip.connect(self.on_analysis_started)
        worker.finished_clip.connect(self.on_analysis_finished)
        worker.failed_clip.connect(self.on_analysis_failed)
        worker.start()

        self.vod_worker.progress.connect(self.on_vod_progress)
        self.vod_worker.finished.connect(self.on_vod_finished)
        self.vod_worker.failed.connect(self.on_vod_failed)
        self.vod_worker.start()
        # Retomar los directos que quedaron sin analizar.
        for path, started_at in self.vod_repository.get_unfinished():
            self.start_vod_analysis(path, started_at, quiet=True)

        self.auto_clips_page.open_requested.connect(self.open_auto_clip)
        self.auto_clips_page.discard_requested.connect(
            self.set_auto_clip_discarded
        )
        self.auto_clips_page.short_requested.connect(self.create_short)
        self.auto_clips_page.like_requested.connect(self.like_auto_clip)

        controller.configure_auto(self.settings)
        self.refresh_auto_clips()

        # Retomar los análisis que quedaron a medias y reintentar
        # una vez los que fallaron (por ejemplo, por un error ya corregido).
        # Si pausaste la cola, esperan a que pulses «Continuar».
        clips_paused = self.clips_paused()
        if not clips_paused:
            for clip in self.auto_clip_repository.get_unfinished():
                self.enqueue_analysis(clip, reuse_transcript=True)

        for clip in self.auto_clips:
            if clip.status == STATUS_ERROR and Path(clip.recording_path).is_file():
                clip.status = STATUS_PENDING
                clip.error = ""
                self.auto_clip_repository.update(clip)
                if not clips_paused:
                    self.enqueue_analysis(clip)

        self.refresh_auto_clips()

        self.auto_clips_page.set_delete_mode(self.settings.delete_discarded)
        self.home_page.set_delete_mode(self.settings.delete_discarded)
        self.purge_discarded_clips()

        self.settings_page.saved.connect(self.on_settings_saved)
        self.settings_page.clear_cache_requested.connect(self.clear_cache)
        self.settings_page.forget_taste_requested.connect(self.forget_taste)
        self.settings_page.set_taste_counts(*self.taste_repository.counts())
        self.settings_page.set_cache_size(self.cleanup_service.cache_size())
        self.settings_page.reevaluate_requested.connect(self.reevaluate_auto_clips)
        self.settings_page.connect_requested.connect(
            lambda settings: controller.connect_to_obs(settings)
        )
        self.settings_page.disconnect_requested.connect(
            controller.disconnect_from_obs
        )

        self.hotkeys.activated.connect(self.on_global_hotkey)

        # Rutas ya gestionadas, para no importar dos veces
        # el mismo archivo si OBS avisa por dos vías.
        self.handled_obs_paths = set()

        self.update_obs_controls(False)
        self.apply_hotkeys()

        self.update_setup_status()

        if self.settings.obs_auto_connect:
            controller.connect_to_obs(self.settings, silent=True)

    def on_settings_saved(self, settings):
        reconnect_needed = (
            settings.obs_host != self.settings.obs_host
            or settings.obs_port != self.settings.obs_port
            or settings.obs_password != self.settings.obs_password
        )

        try:
            self.settings_store.save(settings)
        except OSError as error:
            self.settings_page.show_feedback(
                f"No se pudieron guardar los ajustes: {error}",
                error=True
            )
            return

        self.settings = settings
        self.apply_music_settings_to_editor(settings)
        self.obs_controller.configure_auto(settings)
        self.auto_clips_page.set_delete_mode(settings.delete_discarded)
        self.home_page.set_delete_mode(settings.delete_discarded)
        self.purge_discarded_clips()
        self.update_setup_status()
        hotkey_problem = self.apply_hotkeys()

        if hotkey_problem:
            self.settings_page.show_feedback(hotkey_problem, error=True)
        else:
            self.settings_page.show_feedback("Cambios guardados.")

        if reconnect_needed and self.obs_controller.connected:
            self.obs_controller.connect_to_obs(settings)

    def apply_hotkeys(self):
        """Registrar los atajos globales. Devuelve un error o None."""
        self.hotkeys.unregister_all()

        if not self.settings.hotkeys_enabled or not self.hotkeys.available:
            return None

        problems = []

        for name, text in (
            ("clip", self.settings.hotkey_clip),
            ("marker", self.settings.hotkey_marker),
        ):
            problem = self.hotkeys.register(name, text)

            if problem:
                problems.append(problem)

        return " ".join(problems) or None

    def on_global_hotkey(self, name):
        if name == "clip":
            self.obs_save_clip_now()
        elif name == "marker":
            self.obs_add_marker()

    def obs_save_clip_now(self):
        self.show_obs_message("Guardando clip en OBS…")
        self.obs_controller.save_clip_now()

    def obs_add_marker(self):
        self.obs_controller.add_marker()

    def update_obs_controls(self, connected):
        self.clip_now_button.setEnabled(connected)
        self.marker_button.setEnabled(connected)

        if not connected:
            self.replay_button.hide()
            self.obs_detail_label.setText("")
            self.obs_status_label.setToolTip("OBS no conectado")

    def on_obs_connection_changed(self, connected, message):
        self.update_obs_controls(connected)
        if not connected:
            self.last_obs_status = {}
        self.update_setup_status()
        self.settings_page.set_connection_state(connected, message)

        if connected:
            self.obs_status_label.setText("● OBS")
            self.obs_status_label.setStyleSheet(
                "color: #4BF2A6; font-size: 11px; font-weight: bold;"
            )
            self.home_page.set_obs_status("● OBS conectado", True)
            self.show_obs_message(message)
        else:
            self.auto_clips_page.set_live_status(
                "● Sin conexión con OBS", False
            )
            self.auto_clips_page.set_audio_levels({})
            self.obs_status_label.setText("● OBS")
            self.obs_status_label.setStyleSheet(
                "color: #FFB347; font-size: 11px; font-weight: bold;"
            )
            self.home_page.set_obs_status("● OBS no conectado", False)

    def on_obs_status_changed(self, status):
        details = []

        if status.get("recording"):
            seconds = status.get("record_ms", 0) // 1000
            hours, remainder = divmod(seconds, 3600)
            minutes, secs = divmod(remainder, 60)
            state = "en pausa" if status.get("record_paused") else "grabando"
            details.append(
                f"● {state} {hours:02}:{minutes:02}:{secs:02}"
            )
        else:
            details.append("Sin grabar")

        if not status.get("replay_available"):
            details.append("Replay Buffer desactivado en OBS")
        elif status.get("replay_active"):
            details.append("Replay Buffer activo")
        else:
            details.append("Replay Buffer detenido")

        if status.get("auto_enabled"):
            details.append("Clips automáticos activos")

        self.obs_detail_label.setText("\n".join(details))
        self.obs_status_label.setToolTip(
            "OBS conectado\n" + "\n".join(details)
        )
        pill = "● OBS en vivo"
        seconds = (getattr(self, "obs_audio_setup", None) or {}).get(
            "replay_seconds"
        )
        if status.get("replay_active"):
            pill += f" · Replay {seconds} s" if seconds else " · Replay activo"
        elif status.get("replay_available"):
            pill += " · Replay detenido"
        if status.get("recording"):
            pill += " · Grabando"
        self.home_page.set_obs_status(pill, bool(status.get("replay_active")))
        self.update_setup_status(status)
        self.update_live_detection(status)

        self.replay_button.setVisible(
            bool(status.get("replay_available"))
            and not status.get("replay_active")
        )
        self.marker_button.setEnabled(bool(status.get("recording")))

    def on_obs_replay_saved(self, path):
        key = self._normalize_path(path)

        if key in self.handled_obs_paths:
            return

        self.handled_obs_paths.add(key)

        if not self.settings.auto_import_replays:
            self.show_obs_message(f"Clip guardado por OBS: {path}")
            return

        recording = self.import_obs_file(path)

        if recording is None:
            return

        self.show_obs_message(f"Clip importado: {recording.name}")

        exporting = bool(
            self.export_worker and self.export_worker.isRunning()
        )

        # No interrumpir una exportación en curso.
        if self.settings.auto_open_replays and not exporting:
            self.navigate(PAGE_EDITOR)
            self.load_recording(recording)

    def on_obs_recording_finished(self, path, started_at):
        key = self._normalize_path(path)

        assigned = 0

        if started_at:
            assigned = self.marker_repository.assign_pending(
                key, started_at
            )

        if key in self.handled_obs_paths:
            return

        self.handled_obs_paths.add(key)

        if self.settings.vod_analysis_enabled:
            # El análisis de Shorts empieza ya, sin esperar la respuesta.
            # El análisis del directo completo importa la grabación solo;
            # el vídeo de YouTube (o el borrado) se hace al terminar, para
            # reutilizar la transcripción y no perder los Shorts.
            self.start_vod_analysis(path, started_at)
            if self.settings.youtube_auto:
                self.youtube_asking.add(key)
                QTimer.singleShot(
                    0, lambda: self.ask_youtube_after_stream(path)
                )
            return

        if self.settings.youtube_auto:
            decision = self.ask_youtube_for_stream(path)
            if decision == YT_ANSWER_YES:
                self.start_long_video(path)
            elif decision == YT_ANSWER_DELETE:
                self.delete_stream_recording(path)
            else:
                recording = self.import_obs_file(path)
                if recording is not None:
                    self.show_obs_message(
                        f"Grabación guardada: {recording.name}. Puedes crear "
                        "el vídeo para YouTube luego desde Grabaciones.",
                        10000,
                    )
            return

        if not self.settings.auto_import_recordings:
            if assigned:
                self.show_obs_message(
                    f"Grabación terminada con {assigned} marcador(es)."
                )
            return

        recording = self.import_obs_file(path)

        if recording is not None:
            extra = f" con {assigned} marcador(es)" if assigned else ""
            self.show_obs_message(
                f"Grabación importada{extra}: {recording.name}"
            )

    def on_obs_marker_captured(self, offset_seconds, started_at):
        self.marker_repository.create(
            Marker(
                id=None,
                offset_seconds=offset_seconds,
                recording_started_at=started_at,
            )
        )

        total = int(offset_seconds)
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)

        self.show_obs_message(
            f"Marcador añadido en {hours:02}:{minutes:02}:{seconds:02}"
        )

    def on_obs_error(self, message):
        self.show_obs_message(message, timeout=10000)

        # Solo mostrar una ventana si la app está delante; durante
        # el juego no conviene robar el foco.
        if self.isActiveWindow():
            QMessageBox.warning(self, "OBS", message)

    def show_obs_message(self, message, timeout=6000):
        self.statusBar().showMessage(message, timeout)
