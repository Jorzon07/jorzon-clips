
"""Analiza un directo completo al terminar de grabarlo.

1. Whisper transcribe la grabación por trozos.
2. Gemini lee toda la transcripción y elige los mejores momentos.
3. Cada momento se recorta en un archivo aparte (con su parte de la
   transcripción), listo para crear el Short.

Borrar la grabación completa lo hace la ventana principal cuando ha
registrado todos los clips.
"""

import queue
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from src.domain.services.vod_moments import cut_window, sub_transcript
from src.infrastructure.ai.clip_judge import GeminiClipJudge
from src.infrastructure.ai.transcript_cache import get_or_transcribe
from src.infrastructure.app_logging import get_logger
from src.infrastructure.media.segment_cutter import cut_segment


log = get_logger("vod")


class VodAnalysisWorker(QObject):

    # (ruta, texto para mostrar)
    progress = Signal(str, str)
    # (ruta, {"moments": [...], "segments": n})
    finished = Signal(str, dict)
    failed = Signal(str, str)

    def __init__(self, transcriber_provider, parent=None):
        super().__init__(parent)
        self._transcriber_provider = transcriber_provider
        self._jobs = queue.Queue()
        self._stopping = threading.Event()
        self._current = None
        self._thread = threading.Thread(
            target=self._run, name="vod-analysis", daemon=True
        )

    def start(self):
        self._thread.start()

    def stop(self):
        self._stopping.set()
        self._jobs.put(None)

    def enqueue(self, job):
        """job: path, duration, started_at, existing, model, language,
        api_key, gemini_model, context, max_moments, output_dir, use_gpu."""
        self._jobs.put(job)

    def busy(self):
        return self._current is not None or not self._jobs.empty()

    # ------------------------------------------------------------------

    def _run(self):
        while not self._stopping.is_set():
            job = self._jobs.get()
            if job is None:
                break

            path = job["path"]
            self._current = path
            try:
                result = self._analyze(job)
            except Exception as error:
                if self._stopping.is_set():
                    break
                log.exception("Error analizando el directo %s", path)
                self.failed.emit(path, str(error) or type(error).__name__)
            else:
                if not self._stopping.is_set():
                    self.finished.emit(path, result)
            finally:
                self._current = None

    def _analyze(self, job):
        path = job["path"]
        name = Path(path).name
        duration = float(job["duration"])

        self.progress.emit(path, "Transcribiendo el directo (0 %)…")
        transcriber = self._transcriber_provider(job["model"], job["language"])
        # Se guarda para el vídeo de YouTube (y para reintentar).
        transcript = get_or_transcribe(
            transcriber,
            path,
            duration,
            job["model"],
            job["language"],
            progress=lambda fraction: self.progress.emit(
                path, f"Transcribiendo el directo ({fraction * 100:.0f} %)…"
            ),
            should_stop=self._stopping.is_set,
        )
        log.info(
            "Directo transcrito: %s (%d frases)", name,
            len(transcript.get("segments", [])),
        )

        if not job.get("api_key"):
            raise RuntimeError(
                "Falta la clave de Gemini: sin ella no se pueden elegir "
                "los momentos del directo completo."
            )

        self.progress.emit(path, "Gemini está eligiendo los mejores momentos…")
        judge = GeminiClipJudge(job["api_key"], job.get("gemini_model"), timeout=240)
        moments = judge.pick_moments(
            transcript,
            duration,
            context=job.get("context", ""),
            existing=job.get("existing", ()),
            max_moments=job.get("max_moments", 8),
        )
        log.info(
            "Gemini eligió %d momentos de %s (%s): %s", len(moments), name,
            judge.model,
            "; ".join(f"{m['score']} {m['title']}" for m in moments),
        )

        output_dir = Path(job["output_dir"])
        stem = Path(path).stem
        results = []

        for index, moment in enumerate(moments, start=1):
            if self._stopping.is_set():
                raise InterruptedError("Análisis cancelado.")

            self.progress.emit(
                path, f"Recortando momento {index} de {len(moments)}…"
            )
            cut_start, cut_end = cut_window(moment["start"], moment["end"], duration)
            minutes = int(moment["start"] // 60)
            output = output_dir / f"{stem} - {minutes // 60}h{minutes % 60:02}m.mp4"

            cut_segment(path, output, cut_start, cut_end - cut_start,
                        use_gpu=job.get("use_gpu", True))

            results.append({
                **moment,
                "file": str(output),
                "duration": cut_end - cut_start,
                # Tiempos dentro del archivo recortado.
                "clip_start": moment["start"] - cut_start,
                "clip_end": moment["end"] - cut_start,
                "transcript": sub_transcript(transcript, cut_start, cut_end),
            })

        return {"moments": results, "segments": len(transcript.get("segments", []))}
