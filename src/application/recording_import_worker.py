"""Importar grabaciones en segundo plano.

Leer la información de un vídeo largo y sacar su miniatura con FFmpeg
tarda unos segundos por archivo; en el hilo de la interfaz la ventana
se congelaba al importar varios a la vez.
"""

from pathlib import Path

from PySide6.QtCore import QThread, Signal


class RecordingImportWorker(QThread):

    # (número del archivo empezando en 1, total, nombre)
    progress = Signal(int, int, str)
    imported = Signal(object)
    # (importadas, ["nombre: error", ...])
    done = Signal(int, list)

    def __init__(self, recording_service, paths, parent=None):
        super().__init__(parent)
        self.recording_service = recording_service
        self.paths = list(paths)

    def run(self):
        imported = 0
        errors = []
        total = len(self.paths)
        for number, path in enumerate(self.paths, start=1):
            if self.isInterruptionRequested():
                break
            name = Path(path).name
            self.progress.emit(number, total, name)
            try:
                recording = self.recording_service.import_recording(path)
            except Exception as error:
                errors.append(f"{name}: {error}")
                continue
            imported += 1
            self.imported.emit(recording)
        self.done.emit(imported, errors)
