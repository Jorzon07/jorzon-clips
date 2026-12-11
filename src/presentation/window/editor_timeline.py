"""Editor: línea de tiempo (miniaturas, zoom, recorte y desplazamiento).

Métodos de JorzonClips (ver src/main.py); los reúne EditorMixin.
"""

from src.application.timeline_thumbnail_worker import (
    TimelineThumbnailWorker
)
from src.infrastructure.app_logging import get_logger

log = get_logger("app")



class EditorTimelineMixin:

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
