"""Progreso, tiempo estimado y pausa de los trabajos largos.

Tres colas trabajan en segundo plano: el análisis del directo completo,
el análisis de los clips (y sus Shorts) y el vídeo de YouTube. Cada una
tiene su barra (JobProgress) con el tiempo que falta y un botón para
pausarla. La barra de estado de abajo resume cuánto falta en total.

Pausar guarda lo hecho (transcripción por trozos, respuesta de Gemini,
partes del vídeo) y deja el trabajo «pausado»: no se retoma solo al
abrir la app, sino al pulsar «Continuar».

Métodos de JorzonClips (ver src/main.py).
"""

from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel

from src.domain.models.auto_clip import STATUS_ANALYZING, STATUS_PENDING
from src.domain.services.eta import QueueEta, format_eta
from src.infrastructure.config import app_state
from src.infrastructure.database.vod_repository import VOD_PAUSED, VOD_RUNNING
from src.infrastructure.database.youtube_repository import YT_PAUSED, YT_RUNNING
from src.presentation.widgets.job_progress import PAUSED, PAUSING, RUNNING


CLIPS_PAUSED_KEY = "clips_paused"


class JobsMixin:

    def setup_jobs(self):
        """Conectar las barras de progreso y el resumen de abajo."""
        self.clip_queue_eta = QueueEta()
        # Opciones con las que se encoló cada clip (para continuar igual).
        self._analysis_args = {}

        page = self.auto_clips_page
        page.vod_progress.pause_requested.connect(self.pause_vod_analysis)
        page.vod_progress.resume_requested.connect(self.resume_vod_analysis)
        page.clips_progress.pause_requested.connect(self.pause_clip_analysis)
        page.clips_progress.resume_requested.connect(self.resume_clip_analysis)
        self.youtube_progress.pause_requested.connect(self.pause_youtube_video)
        self.youtube_progress.resume_requested.connect(self.resume_youtube_video)

        self.vod_worker.paused.connect(self.on_vod_paused)
        self.youtube_worker.paused.connect(self.on_youtube_paused)
        self.analysis_worker.paused_clip.connect(self.on_analysis_paused)

        self.work_eta_label = QLabel("")
        self.work_eta_label.setObjectName("muted")
        self.statusBar().addPermanentWidget(self.work_eta_label)

        # El tiempo que falta se recalcula aunque no llegue avance nuevo
        # (Whisper avisa cada trozo de 10 minutos).
        self.work_eta_timer = QTimer(self)
        self.work_eta_timer.setInterval(5000)
        self.work_eta_timer.timeout.connect(self.update_work_eta)
        self.work_eta_timer.start()

    def clips_paused(self):
        return bool(app_state.get_value(CLIPS_PAUSED_KEY, False))

    def restore_paused_jobs(self):
        """Al abrir la app: lo que pausaste sigue en pausa."""
        if self.vod_repository.get_paused():
            self.vod_worker.pause()
            self._show_vod_paused()
        if self.youtube_repository.get_paused():
            self.youtube_worker.pause()
            self._show_youtube_paused()
        if self.clips_paused():
            self.analysis_worker.pause()

    # --- Resumen -----------------------------------------------------------

    def _job_widgets(self):
        page = self.auto_clips_page
        return [
            ("directo", page.vod_progress),
            ("clips", page.clips_progress),
            ("YouTube", self.youtube_progress),
        ]

    def update_work_eta(self):
        """Texto de la barra de estado: cuánto falta para terminar todo."""
        self.update_clip_queue_progress()
        running, paused, remaining, unknown = [], [], [], False
        for name, widget in self._job_widgets():
            widget.tick()
            if widget.state() in (RUNNING, PAUSING):
                running.append(name)
                seconds = widget.remaining()
                if seconds is None:
                    unknown = True
                else:
                    remaining.append(seconds)
            elif widget.state() == PAUSED:
                paused.append(name)

        if running:
            # Las colas avanzan a la vez: manda la que más tarda.
            eta = format_eta(None if unknown and not remaining else max(remaining))
            text = f"⏳ Trabajando ({', '.join(running)}): {eta}"
        elif paused:
            text = f"⏸ En pausa: {', '.join(paused)}"
        else:
            text = ""
        self.work_eta_label.setText(text)
        self.work_eta_label.setVisible(bool(text))

    # --- Directo completo --------------------------------------------------

    def _show_vod_paused(self):
        paused = self.vod_repository.get_paused()
        names = ", ".join(Path(path).name for path, _ in paused)
        self.auto_clips_page.vod_progress.set_paused(names)
        self.update_work_eta()

    def pause_vod_analysis(self):
        self.vod_worker.pause()
        self.vod_repository.pause_unfinished()
        if self.vod_worker.current():
            self.auto_clips_page.vod_progress.set_pausing()
        else:
            self._show_vod_paused()
        self.update_work_eta()

    def resume_vod_analysis(self):
        self.vod_worker.resume()
        current = self.vod_worker.current()
        self.auto_clips_page.vod_progress.start("Continuando…")
        for path, started_at in self.vod_repository.get_paused():
            if path == current:
                # Aún no había llegado a pararse: sigue sin más.
                self.vod_repository.set_status(path, VOD_RUNNING)
            else:
                self.start_vod_analysis(path, started_at, quiet=True)
        self.update_work_eta()

    def on_vod_paused(self, path):
        if not self.vod_worker.is_paused():
            # Pulsaste «Continuar» mientras se paraba: seguir.
            self.start_vod_analysis(
                path, self.vod_repository.get_started_at(path), quiet=True
            )
            return
        self.vod_repository.set_status(path, VOD_PAUSED)
        self._show_vod_paused()
        self.show_obs_message(
            f"Análisis del directo en pausa: {Path(path).name}. "
            "Puedes cerrar la app y continuar después.", 8000
        )

    # --- Vídeo de YouTube --------------------------------------------------

    def _show_youtube_paused(self):
        paused = self.youtube_repository.get_paused()
        names = ", ".join(Path(path).name for path, _ in paused)
        self.youtube_progress.set_paused(names)
        self.update_work_eta()

    def pause_youtube_video(self):
        self.youtube_worker.pause()
        self.youtube_repository.pause_unfinished()
        if self.youtube_worker.current():
            self.youtube_progress.set_pausing()
        else:
            self._show_youtube_paused()
        self.update_work_eta()

    def resume_youtube_video(self):
        self.youtube_worker.resume()
        current = self.youtube_worker.current()
        self.youtube_progress.start("Continuando…")
        for path, delete_after in self.youtube_repository.get_paused():
            if path == current:
                self.youtube_repository.set_status(path, YT_RUNNING)
            else:
                self.start_long_video(path, quiet=True, delete_after=delete_after)
        self.update_work_eta()

    def on_youtube_paused(self, path):
        row = self.youtube_repository.get(path) or {}
        if not self.youtube_worker.is_paused():
            self.start_long_video(
                path, quiet=True, delete_after=bool(row.get("delete_after"))
            )
            return
        self.youtube_repository.set_status(path, YT_PAUSED)
        self._show_youtube_paused()
        self.set_youtube_status("")
        self.show_obs_message(
            f"Vídeo de YouTube en pausa: {Path(path).name}. "
            "Puedes cerrar la app y continuar después.", 8000
        )

    # --- Cola de clips -----------------------------------------------------

    def pause_clip_analysis(self):
        app_state.set_value(CLIPS_PAUSED_KEY, True)
        self.analysis_worker.pause()
        self.clip_queue_eta.cancel_item()
        if self.analysis_worker.current_clip() is not None:
            self.auto_clips_page.clips_progress.set_pausing()
        self.update_clip_queue_progress()
        self.update_work_eta()

    def resume_clip_analysis(self):
        app_state.set_value(CLIPS_PAUSED_KEY, False)
        self.analysis_worker.resume()
        current = self.analysis_worker.current_clip()
        for clip in self.auto_clip_repository.get_unfinished():
            if clip.id == current:
                continue
            self.enqueue_analysis(clip, **self._resume_args(clip.id))
        self.refresh_auto_clips()
        self.update_work_eta()

    def _resume_args(self, clip_id):
        # Sin las opciones originales (por ejemplo, tras reiniciar la
        # app): reutilizar la transcripción que ya tenga el clip.
        return dict(self._analysis_args.get(clip_id) or {"reuse_transcript": True})

    def on_analysis_paused(self, clip_id):
        self.clip_queue_eta.cancel_item()
        clip = self.auto_clip_repository.get(clip_id)
        if clip is None:
            return
        clip.status = STATUS_PENDING
        self.auto_clip_repository.update(clip)
        if not self.analysis_worker.is_paused():
            self.enqueue_analysis(clip, **self._resume_args(clip_id))
        self.refresh_auto_clips()

    def update_clip_queue_progress(self):
        widget = self.auto_clips_page.clips_progress
        pending = sum(
            1 for clip in self.auto_clips
            if clip.status in (STATUS_PENDING, STATUS_ANALYZING)
        )
        eta = self.clip_queue_eta

        worker = self.analysis_worker
        if not pending:
            eta.reset()
            widget.finish()
            if worker.is_paused() and worker.current_clip() is None:
                # Nada esperando: quitar la pausa para que los clips del
                # próximo directo se analicen solos.
                app_state.set_value(CLIPS_PAUSED_KEY, False)
                worker.resume()
            return

        if worker.is_paused():
            if widget.state() != PAUSING or worker.current_clip() is None:
                widget.set_paused(f"{pending} clip(s) esperando")
            return

        if widget.state() not in (RUNNING,):
            widget.start()
        total = eta.done + pending
        widget.set_progress(
            eta.done / total,
            f"{eta.done} de {total} clip(s) listos",
            remaining=eta.remaining(pending),
        )
