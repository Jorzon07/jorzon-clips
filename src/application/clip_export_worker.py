
import threading

from PySide6.QtCore import QThread, Signal


class ClipExportWorker(QThread):

    progress = Signal(int)
    completed = Signal(str)
    failed = Signal(str)
    canceled = Signal()

    def __init__(
        self,
        clip_service,
        input_path,
        output_path,
        start_time,
        end_time,
        profile_key="horizontal",
        use_gpu=True,
        camera_rect=None,
        input_size=None,
        subtitle_chunks=None,
        karaoke=True,
        music=None,
    ):
        super().__init__()

        self.clip_service = clip_service
        self.input_path = input_path
        self.output_path = output_path
        self.start_time = start_time
        self.end_time = end_time
        self.profile_key = profile_key
        self.use_gpu = use_gpu
        self.camera_rect = camera_rect
        self.input_size = input_size
        self.subtitle_chunks = subtitle_chunks
        self.karaoke = karaoke
        self.music = music

        self.cancel_event = threading.Event()

    def run(self):
        try:
            result = self.clip_service.export_clip(
                input_path=self.input_path,
                output_path=self.output_path,
                start_time=self.start_time,
                end_time=self.end_time,
                progress_callback=self.progress.emit,
                cancel_event=self.cancel_event,
                profile_key=self.profile_key,
                use_gpu=self.use_gpu,
                camera_rect=self.camera_rect,
                input_size=self.input_size,
                subtitle_chunks=self.subtitle_chunks,
                karaoke=self.karaoke,
                music=self.music,
            )

            if self.cancel_event.is_set():
                self.canceled.emit()
            else:
                self.completed.emit(str(result))

        except InterruptedError:
            self.canceled.emit()

        except Exception as error:
            if self.cancel_event.is_set():
                self.canceled.emit()
            else:
                self.failed.emit(str(error))

    def cancel(self):
        self.cancel_event.set()
        self.clip_service.cancel_export()
