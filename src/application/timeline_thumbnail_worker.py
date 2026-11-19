
from PySide6.QtCore import QThread, Signal

from src.infrastructure.media.timeline_thumbnail_service import (
    TimelineThumbnailService
)


class TimelineThumbnailWorker(QThread):
    completed = Signal(object, list)
    failed = Signal(object, str)

    def __init__(
        self,
        video_path,
        duration_ms,
        count=12,
        start_ms=0,
        end_ms=None,
        request_key=None
    ):
        super().__init__()

        self.video_path = str(video_path)
        self.duration_ms = int(duration_ms)
        self.count = int(count)

        self.start_ms = int(start_ms)
        self.end_ms = (
            int(end_ms)
            if end_ms is not None
            else self.duration_ms
        )

        self.request_key = request_key

    def run(self):
        try:
            service = TimelineThumbnailService()

            paths = service.generate_range(
                video_path=self.video_path,
                duration_ms=self.duration_ms,
                start_ms=self.start_ms,
                end_ms=self.end_ms,
                count=self.count,
                is_cancelled=self.isInterruptionRequested
            )

            if not self.isInterruptionRequested():
                self.completed.emit(
                    self.request_key, paths
                )

        except Exception as error:
            if not self.isInterruptionRequested():
                self.failed.emit(
                    self.request_key, str(error)
                )
