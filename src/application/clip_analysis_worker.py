
"""Analiza los clips automáticos uno a uno en segundo plano.

Transcribe cada clip con Whisper, lo puntúa y propone dónde cortarlo.
La base de datos se actualiza en el hilo principal con las señales.
"""

import queue
import threading
from dataclasses import asdict

from PySide6.QtCore import QObject, Signal

from src.domain.services.clip_scoring import analyze_clip


class ClipAnalysisWorker(QObject):

    started_clip = Signal(int)
    finished_clip = Signal(int, dict)
    failed_clip = Signal(int, str)

    def __init__(self, transcriber_factory, parent=None):
        super().__init__(parent)

        # Se crea el transcriptor dentro del hilo la primera vez,
        # así cargar el modelo no congela la interfaz.
        self._transcriber_factory = transcriber_factory
        self._transcriber = None
        self._transcriber_key = None

        self._jobs = queue.Queue()
        self._stopping = threading.Event()

        # Hilo de fondo (daemon): si cierras la app a mitad de una
        # transcripción no hay que esperar a que termine; el clip
        # se vuelve a analizar al abrirla.
        self._thread = threading.Thread(
            target=self.run, name="clip-analysis", daemon=True
        )

    def start(self):
        self._thread.start()

    def isInterruptionRequested(self):
        return self._stopping.is_set()

    def enqueue(self, job):
        """job: dict con clip_id, path, duration, trigger_start,
        trigger_end, audio_score, is_mic, seconds_before,
        seconds_after, keep_score, model, language."""
        self._jobs.put(job)

    def stop(self):
        self._stopping.set()
        self._jobs.put(None)

    def pending(self):
        return self._jobs.qsize()

    def run(self):
        while not self.isInterruptionRequested():
            job = self._jobs.get()

            if job is None:
                break

            clip_id = job["clip_id"]
            self.started_clip.emit(clip_id)

            try:
                transcriber = self._get_transcriber(
                    job["model"], job["language"]
                )
                transcript = transcriber.transcribe(job["path"])

                analysis = analyze_clip(
                    transcript,
                    duration=job["duration"],
                    trigger_start=job["trigger_start"],
                    trigger_end=job["trigger_end"],
                    audio_score=job["audio_score"],
                    is_mic=job["is_mic"],
                    seconds_before=job["seconds_before"],
                    seconds_after=job["seconds_after"],
                    keep_score=job["keep_score"],
                )

            except Exception as error:
                if not self.isInterruptionRequested():
                    self.failed_clip.emit(clip_id, str(error) or type(error).__name__)
                continue

            if not self.isInterruptionRequested():
                result = asdict(analysis)
                result["device"] = getattr(transcriber, "device", None) or ""
                self.finished_clip.emit(clip_id, result)

    def _get_transcriber(self, model, language):
        key = (model, language)

        if self._transcriber is None or self._transcriber_key != key:
            self._transcriber = self._transcriber_factory(model, language)
            self._transcriber_key = key

        return self._transcriber
