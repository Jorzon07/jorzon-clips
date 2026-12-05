
"""Analiza los clips automáticos uno a uno en segundo plano.

Transcribe cada clip con Whisper, lo puntúa y propone dónde cortarlo.
La base de datos se actualiza en el hilo principal con las señales.
"""

import queue
import threading
from dataclasses import asdict

from PySide6.QtCore import QObject, Signal

from pathlib import Path

from src.domain.services.clip_scoring import (
    ClipAnalysis,
    analyze_clip,
    apply_verdict,
)
from src.domain.services.publish import music_text, publish_text, safe_filename
from src.infrastructure.ai.clip_judge import GeminiClipJudge
from src.infrastructure.app_logging import get_logger
from src.infrastructure.media.background_music import MusicOptions, pick_track
from src.infrastructure.media.shorts_renderer import render_short


log = get_logger("analysis")


def _music_options(music, mood=""):
    """MusicOptions para un Short a partir de {"path", "volume", "duck"}.
    Si path es una carpeta se elige una canción al azar, de la subcarpeta
    del ambiente del clip (mood) si existe."""
    if not music:
        return None
    track = pick_track(music.get("path"), mood=mood)
    if track is None:
        log.warning("Sin canción de fondo válida en %s", music.get("path"))
        return None
    return MusicOptions(
        path=track,
        volume=music.get("volume", 15) / 100,
        duck=music.get("duck", True),
    )


class ClipAnalysisWorker(QObject):

    started_clip = Signal(int)
    finished_clip = Signal(int, dict)
    failed_clip = Signal(int, str)
    # El clip se dejó a medias por una pausa: vuelve a la cola.
    paused_clip = Signal(int)

    def __init__(self, transcriber_factory, parent=None):
        super().__init__(parent)

        # Se crea el transcriptor dentro del hilo la primera vez,
        # así cargar el modelo no congela la interfaz.
        self._transcriber_factory = transcriber_factory
        self._transcriber = None
        self._transcriber_key = None

        self._jobs = queue.Queue()
        self._stopping = threading.Event()
        self._pausing = threading.Event()
        self._current = None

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
        seconds_after, keep_score, model, language.

        Opcional: "judge" (dict con api_key, model, keep_score,
        context) para que Gemini decida si el clip vale la pena.

        Opcional: "export" (dict con output, layout, camera_rect,
        subtitles, use_gpu, input_size, force) para crear el Short
        vertical cuando el clip se conserva (o siempre, con force)."""
        self._jobs.put(job)

    def stop(self):
        self._stopping.set()
        self._jobs.put(None)

    def pending(self):
        return self._jobs.qsize()

    def pause(self):
        """Pausar la cola: el clip actual se deja en el siguiente punto
        seguro y los que esperaban salen de la cola. Devuelve sus ids."""
        self._pausing.set()
        dropped = []
        while True:
            try:
                job = self._jobs.get_nowait()
            except queue.Empty:
                break
            if job is None:
                self._jobs.put(None)
                break
            dropped.append(job["clip_id"])
        return dropped

    def resume(self):
        self._pausing.clear()

    def is_paused(self):
        return self._pausing.is_set()

    def current_clip(self):
        return self._current

    def _paused_now(self, clip_id):
        if self._pausing.is_set() and not self.isInterruptionRequested():
            self.paused_clip.emit(clip_id)
            return True
        return False

    def run(self):
        while not self.isInterruptionRequested():
            job = self._jobs.get()

            if job is None:
                break

            clip_id = job["clip_id"]
            if self._paused_now(clip_id):
                continue

            self._current = clip_id
            try:
                self._process(job)
            finally:
                self._current = None

    def _process(self, job):
        clip_id = job["clip_id"]
        self.started_clip.emit(clip_id)

        transcriber = None

        try:
            if job.get("transcript") is not None:
                # Ya transcrito antes: solo volver a exportar.
                transcript = job["transcript"]
            else:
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
            log.exception("Error analizando el clip %s", clip_id)
            if not self.isInterruptionRequested():
                self.failed_clip.emit(clip_id, str(error) or type(error).__name__)
            return

        if self.isInterruptionRequested() or self._paused_now(clip_id):
            return

        judge_error = ""
        if job.get("preset"):
            # Rehacer el Short: se conserva la nota, el recorte y los
            # textos que ya tenía (sin volver a gastar Gemini).
            analysis = ClipAnalysis(
                transcript=analysis.transcript, **job["preset"]
            )
        elif job.get("verdict"):
            # Ya juzgado por Gemini (momento del directo completo).
            analysis = apply_verdict(
                analysis, job["verdict"], transcript, job["duration"],
                keep_score=job.get("verdict_keep_score", 0),
            )
        elif job.get("judge"):
            try:
                analysis = self._judge(job, transcript, analysis)
            except Exception as error:
                # Sin IA (sin conexión, límite gratuito…): se quedan
                # las reglas y se avisa en los motivos.
                log.warning("Juez de IA no disponible para el clip %s: %s", clip_id, error)
                judge_error = str(error) or type(error).__name__
                analysis.reasons.append(f"sin IA: {judge_error}")

        if self.isInterruptionRequested() or self._paused_now(clip_id):
            return

        result = asdict(analysis)
        result["judge_error"] = judge_error
        result["device"] = getattr(transcriber, "device", None) or ""
        result["words"] = [
            word
            for segment in transcript.get("segments", [])
            for word in segment.get("words", [])
        ]
        result["transcript_data"] = transcript
        result["short_path"] = ""
        result["export_error"] = ""

        export = job.get("export")
        result["forced"] = bool(export and export.get("force"))

        if export and (analysis.keep or export.get("force")):
            start = export.get("start", analysis.suggested_start)
            end = export.get("end", analysis.suggested_end)
            output = self._output_path(export, analysis.title)

            try:
                path = render_short(
                    source=job["path"],
                    output=output,
                    start=start,
                    end=end,
                    input_size=export["input_size"],
                    layout=export["layout"],
                    camera_rect=export.get("camera_rect"),
                    words=result["words"],
                    subtitles=export.get("subtitles", True),
                    use_gpu=export.get("use_gpu", True),
                    chunks=export.get("chunks"),
                    karaoke=export.get("karaoke", True),
                    music=_music_options(
                        export.get("music"), analysis.mood
                    ),
                )
                result["short_path"] = str(path)
                # Texto para copiar y pegar al publicar.
                text = publish_text(
                    analysis.title, analysis.description, analysis.hashtags
                )
                music = music_text(analysis.music)
                if music:
                    text = f"{text}\n\n---\n{music}" if text else music
                if text:
                    Path(path).with_suffix(".txt").write_text(
                        text + "\n", encoding="utf-8"
                    )
            except Exception as error:
                log.exception("Error exportando el Short del clip %s", clip_id)
                result["export_error"] = str(error)

        if not self.isInterruptionRequested():
            self.finished_clip.emit(clip_id, result)

    @staticmethod
    def _output_path(export, title):
        """Nombrar el Short con el título de la IA (sin pisar otro)."""
        default = Path(export["output"])
        name = safe_filename(title)
        if not name:
            return default
        previous = export.get("previous")
        candidate = default.with_name(f"{name}.mp4")
        number = 2
        while candidate.exists() and str(candidate) != (previous or ""):
            candidate = default.with_name(f"{name} {number}.mp4")
            number += 1
        return candidate

    def _judge(self, job, transcript, analysis):
        config = job["judge"]
        judge = GeminiClipJudge(config["api_key"], config.get("model"))
        verdict = judge.judge(
            transcript,
            duration=job["duration"],
            trigger_start=job["trigger_start"],
            trigger_end=job["trigger_end"],
            input_name=job.get("input_name", ""),
            is_mic=job["is_mic"],
            context=config.get("context", ""),
        )
        log.info(
            "IA clip %s: %s/100 keep=%s %s (%s)", job["clip_id"],
            verdict["score"], verdict["keep"], verdict["title"], judge.model,
        )
        return apply_verdict(
            analysis, verdict, transcript, job["duration"],
            keep_score=config.get("keep_score", 70),
        )

    def _get_transcriber(self, model, language):
        key = (model, language)

        if self._transcriber is None or self._transcriber_key != key:
            self._transcriber = self._transcriber_factory(model, language)
            self._transcriber_key = key

        return self._transcriber
